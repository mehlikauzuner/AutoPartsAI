"""Dış sitelerden alınan sonuçlar için küçük SQLite önbelleği.

Aynı sorgu için siteye tekrar tekrar gidilmez (hem hız hem sitelere saygı için).
Varsayılan dosya: data/autoparts_cache.sqlite3 (AUTOPARTS_CACHE_DB ile değiştirilebilir).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _path() -> Path:
    return Path(os.getenv("AUTOPARTS_CACHE_DB", str(PROJECT_ROOT / "data" / "autoparts_cache.sqlite3")))


def _connect() -> sqlite3.Connection:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute(
        """CREATE TABLE IF NOT EXISTS source_cache (
               provider TEXT NOT NULL,
               key_hash TEXT NOT NULL,
               result_json TEXT NOT NULL,
               expires_at TEXT NOT NULL,
               PRIMARY KEY (provider, key_hash)
           )"""
    )
    return connection


def _hash(key: str) -> str:
    return hashlib.sha256(key.casefold().encode("utf-8")).hexdigest()


def cache_get(provider: str, key: str) -> Any | None:
    try:
        with _connect() as connection:
            row = connection.execute(
                "SELECT result_json, expires_at FROM source_cache WHERE provider = ? AND key_hash = ?",
                (provider, _hash(key)),
            ).fetchone()
    except sqlite3.Error:
        return None
    if not row or datetime.fromisoformat(row[1]) < datetime.now(timezone.utc):
        return None
    return json.loads(row[0])


def cache_set(provider: str, key: str, value: Any, ttl_days: float) -> None:
    expires = datetime.now(timezone.utc) + timedelta(days=ttl_days)
    try:
        with _connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO source_cache VALUES (?, ?, ?, ?)",
                (provider, _hash(key), json.dumps(value, ensure_ascii=False), expires.isoformat()),
            )
    except sqlite3.Error:
        pass
