"""Niken "Ampulümü Bul" bağdaştırıcısı: araç için konum bazında ampul tipleri.

Niken'in sayfası marka -> model (kasa tipiyle, ör. "Passat Sedan") -> yıl aralığı seçtirir
ve ampul tablosunu düz HTTP isteklerle döndürür (tarayıcı gerekmez):
    get_models.php?marka=...  /  get_years.php?marka=...&model=...  /  get_bulbs.php?...&yil=...

Bosch'un araç adı (ör. "VW (Volkswagen) Passat 1.6 TDI Variant • 2014 - 2018 • 88kW • DCXA")
Niken'in marka/model/yıl seçeneklerine çevrilir. Kasa tipi bilinmiyorsa uygun kasaların
hepsi sorgulanır; ampuller aynıysa tek sonuç, farklıysa seçenekler döner.
Sonuçlar SQLite'ta 30 gün saklanır; aynı araç için Niken'e tekrar gidilmez.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

BASE_URL = "https://niken.com.tr/nikenampulumubul/"
USER_AGENT = "AutoPartsAI/0.1 (akademik prototip)"
CACHE_TTL_DAYS = 30
PROJECT_ROOT = Path(__file__).resolve().parents[2]

BRAND_ALIASES = {
    "VW": "VOLKSWAGEN",
    "VOLKSWAGEN": "VOLKSWAGEN",
    "MERCEDES": "MERCEDES BENZ",
    "MERCEDES-BENZ": "MERCEDES BENZ",
    "ŠKODA": "SKODA",
    "CITROËN": "CITROEN",
    "ALFA": "ALFA ROMEO",
    "LAND": "LAND ROVER",
}

# Bosch model adındaki kasa ifadeleri -> Niken kasa adı
BODY_KEYWORDS = {
    "variant": "Station Wagon", "avant": "Station Wagon", "kombi": "Station Wagon", "combi": "Station Wagon",
    "estate": "Station Wagon", "touring": "Station Wagon", "sw": "Station Wagon", "sportswagon": "Station Wagon",
    "break": "Station Wagon", "grandtour": "Station Wagon", "wagon": "Station Wagon",
    "sedan": "Sedan", "limuzin": "Sedan", "limousine": "Sedan", "saloon": "Sedan",
    "hatchback": "Hatchback", "sportback": "Hatchback",
    "coupe": "Coupe", "coupé": "Coupe",
    "cabrio": "Convertible", "cabriolet": "Convertible", "convertible": "Convertible",
    "van": "Van", "kasten": "Van",
}
NIKEN_BODIES = ("Station Wagon", "Chassis Cab", "Sedan", "Hatchback", "Coupe", "Convertible", "Van",
                "MPV", "SUV", "Pickup")

Fetcher = Callable[[str, dict[str, str]], str]


class NikenUnavailable(RuntimeError):
    """Niken sayfasına ulaşılamadığında oluşur."""


# --------------------------------------------------------------------------- HTTP

def _http_get(path: str, params: dict[str, str]) -> str:
    try:
        response = httpx.get(
            BASE_URL + path,
            params=params,
            headers={"User-Agent": USER_AGENT, "X-Requested-With": "XMLHttpRequest"},
            timeout=15,
        )
        response.raise_for_status()
        return response.text
    except httpx.HTTPError as error:
        raise NikenUnavailable(f"Niken ampul sayfasına ulaşılamıyor: {error}") from error


def _options(fragment: str) -> list[str]:
    return [html.unescape(v) for v in re.findall(r"<option value='([^']*)'", fragment)]


# --------------------------------------------------------------------------- Ayrıştırma

def parse_bosch_vehicle(name: str) -> dict[str, Any]:
    """'VW (Volkswagen) Passat 1.6 TDI Variant • 2014 - 2018 • 88kW • DCXA' -> parçalar."""
    parts = [p.strip() for p in re.split(r"\s*[•·]\s*", name) if p.strip()]
    head = parts[0] if parts else name
    brand_match = re.match(r"^(\S+)(?:\s*\(([^)]+)\))?\s+(.*)$", head)
    if brand_match:
        brand_raw = (brand_match.group(2) or brand_match.group(1)).strip()
        model_text = brand_match.group(3).strip()
    else:
        brand_raw, model_text = head.split(" ", 1)[0], head
    years = re.search(r"((?:19|20)\d{2})\s*-\s*((?:19|20)\d{2})?", name)
    words = model_text.split()
    # Model adı: hacim / motor bilgisinden (ör. "1.6") önceki kelimeler
    base_words = []
    for word in words:
        if re.match(r"^\d+(?:[.,]\d)?$", word) or word.lower() in BODY_KEYWORDS:
            break
        base_words.append(word)
    body = next((BODY_KEYWORDS[w.lower()] for w in words if w.lower() in BODY_KEYWORDS), None)
    return {
        "brand": brand_raw,
        "model": " ".join(base_words) or (words[0] if words else ""),
        "body": body,
        "year_from": int(years.group(1)) if years else None,
        "year_to": int(years.group(2)) if years and years.group(2) else None,
    }


def niken_brand(brand: str) -> str:
    upper = brand.strip().upper()
    return BRAND_ALIASES.get(upper, BRAND_ALIASES.get(upper.split()[0], upper))


def _model_base_and_body(niken_model: str) -> tuple[str, str | None]:
    for body in NIKEN_BODIES:
        if niken_model.endswith(" " + body):
            return niken_model[: -len(body) - 1], body
    return niken_model, None


def match_models(available: list[str], model: str, body: str | None) -> list[str]:
    """Bosch model adına uyan Niken modellerini döndürür (kasa biliniyorsa tek sonuç)."""
    target = model.casefold().replace("-", " ")
    same_base = [m for m in available if _model_base_and_body(m)[0].casefold().replace("-", " ") == target]
    if body:
        exact = [m for m in same_base if _model_base_and_body(m)[1] == body]
        if exact:
            return exact
    return same_base


def _parse_year(token: str, is_end: bool) -> float | None:
    token = token.strip()
    if not token:
        return None
    month, _, year = token.partition("/")
    if not year:
        year, month = month, "12" if is_end else "01"
    value = int(year)
    if value < 100:
        value += 1900 if value >= 50 else 2000
    return value + (int(month) - 1) / 12


def pick_year_range(ranges: list[str], year: int) -> str | None:
    """'11/10 - 07/2014', '08/2014 - ' gibi aralıklardan yılı içereni seçer."""
    best = None
    for raw in ranges:
        start_s, _, end_s = raw.partition("-")
        start = _parse_year(start_s, False)
        end = _parse_year(end_s, True) or 9999
        if start is None:
            continue
        if start <= year + 0.99 and year <= end:
            # Yıl iki aralıkla kesişiyorsa yılın büyük kısmını kapsayanı tercih et
            overlap = min(end, year + 1) - max(start, year)
            if best is None or overlap > best[0]:
                best = (overlap, raw)
    return best[1] if best else None


def parse_bulbs(fragment: str) -> list[dict[str, str]]:
    rows = re.findall(
        r'<td width="200px;">([^<]+)</td>\s*<td style="width:200px">(?:<a href="([^"]*)"[^>]*>([^<]*)</a>)?\s*</td>',
        fragment,
    )
    bulbs = []
    for position, url, bulb in rows:
        bulb = html.unescape(bulb).strip()
        if bulb:
            bulbs.append({"position": html.unescape(position).strip(), "bulb": bulb, "shop_url": html.unescape(url)})
    return bulbs


# --------------------------------------------------------------------------- Önbellek

def _cache_db() -> Path:
    return Path(os.getenv("AUTOPARTS_CACHE_DB", str(PROJECT_ROOT / "data" / "autoparts_cache.sqlite3")))


def _cache(key: str, value: dict | None = None) -> dict | None:
    path = _cache_db()
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    with sqlite3.connect(path, timeout=10) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS niken_cache (key TEXT PRIMARY KEY, result_json TEXT NOT NULL, expires_at TEXT NOT NULL)"
        )
        now = datetime.now(timezone.utc)
        if value is None:
            row = conn.execute("SELECT result_json, expires_at FROM niken_cache WHERE key = ?", (digest,)).fetchone()
            if row and datetime.fromisoformat(row[1]) > now:
                return json.loads(row[0])
            return None
        conn.execute(
            "INSERT OR REPLACE INTO niken_cache (key, result_json, expires_at) VALUES (?, ?, ?)",
            (digest, json.dumps(value, ensure_ascii=False), (now + timedelta(days=CACHE_TTL_DAYS)).isoformat()),
        )
    return value


# --------------------------------------------------------------------------- Ana akış

def lookup_bulbs(
    vehicle_name: str,
    year: int | None = None,
    body: str | None = None,
    fetch: Fetcher = _http_get,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Bosch araç adından Niken ampul tablosunu getirir."""
    parsed = parse_bosch_vehicle(vehicle_name)
    year = year or parsed["year_from"]
    body = body or parsed["body"]
    brand = niken_brand(parsed["brand"])
    base = {"source": "niken", "query": {"brand": brand, "model": parsed["model"], "body": body, "year": year}}
    if not year:
        return {**base, "status": "not_found", "notice": "Ampul araması için model yılı gerekli."}

    cache_key = f"{brand}|{parsed['model']}|{body}|{year}".casefold()
    if use_cache and (cached := _cache(cache_key)):
        return {**cached, "cache_hit": True}

    models = match_models(_options(fetch("get_models.php", {"marka": brand})), parsed["model"], body)
    if not models:
        return {**base, "status": "not_found", "notice": f"Niken listesinde '{brand} {parsed['model']}' bulunamadı."}

    variants = []
    for model in models[:4]:
        year_range = pick_year_range(_options(fetch("get_years.php", {"marka": brand, "model": model})), year)
        if not year_range:
            continue
        bulbs = parse_bulbs(fetch("get_bulbs.php", {"marka": brand, "model": model, "yil": year_range}))
        if bulbs:
            variants.append({"model": model, "year_range": year_range.strip(), "bulbs": bulbs})

    if not variants:
        return {**base, "status": "not_found", "notice": f"{year} yılı için Niken'de ampul bilgisi bulunamadı."}

    distinct = {json.dumps(v["bulbs"], sort_keys=True) for v in variants}
    if len(distinct) == 1:
        result = {
            **base,
            "status": "ok",
            "model": " / ".join(v["model"] for v in variants),
            "year_range": variants[0]["year_range"],
            "bulbs": variants[0]["bulbs"],
        }
    else:
        result = {
            **base,
            "status": "ambiguous",
            "variants": variants,
            "notice": "Kasa tipine göre ampuller farklı; aracın kasa tipini seçin.",
        }
    if use_cache:
        _cache(cache_key, result)
    return {**result, "cache_hit": False}
