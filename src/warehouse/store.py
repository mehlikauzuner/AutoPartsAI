"""Dükkânın kendi depo stoğu: raf düzeni ve rafa yerleştirilen ürünler (SQLite).

Raf düzeni: dükkân sahibi raf sayısını, her rafın kat sayısını ve her kattaki göz sayısını
girer. Konum "Raf 2 · Kat 3 · Göz 1" biçimindedir; katlar alttan yukarı 1'den başlar.

Ürün: barkod, OEM / parça numarası (virgülle birden çok yazılabilir), ad, marka, adet ve
konum. Araç ekranında bulunan parçaların OEM, çapraz ve parça numaraları bu kayıtlarla
eşleştirilir; eşleşen ürünün rafı gösterilir.

Varsayılan veritabanı: data/warehouse.sqlite3 (AUTOPARTS_WAREHOUSE_DB ile değiştirilebilir).
"""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]

MAX_RACKS = 60
MAX_LEVELS = 12
MAX_SLOTS = 20


class WarehouseError(ValueError):
    """Kullanıcıya gösterilecek doğrulama hatası (ör. dolu rafı silmeye çalışmak)."""


def _db_path() -> Path:
    return Path(os.getenv("AUTOPARTS_WAREHOUSE_DB", str(PROJECT_ROOT / "data" / "warehouse.sqlite3")))


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS racks (
            id INTEGER PRIMARY KEY,
            position INTEGER NOT NULL,
            name TEXT NOT NULL,
            levels INTEGER NOT NULL,
            slots INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY,
            barcode TEXT NOT NULL DEFAULT '',
            oem TEXT NOT NULL DEFAULT '',
            name TEXT NOT NULL DEFAULT '',
            brand TEXT NOT NULL DEFAULT '',
            qty INTEGER NOT NULL DEFAULT 1,
            rack_id INTEGER NOT NULL REFERENCES racks(id),
            level INTEGER NOT NULL,
            slot INTEGER NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS items_location ON items(rack_id, level, slot);
        CREATE TABLE IF NOT EXISTS movements (
            id INTEGER PRIMARY KEY,
            item_id INTEGER,
            kind TEXT NOT NULL,
            delta INTEGER NOT NULL DEFAULT 0,
            qty_after INTEGER,
            label TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS movements_item ON movements(item_id, id);
        """
    )
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(items)")}
    if "min_qty" not in cols:  # eski veritabanları için
        conn.execute("ALTER TABLE items ADD COLUMN min_qty INTEGER NOT NULL DEFAULT 0")
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_code(code: str) -> str:
    """Kodları karşılaştırmak için: büyük harf, yalnız harf ve rakam (ör. "0 986 424-042" -> "0986424042")."""
    return re.sub(r"[^0-9A-Z]", "", (code or "").upper().replace("İ", "I"))


def split_codes(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"[,;\n/]+", text or "") if c.strip()]


# --------------------------------------------------------------------------- raf düzeni

def _rack_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "position": row["position"], "name": row["name"],
            "levels": row["levels"], "slots": row["slots"]}


def get_layout() -> dict[str, Any]:
    with _connect() as conn:
        racks = [_rack_dict(r) for r in conn.execute("SELECT * FROM racks ORDER BY position")]
        counts = {
            (r["rack_id"], r["level"], r["slot"]): r["n"]
            for r in conn.execute("SELECT rack_id, level, slot, SUM(qty) AS n FROM items GROUP BY rack_id, level, slot")
        }
    for rack in racks:
        rack["used_slots"] = sum(1 for (rid, _, _), n in counts.items() if rid == rack["id"] and n > 0)
    return {"racks": racks}


def set_layout(rack_count: int, levels: int, slots: int) -> dict[str, Any]:
    """Raf sayısını ve her rafın kat/göz sayısını ayarlar.

    Raf eklemek her zaman serbesttir. Raf sayısını azaltmak, kat veya göz sayısını düşürmek
    yalnızca kaldırılacak yerlerde ürün yoksa yapılır (ürünler kaybolmasın diye).
    """
    if not 1 <= rack_count <= MAX_RACKS:
        raise WarehouseError(f"Raf sayısı 1 ile {MAX_RACKS} arasında olmalı.")
    if not 1 <= levels <= MAX_LEVELS:
        raise WarehouseError(f"Kat sayısı 1 ile {MAX_LEVELS} arasında olmalı.")
    if not 1 <= slots <= MAX_SLOTS:
        raise WarehouseError(f"Göz sayısı 1 ile {MAX_SLOTS} arasında olmalı.")
    with _connect() as conn:
        racks = [_rack_dict(r) for r in conn.execute("SELECT * FROM racks ORDER BY position")]
        removed = racks[rack_count:]
        for rack in removed:
            if conn.execute("SELECT 1 FROM items WHERE rack_id = ? LIMIT 1", (rack["id"],)).fetchone():
                raise WarehouseError(f"{rack['name']} üzerinde ürün var; önce ürünleri başka rafa taşıyın.")
        blocked = conn.execute(
            "SELECT r.name FROM items i JOIN racks r ON r.id = i.rack_id "
            "WHERE r.position < ? AND (i.level > ? OR i.slot > ?) LIMIT 1",
            (rack_count, levels, slots),
        ).fetchone()
        if blocked:
            raise WarehouseError(f"{blocked['name']} üzerinde kaldırılacak kat/gözde ürün var; önce taşıyın.")
        for rack in removed:
            conn.execute("DELETE FROM racks WHERE id = ?", (rack["id"],))
        conn.execute("UPDATE racks SET levels = ?, slots = ?", (levels, slots))
        for pos in range(len(racks), rack_count):
            conn.execute("INSERT INTO racks (position, name, levels, slots) VALUES (?, ?, ?, ?)",
                         (pos, f"Raf {pos + 1}", levels, slots))
    return get_layout()


def rename_rack(rack_id: int, name: str) -> dict[str, Any]:
    name = (name or "").strip()[:30]
    if not name:
        raise WarehouseError("Raf adı boş olamaz.")
    with _connect() as conn:
        if not conn.execute("UPDATE racks SET name = ? WHERE id = ?", (name, rack_id)).rowcount:
            raise KeyError(rack_id)
    return get_layout()


# --------------------------------------------------------------------------- ürünler

_ITEM_SQL = (
    "SELECT i.*, r.name AS rack_name, r.position AS rack_position FROM items i "
    "JOIN racks r ON r.id = i.rack_id"
)


def _item_dict(row: sqlite3.Row) -> dict[str, Any]:
    item = {k: row[k] for k in ("id", "barcode", "oem", "name", "brand", "qty", "min_qty", "rack_id", "level", "slot",
                                "note", "created_at", "updated_at", "rack_name")}
    item["location"] = f"{row['rack_name']} · Kat {row['level']} · Göz {row['slot']}"
    item["low"] = bool(row["min_qty"]) and row["qty"] <= row["min_qty"]
    return item


def _label(item: dict[str, Any]) -> str:
    return " ".join(x for x in (item.get("brand"), item.get("name")) if x) or item.get("oem") or item.get("barcode") or "Ürün"


def _log(conn: sqlite3.Connection, item: dict[str, Any], kind: str, delta: int = 0, qty_after: Optional[int] = None,
         reason: str = "", location: Optional[str] = None) -> None:
    conn.execute(
        "INSERT INTO movements (item_id, kind, delta, qty_after, label, location, reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (item.get("id"), kind, delta, qty_after, _label(item), location or item.get("location", ""), reason, _now()),
    )


def _check_location(conn: sqlite3.Connection, rack_id: int, level: int, slot: int) -> None:
    rack = conn.execute("SELECT * FROM racks WHERE id = ?", (rack_id,)).fetchone()
    if not rack:
        raise WarehouseError("Seçilen raf bulunamadı.")
    if not 1 <= level <= rack["levels"]:
        raise WarehouseError(f"{rack['name']} için kat 1–{rack['levels']} arasında olmalı.")
    if not 1 <= slot <= rack["slots"]:
        raise WarehouseError(f"{rack['name']} için göz 1–{rack['slots']} arasında olmalı.")


def list_items(query: str = "", low_only: bool = False) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(_ITEM_SQL + " ORDER BY r.position, i.level, i.slot, i.name").fetchall()
    items = [_item_dict(r) for r in rows]
    if low_only:
        items = [it for it in items if it["low"]]
    q = (query or "").strip().lower()
    if not q:
        return items
    qn = normalize_code(query)
    return [
        it for it in items
        if q in f"{it['name']} {it['brand']} {it['rack_name']} {it['note']}".lower()
        or (qn and (qn in normalize_code(it["barcode"]) or qn in normalize_code(it["oem"])))
    ]


def get_item(item_id: int) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(_ITEM_SQL + " WHERE i.id = ?", (item_id,)).fetchone()
    if not row:
        raise KeyError(item_id)
    return _item_dict(row)


def find_by_barcode(barcode: str) -> list[dict[str, Any]]:
    code = normalize_code(barcode)
    if not code:
        return []
    return [it for it in list_items() if normalize_code(it["barcode"]) == code]


def add_item(*, rack_id: int, level: int, slot: int, barcode: str = "", oem: str = "", name: str = "",
             brand: str = "", qty: int = 1, note: str = "", min_qty: int = 0) -> dict[str, Any]:
    """Ürünü rafa ekler. Aynı barkod/OEM aynı gözde zaten varsa yalnızca adedi artar."""
    barcode, oem, name, brand = (barcode or "").strip(), (oem or "").strip(), (name or "").strip(), (brand or "").strip()
    if not (barcode or oem):
        raise WarehouseError("Barkod ya da OEM / parça numarasından en az biri gerekli.")
    if qty < 1:
        raise WarehouseError("Adet en az 1 olmalı.")
    now = _now()
    with _connect() as conn:
        _check_location(conn, rack_id, level, slot)
        same = conn.execute(
            "SELECT id FROM items WHERE rack_id = ? AND level = ? AND slot = ? AND barcode = ? AND oem = ?",
            (rack_id, level, slot, barcode, oem),
        ).fetchone()
        if same:
            conn.execute("UPDATE items SET qty = qty + ?, updated_at = ? WHERE id = ?", (qty, now, same["id"]))
            if min_qty:
                conn.execute("UPDATE items SET min_qty = ? WHERE id = ?", (max(0, int(min_qty)), same["id"]))
            item_id = same["id"]
        else:
            item_id = conn.execute(
                "INSERT INTO items (barcode, oem, name, brand, qty, min_qty, rack_id, level, slot, note, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (barcode, oem, name, brand, qty, max(0, int(min_qty or 0)), rack_id, level, slot, (note or "").strip(), now, now),
            ).lastrowid
        row = conn.execute(_ITEM_SQL + " WHERE i.id = ?", (item_id,)).fetchone()
        item = _item_dict(row)
        _log(conn, item, "giriş", qty, item["qty"], "Rafa eklendi")
    return get_item(item_id)


EDITABLE = ("barcode", "oem", "name", "brand", "qty", "min_qty", "rack_id", "level", "slot", "note")


def update_item(item_id: int, changes: dict[str, Any], reason: str = "") -> dict[str, Any]:
    """Ürünü günceller. Adet değişimi giriş/çıkış, konum değişimi taşıma olarak geçmişe yazılır."""
    current = get_item(item_id)
    data = {k: v for k, v in changes.items() if k in EDITABLE and v is not None}
    if not data:
        return current
    merged = {**current, **data}
    if int(merged["qty"]) < 0:
        raise WarehouseError("Adet negatif olamaz.")
    if int(merged.get("min_qty") or 0) < 0:
        raise WarehouseError("Kritik stok negatif olamaz.")
    with _connect() as conn:
        _check_location(conn, int(merged["rack_id"]), int(merged["level"]), int(merged["slot"]))
        sets = ", ".join(f"{k} = ?" for k in data)
        conn.execute(f"UPDATE items SET {sets}, updated_at = ? WHERE id = ?", (*data.values(), _now(), item_id))
        after = _item_dict(conn.execute(_ITEM_SQL + " WHERE i.id = ?", (item_id,)).fetchone())
        delta = after["qty"] - current["qty"]
        if delta:
            _log(conn, after, "giriş" if delta > 0 else "çıkış", delta, after["qty"],
                 reason or ("Stok eklendi" if delta > 0 else "Satış / çıkış"))
        if after["location"] != current["location"]:
            _log(conn, after, "taşıma", 0, after["qty"], f"{current['location']} → {after['location']}")
    return get_item(item_id)


def move_item(item_id: int, rack_id: int, level: int, slot: int) -> dict[str, Any]:
    """Ürünü başka bir göze taşır."""
    return update_item(item_id, {"rack_id": rack_id, "level": level, "slot": slot})


def delete_item(item_id: int) -> None:
    item = get_item(item_id)
    with _connect() as conn:
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        _log(conn, item, "silme", -item["qty"], 0, "Kayıt silindi")


def list_movements(limit: int = 30, item_id: Optional[int] = None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 500))
    with _connect() as conn:
        if item_id:
            rows = conn.execute("SELECT * FROM movements WHERE item_id = ? ORDER BY id DESC LIMIT ?", (item_id, limit))
        else:
            rows = conn.execute("SELECT * FROM movements ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]


def first_empty_slot(rack_id: Optional[int] = None) -> Optional[dict[str, Any]]:
    """İlk boş göz (raf sırasıyla, alt kattan yukarı, soldan sağa). rack_id verilirse yalnız o rafta arar."""
    with _connect() as conn:
        racks = [_rack_dict(r) for r in conn.execute("SELECT * FROM racks ORDER BY position")]
        used = {(r["rack_id"], r["level"], r["slot"]) for r in conn.execute("SELECT rack_id, level, slot FROM items WHERE qty > 0")}
    for rack in racks:
        if rack_id and rack["id"] != rack_id:
            continue
        for level in range(1, rack["levels"] + 1):
            for slot in range(1, rack["slots"] + 1):
                if (rack["id"], level, slot) not in used:
                    return {"rack_id": rack["id"], "level": level, "slot": slot, "rack_name": rack["name"],
                            "location": f"{rack['name']} · Kat {level} · Göz {slot}"}
    return None


def match_codes(codes: Iterable[str]) -> dict[str, list[dict[str, Any]]]:
    """Verilen parça kodlarından (OEM, çapraz, parça no) depoda stokta olanları bulur.

    Dönüş: {normalize edilmiş kod: [o koda uyan stoktaki ürünler]}.
    """
    wanted = {normalize_code(c) for c in codes if normalize_code(c)}
    if not wanted:
        return {}
    found: dict[str, list[dict[str, Any]]] = {}
    for item in list_items():
        if item["qty"] <= 0:
            continue
        keys = {normalize_code(c) for c in split_codes(item["oem"])} | {normalize_code(item["barcode"])}
        for key in keys & wanted:
            found.setdefault(key, []).append(item)
    return found


def stock_summary() -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) AS kinds, COALESCE(SUM(qty), 0) AS pieces FROM items WHERE qty > 0").fetchone()
        low = conn.execute("SELECT COUNT(*) AS n FROM items WHERE min_qty > 0 AND qty <= min_qty").fetchone()
    return {"kinds": row["kinds"], "pieces": row["pieces"], "low": low["n"]}

