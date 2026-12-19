"""发布任务的存取和防重。状态变化都在一个事务里完成。"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from .database import Database, add_event, now_text
from .errors import UnknownOutcomeError, UserError

# 这些状态下再次提交会在妙手产生重复商品
LOCKED_REASONS = {
    "submitting": "正在提交",
    "submitted": "已经提交过，等待妙手处理",
    "processing": "妙手正在发布",
    "published": "已经发布成功",
    "publish_unknown": "上次提交结果不明，请先回查",
}
OPEN_STATUSES = ("submitted", "processing", "publish_unknown")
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


class PublishTaskStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def lock_reason(self, product: dict, target: Target) -> str:
        rows = self._db.query(*_find_sql(product, target))
        return next(
            (LOCKED_REASONS[r["status"]] for r in rows if r["status"] in LOCKED_REASONS), ""
        )

    def with_target_box(self, product: dict, target: Target) -> dict:
        """换成适用于这个目标的采集箱 ID。

        采集箱商品里存着店铺的仓库和运费，为一号店建的那份不能拿去发二号店。
        """
        rows = self._db.query(
            "SELECT shop_id, site, collect_box_id FROM publish_tasks "
            "WHERE product_id = ? AND collect_box_id <> '' ORDER BY id DESC",
            (product["id"],),
        )
        for row in rows:
            if (row["shop_id"], row["site"]) == (target.shop_id, target.site):
                return {**product, "collectBoxId": row["collect_box_id"]}
        used_elsewhere = {row["collect_box_id"] for row in rows}
        if product["collectBoxId"] in used_elsewhere:
            return {**product, "collectBoxId": ""}
        return product

    def begin(self, product: dict, target: Target, route: str) -> Attempt:
        """先落库再联网：程序中途退出，重启后也知道这款可能已经提交。"""
        now = now_text()
        with self._db.transaction() as conn:
            rows = conn.execute(*_find_sql(product, target)).fetchall()
            for row in rows:
                if row["status"] in LOCKED_REASONS:
                    raise UserError(LOCKED_REASONS[row["status"]])
            snapshot = (product["title"], product["sku"], product["folderPath"])
            if rows:
                task_id = rows[0]["id"]
                conn.execute(
                    "UPDATE publish_tasks SET product_id = ?, title = ?, sku = ?, "
                    "folder_path = ?, route = ?, collect_box_id = ?, status = 'submitting', "
                    "message = '', remote_status = '', remote_task_id = '', checked_at = '', "
                    "updated_at = ? "
                    "WHERE id = ?",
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
        return len(rows)

    def oldest_open_attempt(self) -> datetime | None:
        """还没有最终结果的任务里，最早的提交时间。"""
        marks = ", ".join("?" * len(OPEN_STATUSES))
        rows = self._db.query(
            "SELECT MIN(a.started_at) AS started FROM publish_attempts a "
            f"JOIN publish_tasks t ON t.id = a.task_id WHERE t.status IN ({marks})",
            OPEN_STATUSES,
        )
        started = rows[0]["started"]
        return datetime.fromisoformat(started) if started else None

    def list(self) -> list[dict]:
        rows = self._db.query("SELECT * FROM publish_tasks ORDER BY updated_at DESC, id DESC")
        return [_to_task(row) for row in rows]

    def get(self, task_id: int) -> sqlite3.Row:
        rows = self._db.query(
            "SELECT t.*, (SELECT MAX(started_at) FROM publish_attempts a WHERE a.task_id = t.id) "
            "AS last_started_at FROM publish_tasks t WHERE t.id = ?",
            (task_id,),
        )
        if not rows:
            raise UserError("发布任务不存在")
        return rows[0]

    def mark_not_submitted(self, task_id: int) -> None:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT product_id FROM publish_tasks WHERE id = ?", (task_id,)
            ).fetchone()
            message = "人工确认没有提交，可以重新发布"
            conn.execute(
                "UPDATE publish_tasks SET status = 'publish_failed', message = ?, updated_at = ? "
                "WHERE id = ?",
                (message, now_text(), task_id),
            )
            set_product_status(conn, row["product_id"], "publish_failed")
            add_event(conn, message, row["product_id"], "warning")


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
    return (
        "SELECT id, status FROM publish_tasks WHERE shop_id = ? AND site = ? AND "
        "(product_id = ? OR (product_id IS NULL AND folder_path <> '' AND folder_path = ?)) "
        "ORDER BY product_id IS NULL, id DESC",
        (target.shop_id, target.site, product["id"], product["folderPath"]),
    )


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
        "remoteStatus": row["remote_status"],
        "platformItemId": row["platform_item_id"],
        "collectBoxId": row["collect_box_id"],
        "editUrl": row["edit_url"],
        "message": row["message"],
        "checkedAt": row["checked_at"],
        "updatedAt": row["updated_at"],
    }
