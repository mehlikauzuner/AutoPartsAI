"""Türkiye pazarı için VIN biçimi ve kontrol hanesi yardımcıları.

AB/2021/535 kapsamındaki araçlar için 9. konum kontrol hanesidir. VIN tek
başına ilk tescil tarihini veya araç kategorisini göstermediğinden biçim
doğrulaması eski VIN'leri reddetmez; kontrol hanesi ayrıca zorunlu kılınabilir.
Sentetik örnekler matematiksel olarak geçerli kontrol hanesiyle üretilir.
"""

import re


# Türkiye VIN yapısında I/O/Q yasaktır; VIS'in son dört hanesi rakam olmalıdır.
VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{13}[0-9]{4}$")
# Harfleri VIN kontrol hanesi hesabındaki sayısal karşılıklarına çevir.
TRANSLITERATION = {
    **{str(number): number for number in range(10)},
    **dict(zip("ABCDEFGH", range(1, 9))),
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
    "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
}
# 9. konum kontrol hanesidir; bu nedenle ağırlığı sıfırdır.
WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
# VIN'de kullanılan 10. konum model yılı kodunu bu sırayla döndürür.
YEAR_CODE_SEQUENCE = "ABCDEFGHJKLMNPRSTVWXY123456789"


def _format_vin(value: str) -> str:
    # Girdiyi normalize edip Türkiye'deki biçim kontrollerini uygula.
    vin = value.strip().upper()
    if not VIN_PATTERN.fullmatch(vin):
        raise ValueError("Türkiye VIN biçiminde 17 karakter, I/O/Q dışı harfler ve son 4 hanede rakam gerekir.")
    return vin


def normalize_vin(value: str, *, require_check_digit: bool = False) -> str:
    # Eski kayıtları destekle; kontrol hanesini yalnızca kapsam biliniyorsa zorunlu kıl.
    vin = _format_vin(value)
    if require_check_digit and not has_valid_check_digit(vin):
        raise ValueError("Türkiye'de ilgili araçlar için 9. karakter VIN kontrol hanesiyle uyuşmuyor.")
    return vin


def calculate_check_digit(value: str) -> str:
    """Türkiye kurallarındaki 9. konum kontrol hanesini hesaplar."""
    vin = _format_vin(value)
    # Karakter değerlerini konum ağırlıklarıyla çarpıp 11'e bölümünden kalanı bul.
    remainder = sum(TRANSLITERATION[char] * weight for char, weight in zip(vin, WEIGHTS)) % 11
    return "X" if remainder == 10 else str(remainder)


def has_valid_check_digit(value: str) -> bool:
    """9. haneyi Türkiye'nin AB/2021/535 formülüne göre denetler."""
    vin = _format_vin(value)
    return vin[8] == calculate_check_digit(vin)


def with_valid_check_digit(value: str) -> str:
    """VIN'in 9. hanesini hesaplanan kontrol hanesiyle değiştirir."""
    vin = _format_vin(value)
    return vin[:8] + calculate_check_digit(vin) + vin[9:]


def generate_synthetic_vin(value: str, model_year: int) -> str:
    """Biçimi ve kontrol hanesi doğru sentetik VIN üretir.

    Bu değer üretici tarafından atanmış gerçek VIN değildir ve katalogda
    tanınacağını garanti etmez.
    """
    # Yıl hanesini değiştir ve ardından 9. kontrol hanesini yeniden hesapla.
    vin = _format_vin(value)
    return with_valid_check_digit(vin[:9] + model_year_code(model_year) + vin[10:])


def model_year_code(year: int) -> str:
    """1980 ve sonrası model yılları için VIN yıl kodunu döndürür."""
    if year < 1980:
        raise ValueError("VIN model-year codes are supported from 1980 onward.")
    return YEAR_CODE_SEQUENCE[(year - 1980) % len(YEAR_CODE_SEQUENCE)]
