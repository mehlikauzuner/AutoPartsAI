"""Ruhsat (araç tescil belgesi) görüntülerini OCR ile okur.

Akış:
1. Görseli yükle, EXIF yönünü düzelt, çok küçükse büyüt / çok büyükse küçült.
2. Fotoğraftaki belgeyi bul ve mümkünse perspektifini düzelt.
3. RapidOCR (PaddleOCR modelleri, ONNX) ile metin kutularını oku. Birkaç farklı
   ön işleme varyantı okunur; alanlar daha sonra bu okumalar arasında oylanır.
4. Kuruluysa Tesseract (Türkçe) ile ek bir tam metin okuması yapılır.

RapidOCR kutu konumlarını da verdiği için ayrıştırıcı etiketi (ör. "(E) ŞASE NO")
ve yanındaki/altındaki değeri eşleştirebilir. Tesseract kurulu değilse sistem yine
RapidOCR ile çalışır.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from dotenv import load_dotenv
from PIL import Image, ImageOps

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

try:  # iPhone fotoğrafları (HEIC) için; kurulu değilse JPG/PNG yine okunur.
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

# Okuma için hedeflenen görüntü boyutu (uzun kenar, piksel).
MIN_LONG_SIDE = 1400
MAX_LONG_SIDE = 2600


@dataclass
class OcrBox:
    """OCR'nin bulduğu tek bir metin kutusu."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float
    source: str = "rapidocr"

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> float:
        return max(1.0, self.y1 - self.y0)


@dataclass
class OcrPass:
    """Bir ön işleme varyantının OCR sonucu."""

    name: str
    boxes: list[OcrBox]
    width: int
    height: int


@dataclass
class OcrResult:
    """Bir ruhsat görselinin tüm OCR okumaları."""

    passes: list[OcrPass] = field(default_factory=list)
    tesseract_text: str = ""
    engines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        """Tüm okumaları satır düzeninde tek metin olarak döndürür."""
        parts = [boxes_to_text(p.boxes) for p in self.passes]
        if self.tesseract_text:
            parts.append(self.tesseract_text)
        return "\n".join(part for part in parts if part).strip()


# --------------------------------------------------------------------------- #
# Görüntü hazırlama
# --------------------------------------------------------------------------- #

def load_image(image_path: str | Path) -> np.ndarray:
    """Görseli EXIF yönünü düzelterek BGR dizi olarak yükler."""
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        array = np.array(image)
    return cv2.cvtColor(array, cv2.COLOR_RGB2BGR)


def _resize_for_ocr(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    long_side = max(height, width)
    if long_side < MIN_LONG_SIDE:
        scale = MIN_LONG_SIDE / long_side
        return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    if long_side > MAX_LONG_SIDE:
        scale = MAX_LONG_SIDE / long_side
        return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image


def _order_corners(points: np.ndarray) -> np.ndarray:
    points = points.reshape(4, 2).astype("float32")
    total = points.sum(axis=1)
    diff = np.diff(points, axis=1).ravel()
    return np.array([
        points[np.argmin(total)],  # sol üst
        points[np.argmin(diff)],   # sağ üst
        points[np.argmax(total)],  # sağ alt
        points[np.argmax(diff)],   # sol alt
    ], dtype="float32")


def find_document(image: np.ndarray) -> np.ndarray:
    """Fotoğraftaki belgeyi bulup perspektifini düzeltir; bulamazsa görseli aynen döndürür.

    Belge en az görüntünün %25'ini kaplayan dörtgen bir kontur olmalıdır. Taranmış
    veya zaten kırpılmış görsellerde bu adım bir şey değiştirmez.
    """
    height, width = image.shape[:2]
    small_scale = 800 / max(height, width)
    small = cv2.resize(image, None, fx=small_scale, fy=small_scale, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(gray, 40, 120)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    area_total = small.shape[0] * small.shape[1]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        area = cv2.contourArea(contour)
        if area < 0.25 * area_total or area > 0.98 * area_total:
            continue
        approx = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        corners = _order_corners(approx) / small_scale
        top_w = np.linalg.norm(corners[1] - corners[0])
        bottom_w = np.linalg.norm(corners[2] - corners[3])
        left_h = np.linalg.norm(corners[3] - corners[0])
        right_h = np.linalg.norm(corners[2] - corners[1])
        out_w, out_h = int(max(top_w, bottom_w)), int(max(left_h, right_h))
        if out_w < 200 or out_h < 200:
            continue
        target = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], dtype="float32")
        matrix = cv2.getPerspectiveTransform(corners, target)
        return cv2.warpPerspective(image, matrix, (out_w, out_h), flags=cv2.INTER_CUBIC)
    return image


