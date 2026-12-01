import shutil
from pathlib import Path

import pytest

from src.vehicle_detection.ocr import extract_text
from src.vehicle_detection.parser import extract_vehicle_info


def test_demo_registration_ocr_extracts_vehicle_fields():
    # Tesseract veya Türkçe modeli kurulu değilse bu entegrasyon testini atla.
    if not shutil.which("tesseract"):
        pytest.skip("Tesseract kurulu değil")
    try:
        import pytesseract

        if "tur" not in pytesseract.get_languages(config=""):
            pytest.skip("Tesseract Türkçe dil modeli kurulu değil")
    except pytesseract.TesseractNotFoundError:
        pytest.skip("Tesseract çalıştırılamadı")

    image = Path(__file__).resolve().parents[1] / "data" / "test_ruhsat_1.png"
    vehicle = extract_vehicle_info(extract_text(str(image)))

    assert vehicle.vin == "VF1RJA002M0000001"
    assert (vehicle.brand, vehicle.model, vehicle.year) == ("Renault", "Clio", 2021)
    assert vehicle.engine == "1.0 TCe 100"

