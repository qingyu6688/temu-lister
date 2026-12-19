"""将妙手发布记录与本地提交关联。先判断所有候选，再写结果，避免第一条同名记录抢占任务。"""

import sqlite3
from collections import defaultdict
from datetime import datetime

from .database import Database, add_event, now_text
from .miaoshou import PLATFORM_SITE
from .publish_tasks import OPEN_STATUSES, TASK_WITH_ATTEMPT, set_product_status

REMOTE_STATUS = {
    "processing": "processing",
    "success": "published",
    "fail": "publish_failed",
    "cancel": "publish_failed",
}


def merge_records(
    db: Database,
    records: list[dict],
    complete: bool,
    site_codes: dict[str, str],
    *,
    checked_at: str | None = None,
) -> dict:
    """按回查发起时间核定等待期，避免把翻页耗时算进等待期。"""
    codes = {_site_name(name): code for name, code in site_codes.items()}
    now = now_text()
    checked_at = checked_at or now
    unique = {_text(row, "moveCollectTaskDetailId"): row for row in records}
    if "" in unique or any(not _text(row, "shopId") for row in records):
        complete = False
    with db.transaction() as conn:
        matcher = _Matcher(conn, codes, complete)
        for record in unique.values():
            matcher.consider(record)
        updated, added = matcher.apply(conn, now)
        _mark_checked(conn, matcher, checked_at)
        note = "" if complete else "，只读取了部分有效记录"
        add_event(conn, f"同步妙手发布记录 {len(records)} 条：更新 {updated}，新增 {added}{note}")
    return {"total": len(records), "updated": updated, "added": added, "complete": complete}


class _Matcher:
    def __init__(self, conn: sqlite3.Connection, codes: dict[str, str], complete: bool) -> None:
        self.codes = codes
        self.complete = complete
        self.retired = {
            row[0] for row in conn.execute("SELECT remote_task_id FROM retired_publish_receipts")
        }
        self.by_id: dict[str, sqlite3.Row] = {}
        self.by_box: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
        self.by_title: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
        self.candidates: dict[int, list[dict]] = defaultdict(list)
        self.ambiguous: set[int] = set()
        self.external: list[dict] = []
        rows = conn.execute(TASK_WITH_ATTEMPT)
        self.tasks = {task["id"]: task for task in rows}
        for task in self.tasks.values():
            if task["remote_task_id"]:
                self.by_id[task["remote_task_id"]] = task
            if task["route"] == "synced" or task["status"] == "submitting":
                continue
            if task["collect_box_id"]:
                self.by_box[task["shop_id"], task["collect_box_id"]].append(task)
            if task["status"] == "publish_unknown" and not task["remote_task_id"] and task["title"]:
                self.by_title[task["shop_id"], task["title"]].append(task)

    def consider(self, record: dict) -> None:
        remote_id = _text(record, "moveCollectTaskDetailId")
        shop = _text(record, "shopId")
        if not remote_id or not shop or remote_id in self.retired:
            return
        site = _site_code(record, self.codes)
        if known := self.by_id.get(remote_id):
            box = _text(record, "collectBoxDetailId")
            if (
                known["shop_id"] == shop
                and known["status"] != "submitting"
                and _site_matches(known, site, record)
                and (not box or not known["collect_box_id"] or box == known["collect_box_id"])
            ):
                self.candidates[known["id"]].append(record)
            return

        box = _text(record, "collectBoxDetailId")
        tasks = self.by_box.get((shop, box))
        if not tasks:
            # 本地已有箱号、回执没有箱号时，同名记录只能作为疑点，不能认领或放行。
            titles = self.by_title.get((shop, _text(record, "title")), [])
            tasks = [t for t in titles if not box or not t["collect_box_id"]]
        if not tasks:
            self.external.append(record)
            return

        eligible = []
        created = _created(record)
        same_site = False
        for task in tasks:
            if site and site != PLATFORM_SITE and site != task["site"]:
                continue
            same_site = True
            if not _site_matches(task, site, record) or created is None:
                self.ambiguous.add(task["id"])
            elif not task["last_started_at"] or created >= datetime.fromisoformat(
                task["last_started_at"]
            ):
                eligible.append(task)
        if not box and any(task["collect_box_id"] for task in eligible):
            self.ambiguous.update(task["id"] for task in eligible)
        elif not same_site or (len(eligible) == 1 and eligible[0]["remote_task_id"]):
            # 已绑定其他远端任务号时，外部重发也要入历史并参与防重。
            self.external.append(record)
        elif len(eligible) == 1:
            self.candidates[eligible[0]["id"]].append(record)
        elif eligible:
            self.ambiguous.update(task["id"] for task in eligible)

    def apply(self, conn: sqlite3.Connection, now: str) -> tuple[int, int]:
        updated = 0
        for task_id, records in self.candidates.items():
            task = self.tasks[task_id]
            record = self._choose(task, records)
            if record is None:
                self.ambiguous.add(task_id)
                continue
            _apply(conn, task, record, now)
            # 同一采集箱有多个历史任务。下次同步时不要把已淘汰的旧回执当作外部新发。
            if len(records) > 1:
                conn.executemany(
                    "INSERT OR IGNORE INTO retired_publish_receipts "
                    "(remote_task_id, task_id, retired_at) VALUES (?, ?, ?)",
                    [
                        (_text(r, "moveCollectTaskDetailId"), task_id, now)
                        for r in records
                        if r is not record
                    ],
                )
            updated += 1

        # 同一目标可能有多次外部发布，优先把成功或仍在处理的记录关联到商品。
        for record in sorted(self.external, key=_priority, reverse=True):
            _insert(conn, record, _site_code(record, self.codes), now)
        return updated, len(self.external)

    def _choose(self, task: sqlite3.Row, records: list[dict]) -> dict | None:
        if task["remote_task_id"]:
            result = records[0]
            if task["status"] == "published" and _interpret(result)[0] != "published":
                return None
            return result
        # 无采集箱 ID 时必须本地和远端都唯一，分页未读完也无法证明唯一。
        if not task["collect_box_id"]:
            if len(records) != 1 or not self.complete or task["id"] in self.ambiguous:
                return None
        result = max(records, key=_priority)
        if _interpret(result)[0] == "publish_failed" and (
            not self.complete or task["id"] in self.ambiguous or task["status"] == "published"
        ):
            return None
        return result


