"""Kullanıcının verdiği yaklaşık sektör fiyat aralıkları, Türk lirası cinsinden."""

PRICE_RANGES = {
    "akü_s3_s4": (3640, 4900),
    "akü_74": (4495, 5490),
    "akü_efb": (6820, 7590),
    "akü_s5": (4310, 9100),
    "akü_agm": (11425, 15800),
    "klima_kompresör": (9500, 22000),
    "klima_kondansatör": (3500, 8000),
    "klima_basınç": (650, 2200),
    "röle_mini": (270, 380),
    "röle_güç": (440, 600),
    "röle_özel": (2430, 2800),
    "filtre": (850, 2900),
    "fren_balata": (850, 2400),
    "fren_disk": (1700, 9000),
    "fren_diğer": (350, 2600),
    "marş_motoru": (4500, 11000),
    "alternatör": (7500, 18000),
    "ek_su_pompası": (2900, 5000),
    "sensör": (650, 2600),
    "silecek_ön": (550, 1350),
    "silecek_arka": (250, 450),
    "kayış": (450, 1100),
    "kayış_seti": (2200, 5500),
    "ön_takım_z_rot": (295, 1350),
    "ön_takım_diğer": (450, 3500),
    "ampul_standart": (90, 350),
    "ampul_performans": (450, 1400),
    "hava_kütlesi": (1800, 4800),
    "dizel_enjektör": (5500, 14000),
    "dizel_pompa": (14000, 35000),
    "yakıt_modülü": (2800, 8500),
    "paspas": (1200, 2400),
    "bagaj_havuzu": (750, 1450),
}


def suggested_range(item: dict) -> dict | None:
    category = item.get("category", "").casefold()
    name = item.get("name", "").casefold()
    group = item.get("group", "").casefold()
    text = " ".join((category, group, name))

    if "akü" in text:
        if "s5a" in name or "agm" in name:
            key = "akü_agm"
        elif "s4e" in name or "efb" in name:
            key = "akü_efb"
        elif "s5" in name:
            key = "akü_s5"
        else:
            key = "akü_74" if "74 ah" in name else "akü_s3_s4"
    elif "klima" in text:
        if "kompresör" in name:
            key = "klima_kompresör"
        elif "basınç şalteri" in name or "basınç anahtarı" in name:
            key = "klima_basınç"
        else:
            key = "klima_kondansatör"
    elif "röle" in text:
        if "kızdırma" in name or "marş" in name:
            key = "röle_özel"
        elif "70a" in name or "güç" in name:
            key = "röle_güç"
        else:
            key = "röle_mini"
    elif "filtre" in text:
        key = "filtre"
    elif "fren" in text:
        if "balata" in name or "pabuç" in name or "kampana" in name:
            key = "fren_balata"
        elif "disk" in name:
            key = "fren_disk"
        else:
            key = "fren_diğer"
    elif "alternatör" in name or "jeneratör" in name:
        key = "alternatör"
    elif "marş motor" in name or "marş motor" in category:
        key = "marş_motoru"
    elif "motor soğutma" in text or "ek su pompası" in name:
        key = "ek_su_pompası"
    elif any(word in text for word in ("sensör", "sensor", "sezici", "sonda", "algılayıcı")):
        key = "sensör"
    elif "silecek" in text:
        key = "silecek_ön" if any(word in name for word in ("aerotwin", "ön silecek")) else "silecek_arka"
    elif "triger" in text or "kayış" in text:
        key = "kayış_seti" if any(word in name for word in ("set", "su pompası")) else "kayış"
    elif "ön takım" in text or "süspansiyon" in text:
        key = "ön_takım_z_rot" if any(word in name for word in ("z rot", "viraj")) else "ön_takım_diğer"
    elif "aydınlatma" in text or "ampul" in text:
        key = "ampul_performans" if any(word in name for word in ("xenon", "plus", "gigalight")) else "ampul_standart"
    elif "benzin enjeksiyon" in text or "hava kütlesi" in name:
        key = "hava_kütlesi"
    elif "dizel" in text:
        key = "dizel_enjektör" if "enjektör" in name else "dizel_pompa"
    elif "yakıt" in text:
        key = "yakıt_modülü"
    elif "paspas" in text or "bagaj havuzu" in text:
        key = "bagaj_havuzu" if "bagaj" in name else "paspas"
    else:
        return None

    minimum, maximum = PRICE_RANGES[key]
    return {"minimum": minimum, "maximum": maximum, "supplier": "Sektör fiyat aralığı"}
