"""发布任务的存取和防重。状态变化都在一个事务里完成。"""

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .batch_work import CheckProgress
from .database import Database, add_event, now_text
from .errors import UnknownOutcomeError, UserError
from .paths import folder_key

# 这些状态下再次提交会在妙手产生重复商品
LOCKED_REASONS = {
    "submitting": "正在提交",
    "submitted": "已经提交过，等待妙手处理",
    "processing": "妙手正在发布",
    "published": "已经发布成功",
    "publish_unknown": "上次提交结果不明，请先回查",
}
OPEN_STATUSES = ("submitted", "processing", "publish_unknown")
RELEASE_WAIT = timedelta(minutes=2)
TASK_WITH_ATTEMPT = (
    "SELECT t.*, a.id AS attempt_id, a.started_at AS last_started_at FROM publish_tasks t "
    "LEFT JOIN publish_attempts a ON a.id = "
    "(SELECT MAX(id) FROM publish_attempts WHERE task_id = t.id) "
)
OUTCOME_STATUS = {
    "accepted": "submitted",
    "rejected": "publish_failed",
    "unsent": "publish_failed",
    "unknown": "publish_unknown",
}


@dataclass(frozen=True)
class Target:
    shop_id: str
    shop_name: str
    site: str
    site_name: str


@dataclass(frozen=True)
class Attempt:
    task_id: int
    attempt_id: int


@dataclass
class SourceIndex:
    # 每批只规范化一次旧库路径，避免逐款扫描历史任务。
    products: dict[str, set[int]] = field(default_factory=dict)
    history: dict[str, list[int]] = field(default_factory=dict)


class PublishTaskStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def lock_reason(self, product: dict, target: Target) -> str:
        if product.get("_sourceConflict"):
            return product["_sourceConflict"]
        rows = self._db.query(*_find_sql(product, target))
        return next(
            (LOCKED_REASONS[r["status"]] for r in rows if r["status"] in LOCKED_REASONS), ""
        )

    def source_index(self, target: Target, progress: CheckProgress | None = None) -> SourceIndex:
        index = SourceIndex()
        for row in self._db.query("SELECT id, folder_path FROM products"):
            if progress:
                progress.checkpoint()
            key = folder_key(row["folder_path"])
            index.products.setdefault(key, set()).add(row["id"])
        history = self._db.query(
            "SELECT id, folder_path FROM publish_tasks WHERE product_id IS NULL "
            "AND folder_path <> '' AND shop_id = ? AND site = ?",
            (target.shop_id, target.site),
        )
        for row in history:
            if progress:
                progress.checkpoint()
            key = folder_key(row["folder_path"])
            index.history.setdefault(key, []).append(row["id"])
        return index

    def with_target_box(
        self, product: dict, target: Target, sources: SourceIndex | None = None
    ) -> dict:
        """换成适用于这个目标的采集箱 ID。

        采集箱商品里存着店铺的仓库和运费，为一号店建的那份不能拿去发二号店。
        """
        sources = sources or self.source_index(target)
        key = folder_key(product["folderPath"])
        product = {**product, "_historyIds": sources.history.get(key, [])}
        if sources.products.get(key) != {product["id"]}:
            product["_sourceConflict"] = "同一来源目录对应多款商品或已变更，请先核对"
        rows = self._db.query(*_find_sql(product, target))
        boxes = {row["collect_box_id"] for row in rows if row["collect_box_id"]}
        if len(boxes) > 1:
            product["_sourceConflict"] = "同一目录存在多个采集箱 ID，请先核对"
        elif boxes:
            product["collectBoxId"] = boxes.pop()
        elif product["collectBoxId"] and self._db.query(
            "SELECT 1 FROM publish_tasks WHERE product_id = ? AND collect_box_id = ?",
            (product["id"], product["collectBoxId"]),
        ):
            product["collectBoxId"] = ""
        return product

    def begin(
        self, product: dict, target: Target, route: str, run_id: int, item_id: int
    ) -> Attempt:
        """先落库再联网：程序中途退出，重启后也知道这款可能已经提交。"""
        now = now_text()
        with self._db.transaction() as conn:
            if product.get("_sourceConflict"):
                raise UserError(product["_sourceConflict"])
            rows = conn.execute(*_find_sql(product, target)).fetchall()
            for row in rows:
                if row["status"] in LOCKED_REASONS:
                    raise UserError(LOCKED_REASONS[row["status"]])
                if row["collect_box_id"] and row["collect_box_id"] != product["collectBoxId"]:
                    raise UserError("采集箱 ID 已变化，请先核对")
            snapshot = (product["title"], product["sku"], product["folderPath"])
            if rows:
                task_id = rows[0]["id"]
                conn.execute(
                    "INSERT OR IGNORE INTO retired_publish_receipts "
                    "(remote_task_id, task_id, retired_at) "
                    "SELECT remote_task_id, id, ? FROM publish_tasks "
                    "WHERE id = ? AND remote_task_id <> ''",
                    (now, task_id),
                )
                conn.execute(
                    "UPDATE publish_tasks SET product_id = ?, title = ?, sku = ?, "
                    "folder_path = ?, route = ?, collect_box_id = ?, status = 'submitting', "
                    "message = '', remote_status = '', remote_task_id = '', checked_at = '', "
                    "unmatched_attempt_id = NULL, platform_item_id = '', edit_url = '', "
                    "updated_at = ? WHERE id = ?",
                    (product["id"], *snapshot, route, product["collectBoxId"], now, task_id),
                )
            else:
                task_id = conn.execute(
                    "INSERT INTO publish_tasks (product_id, title, sku, folder_path, shop_id, "
                    "shop_name, site, site_name, route, status, collect_box_id, created_at, "
                    "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'submitting', ?, ?, ?)",
                    (
                        product["id"],
                        *snapshot,
                        target.shop_id,
                        target.shop_name,
                        target.site,
                        target.site_name,
                        route,
                        product["collectBoxId"],
                        now,
                        now,
                    ),
                ).lastrowid
            attempt_id = conn.execute(
                "INSERT INTO publish_attempts (task_id, outcome, started_at) "
                "VALUES (?, 'submitting', ?)",
                (task_id, now),
            ).lastrowid
            # 与尝试同一事务落库。任一步失败都不会发送请求，也不会留下半条尝试。
            claimed = conn.execute(
                "UPDATE publish_batch_items SET run_id = ?, attempt_id = ?, "
                "title = ?, sku = ?, collect_box_id = ? "
                "WHERE id = ? AND product_id = ? AND run_id IS NULL AND EXISTS ("
                "SELECT 1 FROM publish_runs r JOIN publish_run_items m ON m.run_id = r.id "
                "WHERE r.id = ? AND r.state = 'running' AND m.item_id = publish_batch_items.id)",
                (
                    run_id,
                    attempt_id,
                    product["title"],
                    product["sku"],
                    product["collectBoxId"],
                    item_id,
                    product["id"],
                    run_id,
                ),
            )
            if not claimed.rowcount:
                raise UserError("该款已删除或批次状态已变化，未提交")
            set_product_status(conn, product["id"], "submitting")
        return Attempt(task_id, attempt_id)

    def record_created(self, attempt: Attempt, collect_box_id: str) -> None:
        """点击发布前先保存创建回执，状态仍为正在提交。"""
        try:
            with self._db.transaction() as conn:
                row = conn.execute(
                    "UPDATE publish_tasks SET collect_box_id = ?, updated_at = ? "
                    "WHERE id = ? AND status = 'submitting' AND EXISTS ("
                    "SELECT 1 FROM publish_attempts WHERE id = ? AND task_id = publish_tasks.id "
                    "AND outcome = 'submitting') RETURNING product_id",
                    (collect_box_id, now_text(), attempt.task_id, attempt.attempt_id),
                ).fetchone()
                if row is None:
                    raise UnknownOutcomeError(
                        "提交状态已变化，未继续发布，请核对采集箱", collect_box_id
                    )
                _save_receipt(conn, attempt, collect_box_id)
                set_product_status(conn, row["product_id"], "submitting", collect_box_id)
        except sqlite3.Error as exc:
            # 让队列收尾时再尝试保存一次回执，不能继续点发布。
            raise UnknownOutcomeError(
                f"采集箱 {collect_box_id} 的创建回执写入失败，已暂停该款发布，请先核对",
                collect_box_id,
            ) from exc

    def finish(
        self, attempt: Attempt, outcome: str, message: str = "", collect_box_id: str = ""
    ) -> None:
        now = now_text()
        status = OUTCOME_STATUS[outcome]
        with self._db.transaction() as conn:
            saved = conn.execute(
                "UPDATE publish_attempts SET outcome = ?, message = ?, finished_at = ? "
                "WHERE id = ? AND task_id = ? AND outcome = 'submitting'",
                (outcome, message, now, attempt.attempt_id, attempt.task_id),
            )
            if not saved.rowcount:
                # 其他进程已执行中断恢复时，旧回执不能覆盖后续重试。
                return
            conn.execute(
                "UPDATE publish_tasks SET status = ?, message = ?, updated_at = ?, "
                "collect_box_id = CASE WHEN ? <> '' THEN ? ELSE collect_box_id END WHERE id = ?",
                (status, message, now, collect_box_id, collect_box_id, attempt.task_id),
            )
            task = conn.execute(
                "SELECT * FROM publish_tasks WHERE id = ?", (attempt.task_id,)
            ).fetchone()
            _save_receipt(conn, attempt, task["collect_box_id"])
            set_product_status(conn, task["product_id"], status, task["collect_box_id"])
            text = {
                "accepted": "妙手已受理发布",
                "rejected": f"发布被拒绝：{message}",
                "unsent": f"没有发出：{message}",
                "unknown": f"提交结果待核对：{message}",
            }[outcome]
            level = "info" if outcome == "accepted" else "warning"
            where = f"{task['shop_name']} {task['site_name']}"
            add_event(conn, f"{text}（{where}）", task["product_id"], level)

    def recover_interrupted(self) -> int:
        """启动时调用：上次退出时还在提交的，一律当作结果不明。"""
        message = "提交过程中程序退出，不确定妙手是否收到"
        now = now_text()
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT id, product_id FROM publish_tasks WHERE status = 'submitting'"
            ).fetchall()
            for row in rows:
                conn.execute(
                    "UPDATE publish_tasks SET status = 'publish_unknown', message = ?, "
                    "updated_at = ? WHERE id = ?",
                    (message, now, row["id"]),
                )
                set_product_status(conn, row["product_id"], "publish_unknown")
                add_event(conn, message, row["product_id"], "warning")
            conn.execute(
                "UPDATE publish_attempts SET outcome = 'unknown', message = ?, finished_at = ? "
                "WHERE outcome = 'submitting'",
                (message, now),
            )
            conn.execute(
                "UPDATE publish_runs SET state = 'interrupted', finished_at = ?, "
                "note = '上次运行中断，请先核对在途款式' WHERE state = 'running'",
                (now,),
            )
        return len(rows)

    def begin_sync(self) -> datetime | None:
        """先取消旧回查的解锁资格，翻页中断时也不能沿用上次的结果。"""
        marks = ", ".join("?" * len(OPEN_STATUSES))
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE publish_tasks SET unmatched_attempt_id = NULL "
                "WHERE unmatched_attempt_id IS NOT NULL"
            )
            started = conn.execute(
                "SELECT MIN(a.started_at) FROM publish_tasks t "
                "JOIN publish_attempts a ON a.id = "
                "(SELECT MAX(id) FROM publish_attempts WHERE task_id = t.id) "
                f"WHERE t.status IN ({marks})",
                OPEN_STATUSES,
            ).fetchone()[0]
        return datetime.fromisoformat(started) if started else None

    def list(self) -> list[dict]:
        rows = self._db.query(TASK_WITH_ATTEMPT + "ORDER BY t.updated_at DESC, t.id DESC")
        return [_to_task(row) for row in rows]

    def get(self, task_id: int) -> sqlite3.Row:
        rows = self._db.query(TASK_WITH_ATTEMPT + "WHERE t.id = ?", (task_id,))
        if not rows:
            raise UserError("发布任务不存在")
        return rows[0]

    def mark_not_submitted(self, task_id: int) -> None:
        """同一事务内核对最近一次尝试和回查结果，不能覆盖新回执。"""
        with self._db.transaction() as conn:
            task = self.get(task_id)
            if reason := _release_blocker(task):
                raise UserError(reason)
            message = "人工确认没有提交，可以重新发布"
            conn.execute(
                "UPDATE publish_tasks SET status = 'publish_failed', unmatched_attempt_id = NULL, "
                "message = ?, updated_at = ? "
                "WHERE id = ?",
                (message, now_text(), task_id),
            )
            set_product_status(conn, task["product_id"], "publish_failed")
            add_event(conn, message, task["product_id"], "warning")


