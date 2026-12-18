"""Dinamik Otomotiv (bayi.adaoto.com.tr) B2B bayi fiyatları.

Bayinin arama ekranına OEM / parça numarası yazıldığında o numaraya uyan tüm markaların
ürünleri; liste fiyatı, KDV'siz ve KDV'li maliyet ve iskonto ile listelenir. Bu modül aynı
aramayı sistem adına yapar:

1. Hesap bilgileri .env dosyasından okunur (kodda ve sohbette tutulmaz):
       DINAMIK_MUSTERI_KODU=...
       DINAMIK_KULLANICI=...
       DINAMIK_SIFRE=...
2. Görünmez bir Chromium (Playwright) bayinin giriş sayfasından oturum açar.
3. Her numara arama kutusuna yazılır, sonuç tablosu okunur. Sepete / siparişe dokunulmaz.

Not: Bayi sitesi aynı kullanıcıyla tek oturuma izin veriyor; sistem fiyat sorgularken aynı
kullanıcıyla tarayıcıda açık olan oturum kapanır. Sistem için bayiden ayrı bir kullanıcı adı
istenmesi önerilir. Fiyatlar 12 saat önbellekte tutulur.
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

BASE_URL = "https://bayi.adaoto.com.tr"
LOGIN_URL = f"{BASE_URL}/web/login"
SEARCH_URL = f"{BASE_URL}/web/b2b/search"
CACHE_TTL_DAYS = 0.5
SUPPLIER = "Dinamik Otomotiv"


class PricingUnavailable(RuntimeError):
    pass


class PricingLoginFailed(PricingUnavailable):
    pass


def credentials_configured() -> bool:
    return all(os.getenv(k) for k in ("DINAMIK_MUSTERI_KODU", "DINAMIK_KULLANICI", "DINAMIK_SIFRE"))


# --------------------------------------------------------------------------- sonuç tablosunu okuma

_MONEY = re.compile(r"^([\d.]+,\d{2})\s*₺$")
_UNIT = re.compile(r"^(\d+\s*)?(ad\.?|adet|tk\.?|takım|set|lt\.?|kg\.?|mt\.?|çift)$", re.IGNORECASE)
_DISCOUNT = re.compile(r"^(%\s*[\d.,]*|\+?[\d]+(?:[.,]\d+)?)$")
_BADGES = {"KAMPANYALI", "PROMOSYONLU", "YENİ", "YENI", "İNDİRİMLİ", "INDIRIMLI"}


def parse_money(text: str) -> float:
    return float(text.replace("₺", "").strip().replace(".", "").replace(",", "."))


def parse_results(page_text: str) -> list[dict[str, Any]]:
    """Bayinin arama sayfası metninden ürün satırlarını çıkarır.

    Her satır: stok kodu (marka + kod), referans (OEM) numaraları, ürün adı, rozetler
    (KAMPANYALI…), birim, liste fiyatı, KDV'siz maliyet, KDV'li maliyet, iskonto.
    """
    text = page_text
    if "İskonto" in text:
        text = text.split("İskonto", 1)[1]
    text = text.split("Yetkili Bilgileri", 1)[0]
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    rows: list[dict[str, Any]] = []
    start = 0
    i = 0
    while i < len(lines) - 3:
        if _UNIT.match(lines[i]) and all(_MONEY.match(lines[i + k]) for k in (1, 2, 3)):
            header = lines[start:i]
            j = i + 4
            discount = []
            while j < len(lines) and _DISCOUNT.match(lines[j]):
                discount.append(lines[j])
                j += 1
            if len(header) >= 2:
                stock_code = header[0]
                brand, _, code = stock_code.rpartition(" ")
                rest = header[2:] if len(header) > 2 else []
                name = header[2] if len(header) > 2 else ""
                badges = [x for x in rest[1:] if x.upper() in _BADGES]
                rows.append({
                    "supplier": SUPPLIER,
                    "supplier_id": "dinamik",
                    "stock_code": stock_code,
                    "brand": brand or stock_code,
                    "code": code if brand else "",
                    "refs": header[1].split(),
                    "name": name,
                    "badges": badges,
                    "unit": lines[i],
                    "list_price": parse_money(lines[i + 1]),
                    "net_price": parse_money(lines[i + 2]),
                    "price_with_vat": parse_money(lines[i + 3]),
                    "discount": " ".join(discount).replace("% ", "%"),
                })
            start = j
            i = j
            continue
        i += 1
    return rows


# --------------------------------------------------------------------------- şube (depo) stokları
#
# Tablodaki "212, TUZLA, 06 ADM, 38 ADM, B.DUZU…" sütunları bayinin şubeleri/depolarıdır; her hücrede
# yeşil tik (stokta) ya da kırmızı çarpı (yok) simgesi bulunur. Simgeler metin olmadığı için sayfa
# yapısından (sütun başlığının konumu + hücredeki simgenin sınıf/dosya adı) okunur.

_BRANCHES_JS = r"""() => {
  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const heads = [...document.querySelectorAll("th, [role=columnheader]")]
    .filter((h) => h.offsetParent && norm(h.innerText))
    .map((h) => { const r = h.getBoundingClientRect(); return { name: norm(h.innerText), left: r.left, right: r.right }; });
  const from = heads.findIndex((h) => /^Ölçü/i.test(h.name));
  const to = heads.findIndex((h) => /^Br\.?$/i.test(h.name));
  if (from < 0 || to < 0 || to <= from) return {};
  const branches = heads.slice(from + 1, to);
  const POS = /(ok|check|tick|yes|green|true|onay|available|stokta|var\b)/;
  const NEG = /(cross|close|times|red|false|yok|none|unavailable|cancel|remove)/;
  const out = {};
  for (const row of document.querySelectorAll("tr, [role=row]")) {
    const cells = [...row.querySelectorAll("td, [role=gridcell]")];
    if (cells.length < 5) continue;
    const code = norm(cells[0].innerText);
    if (!code) continue;
    out[code] = branches.map((b) => {
      const cell = cells.find((c) => { const r = c.getBoundingClientRect(); const mid = (r.left + r.right) / 2;
                                       return mid >= b.left - 2 && mid <= b.right + 2; });
      if (!cell) return { name: b.name, in_stock: null };
      const html = cell.innerHTML.toLowerCase();
      const num = parseInt(norm(cell.innerText), 10);
      let state = null;
      if (!isNaN(num)) state = num > 0;
      else if (NEG.test(html)) state = false;
      else if (POS.test(html)) state = true;
      return { name: b.name, in_stock: state };
    });
  }
  return out;
}"""


def attach_branches(rows: list[dict[str, Any]], branches: dict[str, list[dict[str, Any]]]) -> None:
    """Satırlara şube stoklarını ekler: branches (tümü) ve in_stock_at (stokta olan şubeler)."""
    for row in rows:
        info = branches.get(row["stock_code"]) or []
        row["branches"] = info
        row["in_stock_at"] = [b["name"] for b in info if b.get("in_stock")]


def _debug_capture(page, tag: str) -> None:
    """Hata anında görünmez tarayıcının ekranını data/debug/ altına kaydeder (şifre içermez)."""
    try:
        from src.pricing.dinamik import PROJECT_ROOT as _ROOT
        folder = _ROOT / "data" / "debug"
        folder.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(folder / f"dinamik_{tag}.png"), full_page=True)
        html = page.content()
        (folder / f"dinamik_{tag}.html").write_text(html, encoding="utf-8")
        (folder / f"dinamik_{tag}.txt").write_text(page.url + "\n" + page.inner_text("body")[:5000], encoding="utf-8")
    except Exception:
        pass


# --------------------------------------------------------------------------- tarayıcı oturumu

def _browser_search(codes: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Tek oturumda tüm kodları arar."""
    if not credentials_configured():
        raise PricingLoginFailed(
            "Bayi hesabı tanımlı değil: .env dosyasına DINAMIK_MUSTERI_KODU, DINAMIK_KULLANICI ve DINAMIK_SIFRE ekleyin.")
    from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout, sync_playwright

    results: dict[str, list[dict[str, Any]]] = {}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(locale="tr-TR", viewport={"width": 1400, "height": 900})
                page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
                texts = page.locator('input[type="text"]:visible')
                try:
                    texts.first.wait_for(timeout=20000)
                except PlaywrightTimeout:
                    _debug_capture(page, "login_page")
                    raise
                texts.nth(0).fill(os.environ["DINAMIK_MUSTERI_KODU"])
                texts.nth(1).fill(os.environ["DINAMIK_KULLANICI"])
                page.locator('input[type="password"]').first.fill(os.environ["DINAMIK_SIFRE"])
                page.get_by_role("button", name="Giriş").first.click()
                try:
                    page.wait_for_url(re.compile(r"/web/b2b"), timeout=30000)
                except PlaywrightTimeout as error:
                    _debug_capture(page, "login_failed")
                    raise PricingLoginFailed("Bayi girişi başarısız (müşteri kodu, kullanıcı adı veya şifre hatalı).") from error

                if "/web/b2b/search" not in page.url:
                    page.goto(SEARCH_URL, wait_until="domcontentloaded", timeout=60000)
                # Üretici / Araç / Parça kutularının altındaki, ipucu metni olmayan ana arama kutusu
                box = page.locator('input[type="text"]:visible:not([placeholder])').last
                box.wait_for(timeout=20000)

                for code in codes:
                    box.fill(code)
                    box.press("Enter")
                    rows: list[dict[str, Any]] = []
                    for _ in range(16):  # sonuç tablosunun bu numarayla yenilenmesini bekle (en çok ~8 sn)
                        page.wait_for_timeout(500)
                        rows = parse_results(page.inner_text("body"))
                        if any(code.upper() in "".join(r["refs"]).upper() or code.upper() in r["stock_code"].upper()
                               for r in rows):
                            break
                    else:
                        rows = [r for r in rows if code.upper() in " ".join(r["refs"]).upper()]
                    try:
                        attach_branches(rows, page.evaluate(_BRANCHES_JS))
                    except PlaywrightError:
                        attach_branches(rows, {})
                    results[code] = rows
            finally:
                browser.close()
    except PricingUnavailable:
        raise
    except (PlaywrightError, OSError) as error:
        raise PricingUnavailable(f"Bayi sitesine ulaşılamıyor: {error}") from error
    return results


def _clean(code: str) -> str:
    return re.sub(r"\s+", "", code or "").upper()


def search_prices(codes: list[str], search: Callable[[list[str]], dict[str, list[dict[str, Any]]]] = _browser_search,
                  use_cache: bool = True) -> dict[str, list[dict[str, Any]]]:
    """Numaraların Dinamik Otomotiv fiyatlarını döndürür (KDV'li fiyata göre ucuzdan pahalıya)."""
    keys = list(dict.fromkeys(_clean(c) for c in codes if _clean(c)))
    out: dict[str, list[dict[str, Any]]] = {}
    missing = []
    for key in keys:
        cached = cache_get("dinamik", key) if use_cache else None
        if cached is not None:
            out[key] = cached
        else:
            missing.append(key)
    if missing:
        fetched = search(missing)
        for key in missing:
            rows = sorted(fetched.get(key, []), key=lambda r: r["price_with_vat"])
            out[key] = rows
            cache_set("dinamik", key, rows, CACHE_TTL_DAYS)
    return out
