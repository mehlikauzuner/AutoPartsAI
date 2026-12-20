"""Rizline veri kaynağının ağsız birim testleri (HTTP yanıtları taklit edilir)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest

from src.parts_lookup import source_cache
from src.parts_sources.categories import Category, get_category
from src.parts_sources.sources import RizlineSource, VehicleContext


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Her test için izole bir SQLite önbellek dosyası kullanır."""
    monkeypatch.setenv("AUTOPARTS_CACHE_DB", str(tmp_path / "cache.sqlite3"))


def _category() -> Category:
    category = get_category("oto-paspas")
    assert category is not None
    return category


def _search_html(items: list[dict[str, Any]], links: list[str]) -> str:
    payload = {
        "event": "view_item_list",
        "ecommerce": {"items": items},
        "ps_item_links": links,
    }
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"<html><body><script>dataLayer.push({encoded});</script></body></html>"


def _product_html(stock_code: str, years_text: str, section: str = "Açıklama") -> str:
    return (
        "<html><body>"
        f"<div><span>Stok Kodu :</span> <strong>{stock_code}</strong></div>"
        f"<div><span>Uyumlu Yıllar :</span> {years_text}</div>"
        f"<h2>{section}</h2>"
        "</body></html>"
    )


def _mock_http(
    monkeypatch: pytest.MonkeyPatch,
    search_html: str,
    product_pages: dict[str, str] | None = None,
) -> list[tuple[str, dict[str, Any] | None]]:
    """httpx.get çağrılarını yakalayıp ağa çıkmadan sahte HTML yanıtları döndürür."""
    calls: list[tuple[str, dict[str, Any] | None]] = []
    pages = product_pages or {}

    def fake_get(url: str, *, params: dict[str, Any] | None = None, **_: Any) -> httpx.Response:
        calls.append((url, params))
        request = httpx.Request("GET", url, params=params)
        if params and params.get("p") == "search":
            return httpx.Response(200, text=search_html, request=request)
        if url not in pages:
            return httpx.Response(404, text="Not Found", request=request)
        return httpx.Response(200, text=pages[url], request=request)

    monkeypatch.setattr(httpx, "get", fake_get)
    return calls


def test_rizline_extracts_year_from_vehicle_name_when_year_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """vehicle.year None olduğunda yıl vehicle_name içinden çıkarılmalı (NameError fırlatmamalı)."""
    search_page = _search_html(
        items=[
            {"item_id": "101", "item_name": "Fiat Tipo Hatchback 3D Havuzlu Oto Paspas", "price": 1190.0},
            {"item_id": "102", "item_name": "Fiat Tipo Hatchback 3D Oto Paspas Yeni Kasa", "price": 1290.0},
        ],
        links=["/urun/tipo-paspas-2016", "/urun/tipo-paspas-2021"],
    )
    product_pages = {
        "https://www.rizline.com/urun/tipo-paspas-2016": _product_html("RZ-TP16", "2015, 2016, 2017, 2018"),
        "https://www.rizline.com/urun/tipo-paspas-2021": _product_html("RZ-TP21", "2021, 2022, 2023"),
    }
    calls = _mock_http(monkeypatch, search_page, product_pages)

    vehicle = VehicleContext(
        vin="ZFA35600006A00001",
        vehicle_name="Fiat Tipo 1.4 T-jet Hatchback • 2016 • 88kW",
        year=None,
    )
    result = RizlineSource().fetch(vehicle, _category())

    assert result["status"] == "ok"
    assert result["subtitle"] == "Fiat Tipo 2016"
    assert calls[0] == ("https://www.rizline.com/index.php", {"p": "search", "search": "Fiat Tipo 2016"})
    assert result["count"] == 1
    assert result["groups"][0]["parts"][0]["part_number"] == "RZ-TP16"


