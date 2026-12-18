from datetime import date
from typing import Optional
from pydantic import BaseModel, Field, field_validator

from src.vehicle_detection.vin import normalize_vin


class Vehicle(BaseModel):
    """Aracı ve kimlik bilgilerini temsil eder."""

    vin: str = Field(..., min_length=17, max_length=17)
    brand: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    year: int = Field(..., ge=1900, le=date.today().year)
    engine: Optional[str] = None
    fuel_type: Optional[str] = None
    # Ruhsattan okunabilen ve Bosch sürüm seçiminde kullanılan motor bilgileri
    power_kw: Optional[int] = Field(default=None, ge=1, le=2000)
    displacement_cc: Optional[int] = Field(default=None, ge=50, le=20000)
    engine_number: Optional[str] = None
    engine_code: Optional[str] = None

    @field_validator("vin")
    @classmethod
    def validate_vin(cls, value: str) -> str:
        # VIN biçimini ortak Türkiye doğrulayıcısıyla denetle.
        return normalize_vin(value)

    @field_validator("brand", "model")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        """Marka ve model alanlarının boş olmasını engeller."""
        value = value.strip()
        if not value:
            raise ValueError("Bu alan boş olamaz")
        return value
