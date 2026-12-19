"""发布的入口：核对、提交、停止、回查和导出。"""

import csv
import io
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import partial
from pathlib import Path

from .batch_export import export_batch
from .batch_work import CheckProgress, ordered_map
from .browser import is_trusted_url
from .confirmation import plan_snapshot
from .connection import ConnectionService
from .database import Database, now_text
from .direct_publish import DirectPublisher, DirectRequest
from .errors import RejectedError, UnknownOutcomeError, UnsentError, UserError
from .material_files import PENDING
from .products import ProductService, preview_item
from .publish_batches import CHANGED, PublishBatches
from .publish_queue import SUBMIT_INTERVAL_SECONDS, PublishQueue
from .publish_sync import merge_records
from .publish_tasks import Attempt, PublishTaskStore, Target
from .publish_template import PublishTemplateService
from .shared_images import SharedImageService, find_shared_image_issues
from .validation import STATUS_LABELS, find_direct_image_issues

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
        self.batches = PublishBatches(db)
        self._queue = PublishQueue(self._store, interval, self.batches)
        self._operation = threading.Lock()
        self._store.recover_interrupted()

    def is_busy(self) -> bool:
        return self._operation.locked() or self._queue.state()["running"]

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        # 回查在网络请求返回后才写库。整个过程不能与新提交、解锁交错。
        if not self._operation.acquire(blocking=False):
            raise UserError("正在处理发布或回查，请稍后再试")
        try:
            if self._queue.state()["running"]:
                raise UserError("还有发布任务正在提交，请等队列结束后再操作")
            yield
        finally:
            self._operation.release()

    def save_credentials(self, key: str, secret: str) -> dict:
        """持锁至新凭据和模板草稿写入完成，避免回查读到两个账号的数据。"""
        with self.exclusive():
            return self._connection.save(key, secret)

    def export_batch(self, key: int, path: str) -> dict:
        return export_batch(self._db.data_dir, self.batches.detail(key), path)

    def plan(
        self,
        product_ids: list[int],
        progress: CheckProgress | None = None,
        resume_id: int | None = None,
    ) -> dict:
        """确认页的数据：发到哪里、每款走哪条路径、哪些不能发。不产生任何远程操作。"""
        template = self._template.require()
        shared = self._shared.get()
        target = _to_target(template)
        resume = self.batches.remaining(resume_id, target) if resume_id is not None else None
        if resume and resume.ids != product_ids:
            raise UserError(CHANGED)
        items, products = self._plan_items(product_ids, target, shared, progress)
        ready = [p for p, item in zip(products, items, strict=True) if not item["blockers"]]
        token = plan_snapshot(template, shared, ready, progress)[0]
        plan = {"template": template, "items": items, "planToken": token}
        if resume:
            plan.update(resumeBatchId=resume.batch_id, planToken=resume.bind(token))
        return plan

    def _plan_items(
        self,
        product_ids: list[int],
        target: Target,
        shared: dict,
        progress: CheckProgress | None = None,
    ) -> tuple[list[dict], list[dict]]:
        if not isinstance(product_ids, list) or any(
            type(product_id) is not int or not 0 < product_id < 2**63 for product_id in product_ids
        ):
            raise UserError("发布商品编号无效，请重新选择")
        if len(set(product_ids)) != len(product_ids):
            raise UserError("同一商品不能在本次发布中重复选择")
        in_carousel = shared["enabled"] and shared["placement"] != "detail"
        carousel_extra = len(shared["images"]) if in_carousel else 0
        sources = self._store.source_index(target, progress)

        def prepare() -> Iterator[tuple[dict, list[str], str]]:
            # 在同一线程按批读库和匹配原箱，解码线程不接触数据库。
            shared_issues: list[str] | None = None
            for source in self._products.iter_details(product_ids, progress):
                product = self._store.with_target_box(source, target, sources)
                if not product["collectBoxId"] and shared_issues is None:
                    shared_issues = find_shared_image_issues(shared, progress)
                yield product, shared_issues or [], self._store.lock_reason(product, target)

        def check(row: tuple[dict, list[str], str]) -> tuple[dict, dict]:
            product, common, locked = row
            original = product["collectBoxId"]
            blockers = [locked] if locked else []
            if original and product["reviewPending"]:
                blockers.append(PENDING)
            if not original:
                image_issues = find_direct_image_issues(product["images"], carousel_extra, progress)
                blockers.extend([*product["issues"], *image_issues, *common])
            item = preview_item(product)
            item.update(route="collect_box" if original else "direct", blockers=blockers)
            return item, product

        items, products = [], []
        for item, product in ordered_map(check, prepare(), progress):
            items.append(item)
            products.append(product)
            if progress:
                progress.advance(bool(item["blockers"]))
        return items, products

    def start(
        self,
        product_ids: list[int],
        shop_id: str,
        site: str,
        plan_token_value: str | None = None,
        resume_id: int | None = None,
    ) -> dict:
        """用户在确认页点了发布之后才会调用。"""
        with self.exclusive():
            if not isinstance(product_ids, list) or not product_ids:
                raise UserError("没有可以发布的商品")
            if resume_id is not None and (
                not plan_token_value or any(type(pid) is not int for pid in product_ids)
            ):
                raise UserError("请先重新核对未开始款，再确认续跑")
            with self._queue.reviewing(len(product_ids)):
                return self._start(product_ids, shop_id, site, plan_token_value, resume_id)

    def _start(
        self,
        product_ids: list[int],
        shop_id: str,
        site: str,
        plan_token_value: str | None = None,
        resume_id: int | None = None,
    ) -> dict:
        template = self._template.require()
        if (template["shopId"], template["site"]) != (shop_id, site):
            raise UserError("店铺或站点和当前发布模板不一致，请重新打开确认页")
        target = _to_target(template)
        shared = self._shared.get()
        resume = self.batches.remaining(resume_id, target) if resume_id is not None else None
        # 续跑时由后端重取所有未开始款，重新判断哪些能提交，不能仅相信前端传回的子集。
        scope = resume.ids if resume else product_ids
        items, products = self._plan_items(scope, target, shared, self._queue)
        blocked = [item for item in items if item["blockers"]]
        if resume:
            products = [p for p, i in zip(products, items, strict=True) if not i["blockers"]]
            if [p["id"] for p in products] != product_ids:
                raise UserError(CHANGED)
        elif blocked:
            first = blocked[0]
            raise UserError(
                f"{first['folderName']} 现在不能发布：{first['blockers'][0]}。请重新打开确认页"
            )
        token, digests = plan_snapshot(template, shared, products, self._queue)
        if resume:
            token = resume.bind(token)
        if plan_token_value is not None and plan_token_value != token:
            raise UserError("发布内容已改变，请重新打开确认页")
        # 固定本次确认的内容，之后再改商品、模板或通用图，不影响已确认的这一批
        submit = partial(self._submit, template=template, shared=shared, digests=digests)
        return self._queue.start(products, target, submit, resume)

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
        with self.exclusive():
            since = self._store.begin_sync()
            checked_at = now_text()
            records, complete = self._connection.client().list_publish_records(since)
            site_codes = {s["name"]: s["site"] for s in self._connection.options()["sites"]}
            return merge_records(self._db, records, complete, site_codes, checked_at=checked_at)

    def tasks(self) -> list[dict]:
        return self._store.list()

    def release(self, task_id: int) -> None:
        """回查过仍没有记录时，由用户确认这次没提交成功，解除防重锁。"""
        with self.exclusive():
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
        self,
        product: dict,
        target: Target,
        attempt: Attempt,
        *,
        template: dict,
        shared: dict,
        digests: dict[Path, str],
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
            request = _to_request(product, template, shared, on_created, digests)
            return "accepted", "", self._direct.publish(request)
        except RejectedError as exc:
            return "rejected", str(exc), exc.collect_box_id
        except UnsentError as exc:
            return "unsent", str(exc), exc.collect_box_id
        except UnknownOutcomeError as exc:
            return "unknown", str(exc), exc.collect_box_id


def _to_request(
    product: dict,
    template: dict,
    shared: dict,
    on_created: Callable[[str], None],
    digests: dict[Path, str],
) -> DirectRequest:
    own = [Path(image["path"]) for image in product["images"]]
    extra = [Path(image["path"]) for image in shared["images"]] if shared["enabled"] else []
    images = own + extra
    return DirectRequest(
        product["title"],
        product["sku"],
        template,
        images,
        on_created,
        {path: digests[path] for path in images},
    )


def _to_target(template: dict) -> Target:
    return Target(template["shopId"], template["shopName"], template["site"], template["siteName"])


def _safe_cell(value: str) -> str:
    """以这些符号开头的内容会被 Excel 当成公式执行，前面加单引号。"""
    return f"'{value}" if value.startswith(("=", "+", "-", "@")) else value
