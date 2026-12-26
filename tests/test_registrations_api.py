"""Ruhsat yükleme, kaydetme ve düzeltme uç noktaları (OCR taklit edilir)."""

import io

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
import src.api.routers.registrations as registrations_router
from src.vehicle_detection.ocr import OcrBox, OcrPass, OcrResult


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOPARTS_DB", str(tmp_path / "test.sqlite3"))
    monkeypatch.setenv("AUTOPARTS_REGISTRATION_DIR", str(tmp_path / "images"))
    return TestClient(app)


def _fake_ocr(boxes):
    def fake(path):
        return OcrResult(passes=[OcrPass("test", boxes, 800, 600)], engines=["test"])
    return fake


def _upload(client, image=b"fake-image"):
    return client.post(
        "/vehicles/upload-registration",
        files={"file": ("ruhsat.jpg", io.BytesIO(image), "image/jpeg")},
    )


def test_upload_saves_and_returns_fields(client, monkeypatch, tmp_path):
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr([
        OcrBox("(E) ŞASE NO", 10, 100, 120, 120, 0.9),
        OcrBox("WVWZZZ1KZAW000002", 150, 100, 400, 120, 0.95),
        OcrBox("(P.5) MOTOR NO", 10, 60, 150, 80, 0.9),
        OcrBox("CAYC123456", 180, 60, 330, 80, 0.9),
    ]))
    response = _upload(client)
    assert response.status_code == 200
    body = response.json()
    assert body["vin"] == "WVWZZZ1KZAW000002"
    assert body["engine_number"] == "CAYC123456"
    assert body["engine_code"] == "CAYC"
    assert body["brand"] == "Volkswagen"
    assert "model_year" in body["missing_fields"]
    assert (tmp_path / "images").exists()

    listed = client.get("/registrations").json()
    assert listed[0]["registration_id"] == body["registration_id"]


def test_upload_without_vin_is_saved_and_can_be_corrected(client, monkeypatch):
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr([OcrBox("(R) RENGİ BEYAZ", 10, 10, 200, 30, 0.9)]))
    response = _upload(client)
    assert response.status_code == 422
    record_id = response.json()["detail"]["registration"]["registration_id"]

    fixed = client.patch(f"/registrations/{record_id}", json={"vin": "wvwzzz1kzaw000002", "model_year": 2010})
    assert fixed.status_code == 200
    assert fixed.json()["vin"] == "WVWZZZ1KZAW000002"
    assert fixed.json()["confirmed"] is True
    assert fixed.json()["field_source"]["vin"] == "kullanici"


def test_patch_rejects_invalid_vin(client, monkeypatch):
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr([]))
    record_id = _upload(client).json()["detail"]["registration"]["registration_id"]
    assert client.patch(f"/registrations/{record_id}", json={"vin": "KISA"}).status_code == 422


def test_data_folder_endpoint_rejects_paths_outside_data(client):
    response = client.post("/registrations/from-data-folder", params={"name": "../requirements.txt"})
    assert response.status_code == 404


def test_ocr_accuracy_report_uses_confirmed_corrections(client, monkeypatch):
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr([
        OcrBox("(E) ŞASE NO", 10, 100, 120, 120, 0.9),
        OcrBox("WVWZZZ1KZAW000002", 150, 100, 400, 120, 0.95),
        OcrBox("(P.5) MOTOR NO", 10, 60, 150, 80, 0.9),
        OcrBox("CAYC123456", 180, 60, 330, 80, 0.9),
    ]))
    record_id = _upload(client).json()["registration_id"]
    # Kullanıcı motor numarasını düzeltiyor, şase numarasını aynen onaylıyor.
    client.patch(f"/registrations/{record_id}", json={"engine_number": "CAYC999999"})

    stats = client.get("/registrations/stats").json()
    fields = {f["field"]: f for f in stats["fields"]}
    assert stats["registrations"] == 1 and stats["confirmed"] == 1
    assert fields["vin"]["accuracy"] == 1.0
    assert fields["engine_number"]["accuracy"] == 0.0
    assert fields["vin"]["read_rate"] == 1.0
    assert stats["avg_ocr_seconds"] is not None


def test_evaluate_rereads_saved_images(client, monkeypatch):
    boxes = [OcrBox("(E) ŞASE NO", 10, 100, 120, 120, 0.9), OcrBox("WVWZZZ1KZAW000002", 150, 100, 400, 120, 0.95)]
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr(boxes))
    record_id = _upload(client).json()["registration_id"]
    client.patch(f"/registrations/{record_id}", json={"model_year": 2010})

    report = client.post("/registrations/evaluate").json()
    assert report["evaluated"] == 1
    fields = {f["field"]: f for f in report["fields"]}
    assert fields["vin"]["accuracy"] == 1.0
    assert fields["model_year"]["accuracy"] == 0.0  # OCR yılı okuyamadı, kullanıcı girdi


def test_delete_registration_removes_only_requested_record(client, monkeypatch):
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr([
        OcrBox("(E) ŞASE NO", 10, 100, 120, 120, 0.9),
        OcrBox("WVWZZZ1KZAW000002", 150, 100, 400, 120, 0.95),
    ]))
    first_id = _upload(client, b"first fake image").json()["registration_id"]
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr([
        OcrBox("(E) ŞASE NO", 10, 100, 120, 120, 0.9),
        OcrBox("WVWZZZ1KZAW000003", 150, 100, 400, 120, 0.95),
    ]))
    second_id = _upload(client, b"second fake image").json()["registration_id"]

    response = client.delete(f"/registrations/{first_id}")

    assert response.status_code == 200
    assert response.json() == {"deleted": first_id}
    assert [row["registration_id"] for row in client.get("/registrations").json()] == [second_id]
    assert client.delete(f"/registrations/{first_id}").status_code == 404


def test_delete_all_registrations_returns_deleted_count(client, monkeypatch):
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr([
        OcrBox("(E) ŞASE NO", 10, 100, 120, 120, 0.9),
        OcrBox("WVWZZZ1KZAW000002", 150, 100, 400, 120, 0.95),
    ]))
    _upload(client, b"first fake image")
    monkeypatch.setattr(registrations_router, "read_registration", _fake_ocr([
        OcrBox("(E) ŞASE NO", 10, 100, 120, 120, 0.9),
        OcrBox("WVWZZZ1KZAW000003", 150, 100, 400, 120, 0.95),
    ]))
    _upload(client, b"second fake image")

    response = client.delete("/registrations")

    assert response.status_code == 200
    assert response.json() == {"deleted": 2}
    assert client.get("/registrations").json() == []
