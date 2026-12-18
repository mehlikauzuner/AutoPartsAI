"""Oto İsmail Otomotiv (b2b.otoismail.com.tr) B2B fiyatları ve şube stokları.

Arama doğrudan adresle yapılır: /Arama?kmp=false&sprkmp=false&yeni=false&id=<NUMARA>
Sonuç tablosu (#aramaSonuc) her ürün için şunları verir:
- Stok kodu ("TEKNOROT F-431"), ürün adı, OEM kodu, tedarikçi, minimum birim
- Fiyat hücresindeki bilgi kutusunda: Liste Fiyatı, Net Fiyat Kdv Hariç, Net Fiyat Kdv Dahil
- Şube sütunları (İkitelli, Gebze, Maslak, Ankara, İzmir, Samsun, Gaziantep, D999):
    yeşil tik = stokta, sayı rozeti = stokta az adet (ör. 3), kamyon = yolda, kırmızı çarpı = yok

Hesap bilgileri .env dosyasından okunur:
    OTOISMAIL_CARI_KODU=...
    OTOISMAIL_KULLANICI=...
    OTOISMAIL_SIFRE=...
Sepete / siparişe dokunulmaz. Fiyatlar 12 saat önbellekte tutulur.
"""

from __future__ import annotations

import os
import re
from typing import Any, Callable

from src.parts_lookup.source_cache import cache_get, cache_set
from src.pricing.dinamik import PricingLoginFailed, PricingUnavailable, parse_money

BASE_URL = "https://b2b.otoismail.com.tr"
LOGIN_URL = f"{BASE_URL}/Login"
SEARCH_URL = f"{BASE_URL}/Arama?kmp=false&sprkmp=false&yeni=false&id={{code}}"
CACHE_TTL_DAYS = 0.5
SUPPLIER = "Oto İsmail"
ENV_KEYS = ("OTOISMAIL_CARI_KODU", "OTOISMAIL_KULLANICI", "OTOISMAIL_SIFRE")


def credentials_configured() -> bool:
    return all(os.getenv(k) for k in ENV_KEYS)


# --------------------------------------------------------------------------- tablo okuma

# Tarayıcıda çalışır; tablodaki her satırı ham sözlük olarak döndürür (ayrıştırma Python'da).
_TABLE_JS = r"""() => {
  const t = document.getElementById("aramaSonuc");
  if (!t) return null;
  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const heads = [...t.querySelectorAll("thead tr:first-child th")].map((h) => norm(h.innerText));
  const idx = (name) => heads.findIndex((h) => h === name);
  const first = idx("Fiyat"), last = heads.findIndex((h) => h === "İşlem");
  const branchNames = heads.slice(first + 1, last);
  return [...t.querySelectorAll("tbody tr")].filter((r) => r.cells.length > last).map((r) => {
    const c = [...r.cells];
    const pop = c[first].querySelector("[data-content]");
    const box = document.createElement("div");
    box.innerHTML = pop ? pop.getAttribute("data-content") : "";
    return {
      stock_code: norm(c[idx("Stok Kodu")].innerText),
      name: norm(c[idx("Ürün Adı")].innerText),
      oem: norm(c[idx("Oem Kodu")].innerText),
      vendor: norm(c[idx("Tedarikçi")].innerText),
      unit: norm(c[idx("Min.Brm.")].innerText),
      price_cell: norm(c[first].innerText),
      price_info: norm(box.innerText),
      branches: branchNames.map((name, i) => {
        const cell = c[first + 1 + i];
        const html = cell.innerHTML;
        return { name, html_state: /fa-check/.test(html) ? "check" : /fa-close/.test(html) ? "close"
                   : /badge/.test(html) ? "badge" : /truck/.test(html) ? "truck" : "text",
                 text: norm(cell.innerText) };
      }),
    };
  });
}"""

_INFO = {
    "list_price": re.compile(r"Liste Fiyatı\s*:\s*([\d.]+,\d{2})"),
    "net_price": re.compile(r"Kdv Hariç\s*:\s*([\d.]+,\d{2})"),
    "price_with_vat": re.compile(r"Kdv Dahil\s*:\s*([\d.]+,\d{2})"),
}


def _branch(raw: dict[str, Any]) -> dict[str, Any]:
    state, text = raw.get("html_state"), raw.get("text", "")
    count = None
    if state == "check":
        in_stock, note = True, ""
    elif state == "badge":
        count = int(text) if text.isdigit() else None
        in_stock, note = bool(count is None or count > 0), f"{text} adet" if text else ""
    elif state == "truck":
        in_stock, note = False, "yolda"
    elif state == "close":
        in_stock, note = False, ""
    else:  # ör. D999 sütununda "EGT (3)": tedarikçi deposunda 3 adet
        m = re.search(r"\((\d+)\)", text)
        count = int(m.group(1)) if m else None
        in_stock, note = bool(count), text
    return {"name": raw["name"], "in_stock": in_stock, "count": count, "note": note}


