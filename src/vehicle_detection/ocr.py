from pathlib import Path

import os

import pytesseract
from dotenv import load_dotenv
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

# Proje kökündeki .env dosyası varsa yükle. TESSERACT_CMD tanımlı değilse
# pytesseract, sistem PATH'indeki `tesseract` komutunu kullanır.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")
tesseract_cmd = os.getenv("TESSERACT_CMD")
if tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd


def extract_text(image_path: str) -> str:
    # Gorsel dosyasinin varligini kontrol et
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        # İlk olarak ruhsatın tamamını tek seferde oku.
        text = pytesseract.image_to_string(image, lang="tur", config="--psm 6")
        upper_text = text.upper()
        required_labels = (
            ("VIN", "SASI", "ŞASİ"),
            ("MARKA",),
            ("TIP", "TİP", "MODEL:"),
            ("MODEL YILI", "YIL:"),
            ("MOTOR HACMI", "MOTOR HACMİ"),
            ("YAKIT",),
        )

        # Gerekli alanlar okunmuşsa ek OCR geçişi yapmadan sonucu döndür.
        if all(any(label in upper_text for label in group) for group in required_labels):
            return text.strip()

        # Eksik alan varsa eski ruhsat akışındaki gibi sol araç tablosunu şeritlere böl.
        gray = ImageOps.grayscale(image)
        gray = ImageOps.autocontrast(gray)
        table = gray.crop((0, 0, gray.width // 2, gray.height))
        strip_height = max(80, int(table.height * 0.12))
        step = max(40, int(strip_height * 0.65))
        strip_texts = []

        # Üst üste bindirilen şeritler alanların iki parçaya bölünmesini önler.
        for top in range(0, table.height, step):
            strip = table.crop((0, top, table.width, min(top + strip_height, table.height)))
            strip = strip.resize((strip.width * 2, strip.height * 2), Image.Resampling.LANCZOS)
            strip = ImageEnhance.Contrast(strip).enhance(1.35)
            strip = strip.filter(ImageFilter.MedianFilter(size=3))
            strip_texts.append(pytesseract.image_to_string(strip, lang="tur", config="--psm 6"))

        # Tam görüntü ve hedefli şerit okumalarını birlikte parser'a ver.
        text = "\n".join([text, *strip_texts])

    return text.strip()
