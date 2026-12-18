"""Çapraz referans (muadil parça) bağdaştırıcıları.

Bir parça numarasından (Bosch, OEM veya başka bir marka) diğer markalardaki karşılığını bulur:

* ZF Aftermarket (TRW, Lemförder, Sachs…): katalog sayfasının JSON uç noktası
  `functions/controller/opc/getArticlesForSearch`, "X-Requested-With" başlığı ister.
* Brembo: `catalogue/code?code=...` sayfası sonuçları sunucu tarafında HTML olarak verir.
* Teknorot: katalog API'sinde OEM / çapraz kod araması.

Sonuçlar 30 gün önbellekte tutulur; aynı numara için siteye tekrar gidilmez.
"""

from __future__ import annotations

import html as html_lib
import re
from typing import Any, Callable

import httpx

from src.parts_lookup.source_cache import cache_get, cache_set

USER_AGENT = "AutoPartsAI/0.1 (akademik prototip)"
CACHE_TTL_DAYS = 30

ZF_API = "https://aftermarket.zf.com/functions/controller/opc/getArticlesForSearch"
ZF_ARTICLE_URL = ("https://aftermarket.zf.com/tr/aftermarket-portali/katalogumuz/aracla-arama/"
                  "#/article/{article}?languageID=23&brandID={brand}&countryID=TR")
ZF_BRAND_IDS = ("14", "22", "32", "35", "68", "126", "161", "294", "8888")
BREMBO_URL = "https://www.bremboparts.com/europe/en/catalogue/code"
TEKNOROT_API = "https://www.teknorot.com/api/"

Fetch = Callable[..., Any]


class CrossRefUnavailable(RuntimeError):
    pass


def clean_code(code: str) -> str:
    """'0 986 424 042' -> '0986424042' (sitelerin aradığı biçim)."""
    return re.sub(r"[^A-Za-z0-9]", "", code or "").upper()


def _cached(provider: str, code: str, fetch_fn: Callable[[], list[dict[str, Any]]], use_cache: bool):
    key = clean_code(code)
    if use_cache:
        cached = cache_get(provider, key)
        if cached is not None:
            return cached
    result = fetch_fn()
    cache_set(provider, key, result, CACHE_TTL_DAYS)
    return result


# --------------------------------------------------------------------------- ZF / TRW

