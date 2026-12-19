"""发布的入口：核对、提交、停止、回查和导出。"""

import csv
import io
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

from .browser import is_trusted_url
from .connection import ConnectionService
from .database import Database, add_event
from .direct_publish import DirectPublisher, DirectRequest
from .errors import RejectedError, UnknownOutcomeError, UnsentError, UserError
from .products import ProductService
from .publish_queue import SUBMIT_INTERVAL_SECONDS, PublishQueue
from .publish_sync import merge_records
from .publish_tasks import Attempt, PublishTaskStore, Target
from .publish_template import PublishTemplateService
from .shared_images import SharedImageService, find_shared_image_issues
from .validation import STATUS_LABELS, find_direct_image_issues

# 妙手的记录可能晚一点才出现，刚提交的不允许马上认定为「没有提交」
RELEASE_WAIT = timedelta(minutes=2)
CSV_HEADERS = (
    "货号",
    "标题",
    "店铺",
    "站点",
    "发布状态",
    "平台商品 ID",
    "采集箱 ID",
    "说明",
    "来源",
    "更新时间",
)
ROUTE_LABELS = {"direct": "本机新款直发", "collect_box": "本机采集箱", "synced": "妙手同步"}


class PublishService:
    def __init__(
        self,
        db: Database,
        products: ProductService,
        shared: SharedImageService,
        connection: ConnectionService,
        template: PublishTemplateService,
        direct: DirectPublisher,
        interval: float = SUBMIT_INTERVAL_SECONDS,
    ) -> None:
        self._db = db
        self._products = products
        self._shared = shared
        self._connection = connection
        self._template = template
        self._direct = direct
        self._store = PublishTaskStore(db)
        self._queue = PublishQueue(self._store, interval)
        self._store.recover_interrupted()

    def plan(self, product_ids: list[int]) -> dict:
        """确认页的数据：发到哪里、每款走哪条路径、哪些不能发。不产生任何远程操作。"""
        template = self._template.require()
        items = self._plan_items(product_ids, _to_target(template), self._shared.get())
        return {"template": template, "items": items}

    def _plan_items(self, product_ids: list[int], target: Target, shared: dict) -> list[dict]:
        in_carousel = shared["enabled"] and shared["placement"] != "detail"
        carousel_extra = len(shared["images"]) if in_carousel else 0
        shared_issues: list[str] | None = None
        items = []
        for item in self._products.validate(product_ids):
            product = self._store.with_target_box(self._products.get(item["id"]), target)
            if product["collectBoxId"]:
                # 发布的是妙手里已保存的内容，本地图片和标题不影响
                blockers = []
            else:
                # 一批新款共用同一组图片，首次遇到新款时才读文件。
                if shared_issues is None:
                    shared_issues = find_shared_image_issues(shared)
                image_issues = find_direct_image_issues(product["images"], carousel_extra)
                blockers = [*item["issues"], *image_issues, *shared_issues]
            locked = self._store.lock_reason(product, target)
            if locked:
                blockers.insert(0, locked)
            route = "collect_box" if product["collectBoxId"] else "direct"
            items.append({**item, "route": route, "blockers": blockers})
        return items

    def start(self, product_ids: list[int], shop_id: str, site: str) -> dict:
        """用户在确认页点了发布之后才会调用。"""
        template = self._template.require()
        if (template["shopId"], template["site"]) != (shop_id, site):
            raise UserError("店铺或站点和当前发布模板不一致，请重新打开确认页")
        if not product_ids:
            raise UserError("没有可以发布的商品")
        target = _to_target(template)
        shared = self._shared.get()
        items = self._plan_items(product_ids, target, shared)
        blocked = [item for item in items if item["blockers"]]
        if blocked:
            first = blocked[0]
            raise UserError(
                f"{first['folderName']} 现在不能发布：{first['blockers'][0]}。请重新打开确认页"
            )
        # 固定本次确认的内容，之后再改商品、模板或通用图，不影响已确认的这一批
        products = [
            self._store.with_target_box(self._products.get(product_id), target)
            for product_id in product_ids
        ]
        submit = partial(self._submit, template=template, shared=shared)
        state = self._queue.start(products, target, submit)
        with self._db.transaction() as conn:
            where = f"{template['shopName']} {template['siteName']}"
            add_event(conn, f"确认发布 {len(products)} 款到 {where}")
        return state

    def queue_state(self) -> dict:
        return self._queue.state()

    def stop(self) -> dict:
        return self._queue.stop()

    def wait(self, timeout: float = 10) -> None:
        self._queue.wait(timeout)

    def close(self) -> None:
        self._queue.close()

    def sync(self) -> dict:
        """只读取发布记录，不会提交或重试任何商品。"""
        if self._queue.state()["running"]:
            raise UserError("正在发布，请等队列结束后再回查")
        since = self._store.oldest_open_attempt()
        records, complete = self._connection.client().list_publish_records(since)
        site_codes = {s["name"]: s["site"] for s in self._connection.options()["sites"]}
        return merge_records(self._db, records, complete, site_codes)

    def tasks(self) -> list[dict]:
        return self._store.list()

    def release(self, task_id: int) -> None:
        """回查过仍没有记录时，由用户确认这次没提交成功，解除防重锁。"""
        task = self._store.get(task_id)
        if task["status"] != "publish_unknown":
            raise UserError("只有「发布待核对」的任务需要确认")
        started = task["last_started_at"]
        if not started or not task["checked_at"] or task["checked_at"] <= started:
            raise UserError("请先同步妙手发布记录，再确认")
        waited = datetime.fromisoformat(task["checked_at"]) - datetime.fromisoformat(started)
        if waited < RELEASE_WAIT:
            raise UserError("提交后不到 2 分钟就回查，记录可能还没出来。请稍后再同步一次")
        self._store.mark_not_submitted(task_id)

    def edit_url(self, task_id: int) -> str:
        url = self._store.get(task_id)["edit_url"]
        if not is_trusted_url(url):
            raise UserError("这条任务没有妙手编辑链接，请先同步发布记录")
        return url

    def export_csv(self, path: str) -> dict:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = Path(path) if path else self._db.data_dir / "exports" / f"publish-{stamp}.csv"
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(CSV_HEADERS)
        for task in self._store.list():
            row = (
                task["sku"],
                task["title"],
                task["shopName"],
                task["siteName"],
                STATUS_LABELS[task["status"]],
                task["platformItemId"],
                task["collectBoxId"],
                task["message"],
                ROUTE_LABELS[task["route"]],
                task["updatedAt"].replace("T", " "),
            )
            writer.writerow([_safe_cell(value) for value in row])
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # 带 BOM，Excel 打开中文不乱码
            target.write_text(buffer.getvalue(), encoding="utf-8-sig", newline="")
        except OSError as exc:
            raise UserError("文件写入失败，请换一个保存位置，或先关闭正在打开的表格") from exc
        return {"path": str(target)}

    def _submit(
        self, product: dict, target: Target, attempt: Attempt, *, template: dict, shared: dict
    ) -> tuple[str, str, str]:
        try:
            if product["collectBoxId"]:
                client = self._connection.client()
                sites = client.get_publish_sites(product["collectBoxId"])
                if sites != [target.site]:
                    raise RejectedError(
                        f"妙手里这款设置的站点是 {'、'.join(sites) or '空'}，和目标不同，没有提交"
                    )
                client.publish_collect_box(product["collectBoxId"], target.shop_id)
                return "accepted", "", product["collectBoxId"]
            on_created = partial(self._store.record_created, attempt)
            request = _to_request(product, template, shared, on_created)
            return "accepted", "", self._direct.publish(request)
        except RejectedError as exc:
            return "rejected", str(exc), exc.collect_box_id
        except UnsentError as exc:
            return "unsent", str(exc), exc.collect_box_id
        except UnknownOutcomeError as exc:
            return "unknown", str(exc), exc.collect_box_id


def _to_request(
    product: dict, template: dict, shared: dict, on_created: Callable[[str], None]
) -> DirectRequest:
    own = [Path(image["path"]) for image in product["images"]]
    extra = [Path(image["path"]) for image in shared["images"]] if shared["enabled"] else []
    return DirectRequest(product["title"], product["sku"], template, own + extra, on_created)


def _to_target(template: dict) -> Target:
    return Target(template["shopId"], template["shopName"], template["site"], template["siteName"])


def _safe_cell(value: str) -> str:
    """以这些符号开头的内容会被 Excel 当成公式执行，前面加单引号。"""
    return f"'{value}" if value.startswith(("=", "+", "-", "@")) else value
