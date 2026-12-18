from src.parts_lookup import niken

# Niken'den 07.12.2026'da alınan gerçek yanıtların kısaltılmış hâli
MODELS = (
    "<option value='Passat Coupe'>Passat Coupe</option>"
    "<option value='Passat Station Wagon'>Passat Station Wagon</option>"
    "<option value='Passat Hatchback'>Passat Hatchback</option>"
    "<option value='Passat Sedan'>Passat Sedan</option>"
    "<option value='Golf Plus Hatchback'>Golf Plus Hatchback</option>"
    "<option value='T-Cross'>T-Cross</option>"
)
YEARS = (
    "<option value='09/81 - 08/1988 '>09/81 - 08/1988 </option>"
    "<option value='11/2005 - 07/10 '>11/2005 - 07/10 </option>"
    "<option value='11/10 - 07/2014 '>11/10 - 07/2014 </option>"
    "<option value='08/2014 - '>08/2014 - </option>"
)
BULBS = (
    '<div class="mobilgizle"><table><tr><td style="witdh:20px"><img src="img/kisa.png"></td>'
    '<td width="200px;">Kısa Hüzme Far</td>         <td style="width:200px">'
    '<a href="https://www.nikenshop.com/kategori/tum-urunler?ozellikler=H7" title="Urunleri Listele" target="_blank">H7</a></td>'
    '<td style="witdh:20px;border-left:10px solid #18244f;"><img src="img/uzun.png"></td>'
    '<td width="200px;">Uzun Hüzme Far</td>             <td style="width:200px">'
    '<a href="https://www.nikenshop.com/x?H9" title="Urunleri Listele" target="_blank">H9</a></td></tr>'
    '<tr><td width="200px;">Park Lambası</td>               <td style="width:200px"></td></tr></table></div>'
)
BOSCH_SEDAN = "VW (Volkswagen) Passat 1.6 TDI • 2014 - 2018 • 88kW • DCXA"
BOSCH_VARIANT = "VW (Volkswagen) Passat 1.6 TDI Variant • 2014 - 2018 • 88kW • DCXA"


def fake_fetch(bulbs_by_model=None):
    calls = []

    def fetch(path, params):
        calls.append((path, params))
        if path == "get_models.php":
            return MODELS
        if path == "get_years.php":
            return YEARS
        return (bulbs_by_model or {}).get(params["model"], BULBS)

    fetch.calls = calls
    return fetch


def test_parse_bosch_vehicle_name():
    assert niken.parse_bosch_vehicle(BOSCH_VARIANT) == {
        "brand": "Volkswagen", "model": "Passat", "body": "Station Wagon", "year_from": 2014, "year_to": 2018,
    }
    assert niken.parse_bosch_vehicle(BOSCH_SEDAN)["body"] is None


def test_pick_year_range_handles_two_digit_years():
    ranges = niken._options(YEARS)
    assert niken.pick_year_range(ranges, 2015).strip() == "08/2014 -"
    assert niken.pick_year_range(ranges, 2012).strip() == "11/10 - 07/2014"
    assert niken.pick_year_range(ranges, 2008).strip() == "11/2005 - 07/10"
    assert niken.pick_year_range(ranges, 1998) is None


def test_parse_bulbs_skips_empty_positions():
    bulbs = niken.parse_bulbs(BULBS)
    assert [(b["position"], b["bulb"]) for b in bulbs] == [("Kısa Hüzme Far", "H7"), ("Uzun Hüzme Far", "H9")]


def test_known_body_queries_single_model():
    fetch = fake_fetch()
    result = niken.lookup_bulbs(BOSCH_VARIANT, year=2015, fetch=fetch, use_cache=False)
    assert result["status"] == "ok"
    assert result["model"] == "Passat Station Wagon"
    assert ("get_bulbs.php", {"marka": "VOLKSWAGEN", "model": "Passat Station Wagon", "yil": "08/2014 - "}) in fetch.calls


def test_unknown_body_merges_identical_results():
    result = niken.lookup_bulbs(BOSCH_SEDAN, year=2015, fetch=fake_fetch(), use_cache=False)
    assert result["status"] == "ok"
    assert "Passat Sedan" in result["model"]


def test_unknown_body_with_different_bulbs_asks_user():
    different = {"Passat Sedan": BULBS.replace(">H7<", ">H4<")}
    result = niken.lookup_bulbs(BOSCH_SEDAN, year=2015, fetch=fake_fetch(different), use_cache=False)
    assert result["status"] == "ambiguous"
    assert len(result["variants"]) >= 2


def test_unknown_model_is_not_found():
    result = niken.lookup_bulbs("VW (Volkswagen) Arteon 2.0 TSI • 2017 - • 140kW • DKZ",
                                year=2019, fetch=fake_fetch(), use_cache=False)
    assert result["status"] == "not_found"


def test_hyphenated_model_matches():
    assert niken.match_models(niken._options(MODELS), "T-Cross", None) == ["T-Cross"]