def _save_receipt(conn: sqlite3.Connection, attempt: Attempt, box: str) -> None:
    if box:
        conn.execute(
            "UPDATE publish_batch_items SET collect_box_id = ? WHERE attempt_id = ?",
            (box, attempt.attempt_id),
        )


def set_product_status(
    conn: sqlite3.Connection, product_id: int | None, status: str, collect_box_id: str = ""
) -> None:
    if product_id is None:
        return
    conn.execute(
        "UPDATE products SET status = ?, updated_at = ?, "
        "collect_box_id = CASE WHEN collect_box_id = '' THEN ? ELSE collect_box_id END "
        "WHERE id = ?",
        (status, now_text(), collect_box_id, product_id),
    )


def _find_sql(product: dict, target: Target) -> tuple[str, tuple]:
    """本商品的任务，加上同一来源目录、商品已删除的历史任务。"""
    ids = product.get("_historyIds", [])
    aliases = " OR id IN (" + ",".join("?" for _ in ids) + ")" if ids else ""
    return (
        "SELECT id, status, collect_box_id FROM publish_tasks WHERE shop_id = ? AND site = ? AND "
        "(product_id = ? OR (product_id IS NULL AND folder_path <> '' "
        f"AND (folder_path = ?{aliases}))) "
        "ORDER BY product_id IS NULL, collect_box_id = '', id DESC",
        (target.shop_id, target.site, product["id"], product["folderPath"], *ids),
    )


