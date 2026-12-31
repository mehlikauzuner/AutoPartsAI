
"""Reads vehicle registration document images using OCR.

Processing pipeline:
1. Load the image, correct its EXIF orientation, and resize it when necessary.
2. Detect the document and correct its perspective when possible.
3. Use RapidOCR (PaddleOCR models with ONNX) to detect text boxes.
   Multiple preprocessing variants are processed to improve recognition reliability.

OCR bounding box coordinates allow the parser to match field labels
(e.g. "(E) CHASSIS NO") with their corresponding values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

# Register HEIC support when the optional dependency is available.
try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

# Target image dimensions used to balance OCR accuracy and processing cost.
MIN_LONG_SIDE = 1400
MAX_LONG_SIDE = 2600


@dataclass
class OcrBox:
    """Represents a single text bounding box detected by OCR."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float
    source: str = "rapidocr"

    # Center coordinates are useful for grouping detected text into rows.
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
    """Stores OCR results from a single preprocessing variant."""

    name: str
    boxes: list[OcrBox]
    width: int
    height: int


@dataclass
class OcrResult:
    """Stores all OCR readings obtained from a registration document image."""

    passes: list[OcrPass] = field(default_factory=list)
    engines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        """Returns all OCR readings as a single line-based text string."""
        # Combine the text extracted from all preprocessing passes.
        parts = [boxes_to_text(p.boxes) for p in self.passes]
        return "\n".join(part for part in parts if part).strip()


# --------------------------------------------------------------------------- #
# Image preprocessing
# --------------------------------------------------------------------------- #

def load_image(image_path: str | Path) -> np.ndarray:
    """Loads an image as a BGR array after correcting its EXIF orientation."""
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")
    with Image.open(path) as source:
        # Apply EXIF orientation before converting the image to RGB.
        image = ImageOps.exif_transpose(source).convert("RGB")
        array = np.array(image)
    return cv2.cvtColor(array, cv2.COLOR_RGB2BGR)


def _resize_for_ocr(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    long_side = max(height, width)

    # Resize images to a suitable range for more consistent OCR results.
    if long_side < MIN_LONG_SIDE:
        scale = MIN_LONG_SIDE / long_side
        return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    if long_side > MAX_LONG_SIDE:
        scale = MAX_LONG_SIDE / long_side
        return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image


def _order_corners(points: np.ndarray) -> np.ndarray:
    # Arrange detected corners in top-left, top-right, bottom-right, bottom-left order.
    points = points.reshape(4, 2).astype("float32")
    total = points.sum(axis=1)
    diff = np.diff(points, axis=1).ravel()
    return np.array([
        points[np.argmin(total)],  # Top-left
        points[np.argmin(diff)],   # Top-right
        points[np.argmax(total)],  # Bottom-right
        points[np.argmax(diff)],   # Bottom-left
    ], dtype="float32")


def find_document(image: np.ndarray) -> np.ndarray:
    """Detects the document and corrects its perspective when possible.

    If no suitable document boundary is found, the original image is returned.
    The detected document must have a quadrilateral contour covering at least
    25% of the image area.
    """
    height, width = image.shape[:2]

    # Use a smaller working image to make contour detection more efficient.
    small_scale = 800 / max(height, width)
    small = cv2.resize(image, None, fx=small_scale, fy=small_scale, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(gray, 40, 120)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # Check the largest contours first, since the document is expected to be prominent.
    area_total = small.shape[0] * small.shape[1]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        area = cv2.contourArea(contour)
        if area < 0.25 * area_total or area > 0.98 * area_total:
            continue
        approx = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue

        # Restore corner coordinates to the original image scale.
        corners = _order_corners(approx) / small_scale
        top_w = np.linalg.norm(corners[1] - corners[0])
        bottom_w = np.linalg.norm(corners[2] - corners[3])
        left_h = np.linalg.norm(corners[3] - corners[0])
        right_h = np.linalg.norm(corners[2] - corners[1])
        out_w, out_h = int(max(top_w, bottom_w)), int(max(left_h, right_h))
        if out_w < 200 or out_h < 200:
            continue

        # Apply perspective transformation to obtain a front-facing document image.
        target = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], dtype="float32")
        matrix = cv2.getPerspectiveTransform(corners, target)
        return cv2.warpPerspective(image, matrix, (out_w, out_h), flags=cv2.INTER_CUBIC)
    return image


def _variants(image: np.ndarray) -> list[tuple[str, np.ndarray]]:
    """Generates multiple preprocessing variants for OCR."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # Enhance local contrast and sharpen text to improve recognition in difficult images.
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    sharpened = cv2.addWeighted(clahe, 1.6, cv2.GaussianBlur(clahe, (0, 0), 2.0), -0.6, 0)
    return [
        ("original", image),
        ("contrast", cv2.cvtColor(sharpened, cv2.COLOR_GRAY2BGR)),
    ]


# --------------------------------------------------------------------------- #
# OCR engine
# --------------------------------------------------------------------------- #

class OcrUnavailable(RuntimeError):
    """Raised when no OCR engine is available."""


# Cache the OCR engine so the model is initialized only once.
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

    # Convert OCR polygon coordinates into bounding boxes for later field matching.
    result, _ = engine(image)
    boxes = []
    for points, text, conf in result or []:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        boxes.append(OcrBox(str(text), min(xs), min(ys), max(xs), max(ys), float(conf)))
    return boxes


def read_image(image: np.ndarray) -> OcrResult:
    """Processes a prepared BGR image and returns its OCR results."""
    # Normalize image size and correct document perspective before OCR processing.
    image = _resize_for_ocr(find_document(_resize_for_ocr(image)))
    result = OcrResult()

    # Run OCR on each preprocessing variant to improve text extraction reliability.
    if _rapidocr_engine() is not None:
        result.engines.append("rapidocr")
        height, width = image.shape[:2]
        for name, variant in _variants(image):
            result.passes.append(OcrPass(name, _run_rapidocr(variant), width, height))
    if not result.engines:
        raise OcrUnavailable(
            "RapidOCR is unavailable. Install dependencies using `pip install -r requirements.txt`."
        )
    return result


def read_registration(image_path: str | Path) -> OcrResult:
    """Reads a vehicle registration document image and returns all OCR results."""
    return read_image(load_image(image_path))


def extract_text(image_path: str) -> str:
    """Returns extracted image text in line-based format for backward compatibility."""
    return read_registration(image_path).text


# --------------------------------------------------------------------------- #
# Helper functions
# --------------------------------------------------------------------------- #

def group_rows(boxes: list[OcrBox]) -> list[list[OcrBox]]:
    """Groups text boxes into rows based on their vertical positions."""
    if not boxes:
        return []

    # Use median text height as a reference to group nearby OCR boxes into rows.
    median_h = float(np.median([b.h for b in boxes]))
    rows: list[list[OcrBox]] = []
    for box in sorted(boxes, key=lambda b: b.cy):
        if rows and abs(rows[-1][-1].cy - box.cy) <= 0.6 * median_h:
            rows[-1].append(box)
        else:
            rows.append([box])

    # Sort each row horizontally to preserve the document's reading order.
    return [sorted(row, key=lambda b: b.x0) for row in rows]


def boxes_to_text(boxes: list[OcrBox]) -> str:
    """Reconstructs readable text from OCR bounding boxes."""
    # Join text boxes within each row while preserving their reading order.
    return "\n".join(" ".join(b.text for b in row) for row in group_rows(boxes))
