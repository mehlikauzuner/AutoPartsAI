"""Eryaz altyapılı B2B toptancıları: YKS Otomotiv ve Güngör Otomotiv.

İki site de aynı yapıda: müşteri kodu + kullanıcı kodu + parola ile giriş, "Genel Arama"
kutusuna OEM / parça numarası yazılır, sonuç tablosunda Kodu, Adı, Üretici, Oem, Birim,
Liste Fiyatı / İsk. / Size Özel Fiyat ve stok durumu (Var, Az Var, Yok, Yolda,
Sipariş Üzerine, E.G.T = ertesi gün teslim) bulunur.

- YKS: "Size Özel Fiyat" ve "İsk." doğrudan sonuç tablosunda.
- Güngör: tabloda yalnızca liste fiyatı var; satırın başındaki "+" ile açılan pencerede
  "İsk" ve "Size Özel Fiyat" okunur.

Size özel fiyatlar KDV hariç kabul edilir; karşılaştırma için %20 KDV eklenir (VAT_RATE).
Hesap bilgileri .env dosyasından okunur (YKS_* / GUNGOR_*). Sepete / siparişe dokunulmaz.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Callable

from src.parts_lookup.source_cache import cache_get, cache_set
from src.pricing.dinamik import PROJECT_ROOT, PricingLoginFailed, PricingUnavailable

VAT_RATE = 0.20


def reload_env() -> None:
    """.env sonradan değişmiş olabilir (ör. şifre eklendi): sunucuyu yeniden başlatmadan okur."""
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env", override=True)
CACHE_TTL_DAYS = 0.5


@dataclass(frozen=True)
class EryazSite:
    id: str
    name: str
    base_url: str
    login_path: str
    search_path: str
    env_prefix: str
    customer_field: str
    user_field: str
    password_field: str
    login_button: str
    net_in_popup: bool  # True: net fiyat satırdaki "+" penceresinde (Güngör)

    @property
    def env_keys(self) -> tuple[str, str, str]:
        p = self.env_prefix
        return (f"{p}_MUSTERI_KODU", f"{p}_KULLANICI", f"{p}_SIFRE")

    def configured(self) -> bool:
        reload_env()
        return all(os.getenv(k) for k in self.env_keys)


YKS = EryazSite("yks", "YKS Otomotiv", "https://b2b.yksoto.com", "/login.aspx", "/Search.aspx", "YKS",
                "#txtCustomerB2bCode", "#txtCustomerUserCode", "#txtCustomerPassword", "#btnLogin", False)
GUNGOR = EryazSite("gungor", "Güngör Otomotiv", "https://b4b.gungorotomotiv.net", "/", "/Search", "GUNGOR",
                   "#CustomerCode", "#UserCode", "#Password", "#btnLogin", True)


# --------------------------------------------------------------------------- tablo okuma

# Sütunları başlık metnine göre bulur; stok hücresini metin, title/alt ve nokta rengine göre sınıflar.
_TABLE_JS = r"""() => {
  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const stockOf = (cell) => {
    if (!cell) return "";
    const txt = norm(cell.innerText);
    const hints = [...cell.querySelectorAll("*")].map((e) =>
      [e.getAttribute("title"), e.getAttribute("alt"), e.getAttribute("data-original-title"),
       e.getAttribute("src"), typeof e.className === "string" ? e.className : ""].join(" ")).join(" ");
    const colors = [cell, ...cell.querySelectorAll("*")].map((e) => {
      const st = getComputedStyle(e); return st.backgroundColor + " " + st.color; }).join(" ");
    return [txt, hints, colors].join(" || ");
  };
  // 1) Başlık satırı: "Kodu" ve bir fiyat sütunu içeren görünür satır (başlık ayrı bir tabloda olabilir)
  const shown = (e) => e.getClientRects().length > 0 && getComputedStyle(e).display !== "none";
  const kids = (r) => [...r.children].filter(shown);
  const allRows = [...document.querySelectorAll("tr, div.Row, div.Heading")].filter(shown);
  const headRow = allRows.find((r) => {
    const cells = kids(r).map((c) => norm(c.innerText));
    return cells.some((h) => /^Kodu\b/.test(h)) && cells.some((h) => /Fiyat/.test(h)) && !r.closest(".modal, [role=dialog]");
  });
  if (!headRow) return null;
  const heads = kids(headRow).map((c) => norm(c.innerText));
  const col = (re) => heads.findIndex((h) => re.test(h));
  const ix = { code: col(/^Kodu\b/), name: col(/^Adı(\s|$)/), maker: col(/^Üretici\b/), oem: col(/^Oem\b/),
               unit: col(/^Birim\b/), list: col(/^Liste Fiyat/), disc: col(/^İsk/), net: col(/Size Özel/),
               stock: col(/^(Stok|Genel Depo|Depolar)\b/) };
  // 2) Veri satırları: aynı sütun sayısında, başlıktan sonra gelen, pencere (modal) dışındaki satırlar
  const out = [];
  let after = false;
  for (const r of allRows) {
    if (r === headRow) { after = true; continue; }
    if (!after || r.closest(".modal, [role=dialog]")) continue;
    const c = kids(r);
    if (Math.abs(c.length - heads.length) > 1) continue;
    const get = (i) => (i >= 0 && c[i] ? norm(c[i].innerText) : "");
    const code = get(ix.code);
    if (!code || code === "Kodu" || /^(Var|Az Var|Yok)/.test(code)) continue;
    if (ix.net >= 0 && !/\d/.test(get(ix.net)) && ix.list >= 0 && !/\d/.test(get(ix.list))) continue;
    if (ix.net >= 0 && !/\d/.test(get(ix.net)) && ix.list < 0) continue;
    out.push({ code, name: get(ix.name), maker: get(ix.maker), oem: get(ix.oem), unit: get(ix.unit),
               list: get(ix.list), disc: get(ix.disc), net: get(ix.net),
               stock: stockOf(ix.stock >= 0 ? c[ix.stock] : null) });
  }
  return { heads, rows: out };
}"""
# Güngör: "+" ile açılan penceredeki "Size Özel Fiyat" tablosu
_POPUP_JS = r"""() => {
  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const out = {};
  for (const t of document.querySelectorAll("table")) {
    if (!t.offsetParent) continue;
    const rows = [...t.querySelectorAll("tr")];
    const head = rows.find((r) => /Size Özel Fiyat/.test(r.innerText));
    if (!head) continue;
    const heads = [...head.children].map((c) => norm(c.innerText));
    const col = (re) => heads.findIndex((h) => re.test(h));
    const ic = col(/^Kodu/), id = col(/^İsk/), inet = col(/Size Özel/), idep = col(/Depolar/);
    for (const r of rows) {
      const c = [...r.children];
      const code = c[ic] ? norm(c[ic].innerText).replace(/\s/g, "") : "";
      if (code && code !== "Kodu" && /\d/.test(norm(c[inet]?.innerText)))
        out[code] = { disc: norm(c[id]?.innerText), net: norm(c[inet]?.innerText), depot: norm(c[idep]?.innerText) };
    }
  }
  return out;
}"""


def parse_tr_money(text: str) -> float | None:
    m = re.search(r"(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:,\d{1,2})?)", text or "")
    if not m:
        return None
    return float(m.group(1).replace(".", "").replace(",", "."))


def _row_matches_query(query: str, raw: dict[str, Any]) -> bool:
    """Yalnızca aranan kod ürün kodu veya OEM hücresinde birebir varsa eşleştir."""
    wanted = _clean(query)
    if not wanted:
        return False
    if _clean(str(raw.get("code", ""))) == wanted:
        return True
    # Bir OEM hücresi birden fazla kod içerebilir; parçaları ayırıp tam eşleşme ara.
    refs = re.split(r"[,;/|\n]+", str(raw.get("oem", "")))
    return any(_clean(ref) == wanted for ref in refs)


_STOCK_WORDS = [
    ("sipariş üzerine", "Sipariş üzerine", False),
    ("az var", "Az var", True),
    ("e.g.t", "Ertesi gün teslim", True),
    ("yolda", "Yolda", False),
    ("yok", "Yok", False),
    ("var", "Var", True),
]


def _rgb(text: str) -> list[tuple[int, int, int]]:
    return [tuple(int(v) for v in m) for m in re.findall(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", text)]


def classify_stock(raw: str) -> tuple[str, bool | None]:
    """Stok hücresinin durumunu çıkarır: (etiket, stokta mı). Bilinmiyorsa (\"\", None)."""
    text, _, colors = (raw or "").partition(" || ")
    hints, _, colors = colors.partition(" || ")
    words = f"{text} {hints}".lower()
    m = re.search(r"status/([a-z_-]+)\.(?:png|gif|svg|jpe?g)", words)
    if m:  # YKS: images/status/green.png, red.png ...
        name = m.group(1)
        for keys, label, ok in ((("green", "yesil"), "Var", True), (("half", "yellow", "orange", "az"), "Az var", True),
                                (("red", "kirmizi"), "Yok", False), (("blue", "cyan", "turquoise", "mavi"), "Yolda", False),
                                (("purple", "pink", "magenta", "mor"), "Sipariş üzerine", False)):
            if any(k in name for k in keys):
                return label, ok
    for key, label, ok in _STOCK_WORDS:
        if key in words:
            return label, ok
    for r, g, b in _rgb(colors):  # renkli nokta: yeşil var, kırmızı yok, turkuaz yolda, mor sipariş üzerine
        if g > 120 and g > r + 40 and g > b + 20:
            return "Var", True
        if r > 170 and g < 90 and b < 90:
            return "Yok", False
        if b > 150 and g > 150 and r < 120:
            return "Yolda", False
        if r > 150 and b > 120 and g < 90:
            return "Sipariş üzerine", False
    return "", None


def parse_rows(site: EryazSite, table: dict[str, Any] | None, query: str,
               popup: dict[str, dict[str, str]] | None = None) -> list[dict[str, Any]]:
    rows = []
    for raw in (table or {}).get("rows", []):
        if not _row_matches_query(query, raw):
            continue
        extra = (popup or {}).get(raw["code"].replace(" ", "")) or {}
        net = parse_tr_money(extra.get("net") or raw.get("net", ""))
        list_price = parse_tr_money(raw.get("list", ""))
        if net is None:
            net = list_price  # iskonto bilinmiyorsa liste fiyatı
        if net is None:
            continue
        label, in_stock = classify_stock(raw.get("stock", ""))
        if extra.get("depot"):
            label, in_stock = classify_stock(extra["depot"])
        branch = {"name": "Depo", "in_stock": in_stock, "count": None, "note": label}
        rows.append({
            "supplier": site.name,
            "supplier_id": site.id,
            "stock_code": raw["code"],
            "brand": raw.get("maker", ""),
            "code": raw["code"],
            "refs": [r.strip() for r in re.split(r"[,;/|\n]+", raw.get("oem", "")) if _clean(r)],
            "name": raw.get("name", ""),
            "badges": [],
            "unit": raw.get("unit", ""),
            "list_price": list_price,
            "net_price": net,
            "price_with_vat": round(net * (1 + VAT_RATE), 2),
            "discount": extra.get("disc") or raw.get("disc") or None,
            "stock_status": label,
            "branches": [branch] if in_stock is not None else [],
            "in_stock_at": [f"Depo ({label})"] if in_stock else [],
        })
    return rows


# --------------------------------------------------------------------------- tarayıcı oturumu

def _debug_capture(site: EryazSite, page, tag: str) -> None:
    try:
        folder = PROJECT_ROOT / "data" / "debug"
        folder.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(folder / f"{site.id}_{tag}.png"), full_page=True)
        (folder / f"{site.id}_{tag}.txt").write_text(page.url + "\n" + page.inner_text("body")[:5000], encoding="utf-8")
        (folder / f"{site.id}_{tag}.html").write_text(page.content(), encoding="utf-8")
    except Exception:
        pass


