import json
from pathlib import Path

from pydantic import ValidationError
import pytest
from src.models.part import PartRequest
from src.models.vehicle import Vehicle
from src.vehicle_detection.vin import generate_synthetic_vin, has_valid_check_digit, model_year_code, with_valid_check_digit


def test_invalid_vin_length():
    with pytest.raises(ValidationError):
        Vehicle(vin="ABC123", brand="BMW", model="320i", year=2020)


def test_invalid_vin_character():
    with pytest.raises(ValidationError):
        Vehicle(vin="WVWZZZ1JZXW00000O", brand="VW", model="Golf", year=2020)


def test_invalid_vin_q_character():
    with pytest.raises(ValidationError):
        Vehicle(vin="WVWZZZ1JQXW000001", brand="VW", model="Golf", year=2020)


def test_invalid_vehicle_year():
    with pytest.raises(ValidationError):
        Vehicle(vin="WVWZZZ1JZXW000001", brand="VW", model="Golf", year=1800)


def test_empty_part_name():
    with pytest.raises(ValidationError):  # Boş parça adı reddedilmeli
        PartRequest(part_name="   ")


def test_zero_quantity():
    with pytest.raises(ValidationError):  # Sıfır adet kabul edilmemeli
        PartRequest(part_name="Fren Balatası", quantity=0)


def test_negative_quantity():
    with pytest.raises(ValidationError):  # Negatif adet kabul edilmemeli
        PartRequest(part_name="Fren Balatası", quantity=-2)


def test_valid_vehicle():
    vehicle = Vehicle(vin="WVWZZZ1JZXW000001", brand="Volkswagen", model="Golf", year=2020)
    assert vehicle.brand == "Volkswagen"  # Marka doğru kaydedilmeli
    assert vehicle.year == 2020  # Model yılı doğru olmalı


def test_valid_part_request():
    request = PartRequest(part_name="Fren Balatası", quantity=2)
    assert request.part_name == "Fren Balatası"  # Parça adı korunmalı
    assert request.quantity == 2  # Adet doğru kaydedilmeli


# Sentetik VIN üretiminin kontrol hanesi ve model yılı konumunu doğrula.
def test_synthetic_vin_check_digit_generation():
    vin = with_valid_check_digit("VF1RJA002M0000001")
    assert len(vin) == 17
    assert vin[8] in "0123456789X"
    assert has_valid_check_digit(vin)


def test_synthetic_vin_generation_sets_model_year_and_check_digit():
    vin = generate_synthetic_vin("VF1RJA00X00000001", 2021)
    assert vin[9] == model_year_code(2021)
    assert has_valid_check_digit(vin)


# Tescil bağlamı bilinmediğinde eski VIN'leri reddetme.
def test_legacy_turkish_vin_input_does_not_require_check_digit_without_registration_context():
    valid_vin = with_valid_check_digit("WVWZZZ1K0AW000002")
    bad_digit = "0" if valid_vin[8] != "0" else "1"
    invalid_vin = valid_vin[:8] + bad_digit + valid_vin[9:]
    # VIN tek başına kapsamı belirlemediği için eski araçların kullanımını sürdür.
    vehicle = Vehicle(vin=invalid_vin, brand="Volkswagen", model="Golf", year=2003)
    assert vehicle.vin == invalid_vin


def test_turkish_vin_can_enforce_check_digit_when_applicability_is_known():
    from src.vehicle_detection.vin import normalize_vin

    valid_vin = with_valid_check_digit("VF1RJA002M0000001")
    bad_digit = "0" if valid_vin[8] != "0" else "1"
    invalid_vin = valid_vin[:8] + bad_digit + valid_vin[9:]
    with pytest.raises(ValueError, match="Türkiye"):
        normalize_vin(invalid_vin, require_check_digit=True)


def test_turkish_vin_requires_numeric_last_four_positions():
    with pytest.raises(ValidationError):
        Vehicle(vin="WVWZZZ1K0AW00000X", brand="VW", model="Golf", year=2020)


def test_synthetic_vehicle_fixtures_have_valid_check_digits():
    # Her demo kaydının 9. kontrol hanesini ve 10. yıl kodunu doğrula.
    fixture = Path(__file__).resolve().parents[1] / "config" / "synthetic_vehicles.json"
    vehicles = json.loads(fixture.read_text(encoding="utf-8"))
    assert all(has_valid_check_digit(vehicle["vin"]) for vehicle in vehicles)
    assert all(vehicle["vin"][9] == model_year_code(vehicle["year"]) for vehicle in vehicles)
