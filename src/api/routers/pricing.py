"""Toptancı (bayi) fiyat sorgulama ve teklif oluşturma uç noktaları."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.models.vehicle import normalize_vin
from src.parts_sources import CategoryNotFound, VehicleNeedsSelection

router = APIRouter()


class SelectedPart(BaseModel):
    key: str
    name: str
    category: str
    group: str
    query: str = Field(min_length=1, max_length=100)
    query_type: str


class QuoteRequest(BaseModel):
    """Fiyat teklifi isteği: şaşe no, kategoriler ve (varsa) ruhsat bilgileri."""

    vin: str
    categories: list[str] = []
    items: list[SelectedPart] | None = None
    brand: Optional[str] = None
    model: Optional[str] = None
    year: Optional[int] = None
    type_code: Optional[str] = None
    engine_code: Optional[str] = None
    power_kw: Optional[int] = None
    displacement_cc: Optional[int] = None
    fuel_type: Optional[str] = None


@router.get("/pricing/status")
def pricing_status():
    """Toptancı hesapları .env'de tanımlı mı (şifre döndürülmez)."""
    from src.pricing.suppliers import supplier_status

    suppliers = supplier_status()
    return {"suppliers": suppliers, "credentials_configured": any(s["configured"] for s in suppliers)}


@router.get("/pricing/search")
def pricing_search(code: str, supplier: str | None = None, fresh: bool = False):
    """Tek bir parça numarasının toptancı fiyatları (önbelleksiz denemek için fresh=true)."""
    from src.pricing.suppliers import SUPPLIERS

    chosen = [s for s in SUPPLIERS if supplier in (None, s.id)]
    if not chosen:
        raise HTTPException(status_code=404, detail="Toptancı bulunamadı")
    out = {}
    for s in chosen:
        if not s.configured():
            out[s.id] = {"error": "hesap tanımlı değil"}
            continue
        try:
            out[s.id] = s.search([code], use_cache=not fresh)
        except Exception as error:
            out[s.id] = {"error": str(error)}
    return out


@router.post("/pricing/quote")
def pricing_quote(request: QuoteRequest):
    """Seçilen kategorilerdeki parçaların bayi fiyatlarını getirir (yazdırılabilir teklif için)."""
    from src.pricing.service import build_quote
    from src.pricing.suppliers import NoSupplierConfigured

    try:
        vin = normalize_vin(request.vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    hints = {
        k: v
        for k, v in {
            "engine_code": request.engine_code,
            "power_kw": request.power_kw,
            "displacement_cc": request.displacement_cc,
            "fuel_type": request.fuel_type,
            "year": request.year,
        }.items()
        if v
    }
    try:
        return build_quote(
            vin,
            request.categories,
            selected_items=[item.model_dump() for item in request.items] if request.items is not None else None,
            hints=hints,
            brand=request.brand,
            model=request.model,
            year=request.year,
            type_code=request.type_code,
        )
    except VehicleNeedsSelection as error:
        raise HTTPException(status_code=409, detail={"message": error.result.get("notice")}) from error
    except CategoryNotFound as error:
        raise HTTPException(status_code=404, detail="Böyle bir parça kategorisi yok.") from error
    except NoSupplierConfigured as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
