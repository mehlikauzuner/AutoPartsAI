from fastapi.testclient import TestClient
from src.api.main import app

client = TestClient(app)


def test_root():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "running"


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_create_vehicle():
    response = client.post("/vehicles", json={
        "vin": "WVWZZZ1JZXW000001",
        "brand": "Volkswagen",
        "model": "Golf",
        "year": 2020
    })
    assert response.status_code == 200  # Basarili istek
    assert response.json()["brand"] == "Volkswagen"  # Dogru arac


def test_create_part_request():
    response = client.post("/part-requests", json={
        "part_name": "Fren Balatasi",
        "quantity": 2
    })
    assert response.status_code == 200  # Basarili istek
    assert response.json()["quantity"] == 2  # Dogru miktar


def test_chat_page():
    response = client.get("/chat")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "AutoPartsAI" in response.text
    assert 'id="fileInput"' in response.text
    assert "/vehicles/upload-registration" in response.text


def test_parts_search_passes_registration_hints(monkeypatch):
    # Ruhsattan gelen motor kodu ve kW, Bosch sürüm seçimine ipucu olarak iletilir.
    import src.api.routers.parts as parts_router

    captured = {}

    def fake_search(vin, query=None, vehicle_hint=None, selected_candidate=None):
        captured.update(vin=vin, hint=vehicle_hint)
        return {"status": "ok", "vin": vin, "categories": [], "parts": [], "auto_selected": True}

    monkeypatch.setattr(parts_router, "search_parts", fake_search)
    response = client.get(
        "/parts/search",
        params={"vin": "WVWZZZ3CZFE504355", "engine_code": "dcx", "power_kw": 88, "fuel_type": "Dizel"},
    )
    assert response.status_code == 200
    assert captured["hint"] == {"engine_code": "DCX", "power_kw": 88, "fuel_type": "Dizel"}
