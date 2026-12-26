import pytest

from src.parts_lookup import catalog


def test_clipped_product_name_is_not_shown_as_a_real_name():
    # Bosch'tan tek harf olarak gelen bozuk etiket kullanıcıya açıkça işaretlenir.
    assert catalog._clean_part_name("F") == "Ürün adı katalogda okunamadı"
    assert catalog._clean_part_name("Yağ filtresi") == "Yağ filtresi"


def test_transient_catalog_failure_is_retried_once(monkeypatch):
    # Geçici hata sonrası ikinci aramada başarı dönerse sonuç normal işlenir.
    attempts = []

    class FlakyCatalog:
        def search(self, vin, vehicle_hint, selected_candidate):
            attempts.append(vin)
            if len(attempts) == 1:
                raise catalog.CatalogUnavailable("geçici bağlantı hatası")
            return {"status": "ok", "vin": vin, "parts": [], "categories": []}

    monkeypatch.setattr(catalog, "BoschWebCatalog", FlakyCatalog)
    monkeypatch.setattr(catalog, "_get_cached_result", lambda vin: None)
    monkeypatch.setattr(catalog, "_save_cached_result", lambda vin, result: None)

    result = catalog.search_parts("VF1RJA002M0000001")

    assert result["status"] == "ok"
    assert len(attempts) == 2


def test_no_fitment_is_not_retried(monkeypatch):
    # Araç için ürün bulunmaması geçici ağ hatası değildir, tekrar aranmaz.
    attempts = []

    class EmptyCatalog:
        def search(self, vin, vehicle_hint, selected_candidate):
            attempts.append(vin)
            raise catalog.CatalogNoFitment("parça yok")

    monkeypatch.setattr(catalog, "BoschWebCatalog", EmptyCatalog)
    monkeypatch.setattr(catalog, "_get_cached_result", lambda vin: None)

    with pytest.raises(catalog.CatalogNoFitment):
        catalog.search_parts("VF1RJA002M0000001")
    assert len(attempts) == 1


def test_catalog_cache_is_separate_for_each_selected_candidate(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOPARTS_CACHE_DB", str(tmp_path / "catalog.sqlite3"))
    vin = "VF1RJA002M0000001"
    first = "Fiat Ducato 17 120 MultiJet"
    second = "Fiat Ducato Maxi 20 120 MultiJet"

    first_result = {
        "status": "ok", "vehicle": {"selected": first},
        "categories": [{"category": "Filtre", "parts": [{"name": "Yağ filtresi"}]}],
    }
    second_result = {
        "status": "ok", "vehicle": {"selected": second},
        "categories": [{"category": "Filtre", "parts": [{"name": "Hava filtresi"}]}],
    }
    catalog._save_cached_result(vin, first_result, first)
    catalog._save_cached_result(vin, second_result, second)

    assert catalog._get_cached_result(vin, first)["vehicle"]["selected"] == first
    assert catalog._get_cached_result(vin, second)["vehicle"]["selected"] == second
    assert catalog._get_cached_result(vin) is None
