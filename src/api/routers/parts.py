"""Parça arama, kategori kaynakları, muadil (çapraz referans) ve ampul uç noktaları."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from src.models.vehicle import normalize_vin
from src.parts_lookup.catalog import CatalogUnavailable, search_parts
from src.parts_lookup.niken import NikenUnavailable, lookup_bulbs
from src.parts_sources import CategoryNotFound, VehicleNeedsSelection, fetch_category, list_categories
from src.parts_sources.categories import CATEGORIES, bosch_icon

router = APIRouter()


@router.get("/parts/search")
def get_parts_by_vin(
    vin: str = Query(..., min_length=17, max_length=17),
    q: str | None = Query(
        default=None,
        min_length=1,
        max_length=100,
        description="İsteğe bağlı parça adı, kategorisi veya numarası",
    ),
    candidate: str | None = Query(default=None, max_length=250),
    brand: str | None = Query(default=None, max_length=40, description="Ruhsattaki marka"),
    model: str | None = Query(default=None, max_length=120, description="Ruhsattaki araç model adı"),
    engine_code: str | None = Query(default=None, max_length=8, description="Ruhsattaki motor no harf öneki, ör. DCX"),
    power_kw: int | None = Query(default=None, ge=1, le=2000, description="Ruhsattaki motor gücü (kW)"),
    displacement_cc: int | None = Query(default=None, ge=50, le=20000, description="Silindir hacmi (cm³)"),
    fuel_type: str | None = Query(default=None, max_length=30),
    year: int | None = Query(default=None, ge=1900, le=2100),
):
    # VIN ile katalogda ara; varsa yerel araç bilgisini aday seçimine ipucu yap.
    try:
        normalized_vin = normalize_vin(vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        # Araç eşleşmesini sadece VIN belirler; q yalnızca bulunan parçaları filtreler.
        # Ruhsattan gelen motor bilgileri yalnızca Bosch sürüm seçimini kolaylaştırır.
        hints = {
            key: value
            for key, value in {
                "brand": brand.strip() if brand else None,
                "model": model.strip() if model else None,
                "engine_code": engine_code.strip().upper() if engine_code else None,
                "power_kw": power_kw,
                "displacement_cc": displacement_cc,
                "fuel_type": fuel_type,
                "year": year,
            }.items()
            if value
        }
        result = search_parts(normalized_vin, q, vehicle_hint=hints or None, selected_candidate=candidate)
    except CatalogUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    if result.get("status") == "needs_hints":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "needs_hints",
                "message": result["notice"],
                "candidates": [],
                "applied_filters": result.get("applied_filters", []),
                "vin": normalized_vin,
            },
        )
    if result.get("status") == "ambiguous":
        raise HTTPException(
            status_code=409,
            detail={
                "message": result["notice"],
                "candidates": result.get("candidates", []),
                "ranked": result.get("ranked"),
                "applied_filters": result.get("applied_filters", []),
                "unavailable_filters": result.get("unavailable_filters", []),
                "vin": normalized_vin,
            },
        )
    return {
        **result,
        "categories": [
            {
                **group,
                "icon": bosch_icon(group["category"]),
                "covered": any(
                    category.bosch_category and category.bosch_category.search(group["category"])
                    for category in CATEGORIES
                ),
            }
            for group in result.get("categories", [])
        ],
    }


@router.get("/parts/categories")
def get_part_categories():
    """Arayüzdeki parça butonları ve her birinin kaynakları (Bosch, Niken, Teknorot…)."""
    return list_categories()


@router.get("/parts/by-category/{key}")
def get_parts_by_category(
    key: str,
    vin: str = Query(..., min_length=17, max_length=17),
    engine_code: str | None = Query(default=None, max_length=8),
    power_kw: int | None = Query(default=None, ge=1, le=2000),
    displacement_cc: int | None = Query(default=None, ge=50, le=20000),
    fuel_type: str | None = Query(default=None, max_length=30),
    year: int | None = Query(default=None, ge=1900, le=2100),
    brand: str | None = Query(default=None, max_length=40),
    model: str | None = Query(default=None, max_length=60),
    type_code: str | None = Query(default=None, max_length=25, description="Ruhsattaki tipi (ör. 356)"),
    candidate: str | None = Query(default=None, max_length=250),
):
    """Seçilen parça kategorisi için tüm kaynakların sonuçlarını döndürür.

    Bosch araması VIN başına bir kez yapılır ve önbelleğe alınır; sonraki butonlar
    önbellekten hızlı gelir. Araç sürümü belirsizse 409 döner (önce /parts/search ile seçilmeli).
    """
    try:
        normalized_vin = normalize_vin(vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    hints = {
        k: v
        for k, v in {
            "engine_code": engine_code.strip().upper() if engine_code else None,
            "power_kw": power_kw,
            "displacement_cc": displacement_cc,
            "fuel_type": fuel_type,
            "year": year,
        }.items()
        if v
    }
    try:
        return fetch_category(
            key,
            normalized_vin,
            hints=hints,
            brand=brand,
            model=model,
            year=year,
            type_code=type_code,
            candidate=candidate,
        )
    except CategoryNotFound as error:
        raise HTTPException(status_code=404, detail="Böyle bir parça kategorisi yok.") from error
    except VehicleNeedsSelection as error:
        raise HTTPException(
            status_code=409,
            detail={
                "code": error.result.get("status"),
                "message": error.result.get("notice"),
                "candidates": error.result.get("candidates", []),
                "ranked": error.result.get("ranked"),
                "vin": normalized_vin,
            },
        ) from error


@router.get("/parts/cross-reference")
def get_cross_reference(
    code: str = Query(..., min_length=3, max_length=40, description="Bosch, OEM veya başka marka parça no"),
):
    """Bir parça numarasının TRW (ZF), Brembo ve Teknorot'taki muadillerini bulur."""
    from src.parts_lookup.crossref import cross_reference

    return cross_reference(code)


@router.get("/parts/repxpert/status")
def repxpert_status():
    """REPXPERT hesabı tanımlı mı, geçerli oturum anahtarı var mı (şifre döndürülmez)."""
    from src.parts_lookup.repxpert import status

    return status()


@router.post("/parts/repxpert/login")
def repxpert_login():
    """.env'deki REPXPERT hesabıyla oturum açar (anahtar data/ altında saklanır)."""
    from src.parts_lookup.repxpert import RepxpertUnavailable, login

    try:
        login()
    except RepxpertUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return {"ok": True}


@router.get("/bulbs")
def get_bulbs(
    vehicle: str = Query(..., min_length=3, max_length=250, description="Bosch'ta seçilen araç sürümü"),
    year: int | None = Query(default=None, ge=1950, le=2100),
    body: str | None = Query(default=None, max_length=30, description="Niken kasa tipi, ör. Sedan / Station Wagon"),
):
    # Bosch'un araç adını Niken'in marka/model/yıl seçeneklerine çevirip ampul tiplerini getir.
    try:
        return lookup_bulbs(vehicle, year=year, body=body)
    except NikenUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
