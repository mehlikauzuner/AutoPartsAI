
"""Extract vehicle information (VIN, engine number, brand, plate, etc.) from OCR results.

Labels on Turkish vehicle registration documents follow standardized EU codes:
(A) PLATE, (B) FIRST REGISTRATION DATE, (I) REGISTRATION DATE, (D.1) BRAND,
(D.2) TYPE, (D.3) TRADE NAME, (D.4) MODEL YEAR, (J) VEHICLE CLASS,
(D.5) BODY TYPE, (R) COLOR, (P.5) ENGINE NUMBER, (E) VIN,
(P.1) DISPLACEMENT, (P.2) ENGINE POWER, (P.3) FUEL TYPE.

The extraction process follows three stages:
1. Locate field labels and search for values in the same, adjacent, or lower OCR boxes.
2. If a label cannot be identified, search the full text using field-specific patterns.
3. If a field is still missing, apply safe fallback methods, such as identifying the
   vehicle brand from the VIN manufacturer code.

When multiple OCR passes are available, candidate values are scored and combined.
VIN candidates also undergo character-by-character weighted voting.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher
from typing import Callable, Optional

from pydantic import BaseModel, Field

from src.vehicle_detection.ocr import OcrBox, OcrResult
from src.vehicle_detection.vin import VIN_PATTERN, has_valid_check_digit
from src.vehicle_detection.wmi import WMI_BRANDS, brand_from_vin


# --------------------------------------------------------------------------- #
# Result model
# --------------------------------------------------------------------------- #

FIELD_LABELS_TR = {
    "vin": "Şaşe no (VIN)",
    "engine_number": "Motor no",
    "plate": "Plaka",
    "brand": "Marka",
    "trade_name": "Ticari adı",
    "type_code": "Tipi",
    "model_year": "Model yılı",
    "first_registration_date": "İlk tescil tarihi",
    "registration_date": "Tescil tarihi",
    "vehicle_class": "Araç sınıfı",
    "body_type": "Cinsi",
    "color": "Rengi",
    "displacement_cc": "Silindir hacmi (cm³)",
    "power_kw": "Motor gücü (kW)",
    "fuel_type": "Yakıt cinsi",
    "engine_description": "Motor",
}

# Fields most commonly required for parts searches.
# Missing values from this list are shown to the user.
KEY_FIELDS = ("vin", "engine_number", "brand", "trade_name", "model_year", "fuel_type",
              "displacement_cc", "power_kw", "plate")


class RegistrationData(BaseModel):
    """Vehicle information extracted from the registration document."""

    vin: Optional[str] = None
    engine_number: Optional[str] = None
    engine_code: Optional[str] = None
    plate: Optional[str] = None
    brand: Optional[str] = None
    trade_name: Optional[str] = None
    type_code: Optional[str] = None
    model_year: Optional[int] = None
    first_registration_date: Optional[date] = None
    registration_date: Optional[date] = None
    vehicle_class: Optional[str] = None
    body_type: Optional[str] = None
    color: Optional[str] = None
    displacement_cc: Optional[int] = None
    power_kw: Optional[int] = None
    fuel_type: Optional[str] = None
    engine_description: Optional[str] = None

    field_confidence: dict[str, float] = Field(default_factory=dict)
    field_source: dict[str, str] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    vin_check_digit_valid: Optional[bool] = None
    ocr_engines: list[str] = Field(default_factory=list)

    @property
    def model(self) -> Optional[str]:
        """Return the model name for parts searches, using the trade name or type code."""
        if self.trade_name:
            name = self.trade_name.strip()
            if self.brand and ascii_upper(name).startswith(ascii_upper(self.brand)):
                name = name[len(self.brand):].strip(" -")
            return name or self.trade_name
        return self.type_code

    def refresh_missing(self) -> None:
        self.missing_fields = [name for name in KEY_FIELDS if getattr(self, name) in (None, "")]


# --------------------------------------------------------------------------- #
# Text utilities
# --------------------------------------------------------------------------- #

_TR_MAP = str.maketrans({
    "Ç": "C", "ç": "C", "Ğ": "G", "ğ": "G", "İ": "I", "ı": "I", "Ö": "O", "ö": "O",
    "Ş": "S", "ş": "S", "Ü": "U", "ü": "U", "（": "(", "）": ")", "：": ":", "Â": "A", "â": "A",
})


def ascii_upper(text: str) -> str:
    """Normalize Turkish characters and convert the text to uppercase."""
    return text.translate(_TR_MAP).upper()


def compact(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", ascii_upper(text))


def _loose(word: str) -> str:
    """Build a regex that allows spaces or punctuation between characters."""
    chars = [c for c in word if c != " "]
    return r"[^A-Z0-9]*".join(re.escape(c) for c in chars)


# --------------------------------------------------------------------------- #
# Field validators: return (value, quality score between 0 and 1)
# --------------------------------------------------------------------------- #

_VIN_TO_DIGIT = str.maketrans({"O": "0", "Q": "0", "I": "1"})
_TAIL_TO_DIGIT = str.maketrans({"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "S": "5",
                                "B": "8", "G": "6", "Z": "2", "T": "7"})


def _fix_vin_window(window: str) -> str:
    window = window.translate(_VIN_TO_DIGIT)
    # The last four VIN characters are always digits; normalize commonly confused letters.
    return window[:13] + window[13:].translate(_TAIL_TO_DIGIT)


def find_vin(text: str) -> tuple[str, float] | None:
    """Find the most likely 17-character VIN in the given text."""
    best: tuple[str, float] | None = None
    for token in re.findall(r"[A-Z0-9]{16,}", compact(text)):
        for start in range(0, len(token) - 16):
            candidate = _fix_vin_window(token[start:start + 17])
            if not VIN_PATTERN.fullmatch(candidate):
                continue
            quality = 0.7
            if candidate[:3] in WMI_BRANDS:
                quality += 0.2
            if has_valid_check_digit(candidate):
                quality += 0.1
            # A window extracted from a longer sequence is considered less reliable.
            quality -= 0.05 * min(abs(len(token) - 17), 4)
            if best is None or quality > best[1]:
                best = (candidate, quality)
    return best


def _engine_number(text: str) -> tuple[str, float] | None:
    for token in sorted(re.findall(r"[A-Z0-9]{5,22}", compact(text)), key=len, reverse=True):
        if sum(c.isdigit() for c in token) >= 3:
            return token[:20], 0.9
    return None


_PLATE = re.compile(r"(0[1-9]|[1-7][0-9]|8[01])([A-Z]{1,3})(\d{2,5})")


def _plate(text: str) -> tuple[str, float] | None:
    value = compact(text)
    match = _PLATE.search(value)
    if not match:
        return None
    city, letters, number = match.groups()
    if len(letters) + len(number) > 7:
        return None
    return f"{city} {letters} {number}", 0.85


_DATE = re.compile(r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})")


def _date(text: str) -> tuple[date, float] | None:
    for day, month, year in _DATE.findall(ascii_upper(text)):
        try:
            value = date(int(year), int(month), int(day))
        except ValueError:
            continue
        if 1950 <= value.year <= date.today().year + 1:
            return value, 0.95
    return None


def _year(text: str) -> tuple[int, float] | None:
    for match in re.findall(r"(?<!\d)(19[5-9]\d|20\d\d)(?!\d)", ascii_upper(text)):
        if int(match) <= date.today().year + 1:
            return int(match), 0.9
    return None


def _number_in(low: int, high: int) -> Callable[[str], tuple[int, float] | None]:
    def parse(text: str) -> tuple[int, float] | None:
        cleaned = ascii_upper(text).replace("O", "0")
        for raw in re.findall(r"(?<![\d/])(\d{1,2}[.,]\d{3}|\d{2,5})(?:[.,]\d{1,2})?(?![\d/])", cleaned):
            value = int(re.sub(r"[.,]", "", raw))
            if low <= value <= high:
                return value, 0.85
        return None

    return parse


_FUELS = [
    (re.compile(r"BENZ[I1L]N[^A-Z]*L\s*P\s*G|LPG[^A-Z]*BENZ"), "Benzin/LPG"),
    (re.compile(r"D[I1L]Z[E3][L1I]?|MAZOT"), "Dizel"),
    (re.compile(r"BENZ[I1L]N"), "Benzin"),
    (re.compile(r"(?<![A-Z])L\s*P\s*G(?![A-Z])"), "LPG"),
    (re.compile(r"ELEKTR[I1L]K"), "Elektrik"),
    (re.compile(r"H[IY]BR[I1L]T?|HYBRID"), "Hibrit"),
    (re.compile(r"(?<![A-Z])CNG(?![A-Z])"), "CNG"),
]


def _fuel(text: str) -> tuple[str, float] | None:
    upper = ascii_upper(text)
    for pattern, name in _FUELS:
        if pattern.search(upper):
            return name, 0.85
    return None


_COLORS = ["BEYAZ", "SIYAH", "GRI", "GUMUS", "KIRMIZI", "MAVI", "LACIVERT", "YESIL", "SARI",
           "TURUNCU", "KAHVERENGI", "KAHVE", "BORDO", "BEJ", "MOR", "FUME", "ANTRASIT", "KREM",
           "ALTIN", "BRONZ", "TURKUAZ", "PEMBE"]


def _color(text: str) -> tuple[str, float] | None:
    upper = ascii_upper(text)
    for color in _COLORS:
        if re.search(rf"(?<![A-Z]){color}(?![A-Z])", upper):
            return color.capitalize(), 0.85
    return None


_BRANDS = sorted({
    "Volkswagen", "Audi", "Skoda", "Seat", "Cupra", "Porsche", "Renault", "Dacia", "Nissan",
    "Peugeot", "Citroen", "Opel", "Fiat", "Alfa Romeo", "Jeep", "Ford", "Toyota", "Honda",
    "Hyundai", "Kia", "BMW", "Mini", "Mercedes-Benz", "Mercedes", "Volvo", "Mazda", "Suzuki",
    "Mitsubishi", "Tesla", "Chery", "MG", "BYD", "Togg", "Isuzu", "Iveco", "Land Rover",
    "Jaguar", "Lexus", "Subaru", "Chevrolet", "DS", "Smart", "Lancia",
}, key=len, reverse=True)


def _brand(text: str) -> tuple[str, float] | None:
    upper = ascii_upper(text)
    for brand in _BRANDS:
        if len(brand) >= 3 and re.search(rf"(?<![A-Z]){re.escape(ascii_upper(brand))}(?![A-Z])", upper):
            return ("Mercedes-Benz" if brand == "Mercedes" else brand), 0.95
    # Fuzzy matching handles common OCR mistakes such as 'FIAI' or 'RENAUIT'.
    for token in re.findall(r"[A-Z-]{4,}", upper):
        for brand in _BRANDS:
            key = ascii_upper(brand).replace(" ", "")
            if len(key) >= 4 and SequenceMatcher(None, token, key).ratio() >= 0.8:
                return brand, 0.7
    return None


def _text_value(text: str) -> tuple[str, float] | None:
    value = re.sub(r"\s+", " ", text).strip(" :|.-_,;")
    letters = sum(c.isalpha() for c in value)
    if letters >= 2 and len(value) <= 40:
        return value, 0.7
    return None


def _type_code(text: str) -> tuple[str, float] | None:
    value = re.sub(r"\s+", " ", text).strip(" :|.-_,;")
    if 2 <= len(value) <= 25 and re.search(r"[A-Za-z0-9]", value):
        return value, 0.7
    return None


def _vehicle_class(text: str) -> tuple[str, float] | None:
    match = re.search(r"(?<![A-Z0-9])([MNLOT][1-7][A-Z]?)(?![A-Z0-9])", ascii_upper(text))
    return (match.group(1), 0.85) if match else None


def _engine_code_from_number(engine_number: str) -> str | None:
    """Derive a leading engine family code when the number has a clear serial tail.

    Some manufacturers include digits inside the engine code (for example,
    ``F1AE``), so requiring an all-letter prefix drops valid codes. Only derive
    a code when the remaining engine number is a long numeric serial and the
    prefix contains at least two letters; otherwise leave it for manual review.
    """
    value = compact(engine_number)
    for end in range(3, min(6, len(value) - 4) + 1):
        prefix, serial = value[:end], value[end:]
        if not serial[0].isdigit() or sum(char.isalpha() for char in prefix) < 2:
            continue
        # OCR may confuse a small number of serial digits with O/D/I/S/B, etc.
        normalized_serial = serial.translate(_TAIL_TO_DIGIT)
        if len(normalized_serial) >= 5 and normalized_serial.isdigit():
            return prefix
    return None


# Core words are used to identify body types even when OCR misses the first character.
_BODY_WORDS = [("Otomobil", "TOMOBIL"), ("Kamyonet", "AMYONET"), ("Kamyon", "AMYON"),
               ("Minibüs", "INIBUS"), ("Midibüs", "IDIBUS"), ("Otobüs", "TOBUS"),
               ("Motosiklet", "OTOSIKLET"), ("Panelvan", "ANELVAN"), ("Arazi taşıtı", "ARAZI TASIT"),
               ("Çekici", "CEKICI"), ("Traktör", "TRAKTOR")]


def _body(text: str) -> tuple[str, float] | None:
    upper = ascii_upper(text).replace("0", "O")
    for value, core in _BODY_WORDS:
        if core in upper:
            return value, 0.85
    return None


def _vin_validator(text: str) -> tuple[str, float] | None:
    return find_vin(text)


# --------------------------------------------------------------------------- #
# Label definitions
# --------------------------------------------------------------------------- #

@dataclass
class LabelRule:
    field: str
    pattern: re.Pattern
    validator: Callable[[str], tuple | None]
    exclude: Optional[re.Pattern] = None


def _rule(field: str, words: list[str], validator, exclude: list[str] | None = None) -> LabelRule:
    pattern = re.compile("|".join(_loose(w) if not w.startswith("re:") else w[3:] for w in words))
    exclude_pattern = re.compile("|".join(_loose(w) for w in exclude)) if exclude else None
    return LabelRule(field, pattern, validator, exclude_pattern)


LABEL_RULES: list[LabelRule] = [
    _rule("vin", ["SASE NO", "SASI NO", "SASENO", "re:S[^A-Z0-9]*A[^A-Z0-9]*S[^A-Z0-9]*[EI]", "re:\\bVIN\\b"],
          _vin_validator),
    _rule("engine_number", ["MOTOR NO", "MOTORNO", "MOTOR NUMARASI"], _engine_number),
    _rule("plate", ["PLAKA", "re:\\(\\s*A\\s*\\)[^A-Z0-9]*PLA"], _plate),
    _rule("first_registration_date", ["ILK TESCIL", "ILKTESC"], _date),
    _rule("registration_date", ["TESCIL TARIH"], _date, exclude=["ILK"]),
    _rule("brand", ["MARKA"], _brand),
    _rule("trade_name", ["TICARI ADI", "TICARI"], _text_value),
    _rule("type_code", ["re:D[^A-Z0-9]*2[^A-Z0-9]*\\)?[^A-Z0-9]*T[I1][PR][I1]?", "re:(?<![A-Z])T[I1]P[I1]?(?![A-Z])"],
          _type_code, exclude=["ONAY", "TIPONAY"]),
    _rule("model_year", ["MODEL YILI", "MODEL YIL", "re:\\bYIL\\s*:"], _year),
    _rule("vehicle_class", ["ARAC SINIFI", "SINIFI", "ARAC KATEGORISI"], _vehicle_class),
    _rule("engine_description", ["MOTOR HACMI"], _text_value),
    _rule("displacement_cc", ["SILINDIR", "INDIR HACM", "SILINDIR HACMI"], _number_in(50, 9999)),
    _rule("power_kw", ["MOTOR GUCU", "MOTOR GUC", "MOTORGUC"], _number_in(5, 999), exclude=["AGIRLIK"]),
    _rule("fuel_type", ["YAKIT", "re:P[^A-Z0-9]*3[^A-Z0-9]*\\)"], _fuel),
    _rule("color", ["RENGI", "RENK"], _color),
    _rule("body_type", ["re:D[^A-Z0-9]*5[^A-Z0-9]*\\)?[^A-Z0-9]*C[I1]N", "ARAC CINSI"], _body),
]


def _match_label(text: str) -> tuple[LabelRule, re.Match] | None:
    upper = ascii_upper(text)
    for rule in LABEL_RULES:
        match = rule.pattern.search(upper)
        if not match:
            continue
        if rule.exclude and rule.exclude.search(upper):
            continue
        return rule, match
    return None


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #

Candidate = tuple[object, float, str]  # (value, score, source)


def _candidates_from_boxes(boxes: list[OcrBox]) -> dict[str, list[Candidate]]:
    found: dict[str, list[Candidate]] = defaultdict(list)
    labels: list[tuple[OcrBox, LabelRule, re.Match]] = []

    # Identify all recognized field labels before evaluating neighboring OCR boxes.
    for box in boxes:
        if matched := _match_label(box.text):
            labels.append((box, *matched))
    label_ids = {id(box) for box, _, _ in labels}

    for box, rule, match in labels:
        # 1) Text remaining in the same box as the field label.
        upper = ascii_upper(box.text)
        remainder = box.text[len(upper[:match.end()]):]
        if rule.field == "vin":
            remainder = re.sub(r"^\W*\(?\s*V\s*[I1]\s*N\s*\)?", "", ascii_upper(remainder))
        options: list[tuple[str, float]] = [(remainder, 1.0)]

        # 2) Check boxes to the right and below; the next label defines the column boundary.
        column_limit = min(
            (other.x0 for other, _, _ in labels
             if other is not box and other.x0 > box.x1 - 2 and abs(other.cy - box.cy) < 2.0 * box.h),
            default=float("inf"),
        )
        neighbours = []
        for other in boxes:
            if id(other) in label_ids or other is box or other.x0 >= column_limit - 2:
                continue
            same_row = abs(other.cy - box.cy) < 0.8 * box.h and other.x0 > box.x0
            below = box.cy < other.y0 < box.y1 + 1.8 * box.h and other.x1 > box.x0 - 1.5 * box.h
            if same_row:
                neighbours.append((0, other.x0, other))
            elif below:
                neighbours.append((1, other.y0, other))
        for rank, _, other in sorted(neighbours, key=lambda item: (item[0], item[1])):
            options.append((other.text, other.conf * (0.95 if rank == 0 else 0.85)))

        for text, weight in options:
            if not text or not text.strip():
                continue
            result = rule.validator(text)
            if result:
                value, quality = result
                found[rule.field].append((value, quality * weight * max(box.conf, 0.5), "etiket"))
                break
    return found


def _global_candidates(text: str, boxes: list[OcrBox]) -> dict[str, list[Candidate]]:
    """Search the full OCR text for field-specific patterns when labels are unavailable."""
    found: dict[str, list[Candidate]] = defaultdict(list)
    for box in boxes:
        if result := find_vin(box.text):
            found["vin"].append((result[0], result[1] * box.conf * 0.8, "metin"))
    if result := find_vin(text):
        found["vin"].append((result[0], result[1] * 0.5, "metin"))

    for box in boxes:
        stripped = compact(box.text)
        # Ignore dotted text such as "1.0 TCe 100" to avoid treating engine specifications as plates.
        if not re.search(r"[.,]", box.text) and _PLATE.fullmatch(stripped) and (result := _plate(stripped)):
            found["plate"].append((result[0], 0.6 * box.conf, "metin"))
        if result := _vehicle_class(box.text):
            if compact(box.text) == result[0]:
                found["vehicle_class"].append((result[0], 0.5 * box.conf, "metin"))

    # Collect detected dates in document reading order.
    dates = []
    for box in sorted(boxes, key=lambda b: (b.cy, b.x0)):
        if result := _date(box.text):
            dates.append(result[0])
    if dates:
        found["first_registration_date"].append((min(dates), 0.4, "metin"))
        if len(set(dates)) > 1:
            found["registration_date"].append((max(dates), 0.4, "metin"))

    for field, parser in (("fuel_type", _fuel), ("color", _color), ("brand", _brand), ("body_type", _body)):
        if result := parser(text):
            found[field].append((result[0], result[1] * 0.5, "metin"))
    return found


def _vote_vin(candidates: list[Candidate]) -> tuple[str, float] | None:
    vins = [(str(v), s) for v, s, _ in candidates if isinstance(v, str) and len(v) == 17]
    if not vins:
        return None

    # Perform weighted character-by-character voting; fall back to the highest-scoring VIN if needed.
    voted = ""
    for i in range(17):
        weights: Counter = Counter()
        for vin, score in vins:
            weights[vin[i]] += score
        voted += weights.most_common(1)[0][0]
    totals: dict[str, float] = defaultdict(float)
    for vin, score in vins:
        totals[vin] += score
    best_vin, best_score = max(totals.items(), key=lambda item: item[1])
    if voted != best_vin and VIN_PATTERN.fullmatch(voted) and totals.get(voted, 0) >= best_score * 0.8:
        return voted, totals.get(voted, best_score)
    return best_vin, best_score


def parse_registration(ocr: OcrResult) -> RegistrationData:
    """Build a RegistrationData object from OCR results."""
    pooled: dict[str, list[Candidate]] = defaultdict(list)

    # Aggregate field candidates from all available OCR passes.
    for ocr_pass in ocr.passes:
        for field, items in _candidates_from_boxes(ocr_pass.boxes).items():
            pooled[field].extend(items)
        for field, items in _global_candidates("\n".join(b.text for b in ocr_pass.boxes), ocr_pass.boxes).items():
            pooled[field].extend(items)
    data = RegistrationData(ocr_engines=list(ocr.engines))
    pass_count = max(1, len(ocr.passes))
    for field, items in pooled.items():
        if not items:
            continue
        if field == "vin":
            # Use character-level voting to reduce errors caused by inconsistent OCR readings.
            chosen = _vote_vin(items)
            if not chosen:
                continue
            value, score = chosen
            source = "etiket" if any(s == "etiket" for v, _, s in items if v == value) else "metin"
        else:
            totals: dict[object, float] = defaultdict(float)
            sources: dict[object, str] = {}
            for value, score, source in items:
                totals[value] += score
                if sources.get(value) != "etiket":
                    sources[value] = source
            value, score = max(totals.items(), key=lambda item: item[1])
            source = sources[value]
        setattr(data, field, value)
        data.field_confidence[field] = round(min(1.0, score / pass_count), 2)
        data.field_source[field] = source

    # Apply fallback extraction for fields that could not be identified directly.
    if not data.brand and (brand := brand_from_vin(data.vin)):
        data.brand = brand
        data.field_confidence["brand"] = 0.6
        data.field_source["brand"] = "vin-üretici-kodu"
    if data.vin:
        data.vin_check_digit_valid = has_valid_check_digit(data.vin)
    if data.engine_number and (code := _engine_code_from_number(data.engine_number)):
        data.engine_code = code
        data.field_confidence["engine_code"] = round(
            data.field_confidence.get("engine_number", 0.5) * 0.85, 2
        )
        data.field_source["engine_code"] = "motor-numarasından-türetildi"
    data.refresh_missing()
    return data
