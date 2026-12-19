"""商品的导入、查询和编辑。"""

import json
import os
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import date, datetime
from itertools import batched
from pathlib import Path
from tempfile import NamedTemporaryFile
from textwrap import indent

from .batch_work import CheckProgress, ordered_map
from .cover_defaults import choose_new_cover, read_defaults
from .database import Database, add_event, now_text
from .errors import UserError
from .importer import StyleFolder, natural_key, scan
from .material_files import PENDING
from .materials import defer_import, detached_paths, record_version
from .paths import folder_key, input_folder
from .settings import read_setting
from .title_assets import Cover, create_title, inspect_cover
from .titles import normalize, read_title_csv
from .validation import (
    PREPARING_STATUSES,
    STATUS_LABELS,
    find_issues,
    find_live_image_issues,
    preparing_status,
)

SKU_MAX_LENGTH = 64
DETAIL_BATCH_SIZE = 48

# 未启用或仅放详情图时，轮播通用图数量为 0。
_CAROUSEL_COUNT = """
SELECT COUNT(*) FROM shared_images
 WHERE EXISTS (SELECT 1 FROM settings WHERE key = 'shared_images.enabled' AND value = '1')
   AND NOT EXISTS (SELECT 1 FROM settings
                    WHERE key = 'shared_images.placement' AND value = 'detail')
"""

_SELECT = f"""
SELECT p.*,
       (SELECT COUNT(*) FROM product_images i WHERE i.product_id = p.id) AS image_count,
       (SELECT i.id FROM product_images i WHERE i.product_id = p.id
        ORDER BY i.position LIMIT 1) AS cover_image_id,
       (SELECT MAX(v.id) FROM material_versions v WHERE v.product_id = p.id) AS material_revision,
       ({_CAROUSEL_COUNT}) AS carousel_extra
FROM products p
"""

_PREVIEW_KEYS = (
    "id",
    "title",
    "folderName",
    "sku",
    "status",
    "collectBoxId",
    "imageCount",
    "coverImageId",
)


def preview_item(product: dict, issues: list[str] | None = None) -> dict:
    """将已读出的商品详情转为预览行，发布核对可复用同一份详情。"""
    return {
        **{key: product[key] for key in _PREVIEW_KEYS},
        "imagePaths": [image["path"] for image in product["images"]],
        "issues": list(product["issues"] if issues is None else issues),
    }


