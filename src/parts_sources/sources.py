"""Parça veri kaynakları.

Her kaynak aynı biçimde sonuç döndürür:

    {
      "source": "bosch", "name": "Bosch", "status": "ok" | "empty" | "planned" | "error" | "ambiguous",
      "groups": [{"label": "Balatalar", "parts": [{"name", "part_number", "brand", "url"}]}],
      "notice": "...", "url": "kaynak sayfası (varsa)"
    }

Yeni bir site eklemek için `PartSource` alt sınıfı yazıp SOURCES sözlüğüne kaydedin.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable
from html import unescape
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor

import httpx

from src.parts_sources.categories import Category


@dataclass
class VehicleContext:
    """Bir kategori sorgusu için bilinen araç bilgileri."""

    vin: str
    vehicle_name: str | None = None          # Bosch'un seçtiği araç sürümü
    year: int | None = None
    brand: str | None = None
    model: str | None = None                 # ruhsattaki ticari ad / model (ör. EGEA)
    type_code: str | None = None             # ruhsattaki tipi (ör. 356 = Teknorot şasi kodu)
    hints: dict[str, Any] = field(default_factory=dict)
    bosch_result: dict[str, Any] | None = None
    bosch_error: str | None = None


def _result(source: "PartSource", status: str, **extra: Any) -> dict[str, Any]:
    return {"source": source.id, "name": source.name, "status": status, "groups": [], **extra}


class PartSource:
    id = ""
    name = ""

    def fetch(self, vehicle: VehicleContext, category: Category) -> dict[str, Any]:
        raise NotImplementedError


class BoschSource(PartSource):
    """Bosch Türkiye kataloğu: VIN araması bir kez yapılır (7 gün önbellek), kategoriye göre süzülür."""

    id = "bosch"
    name = "Bosch"

    def fetch(self, vehicle: VehicleContext, category: Category) -> dict[str, Any]:
        if vehicle.bosch_error:
            return _result(self, "error", notice=vehicle.bosch_error)
        result = vehicle.bosch_result or {}
        if category.bosch_category is None:
            return _result(self, "empty", notice="Bu kategori Bosch kataloğunda yok.")
        parts = [
            {**part, "category": group["category"]}
            for group in result.get("categories", [])
            if category.bosch_category.search(group["category"])
            for part in group["parts"]
        ]
        if not parts:
            return _result(self, "empty", notice="Bosch kataloğunda bu araç için bu kategoride parça bulunamadı.",
                           url=result.get("catalog_url"))

        groups = [{"label": slot.label, "parts": []} for slot in category.slots]
        unmatched = {}
        for part in parts:
            item = {"name": part["name"], "part_number": part["part_number"], "brand": "Bosch"}
            index = next((i for i, slot in enumerate(category.slots) if slot.pattern.search(part["name"])), None)
            if index is None:
                unmatched.setdefault(part["category"], []).append(item)
            else:
                groups[index]["parts"].append(item)
        groups.extend({"label": label, "parts": rows} for label, rows in unmatched.items())
        groups = [group for group in groups if group["parts"]]
        if not groups:
            return _result(self, "empty", notice="Bu kategoride tanımlı parça gruplarıyla eşleşen ürün yok.",
                           url=result.get("catalog_url"))
        visible_count = sum(len(group["parts"]) for group in groups)
        return _result(self, "ok", groups=groups, url=result.get("catalog_url"),
                       count=visible_count, cache_hit=bool(result.get("cache_hit")))


class NikenSource(PartSource):
    """Niken 'Ampulümü Bul': konum bazında ampul tipleri."""

    id = "niken"
    name = "Niken"

    def __init__(self, lookup: Callable[..., dict[str, Any]] | None = None):
        self._lookup = lookup

    def fetch(self, vehicle: VehicleContext, category: Category) -> dict[str, Any]:
        lookup = self._lookup
        if lookup is None:
            from src.parts_lookup.niken import lookup_bulbs as lookup

        name = vehicle.vehicle_name or " ".join(x for x in (vehicle.brand, vehicle.model) if x)
        if not name:
            return _result(self, "error", notice="Ampul araması için araç adı gerekli (önce araç tanımlanmalı).")
        try:
            data = lookup(name, year=vehicle.year)
        except Exception as error:  # Bir kaynağın hatası diğerlerini durdurmaz.
            return _result(self, "error", notice=f"Niken'e ulaşılamadı: {error}")

        def to_group(bulbs: list[dict[str, Any]], label: str) -> dict[str, Any]:
            return {"label": label, "parts": [
                {"name": b["position"], "part_number": b["bulb"], "brand": "Niken", "url": b.get("shop_url")}
                for b in bulbs
            ]}

        if data.get("status") == "ok":
            label = f"{data.get('model', '')} · {data.get('year_range', '')}".strip(" ·")
            return _result(self, "ok", groups=[to_group(data["bulbs"], label or "Ampuller")],
                           count=len(data["bulbs"]), cache_hit=bool(data.get("cache_hit")))
        if data.get("status") == "ambiguous":
            groups = [to_group(v["bulbs"], f"{v['model']} · {v['year_range']}") for v in data["variants"]]
            return _result(self, "ambiguous", groups=groups, notice=data.get("notice"))
        return _result(self, "empty", notice=data.get("notice", "Niken'de bu araç bulunamadı."))


class PlannedSource(PartSource):
    """Henüz bağlanmamış site; arayüzde 'yakında' olarak gösterilir."""

    def __init__(self, source_id: str, name: str, url: str | None = None):
        self.id = source_id
        self.name = name
        self.url = url

    def fetch(self, vehicle: VehicleContext, category: Category) -> dict[str, Any]:
        return _result(self, "planned", url=self.url,
                       notice=f"{self.name} entegrasyonu yakında eklenecek.")


def _bosch_model_name(vehicle_name: str | None) -> str | None:
    """'Fiat Tipo 1.4 T-jet Hatchback • 2016 • …' -> 'Tipo'."""
    if not vehicle_name:
        return None
    from src.parts_lookup.niken import parse_bosch_vehicle

    return parse_bosch_vehicle(vehicle_name).get("model") or None


def _bosch_brand_name(vehicle_name: str | None) -> str | None:
    if not vehicle_name:
        return None
    from src.parts_lookup.niken import parse_bosch_vehicle

    return parse_bosch_vehicle(vehicle_name).get("brand") or None


def _year_from(name: str | None) -> int | None:
    match = re.search(r"(19|20)\d{2}", name or "")
    return int(match.group(0)) if match else None


class TeknorotSource(PartSource):
    """Teknorot ön takım kataloğu: rotbaşı, rot mili, rotil, salıncak… OEM ve çapraz kodlarıyla."""

    id = "teknorot"
    name = "Teknorot"

    def __init__(self, lookup: Callable[..., dict[str, Any]] | None = None):
        self._lookup = lookup

    def fetch(self, vehicle: VehicleContext, category: Category) -> dict[str, Any]:
        lookup = self._lookup
        if lookup is None:
            from src.parts_lookup.teknorot import lookup_front_axle as lookup

        brand = vehicle.brand or _bosch_brand_name(vehicle.vehicle_name)
        if not brand:
            return _result(self, "error", notice="Teknorot araması için marka gerekli.")
        candidates = [c for c in (vehicle.model, _bosch_model_name(vehicle.vehicle_name)) if c]
        try:
            data = lookup(brand, candidates, model_year=vehicle.year, body_code=vehicle.type_code)
        except Exception as error:
            return _result(self, "error", notice=str(error))
        if data.get("status") != "ok":
            return _result(self, "empty", notice=data.get("notice"))

        groups: dict[str, list[dict[str, Any]]] = {}
        for product in data["products"]:
            product_group = (product.get("group") or "").strip()
            if not product_group or product_group.casefold() in {"diğer", "other"}:
                continue
            info = [x for x in (product.get("position"), product.get("qty_per_vehicle") and
                                f"araç başına {product['qty_per_vehicle']} adet", product.get("notes")) if x]
            groups.setdefault(product_group, []).append({
                "name": product.get("description") or product["group"],
                "part_number": product["id"],
                "brand": "Teknorot",
                "url": product.get("url"),
                "info": " · ".join(info),
                "oem": product.get("oem", [])[:6],
                "cross": product.get("cross_codes", [])[:8],
            })
        if not groups:
            return _result(self, "empty", notice="Tanımlı parça gruplarında eşleşen ürün yok.")
        label = f"{data.get('model', '')} · {', '.join(y for y in data.get('years', []) if y)}".strip(" ·")
        notice = None
        if vehicle.type_code and not data.get("body_code_matched"):
            notice = f"Ruhsattaki tip ({vehicle.type_code}) Teknorot şasi kodlarıyla eşleşmedi; yıl aralığına göre listelendi."
        visible_count = sum(len(products) for products in groups.values())
        return _result(self, "ok", groups=[{"label": g, "parts": p} for g, p in groups.items()],
                       count=visible_count, cache_hit=bool(data.get("cache_hit")),
                       subtitle=label, notice=notice)


class CrossRefSource(PartSource):
    """Bosch'un araca uyumlu parçalarını başka markalardaki muadilleriyle eşleştirir (çapraz referans)."""

    def __init__(self, source_id: str, name: str, lookup: Callable[[str], list[dict[str, Any]]] | None = None,
                 max_parts: int = 12):
        self.id = source_id
        self.name = name
        self._lookup = lookup
        self.max_parts = max_parts

    def _get_lookup(self):
        if self._lookup is not None:
            return self._lookup
        from src.parts_lookup.crossref import CROSS_PROVIDERS

        return CROSS_PROVIDERS[self.id][1]

    def fetch(self, vehicle: VehicleContext, category: Category) -> dict[str, Any]:
        bosch = BoschSource().fetch(vehicle, category)
        if bosch["status"] != "ok":
            return _result(self, "empty", notice="Çapraz referans için önce Bosch'ta uyumlu parça bulunmalı.")
        lookup = self._get_lookup()
        jobs = [(group["label"], part) for group in bosch["groups"] for part in group["parts"]
                if group["label"] != "Diğer" and re.search(r"\d", part["part_number"])][: self.max_parts]

        from concurrent.futures import ThreadPoolExecutor

        def run(job):
            label, part = job
            try:
                return label, part, lookup(part["part_number"]), None
            except Exception as error:
                return label, part, [], str(error)

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(run, jobs))
        errors = [e for *_, e in results if e]
        if errors and len(errors) == len(results):
            return _result(self, "error", notice=errors[0])

        groups: dict[str, list[dict[str, Any]]] = {}
        seen = set()
        for label, part, items, _ in results:
            for item in items:
                if item["code"] in seen:
                    continue
                seen.add(item["code"])
                groups.setdefault(label, []).append({
                    "name": item.get("name") or part["name"],
                    "part_number": item["code"],
                    "brand": item.get("brand") or self.name,
                    "url": item.get("url"),
                    "info": " · ".join(item.get("specs", [])[:3]),
                    "cross_from": f"Bosch {part['part_number']}",
                })
        count = sum(len(v) for v in groups.values())
        if not count:
            return _result(self, "empty", notice=f"{self.name} kataloğunda Bosch parçalarının karşılığı bulunamadı.")
        return _result(self, "ok", groups=[{"label": g, "parts": p} for g, p in groups.items()], count=count,
                       subtitle="Bosch numaralarından çapraz referans")


