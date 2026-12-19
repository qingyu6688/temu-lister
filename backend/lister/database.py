"""SQLite 连接、事务和迁移。"""

import os
import sqlite3
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

DB_FILE_NAME = "lister.sqlite3"
SOURCE_ROOT = Path(__file__).resolve().parents[2]


def default_data_dir() -> Path:
    custom = os.environ.get("LISTER_DATA_DIR")
    if custom:
        return Path(custom)
    return Path(os.environ["LOCALAPPDATA"]) / "TemuLister" / "data"


def migrations_dir() -> Path:
    # 打包后迁移文件跟着可执行文件走，开发时直接读仓库里的
    bundle_root = getattr(sys, "_MEIPASS", None)
    return Path(bundle_root) / "migrations" if bundle_root else SOURCE_ROOT / "migrations"


def now_text() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = data_dir
        # 请求在线程池里处理，用一把锁串行化数据库访问
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(data_dir / DB_FILE_NAME, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.isolation_level = None
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _migrate(self) -> None:
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        applied = {row["version"] for row in self.query("SELECT version FROM schema_migrations")}
        for file in sorted(migrations_dir().glob("*.sql")):
            if file.stem in applied:
                continue
            script = file.read_text(encoding="utf-8")
            # 迁移和登记放进同一个事务，中途失败不会留下半张表
            try:
                record = f"INSERT INTO schema_migrations VALUES ('{file.stem}', '{now_text()}');"
                self._conn.executescript(f"BEGIN;\n{script}\n{record}\nCOMMIT;")
            except sqlite3.Error:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise


def add_event(
    conn: sqlite3.Connection, message: str, product_id: int | None = None, level: str = "info"
) -> None:
    conn.execute(
        "INSERT INTO events (product_id, level, message, created_at) VALUES (?, ?, ?, ?)",
        (product_id, level, message, now_text()),
    )