def test_rizline_groups_products_reads_stock_code_and_filters_incompatible_years(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Uyumlu ürünler 'Oto paspas' ve 'Bagaj havuzu' olarak gruplanmalı, stok kodu okunmalı ve uyumsuz yıllar elenmeli."""
    search_page = _search_html(
        items=[
            {"item_id": "201", "item_name": "Fiat Egea Sedan 3D Havuzlu Oto Paspas", "price": 1250.5},
            {"item_id": "202", "item_name": "Fiat Egea Sedan 3D Bagaj Havuzu", "price": 850.0},
            {"item_id": "203", "item_name": "Fiat Egea Cross 3D Havuzlu Oto Paspas", "price": 1350.0},
            {"item_id": "204", "item_name": "Renault Clio 3D Havuzlu Oto Paspas", "price": 1100.0},
        ],
        links=[
            "urun/egea-oto-paspas",
            "urun/egea-bagaj-havuzu",
            "urun/egea-cross-paspas",
            "urun/clio-oto-paspas",
        ],
    )
    product_pages = {
        "https://www.rizline.com/urun/egea-oto-paspas": _product_html(
            "RZ-34101", "2015, 2016, 2017, 2018", section="Açıklama"
        ),
        "https://www.rizline.com/urun/egea-bagaj-havuzu": _product_html(
            "RZ-34202", "2015 2016 2017 2018 2019", section="Taksit Seçenekleri"
        ),
        "https://www.rizline.com/urun/egea-cross-paspas": _product_html(
            "RZ-34999", "2021 2022 2023", section="Yorumlar"
        ),
    }
    calls = _mock_http(monkeypatch, search_page, product_pages)

    vehicle = VehicleContext(vin="ZFA35600006A00002", brand="Fiat", model="Egea", year=2017)
    result = RizlineSource().fetch(vehicle, _category())

    assert result["status"] == "ok"
    assert result["count"] == 2
    groups_by_label = {group["label"]: group["parts"] for group in result["groups"]}
    assert list(groups_by_label.keys()) == ["Oto paspas", "Bagaj havuzu"]

    mat = groups_by_label["Oto paspas"][0]
    assert mat["part_number"] == "RZ-34101"
    assert mat["brand"] == "Rizline"
    assert mat["url"] == "https://www.rizline.com/urun/egea-oto-paspas"
    assert "1.250,50 ₺" in mat["info"]
    assert "Uyumlu yıllar: 2015–2018" in mat["info"]

    trunk = groups_by_label["Bagaj havuzu"][0]
    assert trunk["part_number"] == "RZ-34202"
    assert trunk["url"] == "https://www.rizline.com/urun/egea-bagaj-havuzu"

    # Başka araca ait Clio sayfasına hiç gidilmemeli, uyumsuz yıllı RZ-34999 elenmeli.
    fetched_urls = {url for url, _ in calls}
    assert "https://www.rizline.com/urun/clio-oto-paspas" not in fetched_urls
    all_part_numbers = [part["part_number"] for group in result["groups"] for part in group["parts"]]
    assert "RZ-34999" not in all_part_numbers


def test_rizline_caches_ok_for_7_days_and_empty_for_quarter_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Başarılı sonuçlar 7 gün, boş sonuçlar 0.25 gün süreyle önbelleklenmeli."""
    recorded_ttls: list[tuple[str, str, str, float]] = []
    real_cache_set = source_cache.cache_set

    def spy_cache_set(provider: str, key: str, value: dict[str, Any], ttl_days: float) -> None:
        recorded_ttls.append((provider, key, value["status"], ttl_days))
        real_cache_set(provider, key, value, ttl_days)

    monkeypatch.setattr(source_cache, "cache_set", spy_cache_set)

    # 1) Başarılı sonuç -> ttl_days = 7
    ok_search = _search_html(
        items=[{"item_id": "301", "item_name": "Volkswagen Golf 3D Havuzlu Oto Paspas", "price": 1400.0}],
        links=["/urun/golf-paspas"],
    )
    ok_calls = _mock_http(
        monkeypatch,
        ok_search,
        {"https://www.rizline.com/urun/golf-paspas": _product_html("RZ-VW701", "2014 2015 2016")},
    )
    ok_vehicle = VehicleContext(vin="WVWZZZAUZGW000001", brand="Volkswagen", model="Golf", year=2015)
    first_ok = RizlineSource().fetch(ok_vehicle, _category())
    second_ok = RizlineSource().fetch(ok_vehicle, _category())

    assert first_ok["status"] == "ok"
    assert second_ok["cache_hit"] is True
    assert len(ok_calls) == 2  # İkinci çağrı önbellekten dönmeli (ek HTTP isteği yapılmamalı).

    # 2) Boş sonuç (arama sonucunda eşleşen ürün yok) -> ttl_days = 0.25
    empty_calls = _mock_http(monkeypatch, _search_html(items=[], links=[]))
    empty_vehicle = VehicleContext(vin="WVWZZZAUZGW000002", brand="Lada", model="Vega", year=2004)
    first_empty = RizlineSource().fetch(empty_vehicle, _category())
    second_empty = RizlineSource().fetch(empty_vehicle, _category())

    assert first_empty["status"] == "empty"
    assert second_empty["cache_hit"] is True
    assert len(empty_calls) == 1

    # 3) Boş sonuç (aday ürün var ancak yıl uyumsuz) -> ttl_days = 0.25
    _mock_http(
        monkeypatch,
        ok_search,
        {"https://www.rizline.com/urun/golf-paspas": _product_html("RZ-VW701", "2019 2020 2021")},
    )
    year_mismatch_vehicle = VehicleContext(vin="WVWZZZAUZGW000003", brand="Volkswagen", model="Golf", year=2012)
    mismatch_empty = RizlineSource().fetch(year_mismatch_vehicle, _category())
    assert mismatch_empty["status"] == "empty"

    assert recorded_ttls == [
        ("rizline", "Volkswagen Golf 2015", "ok", 7),
        ("rizline", "Lada Vega 2004", "empty", 0.25),
        ("rizline", "Volkswagen Golf 2012", "empty", 0.25),
    ]

    # Önbellek süresi davranışını zamanı ileri sararak doğrula (boş: 6 saat, başarılı: 7 gün).
    real_datetime = datetime

    def advance_clock(delta: timedelta) -> None:
        class _FakeDateTime:
            @staticmethod
            def now(tz: Any = None) -> datetime:
                return real_datetime.now(tz) + delta

            @staticmethod
            def fromisoformat(value: str) -> datetime:
                return real_datetime.fromisoformat(value)

        monkeypatch.setattr(source_cache, "datetime", _FakeDateTime)

    # 5 saat sonra hem başarılı hem boş sonuçlar hâlâ önbellekte olmalı.
    advance_clock(timedelta(hours=5))
    assert source_cache.cache_get("rizline", "Volkswagen Golf 2015") is not None
    assert source_cache.cache_get("rizline", "Lada Vega 2004") is not None
    assert source_cache.cache_get("rizline", "Volkswagen Golf 2012") is not None

    # 7 saat sonra (0.25 gün doldu) boş sonuçlar düşmeli, başarılı sonuç kalmalı.
    advance_clock(timedelta(hours=7))
    assert source_cache.cache_get("rizline", "Lada Vega 2004") is None
    assert source_cache.cache_get("rizline", "Volkswagen Golf 2012") is None
    assert source_cache.cache_get("rizline", "Volkswagen Golf 2015") is not None

    # 6 gün 23 saat sonra başarılı sonuç hâlâ önbellekte olmalı; 7 gün 1 saat sonra düşmeli.
    advance_clock(timedelta(days=6, hours=23))
    assert source_cache.cache_get("rizline", "Volkswagen Golf 2015") is not None
    advance_clock(timedelta(days=7, hours=1))
    assert source_cache.cache_get("rizline", "Volkswagen Golf 2015") is None