class OemCrossSource(PartSource):
    """Teknorot'un verdiği OEM numaralarından REPXPERT'te marka karşılıklarını bulur (ön takım)."""

    def __init__(self, source_id: str, name: str, lookup: Callable[[str], list[dict[str, Any]]] | None = None,
                 base: "PartSource | None" = None, max_parts: int = 10, max_brands: int = 12):
        self.id = source_id
        self.name = name
        self._lookup = lookup
        self._base = base
        self.max_parts = max_parts
        self.max_brands = max_brands

    def fetch(self, vehicle: VehicleContext, category: Category) -> dict[str, Any]:
        base = (self._base or SOURCES["teknorot"]).fetch(vehicle, category)
        if base["status"] != "ok":
            return _result(self, "empty", notice="Marka karşılıkları için önce Teknorot'tan OEM numarası gelmeli.")
        jobs = [(group["label"], part, part["oem"][0]) for group in base["groups"]
                for part in group["parts"] if part.get("oem")][: self.max_parts]
        try:
            if self._lookup is not None:
                found = {oem: self._lookup(oem) for _, _, oem in jobs}
            else:
                from src.parts_lookup.crossref import clean_code
                from src.parts_lookup.repxpert import repxpert_cross_many

                batch = repxpert_cross_many([oem for _, _, oem in jobs])  # tek tarayıcı oturumu
                found = {oem: batch.get(clean_code(oem), []) for _, _, oem in jobs}
        except Exception as error:
            return _result(self, "error", notice=str(error))
        results = [(label, part, oem, found.get(oem, []), None) for label, part, oem in jobs]

        groups: dict[str, list[dict[str, Any]]] = {}
        for label, part, oem, items, _ in results:
            for item in items[: self.max_brands]:
                groups.setdefault(label, []).append({
                    "name": item.get("name") or part["name"],
                    "part_number": item["code"],
                    "brand": item.get("brand"),
                    "url": item.get("url"),
                    "info": " · ".join([item.get("brand") or ""] + item.get("specs", [])[:2]).strip(" ·"),
                    "cross_from": f"OEM {oem}",
                })
        count = sum(len(v) for v in groups.values())
        if not count:
            return _result(self, "empty", notice="REPXPERT'te bu OEM numaralarının karşılığı bulunamadı.")
        from src.parts_lookup.repxpert import credentials_configured

        notice = None if credentials_configured() else (
            "REPXPERT hesabı tanımlı olmadığı için yalnızca Schaeffler (FAG/LuK/INA) karşılıkları gösteriliyor. "
            "Tüm markalar için .env dosyasına REPXPERT_EMAIL ve REPXPERT_PASSWORD ekleyin.")
        return _result(self, "ok", groups=[{"label": g, "parts": p} for g, p in groups.items()], count=count,
                       subtitle="Teknorot OEM numaralarından marka karşılıkları", notice=notice)