def _browser_search(site: EryazSite, codes: list[str]) -> dict[str, list[dict[str, Any]]]:
    if not site.configured():
        raise PricingLoginFailed(f"{site.name} hesabı tanımlı değil: .env dosyasına {', '.join(site.env_keys)} ekleyin.")
    from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout, sync_playwright

    customer, user, password = (os.environ[k] for k in site.env_keys)
    results: dict[str, list[dict[str, Any]]] = {}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(locale="tr-TR", viewport={"width": 1400, "height": 900})
                page.goto(site.base_url + site.login_path, wait_until="domcontentloaded", timeout=60000)
                try:
                    page.locator(site.customer_field).fill(customer, timeout=20000)
                except PlaywrightTimeout:
                    _debug_capture(site, page, "login_page")
                    raise PricingUnavailable(f"{site.name} giriş sayfası açılmadı.")
                page.locator(site.user_field).fill(user)
                page.locator(site.password_field).fill(password)
                page.locator(site.login_button).first.click()
                try:
                    page.locator(site.password_field).wait_for(state="detached", timeout=30000)
                except PlaywrightTimeout as error:
                    _debug_capture(site, page, "login_failed")
                    raise PricingLoginFailed(f"{site.name} girişi başarısız (müşteri kodu, kullanıcı kodu veya parola hatalı).") from error

                page.goto(site.base_url + site.search_path, wait_until="domcontentloaded", timeout=60000)
                # Görünür "Genel Arama" kutusu (sayfa başlığındaki gizli hızlı arama kutusu değil)
                box = page.locator('input[placeholder="Ara..."]:visible').first
                box.wait_for(timeout=20000)
                prev_sig = ""
                for code in codes:
                    box.fill(code)
                    box.press("Enter")
                    table = _wait_results(page, code, prev_sig, rounds=6)
                    if not (table and table["rows"]):
                        _click_search(page, box)
                        table = _wait_results(page, code, prev_sig, rounds=16)
                    if not (table and table["rows"]):
                        if code == codes[0]:
                            _debug_capture(site, page, "search_empty")
                        results[code] = []
                        continue
                    prev_sig = _signature(table)
                    popup: dict[str, dict[str, str]] = {}
                    if site.net_in_popup:
                        popup = _read_popups(page, table, PlaywrightTimeout)
                    results[code] = parse_rows(site, table, code, popup)
            finally:
                browser.close()
    except PricingUnavailable:
        raise
    except (PlaywrightError, OSError) as error:
        raise PricingUnavailable(f"{site.name} sitesine ulaşılamıyor: {error}") from error
    return results


