from src.parts_lookup.matching import auto_pick, exact_model_candidate, rank_candidates, score_candidate
from src.vehicle_detection.parser import extract_engine_details

PASSAT = [
    "VW Passat (3G2) 1.6 TDI 88 kW DCXA 2014-",
    "VW Passat (3G2) 2.0 TDI 110 kW CRLB 2014-",
    "VW Passat (3G2) 1.4 TSI 110 kW CZDA 2014-",
]


def test_engine_code_prefix_and_kw_auto_pick():
    # Ruhsattaki motor no öneki (DCX) + 88 kW -> tek güçlü aday
    hints = {"engine_code": "DCX", "power_kw": 88, "fuel_type": "Dizel", "year": 2015}
    ranked = rank_candidates(PASSAT, hints)
    assert ranked[0].name == PASSAT[0]
    picked = auto_pick(ranked)
    assert picked is not None and picked.name == PASSAT[0]
    assert "motor kodu DCX" in picked.reasons


def test_same_kw_needs_more_evidence():
    # 110 kW iki sürümde var; yakıt bilgisi yoksa otomatik seçim yapılmaz
    ranked = rank_candidates(PASSAT, {"power_kw": 110})
    assert auto_pick(ranked) is None
    # Yakıt (dizel) eklenince 2.0 TDI açıkça öne geçer
    ranked = rank_candidates(PASSAT, {"power_kw": 110, "fuel_type": "Dizel", "displacement_cc": 1968})
    picked = auto_pick(ranked)
    assert picked is not None and "2.0 TDI" in picked.name


def test_weak_hints_never_auto_pick():
    # Sadece yıl ve yakıt güçlü kanıt değildir
    ranked = rank_candidates(PASSAT, {"year": 2015, "fuel_type": "Dizel"})
    assert auto_pick(ranked) is None


def test_conflicting_kw_is_penalised():
    r = score_candidate(PASSAT[1], {"power_kw": 88})
    assert r.score < 0 and r.conflicts


def test_ps_is_converted_to_kw():
    r = score_candidate("Renault Clio V 1.0 TCe 100 PS H4D", {"power_kw": 74})
    assert r.strong_match


def test_no_hints_keeps_bosch_order():
    ranked = rank_candidates(PASSAT, None)
    assert [r.name for r in ranked] == PASSAT
    assert auto_pick(ranked) is None


def test_extract_engine_details_from_registration_text():
    text = """(P.1) SILINDIR HACMI 1598 cm3
    (P.2) MOTOR GUCU 88 kW
    (P.3) YAKIT CINSI DIZEL
    MOTOR NO DCX 123456"""
    details = extract_engine_details(text)
    assert details == {
        "displacement_cc": 1598,
        "power_kw": 88,
        "engine_number": "DCX123456",
        "engine_code": "DCX",
    }


def test_extract_engine_details_missing_fields():
    assert extract_engine_details("(D.1) MARKA Renault") == {}


# Bosch Türkiye'nin 07.12.2026'da WVWZZZ3CZFE504355 + 88 kW filtresiyle döndürdüğü gerçek sürümler
BOSCH_REAL = [
    "VW (Volkswagen) Passat 1.6 TDI • 2015 - 2019 • 88kW • DCZA",
    "VW (Volkswagen) Passat 1.6 TDI Variant • 2014 - 2018 • 88kW • DCXA",
    "VW (Volkswagen) Passat 1.6 TDI • 2014 - 2018 • 88kW • DCXA",
    "VW (Volkswagen) Passat 1.6 TDI Variant • 2015 - 2019 • 88kW • DCZA",
]


def test_real_bosch_format_engine_code_filters_out_other_engine():
    # Motor no öneki DCX -> DCXA sürümleri öne çıkar, DCZA sürümleri çelişki alır
    ranked = rank_candidates(BOSCH_REAL, {"engine_code": "DCX", "power_kw": 88, "year": 2015})
    assert {r.name for r in ranked[:2]} == {BOSCH_REAL[1], BOSCH_REAL[2]}
    assert all(r.conflicts for r in ranked[2:])
    # Sedan ve Variant aynı motor: kasa bilinmeden otomatik seçim yapılmaz
    assert auto_pick(ranked) is None


def test_bosch_filter_values_turkish_uppercase():
    from src.parts_lookup.catalog import _bosch_filter_values

    assert _bosch_filter_values({"power_kw": 88, "fuel_type": "DİZEL", "year": 2015}) == [
        ("Güç (kW)", "88.00"), ("Yakıt tipi", "Dizel"), ("Yıl", "2015"),
    ]


def test_exact_model_candidate_selects_only_one_normalized_match():
    candidates = [
        "Fiat Ducato Maxi 20 120 MultiJet • 2006 - 2014 • 88kW",
        "Fiat Ducato 17 120 MultiJet • 2006 - 2014 • 88kW",
    ]

    assert exact_model_candidate(candidates, "Ducato Maxi 20 120 MultiJet") == candidates[0]
    assert exact_model_candidate(candidates, "Ducato") is None
    assert exact_model_candidate(candidates, "Ducato 120 MultiJet") is None
    assert exact_model_candidate(candidates, None) is None
