"""Schaeffler REPXPERT bağdaştırıcısı: OEM (veya başka marka) numarasının marka karşılıkları.

DURUM: Devre dışı. REPXPERT sunucudan gelen otomatik istekleri (düz HTTP ve görünmez tarayıcı)
403 ile engelliyor. Bu engel aşılmaya çalışılmaz; resmî API / veri erişim izni alınınca
`sources.py` içinde "repxpert" kaynağı OemCrossSource ile yeniden etkinleştirilebilir.
Ayrıştırıcı (parse_search) ve testleri, sitenin API yanıt biçimine göre hazır tutulur.

REPXPERT'in ürün araması (SAP Commerce / Spartacus OCC API):

    GET https://www.repxpert.com.tr/api/Repxpert-TR/products/search
        ?fields=FULL&query=<numara>:relevance&pageSize=..&lang=tr&curr=RXP&catalogCountry=TR

* Oturum açmadan yalnızca Schaeffler markaları (FAG, LuK, INA) döner.
* REPXPERT hesabıyla oturum açılınca aynı arama tüm markaların karşılıklarını verir
  (ör. OEM 77367379 -> MOOG, TRW, SIDEM, KAMOKA… 71 ürün).

Oturum için hesap bilgileri .env dosyasından okunur (kodda veya sohbette tutulmaz):

    REPXPERT_EMAIL=...
    REPXPERT_PASSWORD=...

Site düz HTTP isteklerini engellediği için arama ve giriş Playwright (görünmez Chromium) ile
sitenin kendi sayfası üzerinden yapılır. Oturum tarayıcı profilinde (data/repxpert_profile,
Git'e eklenmez) ~2 hafta saklanır. Sonuçlar 30 gün önbellekte tutulur.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

from src.parts_lookup.source_cache import cache_get, cache_set

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

SITE = "https://www.repxpert.com.tr"
SEARCH_URL = f"{SITE}/api/Repxpert-TR/products/search"
CACHE_TTL_DAYS = 30


class RepxpertUnavailable(RuntimeError):
    pass


class RepxpertLoginFailed(RepxpertUnavailable):
    pass


def credentials_configured() -> bool:
    return bool(os.getenv("REPXPERT_EMAIL") and os.getenv("REPXPERT_PASSWORD"))


# --------------------------------------------------------------------------- tarayıcı oturumu
#
# Sitenin API'si düz HTTP isteklerini (httpx) 403 ile reddediyor; bu yüzden Bosch bağdaştırıcısında
# olduğu gibi Playwright ile gerçek bir (görünmez) Chromium açılır ve arama sayfanın içinden yapılır.
# Tarayıcı profili data/repxpert_profile altında saklanır: bir kez giriş yapılınca oturum ~2 hafta sürer.

def _profile_dir() -> Path:
    return Path(os.getenv("REPXPERT_PROFILE_DIR", str(PROJECT_ROOT / "data" / "repxpert_profile")))


_READ_TOKEN_JS = """() => {
  try {
    const auth = JSON.parse(localStorage.getItem("spartacus\u26bf\u26bfauth") || "{}");
    const t = auth.token || {};
    if (!t.access_token) return null;
    if (t.expires_at && Number(t.expires_at) < Date.now() + 60000) return null;
    return t.access_token;
  } catch (e) { return null; }
}"""

_SEARCH_JS = """async ({codes, token}) => {
  const out = {};
  for (const code of codes) {
    const url = "/api/Repxpert-TR/products/search?fields=FULL&query=" + encodeURIComponent(code + ":relevance")
      + "&pageSize=60&source=globalsearch&lang=tr&curr=RXP&catalogCountry=TR";
    const response = await fetch(url, {headers: token ? {Authorization: "Bearer " + token} : {}});
    out[code] = response.ok ? await response.json() : {error: response.status};
  }
  return out;
}"""


def _dismiss_cookies(page: Any) -> None:
    for name in ("Tümünü Reddet", "Reject All"):
        try:
            button = page.get_by_role("button", name=name, exact=True)
            if button.count() and button.first.is_visible():
                button.first.click(timeout=3000)
                return
        except Exception:
            pass


def _login_in_page(page: Any) -> str | None:
    """.env'deki hesapla sitenin kendi giriş sayfasından oturum açar; şifre yalnızca forma yazılır."""
    email, password = os.getenv("REPXPERT_EMAIL"), os.getenv("REPXPERT_PASSWORD")
    if not (email and password):
        return None
    page.goto(f"{SITE}/login", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_url(re.compile(r"authorizationserver"), timeout=30000)
    page.locator('input[type="email"], input[name*="user" i]').first.fill(email)
    page.locator('input[type="password"]').first.fill(password)
    page.locator('button[type="submit"], input[type="submit"]').first.click()
    try:
        page.wait_for_url(re.compile(r"repxpert\.com\.tr"), timeout=45000)
    except Exception as error:
        raise RepxpertLoginFailed("REPXPERT girişi başarısız (e-posta/şifre hatalı ya da ek doğrulama istendi).") from error
    for _ in range(20):
        token = page.evaluate(_READ_TOKEN_JS)
        if token:
            return token
        page.wait_for_timeout(500)
    raise RepxpertLoginFailed("REPXPERT girişinden sonra oturum anahtarı alınamadı.")


def _browser_search(codes: list[str]) -> tuple[dict[str, dict[str, Any]], bool]:
    """Kodları tek tarayıcı oturumunda arar. Dönüş: (kod -> API yanıtı, oturum açık mı)."""
    from playwright.sync_api import Error as PlaywrightError, sync_playwright

    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(_profile_dir()), headless=True, locale="tr-TR")
            try:
                page = context.new_page()
                page.goto(f"{SITE}/tr", wait_until="domcontentloaded", timeout=60000)
                _dismiss_cookies(page)
                page.wait_for_timeout(1500)
                token = page.evaluate(_READ_TOKEN_JS)
                if not token and credentials_configured():
                    token = _login_in_page(page)
                    page.goto(f"{SITE}/tr", wait_until="domcontentloaded", timeout=60000)
                results = page.evaluate(_SEARCH_JS, {"codes": codes, "token": token})
                return results, bool(token)
            finally:
                context.close()
    except RepxpertLoginFailed:
        raise
    except (PlaywrightError, OSError) as error:
        raise RepxpertUnavailable(f"REPXPERT'e ulaşılamıyor: {error}") from error


