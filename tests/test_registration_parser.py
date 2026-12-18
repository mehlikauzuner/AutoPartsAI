"""Ruhsat ayrıştırıcısının OCR'den bağımsız birim testleri."""

from src.vehicle_detection.ocr import OcrBox, OcrPass, OcrResult
from src.vehicle_detection.registration import find_vin, parse_registration


def _result(*rows: list[tuple[str, float]]) -> OcrResult:
    """Her satır: [(metin, x0), ...]; satırlar 40 px aralıklı."""
    boxes = []
    for index, row in enumerate(rows):
        y = 40 * index
        for text, x in row:
            boxes.append(OcrBox(text, x, y, x + 12 * len(text), y + 20, 0.95))
    return OcrResult(passes=[OcrPass("test", boxes, 1000, 800)], engines=["test"])


def test_real_layout_labels_and_values():
    ocr = _result(
        [("(A) PLAKA", 10), ("34 ABC 123", 150), ("(B) İLK TESCİL TARİHİ", 500), ("06/06/2017", 750)],
        [("(D.1) MARKASI", 10), ("RENAULT", 180), ("(D.2) TİPİ", 500), ("R1", 650)],
        [("(D.3) TİCARİ ADI", 10), ("CLIO", 200), ("(D.4) MODEL YILI", 500), ("2017", 720)],
        [("(P.5) MOTOR NO", 10), ("K9KA123456", 200)],
        [("(E) ŞASE NO", 10), ("VF1RJA002M0000001", 160)],
        [("(P.1) SİLİNDİR HACMİ", 10), ("1461", 250), ("(P.2) MOTOR GÜCÜ", 500), ("66", 720)],
        [("(P.3) YAKIT CİNSİ", 10), ("DİZEL", 220), ("(R) RENGİ", 500), ("GRİ", 650)],
    )
    data = parse_registration(ocr)

    assert data.plate == "34 ABC 123"
    assert data.vin == "VF1RJA002M0000001"
    assert data.engine_number == "K9KA123456"
    assert data.brand == "Renault"
    assert data.trade_name == "CLIO"
    assert data.model == "CLIO"
    assert data.model_year == 2017
    assert data.displacement_cc == 1461
    assert data.power_kw == 66
    assert data.fuel_type == "Dizel"
    assert data.color == "Gri"
    assert data.missing_fields == []


def test_value_inside_label_box_and_brand_from_vin():
    # Nokta vuruşlu yazıcı değeri etiketin üstüne bastığında OCR ikisini tek kutu okur.
    ocr = _result(
        [("(P5)MOTORNO552603848059695", 10)],
        [("(E)SASENO", 10), ("NM435600006G51661", 120)],
    )
    data = parse_registration(ocr)

    assert data.engine_number == "552603848059695"
    assert data.vin == "NM435600006G51661"
    assert data.brand == "Fiat"
    assert data.field_source["brand"] == "vin-üretici-kodu"


def test_find_vin_fixes_common_ocr_confusions():
    # O->0, I->1; son dört hanede S->5, B->8.
    assert find_vin("ŞASE NO WVWZZZ1KZAW0O1S8B")[0] == "WVWZZZ1KZAW001588"
    assert find_vin("bu metinde şase yok") is None
