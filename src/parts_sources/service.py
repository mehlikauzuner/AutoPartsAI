"""Bir kategori için tüm kaynakları sorgulayıp tek yanıt üretir."""

from __future__ import annotations

import re
from typing import Any

from src.parts_lookup.catalog import CatalogNoFitment, CatalogUnavailable, search_parts
from src.parts_sources.categories import CATEGORIES, get_category
from src.parts_sources.sources import SOURCES, PlannedSource, VehicleContext


class CategoryNotFound(KeyError):
    pass


class VehicleNeedsSelection(Exception):
    """Bosch VIN için birden çok sürüm buldu ya da motor bilgisi istiyor."""

    def __init__(self, result: dict[str, Any]):
        super().__init__(result.get("notice", ""))
        self.result = result


def list_categories() -> list[dict[str, Any]]:
    return [
        {
            "key": c.key,
            "title": c.title,
            "subtitle": c.subtitle,
            "icon": c.icon,
            "sources": [{"id": s, "name": SOURCES[s].name,
                         "planned": isinstance(SOURCES[s], PlannedSource)} for s in c.sources],
        }
        for c in CATEGORIES
    ]


def _year_from(name: str | None) -> int | None:
    match = re.search(r"(19|20)\d{2}", name or "")
    return int(match.group(0)) if match else None


def fetch_category(
    key: str,
    vin: str,
    hints: dict[str, Any] | None = None,
    brand: str | None = None,
    model: str | None = None,
    year: int | None = None,
    type_code: str | None = None,
) -> dict[str, Any]:
    category = get_category(key)
    if category is None:
        raise CategoryNotFound(key)

    vehicle = VehicleContext(vin=vin, hints=hints or {}, brand=brand, model=model, year=year, type_code=type_code)
    needs_rizline_fitment = "rizline" in category.sources and (not brand or not model or not year)
    if {"bosch", "niken", "trw", "brembo"} & set(category.sources) or not brand or needs_rizline_fitment:
        try:
            result = search_parts(vin, vehicle_hint=hints or None)
        except (CatalogUnavailable, CatalogNoFitment) as error:
            vehicle.bosch_error = str(error)
        else:
            if result.get("status") in {"ambiguous", "needs_hints"}:
                raise VehicleNeedsSelection(result)
            vehicle.bosch_result = result
            vehicle.vehicle_name = (result.get("vehicle") or {}).get("selected")
            vehicle.year = vehicle.year or (hints or {}).get("year") or _year_from(vehicle.vehicle_name)

    sources = [SOURCES[source_id].fetch(vehicle, category) for source_id in category.sources]
    return {
        "category": {"key": category.key, "title": category.title, "subtitle": category.subtitle,
                     "icon": category.icon},
        "vin": vin,
        "vehicle": vehicle.vehicle_name,
        "sources": sources,
        "total": sum(s.get("count", 0) for s in sources),
    }
