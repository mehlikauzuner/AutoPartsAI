from typing import Optional
from pydantic import BaseModel, Field, field_validator


class PartRequest(BaseModel):
    """Kullanıcının parça talebini temsil eder."""

    part_name: str = Field(..., min_length=1, description="Talep edilen parça adı")
    brand_preference: Optional[str] = None
    quantity: int = Field(default=1, ge=1)
    notes: Optional[str] = None

    @field_validator("part_name")
    @classmethod
    def validate_part_name(cls, value: str) -> str:
        """Parça adının boş olmasını engeller."""
        value = value.strip()
        if not value:
            raise ValueError("Parça adı boş olamaz")
        return value

    @field_validator("brand_preference", "notes")
    @classmethod
    def clean_optional_text(cls, value: Optional[str]) -> Optional[str]:
        """İsteğe bağlı metin alanlarını temizler."""
        if value is not None:
            return value.strip() or None
        return value
