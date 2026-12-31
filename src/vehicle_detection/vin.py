
"""VIN format and check-digit utilities for the Turkish market.

For vehicles covered by EU Regulation 2021/535, the 9th position is the
check digit. Since a VIN alone does not identify the first registration date
or vehicle category, format validation does not reject older VINs. The check
digit can be enforced separately when required.
Synthetic examples are generated with a mathematically valid check digit.
"""

import re


# I, O, and Q are prohibited in the Turkish VIN format; the last four VIS characters must be digits.
VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{13}[0-9]{4}$")
# Convert VIN letters to their numeric values for check-digit calculation.
TRANSLITERATION = {
    **{str(number): number for number in range(10)},
    **dict(zip("ABCDEFGH", range(1, 9))),
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
    "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
}
# The 9th position is the check digit, so its weight is zero.
WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
# Defines the sequence of model-year codes used in the 10th VIN position.
YEAR_CODE_SEQUENCE = "ABCDEFGHJKLMNPRSTVWXY123456789"


def _format_vin(value: str) -> str:
    # Normalize the input and apply the Turkish VIN format checks.
    vin = value.strip().upper()
    if not VIN_PATTERN.fullmatch(vin):
        raise ValueError("Türkiye VIN biçiminde 17 karakter, I/O/Q dışı harfler ve son 4 hanede rakam gerekir.")
    return vin


def normalize_vin(value: str, *, require_check_digit: bool = False) -> str:
    # Support older records; require the check digit only when the applicable scope is known.
    vin = _format_vin(value)
    if require_check_digit and not has_valid_check_digit(vin):
        raise ValueError("Türkiye'de ilgili araçlar için 9. karakter VIN kontrol hanesiyle uyuşmuyor.")
    return vin


def calculate_check_digit(value: str) -> str:
    """Calculate the 9th-position check digit according to Turkish rules."""
    vin = _format_vin(value)
    # Multiply character values by their positional weights and calculate the remainder modulo 11.
    remainder = sum(TRANSLITERATION[char] * weight for char, weight in zip(vin, WEIGHTS)) % 11
    return "X" if remainder == 10 else str(remainder)


def has_valid_check_digit(value: str) -> bool:
    """Validate the 9th character using the EU 2021/535 formula applied in Türkiye."""
    vin = _format_vin(value)
    return vin[8] == calculate_check_digit(vin)


def with_valid_check_digit(value: str) -> str:
    """Replace the VIN's 9th character with the calculated check digit."""
    vin = _format_vin(value)
    return vin[:8] + calculate_check_digit(vin) + vin[9:]


def generate_synthetic_vin(value: str, model_year: int) -> str:
    """Generate a synthetic VIN with a valid format and check digit.

    This value is not a real VIN assigned by a manufacturer and is not
    guaranteed to be recognized in any catalog.
    """
    # Replace the model-year character and recalculate the 9th-position check digit.
    vin = _format_vin(value)
    return with_valid_check_digit(vin[:9] + model_year_code(model_year) + vin[10:])


def model_year_code(year: int) -> str:
    """Return the VIN year code for model years from 1980 onward."""
    if year < 1980:
        raise ValueError("VIN model-year codes are supported from 1980 onward.")
    return YEAR_CODE_SEQUENCE[(year - 1980) % len(YEAR_CODE_SEQUENCE)]
