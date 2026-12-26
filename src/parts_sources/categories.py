"""Arayüzdeki parça butonları ve her birinin kaynakları.

`bosch_category`: Bosch kataloğundaki kategori adına uyan düzenli ifade.
`slots`: Kategori içindeki parçaları anlamlı gruplara (yuvalara) ayıran ad kalıpları;
bir parça ilk eşleşen yuvaya girer, hiçbirine uymayan "Diğer" altında kalır.
`sources`: Bu kategori için sırayla sorgulanan kaynak kimlikleri (sources.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Slot:
    label: str
    pattern: re.Pattern


@dataclass(frozen=True)
class Category:
    key: str
    title: str
    subtitle: str
    icon: str
    sources: tuple[str, ...]
    bosch_category: re.Pattern | None = None
    slots: tuple[Slot, ...] = field(default_factory=tuple)


def _re(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


def _slot(label: str, pattern: str) -> Slot:
    return Slot(label, _re(pattern))


BOSCH_ICONS = {
    "Aküler": "starterBattery",
    "Araç Klima Sistemleri": "climate",
    "Aydınlatma Sistemleri": "headlamp",
    "Benzin Enjeksiyon Yedek Parça": "injector",
    "Dizel Yedek Parça": "glowPlug",
    "Elektrik Yedek Parça": "relay",
    "Filtre Sistemleri": "cartridge",
    "Fren Sistemleri": "caliper",
    "Marş motorları ve alternatörler": "alternator",
    "Motor Soğutma Sistemleri": "radiator",
    "Sensörler": "sensor",
    "Silecek Sistemleri": "windscreen",
    "Triger Kayışı ve Setleri": "timingBelt",
    "Yakıt Tedarik": "fuelPump",
    "Ön Takım Parçaları": "suspension",
}


def bosch_icon(category: str) -> str:
    return BOSCH_ICONS.get(category.strip(), "tag")


CATEGORIES: tuple[Category, ...] = (
    Category(
        key="on-takim",
        title="Ön takım",
        subtitle="Rot, rotil, salıncak, z rot",
        icon="steering",
        sources=("teknorot", "repxpert", "bosch"),
        bosch_category=_re(r"ön takım|on takim|direksiyon|süspansiyon|suspansiyon"),
        slots=(
            _slot("Rot başı", r"rot (kolu )?başı|rot (kolu )?basi|rot ucu|tie rod end"),
            _slot("Rot mili", r"rot mili|rot kolu(?! başı)|eksenel|axial"),
            _slot("Rotil", r"rotil|mafsal|taşıyıcı|tasiyici|ball joint"),
            _slot("Salıncak", r"salıncak|salincak|kontrol kolu|yön kolu|control arm"),
            _slot("Z rot / viraj demiri", r"z.?rot|stabiliz|bağlantı çubu|baglanti cubu|viraj"),
        ),
    ),
    Category(
        key="filtre",
        title="Filtre seti",
        subtitle="Yağ, hava, yakıt, polen",
        icon="filter",
        sources=("bosch",),
        bosch_category=_re(r"filtre"),
        slots=(
            _slot("Yağ filtresi", r"yağ filtre|yag filtre|oil filter"),
            _slot("Hava filtresi", r"hava filtre|air filter"),
            _slot("Yakıt filtresi", r"yakıt filtre|yakit filtre|mazot|fuel"),
            _slot("Polen filtresi", r"iç kısım|ic kisim|polen|kabin|aktif karbon|iç hava|iç mekan"),
        ),
    ),
    Category(
        key="silecek",
        title="Silecek seti",
        subtitle="Ön ve arka silecek",
        icon="wiper",
        sources=("bosch",),
        bosch_category=_re(r"silecek"),
        slots=(
            _slot("Arka silecek", r"arka|rear"),
            _slot("Ön silecek seti", r"set|ön|on cam|aerotwin|silecek"),
        ),
    ),
    Category(
        key="fren",
        title="Fren sistemi",
        subtitle="Balata, disk, kampana",
        icon="brake",
        sources=("bosch", "trw", "brembo"),
        bosch_category=_re(r"fren"),
        slots=(
            _slot("Balatalar", r"balata"),
            _slot("Diskler", r"disk"),
            _slot("Kampana / pabuç", r"kampana|pabuç|pabuc"),
            _slot("Aşınma sensörü", r"uyarı kontağı|uyari kontagi|aşınma|asinma"),
            _slot("Fren hortumu", r"hortum"),
            _slot("Fren hidroliği", r"hidrolik|hidrolig|sıvı|dot ?\d"),
            _slot("Fren silindiri", r"silindir"),
        ),
    ),
    Category(
        key="ampul",
        title="Ampuller",
        subtitle="Far, sis, sinyal, stop",
        icon="bulb",
        sources=("niken", "bosch"),
        bosch_category=_re(r"aydınlatma|aydinlatma|ampul"),
    ),
    Category(
        key="aku",
        title="Akü",
        subtitle="Marş aküsü",
        icon="battery",
        sources=("bosch",),
        bosch_category=_re(r"akü|aku"),
    ),
    Category(
        key="oto-paspas",
        title="Oto paspas ve bagaj havuzu",
        subtitle="Araca özel paspaslar ve bagaj havuzları",
        icon="car",
        sources=("rizline",),
    ),
)


def get_category(key: str) -> Category | None:
    return next((category for category in CATEGORIES if category.key == key), None)