def _zf_get(code: str) -> dict[str, Any]:
    params = [("languageID", "23"), *[("brandIDs", b) for b in ZF_BRAND_IDS], ("countryID", "TR"),
              ("searchText", code), ("sort", "1"), ("sortField", "1"), ("count", "20"), ("page", "0")]
    try:
        response = httpx.get(ZF_API, params=params, timeout=20, headers={
            "User-Agent": USER_AGENT, "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise CrossRefUnavailable(f"ZF kataloğuna ulaşılamıyor: {error}") from error


def parse_zf(data: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for article in data.get("content") or []:
        specs = []
        for criteria in article.get("articleCriterias") or []:
            if criteria.get("criteriaID") in (190, 836):  # onay işareti / ek bilgi: kalabalık yapmasın
                continue
            values = ", ".join(criteria.get("values") or [])
            if values:
                specs.append(f"{criteria.get('name')}: {values}")
        items.append({
            "brand": article.get("brandName"),
            "code": article.get("articleID"),
            "name": article.get("name"),
            "specs": specs[:4],
            "url": ZF_ARTICLE_URL.format(article=str(article.get("articleID", "")).replace(" ", "+"),
                                         brand=article.get("brandID")),
        })
    return items


def zf_cross(code: str, fetch: Fetch = _zf_get, use_cache: bool = True) -> list[dict[str, Any]]:
    """Bir parça numarasının ZF markalarındaki (TRW, Lemförder…) karşılıkları."""
    return _cached("zf", code, lambda: parse_zf(fetch(clean_code(code))), use_cache)


# --------------------------------------------------------------------------- Brembo

def _brembo_get(code: str) -> str:
    try:
        response = httpx.get(BREMBO_URL, params={"code": code}, timeout=20, follow_redirects=True,
                             headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
        if response.status_code == 404:
            return ""
        response.raise_for_status()
        return response.text
    except httpx.HTTPError as error:
        raise CrossRefUnavailable(f"Brembo kataloğuna ulaşılamıyor: {error}") from error


def parse_brembo(page: str) -> list[dict[str, Any]]:
    """Brembo kod arama sayfasındaki ürün gruplarını (Brake pads, Brake discs…) okur."""
    items = []
    seen = set()
    for block in page.split('<div class="products-group">')[1:]:
        title = re.search(r'<h2 class="label">(.*?)</h2>', block, re.S)
        group = html_lib.unescape(title.group(1)).strip() if title else ""
        for match in re.finditer(r"setIsDetail\('([^']+)'\)", block):
            code = html_lib.unescape(match.group(1)).strip()
            if code in seen:
                continue
            seen.add(code)
            after = block[match.end(): match.end() + 1500]
            line = re.search(r'<div class="type">\s*<span class="label">([^<]+)</span>', after)
            items.append({
                "brand": "Brembo",
                "code": code,
                "name": group,
                "specs": [f"Seri: {line.group(1).strip()}"] if line else [],
                "url": f"{BREMBO_URL}?code={clean_code(code)}",
            })
    return items


def brembo_cross(code: str, fetch: Fetch = _brembo_get, use_cache: bool = True) -> list[dict[str, Any]]:
    """Bir parça numarasının (Bosch, OEM…) Brembo karşılıkları."""
    return _cached("brembo", code, lambda: parse_brembo(fetch(clean_code(code))), use_cache)


# --------------------------------------------------------------------------- Teknorot

def _teknorot_post(kind: str, code: str) -> dict[str, Any]:
    try:
        response = httpx.post(
            TEKNOROT_API, params={"get": "products", "lang": "tr", "search": "true", kind: code},
            data={"draw": "1", "start": "0", "length": "50"}, timeout=20, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise CrossRefUnavailable(f"Teknorot kataloğuna ulaşılamıyor: {error}") from error


def teknorot_cross(code: str, fetch: Fetch = _teknorot_post, use_cache: bool = True) -> list[dict[str, Any]]:
    """OEM veya başka marka numarasıyla Teknorot ürünleri (ön takım)."""
    def run() -> list[dict[str, Any]]:
        items, seen = [], set()
        for kind in ("oem", "cross", "id"):
            for row in fetch(kind, clean_code(code)).get("data") or []:
                data = row.get("data") or {}
                if not data.get("id") or data["id"] in seen:
                    continue
                seen.add(data["id"])
                items.append({
                    "brand": "Teknorot",
                    "code": data["id"],
                    "name": f"{data.get('group', '')} · {data.get('position', '')}".strip(" ·"),
                    "specs": [f"Araç: {data.get('brand', '')} {data.get('model', '')} {data.get('year', '')}".strip()],
                    "url": f"https://www.teknorot.com/urun/{data.get('alias') or data['id'].lower()}/",
                })
            if items:
                break
        return items

    return _cached("teknorot-cross", code, run, use_cache)


def _repxpert(code: str) -> list[dict[str, Any]]:
    from src.parts_lookup.repxpert import repxpert_cross

    return repxpert_cross(code)


CROSS_PROVIDERS: dict[str, tuple[str, Callable[[str], list[dict[str, Any]]]]] = {
    "repxpert": ("REPXPERT (Schaeffler)", _repxpert),
    "trw": ("ZF / TRW", zf_cross),
    "brembo": ("Brembo", brembo_cross),
    "teknorot": ("Teknorot", teknorot_cross),
}


def cross_reference(code: str,
                    providers: tuple[str, ...] = ("trw", "brembo", "teknorot")) -> dict[str, Any]:
    """Bir numarayı tüm kaynaklarda arar; bir kaynağın hatası diğerlerini durdurmaz."""
    from concurrent.futures import ThreadPoolExecutor

    def run(provider_id: str) -> dict[str, Any]:
        name, fn = CROSS_PROVIDERS[provider_id]
        try:
            items = fn(code)
            return {"source": provider_id, "name": name, "status": "ok" if items else "empty", "items": items}
        except Exception as error:  # bir sitenin hatası diğerlerini durdurmaz
            return {"source": provider_id, "name": name, "status": "error", "items": [], "notice": str(error)}

    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        results = list(pool.map(run, providers))
    return {"code": code, "normalized": clean_code(code), "sources": results,
            "total": sum(len(r["items"]) for r in results)}