def _signature(table: dict[str, Any] | None) -> str:
    return "|".join(r["code"] for r in (table or {}).get("rows", []))


def _wait_results(page, code: str, prev_sig: str, rounds: int) -> dict[str, Any] | None:
    """Sonuç tablosunun bu arama için yenilenmesini bekler (önceki aramanın tablosunu okumamak için)."""
    needle = _clean(code)
    for _ in range(rounds):
        page.wait_for_timeout(500)
        table = page.evaluate(_TABLE_JS)
        if not (table and table["rows"]):
            continue
        mentions = any(needle in _clean(r.get("oem", "") + r.get("code", "") + r.get("name", "")) for r in table["rows"])
        if _signature(table) != prev_sig or mentions:
            return table
    return None


def _click_search(page, box) -> None:
    """Enter aramayı başlatmadıysa "Ara" düğmesine basar (YKS: "Ara" bağlantısı, Güngör: büyüteç düğmesi)."""
    candidates = [
        page.locator("a:visible, button:visible, input[type=submit]:visible").filter(has_text=re.compile(r"^\s*Ara\s*$")),
        page.locator("input[type=submit][value='Ara']:visible"),
        box.locator("xpath=following::*[self::button or self::a][1]"),
    ]
    for loc in candidates:
        try:
            if loc.count():
                loc.first.click(timeout=3000)
                return
        except Exception:
            continue


