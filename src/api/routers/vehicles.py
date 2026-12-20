"""Araç doğrulama, demo VIN sorgulama ve parça talebi uç noktaları."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from src.models.part import PartRequest
from src.models.vehicle import Vehicle, normalize_vin
from src.parts_lookup.catalog import lookup_vehicle

router = APIRouter()


@router.post("/vehicles", response_model=Vehicle)
def create_vehicle(vehicle: Vehicle):
    # Araç bilgilerini doğrula ve geri döndür
    return vehicle


@router.get("/vehicles/lookup/{vin}", response_model=Vehicle)
def get_vehicle_by_vin(vin: str):
    # VIN biçimini doğrula ve yalnızca yerel sentetik demo kayıtlarında ara.
    try:
        normalized_vin = normalize_vin(vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    vehicle = lookup_vehicle(normalized_vin)
    if vehicle is None:
        raise HTTPException(
            status_code=404,
            detail="Bu VIN demo veri kümesinde bulunamadı. Şimdilik yalnızca sentetik test VIN'leri destekleniyor.",
        )
    return vehicle


@router.post("/part-requests", response_model=PartRequest)
def create_part_request(request: PartRequest):
    # Parça talebini doğrula ve geri döndür
    return request
