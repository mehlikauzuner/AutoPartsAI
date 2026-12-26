"""Bayi fiyatlandırmasının ağsız testleri (bayi sayfa metni örneği gerçek aramadan alınmıştır)."""

import pytest
from fastapi.testclient import TestClient

import src.api.main as main_module
import src.pricing.service as service
from src.pricing import dinamik, suppliers

PAGE = """Arama
Sepet
Stok Kodu
Ref. No
Ürün Adı
Ölçü
Liste Fiyatı
KDV'siz Maliyet
KDV'li Maliyet
İskonto
KRAFTVOLL 13020099
77367379
ROTBASI SAG - SOL EGEA 15>
KAMPANYALI
PROMOSYONLU
ad.
417,74 ₺
204,31 ₺
245,18 ₺
%
5
+3.5
TEKNOROT F-431
77367379
ROTBASI SAG - SOL EGEA 15>
ad.
523,84 ₺
269,69 ₺
323,62 ₺
%3.5
SISMAK 114510
52014014
ROTMILI EGEA 15->
KAMPANYALI
2
2 ad.
1.675,00 ₺
333,61 ₺
400,33 ₺
%
4
+3.5
Yetkili Bilgileri
Dinamik Otomotiv
"""


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOPARTS_CACHE_DB", str(tmp_path / "cache.sqlite3"))


def test_parse_results_reads_rows_prices_and_discounts():
    rows = dinamik.parse_results(PAGE)
    assert [r["stock_code"] for r in rows] == ["KRAFTVOLL 13020099", "TEKNOROT F-431", "SISMAK 114510"]
    first = rows[0]
    assert (first["brand"], first["code"], first["refs"]) == ("KRAFTVOLL", "13020099", ["77367379"])
    assert first["badges"] == ["KAMPANYALI", "PROMOSYONLU"]
    assert (first["list_price"], first["net_price"], first["price_with_vat"]) == (417.74, 204.31, 245.18)
    assert first["discount"] == "%5 +3.5"
    assert rows[1]["discount"] == "%3.5"
    assert rows[2]["unit"] == "2 ad." and rows[2]["list_price"] == 1675.0


def test_search_prices_sorts_and_caches():
    calls = []

    def fake(codes):
        calls.append(codes)
        return {c: dinamik.parse_results(PAGE) for c in codes}

    first = dinamik.search_prices(["77367379"], search=fake)
    assert [r["price_with_vat"] for r in first["77367379"]] == [245.18, 323.62, 400.33]
    dinamik.search_prices(["7736 7379"], search=fake)
    assert calls == [["77367379"]]


CATEGORY = {
    "category": {"key": "on-takim", "title": "Ön takım"},
    "vehicle": "Fiat Egea",
    "sources": [
        {"source": "teknorot", "name": "Teknorot", "status": "ok", "groups": [
            {"label": "Rotbaşı", "parts": [{"name": "Rotbaşı", "part_number": "F-431", "oem": ["77367379"]}]},
            {"label": "Rot Mili", "parts": [{"name": "Rot mili", "part_number": "F-433", "oem": ["52014014"]}]},
        ]},
        {"source": "bosch", "name": "Bosch", "status": "ok", "groups": [
            {"label": "Ön takım", "parts": [{"name": "Ön aks bağlantı kolu", "part_number": "0 986 141 516"}]},
        ]},
        {"source": "repxpert", "name": "REPXPERT", "status": "planned", "groups": []},
    ],
}


def test_collect_items_uses_oem_for_teknorot_and_number_for_bosch():
    items = service.collect_items(CATEGORY)
    assert [(i["query"], i["query_type"]) for i in items] == [
        ("77367379", "OEM"), ("52014014", "OEM"), ("0 986 141 516", "Bosch no")]


