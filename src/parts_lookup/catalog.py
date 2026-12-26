"""Bosch katalog bağdaştırıcısı, sentetik kayıtlar ve SQLite önbelleği."""

from __future__ import annotations

import json
import hashlib
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError, sync_playwright

from src.models.vehicle import Vehicle
from src.parts_lookup.matching import auto_pick, exact_model_candidate, has_hints, rank_candidates


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BOSCH_CATALOG_URL = "https://www.boschaftermarket.com/tr/tr/urunler/-/Auto_parts_and_accessories/"
DEFAULT_CACHE_DB = PROJECT_ROOT / "data" / "autoparts_cache.sqlite3"
PART_NUMBER_PATTERN = re.compile(r"(?<![A-Z0-9])(?:[A-Z]?\d{1,4})(?:\s+[A-Z0-9]{2,4}){2,}(?![A-Z0-9])", re.IGNORECASE)
CATEGORY_COUNT_PATTERN = re.compile(r"\((\d+)\)")
UNREADABLE_PART_NAME = "Ürün adı katalogda okunamadı"


class CatalogUnavailable(RuntimeError):
    """Bosch kataloğuna ulaşılamadığında veya okunamadığında oluşur."""


class CatalogNoFitment(CatalogUnavailable):
    """Katalog yanıt verdiği hâlde bu VIN için parça bulamadığında oluşur."""


def _load_json(filename: str) -> list[dict[str, Any]]:
    # Proje içindeki yapılandırma dosyasını JSON kayıtlarına dönüştür.
    with (PROJECT_ROOT / "config" / filename).open(encoding="utf-8") as file:
        return json.load(file)


def lookup_vehicle(vin: str) -> Vehicle | None:
    """VIN proje örneklerinden biriyse yerel araç kaydını döndürür."""
    # Demo VIN'ini yerel sentetik araç kaydıyla eşleştir.
    target = vin.strip().upper()
    for record in _load_json("synthetic_vehicles.json"):
        if record["vin"] == target:
            return Vehicle(**record)
    return None


def _cache_path() -> Path:
    # Önbellek yolu ortam değişkeniyle değiştirilebilir.
    return Path(os.getenv("AUTOPARTS_CACHE_DB", str(DEFAULT_CACHE_DB)))


def _connect_cache() -> sqlite3.Connection:
    # Hashlenmiş VIN anahtarıyla sonuç saklayan SQLite tablosunu hazırla.
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute(
        """CREATE TABLE IF NOT EXISTS catalog_cache (
            vin_hash TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            result_json TEXT NOT NULL,
            cached_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )"""
    )
    return connection


def _cache_hash(vin: str, candidate: str | None = None) -> str:
    # Keep a VIN-level key for the candidate list and one key per selected variant.
    value = vin if not candidate else f"{vin}\n{candidate}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _get_cached_result(vin: str, candidate: str | None = None) -> dict[str, Any] | None:
    # Süresi dolmamış eşleşmeyi bul; ham VIN veritabanında tutulmaz.
    now = datetime.now(timezone.utc)
    vin_hash = _cache_hash(vin, candidate)
    with _connect_cache() as connection:
        row = connection.execute(
            "SELECT result_json, cached_at, expires_at FROM catalog_cache WHERE vin_hash = ?",
            (vin_hash,),
        ).fetchone()
    if not row:
        return None
    try:
        expires_at = datetime.fromisoformat(row[2])
    except ValueError:
        return None
    if expires_at <= now:
        return None
    result = json.loads(row[0])
    result["vin"] = vin
    result["cached_at"] = row[1]
    result["cache_hit"] = True
    result = _remove_unidentified_parts(result)
    # Eski önbellekte yalnızca adı okunamayan ürünler varsa onları sunma.
    if result.get("status") == "ok" and not result.get("parts"):
        return None
    return result


