"""发布批次保留整批范围与每轮确认清单。续跑永远只取尚无尝试的款式。"""

import hashlib
import sqlite3
from dataclasses import dataclass

from .database import Database, add_event, now_text
from .errors import UserError
from .publish_tasks import Target

CHANGED = "批次的未开始款已变化，请刷新批次并重新核对"
SUMMARY = """
SELECT b.*, r.state, r.number AS rounds, r.id AS latest,
       COALESCE(NULLIF(r.finished_at, ''), r.created_at) AS updated_at,
       COUNT(*) AS total, SUM(i.run_id IS NULL) AS pending,
       SUM(i.run_id IS NULL AND i.reason = '' AND r.state <> 'running') AS resumable
FROM publish_batches b JOIN publish_runs r ON r.batch_id = b.id
JOIN publish_batch_progress i ON i.batch_id = b.id
WHERE r.id = (SELECT MAX(id) FROM publish_runs WHERE batch_id = b.id)
"""
ITEMS = """
SELECT i.*, r.number, a.outcome, a.message,
       COALESCE(NULLIF(a.finished_at, ''), a.started_at, NULLIF(r.finished_at, ''),
                r.created_at, b.created_at) AS updated_at
FROM publish_batch_progress i JOIN publish_batches b ON b.id = i.batch_id
LEFT JOIN publish_runs r ON r.id = i.run_id
LEFT JOIN publish_attempts a ON a.id = i.attempt_id
WHERE i.batch_id = ? ORDER BY i.id
"""
RUNS = """
SELECT r.*, COUNT(*) AS total, SUM(i.run_id IS r.id AND i.attempt_id IS NOT NULL) AS started
FROM publish_runs r JOIN publish_run_items m ON m.run_id = r.id
JOIN publish_batch_items i ON i.id = m.item_id
WHERE r.batch_id = ? GROUP BY r.id ORDER BY r.number
"""


def batch_id(value: object) -> int:
    if type(value) is not int or not 0 < value < 2**63:
        raise UserError("发布批次编号无效，请刷新批次")
    return value


def resume_id(params: dict) -> int | None:
    return batch_id(params["resumeBatchId"]) if "resumeBatchId" in params else None


