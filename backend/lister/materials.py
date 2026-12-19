"""素材核对只维护本机商品版本，发布任务及其防重依据保持不变。"""

import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .database import Database, add_event, now_text
from .errors import UserError
from .images import ImageInfo
from .importer import StyleFolder
from .material_files import (
    CHANGED,
    describe_changes,
    differences,
    inspect_files,
    verified_thumbnail,
)
from .paths import folder_key
from .validation import PREPARING_STATUSES

if TYPE_CHECKING:
    from .products import ProductService

HISTORY_LIMIT = 20


def record_version(conn: sqlite3.Connection, product_id: int, folder: Path, summary: str) -> int:
    key = folder_key(folder)
    return conn.execute(
        "INSERT INTO material_versions(folder_key,product_id,version,summary,created_at) "
        "SELECT ?, ?, COALESCE(MAX(version),0)+1, ?, ? FROM material_versions "
        "WHERE folder_key=? RETURNING version",
        (key, product_id, summary, now_text(), key),
    ).fetchone()[0]


def _previous(conn: sqlite3.Connection, key: int) -> list[ImageInfo]:
    rows = conn.execute("SELECT * FROM product_images WHERE product_id=? ORDER BY position", (key,))
    return [
        ImageInfo(Path(r["path"]), r["width"], r["height"], r["size_bytes"], r["content_digest"])
        for r in rows
    ]


def _protected(row: sqlite3.Row, history: set[str]) -> bool:
    return bool(
        row["collect_box_id"]
        or row["status"] not in PREPARING_STATUSES
        or row["has_task"]
        or folder_key(row["folder_path"]) in history
    )


def detached_paths(conn: sqlite3.Connection) -> set[str]:
    return {
        folder_key(row[0])
        for row in conn.execute(
            "SELECT DISTINCT folder_path FROM publish_tasks "
            "WHERE product_id IS NULL AND folder_path <> ''"
        )
    }


def _title(row: sqlite3.Row, candidate: str) -> str:
    return row["title"] if row["title_source"] == "manual" else candidate or row["title"]


def defer_import(
    conn: sqlite3.Connection, row: sqlite3.Row, folder: StyleFolder, detached: set[str]
) -> bool:
    """保留普通草稿重导时的增删和排序，同名换图与有历史的款式转人工核对。"""
    previous = _previous(conn, row["id"])
    images = differences(previous, folder.images)
    title_changed = row["title"] != _title(row, folder.title)
    legacy = any(not image.digest for image in previous)
    summary = describe_changes(images, title_changed, legacy)
    if (
        row["material_pending"]
        or folder.incomplete
        or legacy
        or any(item["kind"] == "replaced" for item in images)
        or (summary and _protected(row, detached))
    ):
        conn.execute(
            "UPDATE products SET material_pending=1, material_csv_title=? WHERE id=?",
            (folder.csv_title, row["id"]),
        )
        return True
    if summary:
        record_version(conn, row["id"], folder.path, "重新导入，" + summary)
    return False


@dataclass
class Review:
    folder: StyleFolder
    summary: str
    result: dict


def _id(params: dict) -> int:
    product_id = params.get("id")
    if type(product_id) is not int or not 0 < product_id < 2**63:
        raise UserError("请选择有效的商品")
    return product_id


def _token(
    row: sqlite3.Row, previous: list[ImageInfo], folder: StyleFolder, history: list[dict]
) -> str:
    # 即使大小和时间戳不变也复核原始字节摘要；手工排序和商品字段同样属于确认内容。
    content = (dict(row), [asdict(image) for image in previous], asdict(folder), history)
    data = json.dumps(content, ensure_ascii=False, default=str, sort_keys=True)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


class MaterialService:
    def __init__(self, db: Database, products: "ProductService") -> None:
        self._db = db
        self._products = products

    def inspect(self, params: dict) -> dict:
        return self._review(_id(params)).result

    def _review(self, key: int) -> Review:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT p.*, EXISTS(SELECT 1 FROM publish_tasks WHERE product_id=p.id) AS has_task "
                "FROM products p WHERE id=?",
                (key,),
            ).fetchone()
            if row is None:
                raise UserError("商品不存在，可能已被删除")
            path = Path(row["folder_path"])
            previous = _previous(conn, key)
            protected = _protected(row, detached_paths(conn))
            history = [
                dict(item)
                for item in conn.execute(
                    "SELECT version, created_at AS createdAt, summary FROM material_versions "
                    "WHERE folder_key=? ORDER BY version DESC LIMIT ?",
                    (folder_key(path), HISTORY_LIMIT),
                )
            ]
        folder, issues = inspect_files(path)
        images = differences(previous, folder.images)
        legacy = not previous or any(not img.digest for img in previous)
        title = _title(row, folder.title or row["material_csv_title"])
        summary = describe_changes(images, title != row["title"], legacy)
        changed = bool(summary or row["material_pending"])
        return Review(
            folder,
            summary or "复核后与本地记录一致",
            {
                "id": key,
                "folderName": row["folder_name"],
                "sku": row["sku"],
                "title": row["title"],
                "nextTitle": title,
                "fileTitle": folder.title,
                "manualTitle": row["title_source"] == "manual",
                "protected": protected,
                "legacy": legacy,
                "changed": changed,
                "canAccept": changed and not issues,
                "issues": issues,
                "images": images,
                "history": history,
                "token": _token(row, previous, folder, history),
            },
        )

    def _confirmed(self, params: dict) -> Review:
        key = _id(params)
        token = params.get("token")
        if not isinstance(token, str) or not token:
            raise UserError("请先核对素材")
        review = self._review(key)
        if review.result["token"] != token:
            raise UserError(CHANGED)
        return review

    def thumbnail(self, params: dict) -> str:
        review = self._confirmed(params)
        for image in review.folder.images:
            if image.path.name == params.get("name"):
                return verified_thumbnail(image)
        raise UserError("该图片不在本次核对范围内")

    def accept(self, params: dict) -> dict:
        review = self._confirmed(params)
        result = review.result
        if not result["canAccept"]:
            raise UserError("请先处理素材异常或检查是否还有待核对的变化")
        key = result["id"]
        with self._db.transaction() as conn:
            self._products.accept_materials(conn, key, review.folder, result["nextTitle"])
            version = record_version(conn, key, review.folder.path, review.summary)
            add_event(conn, f"已核对本地素材第 {version} 版，{review.summary}", key)
        return {"version": version}