class RizlineSource(PartSource):
    """Rizline'a araç marka/model/yılıyla sorup uyumlu paspas ve bagaj havuzu ürünlerini listeler."""

    id = "rizline"
    name = "Rizline"
    base_url = "https://www.rizline.com/"

    @staticmethod
    def _plain_text(html: str) -> str:
        return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))

    @staticmethod
    def _normal(value: str) -> str:
        value = value.casefold().translate(str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c"}))
        return re.sub(r"[^a-z0-9]+", " ", value).strip()

    def _search(self, brand: str, model: str, year: int | None) -> tuple[list[dict[str, Any]], str]:
        query = " ".join(str(x) for x in (brand, model, year) if x)
        response = httpx.get(
            urljoin(self.base_url, "index.php"),
            params={"p": "search", "search": query},
            headers={"User-Agent": "Mozilla/5.0 (compatible; AutoPartsAI/1.0)"},
            timeout=18,
            follow_redirects=True,
        )
        response.raise_for_status()
        match = re.search(r'dataLayer\.push\((\{"event":"view_item_list".*?\})\);', response.text, re.DOTALL)
        if not match:
            return [], str(response.url)
        import json

        payload = json.loads(match.group(1))
        products = payload.get("ecommerce", {}).get("items", [])
        links = payload.get("ps_item_links", [])
        return [
            {**item, "url": urljoin(self.base_url, links[index])}
            for index, item in enumerate(products)
            if index < len(links)
        ], str(response.url)

    def _product_details(self, product: dict[str, Any]) -> dict[str, Any]:
        response = httpx.get(
            product["url"],
            headers={"User-Agent": "Mozilla/5.0 (compatible; AutoPartsAI/1.0)"},
            timeout=15,
            follow_redirects=True,
        )
        response.raise_for_status()
        text = self._plain_text(response.text)
        stock = re.search(r"Stok Kodu\s*:\s*([A-Z0-9-]+)", text, re.IGNORECASE)
        years = re.search(r"Uyumlu Yıllar\s*:\s*(.*?)\s+(?:Açıklama|Taksit Seçenekleri|Yorumlar)\b", text, re.IGNORECASE)
        compatible_years = [int(value) for value in re.findall(r"(?:19|20)\d{2}", years.group(1))] if years else []
        return {"part_number": stock.group(1) if stock else str(product.get("item_id", "")),
                "compatible_years": compatible_years}

    def fetch(self, vehicle: VehicleContext, category: Category) -> dict[str, Any]:
        brand = vehicle.brand or _bosch_brand_name(vehicle.vehicle_name)
        model = vehicle.model or _bosch_model_name(vehicle.vehicle_name)
        year = vehicle.year or _year_from(vehicle.vehicle_name)
        if not brand or not model:
            return _result(self, "error", notice="Rizline araması için araç marka ve modeli gerekli.")
        query = " ".join(str(x) for x in (brand, model, year) if x)
        from src.parts_lookup.source_cache import cache_get, cache_set

        cached = cache_get(self.id, query)
        if cached:
            return {**cached, "cache_hit": True}
        try:
            products, search_url = self._search(brand, model, year)
        except Exception as error:
            return _result(self, "error", notice=f"Rizline'a ulaşılamadı: {error}")

        normalized_vehicle = self._normal(f"{brand} {model}")
        vehicle_tokens = normalized_vehicle.split()
        candidates = []
        for product in products:
            name = str(product.get("item_name", "")).strip()
            normalized_name = self._normal(name)
            # Arama sonuçlarında benzer araçlar çıkabilir; araç adı ürün başlığında yer almalı.
            if not name or not all(token in normalized_name for token in vehicle_tokens):
                continue
            if re.search(r"paspas", normalized_name):
                group = "Oto paspas"
            elif "bagaj havuzu" in normalized_name:
                group = "Bagaj havuzu"
            else:
                continue
            candidates.append((product, group))

        if not candidates:
            result = _result(self, "empty", notice=f"Rizline'da {query} için uyumlu paspas veya bagaj havuzu bulunamadı.",
                             url=search_url)
            cache_set(self.id, query, result, ttl_days=0.25)
            return result

        candidates = candidates[:12]
        def details_or_fallback(product: dict[str, Any]) -> dict[str, Any]:
            try:
                return self._product_details(product)
            except Exception:
                return {"part_number": str(product.get("item_id", "")), "compatible_years": []}

        with ThreadPoolExecutor(max_workers=4) as pool:
            details = list(pool.map(details_or_fallback, (product for product, _ in candidates)))

        groups: dict[str, list[dict[str, Any]]] = {}
        seen: set[str] = set()
        for (product, group), detail in zip(candidates, details):
            product_years = detail.get("compatible_years", [])
            if year and product_years and year not in product_years:
                continue
            key = detail["part_number"] or str(product.get("item_id", ""))
            if not key or key in seen:
                continue
            seen.add(key)
            price = product.get("price")
            info = []
            if price:
                info.append(f"{price:,.2f} ₺".replace(",", "X").replace(".", ",").replace("X", "."))
            if product_years:
                info.append(f"Uyumlu yıllar: {min(product_years)}–{max(product_years)}")
            groups.setdefault(group, []).append({
                "name": str(product.get("item_name", "")).strip(),
                "part_number": key,
                "brand": "Rizline",
                "url": product["url"],
                "info": " · ".join(info),
            })

        groups = {label: parts for label, parts in groups.items() if parts}
        count = sum(len(parts) for parts in groups.values())
        if not count:
            result = _result(self, "empty", notice=f"Rizline'da {query} için belirtilen yıla uyumlu ürün bulunamadı.",
                             url=search_url)
            cache_set(self.id, query, result, ttl_days=0.25)
            return result
        result = _result(self, "ok", groups=[{"label": label, "parts": parts} for label, parts in groups.items()],
                         count=count, subtitle=query, url=search_url)
        cache_set(self.id, query, result, ttl_days=7)
        return result


SOURCES: dict[str, PartSource] = {
    "bosch": BoschSource(),
    "niken": NikenSource(),
    "teknorot": TeknorotSource(),
    "trw": CrossRefSource("trw", "ZF / TRW"),
    "brembo": CrossRefSource("brembo", "Brembo"),
    # REPXPERT otomatik (sunucudan) erişimi engelliyor; resmî erişim izni alınana kadar "yakında".
    "repxpert": PlannedSource("repxpert", "REPXPERT (OEM → marka)", "https://www.repxpert.com.tr/tr"),
    "rizline": RizlineSource(),
}