def _save_cached_result(vin: str, result: dict[str, Any], candidate: str | None = None) -> None:
    # Sonucu belirlenen TTL süresince sakla ve varsa eski kaydı güncelle.
    now = datetime.now(timezone.utc)
    ttl_hours = max(1, int(os.getenv("AUTOPARTS_CACHE_TTL_HOURS", "168")))
    expires_at = now + timedelta(hours=ttl_hours)
    vin_hash = _cache_hash(vin, candidate)
    stored = {key: value for key, value in result.items() if key not in {"cache_hit", "cached_at", "vin"}}
    with _connect_cache() as connection:
        connection.execute(
            """INSERT INTO catalog_cache (vin_hash, provider, result_json, cached_at, expires_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(vin_hash) DO UPDATE SET
                 provider=excluded.provider,
                 result_json=excluded.result_json,
                 cached_at=excluded.cached_at,
                 expires_at=excluded.expires_at""",
            (
                vin_hash,
                result.get("source", "bosch_web"),
                json.dumps(stored, ensure_ascii=False),
                now.isoformat(),
                expires_at.isoformat(),
            ),
        )


# Bosch araç aramasındaki filtre kutuları (aria-label) ve ruhsat ipuçlarının karşılıkları.
BOSCH_FILTER_LABELS = {"model": "Model tipi", "power_kw": "Güç (kW)", "fuel_type": "Yakıt tipi", "year": "Yıl"}
BOSCH_FUEL_VALUES = {"dizel": "Dizel", "benzin": "Benzin", "lpg": "LPG", "hybrid": "Hibrit", "elektrik": "Elektrik"}


def _bosch_filter_values(hints: dict[str, Any] | None) -> list[tuple[str, str]]:
    """Ruhsat ipuçlarını Bosch filtre kutusu değerlerine çevirir (öncelik sırasıyla)."""
    if not hints:
        return []
    values: list[tuple[str, str]] = []
    model = str(hints.get("model") or "").strip()
    brand = str(hints.get("brand") or "").strip()
    if brand and model.casefold().startswith(brand.casefold()):
        model = model[len(brand):].strip(" :-")
    if model:
        values.append((BOSCH_FILTER_LABELS["model"], model))
    kw = hints.get("power_kw")
    if kw:
        values.append((BOSCH_FILTER_LABELS["power_kw"], f"{float(kw):.2f}"))
    fuel = str(hints.get("fuel_type") or "").replace("İ", "I").replace("ı", "i").lower()
    for key, label in BOSCH_FUEL_VALUES.items():
        if key in fuel or (key == "dizel" and ("dies" in fuel or "motorin" in fuel)) or (key == "hybrid" and "hib" in fuel):
            values.append((BOSCH_FILTER_LABELS["fuel_type"], label))
            break
    year = hints.get("year")
    if year:
        values.append((BOSCH_FILTER_LABELS["year"], str(int(year))))
    return values


def _dismiss_privacy_banner(page: Any) -> None:
    """Bosch'un çerez penceresini kapatır (önce 'reddet', olmazsa pencereyi DOM'dan kaldırır)."""
    try:
        for name in ("Tümünü reddet", "Reddet", "Sadece gerekli çerezler"):
            button = page.get_by_role("button", name=name, exact=True)
            if button.count() and button.first.is_visible():
                button.first.click(timeout=3000)
                page.wait_for_timeout(300)
                break
        page.evaluate("document.querySelectorAll('dock-privacy-settings').forEach(e => e.remove())")
    except PlaywrightError:
        pass


def _click(locator: Any) -> None:
    """Normal tıklama; üstte başka bir katman varsa öğeye doğrudan tıklama olayı gönderir."""
    try:
        locator.click(timeout=3000)
    except PlaywrightError:
        locator.dispatch_event("click")


