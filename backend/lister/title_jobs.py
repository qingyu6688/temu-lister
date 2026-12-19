"""AI 补标题的本地确认、生成和逐款审核。服务请求不进入发布链路。"""

import base64
import logging
import sqlite3
import threading
from dataclasses import dataclass
from uuid import uuid4

from .errors import UserError
from .products import ProductService
from .publish_service import PublishService
from .title_assets import Cover, checked_title, inspect_cover, thumbnail
from .title_provider import ProviderError, TitleProvider

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Plan:
    id: str
    settings: dict
    covers: dict[int, Cover]
    previews: dict[int, bytes]


def _ids(ids: object) -> list[int]:
    if (
        not isinstance(ids, list)
        or not ids
        or any(type(i) is not int or not 0 < i < 2**63 for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise UserError("请先勾选有效且不重复的商品")
    return ids


class TitleJob:
    def __init__(self, plan: Plan) -> None:
        self.id = uuid4().hex
        self.plan = plan
        self.results: list[dict] = []
        self.saved: set[int] = set()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.state = "running"
        self.error = ""

    def status(self, cancel: bool = False) -> dict:
        with self.lock:
            if cancel and self.state == "running":
                self.state = "cancelling"
                self.stop.set()
            return {
                "jobId": self.id,
                "state": self.state,
                "total": len(self.plan.covers),
                "done": len(self.results),
                "error": self.error,
                "items": self.results.copy(),
            }

    def record(self, key: int, title: str = "", error: str = "") -> None:
        with self.lock:
            self.results.append({"id": key, "title": title, "error": error})

    def finish(self, error: str) -> None:
        with self.lock:
            self.error = error
            if self.stop.is_set():
                self.state = "cancelled"
            else:
                self.state = "failed" if error else "completed"


class TitleJobs:
    """调用方通过应用编辑锁串行处理计划、启动和写入。查询和取消不等网络。"""

    def __init__(
        self, products: ProductService, provider: TitleProvider, publish: PublishService
    ) -> None:
        self._products = products
        self._provider = provider
        self._publish = publish
        self._plan: Plan | None = None
        self._job: TitleJob | None = None
        self._worker: threading.Thread | None = None

    def active(self) -> bool:
        job = self._job
        return job is not None and job.status()["state"] in ("running", "cancelling")

    def close(self) -> None:
        if self._job:
            self._job.status(cancel=True)
        if self._worker:
            self._worker.join()

    def configure(self, params: dict) -> dict:
        result = self._provider.save(params)
        # 更换密钥时公开设置可能完全相同，之前的确认必须失效。
        self._plan = None
        return result

    def plan(self, params: dict) -> dict:
        self._plan = None
        settings = self._provider.get()
        covers: dict[int, Cover] = {}
        previews: dict[int, bytes] = {}
        items = []
        with self._publish.exclusive():
            for product in self._products.iter_details(_ids(params.get("ids"))):
                reason = ""
                try:
                    if not settings["ready"]:
                        raise UserError("请先配置 AI 英文标题服务")
                    if product["title"].strip():
                        raise UserError("已有标题，保留原文")
                    if len(covers) >= settings["batchLimit"]:
                        raise UserError("已达本批上限，请分批操作")
                    cover, content = inspect_cover(product)
                    # 成功解码才占一次名额，确认页和模型请求共享同一份 JPEG。
                    previews[product["id"]] = thumbnail(content)
                    covers[product["id"]] = cover
                except UserError as exc:
                    reason = str(exc)
                items.append(
                    {
                        "id": product["id"],
                        "folderName": product["folderName"],
                        "coverImageId": product["coverImageId"],
                        "reason": reason,
                    }
                )
        self._plan = Plan(uuid4().hex, settings, covers, previews)
        return {
            "planId": self._plan.id,
            "items": items,
            **{k: settings[k] for k in ("baseUrl", "model", "ready", "maxLength", "batchLimit")},
        }

    def cover(self, params: dict) -> str:
        plan = self._plan
        key = params.get("id")
        if (
            plan is None
            or plan.id != params.get("planId")
            or type(key) is not int
            or key not in plan.previews
        ):
            raise UserError("该首图不在当前待生成范围，请重新核对")
        return "data:image/jpeg;base64," + base64.b64encode(plan.previews[key]).decode("ascii")

    def start(self, params: dict) -> dict:
        plan = self._plan
        if not plan or plan.id != params.get("planId") or plan.settings != self._provider.get():
            raise UserError("标题计划已失效，请重新核对")
        if not plan.settings["ready"]:
            raise UserError("请先在连接设置中配置 AI 英文标题服务")
        if _ids(params.get("ids")) != list(plan.covers):
            raise UserError("勾选范围已变化，请重新核对标题计划")
        if self._publish.is_busy():
            raise UserError("请先等待发布或回查结束")
        # 一张确认单只能启动一次。通信中断后也不能用它重发计费请求。
        self._plan = None
        job = TitleJob(plan)
        self._job = job
        worker = threading.Thread(target=self._work, args=(job,), name="title-generation")
        try:
            worker.start()
        except RuntimeError as exc:
            job.finish("标题任务未能启动，请重新核对")
            raise UserError(job.error) from exc
        self._worker = worker
        return job.status()

    def status(self, params: dict, cancel: bool = False) -> dict:
        return self._require(params).status(cancel)

    def _require(self, params: dict) -> TitleJob:
        job = self._job
        if not job or job.id != params.get("jobId"):
            raise UserError("标题任务已失效，请重新核对")
        return job

    def _work(self, job: TitleJob) -> None:
        error = ""
        try:
            with self._publish.exclusive():
                for key, cover in job.plan.covers.items():
                    if job.stop.is_set():
                        break
                    try:
                        product = self._products.get(key)
                        inspect_cover(product, cover)
                        jpeg = job.plan.previews[key]
                        if job.stop.is_set():
                            break
                        text = self._provider.generate(jpeg)
                        job.record(key, title=checked_title(text, job.plan.settings["maxLength"]))
                    except ProviderError as exc:
                        job.record(key, error=str(exc))
                        error = str(exc)
                        break
                    except UserError as exc:
                        job.record(key, error=str(exc))
        except UserError as exc:
            error = str(exc)
        except Exception:
            # 兼容服务异常可能含请求正文，不能将其写入日志。
            logger.error("标题生成异常，已停止后续请求")
            error = "标题生成中断，请核对服务状态和已产生的请求"
        finally:
            job.plan.previews.clear()
            job.finish(error)

    def apply(self, params: dict) -> dict:
        job = self._require(params)
        rows = params.get("items")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise UserError("请勾选要写入的标题")
        ids = _ids([row.get("id") for row in rows])
        allowed = {row["id"] for row in job.results if row["title"]} - job.saved
        if not set(ids) <= allowed:
            raise UserError("只能写入本次审核中尚未保存的有效标题")
        titles = [checked_title(row.get("title"), job.plan.settings["maxLength"]) for row in rows]
        saved, skipped = [], []
        with self._publish.exclusive():
            for key, title in zip(ids, titles, strict=True):
                try:
                    self._products.apply_title(job.plan.covers[key], title)
                except UserError as exc:
                    skipped.append({"id": key, "reason": str(exc)})
                except sqlite3.Error:
                    skipped.append(
                        {"id": key, "reason": "本地保存异常，请检查 title.txt 并重新导入"}
                    )
                else:
                    job.saved.add(key)
                    saved.append(key)
        return {"saved": saved, "skipped": skipped}
