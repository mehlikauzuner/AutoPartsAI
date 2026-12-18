"""Toptancı kayıt sistemi: tüm tanımlı toptancılarda fiyat arar, en ucuzu bulur.

Yeni bir toptancı eklemek için:
1. src/pricing/<toptanci>.py içinde `credentials_configured()` ve `search_prices(codes)` yazın.
   search_prices her numara için satır listesi döndürmeli; her satırda en az
   supplier, supplier_id, stock_code, brand, code, refs, name, unit, price_with_vat,
   (varsa) net_price, list_price, discount, in_stock_at (stoğu olan şubeler) bulunur.
2. Aşağıdaki SUPPLIERS listesine ekleyin.
Hesabı .env'de tanımlı olmayan toptancı atlanır; birinin hatası diğerlerini durdurmaz.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable

from src.pricing import dinamik, eryaz, otoismail  # noqa: F401  (dinamik/otoismail şimdilik kapalı)


@dataclass(frozen=True)
class Supplier:
    id: str
    name: str
    configured: Callable[[], bool]
    search: Callable[[list[str]], dict[str, list[dict[str, Any]]]]
    env_keys: tuple[str, ...]


SUPPLIERS: list[Supplier] = [
    Supplier(eryaz.YKS.id, eryaz.YKS.name, eryaz.YKS.configured, eryaz.make_search_prices(eryaz.YKS),
             eryaz.YKS.env_keys),
    Supplier(eryaz.GUNGOR.id, eryaz.GUNGOR.name, eryaz.GUNGOR.configured, eryaz.make_search_prices(eryaz.GUNGOR),
             eryaz.GUNGOR.env_keys),
    # Şimdilik kapalı: iki site de otomatik girişi engelliyor (Dinamik: güvenlik duvarı,
    # Oto İsmail: girişte güvenlik doğrulaması). Toptancıdan API/izin gelirse yorumu kaldırın.
    # Supplier("dinamik", dinamik.SUPPLIER, dinamik.credentials_configured, dinamik.search_prices,
    #          ("DINAMIK_MUSTERI_KODU", "DINAMIK_KULLANICI", "DINAMIK_SIFRE")),
    # Supplier("otoismail", otoismail.SUPPLIER, otoismail.credentials_configured, otoismail.search_prices,
    #          otoismail.ENV_KEYS),
]


class NoSupplierConfigured(RuntimeError):
    pass


def supplier_status() -> list[dict[str, Any]]:
    return [{"id": s.id, "name": s.name, "configured": s.configured(), "env_keys": list(s.env_keys)}
            for s in SUPPLIERS]


def search_all(codes: list[str], suppliers: list[Supplier] | None = None) -> dict[str, Any]:
    """Tüm tanımlı toptancılarda arar.

    Dönüş: {"offers": {numara: [teklif…] (ucuzdan pahalıya)}, "suppliers": [{id, name, status, error}]}
    """
    active = [s for s in (suppliers or SUPPLIERS) if s.configured()]
    if not active:
        names = ", ".join(s.name for s in (suppliers or SUPPLIERS))
        keys = ", ".join(k for s in (suppliers or SUPPLIERS) for k in s.env_keys)
        raise NoSupplierConfigured(f"Hiçbir toptancı hesabı tanımlı değil ({names}). .env dosyasına ekleyin: {keys}")

    def run(supplier: Supplier):
        try:
            return supplier, supplier.search(codes), None
        except Exception as error:  # bir toptancının hatası diğerlerini durdurmaz
            return supplier, {}, str(error)

    with ThreadPoolExecutor(max_workers=len(active)) as pool:
        results = list(pool.map(run, active))

    offers: dict[str, list[dict[str, Any]]] = {}
    report = []
    for supplier, found, error in results:
        report.append({"id": supplier.id, "name": supplier.name, "status": "error" if error else "ok", "error": error})
        for code, rows in found.items():
            offers.setdefault(code, []).extend(rows)
    for code in offers:
        # Tüm toptancıların teklifleri tek listede, KDV'li fiyata göre ucuzdan pahalıya.
        offers[code].sort(key=lambda r: r["price_with_vat"])
    if all(r["status"] == "error" for r in report):
        raise RuntimeError("; ".join(f"{r['name']}: {r['error']}" for r in report))
    return {"offers": offers, "suppliers": report}
