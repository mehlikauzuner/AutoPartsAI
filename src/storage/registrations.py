"""Okunan ruhsatları SQLite veritabanında saklar.

Her yükleme bir kayıt olur: okunan alanlar, alan güven puanları, OCR ham metni
(TC kimlik no gibi 11 haneli sayılar maskelenmiş) ve görselin bir kopyası. Kullanıcı
yanlış okunan alanları düzeltebilir; düzeltilen kayıt "onaylı" olarak işaretlenir.
Onaylı kayıtlar ileride OCR doğruluğunu ölçmek veya model eğitmek için etiketli
veri kümesi olarak kullanılabilir.

Varsayılan veritabanı: data/autoparts.sqlite3 (AUTOPARTS_DB ile değiştirilebilir).
Görseller: data/registrations/ (AUTOPARTS_REGISTRATION_DIR ile değiştirilebilir).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from src.vehicle_detection.registration import KEY_FIELDS, RegistrationData

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Veritabanında sütun olarak tutulan alanlar (RegistrationData ile aynı adlar).
FIELD_COLUMNS = (
    "vin", "engine_number", "engine_code", "plate", "brand", "trade_name", "type_code",
    "model_year", "first_registration_date", "registration_date", "vehicle_class",
    "body_type", "color", "displacement_cc", "power_kw", "fuel_type", "engine_description",
)
EDITABLE_FIELDS = set(FIELD_COLUMNS)


def _db_path() -> Path:
    return Path(os.getenv("AUTOPARTS_DB", str(PROJECT_ROOT / "data" / "autoparts.sqlite3")))


def _image_dir() -> Path:
    return Path(os.getenv("AUTOPARTS_REGISTRATION_DIR", str(PROJECT_ROOT / "data" / "registrations")))


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    columns = ",\n".join(f"{name} TEXT" for name in FIELD_COLUMNS)
    connection.execute(f"""
        CREATE TABLE IF NOT EXISTS registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            image_sha256 TEXT,
            image_path TEXT,
            original_filename TEXT,
            {columns},
            field_confidence TEXT,
            field_source TEXT,
            ocr_engines TEXT,
            ocr_text TEXT,
            confirmed INTEGER NOT NULL DEFAULT 0
        )
    """)
    # Sonradan eklenen sütunlar (eski veritabanlarını da güncelle).
    existing = {row[1] for row in connection.execute("PRAGMA table_info(registrations)")}
    for column, kind in (("ocr_original", "TEXT"), ("ocr_seconds", "REAL")):
        if column not in existing:
            connection.execute(f"ALTER TABLE registrations ADD COLUMN {column} {kind}")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_registrations_vin ON registrations(vin)")
    return connection


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mask_personal_numbers(text: str) -> str:
    """11 haneli TC kimlik numaralarını maskeler; ruhsat sahibi verisi saklanmaz."""
    return re.sub(r"(?<!\d)\d{11}(?!\d)", "***********", text)


def _serialize(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def save_registration(
    data: RegistrationData,
    *,
    image_path: Optional[Path] = None,
    original_filename: Optional[str] = None,
    ocr_text: str = "",
    ocr_seconds: Optional[float] = None,
) -> int:
    """Ruhsatı tek kayıt olarak saklar; aynı ruhsat yeniden okunursa kaydı günceller."""
    digest = None
    if image_path and image_path.exists():
        digest = hashlib.sha256(image_path.read_bytes()).hexdigest()

    now = _now()
    values = {name: _serialize(getattr(data, name)) for name in FIELD_COLUMNS}
    vin = re.sub(r"[^A-Z0-9]", "", str(values.get("vin") or "").upper())
    plate = re.sub(r"[^A-Z0-9]", "", str(values.get("plate") or "").upper())
    removed_images: list[str | None] = []
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, vin, plate, image_sha256, image_path, confirmed FROM registrations ORDER BY id DESC"
        ).fetchall()
        matches = []
        for row in rows:
            old_vin = re.sub(r"[^A-Z0-9]", "", str(row["vin"] or "").upper())
            old_plate = re.sub(r"[^A-Z0-9]", "", str(row["plate"] or "").upper())
            same_image = bool(digest and row["image_sha256"] == digest)
            same_vin = len(vin) == 17 and old_vin == vin
            same_plate = len(plate) >= 5 and old_plate == plate
            if same_image or same_vin or same_plate:
                matches.append(row)

        if matches:
            record_id = int(matches[0]["id"])
            # Tekrarlanan geçmiş okumaları bir kayda indir; en yeni kaydı koru.
            removed = matches[1:]
            removed_images.extend(row["image_path"] for row in removed)
            if removed:
                connection.executemany("DELETE FROM registrations WHERE id = ?",
                                       [(int(row["id"]),) for row in removed])
            is_confirmed = bool(matches[0]["confirmed"])
            assignments = []
            params: list[Any] = []
            if not is_confirmed:
                for name in FIELD_COLUMNS:
                    assignments.append(f"{name} = ?")
                    params.append(values[name])
                assignments.extend(("field_confidence = ?", "field_source = ?"))
                params.extend((json.dumps(data.field_confidence),
                               json.dumps(data.field_source, ensure_ascii=False)))
            assignments.extend(("updated_at = ?", "image_sha256 = ?", "original_filename = ?",
                                "ocr_engines = ?", "ocr_text = ?", "ocr_original = ?", "ocr_seconds = ?"))
            params.extend((now, digest, original_filename, json.dumps(data.ocr_engines),
                           mask_personal_numbers(ocr_text), json.dumps(values, ensure_ascii=False), ocr_seconds))
            connection.execute(f"UPDATE registrations SET {', '.join(assignments)} WHERE id = ?",
                               (*params, record_id))
        else:
            cursor = connection.execute(
                f"""INSERT INTO registrations (created_at, updated_at, image_sha256, original_filename,
                    {", ".join(FIELD_COLUMNS)}, field_confidence, field_source, ocr_engines, ocr_text,
                    ocr_original, ocr_seconds)
                    VALUES (?, ?, ?, ?, {", ".join("?" for _ in FIELD_COLUMNS)}, ?, ?, ?, ?, ?, ?)""",
                (now, now, digest, original_filename, *values.values(),
                 json.dumps(data.field_confidence), json.dumps(data.field_source, ensure_ascii=False),
                 json.dumps(data.ocr_engines), mask_personal_numbers(ocr_text),
                 json.dumps(values, ensure_ascii=False), ocr_seconds),
            )
            record_id = int(cursor.lastrowid)

        if image_path and image_path.exists():
            target_dir = _image_dir()
            target_dir.mkdir(parents=True, exist_ok=True)
            suffix = Path(original_filename or "").suffix.lower() or ".jpg"
            if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp", ".tif", ".tiff"}:
                suffix = ".jpg"
            target = target_dir / f"ruhsat_{record_id:05d}{suffix}"
            old_path = connection.execute("SELECT image_path FROM registrations WHERE id = ?",
                                          (record_id,)).fetchone()["image_path"]
            if old_path and old_path != str(target):
                removed_images.append(old_path)
            shutil.copyfile(image_path, target)
            connection.execute("UPDATE registrations SET image_path = ? WHERE id = ?",
                               (str(target.relative_to(PROJECT_ROOT)) if target.is_relative_to(PROJECT_ROOT)
                                else str(target), record_id))
    _remove_registration_images(removed_images)
    return record_id


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    for key in ("model_year", "displacement_cc", "power_kw"):
        if record.get(key) is not None:
            record[key] = int(record[key])
    for key in ("field_confidence", "field_source", "ocr_engines"):
        record[key] = json.loads(record[key]) if record.get(key) else ({} if key != "ocr_engines" else [])
    record["confirmed"] = bool(record["confirmed"])
    record.pop("ocr_original", None)
    record["missing_fields"] = [name for name in KEY_FIELDS if record.get(name) in (None, "")]
    record.pop("ocr_text", None)
    return record


def get_registration(record_id: int, *, include_text: bool = False) -> Optional[dict[str, Any]]:
    with _connect() as connection:
        row = connection.execute("SELECT * FROM registrations WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        return None
    record = _row_to_dict(row)
    if include_text:
        record["ocr_text"] = row["ocr_text"]
    return record


def list_registrations(limit: int = 50, vin: Optional[str] = None) -> list[dict[str, Any]]:
    """Return the newest registration for each vehicle, while retaining every DB record."""
    query = "SELECT * FROM registrations"
    params: list[Any] = []
    if vin:
        query += " WHERE vin = ?"
        params.append(vin.upper())
    query += " ORDER BY id DESC"
    with _connect() as connection:
        rows = connection.execute(query, params).fetchall()

    records: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        record = _row_to_dict(row)
        if record.get("vin"):
            identity = ("vin", re.sub(r"[^A-Z0-9]", "", record["vin"].upper()))
        elif record.get("plate"):
            identity = ("plate", re.sub(r"[^A-Z0-9]", "", record["plate"].upper()))
        elif record.get("image_sha256"):
            identity = ("image", record["image_sha256"])
        else:
            identity = ("record", str(record["id"]))
        if identity in seen:
            continue
        seen.add(identity)
        records.append(record)
        if len(records) >= limit:
            break
    return records


def _remove_registration_images(paths: list[str | None]) -> None:
    image_root = _image_dir().resolve()
    for value in paths:
        if not value:
            continue
        path = Path(value)
        path = path if path.is_absolute() else PROJECT_ROOT / path
        try:
            resolved = path.resolve()
            if resolved.is_relative_to(image_root):
                resolved.unlink(missing_ok=True)
        except OSError:
            # A missing or locked image should not leave its database record behind.
            continue


def delete_registration(record_id: int) -> bool:
    """Bir ruhsat kaydını ve kayıt klasöründeki görsel kopyasını siler."""
    with _connect() as connection:
        row = connection.execute("SELECT image_path FROM registrations WHERE id = ?", (record_id,)).fetchone()
        if row is None:
            return False
        image_path = row["image_path"]
        connection.execute("DELETE FROM registrations WHERE id = ?", (record_id,))
    _remove_registration_images([image_path])
    return True


def clear_registrations() -> int:
    """Tüm ruhsat kayıtlarını ve kayıt klasöründeki görsel kopyalarını siler."""
    with _connect() as connection:
        rows = connection.execute("SELECT image_path FROM registrations").fetchall()
        connection.execute("DELETE FROM registrations")
    _remove_registration_images([row["image_path"] for row in rows])
    return len(rows)


def update_registration(record_id: int, changes: dict[str, Any], *, confirm: bool = True) -> Optional[dict[str, Any]]:
    """Kullanıcının düzelttiği alanları kaydeder; düzeltilen alanların kaynağı 'kullanici' olur."""
    changes = {key: value for key, value in changes.items() if key in EDITABLE_FIELDS}
    current = get_registration(record_id)
    if current is None:
        return None
    sources = current["field_source"]
    confidence = current["field_confidence"]
    for key in changes:
        sources[key] = "kullanici"
        confidence[key] = 1.0
    assignments = [f"{key} = ?" for key in changes]
    params = [_serialize(value) for value in changes.values()]
    assignments += ["field_source = ?", "field_confidence = ?", "updated_at = ?"]
    params += [json.dumps(sources, ensure_ascii=False), json.dumps(confidence), _now()]
    if confirm:
        assignments.append("confirmed = 1")
    with _connect() as connection:
        connection.execute(f"UPDATE registrations SET {', '.join(assignments)} WHERE id = ?", (*params, record_id))
    return get_registration(record_id)


def _norm(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper().replace("İ", "I"))


def ocr_accuracy_report() -> dict[str, Any]:
    """OCR başarısını ölçer: kullanıcının onayladığı (düzelttiği) kayıtlar doğru cevap kabul edilir.

    Her alan için:
      * okuma oranı  = OCR'nin bir değer bulduğu kayıt / tüm kayıtlar
      * doğruluk     = onaylı kayıtlarda OCR değeri == onaylanan değer
    Bitirme raporundaki "sistem başarımı" tablosu için kullanılabilir.
    """
    with _connect() as connection:
        rows = connection.execute(
            f"SELECT confirmed, ocr_original, ocr_seconds, {', '.join(FIELD_COLUMNS)} FROM registrations"
        ).fetchall()
    all_count = len(rows)
    rows = [r for r in rows if r["ocr_original"]]  # oranlar yalnızca OCR çıktısı saklanmış kayıtlar üzerinden
    total = len(rows)
    confirmed_rows = [r for r in rows if r["confirmed"] and r["ocr_original"]]
    fields = []
    for name in KEY_FIELDS:
        read = sum(1 for r in rows if r["ocr_original"] and json.loads(r["ocr_original"]).get(name))
        checked = correct = 0
        for r in confirmed_rows:
            truth = r[name]
            if truth in (None, ""):
                continue
            checked += 1
            if _norm(json.loads(r["ocr_original"]).get(name)) == _norm(truth):
                correct += 1
        fields.append({
            "field": name,
            "read_rate": round(read / total, 3) if total else None,
            "accuracy": round(correct / checked, 3) if checked else None,
            "checked": checked,
        })
    times = [r["ocr_seconds"] for r in rows if r["ocr_seconds"] is not None]
    checked_total = sum(f["checked"] for f in fields)
    correct_total = sum(round((f["accuracy"] or 0) * f["checked"]) for f in fields)
    return {
        "registrations": all_count,
        "measured": total,
        "confirmed": len(confirmed_rows),
        "overall_accuracy": round(correct_total / checked_total, 3) if checked_total else None,
        "avg_ocr_seconds": round(sum(times) / len(times), 2) if times else None,
        "fields": fields,
    }


def records_with_images() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute("SELECT id, image_path FROM registrations WHERE image_path IS NOT NULL").fetchall()
    return [dict(row) for row in rows]


def set_ocr_measurement(record_id: int, data: RegistrationData, ocr_seconds: float) -> None:
    """Yeniden okuma sonucunu ölçüm için saklar; kullanıcı alanlarına dokunmaz."""
    values = {name: _serialize(getattr(data, name)) for name in FIELD_COLUMNS}
    with _connect() as connection:
        connection.execute("UPDATE registrations SET ocr_original = ?, ocr_seconds = ? WHERE id = ?",
                           (json.dumps(values, ensure_ascii=False), ocr_seconds, record_id))
