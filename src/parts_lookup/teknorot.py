"""Teknorot ön takım kataloğu bağdaştırıcısı (https://www.teknorot.com/katalog/).

Katalog sayfası arka planda düz bir JSON API kullanır (tarayıcı gerekmez):

    GET  /api/?lang=tr&brand=<marka>&group=all                    -> modeller
    GET  /api/?lang=tr&brand=<marka>&group=all&model=<model>      -> yıl & şasi tipleri
    GET  /api/?lang=tr&brand=..&model=..&year=<yıl-şasi>          -> genkey (arama anahtarı)
    POST /api/?get=products&lang=tr&key=<genkey>                  -> ürünler (DataTables biçimi)

Her ürün Teknorot kodu, ürün grubu (Rotbaşı, Rot Mili, Rotil, Salıncak…), konum, araç başına
adet, OEM numaraları ve diğer markalardaki çapraz kodlarla gelir. Bu, projenin
"OEM -> çapraz referans" adımı için doğrudan veri sağlar.

Model eşleştirmede ruhsattaki ticari ad (ör. EGEA) ve tipi (ör. 356 = Teknorot'taki şasi
kodu) kullanılır. Sonuçlar 7 gün önbellekte tutulur.
"""

from __future__ import annotations

import html
import re
import unicodedata
from datetime import date
from typing import Any, Callable

import httpx

from src.parts_lookup.source_cache import cache_get, cache_set

API_URL = "https://www.teknorot.com/api/"
PRODUCT_URL = "https://www.teknorot.com/urun/{alias}/"
USER_AGENT = "AutoPartsAI/0.1 (akademik prototip)"
CACHE_TTL_DAYS = 7

BRAND_ALIASES = {
    "VW": "volkswagen", "VOLKSWAGEN": "volkswagen", "MERCEDES-BENZ": "mercedes-benz",
    "MERCEDES": "mercedes-benz", "SKODA": "skoda", "ŠKODA": "skoda", "CITROËN": "citroen",
}

GetJson = Callable[[dict[str, str]], dict[str, Any]]
PostJson = Callable[[dict[str, str], dict[str, str]], dict[str, Any]]


class TeknorotUnavailable(RuntimeError):
    pass


def _get(params: dict[str, str]) -> dict[str, Any]:
    try:
        response = httpx.get(API_URL, params=params, headers={"User-Agent": USER_AGENT}, timeout=20)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise TeknorotUnavailable(f"Teknorot kataloğuna ulaşılamıyor: {error}") from error


def _post(params: dict[str, str], data: dict[str, str]) -> dict[str, Any]:
    try:
        response = httpx.post(API_URL, params=params, data=data, headers={"User-Agent": USER_AGENT}, timeout=20)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise TeknorotUnavailable(f"Teknorot kataloğuna ulaşılamıyor: {error}") from error


def slug(text: str) -> str:
    text = text.replace("ı", "i").replace("İ", "I")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def parse_year_range(text: str) -> tuple[int | None, int | None]:
    """'2015-' -> (2015, None); '2013-2019' -> (2013, 2019); '2008' -> (2008, 2008)."""
    years = re.findall(r"(?:19|20)\d{2}", text or "")
    if not years:
        return None, None
    start = int(years[0])
    if len(years) > 1:
        return start, int(years[1])
    return (start, None) if "-" in text else (start, start)


def pick_model(models: list[dict[str, Any]], candidates: list[str]) -> dict[str, Any] | None:
    """Ruhsat/Bosch model adlarını Teknorot model listesiyle eşleştirir (önce tam, sonra kısmi)."""
    by_alias = {m["alias"]: m for m in models}
    for candidate in candidates:
        key = slug(candidate)
        if key in by_alias:
            return by_alias[key]
    for candidate in candidates:
        key = slug(candidate)
        if not key:
            continue
        # "GOLF VI" -> "golf"; "FIAT EGEA" -> "egea" gibi kısmi eşleşmeler
        matches = [m for m in models if m["alias"] in key.split("-") or key.startswith(m["alias"] + "-")]
        if matches:
            return max(matches, key=lambda m: len(m["alias"]))
    return None