class ProductService:
    def __init__(self, db: Database) -> None:
        self._db = db

    def import_folder(self, path: str, title_csv: str = "") -> dict:
        csv_path = title_csv.strip().strip('"')
        csv_titles = read_title_csv(Path(csv_path)) if csv_path else {}
        root = input_folder(path)
        result = scan(root, csv_titles)
        created = updated = pending = 0
        with self._db.transaction() as conn:
            defaults = read_defaults(self._db)
            existing = _match_folders(conn, result.folders)
            detached = detached_paths(conn) if existing else set()
            batch_id = conn.execute(
                "INSERT INTO import_batches (source_root, created_count, updated_count, "
                "created_at) VALUES (?, 0, 0, ?)",
                (str(root), now_text()),
            ).lastrowid
            for folder in result.folders:
                row = existing.get(folder.path)
                if row is not None and defer_import(conn, row, folder, detached):
                    pending += 1
                    result.warnings.append(f"{folder.path.name}：{PENDING}")
                    continue
                if row is None and defaults["enabled"]:
                    choose_new_cover(folder, defaults["position"], result.warnings)
                if _save_folder(conn, folder, batch_id, row):
                    created += 1
                else:
                    updated += 1
            conn.execute(
                "UPDATE import_batches SET created_count = ?, updated_count = ? WHERE id = ?",
                (created, updated, batch_id),
            )
            add_event(conn, f"导入 {path}：新增 {created} 款，更新 {updated} 款")
            for warning in result.warnings:
                add_event(conn, warning, level="warning")
        report = {"created": created, "updated": updated, "warnings": result.warnings}
        if pending:
            report["pending"] = pending
        return report

    def search(self, query: str = "", status: str = "") -> list[dict]:
        if status and status != "material_pending" and status not in STATUS_LABELS:
            raise UserError("未知的商品状态")
        clauses, params = [], []
        if query.strip():
            # 用 instr 而不是 LIKE，标题里的 % 和 _ 不会被当成通配符
            text = query.strip().lower()
            labels = dict(STATUS_LABELS)
            if read_setting(self._db, "publish.template"):
                labels["pending_config"] = "待发布"
            material_match = "OR p.material_pending = 1" if text in "素材待核对" else ""
            matched = [status for status, label in labels.items() if text in label]
            marks = ", ".join("?" * len(matched))
            clauses.append(
                "(instr(lower(p.title || ' ' || p.folder_name || ' ' || p.sku), ?) > 0 "
                f"OR p.status IN ({marks}) {material_match})"
            )
            params.extend([text, *matched])
        if status == "material_pending":
            clauses.append("p.material_pending=1")
        elif status:
            clauses.append("p.status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._db.query(f"{_SELECT} {where} ORDER BY p.id DESC", tuple(params))
        return [_to_summary(row) for row in rows]

    def counts(self) -> dict:
        rows = self._db.query("SELECT status, COUNT(*) AS n FROM products GROUP BY status")
        by_status = {row["status"]: row["n"] for row in rows}
        return {
            "total": sum(by_status.values()),
            "reviewPending": self._db.query(
                "SELECT COUNT(*) FROM products WHERE material_pending=1"
            )[0][0],
            "templateReady": bool(read_setting(self._db, "publish.template")),
            "images": self._db.query("SELECT COUNT(*) AS n FROM product_images")[0]["n"],
            "byStatus": {status: by_status.get(status, 0) for status in STATUS_LABELS},
        }

    def get(self, product_id: int) -> dict:
        product = next(self.iter_details([product_id]))
        # 序号独立于手动排序，单款和批量操作都以同一份文件名排序为准。
        ordered = sorted(product["images"], key=lambda image: natural_key(image["fileName"]))
        for position, image in enumerate(ordered, start=1):
            image["sourcePosition"] = position
        return product

    def iter_details(
        self, product_ids: list[int], progress: CheckProgress | None = None
    ) -> Iterator[dict]:
        """每批各读一次商品和图片。按请求编号取回结果，保留顺序和重复项。"""
        for ids in batched(product_ids, DETAIL_BATCH_SIZE):
            if progress is not None:
                progress.checkpoint()
            marks = ",".join("?" * len(ids))
            rows = self._db.query(f"{_SELECT} WHERE p.id IN ({marks})", ids)
            products = {row["id"]: row for row in rows}
            images: dict[int, list[sqlite3.Row]] = defaultdict(list)
            if progress is not None:
                progress.checkpoint()
            for image in self._db.query(
                f"SELECT * FROM product_images WHERE product_id IN ({marks}) "
                "ORDER BY product_id, position",
                ids,
            ):
                images[image["product_id"]].append(image)
            for product_id in ids:
                if progress is not None:
                    progress.checkpoint()
                row = products.get(product_id)
                if row is None:
                    raise UserError("商品不存在，可能已被删除")
                yield {
                    **_to_summary(row),
                    "materialRevision": row["material_revision"],
                    "folderPath": row["folder_path"],
                    "titleSource": row["title_source"],
                    "images": [to_image(image) for image in images[product_id]],
                }

    def update(self, product_id: int, title: str, sku: str) -> dict:
        title, sku = normalize(title), sku.strip()
        if not sku:
            raise UserError("货号不能为空")
        if len(sku) > SKU_MAX_LENGTH:
            raise UserError(f"货号不能超过 {SKU_MAX_LENGTH} 个字符")
        current = self.get(product_id)
        source = current["titleSource"] if title == current["title"] else "manual"
        try:
            with self._db.transaction() as conn:
                conn.execute(
                    "UPDATE products SET title = ?, title_source = ?, sku = ?, updated_at = ? "
                    "WHERE id = ?",
                    (title, source, sku, now_text(), product_id),
                )
                _refresh_status(conn, product_id)
                add_event(conn, "修改标题或货号", product_id)
        except sqlite3.IntegrityError as exc:
            raise UserError(f"货号 {sku} 已被其他商品使用") from exc
        return self.get(product_id)

    def accept_materials(
        self, conn: sqlite3.Connection, key: int, folder: StyleFolder, title: str
    ) -> None:
        conn.execute(
            "UPDATE products SET "
            "title_source=CASE WHEN title<>? THEN 'file' ELSE title_source END, "
            "title=?, material_pending=0, material_csv_title='', updated_at=? WHERE id=?",
            (title, title, now_text(), key),
        )
        _sync_images(conn, key, folder)
        _refresh_status(conn, key)

    def apply_title(self, cover: Cover, title: str) -> None:
        """仅补确认过的空标题。独占创建文件失败时，回滚该款数据库变更。"""
        product_id = cover.product_id
        with self._db.transaction() as conn:
            inspect_cover(self.get(product_id), cover)
            saved = conn.execute(
                "UPDATE products SET title = ?, title_source = 'file', updated_at = ? "
                "WHERE id = ? AND title = ''",
                (title, now_text(), product_id),
            )
            if not saved.rowcount:
                raise UserError("本款已有标题，保留原文")
            _refresh_status(conn, product_id)
            add_event(conn, "审核后补入英文标题并创建 title.txt", product_id)
            # 先写库内事务再创建文件。进程若在最终提交前退出，可由重导文件恢复。
            create_title(cover.folder, title)

    def reorder_images(self, product_id: int, image_ids: list[int]) -> dict:
        product = self.get(product_id)
        if not product["canReorder"]:
            raise UserError("已创建的商品不能再调整图片顺序")
        if sorted(image["id"] for image in product["images"]) != sorted(image_ids):
            raise UserError("图片列表已变化，请刷新后再调整顺序")
        with self._db.transaction() as conn:
            _write_order(conn, image_ids)
        return self.get(product_id)

    def set_covers(
        self, product_ids: list[int], position: int, *, by_filename: bool = False
    ) -> dict:
        """原操作按当前顺序，应用默认主图时按文件名顺序。"""
        if type(position) is not int or position < 1:
            raise UserError("图片序号从 1 开始")
        if (
            not isinstance(product_ids, list)
            or not product_ids
            or any(type(i) is not int or not 0 < i < 2**63 for i in product_ids)
            or len(set(product_ids)) != len(product_ids)
        ):
            raise UserError("请选择有效且不重复的商品")
        skipped = []
        with self._db.transaction() as conn:
            if by_filename:
                rule = read_defaults(self._db)
                if not rule["enabled"] or position != rule["position"]:
                    raise UserError("默认主图设置已变化，请重新确认")
            for product_id in product_ids:
                product = self.get(product_id)
                image_ids = [image["id"] for image in product["images"]]
                if not product["canReorder"] or len(image_ids) < position:
                    skipped.append(product["folderName"])
                    continue
                index = position - 1
                if by_filename:
                    index = next(
                        i
                        for i, image in enumerate(product["images"])
                        if image["sourcePosition"] == position
                    )
                if index:
                    image_ids.insert(0, image_ids.pop(index))
                    _write_order(conn, image_ids)
            updated = len(product_ids) - len(skipped)
            order = "文件名" if by_filename else "当前"
            add_event(
                conn,
                f"按{order}顺序把第 {position} 张设为首图：{updated} 款，跳过 {len(skipped)} 款",
            )
        return {"updated": updated, "skipped": skipped}

    def delete(self, product_ids: list[int]) -> dict:
        with self._db.transaction() as conn:
            deleted = sum(
                conn.execute("DELETE FROM products WHERE id = ?", (product_id,)).rowcount
                for product_id in product_ids
            )
            add_event(conn, f"删除 {deleted} 款商品记录，源文件未改动")
        return {"deleted": deleted}

    def validate(
        self,
        product_ids: list[int],
        shared_issues: list[str] | None = None,
        *,
        for_publish: bool = False,
        progress: CheckProgress | None = None,
    ) -> list[dict]:
        """发布时需先按店铺确定是否复用采集箱，只有直发款才重读本地图片。"""
        return list(self._preview_rows(product_ids, shared_issues, for_publish, progress))

    def _preview_rows(
        self,
        product_ids: list[int],
        shared_issues: list[str] | None,
        for_publish: bool,
        progress: CheckProgress | None,
    ) -> Iterator[dict]:
        def check(product: dict) -> dict:
            issues = list(product["issues"])
            if not for_publish and not product["collectBoxId"]:
                issues.extend(find_live_image_issues(product["images"], "图片", progress))
                issues.extend(shared_issues or [])
            return preview_item(product, issues)

        products = self.iter_details(product_ids, progress)
        rows = map(check, products) if for_publish else ordered_map(check, products, progress)
        for item in rows:
            if progress is not None:
                progress.advance(bool(item["issues"]))
            yield item

    def export_preview(
        self,
        product_ids: list[int],
        path: str = "",
        shared_issues: list[str] | None = None,
        progress: CheckProgress | None = None,
        before_write: Callable[[], None] | None = None,
    ) -> dict:
        """逐款写入同目录的临时文件，全部通过取消检查后才替换目标。"""
        target = Path(path) if path else self._default_export_path()
        if progress is not None:
            progress.checkpoint()
        extra = self._db.query(_CAROUSEL_COUNT)[0][0]
        rows = self._preview_rows(product_ids, shared_issues, False, progress)
        temporary: Path | None = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with (
                closing(rows),
                NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=target.parent, delete=False
                ) as stream,
            ):
                temporary = Path(stream.name)
                stream.write(f'{{\n  "exportedAt": "{now_text()}",\n')
                stream.write(f'  "sharedImagesInCarousel": {extra},\n  "products": [')
                for index, item in enumerate(rows):
                    stream.write(",\n" if index else "\n")
                    stream.write(indent(json.dumps(item, ensure_ascii=False, indent=2), "    "))
                stream.write("\n  ]\n}")
            if progress is not None:
                progress.checkpoint()
            if before_write is not None:
                before_write()
            os.replace(temporary, target)
            temporary = None
        except OSError as exc:
            raise UserError("预览文件写入失败，请换一个保存位置") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return {"path": str(target)}

    def _default_export_path(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return self._db.data_dir / "exports" / f"preview-{stamp}.json"

    def refresh_preparing(self, conn: sqlite3.Connection) -> None:
        """通用图变化会影响轮播张数，准备阶段的商品要重新判断状态。"""
        marks = ", ".join("?" * len(PREPARING_STATUSES))
        rows = conn.execute(
            f"SELECT id FROM products WHERE status IN ({marks})", PREPARING_STATUSES
        ).fetchall()
        for row in rows:
            _refresh_status(conn, row["id"])

    def open_folder(self, product_id: int) -> None:
        folder = Path(self.get(product_id)["folderPath"])
        if not folder.is_dir():
            raise UserError("源文件夹已被移动或删除")
        os.startfile(folder)

    def image_path(self, image_id: int) -> Path:
        rows = self._db.query("SELECT path FROM product_images WHERE id = ?", (image_id,))
        if not rows:
            raise UserError("图片不存在")
        return Path(rows[0]["path"])


def _match_folders(conn: sqlite3.Connection, folders: list[StyleFolder]) -> dict[Path, sqlite3.Row]:
    """旧库可能用不同路径记录同一目录，不能随意覆盖其中一款的货号和发布记录。"""
    incoming = {folder_key(folder.path): folder.path for folder in folders}
    existing: dict[Path, sqlite3.Row] = {}
    for row in conn.execute(
        "SELECT p.*, EXISTS(SELECT 1 FROM publish_tasks WHERE product_id=p.id) AS has_task "
        "FROM products p"
    ):
        path = incoming.get(folder_key(row["folder_path"]))
        if path is None:
            continue
        if path in existing:
            raise UserError(f"本地有多款商品指向同一目录，请先核对重复记录：{path}")
        existing[path] = row
    return existing


def _save_folder(
    conn: sqlite3.Connection, folder: StyleFolder, batch_id: int, row: sqlite3.Row | None
) -> bool:
    """返回 True 表示新建，False 表示更新已有商品。"""
    now = now_text()
    if row is None:
        source = "file" if folder.title else "none"
        identity = (str(folder.path), folder.path.name, folder.title, source, _next_sku(conn))
        product_id = conn.execute(
            "INSERT INTO products (folder_path, folder_name, title, title_source, sku, "
            "status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'needs_fix', ?, ?)",
            (*identity, now, now),
        ).lastrowid
    else:
        product_id = row["id"]
        if folder.title and row["title_source"] != "manual":
            conn.execute(
                "UPDATE products SET title = ?, title_source = 'file', updated_at = ? WHERE id = ?",
                (folder.title, now, product_id),
            )
    conn.execute(
        "UPDATE products SET import_batch_id = ?, folder_path = ?, folder_name = ? WHERE id = ?",
        (batch_id, str(folder.path), folder.path.name, product_id),
    )
    _sync_images(conn, product_id, folder)
    if row is None:
        record_version(conn, product_id, folder.path, f"导入 {len(folder.images)} 张图片")
    _refresh_status(conn, product_id)
    return row is None


def _next_sku(conn: sqlite3.Connection) -> str:
    day = date.today().strftime("%y%m%d")
    while True:
        value = conn.execute(
            "INSERT INTO sku_sequences (day, last_value) VALUES (?, 1) "
            "ON CONFLICT(day) DO UPDATE SET last_value = last_value + 1 RETURNING last_value",
            (day,),
        ).fetchone()["last_value"]
        sku = f"{day}-{value:03d}"
        # 用户可能手工填过同样的货号，撞上就取下一个
        if not conn.execute("SELECT 1 FROM products WHERE sku = ?", (sku,)).fetchone():
            return sku


def _sync_images(conn: sqlite3.Connection, product_id: int, folder: StyleFolder) -> None:
    """保留用户排好的顺序，新图接在后面，磁盘上没有的移除。"""
    now = now_text()
    # 每款只读一层目录，按文件名匹配可在纠正旧路径时保留原图 ID 和排序。
    existing = {
        row["file_name"].lower(): row["id"]
        for row in conn.execute(
            "SELECT id, file_name FROM product_images WHERE product_id = ? ORDER BY position",
            (product_id,),
        )
    }
    on_disk = {image.path.name.lower() for image in folder.images}
    for path, image_id in existing.items():
        if path not in on_disk:
            conn.execute("DELETE FROM product_images WHERE id = ?", (image_id,))
    order = [image_id for path, image_id in existing.items() if path in on_disk]
    for image in folder.images:
        size = (image.width, image.height, image.size_bytes, image.digest)
        image_id = existing.get(image.path.name.lower())
        if image_id is not None:
            conn.execute(
                "UPDATE product_images SET path = ?, file_name = ?, width = ?, height = ?, "
                "size_bytes = ?, content_digest = ?, updated_at = ? WHERE id = ?",
                (str(image.path), image.path.name, *size, now, image_id),
            )
            continue
        cursor = conn.execute(
            "INSERT INTO product_images (product_id, path, file_name, position, width, height, "
            "size_bytes, content_digest, created_at, updated_at) "
            "VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?)",
            (product_id, str(image.path), image.path.name, *size, now, now),
        )
        order.append(cursor.lastrowid)
    _write_order(conn, order)


def _write_order(conn: sqlite3.Connection, image_ids: list[int]) -> None:
    conn.executemany(
        "UPDATE product_images SET position = ?, updated_at = ? WHERE id = ?",
        [(index, now_text(), image_id) for index, image_id in enumerate(image_ids)],
    )


def _refresh_status(conn: sqlite3.Connection, product_id: int) -> None:
    row = conn.execute(f"{_SELECT} WHERE p.id = ?", (product_id,)).fetchone()
    if row["status"] not in PREPARING_STATUSES:
        return
    status = preparing_status(_issues_of(row))
    conn.execute("UPDATE products SET status = ? WHERE id = ?", (status, product_id))


def _issues_of(row: sqlite3.Row) -> list[str]:
    issues = find_issues(row["title"], row["sku"], row["image_count"], row["carousel_extra"])
    return [PENDING, *issues] if row["material_pending"] else issues


def _to_summary(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "folderName": row["folder_name"],
        "sku": row["sku"],
        "status": row["status"],
        "collectBoxId": row["collect_box_id"],
        "imageCount": row["image_count"],
        "coverImageId": row["cover_image_id"],
        "reviewPending": bool(row["material_pending"]),
        "canReorder": not row["material_pending"]
        and not row["collect_box_id"]
        and row["status"] in PREPARING_STATUSES,
        "issues": _issues_of(row),
        "updatedAt": row["updated_at"],
    }


def to_image(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "path": row["path"],
        "fileName": row["file_name"],
        "width": row["width"],
        "height": row["height"],
        "sizeBytes": row["size_bytes"],
        "digest": row["content_digest"] if "content_digest" in row.keys() else "",
    }
