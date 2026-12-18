"""Ruhsat görsellerinin uçtan uca OCR testleri (OCR motoru kurulu değilse atlanır)."""

from pathlib import Path

import pytest

from src.vehicle_detection.ocr import extract_text, read_registration
from src.vehicle_detection.parser import extract_vehicle_info
from src.vehicle_detection.registration import parse_registration

DATA = Path(__file__).resolve().parents[1] / "data"

rapidocr = pytest.importorskip("rapidocr_onnxruntime")


def _image(name: str) -> Path:
    path = DATA / name
    if not path.exists():
        pytest.skip(f"{name} yok (data/ klasörü Git'e eklenmez)")
    return path


def test_demo_registration_ocr_extracts_vehicle_fields():
    vehicle = extract_vehicle_info(extract_text(str(_image("test_ruhsat_1.png"))))

    assert vehicle.vin == "VF1RJA002M0000001"
    assert (vehicle.brand, vehicle.model, vehicle.year) == ("Renault", "Clio", 2021)
    assert vehicle.engine == "1.0 TCe 100"


def test_demo_registration_new_parser():
    data = parse_registration(read_registration(_image("test_ruhsat_1.png")))

    assert data.vin == "VF1RJA002M0000001"
    assert data.brand == "Renault"
    assert data.model == "Clio"
    assert data.model_year == 2021
    assert data.fuel_type == "Benzin"


def test_real_registration_photo():
    # Gerçek ruhsat fotoğrafı (düşük çözünürlüklü, değerler etiketlerin üstüne basılmış).
    data = parse_registration(read_registration(_image("ruhsat_gercek_1.jpg")))

    assert data.vin == "NM435600006G51661"
    assert data.engine_number == "552603848059695"
    assert data.brand == "Fiat"
    assert data.model_year == 2017
    assert data.power_kw == 88
    assert data.fuel_type == "Dizel"
    assert data.color == "Beyaz"
    assert data.vehicle_class == "M1"
    assert str(data.first_registration_date) == "2017-06-06"
