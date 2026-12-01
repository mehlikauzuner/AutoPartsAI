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


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BOSCH_CATALOG_URL = "https://www.boschaftermarket.com/tr/tr/urunler/-/Auto_parts_and_accessories/"
DEFAULT_CACHE_DB = PROJECT_ROOT / "data" / "autoparts_cache.sqlite3"
PART_NUMBER_PATTERN = re.compile(r"(?<![A-Z0-9])(?:[A-Z]?\d{1,4})(?:\s+[A-Z0-9]{2,4}){2,}(?![A-Z0-9])", re.IGNORECASE)
CATEGORY_COUNT_PATTERN = re.compile(r"\((\d+)\)")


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


def _get_cached_result(vin: str) -> dict[str, Any] | None:
    # Süresi dolmamış eşleşmeyi bul; ham VIN veritabanında tutulmaz.
    now = datetime.now(timezone.utc)
    vin_hash = hashlib.sha256(vin.encode("ascii")).hexdigest()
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
    return result


def _save_cached_result(vin: str, result: dict[str, Any]) -> None:
    # Sonucu belirlenen TTL süresince sakla ve varsa eski kaydı güncelle.
    now = datetime.now(timezone.utc)
    ttl_hours = max(1, int(os.getenv("AUTOPARTS_CACHE_TTL_HOURS", "168")))
    expires_at = now + timedelta(hours=ttl_hours)
    vin_hash = hashlib.sha256(vin.encode("ascii")).hexdigest()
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


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _clean_part_name(value: str) -> str:
    # Kısa/kırpılmış katalog etiketlerini gerçek ürün adı gibi göstermeyin.
    name = re.sub(r"\s+", " ", value).strip(" .:-")
    if len(name) < 3 or not re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]{3}", name):
        return "Ürün adı katalogda okunamadı"
    return name


def _candidate_score(candidate: str, hints: dict[str, Any] | None) -> tuple[int, int]:
    # Bosch birden fazla araç döndürürse yerel araç bilgileriyle adayları sırala.
    if not hints:
        return 0, 0
    candidate_norm = _norm(candidate)
    score = 0
    required = 0
    for key in ("brand", "model", "year", "engine"):
        value = hints.get(key)
        if value is None or not str(value).strip():
            continue
        required += 1
        token = _norm(str(value))
        matches = bool(token and token in candidate_norm)
        if key == "engine" and not matches:
            displacement = re.search(r"\b(\d{3,5})\s*(?:cm(?:3|³)?)?\b", str(value), re.IGNORECASE)
            if displacement:
                liters = format(round(int(displacement.group(1)) / 1000, 1), ".1f")
                matches = bool(re.search(rf"(?<!\d){re.escape(liters)}(?!\d)", candidate, re.IGNORECASE))
        if matches:
            score += 1
        elif key in {"brand", "model"}:
            return -1, required
    fuel = _norm(str(hints.get("fuel_type") or ""))
    if fuel:
        if any(word in fuel for word in ("benzin", "petrol")) and "lpg" in candidate_norm:
            score -= 1
        elif any(word in fuel for word in ("diesel", "dizel")) and "dci" in candidate_norm:
            score += 1
        elif "hybrid" in candidate_norm and "hybrid" in fuel:
            score += 1
    return score, required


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
                part_name = next((line for line in row_lines if not PART_NUMBER_PATTERN.search(line) and not line.startswith(("Ürünü", "Ürün Detayları", "Bilgi"))), "Bosch yedek parçası")
            part_name = _clean_part_name(part_name)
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
                search_box = page.locator('input[name="O-AA-VehicleFilter__search"]')
                search_box.wait_for(state="visible", timeout=30000)
                search_box.fill(vin)
                search_box.press("Enter")
                try:
                    page.locator('a[id^="vehicle"]').first.wait_for(state="visible", timeout=12000)
                except PlaywrightTimeoutError:
                    pass

                candidates = page.locator('a[id^="vehicle"]').all()
                candidate_names = [candidate.inner_text().strip() for candidate in candidates]
                chosen: str | None = None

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
                elif candidate_names and vehicle_hint:
                    scored = [(_candidate_score(name, vehicle_hint), name) for name in candidate_names]
                    best_score = max(score[0] for score, _ in scored)
                    best = [name for score, name in scored if score[0] == best_score and best_score >= score[1] and score[1] >= 3]
                    if len(best) == 1:
                        chosen = best[0]

                if candidate_names and not chosen:
                    browser.close()
                    return {
                        "status": "ambiguous",
                        "source": "bosch_web",
                        "vin": vin,
                        "vehicle": vehicle_hint,
                        "candidates": candidate_names,
                        "notice": "VIN birden fazla araç seçeneği verdi. Parça uyumluluğunu doğrulamak için doğru motor sürümünü seçin.",
                    }

                if chosen:
                    page.locator('a[id^="vehicle"]').filter(has_text=chosen).first.press("Enter")
                try:
                    page.locator(".product-result-list__section").first.wait_for(state="visible", timeout=20000)
                except PlaywrightTimeoutError as error:
                    browser.close()
                    raise CatalogNoFitment("Bu VIN için eşleşen parça bulunamadı. VIN ve araç bilgilerini kontrol edin.") from error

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
    if not selected_candidate:
        cached = _get_cached_result(normalized_vin)
        if cached:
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
    if result["status"] == "ok":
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