def _summary(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "shopId": row["shop_id"],
        "shopName": row["shop_name"],
        "site": row["site"],
        "siteName": row["site_name"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "state": row["state"],
        "total": row["total"],
        "pending": row["pending"],
        "resumable": row["resumable"],
        "rounds": row["rounds"],
    }


def _item(row: sqlite3.Row, running: bool) -> dict:
    pending = row["run_id"] is None
    reason = row["reason"]
    if pending and running and not reason:
        reason = "当前批次仍在运行"
    return {
        "productId": row["product_id"],
        "folderName": row["folder_name"],
        "title": row["title"],
        "sku": row["sku"],
        "round": row["number"],
        "outcome": row["outcome"] or ("pending" if pending else "skipped"),
        "collectBoxId": row["collect_box_id"],
        "message": row["message"] or row["skip_reason"],
        "resumable": pending and not reason,
        "reason": reason,
        "updatedAt": row["updated_at"],
    }


def _run(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "number": row["number"],
        "state": row["state"],
        "createdAt": row["created_at"],
        "finishedAt": row["finished_at"],
        "total": row["total"],
        "started": row["started"],
        "note": row["note"],
    }


@dataclass(frozen=True)
class Run:
    batch_id: int
    id: int
    item_ids: tuple[int, ...]


@dataclass(frozen=True)
class Resume:
    batch_id: int
    rounds: int
    ids: list[int]

    def bind(self, token: str) -> str:
        # 即使上一轮在第一款开始前停止，旧确认页也不能再次使用。
        context = f"resume:{self.batch_id}:{self.rounds}:{self.ids}:{token}"
        return hashlib.sha256(context.encode("utf-8")).hexdigest()


class PublishBatches:
    def __init__(self, db: Database) -> None:
        self._db = db

    def summaries(self) -> list[dict]:
        return [
            _summary(r) for r in self._db.query(SUMMARY + " GROUP BY b.id ORDER BY latest DESC")
        ]

    def detail(self, key: int) -> dict:
        args = (batch_id(key),)
        # 同一快照返回进度、各轮和明细，防止队列刚好在两次查询之间推进。
        with self._db.transaction() as conn:
            row = conn.execute(SUMMARY + " AND b.id = ? GROUP BY b.id", args).fetchone()
            if row is None:
                raise UserError("发布批次不存在，请刷新批次")
            return {
                **_summary(row),
                "runs": [_run(r) for r in conn.execute(RUNS, args)],
                "items": [_item(r, row["state"] == "running") for r in conn.execute(ITEMS, args)],
            }

    def remaining(self, key: int, target: Target) -> Resume:
        batch = self.detail(key)
        if (batch["shopId"], batch["site"]) != (target.shop_id, target.site):
            raise UserError("请先将发布模板切回原批次的店铺和站点，再核对未开始款")
        if batch["state"] == "running":
            raise UserError("当前批次仍在运行，请稍后刷新")
        ids = [item["productId"] for item in batch["items"] if item["resumable"]]
        if not ids:
            raise UserError("本批次没有可继续的未开始款，请刷新批次")
        return Resume(key, batch["rounds"], ids)

    def start(self, products: list[dict], target: Target, resume: Resume | None) -> Run:
        now = now_text()
        with self._db.transaction() as conn:
            if resume:
                key, number = resume.batch_id, resume.rounds + 1
                rows = conn.execute(
                    "SELECT product_id, id FROM publish_batch_progress "
                    "WHERE batch_id = ? AND run_id IS NULL AND reason = '' ORDER BY id",
                    (key,),
                )
                available = dict(rows)
                if list(available) != resume.ids:
                    raise UserError(CHANGED)
                items = tuple(available[p["id"]] for p in products)
            else:
                key, number, items = _new_batch(conn, products, target, now)
            run_id = conn.execute(
                "INSERT INTO publish_runs (batch_id, number, state, created_at) "
                "VALUES (?, ?, 'running', ?)",
                (key, number, now),
            ).lastrowid
            conn.executemany(
                "INSERT INTO publish_run_items (run_id, item_id, position) VALUES (?, ?, ?)",
                ((run_id, item, index) for index, item in enumerate(items)),
            )
            where = f"{target.shop_name} {target.site_name}"
            add_event(conn, f"确认发布 {len(products)} 款到 {where}（批次 #{key} 第 {number} 轮）")
            return Run(key, run_id, items)

    def skip(self, run: Run, index: int, message: str) -> None:
        with self._db.transaction() as conn:
            skipped = conn.execute(
                "UPDATE publish_batch_items SET run_id = ?, skip_reason = ? "
                "WHERE id = ? AND run_id IS NULL AND EXISTS ("
                "SELECT 1 FROM publish_runs r JOIN publish_run_items m ON m.run_id = r.id "
                "WHERE r.id = ? AND r.state = 'running' AND m.item_id = publish_batch_items.id)",
                (run.id, message, run.item_ids[index], run.id),
            )
            if not skipped.rowcount:
                raise UserError("该轮已结束，未继续处理剩余款式")

    def finish(self, run: Run, note: str, completed: bool) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE publish_runs SET state = ?, finished_at = ?, note = ? "
                "WHERE id = ? AND state = 'running'",
                ("completed" if completed else "stopped", now_text(), note, run.id),
            )


def _new_batch(
    conn: sqlite3.Connection, products: list[dict], target: Target, now: str
) -> tuple[int, int, tuple[int, ...]]:
    key = conn.execute(
        "INSERT INTO publish_batches (shop_id, shop_name, site, site_name, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (target.shop_id, target.shop_name, target.site, target.site_name, now),
    ).lastrowid
    conn.executemany(
        "INSERT INTO publish_batch_items "
        "(batch_id, product_id, folder_name, title, sku, collect_box_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            (key, p["id"], p["folderName"], p["title"], p["sku"], p["collectBoxId"])
            for p in products
        ),
    )
    rows = conn.execute("SELECT id FROM publish_batch_items WHERE batch_id = ? ORDER BY id", (key,))
    return key, 1, tuple(row[0] for row in rows)