def _variants(image: np.ndarray) -> list[tuple[str, np.ndarray]]:
    """OCR için birkaç ön işleme varyantı üretir."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    sharpened = cv2.addWeighted(clahe, 1.6, cv2.GaussianBlur(clahe, (0, 0), 2.0), -0.6, 0)
    return [
        ("orijinal", image),
        ("kontrast", cv2.cvtColor(sharpened, cv2.COLOR_GRAY2BGR)),
    ]


# --------------------------------------------------------------------------- #
# OCR motorları
# --------------------------------------------------------------------------- #

class OcrUnavailable(RuntimeError):
    """Hiçbir OCR motoru kullanılamıyor."""


@lru_cache(maxsize=1)
def _rapidocr_engine():
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        return None
    return RapidOCR()


def _run_rapidocr(image: np.ndarray) -> list[OcrBox]:
    engine = _rapidocr_engine()
    if engine is None:
        return []
    result, _ = engine(image)
    boxes = []
    for points, text, conf in result or []:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        boxes.append(OcrBox(str(text), min(xs), min(ys), max(xs), max(ys), float(conf)))
    return boxes


def tesseract_available() -> bool:
    cmd = os.getenv("TESSERACT_CMD")
    return bool((cmd and Path(cmd).exists()) or shutil.which("tesseract"))


def _run_tesseract(image: np.ndarray) -> str:
    if not tesseract_available():
        return ""
    try:
        import pytesseract

        if cmd := os.getenv("TESSERACT_CMD"):
            pytesseract.pytesseract.tesseract_cmd = cmd
        languages = pytesseract.get_languages(config="")
        lang = "tur" if "tur" in languages else "eng"
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        return pytesseract.image_to_string(gray, lang=lang, config="--psm 6")
    except Exception:  # Tesseract opsiyonel; hatası okumayı durdurmamalı.
        return ""


def read_image(image: np.ndarray) -> OcrResult:
    """Hazır bir BGR görüntü dizisini okur."""
    image = _resize_for_ocr(find_document(_resize_for_ocr(image)))
    result = OcrResult()
    if _rapidocr_engine() is not None:
        result.engines.append("rapidocr")
        height, width = image.shape[:2]
        for name, variant in _variants(image):
            result.passes.append(OcrPass(name, _run_rapidocr(variant), width, height))
    if os.getenv("AUTOPARTS_TESSERACT", "1") != "0":
        result.tesseract_text = _run_tesseract(image).strip()
        if result.tesseract_text:
            result.engines.append("tesseract")
    if not result.engines:
        raise OcrUnavailable(
            "OCR motoru bulunamadı. `pip install -r requirements.txt` ile rapidocr_onnxruntime kurun "
            "veya Tesseract yükleyin."
        )
    return result


def read_registration(image_path: str | Path) -> OcrResult:
    """Ruhsat görselini okur ve tüm OCR sonuçlarını döndürür."""
    return read_image(load_image(image_path))


def extract_text(image_path: str) -> str:
    """Geriye dönük uyumluluk: görseldeki metni satır düzeninde döndürür."""
    return read_registration(image_path).text


# --------------------------------------------------------------------------- #
# Yardımcılar
# --------------------------------------------------------------------------- #

def group_rows(boxes: list[OcrBox]) -> list[list[OcrBox]]:
    """Kutuları dikey konumlarına göre satırlara gruplar (her satır soldan sağa)."""
    if not boxes:
        return []
    median_h = float(np.median([b.h for b in boxes]))
    rows: list[list[OcrBox]] = []
    for box in sorted(boxes, key=lambda b: b.cy):
        if rows and abs(rows[-1][-1].cy - box.cy) <= 0.6 * median_h:
            rows[-1].append(box)
        else:
            rows.append([box])
    return [sorted(row, key=lambda b: b.x0) for row in rows]


def boxes_to_text(boxes: list[OcrBox]) -> str:
    return "\n".join(" ".join(b.text for b in row) for row in group_rows(boxes))
