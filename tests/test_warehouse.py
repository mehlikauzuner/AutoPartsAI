"""Depo: raf düzeni, ürün ekleme ve araç parçalarıyla eşleştirme."""

import pytest
from fastapi.testclient import TestClient

import src.api.main as main_module
from src.warehouse import store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOPARTS_WAREHOUSE_DB", str(tmp_path / "depo.sqlite3"))
    return TestClient(main_module.app)


def _layout(client, racks=3, levels=4, slots=5):
    res = client.put("/warehouse/layout", json={"rack_count": racks, "levels": levels, "slots": slots})
    assert res.status_code == 200
    return res.json()["racks"]


def test_layout_creates_named_racks(client):
    racks = _layout(client)
    assert [r["name"] for r in racks] == ["Raf 1", "Raf 2", "Raf 3"]
    assert all(r["levels"] == 4 and r["slots"] == 5 for r in racks)


def test_add_item_and_match_by_oem_and_barcode(client):
    racks = _layout(client)
    res = client.post("/warehouse/items", json={
        "rack_id": racks[1]["id"], "level": 3, "slot": 2, "barcode": "8680000000017",
        "oem": "77367379, 52014014", "name": "Rot başı", "brand": "Teknorot", "qty": 4,
    })
    assert res.status_code == 200
    assert res.json()["location"] == "Raf 2 · Kat 3 · Göz 2"

    match = client.post("/warehouse/match", json={"codes": ["773 673 79", "F-431", "8680000000017"]}).json()
    assert match["77367379"][0]["qty"] == 4
    assert match["8680000000017"][0]["name"] == "Rot başı"
    assert "F431" not in match


def test_same_item_same_slot_increments_qty(client):
    racks = _layout(client)
    body = {"rack_id": racks[0]["id"], "level": 1, "slot": 1, "oem": "0986424042", "qty": 2}
    client.post("/warehouse/items", json=body)
    item = client.post("/warehouse/items", json=body).json()
    assert item["qty"] == 4
    assert len(client.get("/warehouse/items").json()) == 1


def test_invalid_location_and_missing_codes_are_rejected(client):
    racks = _layout(client, racks=1, levels=2, slots=2)
    bad = client.post("/warehouse/items", json={"rack_id": racks[0]["id"], "level": 3, "slot": 1, "oem": "X1"})
    assert bad.status_code == 422 and "kat" in bad.json()["detail"].lower()
    empty = client.post("/warehouse/items", json={"rack_id": racks[0]["id"], "level": 1, "slot": 1})
    assert empty.status_code == 422


def test_cannot_shrink_layout_over_stocked_slots(client):
    racks = _layout(client, racks=3)
    client.post("/warehouse/items", json={"rack_id": racks[2]["id"], "level": 4, "slot": 5, "oem": "A1"})
    assert client.put("/warehouse/layout", json={"rack_count": 2, "levels": 4, "slots": 5}).status_code == 422
    assert client.put("/warehouse/layout", json={"rack_count": 3, "levels": 3, "slots": 5}).status_code == 422
    assert len(_layout(client, racks=5)) == 5  # raf eklemek serbest


def test_zero_qty_items_do_not_match(client):
    racks = _layout(client)
    item = client.post("/warehouse/items", json={"rack_id": racks[0]["id"], "level": 1, "slot": 1, "oem": "A1"}).json()
    client.patch(f"/warehouse/items/{item['id']}", json={"qty": 0})
    assert client.post("/warehouse/match", json={"codes": ["A1"]}).json() == {}
    assert client.delete(f"/warehouse/items/{item['id']}").status_code == 200
    assert client.delete(f"/warehouse/items/{item['id']}").status_code == 404


def test_search_and_barcode_lookup(client):
    racks = _layout(client)
    client.post("/warehouse/items", json={"rack_id": racks[0]["id"], "level": 2, "slot": 1,
                                          "barcode": "123-456", "oem": "51939949", "name": "Z rot"})
    assert client.get("/warehouse/items", params={"q": "z rot"}).json()[0]["oem"] == "51939949"
    assert client.get("/warehouse/items", params={"q": "5193 9949"}).json()
    assert client.get("/warehouse/barcode/123456").json()[0]["level"] == 2


def test_normalize_code():
    assert store.normalize_code(" 0 986-424.042 ") == "0986424042"
    assert store.normalize_code("bsc-939949") == "BSC939949"


def test_low_stock_flag_and_filter(client):
    racks = _layout(client)
    item = client.post("/warehouse/items", json={"rack_id": racks[0]["id"], "level": 1, "slot": 1,
                                                 "oem": "A1", "qty": 5, "min_qty": 3}).json()
    assert item["low"] is False
    item = client.patch(f"/warehouse/items/{item['id']}", json={"qty": 3, "reason": "Satış"}).json()
    assert item["low"] is True
    assert [it["id"] for it in client.get("/warehouse/items", params={"low": True}).json()] == [item["id"]]
    assert client.get("/warehouse/layout").json()["summary"]["low"] == 1


def test_movements_record_in_out_move_delete(client):
    racks = _layout(client)
    item = client.post("/warehouse/items", json={"rack_id": racks[0]["id"], "level": 1, "slot": 1,
                                                 "oem": "A1", "name": "Rot başı", "qty": 4}).json()
    client.patch(f"/warehouse/items/{item['id']}", json={"qty": 3, "reason": "Satış"})
    moved = client.post(f"/warehouse/items/{item['id']}/move",
                        json={"rack_id": racks[1]["id"], "level": 2, "slot": 3}).json()
    assert moved["location"] == "Raf 2 · Kat 2 · Göz 3"
    client.delete(f"/warehouse/items/{item['id']}")
    kinds = [m["kind"] for m in client.get("/warehouse/movements").json()]
    assert kinds == ["silme", "taşıma", "çıkış", "giriş"]
    sale = client.get("/warehouse/movements").json()[2]
    assert sale["delta"] == -1 and sale["reason"] == "Satış" and sale["label"] == "Rot başı"


def test_first_empty_slot(client):
    racks = _layout(client, racks=2, levels=1, slots=2)
    assert client.get("/warehouse/empty-slot").json()["location"] == "Raf 1 · Kat 1 · Göz 1"
    client.post("/warehouse/items", json={"rack_id": racks[0]["id"], "level": 1, "slot": 1, "oem": "A1"})
    assert client.get("/warehouse/empty-slot").json()["slot"] == 2
    client.post("/warehouse/items", json={"rack_id": racks[0]["id"], "level": 1, "slot": 2, "oem": "A2"})
    assert client.get("/warehouse/empty-slot").json()["rack_id"] == racks[1]["id"]
    assert client.get("/warehouse/empty-slot", params={"rack_id": racks[0]["id"]}).json() is None
