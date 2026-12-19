"""键值设置的读写。"""

import sqlite3

from .database import Database, now_text


def read_setting(db: Database, key: str, default: str = "") -> str:
    rows = db.query("SELECT value FROM settings WHERE key = ?", (key,))
    return rows[0]["value"] if rows else default


def write_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, value, now_text()),
    )