def _priority(record: dict) -> tuple[bool, datetime, bool]:
    status, _ = _interpret(record)
    return status == "published", _created(record) or datetime.min, status != "publish_failed"


def _site_matches(task: sqlite3.Row, site: str, record: dict) -> bool:
    if site and site != PLATFORM_SITE:
        return site == task["site"]
    name = _site_name(_text(record, "siteName"))
    if name:
        return name == _site_name(task["site_name"])
    return bool(task["collect_box_id"])


def _created(record: dict) -> datetime | None:
    try:
        created = datetime.fromisoformat(_text(record, "gmtCreate"))
    except ValueError:
        return None
    if created.tzinfo is not None:
        created = created.astimezone().replace(tzinfo=None)
    return created


def _apply(conn: sqlite3.Connection, task: sqlite3.Row, record: dict, now: str) -> None:
    status, message = _interpret(record)
    collect_box_id = _text(record, "collectBoxDetailId")
    conn.execute(
        "UPDATE publish_tasks SET unmatched_attempt_id = NULL, status = ?, "
        "remote_status = ?, remote_task_id = ?, "
        "collect_box_id = CASE WHEN ? <> '' THEN ? ELSE collect_box_id END, "
        "platform_item_id = ?, edit_url = ?, message = ?, checked_at = ?, updated_at = ? "
        "WHERE id = ?",
        (
            status,
            _text(record, "status"),
            _text(record, "moveCollectTaskDetailId"),
            collect_box_id,
            collect_box_id,
            _text(record, "platformItemId"),
            _text(record, "itemEditUrl"),
            message,
            now,
            now,
            task["id"],
        ),
    )
    # 只补当前尝试缺少的箱号。原有的提交回执与早先重试的记录保持不变。
    if collect_box_id and task["attempt_id"]:
        conn.execute(
            "UPDATE publish_batch_items SET collect_box_id = ? "
            "WHERE attempt_id = ? AND collect_box_id = ''",
            (collect_box_id, task["attempt_id"]),
        )
    set_product_status(conn, task["product_id"], status, collect_box_id)


