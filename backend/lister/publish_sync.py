"""把妙手发布记录合并到本地任务。

发布接口不返回任务号，只能靠特征对上。2026-12-19 核对真实记录：site 固定是 PDDKJCHOICE，
itemNum 为空，所以不能用站点编码和货号匹配。
- 有采集箱 ID：采集箱 ID + 店铺
- 没有采集箱 ID（创建后没拿到结果）：标题 + 店铺，而且只有一条任务能对上
早于最近一次提交的记录属于更早的任务，不能拿来当这次的结果。
"""

import sqlite3
from datetime import datetime, timedelta

from .database import Database, add_event, now_text
from .miaoshou import PLATFORM_SITE
from .publish_tasks import OPEN_STATUSES, set_product_status

REMOTE_STATUS = {
    "processing": "processing",
    "success": "published",
    "fail": "publish_failed",
    "cancel": "publish_failed",
}
# 本机和妙手服务器的时间可能有偏差
CLOCK_TOLERANCE = timedelta(minutes=5)


def merge_records(
    db: Database, records: list[dict], complete: bool, site_codes: dict[str, str]
) -> dict:
    """site_codes 是「站点名称 → 编码」，用来把记录里的站点名称还原成编码。"""
    codes = {_site_name(name): code for name, code in site_codes.items()}
    now = now_text()
    updated = added = 0
    matched: set[int] = set()
    with db.transaction() as conn:
        # 从旧到新处理，同一任务有多条记录时以最新的为准
        for record in sorted(records, key=lambda r: str(r.get("gmtCreate") or "")):
            if not record.get("moveCollectTaskDetailId"):
                continue
            task = _find_task(conn, record)
            if task is None:
                added += _insert(conn, record, _site_code(record, codes), now)
            elif not _is_before_attempt(record, task):
                _apply(conn, task, record, now)
                matched.add(task["id"])
        updated = len(matched)
        if complete:
            _mark_checked(conn, matched, now)
        note = "" if complete else "，记录较多，只读取了一部分"
        add_event(conn, f"同步妙手发布记录 {len(records)} 条：更新 {updated}，新增 {added}{note}")
    return {"total": len(records), "updated": updated, "added": added, "complete": complete}


def _find_task(conn: sqlite3.Connection, record: dict) -> sqlite3.Row | None:
    base = (
        "SELECT t.*, (SELECT MAX(started_at) FROM publish_attempts a WHERE a.task_id = t.id) "
        "AS last_started_at FROM publish_tasks t WHERE "
    )
    row = conn.execute(
        base + "remote_task_id = ?", (str(record["moveCollectTaskDetailId"]),)
    ).fetchone()
    if row is not None:
        return row
    # 同步来的任务已有自己的任务号，不参与特征匹配
    local = base + "route <> 'synced' AND shop_id = ? AND "
    shop_id = _text(record, "shopId")
    box_id = _text(record, "collectBoxDetailId")
    if box_id:
        row = conn.execute(
            local + "collect_box_id = ? ORDER BY id DESC LIMIT 1", (shop_id, box_id)
        ).fetchone()
        if row is not None:
            return row
    candidates = conn.execute(
        local + "collect_box_id = '' AND title = ? AND status = 'publish_unknown'",
        (shop_id, _text(record, "title")),
    ).fetchall()
    # 同名商品有多款时分不清是哪一款，留给人工核对
    return candidates[0] if len(candidates) == 1 else None


def _is_before_attempt(record: dict, task: sqlite3.Row) -> bool:
    if not task["last_started_at"]:
        return False
    try:
        created = datetime.fromisoformat(_text(record, "gmtCreate"))
    except ValueError:
        # 没有时间就没法证明是这次提交的，宁可不采用
        return True
    started = datetime.fromisoformat(task["last_started_at"])
    return created.replace(tzinfo=None) < started - CLOCK_TOLERANCE


def _apply(conn: sqlite3.Connection, task: sqlite3.Row, record: dict, now: str) -> None:
    status, message = _interpret(record)
    collect_box_id = _text(record, "collectBoxDetailId")
    conn.execute(
        "UPDATE publish_tasks SET status = ?, remote_status = ?, remote_task_id = ?, "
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
    set_product_status(conn, task["product_id"], status, collect_box_id)


def _insert(conn: sqlite3.Connection, record: dict, site: str, now: str) -> int:
    """其他电脑或网页上提交的任务。能对上本地商品就关联，用来防重。"""
    status, message = _interpret(record)
    shop_id = _text(record, "shopId")
    product = conn.execute(
        "SELECT id, folder_path FROM products p WHERE "
        "((collect_box_id <> '' AND collect_box_id = ?) OR (sku = ? AND title = ?)) "
        "AND NOT EXISTS (SELECT 1 FROM publish_tasks t WHERE t.product_id = p.id "
        "AND t.shop_id = ? AND t.site = ?) LIMIT 1",
        (
            _text(record, "collectBoxDetailId"),
            _text(record, "itemNum"),
            _text(record, "title"),
            shop_id,
            site,
        ),
    ).fetchone()
    product_id = product["id"] if product else None
    conn.execute(
        "INSERT INTO publish_tasks (product_id, title, sku, folder_path, shop_id, shop_name, "
        "site, site_name, route, status, remote_status, remote_task_id, collect_box_id, "
        "platform_item_id, edit_url, message, checked_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'synced', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            product_id,
            _text(record, "title"),
            _text(record, "itemNum"),
            product["folder_path"] if product else "",
            shop_id,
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
    return 1


def _mark_checked(conn: sqlite3.Connection, matched: set[int], now: str) -> None:
    marks = ", ".join("?" * len(OPEN_STATUSES))
    rows = conn.execute(
        f"SELECT id, status FROM publish_tasks WHERE route <> 'synced' AND status IN ({marks})",
        OPEN_STATUSES,
    ).fetchall()
    for row in rows:
        if row["id"] not in matched:
            conn.execute(
                "UPDATE publish_tasks SET checked_at = ?, "
                "message = '妙手发布记录里暂时没找到这次提交' WHERE id = ?",
                (now, row["id"]),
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
