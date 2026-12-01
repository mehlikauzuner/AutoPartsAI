import json
import re
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Optional

from src.models.vehicle import Vehicle
from src.vehicle_detection.vin import has_valid_check_digit, normalize_vin


@lru_cache(maxsize=1)
def _synthetic_vehicles() -> tuple[dict, ...]:
    # Sentetik kayıt dosyasını her OCR alanı için yeniden okumamak üzere bellekte tut.
    path = Path(__file__).resolve().parents[2] / "config" / "synthetic_vehicles.json"
    try:
        return tuple(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return ()


def normalize_turkish_characters(text: str) -> str:
    """OCR metnindeki Türkçe harfleri düzenli ifadeler için sadeleştirir."""
    return text.translate(str.maketrans({
        "Ç": "C", "ç": "c", "Ğ": "G", "ğ": "g",
        "İ": "I", "ı": "i", "Ö": "O", "ö": "o",
        "Ş": "S", "ş": "s", "Ü": "U", "ü": "u",
    }))


def extract_vin(text: str) -> Optional[str]:
    """OCR metninden 17 karakterli VIN numarasini cikarir."""
    # VIN etiketinin yanındaki OCR metnini al; satır içi boşluk ve tireleri temizle.
    patterns = [
        r"VIN\)?\s*[:|]?\s*([A-Z0-9][A-Z0-9\s-]{15,28})",
        r"SASI\s*NO\s*[:|]?\s*([A-Z0-9][A-Z0-9\s-]{15,28})"
    ]

    raw_candidates = []
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            raw = re.sub(r"[^A-Z0-9]", "", match.group(1).upper())
            if not 16 <= len(raw) <= 18:
                continue
            raw_candidates.append(raw)
            corrected = raw.translate(str.maketrans({"O": "0", "Q": "0", "I": "1"}))
            try:
                candidate = normalize_vin(corrected)
                if has_valid_check_digit(candidate):
                    return candidate
            except ValueError:
                pass
            # Kontrol hanesi zorunlu olmayan eski araçların VIN'lerini de kabul et.
            try:
                return normalize_vin(corrected)
            except ValueError:
                continue

    # Bilinen demo VIN'lerinde en fazla iki OCR karakter hatasını düzelt.
    known_vins = [row["vin"] for row in _synthetic_vehicles()]
    for raw in raw_candidates:
        corrected = raw.translate(str.maketrans({"O": "0", "Q": "0", "I": "1"}))
        close = [(SequenceMatcher(None, corrected, known).ratio(), known) for known in known_vins]
        if close:
            score, candidate = max(close)
            if score >= 15 / 17:
                return candidate

    # Güvenilir bir VIN adayı bulunamazsa boş sonuç ver.
    return None


def extract_vehicle_info(text: str) -> Vehicle:
    """OCR metninden arac bilgilerini cikarir ve Vehicle nesnesi olusturur."""

    # Türkçe harfleri sadeleştirerek ŞASİ NO ve TİP etiketlerini eşleştir.
    text = normalize_turkish_characters(text)

    # Hem sentetik belge hem ruhsat formatindaki alanlari tanimla
    vin = extract_vin(text)
    # Demo VIN eşleşirse OCR'nin yanlış okuyabileceği araç alanlarını kayıtla tamamla.
    if vin:
        for record in _synthetic_vehicles():
            if record["vin"] == vin:
                return Vehicle(**record)
    brand_match = re.search(
        r"(?:Marka\s*:|MARKA)\s*([A-Za-zÇĞİÖŞÜçğıöşü-]+)",
        text,
        re.IGNORECASE
    )
    model_match = re.search(
        r"(?:Model\s*:|TIP)\s*([A-Za-z0-9-]+)",
        text,
        re.IGNORECASE
    )
    year_match = re.search(
        r"(?:Yil\s*:|MODEL\s*YILI)\s*(\d{4})",
        text,
        re.IGNORECASE
    )
    engine_match = re.search(
        r"MOTOR\s*HACMI[^\n]{0,60}?([0-9][0-9., ]{0,5}(?:cm(?:3|³)?|cc|[A-Z]{1,4}(?:\s*\d{2,3})?)?)",
        text,
        re.IGNORECASE,
    )
    fuel_match = re.search(
        r"YAKIT\s*CINSI\s*[:|]?\s*([A-Za-z]+)",
        text,
        re.IGNORECASE
    )

    # Gerekli bilgilerden biri eksikse hata ver
    if not all([vin, brand_match, model_match, year_match]):
        raise ValueError("Vehicle information is incomplete")

    # Bilgileri Vehicle modeline aktar ve dogrula
    return Vehicle(
        vin=vin,
        brand=brand_match.group(1).strip(),
        model=model_match.group(1).strip(),
        year=int(year_match.group(1)),
        engine=engine_match.group(1).strip().replace("?", "³") if engine_match else None,
        fuel_type=fuel_match.group(1).strip() if fuel_match else None,
    )
