"""Teknorot, ZF/TRW ve Brembo bağdaştırıcılarının ağsız testleri (site yanıtları taklit edilir)."""

import pytest

from src.parts_lookup import crossref, teknorot
from src.parts_sources.categories import get_category
from src.parts_sources.sources import CrossRefSource, TeknorotSource, VehicleContext


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOPARTS_CACHE_DB", str(tmp_path / "cache.sqlite3"))


# ------------------------------------------------------------------ Teknorot

def _row(pid, group, oem="77367379", cross="RB25431, JTE1074"):
    return {"data": {"id": pid, "alias": pid.lower(), "group": group, "part_description": group,
                     "position": "Ön", "qty_per_vehicle": "2", "year": "2015- & 356", "notes": "TIPO",
                     "oem": oem, "cross_code": cross, "custom_order_by": "3"}}


def fake_get(params):
    if "year" in params:
        return {"genkey": "abc"}
    if "model" in params:
        return {"years": [
            {"alias": "2015-356", "body_code": "356", "year": "2015-", "name": "2015- & 356"},
            {"alias": "2005-2012-199", "body_code": "199", "year": "2005-2012", "name": "2005-2012 & 199"},
        ]}
    return {"models": [{"alias": "egea", "name": "EGEA"}, {"alias": "tipo", "name": "TIPO"},
                       {"alias": "punto", "name": "PUNTO"}]}


def fake_post(params, data):
    assert params["key"] == "abc"
    return {"data": [_row("F-431", "Rotbaşı"), _row("F-433", "Rot Mili", oem="52014014, 77367378")]}


def test_teknorot_matches_model_and_body_code():
    result = teknorot.lookup_front_axle("FIAT", ["EGEA", "Tipo"], model_year=2017, body_code="356",
                                        get=fake_get, post=fake_post)
    assert result["status"] == "ok"
    assert result["model"] == "EGEA"
    assert result["body_code_matched"] is True
    assert [p["id"] for p in result["products"]] == ["F-431", "F-433"]
    assert result["products"][1]["oem"] == ["52014014", "77367378"]
    assert result["products"][0]["url"] == "https://www.teknorot.com/urun/f-431/"


def test_teknorot_year_filter_and_partial_model():
    years = teknorot.pick_years(fake_get({"model": "x"})["years"], 2009, None)
    assert [y["alias"] for y in years] == ["2005-2012-199"]
    model = teknorot.pick_model([{"alias": "golf", "name": "GOLF"}], ["GOLF VI"])
    assert model["alias"] == "golf"
    assert teknorot.parse_year_range("2013-2019") == (2013, 2019)


def test_teknorot_source_groups_and_notice():
    source = TeknorotSource(lookup=lambda brand, models, model_year=None, body_code=None:
                            teknorot.lookup_front_axle(brand, models, model_year, body_code,
                                                       get=fake_get, post=fake_post))
    vehicle = VehicleContext(vin="X" * 17, brand="Fiat", model="EGEA", year=2017, type_code="356")
    result = source.fetch(vehicle, get_category("on-takim"))
    assert result["status"] == "ok"
    labels = [g["label"] for g in result["groups"]]
    assert labels == ["Rotbaşı", "Rot Mili"]
    assert result["groups"][0]["parts"][0]["oem"] == ["77367379"]
    assert result["notice"] is None


# ------------------------------------------------------------------ ZF / Brembo

ZF_JSON = {"content": [{"articleID": "GDB2228", "name": "Fren balata seti, diskli fren", "brandID": 161,
                        "brandName": "TRW", "articleCriterias": [
                            {"criteriaID": 206, "name": "Genişlik [mm]", "values": ["151"]},
                            {"criteriaID": 190, "name": "Kontrol işareti", "values": ["E9"]}]}]}

BREMBO_HTML = """
<div class="products-group"> <div class="title"><h2 class="label">Brake pads</h2></div>
 <app-globalcaritem product-type="Pad"><button @click="scope.slotData.setIsDetail('P 23 178')"></button>
 <button @click="scope.slotData.setIsDetail('P 23 178')" class="codes-list"><div class="item"><div class="info">
 <div class="type"> <span class="label">Prime</span></div></div></div></button></app-globalcaritem></div>
"""


def test_parse_zf_and_brembo():
    zf = crossref.parse_zf(ZF_JSON)
    assert zf[0]["code"] == "GDB2228" and zf[0]["brand"] == "TRW"
    assert zf[0]["specs"] == ["Genişlik [mm]: 151"]
    brembo = crossref.parse_brembo(BREMBO_HTML)
    assert brembo == [{"brand": "Brembo", "code": "P 23 178", "name": "Brake pads", "specs": ["Seri: Prime"],
                       "url": "https://www.bremboparts.com/europe/en/catalogue/code?code=P23178"}]


def test_cross_lookup_is_cached():
    calls = []

    def fetch(code):
        calls.append(code)
        return ZF_JSON

    assert crossref.zf_cross("0 986 424 042", fetch=fetch)[0]["code"] == "GDB2228"
    assert crossref.zf_cross("0986424042", fetch=fetch)[0]["code"] == "GDB2228"
    assert calls == ["0986424042"]


def test_crossref_source_maps_bosch_brake_parts():
    bosch_result = {"status": "ok", "categories": [{"category": "Fren Sistemleri", "parts": [
        {"name": "Diskli fren balatası seti; ön", "part_number": "0 986 424 042"},
        {"name": "Sol fren kablosu", "part_number": "1 987 482 682"},
    ]}]}
    looked_up = []

    def lookup(code):
        looked_up.append(code)
        return crossref.parse_zf(ZF_JSON)

    source = CrossRefSource("trw", "ZF / TRW", lookup=lookup)
    result = source.fetch(VehicleContext(vin="X" * 17, bosch_result=bosch_result), get_category("fren"))
    assert result["status"] == "ok"
    assert looked_up == ["0 986 424 042"]  # "Diğer" grubundaki kablo aranmaz
    part = result["groups"][0]["parts"][0]
    assert (part["part_number"], part["cross_from"]) == ("GDB2228", "Bosch 0 986 424 042")
