
"""Brand identification using the first three VIN characters (WMI: World Manufacturer Identifier).

Used as a fallback when the brand field cannot be read from the vehicle
registration document. The list covers commonly encountered brands in Türkiye.
Unknown codes return no brand rather than producing an unreliable guess.
"""

WMI_BRANDS: dict[str, str] = {
    # Volkswagen Group
    "WVW": "Volkswagen", "WV1": "Volkswagen", "WV2": "Volkswagen", "WV3": "Volkswagen",
    "3VW": "Volkswagen", "9BW": "Volkswagen", "AAV": "Volkswagen",
    "WAU": "Audi", "WA1": "Audi", "TRU": "Audi",
    "TMB": "Skoda", "VSS": "Seat", "VS6": "Seat",
    "WP0": "Porsche", "WP1": "Porsche",
    # Renault / Dacia / Nissan
    "VF1": "Renault", "VF6": "Renault", "VF8": "Renault", "UU1": "Dacia", "VGA": "Dacia",
    "SJN": "Nissan", "JN1": "Nissan", "VSK": "Nissan",
    # Stellantis
    "VF3": "Peugeot", "VR3": "Peugeot", "VF7": "Citroen", "VR7": "Citroen", "VXK": "Opel",
    "W0L": "Opel", "W0V": "Opel", "ZFA": "Fiat", "ZFC": "Fiat",
    "NM4": "Fiat", "ZAR": "Alfa Romeo", "ZCF": "Iveco", "ZAP": "Piaggio",
    "1C4": "Jeep", "ZAC": "Jeep",
    # Ford
    "WF0": "Ford", "NM0": "Ford", "1FA": "Ford", "1FT": "Ford", "1FM": "Ford",
    # Toyota / Honda / Hyundai / Kia
    "NMT": "Toyota", "SB1": "Toyota", "JTD": "Toyota", "JTN": "Toyota", "JTE": "Toyota",
    "VNK": "Toyota", "JTM": "Toyota",
    "NLA": "Honda", "SHH": "Honda", "JHM": "Honda",
    "NLH": "Hyundai", "KMH": "Hyundai", "TMA": "Hyundai", "MAL": "Hyundai",
    "KNA": "Kia", "KNE": "Kia", "U5Y": "Kia", "U6Y": "Kia",
    # German premium brands
    "WBA": "BMW", "WBS": "BMW", "WBY": "BMW", "WMW": "Mini",
    "WDD": "Mercedes-Benz", "WDB": "Mercedes-Benz", "WDC": "Mercedes-Benz",
    "W1K": "Mercedes-Benz", "W1N": "Mercedes-Benz", "W1V": "Mercedes-Benz", "NMB": "Mercedes-Benz",
    # Other brands
    "YV1": "Volvo", "YV4": "Volvo", "JMZ": "Mazda", "JS2": "Suzuki", "TSM": "Suzuki",
    "MMB": "Mitsubishi", "JMB": "Mitsubishi", "LRW": "Tesla", "5YJ": "Tesla", "XP7": "Tesla",
    "NLE": "Mercedes-Benz", "LSJ": "MG",
}


def brand_from_vin(vin: str | None) -> str | None:
    if not vin or len(vin) < 3:
        return None
    return WMI_BRANDS.get(vin[:3].upper())