def _read_popups(page, table: dict[str, Any], timeout_error) -> dict[str, dict[str, str]]:
    """Güngör: her satırın "+" penceresinden iskonto ve size özel fiyatı okur (en çok 12 satır)."""
    found: dict[str, dict[str, str]] = {}
    rows = page.locator("table:visible tr").filter(has_text=re.compile(r"\S"))
    for raw in table["rows"][:12]:
        if raw["code"].replace(" ", "") in found:
            continue
        try:
            row = rows.filter(has_text=raw["code"]).first
            # Kapanan pencerenin bıraktığı saydam katman (#fadeRight) tıklamayı engellemesin
            row.locator("td").first.dispatch_event("click", timeout=5000)
            info = None
            key = raw["code"].replace(" ", "")
            for _ in range(15):
                page.wait_for_timeout(300)
                popup_rows = page.evaluate(_POPUP_JS)
                for code, data in popup_rows.items():  # pencere aynı aramadaki diğer ürünleri de listeler
                    found.setdefault(code, data)
                info = popup_rows.get(key)
                if info:
                    break
            if not info and not found:
                _debug_capture(GUNGOR, page, "popup_missing")
            page.keyboard.press("Escape")
            close = page.locator(".modal.in button.close:visible, .modal.show button.close:visible, "
                                 "button:visible:has-text('Kapat')")
            if close.count():
                close.first.click(timeout=2000)
            page.wait_for_timeout(700)  # pencere kapanma animasyonu
        except (timeout_error, Exception) as error:  # noqa: BLE001
            if not found:
                _debug_capture(GUNGOR, page, "popup_error")
                (PROJECT_ROOT / "data" / "debug" / "gungor_popup_error.log").write_text(repr(error), encoding="utf-8")
            continue
    return found


def _clean(code: str) -> str:
    return re.sub(r"\s+", "", code or "").upper()


def make_search_prices(site: EryazSite) -> Callable[..., dict[str, list[dict[str, Any]]]]:
    def search_prices(codes: list[str], search: Callable[[list[str]], dict[str, list[dict[str, Any]]]] | None = None,
                      use_cache: bool = True) -> dict[str, list[dict[str, Any]]]:
        search = search or (lambda missing: _browser_search(site, missing))
        keys = list(dict.fromkeys(_clean(c) for c in codes if _clean(c)))
        out: dict[str, list[dict[str, Any]]] = {}
        missing = []
        for key in keys:
            # v2 prevents old broad-search rows from retaining fabricated OEM matches.
            cache_key = f"exact-match-v2:{key}"
            cached = cache_get(site.id, cache_key) if use_cache else None
            if cached is not None:
                out[key] = cached
            else:
                missing.append(key)
        if missing:
            fetched = search(missing)
            for key in missing:
                rows = sorted(fetched.get(key, []), key=lambda r: r["price_with_vat"])
                out[key] = rows
                if rows:  # boş sonucu önbelleğe alma (seçici hatası olabilir)
                    cache_set(site.id, f"exact-match-v2:{key}", rows, CACHE_TTL_DAYS)
        return out

    return search_prices