def _release_blocker(task: sqlite3.Row) -> str:
    """界面提示和实际解锁共用同一套证据，点击时仍需在事务内重新核对。"""
    if task["status"] != "publish_unknown" or task["route"] == "synced":
        return "只有本机「发布待核对」的任务可以确认"
    if task["remote_task_id"] or task["remote_status"] or task["platform_item_id"]:
        return "妙手已有发布记录，不能解除锁定，请核对原任务"
    if (
        not task["attempt_id"]
        or task["unmatched_attempt_id"] != task["attempt_id"]
        or not task["checked_at"]
    ):
        return "请先同步妙手发布记录，完整回查且没有可疑记录后才能确认"
    try:
        checked = datetime.fromisoformat(task["checked_at"])
        elapsed = checked - datetime.fromisoformat(task["last_started_at"])
    except (TypeError, ValueError):
        return "提交或回查时间异常，请核对发布记录"
    if elapsed < RELEASE_WAIT:
        return "提交后不到 2 分钟就回查，记录可能还没出来。请稍后再同步一次"
    return ""


def _to_task(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "productId": row["product_id"],
        "title": row["title"],
        "sku": row["sku"],
        "shopName": row["shop_name"] or row["shop_id"],
        "siteName": row["site_name"] or row["site"],
        "route": row["route"],
        "status": row["status"],
        "remoteTaskId": row["remote_task_id"],
        "remoteStatus": row["remote_status"],
        "canRelease": not _release_blocker(row),
        "platformItemId": row["platform_item_id"],
        "collectBoxId": row["collect_box_id"],
        "editUrl": row["edit_url"],
        "message": row["message"],
        "checkedAt": row["checked_at"],
        "updatedAt": row["updated_at"],
    }