def _external_source(
    conn: sqlite3.Connection, record: dict, site: str, status: str
) -> tuple[int | None, str]:
    shop_id = _text(record, "shopId")
    box = _text(record, "collectBoxDetailId")
    product = conn.execute(
        "SELECT p.id, p.folder_path, t.id AS linked, t.status FROM products p "
        "LEFT JOIN publish_tasks t ON t.product_id = p.id AND t.shop_id = ? AND t.site = ? "
        "WHERE (? <> '' AND (p.collect_box_id = ? OR t.collect_box_id = ?)) "
        "OR (p.sku = ? AND p.title = ?) ORDER BY p.collect_box_id = ? DESC LIMIT 1",
        (shop_id, site, box, box, box, _text(record, "itemNum"), _text(record, "title"), box),
    ).fetchone()
    if not product:
        return None, ""
    if product["linked"]:
        if status != "published" or product["status"] != "publish_failed":
            return None, product["folder_path"]
        # 外部重发成功时保留之前的失败历史，将商品关联交给成功记录。
        conn.execute(
            "UPDATE publish_tasks SET product_id = NULL WHERE id = ?", (product["linked"],)
        )
    return product["id"], product["folder_path"]


def _insert(conn: sqlite3.Connection, record: dict, site: str, now: str) -> None:
    """其他电脑或网页上提交的任务。能对上本地商品就关联，用来防重。"""
    status, message = _interpret(record)
    product_id, folder = _external_source(conn, record, site, status)
    conn.execute(
        "INSERT INTO publish_tasks (product_id, title, sku, folder_path, shop_id, shop_name, "
        "site, site_name, route, status, remote_status, remote_task_id, collect_box_id, "
        "platform_item_id, edit_url, message, checked_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'synced', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            product_id,
            _text(record, "title"),
            _text(record, "itemNum"),
            folder,
            _text(record, "shopId"),
            _text(record, "shopName"),
            site,
            _text(record, "siteName"),
            status,
            _text(record, "status"),
            _text(record, "moveCollectTaskDetailId"),
            _text(record, "collectBoxDetailId"),
            _text(record, "platformItemId"),
            _text(record, "itemEditUrl"),
            message,
            now,
            now,
            now,
        ),
    )
    set_product_status(conn, product_id, status, _text(record, "collectBoxDetailId"))


def _mark_checked(conn: sqlite3.Connection, matcher: _Matcher, checked_at: str) -> None:
    for task in matcher.tasks.values():
        if task["route"] == "synced" or task["status"] not in OPEN_STATUSES:
            continue
        task_id = task["id"]
        if task["remote_task_id"] or (
            task_id in matcher.candidates and task_id not in matcher.ambiguous
        ):
            continue
        ambiguous = task_id in matcher.ambiguous
        if matcher.complete and not ambiguous:
            message = "妙手发布记录里暂时没找到这次提交"
        else:
            message = "回查结果不唯一，请先核对" if ambiguous else "发布记录未查全，请重新同步"
        conn.execute(
            "UPDATE publish_tasks SET checked_at = ?, message = ?, "
            "unmatched_attempt_id = CASE WHEN ? THEN "
            "(SELECT MAX(id) FROM publish_attempts WHERE task_id = ?) ELSE NULL END "
            "WHERE id = ? AND remote_task_id = ''",
            (checked_at, message, matcher.complete and not ambiguous, task_id, task_id),
        )


def _site_code(record: dict, codes: dict[str, str]) -> str:
    """网页接口另有 publishSite，开放接口文档里没有，所以按站点名称还原。"""
    raw = _text(record, "publishSite") or _text(record, "site")
    if raw and raw != PLATFORM_SITE:
        return raw
    return codes.get(_site_name(_text(record, "siteName")), raw)


def _site_name(name: str) -> str:
    """站点选项里叫「美国站」，发布记录里叫「美国」。"""
    return name.removesuffix("站").removesuffix("地区")


def _interpret(record: dict) -> tuple[str, str]:
    raw = _text(record, "status")
    reason = _text(record, "reason")
    if raw == "cancel":
        return REMOTE_STATUS[raw], reason or "已在妙手取消"
    if raw not in REMOTE_STATUS:
        return "publish_unknown", f"妙手返回了未知状态：{raw or '空'}"
    return REMOTE_STATUS[raw], reason


def _text(record: dict, key: str) -> str:
    value = record.get(key)
    return "" if value is None else str(value).strip()
