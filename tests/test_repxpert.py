"""REPXPERT bağdaştırıcısının ağsız testleri."""

import pytest

from src.parts_lookup import repxpert
from src.parts_sources.categories import get_category
from src.parts_sources.sources import OemCrossSource, PartSource, VehicleContext


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOPARTS_CACHE_DB", str(tmp_path / "cache.sqlite3"))
    monkeypatch.setenv("REPXPERT_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.delenv("REPXPERT_EMAIL", raising=False)
    monkeypatch.delenv("REPXPERT_PASSWORD", raising=False)


SEARCH = {"products": [
    {"brand": {"name": "TRW"}, "catalogArticleNumber": "JTE2256", "code": "Ext-TA-MTYxOkpURTIyNTY", "name": None},
    {"brand": {"name": "Schaeffler FAG"}, "catalogArticleNumber": "840 1457 10", "code": "TA-914-8401457100",
     "name": "Uzun rot kafası", "ean": "4014870643805",
     "classifications": [{"features": [{"name": "Uzunluk [mm]", "featureValues": [{"value": "135"}]}]}]},
    {"brand": {"name": "TRW"}, "catalogArticleNumber": "JTE2256", "code": "dup"},
]}


def test_parse_search_dedupes_and_puts_schaeffler_first():
    items = repxpert.parse_search(SEARCH)
    assert [(i["brand"], i["code"]) for i in items] == [("Schaeffler FAG", "840 1457 10"), ("TRW", "JTE2256")]
    assert items[0]["specs"] == ["Uzunluk [mm]: 135"]
    assert items[0]["url"] == "https://www.repxpert.com.tr/tr/catalog/p-TA-914-8401457100"


def test_anonymous_search_without_credentials_and_cache():
    calls = []

    def search(codes):
        calls.append(list(codes))
        return {code: SEARCH for code in codes}, False

    assert len(repxpert.repxpert_cross("773 673 79", search=search)) == 2
    assert len(repxpert.repxpert_cross("77367379", search=search)) == 2
    many = repxpert.repxpert_cross_many(["77367379", "52014014"], search=search)
    assert set(many) == {"77367379", "52014014"}
    assert calls == [["77367379"], ["52014014"]]  # önbellekteki kod tekrar aranmaz


def test_http_error_from_site_is_reported():
    with pytest.raises(repxpert.RepxpertUnavailable):
        repxpert.repxpert_cross("123456", search=lambda codes: ({c: {"error": 403} for c in codes}, False))


def test_oem_cross_source_uses_teknorot_oems():
    class FakeTeknorot(PartSource):
        id, name = "teknorot", "Teknorot"

        def fetch(self, vehicle, category):
            return {"status": "ok", "groups": [{"label": "Rotbaşı", "parts": [
                {"name": "Rotbaşı", "part_number": "F-431", "oem": ["77367379"]}]}]}

    looked = []

    def lookup(code):
        looked.append(code)
        return repxpert.parse_search(SEARCH)

    source = OemCrossSource("repxpert", "REPXPERT", lookup=lookup, base=FakeTeknorot())
    result = source.fetch(VehicleContext(vin="X" * 17), get_category("on-takim"))
    assert looked == ["77367379"]
    parts = result["groups"][0]["parts"]
    assert [p["part_number"] for p in parts] == ["840 1457 10", "JTE2256"]
    assert parts[0]["cross_from"] == "OEM 77367379"
    assert "REPXPERT_EMAIL" in result["notice"]