def _apply_bosch_filters(page: Any, hints: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    """Bosch'un VIN sonuçlarını ruhsattaki model, güç, yakıt ve yıl bilgileriyle daraltır.

    Bosch bir VIN için yüzlerce sürüm bulduğunda listeyi göstermez ve aramayı daraltmayı ister.
    Yalnızca Bosch'un sunduğu seçenekler seçilir; eşleşen seçenek yoksa o filtre atlanır.
    Uygulanan ve Bosch'ta karşılığı olmayan filtreleri ayrı döndürür.
    """
    applied: list[str] = []
    unavailable: list[str] = []
    _dismiss_privacy_banner(page)
    for label, value in _bosch_filter_values(hints):
        dropdown = page.locator(".A-AA-SearchDropDown").filter(has=page.locator(f'[role="listbox"][aria-label="{label}"]'))
        if not dropdown.count():
            unavailable.append(f"{label}: Bosch filtresinde yok")
            continue
        try:
            _click(dropdown.first.locator('[role="listbox"]'))
            page.wait_for_timeout(300)
            if label == BOSCH_FILTER_LABELS["model"]:
                options = dropdown.first.locator(".A-AA-SearchDropDown__optionItem")
                target = _norm(value)
                matches = [
                    options.nth(index)
                    for index in range(options.count())
                    if target and target in _norm(options.nth(index).inner_text())
                ]
                if len(matches) != 1:
                    page.keyboard.press("Escape")
                    unavailable.append(f"{label}: {value} için tek bir seçenek yok")
                    continue
                option = matches[0]
            else:
                option = dropdown.first.locator(f'.A-AA-SearchDropDown__optionItem[data-value="{value}"]')
                if not option.count():
                    page.keyboard.press("Escape")
                    unavailable.append(f"{label}: {value} seçeneği yok")
                    continue
            _click(option.first)
            page.wait_for_timeout(1500)
            applied.append(f"{label}: {value}")
        except PlaywrightError:
            unavailable.append(f"{label}: uygulanamadı")
            continue
    try:
        page.locator('a[id^="vehicle"]').first.wait_for(state="visible", timeout=6000)
    except PlaywrightTimeoutError:
        pass
    return applied, unavailable


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _clean_part_name(value: str) -> str:
    # Kısa/kırpılmış katalog etiketlerini gerçek ürün adı gibi göstermeyin.
    name = re.sub(r"\s+", " ", value).strip(" .:-")
    if len(name) < 3 or not re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]{3}", name):
        return UNREADABLE_PART_NAME
    return name


def _remove_unidentified_parts(result: dict[str, Any]) -> dict[str, Any]:
    """Do not return a part number if its product name is only a placeholder."""
    if result.get("status") != "ok":
        return result
    categories = []
    for category in result.get("categories", []):
        parts = [
            part for part in category.get("parts", [])
            if _clean_part_name(str(part.get("name") or "")) != UNREADABLE_PART_NAME
            and _norm(str(part.get("name") or "")) != _norm("Bosch yedek parçası")
        ]
        if parts:
            categories.append({**category, "parts": parts})
    cleaned = dict(result)
    cleaned["categories"] = categories
    cleaned["parts"] = [part for category in categories for part in category["parts"]]
    return cleaned


def _extract_parts(page: Any) -> list[dict[str, Any]]:
    # Ürün kartlarından kategori, ad ve parça numarasını ayıkla.
    categories: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    sections = page.locator(".product-result-list__section")
    for section in sections.all():
        section_lines = [line.strip() for line in section.inner_text().splitlines() if line.strip()]
        if not section_lines:
            continue
        category = section_lines[0]
        parts = []
        rows = section.locator(".product-result-list__row")
        for row in rows.all():
            row_text = row.inner_text()
            row_lines = [line.strip() for line in row_text.splitlines() if line.strip()]
            match_and_line = next(
                ((match, line) for line in row_lines if (match := PART_NUMBER_PATTERN.search(line))),
                None,
            )
            if not match_and_line:
                continue
            match, code_line = match_and_line
            part_number = " ".join(match.group(0).split())
            part_name = next((line[:match.start()].strip(" ·|-") for line in row_lines if line == code_line), "")
            if not part_name:
                part_name = next((line for line in row_lines if not PART_NUMBER_PATTERN.search(line) and not line.startswith(("Ürünü", "Ürün Detayları", "Bilgi"))), "")
            part_name = _clean_part_name(part_name)
            if part_name == UNREADABLE_PART_NAME:
                continue
            key = (category.casefold(), part_number.casefold())
            if key in seen:
                continue
            seen.add(key)
            parts.append({"name": part_name, "part_number": part_number})
        if parts:
            categories.append({"category": category, "parts": parts})
    return categories


