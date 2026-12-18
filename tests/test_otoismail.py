from src.pricing import otoismail

RAW = [
    {"stock_code": "OPTIMAL G1-2014", "name": "ROT BAŞI SOL-SAĞ FIAT EGEA 16>", "oem": "77367379", "vendor": "",
     "unit": "1 AD", "price_cell": "595,40 ₺",
     "price_info": "Liste Fiyatı : 595,40 ₺ Net Fiyat Kdv Hariç : 250,06 ₺ Net Fiyat Kdv Dahil : 300,07 ₺ XE0glsj63Edn1oxGUZ3V",
     "branches": [{"name": "İkitelli", "html_state": "close", "text": ""},
                  {"name": "Gebze", "html_state": "check", "text": ""},
                  {"name": "Maslak", "html_state": "badge", "text": "3"},
                  {"name": "Ankara", "html_state": "truck", "text": ""},
                  {"name": "D999", "html_state": "close", "text": ""}]},
    {"stock_code": "DELPHI TA3265", "name": "ROT BAŞI", "oem": "77367379", "vendor": "", "unit": "1 AD",
     "price_cell": "747,90 ₺",
     "price_info": "Liste Fiyatı : 747,90 ₺ Kampanya Fiyatı : 507,83 ₺ Net Fiyat Kdv Hariç : 304,85 ₺ Net Fiyat Kdv Dahil : 365,82 ₺",
     "branches": [{"name": "İkitelli", "html_state": "close", "text": ""}]},
    {"stock_code": "OP 77367379", "name": "ROT BAŞI", "oem": "77367379", "vendor": "EGT", "unit": "1 AD",
     "price_cell": "9.259,51 ₺",
     "price_info": "Liste Fiyatı : 9.259,51 ₺ Net Fiyat Kdv Hariç : 3.888,81 ₺ Net Fiyat Kdv Dahil : 4.666,57 ₺",
     "branches": [{"name": "D999", "html_state": "text", "text": "EGT (3)"}]},
]


def test_parse_rows_prices_and_branches():
    rows = otoismail.parse_rows(RAW, "77367379")
    first = rows[0]
    assert (first["brand"], first["code"]) == ("OPTIMAL", "G1-2014")
    assert (first["list_price"], first["net_price"], first["price_with_vat"]) == (595.40, 250.06, 300.07)
    assert first["discount"] == "%58"
    assert first["in_stock_at"] == ["Gebze", "Maslak (3)"]  # kamyon (yolda) stok sayılmaz
    assert rows[1]["badges"] == ["Kampanyalı"] and rows[1]["in_stock_at"] == []
    assert rows[2]["price_with_vat"] == 4666.57 and rows[2]["in_stock_at"] == ["D999 (3)"]


def test_search_prices_sorts_by_net_vat_price():
    out = otoismail.search_prices(["77367379"], search=lambda codes: {"77367379": otoismail.parse_rows(RAW, "77367379")},
                                  use_cache=False)
    assert [r["stock_code"] for r in out["77367379"]] == ["OPTIMAL G1-2014", "DELPHI TA3265", "OP 77367379"]
