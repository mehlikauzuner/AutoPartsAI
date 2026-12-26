"""Bosch'un döndürdüğü araç sürümlerini ruhsat bilgileriyle puanlar.

Ruhsattan gelen ipuçları: motor kodu (motor numarasının harf öneki), motor gücü (kW),
silindir hacmi (cm³), yakıt cinsi ve model yılı. Her sürüm adı bu ipuçlarıyla
karşılaştırılır; uyan bilgi puan kazandırır, çelişen bilgi puan düşürür.

Otomatik seçim yalnızca güçlü bir kanıt (motor kodu veya kW) eşleştiğinde ve
en iyi aday ikinciden açıkça öndeyse yapılır; aksi hâlde seçim kullanıcıya bırakılır.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

# Ağırlıklar: güçlü kanıtlar (motor kodu, kW) seçimi belirler.
WEIGHTS = {"engine_code": 5, "power_kw": 4, "displacement": 2, "fuel": 1, "year": 1}
PENALTIES = {"engine_code": -3, "power_kw": -4, "displacement": -2, "fuel": -2, "year": -2}
AUTO_PICK_MIN_SCORE = 4   # en az bir güçlü kanıt
AUTO_PICK_MIN_MARGIN = 2  # ikinci adaydan bu kadar önde olmalı
KW_TOLERANCE = 2
PS_TO_KW = 0.7355

DIESEL_TOKENS = ("tdi", "dci", "cdi", "hdi", "tdci", "crdi", "jtd", "multijet", "bluehdi", "diesel", "dizel", "d4d")
PETROL_TOKENS = ("tsi", "tfsi", "tce", "mpi", "fsi", "gti", "vvt", "benzin", "petrol", "ecoboost", "puretech")

_KW = re.compile(r"(\d{2,3})\s*kw\b", re.IGNORECASE)
_PS = re.compile(r"(\d{2,3})\s*(?:ps|hp|bg|cv)\b", re.IGNORECASE)
_LITERS = re.compile(r"(?<![\d.])(\d\.\d)(?![\d])")
_YEARS = re.compile(r"(?:\d{2}\.)?((?:19|20)\d{2})\s*[-–]\s*(?:(?:\d{2}\.)?((?:19|20)\d{2}))?")
_CODE = re.compile(r"\b([A-Z]{3,4}\d?)\b")
# Sürüm adlarında motor kodu sanılmaması gereken büyük harfli kelimeler
_NOT_CODES = {"TDI", "TSI", "TFSI", "FSI", "MPI", "GTI", "DCI", "CDI", "HDI", "TCE", "LPG", "CNG",
              "AWD", "FWD", "RWD", "VW", "BMW", "AMG", "TDCI", "CRDI", "JTD", "SUV", "VAN", "KW", "PS",
              "FIAT", "MAXI"}


@dataclass
class RankedCandidate:
    name: str
    score: int = 0
    strong_match: bool = False
    reasons: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _fuel_of(text: str) -> str | None:
    low = text.casefold()
    if "hybrid" in low or "hibrit" in low:
        return "hybrid"
    if "lpg" in low:
        return "lpg"
    if any(re.search(rf"\b{t}\b", low) for t in DIESEL_TOKENS):
        return "dizel"
    if any(re.search(rf"\b{t}\b", low) for t in PETROL_TOKENS):
        return "benzin"
    return None


def _hint_fuel(value: Any) -> str | None:
    if not value:
        return None
    low = str(value).replace("İ", "I").replace("ı", "i").lower()
    if "hib" in low or "hyb" in low:
        return "hybrid"
    if "lpg" in low:
        return "lpg"
    if "diz" in low or "dies" in low or "motorin" in low:
        return "dizel"
    if "benz" in low or "petrol" in low:
        return "benzin"
    return None


def _candidate_kw(name: str) -> list[int]:
    values = [int(m) for m in _KW.findall(name)]
    if not values:
        values = [round(int(m) * PS_TO_KW) for m in _PS.findall(name)]
    return values


def _hint_liters(hints: dict[str, Any]) -> str | None:
    cc = hints.get("displacement_cc")
    if cc:
        try:
            return format(round(int(cc) / 1000, 1), ".1f")
        except (TypeError, ValueError):
            return None
    engine = str(hints.get("engine") or "")
    match = _LITERS.search(engine)
    return match.group(1) if match else None


def score_candidate(name: str, hints: dict[str, Any]) -> RankedCandidate:
    ranked = RankedCandidate(name=name)

    def hit(key: str, reason: str) -> None:
        ranked.score += WEIGHTS[key]
        ranked.reasons.append(reason)
        if key in ("engine_code", "power_kw"):
            ranked.strong_match = True

    def miss(key: str, reason: str) -> None:
        ranked.score += PENALTIES[key]
        ranked.conflicts.append(reason)

    # Motor kodu: ruhsattaki motor numarası öneki (ör. DCX) Bosch'taki koda (ör. DCXA) uyar mı?
    code = (hints.get("engine_code") or "").strip().upper()
    if code:
        upper_name = name.upper()
        # Catalog engine identifiers often contain digits in the middle (F1AE0481D),
        # so the word-only code regex misses them. Match the registration prefix directly.
        if re.search(rf"(?<![A-Z0-9]){re.escape(code)}[A-Z0-9]*", upper_name):
            hit("engine_code", f"motor kodu {code}")
        else:
            codes = [c for c in _CODE.findall(upper_name) if c not in _NOT_CODES]
            if codes:
                miss("engine_code", f"motor kodu {code} ≠ {', '.join(codes)}")

    # Motor gücü (kW)
    kw = hints.get("power_kw")
    if kw:
        cand_kw = _candidate_kw(name)
        if cand_kw:
            if any(abs(int(kw) - c) <= KW_TOLERANCE for c in cand_kw):
                hit("power_kw", f"{kw} kW")
            else:
                miss("power_kw", f"{kw} kW ≠ {cand_kw[0]} kW")

    # Silindir hacmi (litre)
    liters = _hint_liters(hints)
    if liters:
        cand_liters = _LITERS.findall(name)
        if cand_liters:
            if liters in cand_liters:
                hit("displacement", f"{liters} L")
            else:
                miss("displacement", f"{liters} L ≠ {cand_liters[0]} L")

    # Yakıt
    hint_fuel = _hint_fuel(hints.get("fuel_type"))
    cand_fuel = _fuel_of(name)
    if hint_fuel and cand_fuel:
        if hint_fuel == cand_fuel:
            hit("fuel", hint_fuel)
        else:
            miss("fuel", f"{hint_fuel} ≠ {cand_fuel}")

    # Model yılı, sürümün üretim aralığında mı?
    year = hints.get("year")
    if year:
        span = _YEARS.search(name)
        if span:
            start = int(span.group(1))
            end = int(span.group(2)) if span.group(2) else 9999
            if start - 1 <= int(year) <= end + 1:
                hit("year", f"{year} yılı aralıkta")
            else:
                miss("year", f"{year} yılı {start}–{span.group(2) or '…'} dışında")

    return ranked


def rank_candidates(candidates: list[str], hints: dict[str, Any] | None) -> list[RankedCandidate]:
    """Adayları puana göre sıralar (Bosch'un orijinal sırası eşitlikte korunur)."""
    hints = hints or {}
    scored = [score_candidate(name, hints) for name in candidates]
    order = {name: i for i, name in enumerate(candidates)}
    return sorted(scored, key=lambda r: (-r.score, order[r.name]))


def auto_pick(ranked: list[RankedCandidate]) -> RankedCandidate | None:
    """Kanıt yeterince güçlü ve tek bir aday açıkça öndeyse onu döndürür."""
    if not ranked:
        return None
    best = ranked[0]
    if not best.strong_match or best.score < AUTO_PICK_MIN_SCORE:
        return None
    if len(ranked) > 1 and best.score - ranked[1].score < AUTO_PICK_MIN_MARGIN:
        return None
    return best


def exact_model_candidate(candidates: list[str], model: str | None) -> str | None:
    """Ruhsattaki tam model adı Bosch adaylarından yalnızca birine uyuyorsa onu seç."""
    if not model or len(model.strip()) < 6:
        return None

    def normalize(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()

    needle = normalize(model)
    if not needle:
        return None
    matches = [name for name in candidates if needle in normalize(name)]
    return matches[0] if len(matches) == 1 else None


def has_hints(hints: dict[str, Any] | None) -> bool:
    return bool(hints) and any(
        hints.get(k) for k in ("model", "engine_code", "power_kw", "displacement_cc", "engine", "fuel_type", "year")
    )
