"""Parça kategorisi butonlarının kaynak birleştirme testleri (Bosch/Niken taklit edilir)."""

from fastapi.testclient import TestClient

import src.api.main as main_module
import src.parts_sources.service as service
from src.parts_sources.sources import SOURCES, NikenSource

VIN = "WVWZZZ1KZAW000002"

BOSCH_RESULT = {
    "status": "ok",
    "catalog_url": "https://example.test/bosch",
    "vehicle": {"selected": "VW Golf VI 1.6 TDI • 2009 - 2013 • 77kW • CAYC"},
    "categories": [
        {"category": "Filtre Sistemleri", "parts": [
            {"name": "Yağ filtresi", "part_number": "1 457 429 192"},
            {"name": "Hava filtresi", "part_number": "F 026 400 049"},
            {"name": "Filtre, iç kısım", "part_number": "1 987 432 097"},
        ]},
        {"category": "Fren Sistemleri", "parts": [
            {"name": "Fren balatası; Ön", "part_number": "0 986 494 104"},
            {"name": "Fren diski; Ön", "part_number": "0 986 479 098"},
        ]},
    ],
}

client = TestClient(main_module.app)


def _fake_search(result):
    def fake(vin, query=None, vehicle_hint=None, selected_candidate=None):
        return result
    return fake


def test_categories_list_has_buttons_and_sources():
    body = client.get("/parts/categories").json()
    keys = [c["key"] for c in body]
    assert {"on-takim", "filtre", "silecek", "fren", "ampul"} <= set(keys)
    on_takim = next(c for c in body if c["key"] == "on-takim")
    assert on_takim["sources"][0] == {"id": "teknorot", "name": "Teknorot", "planned": False}
    fren = next(c for c in body if c["key"] == "fren")
    assert [s["id"] for s in fren["sources"]] == ["bosch", "trw", "brembo"]


def test_filter_category_groups_bosch_parts(monkeypatch):
    monkeypatch.setattr(service, "search_parts", _fake_search(BOSCH_RESULT))
    body = client.get("/parts/by-category/filtre", params={"vin": VIN}).json()
    bosch = body["sources"][0]
    assert bosch["status"] == "ok"
    labels = {g["label"]: [p["part_number"] for p in g["parts"]] for g in bosch["groups"]}
    assert labels["Yağ filtresi"] == ["1 457 429 192"]
    assert labels["Polen filtresi"] == ["1 987 432 097"]
    assert body["total"] == 3


def test_front_axle_passes_registration_to_teknorot(monkeypatch):
    from src.parts_sources.sources import TeknorotSource

    captured = {}

    def fake_lookup(brand, models, model_year=None, body_code=None):
        captured.update(brand=brand, models=models, year=model_year, body=body_code)
        return {"status": "not_found", "notice": "yok"}

    monkeypatch.setattr(service, "search_parts", _fake_search(BOSCH_RESULT))
    monkeypatch.setitem(SOURCES, "teknorot", TeknorotSource(lookup=fake_lookup))
    body = client.get("/parts/by-category/on-takim",
                      params={"vin": VIN, "brand": "Volkswagen", "model": "GOLF", "year": 2010, "type_code": "1K"}).json()
    statuses = {s["source"]: s["status"] for s in body["sources"]}
    assert statuses == {"teknorot": "empty", "repxpert": "planned", "bosch": "empty"}
    assert captured == {"brand": "Volkswagen", "models": ["GOLF", "Golf VI"], "year": 2010, "body": "1K"}


def test_bulbs_use_niken_with_bosch_vehicle_name(monkeypatch):
    captured = {}

    def fake_lookup(name, year=None):
        captured.update(name=name, year=year)
        return {"status": "ok", "model": "Golf VI", "year_range": "2008 - 2012",
                "bulbs": [{"position": "Kısa Hüzme Far", "bulb": "H7", "shop_url": None}]}

    monkeypatch.setattr(service, "search_parts", _fake_search(BOSCH_RESULT))
    monkeypatch.setitem(SOURCES, "niken", NikenSource(lookup=fake_lookup))
    body = client.get("/parts/by-category/ampul", params={"vin": VIN, "year": 2010}).json()
    niken = body["sources"][0]
    assert niken["status"] == "ok"
    assert niken["groups"][0]["parts"][0]["part_number"] == "H7"
    assert captured == {"name": BOSCH_RESULT["vehicle"]["selected"], "year": 2010}


def test_ambiguous_vehicle_returns_409(monkeypatch):
    monkeypatch.setattr(service, "search_parts", _fake_search(
        {"status": "ambiguous", "notice": "Sürüm seçin", "candidates": ["A", "B"]}))
    response = client.get("/parts/by-category/fren", params={"vin": VIN})
    assert response.status_code == 409
    assert response.json()["detail"]["candidates"] == ["A", "B"]


def test_selected_candidate_is_forwarded_to_catalog(monkeypatch):
    candidate = "VW Golf VI 1.6 TDI • 2009 - 2013 • 77kW • CAYC"
    captured = {}

    def fake_search(vin, query=None, vehicle_hint=None, selected_candidate=None):
        captured["candidate"] = selected_candidate
        return BOSCH_RESULT

    monkeypatch.setattr(service, "search_parts", fake_search)
    response = client.get(
        "/parts/by-category/filtre",
        params={"vin": VIN, "candidate": candidate},
    )

    assert response.status_code == 200
    assert captured["candidate"] == candidate


def test_unknown_category_is_404():
    assert client.get("/parts/by-category/yok", params={"vin": VIN}).status_code == 404
