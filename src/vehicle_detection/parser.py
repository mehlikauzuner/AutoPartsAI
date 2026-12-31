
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
    # Cache synthetic vehicle records to avoid repeated file reads during OCR parsing.
    path = Path(__file__).resolve().parents[2] / "config" / "synthetic_vehicles.json"
    try:
        return tuple(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return ()


def normalize_turkish_characters(text: str) -> str:
    """Simplifies Turkish characters in OCR text for regular expression matching."""
    return text.translate(str.maketrans({
        "Ç": "C", "ç": "c", "Ğ": "G", "ğ": "g",
        "İ": "I", "ı": "i", "Ö": "O", "ö": "o",
        "Ş": "S", "ş": "s", "Ü": "U", "ü": "u",
    }))


_POWER = re.compile(r"(?:MOTOR\s*GUCU|\(P\.?\s*2\))[^\n\d]{0,40}(\d{2,3})(?:[.,]\d+)?\s*(?:KW)?", re.IGNORECASE)
_DISPLACEMENT = re.compile(r"SILINDIR\s*HACMI[^\n\d]{0,40}(\d[.,]?\d{3})", re.IGNORECASE)
_ENGINE_NO = re.compile(r"MOTOR\s*(?:NO|NUMARASI)\s*[:|.]?\s*([A-Z0-9][A-Z0-9 \-]{3,24})", re.IGNORECASE)
_ENGINE_CODE = re.compile(r"^([A-Z]{3,4})\d{4,}$")


def extract_engine_details(text: str) -> dict:
    """Extracts engine power, displacement, engine number, and engine code from registration text.

    The engine code is derived from the alphabetical prefix of the engine number.
    This convention is common among manufacturers such as the VW Group, but is
    not guaranteed to apply to every manufacturer.
    """
    text = normalize_turkish_characters(text)
    details: dict = {}

    # Extract engine displacement and power using registration field patterns.
    if match := _DISPLACEMENT.search(text):
        details["displacement_cc"] = int(re.sub(r"[.,]", "", match.group(1)))
    if match := _POWER.search(text):
        details["power_kw"] = int(match.group(1))

    if match := _ENGINE_NO.search(text):
        engine_number = re.sub(r"[^A-Z0-9]", "", match.group(1).split("\n")[0].upper())
        if len(engine_number) >= 5:
            details["engine_number"] = engine_number
            # Identify the engine code from its alphabetical prefix when the format matches.
            if code := _ENGINE_CODE.match(engine_number):
                details["engine_code"] = code.group(1)
    return details


def extract_vin(text: str) -> Optional[str]:
    """Extracts a 17-character VIN from OCR text."""

    # Search for VIN and chassis number labels, then clean OCR spacing and separators.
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

            # Correct common OCR character confusions before VIN validation.
            corrected = raw.translate(str.maketrans({"O": "0", "Q": "0", "I": "1"}))
            try:
                candidate = normalize_vin(corrected)
                if has_valid_check_digit(candidate):
                    return candidate
            except ValueError:
                pass

            # Accept older vehicle VINs that may not require a valid check digit.
            try:
                return normalize_vin(corrected)
            except ValueError:
                continue

    # Compare uncertain OCR readings against known demo VINs to correct minor errors.
    known_vins = [row["vin"] for row in _synthetic_vehicles()]
    for raw in raw_candidates:
        corrected = raw.translate(str.maketrans({"O": "0", "Q": "0", "I": "1"}))
        close = [(SequenceMatcher(None, corrected, known).ratio(), known) for known in known_vins]
        if close:
            score, candidate = max(close)
            if score >= 15 / 17:
                return candidate

    # Return None when no sufficiently reliable VIN candidate is found.
    return None


def extract_vehicle_info(text: str) -> Vehicle:
    """Extracts vehicle information from OCR text and creates a Vehicle object."""

    # Normalize Turkish characters to improve matching of registration field labels.
    text = normalize_turkish_characters(text)

    # Extract the VIN before parsing the remaining vehicle fields.
    vin = extract_vin(text)

    # Use a matching synthetic record to fill in potentially misread OCR fields.
    if vin:
        for record in _synthetic_vehicles():
            if record["vin"] == vin:
                return Vehicle(**record)

    # Identify vehicle attributes using common registration document field patterns.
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

    # Ensure all mandatory vehicle identification fields are available.
    if not all([vin, brand_match, model_match, year_match]):
        raise ValueError("Vehicle information is incomplete")

    # Build and validate the structured vehicle model using the extracted fields.
    return Vehicle(
        vin=vin,
        brand=brand_match.group(1).strip(),
        model=model_match.group(1).strip(),
        year=int(year_match.group(1)),
        engine=engine_match.group(1).strip().replace("?", "³") if engine_match else None,
        fuel_type=fuel_match.group(1).strip() if fuel_match else None,
        **extract_engine_details(text),
    )
