from src.pricing import eryaz, suppliers

YKS_TABLE = {"heads": ["Kodu", "Adı", "Üretici", "Oem", "Birim", "", "İsk.", "Size Özel Fiyat", "Genel Depo"],
             "rows": [
                 {"code": "RIW-FI2050", "name": "ROT BASI SAG-SOL EGEA 2015>", "maker": "RIW",
                  "oem": "77367379,77367379001,52014014", "unit": "ADET", "list": "", "disc": "%42+5",
                  "net": "354,63 TL", "stock": " ||  || rgb(220, 20, 30) rgb(0, 0, 0)"},
                 {"code": "YKS-77367379", "name": "EGEA ROT BAŞI SAĞ SOL 15>", "maker": "YKS",
                  "oem": "77367379", "unit": "ADET", "list": "", "disc": "%42+5",
                  "net": "263,70 TL", "stock": " || /img/var.png || "},
             ]}

GUNGOR_TABLE = {"heads": ["", "", "Kodu", "Adı", "Oem", "Üretici", "Birim", "", "Liste Fiyatı", "Stok"],
                "rows": [
                    {"code": "42-09019", "name": "ROT BASI SOL-SAG FIAT EGEA 2016 >", "maker": "TEDARİK",
                     "oem": "77367379, TA LOSA", "unit": "ADET", "list": "222,20 ₺", "disc": "", "net": "",
                     "stock": "Yok ||  || "},
                    {"code": "VOT-10-30200", "name": "ROTBASI R&L", "maker": "VOTTO", "oem": "77367379001, 77367379",
                     "unit": "adet", "list": "1.292,82 ₺", "disc": "", "net": "", "stock": "E.G.T ||  || "},
                ]}


def test_yks_rows_use_special_price_plus_vat():
    rows = eryaz.parse_rows(eryaz.YKS, YKS_TABLE, "77367379")
    assert rows[0]["net_price"] == 354.63 and rows[0]["price_with_vat"] == 425.56
    assert rows[0]["discount"] == "%42+5" and rows[0]["stock_status"] == "Yok" and rows[0]["in_stock_at"] == []
    assert rows[1]["in_stock_at"] == ["Depo (Var)"]


def test_gungor_popup_prices_override_list_price():
    popup = {"42-09019": {"disc": "%15", "net": "188,87", "depot": "Yok"}}
    rows = eryaz.parse_rows(eryaz.GUNGOR, GUNGOR_TABLE, "77367379", popup)
    assert rows[0]["list_price"] == 222.20 and rows[0]["net_price"] == 188.87 and rows[0]["discount"] == "%15"
    # pencere okunamadıysa liste fiyatı kullanılır; E.G.T stokta sayılır
    assert rows[1]["net_price"] == 1292.82 and rows[1]["in_stock_at"] == ["Depo (Ertesi gün teslim)"]


def test_classify_stock_colors():
    assert eryaz.classify_stock(" ||  || rgb(40, 180, 60)") == ("Var", True)
    assert eryaz.classify_stock(" ||  || rgb(30, 200, 210)") == ("Yolda", False)
    assert eryaz.classify_stock("") == ("", None)


def test_active_suppliers_are_yks_and_gungor():
    assert [s.id for s in suppliers.SUPPLIERS] == ["yks", "gungor"]


def test_yks_status_image_names():
    assert eryaz.classify_stock(" || Genel Depo images/status/red.png || ") == ("Yok", False)
    assert eryaz.classify_stock(" || Genel Depo images/status/green.png || ") == ("Var", True)


def test_parse_rows_ignores_unrelated_products_with_similar_query_text():
    table = {"rows": [
        {"code": "H1-CLIP", "name": "CIRT KELEPCE", "maker": "ZENITH", "oem": "99999123",
         "unit": "ADET", "list": "2,14 TL", "net": "2,14 TL", "stock": "Var"},
        {"code": "BOSCH-H1", "name": "Sis lambası ampulü", "maker": "BOSCH", "oem": "1 987 302 820",
         "unit": "ADET", "list": "120,00 TL", "net": "100,00 TL", "stock": "Var"},
    ]}

    rows = eryaz.parse_rows(eryaz.YKS, table, "1987302820")

    assert len(rows) == 1
    assert rows[0]["code"] == "BOSCH-H1"
    assert rows[0]["price_with_vat"] == round(100 * (1 + eryaz.VAT_RATE), 2)