def _load_all_category_products(page: Any) -> None:
    """Her kategoride gösterilen ürünlerin tamamını gerektiği kadar yükler."""
    # Kategorilerde gizli kalan ürünleri gerektiği kadar aç.
    for section in page.locator(".product-result-list__section").all():
        section_lines = [line.strip() for line in section.inner_text().splitlines() if line.strip()]
        count_match = next((CATEGORY_COUNT_PATTERN.search(line) for line in section_lines[:3] if CATEGORY_COUNT_PATTERN.search(line)), None)
        if not count_match:
            continue
        expected_count = int(count_match.group(1))
        for _ in range(20):
            loaded_count = section.locator(".product-result-list__row").count()
            if loaded_count >= expected_count:
                break
            more = section.locator("button#load-more-button:visible")
            if not more.count():
                break
            more.first.press("Enter", timeout=8000)
            page.wait_for_timeout(300)


class BoschWebCatalog:
    """Bosch Türkiye kataloğundan araç uyumu ve ürün bilgisi okur."""

    def search(
        self,
        vin: str,
        vehicle_hint: dict[str, Any] | None = None,
        selected_candidate: str | None = None,
    ) -> dict[str, Any]:
        # Tarayıcıda VIN'i ara, gerekirse araç sürümünü seç ve parça listesini oku.
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(locale="tr-TR")
                page.goto(BOSCH_CATALOG_URL, wait_until="domcontentloaded", timeout=60000)
                reject_cookies = page.get_by_role("button", name="Tümünü reddet", exact=True)
                if reject_cookies.count() and reject_cookies.first.is_visible():
                    reject_cookies.first.click()
                    reject_cookies.first.wait_for(state="hidden", timeout=8000)
                    page.wait_for_timeout(300)
                # Çerez penceresi (dock-privacy-settings) açık kalırsa filtre tıklamalarını engeller.
                # Onay vermeden yalnızca pencereyi sayfadan kaldır.
                _dismiss_privacy_banner(page)
                search_box = page.locator('input[name="O-AA-VehicleFilter__search"]')
                search_box.wait_for(state="visible", timeout=30000)
                search_box.fill(vin)
                search_box.press("Enter")
                try:
                    page.locator('a[id^="vehicle"]').first.wait_for(state="visible", timeout=12000)
                except PlaywrightTimeoutError:
                    pass

                applied_filters, unavailable_filters = _apply_bosch_filters(page, vehicle_hint)
                candidates = page.locator('a[id^="vehicle"]').all()
                candidate_names = [candidate.inner_text().strip() for candidate in candidates]
                chosen: str | None = None
                ranked = rank_candidates(candidate_names, vehicle_hint)
                ranked_payload = [r.to_dict() for r in ranked] if has_hints(vehicle_hint) else None
                auto_selected = None

                if selected_candidate:
                    matches = [name for name in candidate_names if name == selected_candidate]
                    if len(matches) != 1:
                        browser.close()
                        return {
                            "status": "ambiguous",
                            "source": "bosch_web",
                            "vin": vin,
                            "candidates": candidate_names,
                            "notice": "Bosch seçenekleri değişti; aramayı yenileyip doğru araç sürümünü seçin.",
                        }
                    chosen = matches[0]
                elif len(candidate_names) == 1:
                    chosen = candidate_names[0]
                elif candidate_names and has_hints(vehicle_hint):
                    # Ruhsattaki tam model adı tek adaya uyuyorsa bu, genel motor ipuçlarından daha belirleyicidir.
                    chosen = exact_model_candidate(candidate_names, (vehicle_hint or {}).get("model"))
                    # Model adı yetersizse motor kodu / kW ile tek bir sürüm açıkça öne çıkmasını dene.
                    if not chosen:
                        auto_selected = auto_pick(ranked)
                        if auto_selected:
                            chosen = auto_selected.name

                if candidate_names and not chosen:
                    browser.close()
                    return {
                        "status": "ambiguous",
                        "source": "bosch_web",
                        "vin": vin,
                        "vehicle": vehicle_hint,
                        "candidates": [r.name for r in ranked],
                        "ranked": ranked_payload,
                        "applied_filters": applied_filters,
                        "unavailable_filters": unavailable_filters,
                        "notice": "VIN birden fazla araç seçeneği verdi. Parça uyumluluğunu doğrulamak için doğru motor sürümünü seçin.",
                    }

                if not candidate_names and page.get_by_text(re.compile(r"sonuçlar? bulundu", re.IGNORECASE)).count():
                    browser.close()
                    return {
                        "status": "needs_hints",
                        "source": "bosch_web",
                        "vin": vin,
                        "candidates": [],
                        "applied_filters": applied_filters,
                        "notice": "Bosch bu şasi numarası için çok sayıda araç buldu. Motor gücü (kW), yakıt ve model yılını girerek aramayı daraltın.",
                    }

                if chosen:
                    selected_link = page.locator('a[id^="vehicle"]').filter(has_text=chosen).first
                    selected_link.scroll_into_view_if_needed(timeout=5000)
                    _click(selected_link)
                    # Bosch loads the product view after the vehicle row's click handler runs.
                    page.wait_for_timeout(800)
                try:
                    # Bosch'un araç seçimi sonrası ürün listesini oluşturması bazı sürümlerde
                    # 20 saniyeyi aşabiliyor; erken timeout yanlışlıkla katalog hatası gösterir.
                    page.locator(".product-result-list__section").first.wait_for(state="visible", timeout=45000)
                except PlaywrightTimeoutError as error:
                    body_text = page.locator("body").inner_text().casefold()
                    browser.close()
                    if any(phrase in body_text for phrase in ("parça bulunamadı", "ürün bulunamadı", "sonuç bulunamadı")):
                        raise CatalogNoFitment("Bosch bu araç sürümü için parça eşleşmesi bulamadı.") from error
                    raise CatalogUnavailable("Bosch araç sürümünü seçti ancak parça sonuç ekranı yüklenmedi.") from error

                _load_all_category_products(page)

                parts_by_category = _extract_parts(page)
                if not parts_by_category:
                    browser.close()
                    raise CatalogUnavailable("Bosch sayfasında bu VIN için okunabilir parça sonucu bulunamadı.")
                result = {
                    "status": "ok",
                    "source": "bosch_web",
                    "catalog_url": page.url,
                    "vin": vin,
                    "vehicle": {"selected": chosen} if chosen else vehicle_hint,
                    # Kullanıcı otomatik seçimi değiştirebilsin diye diğer sürümler de döner.
                    "candidates": [r.name for r in ranked] if len(candidate_names) > 1 else [],
                    "ranked": ranked_payload if len(candidate_names) > 1 else None,
                    "auto_selected": bool(auto_selected),
                    "selection_reasons": auto_selected.reasons if auto_selected else [],
                    "applied_filters": applied_filters,
                    "categories": parts_by_category,
                    "parts": [part for category in parts_by_category for part in category["parts"]],
                    "notice": "Parça uyumluluğu Bosch Türkiye ürün kataloğundan alındı; stok ve fiyat bilgisi bu aramada sunulmuyor.",
                }
                browser.close()
                return result
        except CatalogUnavailable:
            raise
        except (PlaywrightError, OSError) as error:
            raise CatalogUnavailable(f"Bosch kataloğuna şu an bağlanılamıyor: {error}") from error