def test_quote_endpoint_builds_priced_items(monkeypatch):
    monkeypatch.setattr(service, "fetch_category", lambda key, vin, **kw: CATEGORY)

    def pricer(codes):
        rows = dinamik.parse_results(PAGE)
        return {"offers": {"77367379": sorted(rows[:2], key=lambda r: r["price_with_vat"]), "52014014": rows[2:]},
                "suppliers": [{"id": "dinamik", "name": "Dinamik Otomotiv", "status": "ok", "error": None}]}

    quote = service.build_quote("WVWZZZ1KZAW000002", ["on-takim"], pricer=pricer)
    assert quote["priced_items"] == 2
    assert quote["items"][0]["best"]["stock_code"] == "KRAFTVOLL 13020099"
    assert quote["total_best_with_vat"] == round(245.18 + 400.33, 2)
    assert quote["items"][2]["offers"] == []


def test_quote_endpoint_reports_missing_credentials(monkeypatch):
    from src.pricing import eryaz

    monkeypatch.setattr(eryaz, "reload_env", lambda: None)
    for key in ("YKS_SIFRE", "GUNGOR_SIFRE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(service, "fetch_category", lambda key, vin, **kw: CATEGORY)
    client = TestClient(main_module.app)
    response = client.post("/pricing/quote", json={"vin": "WVWZZZ1KZAW000002", "categories": ["on-takim"]})
    assert response.status_code == 401
    assert "YKS_SIFRE" in response.json()["detail"]


def test_branches_are_attached_and_in_stock_cheapest_wins():
    rows = dinamik.parse_results(PAGE)[:2]
    dinamik.attach_branches(rows, {
        "KRAFTVOLL 13020099": [{"name": "TUZLA", "in_stock": False}, {"name": "06 ADM", "in_stock": False}],
        "TEKNOROT F-431": [{"name": "TUZLA", "in_stock": True}, {"name": "06 ADM", "in_stock": False}],
    })
    assert rows[1]["in_stock_at"] == ["TUZLA"] and rows[0]["in_stock_at"] == []
    # En ucuz (KRAFTVOLL) hiçbir şubede yok -> stokta olan en ucuz (TEKNOROT) seçilir.
    assert service.pick_best(rows) == 1
    # Şube bilgisi yoksa düz en ucuz seçilir.
    assert service.pick_best(dinamik.parse_results(PAGE)) == 0


def test_search_all_merges_suppliers_and_survives_one_failure():
    def ok_search(codes):
        return {c: [dict(r, supplier="A") for r in dinamik.parse_results(PAGE)[1:2]] for c in codes}

    def cheap_search(codes):
        return {c: [dict(r, supplier="B") for r in dinamik.parse_results(PAGE)[:1]] for c in codes}

    def broken(codes):
        raise RuntimeError("site kapalı")

    sups = [suppliers.Supplier("a", "A", lambda: True, ok_search, ()),
            suppliers.Supplier("b", "B", lambda: True, cheap_search, ()),
            suppliers.Supplier("c", "C", lambda: True, broken, ()),
            suppliers.Supplier("d", "D", lambda: False, broken, ("D_KEY",))]
    result = suppliers.search_all(["77367379"], sups)
    assert [o["supplier"] for o in result["offers"]["77367379"]] == ["B", "A"]
    assert {r["id"]: r["status"] for r in result["suppliers"]} == {"a": "ok", "b": "ok", "c": "error"}


def test_quote_uses_market_range_when_no_supplier_offer_is_available():
    quote = service.build_quote(
        "WVWZZZ1KZAW000002",
        [],
        selected_items=[{
            "name": "Sis lambası ampulü",
            "category": "Ampuller",
            "group": "Sis lambası",
            "query": "H1",
            "query_type": "Bosch no",
        }],
        pricer=lambda codes: {"offers": {}, "suppliers": []},
    )

    assert quote["items"][0]["best"] is None
    assert quote["items"][0]["market"] == {
        "minimum": 90, "maximum": 350, "supplier": "Sektör fiyat aralığı",
    }
    assert quote["total_best_with_vat"] == 0
