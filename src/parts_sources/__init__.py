"""Parça kategorileri ve her kategorinin veri kaynakları.

Bir kategori (ör. "Ön takım") bir veya daha fazla kaynaktan beslenir. Yeni bir site
eklemek için `sources.py` içinde bir `PartSource` yazıp `categories.py` içinde ilgili
kategorinin `sources` listesine eklemek yeterlidir.
"""

from src.parts_sources.categories import CATEGORIES, get_category
from src.parts_sources.service import CategoryNotFound, VehicleNeedsSelection, fetch_category, list_categories

__all__ = ["CATEGORIES", "get_category", "fetch_category", "CategoryNotFound", "VehicleNeedsSelection", "list_categories"]