def search_parts(
    vin: str,
    query: str | None = None,
    vehicle_hint: dict[str, Any] | None = None,
    selected_candidate: str | None = None,
) -> dict[str, Any]:
    """VIN ile ara, sonucu önbelleğe al ve istenirse ürünlere göre filtrele."""
    # Önce önbelleğe bak; yoksa Bosch'tan ara ve başarılı sonucu sakla.
    normalized_vin = vin.strip().upper()
    cached = _get_cached_result(normalized_vin)
    if selected_candidate:
        selected_cache = _get_cached_result(normalized_vin, selected_candidate)
        if selected_cache and selected_cache.get("status") == "ok":
            return _filter_result(selected_cache, query)
    if cached:
        cached_name = (cached.get("vehicle") or {}).get("selected")
        cached_candidates = cached.get("candidates") or []
        if selected_candidate and cached_name == selected_candidate and cached.get("status") == "ok":
            _save_cached_result(normalized_vin, cached, selected_candidate)
            return _filter_result(cached, query)
        if not selected_candidate and len(cached_candidates) > 1:
            # Reuse the known Bosch options but recalculate match reasons with current code/hints.
            ranked = rank_candidates(cached_candidates, vehicle_hint)
            return {
                "status": "ambiguous",
                "source": cached.get("source", "bosch_web"),
                "vin": normalized_vin,
                "vehicle": vehicle_hint,
                "candidates": [item.name for item in ranked],
                "ranked": [item.to_dict() for item in ranked] if has_hints(vehicle_hint) else None,
                "applied_filters": cached.get("applied_filters", []),
                "unavailable_filters": cached.get("unavailable_filters", []),
                "notice": "Kayıtlı Bosch seçenekleri ruhsat bilgileriyle eşleştirildi. Uygun sürümü seçin.",
                "cache_hit": True,
            }
        model_hint = (vehicle_hint or {}).get("model")
        # Only reuse a single-vehicle cache when it does not contradict the registration model.
        if not selected_candidate and not cached_candidates and (
            not model_hint or (cached_name and exact_model_candidate([cached_name], model_hint))
        ):
            return _filter_result(cached, query)

    # Geçici tarayıcı veya ağ hatalarında bir kez daha dene; gerçek eşleşme yoksa tekrarlama.
    for attempt in range(2):
        try:
            result = BoschWebCatalog().search(normalized_vin, vehicle_hint, selected_candidate)
            break
        except CatalogNoFitment:
            raise
        except CatalogUnavailable:
            if attempt == 1:
                raise
    if result["status"] == "ambiguous":
        _save_cached_result(normalized_vin, result)
    elif result["status"] == "ok":
        selected_name = (result.get("vehicle") or {}).get("selected")
        if selected_name:
            _save_cached_result(normalized_vin, result, selected_name)
        if result.get("candidates"):
            candidate_list = {
                "status": "ambiguous",
                "source": result.get("source", "bosch_web"),
                "vin": normalized_vin,
                "candidates": result["candidates"],
                "ranked": result.get("ranked"),
                "applied_filters": result.get("applied_filters", []),
                "unavailable_filters": result.get("unavailable_filters", []),
                "notice": "Kayıtlı Bosch seçenekleri ruhsat bilgileriyle eşleştirildi. Uygun sürümü seçin.",
            }
            _save_cached_result(normalized_vin, candidate_list)
        else:
            _save_cached_result(normalized_vin, result)
    result["cache_hit"] = False
    return _filter_result(result, query)


def _filter_result(result: dict[str, Any], query: str | None) -> dict[str, Any]:
    # İsteğe bağlı parça sorgusuyla kategori ve ürünleri daralt.
    if not query or result.get("status") != "ok":
        return result
    needle = _norm(query)
    categories = []
    for category in result.get("categories", []):
        matched_parts = [
            part for part in category["parts"]
            if needle in _norm(category["category"])
            or needle in _norm(part["name"])
            or needle in _norm(part["part_number"])
        ]
        if matched_parts:
            categories.append({"category": category["category"], "parts": matched_parts})
    filtered = dict(result)
    filtered["query"] = query
    filtered["categories"] = categories
    filtered["parts"] = [part for category in categories for part in category["parts"]]
    return filtered
