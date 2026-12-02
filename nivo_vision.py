import os
import json
import re
import requests
import base64
from openai import OpenAI
from datetime import datetime

# --- Configurare ---
ANM_PDF_URL = "https://www.meteoromania.ro/Upload-Produse/nivologie/nivologie.pdf"
OUTPUT_FILE = "date_nivologie.json"
DEEPSEEK_MODEL = "deepseek-chat"

EXPLICIT = [
    "fagaras", "bucegi", "rodnei", "calimani", "bistritei", "ceahlau",
    "tarcu", "godeanu", "parang", "sureanu",
    "vladeasa", "muntele_mare", "gilau",
]

PROMPT = """
Din buletinul nivometeorologic, extrage riscul de avalanșă DOAR pentru masivele
menționate explicit în text sau în legenda hărții.
Returnează DOAR un JSON valid, fără text suplimentar, fără markdown.

Structura:
{
  "data_actualizare": "YYYY-MM-DD",
  "fagaras": {"peste_1800": 0, "sub_1800": 0},
  "bucegi": {"peste_1800": 0, "sub_1800": 0},
  "rodnei": {"peste_1800": 0, "sub_1800": 0},
  "calimani": {"peste_1800": 0, "sub_1800": 0},
  "bistritei": {"peste_1800": 0, "sub_1800": 0},
  "ceahlau": {"peste_1800": 0, "sub_1800": 0},
  "tarcu": {"peste_1800": 0, "sub_1800": 0},
  "godeanu": {"peste_1800": 0, "sub_1800": 0},
  "parang": {"peste_1800": 0, "sub_1800": 0},
  "sureanu": {"peste_1800": 0, "sub_1800": 0},
  "vladeasa": {"peste_1800": 0, "sub_1800": 0},
  "muntele_mare": {"peste_1800": 0, "sub_1800": 0},
  "gilau": {"peste_1800": 0, "sub_1800": 0}
}

Reguli:
- Scala: 1=redus, 2=moderat, 3=însemnat, 4=mare, 5=foarte mare, 0=necunoscut
- Un raport regional se aplică tuturor masivelor listate în el
- "peste_1800": riscul indicat pentru zona de peste 1800 m
  (dacă raportul dă un interval, ex. 1500-1800 m, folosește riscul lui)
- "sub_1800": dacă textul spune că sub 1800 m nu sunt riscuri sau stratul se
  consolidează, pune 1; dacă nu spune nimic despre această zonă, pune 0
- NU inventa valori. Dacă un masiv nu apare, lasă 0.
"""

# masiv lipsă -> masiv de referință din buletin
FALLBACKS = {
    "retezat": "tarcu",
    "apuseni": "vladeasa",
    "bihor": "vladeasa",
    "occidentali": "vladeasa",
    "semenic": "tarcu",
    "iezer_papusa": "fagaras",
    "piatra_craiului": "bucegi",
    "leaota": "bucegi",
    "baiului": "bucegi",
    "postavaru": "bucegi",
    "piatra_mare": "bucegi",
    "ciucas": "bucegi",
    "penteleu": "bucegi",
    "vrancei": "bucegi",
    "hasmas": "bistritei",
}
UNKNOWN = {"peste_1800": 0, "sub_1800": 0}


def apply_fallbacks(data: dict) -> dict:
    for masiv in EXPLICIT:
        data.setdefault(masiv, dict(UNKNOWN))
    for masiv, ref in FALLBACKS.items():
        data[masiv] = dict(data.get(ref, UNKNOWN))
    data["cernei"] = dict(UNKNOWN)  # nemenționat în buletine
    return data

def download_pdf(url: str) -> bytes:
    print(f"[1/4] Descărcare PDF de la: {url}")
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()
    print(f"      PDF descărcat cu succes ({len(response.content) / 1024:.1f} KB)")
    return response.content


def pdf_to_text(pdf_bytes: bytes) -> str:
    """Extrage textul din PDF folosind pypdf."""
    import pypdf
    import io
    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    text = ""
    for page in reader.pages:
        text += page.extract_text() + "\n"
    return text


def analyze_with_deepseek(pdf_bytes: bytes, api_key: str) -> dict:
    print(f"[2/4] Inițializare DeepSeek ({DEEPSEEK_MODEL})...")
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")

    print("[3/4] Extragere text din PDF...")
    pdf_text = pdf_to_text(pdf_bytes)
    print(f"      Text extras ({len(pdf_text)} caractere)")

    print("      Trimitere la DeepSeek pentru analiză...")
    response = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=[
            {
                "role": "user",
                "content": f"{PROMPT}\n\nConținutul buletinului:\n{pdf_text}"
            }
        ],
        temperature=0.1
    )

    raw_text = response.choices[0].message.content.strip()
    print(f"      Răspuns primit ({len(raw_text)} caractere)")
    raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
    raw_text = re.sub(r"\s*```$", "", raw_text)
    return json.loads(raw_text)


def save_json(data: dict, filepath: str):
    print(f"[4/4] Salvare date în: {filepath}")
    data["timestamp_procesare"] = datetime.utcnow().isoformat() + "Z"
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("      Salvat cu succes!")


def main():
    print("=" * 50)
    print("  Nivo Vision - Procesare Buletin Nivologic ANM")
    print("=" * 50)

    # Debug: afișează toate variabilele de mediu disponibile
    env_keys = [k for k in os.environ.keys()]
    print(f"Variabile de mediu disponibile: {env_keys}")

    api_key = os.environ.get("GEMINI_API_KEY")
    print(f"DEEPSEEK_API_KEY prezent: {bool(api_key)}")
    
    if not api_key:
        raise ValueError("DEEPSEEK_API_KEY nu este setat!")

    try:
        pdf_bytes = download_pdf(ANM_PDF_URL)
        data = analyze_with_deepseek(pdf_bytes, api_key)
        data = apply_fallbacks(data)
        save_json(data, OUTPUT_FILE)

        print(f"\n✅ Procesare completă! Data: {data.get('data_actualizare', 'N/A')}")
        for masiv, valori in data.items():
            if isinstance(valori, dict) and "peste_1800" in valori:
                print(f"   - {masiv}: >{valori['peste_1800']} / <{valori['sub_1800']}")

    except requests.exceptions.RequestException as e:
        print(f"\n❌ Eroare la descărcarea PDF-ului: {e}")
        raise
    except json.JSONDecodeError as e:
        print(f"\n❌ Eroare la parsarea JSON-ului de la DeepSeek: {e}")
        raise
    except Exception as e:
        print(f"\n❌ Eroare neașteptată: {e}")
        raise


if __name__ == "__main__":
    main()