def parse_rows(raw_rows: list[dict[str, Any]] | None, code: str) -> list[dict[str, Any]]:
    rows = []
    for raw in raw_rows or []:
        prices = {k: (parse_money(m.group(1)) if (m := rx.search(raw.get("price_info", ""))) else None)
                  for k, rx in _INFO.items()}
        if prices["list_price"] is None and (m := re.search(r"([\d.]+,\d{2})", raw.get("price_cell", ""))):
            prices["list_price"] = parse_money(m.group(1))
        if prices["price_with_vat"] is None:
            continue  # net fiyat yoksa karşılaştırılamaz
        brand, _, part = raw["stock_code"].partition(" ")
        branches = [_branch(b) for b in raw.get("branches", [])]
        discount = None
        if prices["list_price"] and prices["net_price"]:
            discount = f"%{round(100 * (1 - prices['net_price'] / prices['list_price']))}"
        rows.append({
            "supplier": SUPPLIER,
            "supplier_id": "otoismail",
            "stock_code": raw["stock_code"],
            "brand": brand,
            "code": part or raw["stock_code"],
            "refs": [r for r in [raw.get("oem", ""), code] if r],
            "name": raw.get("name", ""),
            "badges": ([raw["vendor"]] if raw.get("vendor") else [])
                      + (["Kampanyalı"] if "Kampanya" in raw.get("price_info", "") else []),
            "unit": raw.get("unit", ""),
            "list_price": prices["list_price"],
            "net_price": prices["net_price"],
            "price_with_vat": prices["price_with_vat"],
            "discount": discount,
            "branches": branches,
            "in_stock_at": [b["name"] + (f" ({b['count']})" if b["count"] else "") for b in branches if b["in_stock"]],
        })
    return rows


def _debug_capture(page, tag: str) -> None:
    """Hata anında görünmez tarayıcının ekranını data/debug/ altına kaydeder (şifre içermez)."""
    try:
        from src.pricing.dinamik import PROJECT_ROOT as _ROOT
        folder = _ROOT / "data" / "debug"
        folder.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(folder / f"otoismail_{tag}.png"), full_page=True)
        html = page.content()
        (folder / f"otoismail_{tag}.html").write_text(html, encoding="utf-8")
        (folder / f"otoismail_{tag}.txt").write_text(page.url + "\n" + page.inner_text("body")[:5000], encoding="utf-8")
    except Exception:
        pass


# --------------------------------------------------------------------------- tarayıcı oturumu

def _browser_search(codes: list[str]) -> dict[str, list[dict[str, Any]]]:
    if not credentials_configured():
        raise PricingLoginFailed("Oto İsmail hesabı tanımlı değil: .env dosyasına " + ", ".join(ENV_KEYS) + " ekleyin.")
    from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout, sync_playwright

    results: dict[str, list[dict[str, Any]]] = {}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(locale="tr-TR", viewport={"width": 1400, "height": 900})
                page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
                page.locator('input[placeholder*="Cari Kodu"]').fill(os.environ["OTOISMAIL_CARI_KODU"])
                page.locator('input[placeholder*="Kullanıcı adı"]').fill(os.environ["OTOISMAIL_KULLANICI"])
                page.locator('input[type="password"]').first.fill(os.environ["OTOISMAIL_SIFRE"])
                page.get_by_text("Giriş Yap", exact=True).first.click()
                try:
                    page.wait_for_url(lambda url: "/Login" not in url, timeout=30000)
                except PlaywrightTimeout as error:
                    _debug_capture(page, "login_failed")
                    raise PricingLoginFailed("Oto İsmail girişi başarısız (cari kod, kullanıcı adı veya şifre hatalı).") from error

                for code in codes:
                    page.goto(SEARCH_URL.format(code=code), wait_until="domcontentloaded", timeout=60000)
                    try:
                        page.wait_for_selector("#aramaSonuc tbody tr", timeout=15000)
                    except PlaywrightTimeout:
                        results[code] = []  # sonuç yok
                        continue
                    results[code] = parse_rows(page.evaluate(_TABLE_JS), code)
            finally:
                browser.close()
    except PricingUnavailable:
        raise
    except (PlaywrightError, OSError) as error:
        raise PricingUnavailable(f"Oto İsmail sitesine ulaşılamıyor: {error}") from error
    return results


def _clean(code: str) -> str:
    return re.sub(r"\s+", "", code or "").upper()


def search_prices(codes: list[str], search: Callable[[list[str]], dict[str, list[dict[str, Any]]]] = _browser_search,
                  use_cache: bool = True) -> dict[str, list[dict[str, Any]]]:
    """Numaraların Oto İsmail fiyatları (KDV'li net fiyata göre ucuzdan pahalıya)."""
    keys = list(dict.fromkeys(_clean(c) for c in codes if _clean(c)))
    out: dict[str, list[dict[str, Any]]] = {}
    missing = []
    for key in keys:
        cached = cache_get("otoismail", key) if use_cache else None
        if cached is not None:
            out[key] = cached
        else:
            missing.append(key)
    if missing:
        fetched = search(missing)
        for key in missing:
            rows = sorted(fetched.get(key, []), key=lambda r: r["price_with_vat"])
            out[key] = rows
            cache_set("otoismail", key, rows, CACHE_TTL_DAYS)
    return out
