"""Araç için bulunan parçaları bayi fiyatlarıyla eşleştirip fiyat teklifi üretir.

Akış: şase no -> seçilen kategoriler (ön takım, fren…) -> her parçanın aranacak numarası
(Teknorot parçası için OEM numarası, Bosch parçası için Bosch numarası) -> bayi araması
(tek oturumda) -> her parça için markalara göre teklifler, en ucuzu önerilir.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from src.parts_sources import fetch_category
from src.pricing.market_ranges import suggested_range
from src.pricing.suppliers import NoSupplierConfigured, search_all

# Fiyatlanacak kaynaklar: OEM numarası veren Teknorot ve parça numarası veren Bosch.
PRICED_SOURCES = ("teknorot", "bosch")
MAX_ITEMS_PER_CATEGORY = 15
MAX_OFFERS = 8


def pick_best(offers: list[dict[str, Any]]) -> int:
    """En uygun teklif: şube stok bilgisi varsa stokta olanların en ucuzu, yoksa en ucuzu."""
    if not offers:
        return 0
    known = [i for i, o in enumerate(offers) if o.get("branches")]
    in_stock = [i for i in known if offers[i].get("in_stock_at")]
    if in_stock:
        return min(in_stock, key=lambda i: offers[i]["price_with_vat"])
    return min(range(len(offers)), key=lambda i: offers[i]["price_with_vat"])


def collect_items(category_result: dict[str, Any]) -> list[dict[str, Any]]:
    """Bir kategori sonucundan fiyatlanacak parçaları çıkarır."""
    category = category_result["category"]
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source in category_result.get("sources", []):
        if source.get("source") not in PRICED_SOURCES or source.get("status") != "ok":
            continue
        for group in source.get("groups", []):
            # Bosch'un "Diğer" grubu (kablo, servo…) teklif için gürültü; yuvası olan gruplar fiyatlanır.
            if source["source"] == "bosch" and group["label"] == "Diğer" and len(source["groups"]) > 1:
                continue
            for part in group["parts"]:
                query = (part.get("oem") or [None])[0] if source["source"] == "teknorot" else part["part_number"]
                if query and source["source"] == "teknorot":
                    query = query.strip().rstrip("*").strip()  # Teknorot dipnot yıldızı (ör. 52014014*)
                if not query or not any(ch.isdigit() for ch in query):
                    continue
                key = query.replace(" ", "").upper()
                if key in seen:
                    continue
                seen.add(key)
                items.append({
                    "category": category["title"],
                    "group": group["label"],
                    "name": part["name"],
                    "query": query,
                    "query_type": "OEM" if source["source"] == "teknorot" else "Bosch no",
                    "found_by": f"{source['name']} {part['part_number']}",
                })
    return items[:MAX_ITEMS_PER_CATEGORY]


def build_quote(
    vin: str,
    categories: list[str],
    *,
    selected_items: list[dict[str, Any]] | None = None,
    hints: dict[str, Any] | None = None,
    brand: str | None = None,
    model: str | None = None,
    year: int | None = None,
    type_code: str | None = None,
    pricer: Callable[[list[str]], dict[str, Any]] = search_all,
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    vehicle_name = None
    if selected_items is not None:
        items = [dict(item) for item in selected_items]
        categories = []
    for key in categories:
        result = fetch_category(key, vin, hints=hints, brand=brand, model=model, year=year, type_code=type_code)
        vehicle_name = vehicle_name or result.get("vehicle")
        items.extend(collect_items(result))

    queries = list(dict.fromkeys(item["query"] for item in items))
    found = {"offers": {}, "suppliers": []}
    if queries:
        try:
            found = pricer(queries)
        except NoSupplierConfigured:
            if selected_items is None:
                raise
    total_best = 0.0
    priced = 0
    for item in items:
        code = item["query"].replace(" ", "").upper()
        offers = found["offers"].get(code, [])[:MAX_OFFERS]
        item["market"] = None if offers else suggested_range(item)
        best_index = pick_best(offers)
        item["offers"] = offers
        item["best_index"] = best_index
        item["best"] = offers[best_index] if offers else None
        if offers:
            priced += 1
            total_best += offers[best_index]["price_with_vat"]
    return {
        "suppliers": found["suppliers"],
        "vin": vin,
        "vehicle": vehicle_name,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "items": items,
        "priced_items": priced,
        "total_best_with_vat": round(total_best, 2),
        "notice": "Fiyatlar toptancıların KDV'li maliyetidir; stok ve fiyat sipariş anında kesinleşir.",
    }