def pick_years(years: list[dict[str, Any]], model_year: int | None, body_code: str | None) -> list[dict[str, Any]]:
    """Model yılını kapsayan yıl/şasi kayıtlarını seçer; ruhsattaki tip (şasi kodu) eşleşirse onu öne alır."""
    current = date.today().year
    fitting = []
    for entry in years:
        start, end = parse_year_range(str(entry.get("year") or entry.get("name") or ""))
        if model_year and start and not (start <= model_year <= (end or current)):
            continue
        fitting.append(entry)
    if body_code:
        code = slug(body_code)
        exact = [e for e in fitting if slug(str(e.get("body_code", ""))) == code]
        if exact:
            return exact
    return fitting


def _split(value: str | None) -> list[str]:
    return [x.strip() for x in (value or "").split(",") if x.strip() and x.strip() != "-"]


def _product(row: dict[str, Any]) -> dict[str, Any]:
    data = row.get("data") or {}
    return {
        "id": data.get("id"),
        "group": data.get("group"),
        "description": data.get("part_description"),
        "position": data.get("position"),
        "qty_per_vehicle": data.get("qty_per_vehicle"),
        "year": data.get("year"),
        "notes": html.unescape(data.get("notes") or "") or None,
        "oem": _split(data.get("oem")),
        "cross_codes": _split(data.get("cross_code")),
        "order": data.get("custom_order_by") or "",
        "url": PRODUCT_URL.format(alias=data.get("alias") or slug(data.get("id") or "")),
    }


def lookup_front_axle(
    brand: str,
    model_candidates: list[str],
    model_year: int | None = None,
    body_code: str | None = None,
    get: GetJson = _get,
    post: PostJson = _post,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Araç için Teknorot ön takım ürünlerini döndürür."""
    brand_alias = BRAND_ALIASES.get(brand.strip().upper(), slug(brand))
    cache_key = f"{brand_alias}|{'/'.join(model_candidates)}|{model_year}|{body_code}"
    if use_cache and (cached := cache_get("teknorot", cache_key)):
        return {**cached, "cache_hit": True}

    base = {"source": "teknorot", "query": {"brand": brand_alias, "models": model_candidates,
                                             "year": model_year, "body_code": body_code}}
    brand_data = get({"lang": "tr", "brand": brand_alias, "group": "all"})
    models = brand_data.get("models") or []
    if not models:
        return {**base, "status": "not_found", "notice": f"Teknorot kataloğunda '{brand}' markası bulunamadı."}
    model = pick_model(models, [c for c in model_candidates if c])
    if not model:
        return {**base, "status": "not_found",
                "notice": f"Teknorot'ta model eşleşmedi ({', '.join(model_candidates) or 'model bilinmiyor'})."}

    model_data = get({"lang": "tr", "brand": brand_alias, "group": "all", "model": model["alias"]})
    years = pick_years(model_data.get("years") or [], model_year, body_code)
    if not years:
        return {**base, "status": "not_found", "model": model["name"],
                "notice": f"Teknorot'ta {model['name']} için {model_year} yılına uyan kayıt yok."}

    products: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in years[:4]:
        keyed = get({"lang": "tr", "brand": brand_alias, "group": "all", "model": model["alias"],
                     "year": entry["alias"]})
        genkey = keyed.get("genkey")
        if not genkey:
            continue
        rows = post({"get": "products", "lang": "tr", "key": genkey},
                    {"draw": "1", "start": "0", "length": "300"}).get("data") or []
        for row in rows:
            product = _product(row)
            if product["id"] and product["id"] not in seen:
                seen.add(product["id"])
                products.append(product)

    products.sort(key=lambda p: (p["order"], p["position"] or "", p["id"]))
    result = {
        **base,
        "status": "ok" if products else "not_found",
        "model": model["name"],
        "years": [e.get("name") for e in years[:4]],
        "body_code_matched": bool(body_code) and any(slug(str(e.get("body_code", ""))) == slug(body_code)
                                                     for e in years),
        "products": products,
        "notice": None if products else "Teknorot'ta bu araç için ürün bulunamadı.",
    }
    if products:
        cache_set("teknorot", cache_key, result, CACHE_TTL_DAYS)
    return result