def login() -> bool:
    """.env'deki hesapla oturum açar (tarayıcı profiline kaydedilir)."""
    if not credentials_configured():
        raise RepxpertLoginFailed("REPXPERT_EMAIL ve REPXPERT_PASSWORD .env dosyasında tanımlı değil.")
    _, logged_in = _browser_search([])
    if not logged_in:
        raise RepxpertLoginFailed("REPXPERT oturumu açılamadı.")
    return True


def parse_search(data: dict[str, Any]) -> list[dict[str, Any]]:
    items, seen = [], set()
    for product in data.get("products") or []:
        brand = (product.get("brand") or {}).get("name") or "?"
        number = product.get("catalogArticleNumber") or product.get("code")
        if not number or (brand, number) in seen:
            continue
        seen.add((brand, number))
        specs = []
        for classification in product.get("classifications") or []:
            for feature in classification.get("features") or []:
                values = ", ".join(v.get("value", "") for v in feature.get("featureValues") or [])
                if values and len(specs) < 3:
                    specs.append(f"{feature.get('name')}: {values}")
        url_code = product.get("code") or ""
        items.append({
            "brand": brand,
            "code": number,
            "name": product.get("name") or product.get("fullName") or "",
            "specs": specs,
            "ean": product.get("ean"),
            "url": f"{SITE}/tr/catalog/p-{url_code}" if url_code else f"{SITE}/tr/search/results?q={number}",
        })
    # Schaeffler markaları (FAG/LuK/INA) önde, sonra diğerleri alfabetik
    items.sort(key=lambda i: (not i["brand"].startswith("Schaeffler"), i["brand"]))
    return items


Searcher = Callable[[list[str]], tuple[dict[str, dict[str, Any]], bool]]


def repxpert_cross_many(codes: list[str], search: Searcher = _browser_search,
                        use_cache: bool = True) -> dict[str, list[dict[str, Any]]]:
    """Birden çok OEM / parça numarasını tek tarayıcı oturumunda arar (önbellekli)."""
    from src.parts_lookup.crossref import clean_code

    mode = "auth" if credentials_configured() else "anon"
    keys = list(dict.fromkeys(clean_code(c) for c in codes if clean_code(c)))
    results: dict[str, list[dict[str, Any]]] = {}
    missing = []
    for key in keys:
        cached = cache_get("repxpert", f"{mode}|{key}") if use_cache else None
        if cached is not None:
            results[key] = cached
        else:
            missing.append(key)
    if missing:
        raw, _ = search(missing)
        for key in missing:
            data = raw.get(key) or {}
            if "error" in data:
                raise RepxpertUnavailable(f"REPXPERT araması başarısız (HTTP {data['error']}).")
            results[key] = parse_search(data)
            cache_set("repxpert", f"{mode}|{key}", results[key], CACHE_TTL_DAYS)
    return results


def repxpert_cross(code: str, search: Searcher = _browser_search, use_cache: bool = True) -> list[dict[str, Any]]:
    """Bir OEM / parça numarasının REPXPERT'teki marka karşılıkları."""
    from src.parts_lookup.crossref import clean_code

    return repxpert_cross_many([code], search=search, use_cache=use_cache).get(clean_code(code), [])


def status() -> dict[str, Any]:
    return {"credentials_configured": credentials_configured(),
            "profile_exists": _profile_dir().exists()}
