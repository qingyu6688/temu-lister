"""把各个服务注册成可调用的方法，界面只能调用这里列出的。"""

import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path

import httpx

from . import VERSION
from .batch import BatchChecks, CheckJob
from .browser import BrowserService
from .connection import ClientFactory, ConnectionService
from .cover_defaults import read_defaults, save_defaults
from .database import Database
from .direct_publish import DirectPublisher, MiaoshouPagePublisher
from .errors import UserError
from .images import thumbnail_data_url
from .materials import MaterialService
from .miaoshou import MiaoshouClient
from .products import ProductService
from .publish_batches import resume_id
from .publish_queue import SUBMIT_INTERVAL_SECONDS
from .publish_service import PublishService
from .publish_template import PublishTemplateService
from .shared_images import SharedImageService
from .title_jobs import TitleJobs
from .title_provider import TitleProvider

EVENT_LIMIT = 300
MATERIAL_METHODS = {
    "products.applyCoverDefaults",
    "products.import",
    "materials.inspect",
    "materials.thumbnail",
    "materials.accept",
}
EDIT_METHODS = {
    *MATERIAL_METHODS,
    "titles.plan",
    "titles.cover",
    "titles.start",
    "titles.apply",
    "titles.save",
    "connection.save",
    "connection.test",
    "batch.start",
    "template.save",
    "publish.start",
    "publish.plan",
    "products.saveCoverDefaults",
    "products.update",
    "products.import",
    "products.delete",
    "products.reorderImages",
    "products.setCovers",
    "sharedImages.configure",
    "sharedImages.loadFolder",
    "sharedImages.remove",
    "sharedImages.reorder",
}
logger = logging.getLogger(__name__)


class Application:
    def __init__(
        self,
        data_dir: Path,
        make_client: ClientFactory = MiaoshouClient,
        direct: DirectPublisher | None = None,
        submit_interval: float = SUBMIT_INTERVAL_SECONDS,
        title_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._edit_lock = threading.RLock()
        self._db = Database(data_dir)
        self._products = ProductService(self._db)
        self._materials = MaterialService(self._db, self._products)
        self._shared = SharedImageService(self._db, self._products)
        self._connection = ConnectionService(self._db, make_client)
        self._browser = BrowserService(data_dir / "browser")
        self._template = PublishTemplateService(self._db, self._connection)
        page_publisher = MiaoshouPagePublisher(self._browser)
        self._check_template = page_publisher.check_template
        self._publish = PublishService(
            self._db,
            self._products,
            self._shared,
            self._connection,
            self._template,
            direct or page_publisher,
            submit_interval,
        )
        self._batch = BatchChecks(self._run_check)
        self._provider = TitleProvider(self._db, title_transport)
        self._titles = TitleJobs(self._products, self._provider, self._publish)
        self._methods = self._register()

    def handle(self, request: dict) -> dict:
        """处理一条请求，任何异常都转成失败响应，不让后端退出。"""
        request_id = request.get("id")
        method = request.get("method")
        handler = self._methods.get(method) if isinstance(method, str) else None
        if handler is None:
            return {"id": request_id, "ok": False, "error": "不支持的操作"}
        try:
            params = request.get("params") or {}
            if not isinstance(params, dict):
                raise UserError("请求参数格式有误")
            # 确认时读取的款式、模板和图片必须来自同一次编辑状态。
            if method in EDIT_METHODS:
                self._check_edit(method)
                with self._edit_lock:
                    self._check_edit(method)
                    if method in MATERIAL_METHODS:
                        with self._publish.exclusive():
                            result = handler(params)
                    else:
                        result = handler(params)
            else:
                result = handler(params)
            return {"id": request_id, "ok": True, "result": result}
        except UserError as exc:
            return {"id": request_id, "ok": False, "error": str(exc)}
        except Exception:
            logger.exception("处理 %s 失败", method)
            return {"id": request_id, "ok": False, "error": "操作失败，详情见数据目录里的日志"}

    def close(self) -> None:
        self._titles.close()
        self._batch.close()
        self._publish.close()
        self._browser.close()
        self._db.close()

    def _check_edit(self, method: str) -> None:
        # 取得编辑锁前先快速拒绝，拿到锁后再查一次，防止排队期间启动校验。
        if self._titles.active():
            raise UserError("正在生成英文标题，请先等任务结束或取消")
        if self._batch.active():
            raise UserError("正在批量校验，请先等它完成或取消")
        if method == "products.delete" and self._publish.queue_state()["running"]:
            raise UserError("发布队列运行中，请等队列结束后再删除商品")
        if method == "connection.test" and self._publish.is_busy():
            raise UserError("发布或回查期间不能刷新店铺，请稍后再测试连接")

    def _run_check(self, job: CheckJob, ids: list[int], path: str) -> list | dict:
        # 校验期间不更换模板、店铺或商品。轮询和取消不获取编辑锁。
        with self._edit_lock, self._publish.exclusive():
            job.checkpoint()
            if job.kind == "plan":
                return self._publish.plan(ids, progress=job, resume_id=job.resume_id)
            issues = self._shared.preview_issues(progress=job)
            if job.kind == "export":
                return self._products.export_preview(
                    ids, path, issues, progress=job, before_write=job.before_write
                )
            return self._products.validate(ids, issues, progress=job)

    def _register(self) -> dict[str, Callable[[dict], object]]:
        products, shared, connection = self._products, self._shared, self._connection
        publish, template, browser = self._publish, self._template, self._browser
        return {
            "app.info": lambda p: {"version": VERSION, "dataDir": str(self._db.data_dir)},
            "app.openDataDir": lambda p: os.startfile(self._db.data_dir),
            "events.list": lambda p: self._events(),
            "materials.inspect": self._materials.inspect,
            "materials.thumbnail": self._materials.thumbnail,
            "materials.accept": self._materials.accept,
            "titles.settings": lambda p: self._provider.get(),
            "titles.save": self._titles.configure,
            "titles.models": lambda p: self._provider.models(),
            "titles.plan": self._titles.plan,
            "titles.cover": self._titles.cover,
            "titles.start": self._titles.start,
            "titles.status": self._titles.status,
            "titles.cancel": lambda p: self._titles.status(p, cancel=True),
            "titles.apply": self._titles.apply,
            "batch.start": self._batch.start,
            "batch.status": lambda p: self._batch.status(p.get("jobId")),
            "batch.cancel": lambda p: self._batch.status(p.get("jobId"), cancel=True),
            "products.coverDefaults": lambda p: read_defaults(self._db),
            "products.saveCoverDefaults": lambda p: save_defaults(self._db, p),
            "products.applyCoverDefaults": lambda p: products.set_covers(
                p.get("ids"), p.get("position"), by_filename=True
            ),
            "products.import": lambda p: products.import_folder(p["path"], p.get("titleCsv", "")),
            "products.list": lambda p: products.search(p.get("query", ""), p.get("status", "")),
            "products.counts": lambda p: products.counts(),
            "products.get": lambda p: products.get(p["id"]),
            "products.update": lambda p: products.update(p["id"], p["title"], p["sku"]),
            "products.reorderImages": lambda p: products.reorder_images(p["id"], p["imageIds"]),
            "products.setCovers": lambda p: products.set_covers(p["ids"], p["position"]),
            "products.exportPreview": lambda p: products.export_preview(
                p["ids"], p.get("path", ""), shared.preview_issues()
            ),
            "products.delete": lambda p: products.delete(p["ids"]),
            "products.validate": lambda p: products.validate(p["ids"], shared.preview_issues()),
            "products.openFolder": lambda p: products.open_folder(p["id"]),
            "images.thumb": lambda p: self._thumb(p["kind"], p["id"], p.get("size", "small")),
            "sharedImages.get": lambda p: shared.get(),
            "sharedImages.loadFolder": lambda p: shared.load_folder(p["path"]),
            "sharedImages.configure": lambda p: shared.configure(p["enabled"], p["placement"]),
            "sharedImages.reorder": lambda p: shared.reorder(p["imageIds"]),
            "sharedImages.remove": lambda p: shared.remove(p["ids"]),
            "connection.get": lambda p: connection.get(),
            "connection.save": lambda p: publish.save_credentials(
                p["appKey"], p.get("appSecret", "")
            ),
            "connection.test": lambda p: connection.test(),
            "connection.options": lambda p: connection.options(),
            "browser.open": lambda p: browser.open(),
            "browser.status": lambda p: browser.status(),
            "template.get": lambda p: template.get(),
            "template.save": template.save,
            "template.check": lambda p: self._check_template(template.require()),
            "publish.batches": lambda p: publish.batches.summaries(),
            "publish.batch": lambda p: publish.batches.detail(p.get("batchId")),
            "publish.exportBatch": lambda p: publish.export_batch(
                p.get("batchId"), p.get("path", "")
            ),
            "publish.plan": lambda p: publish.plan(p["ids"], resume_id=resume_id(p)),
            "publish.start": lambda p: publish.start(
                p["ids"], p["shopId"], p["site"], p.get("planToken"), resume_id(p)
            ),
            "publish.queue": lambda p: publish.queue_state(),
            "publish.stop": lambda p: publish.stop(),
            "publish.sync": lambda p: publish.sync(),
            "publish.tasks": lambda p: publish.tasks(),
            "publish.release": lambda p: publish.release(p["id"]),
            "publish.openEditor": lambda p: browser.open(publish.edit_url(p["id"])),
            "publish.export": lambda p: publish.export_csv(p.get("path", "")),
        }

    def _events(self) -> list[dict]:
        rows = self._db.query(
            "SELECT e.*, p.folder_name FROM events e LEFT JOIN products p ON p.id = e.product_id "
            "ORDER BY e.id DESC LIMIT ?",
            (EVENT_LIMIT,),
        )
        return [
            {
                "id": row["id"],
                "level": row["level"],
                "message": row["message"],
                "folderName": row["folder_name"],
                "createdAt": row["created_at"],
            }
            for row in rows
        ]

    def _thumb(self, kind: str, image_id: int, size: str) -> str:
        owner = self._shared if kind == "shared" else self._products
        return thumbnail_data_url(owner.image_path(image_id), self._db.data_dir / "thumbs", size)
