"""一次只运行一项本地校验。进度、取消和结果不经过发布队列。"""

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from .errors import UserError
from .publish_batches import resume_id

logger = logging.getLogger(__name__)
ACTIVE = ("running", "cancelling")
KINDS = ("preview", "plan", "export")


class CheckCancelled(Exception):
    """协作式取消，已完成的部分结果不返回给调用者。"""


class CheckJob:
    def __init__(self, kind: str, total: int, resume: int | None = None) -> None:
        self.resume_id = resume
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.id = uuid4().hex
        self.kind = kind
        self._total = total
        self._done = self._issues = 0
        self._state = "running"
        self._phase = "checking"
        self._result: list | dict | None = None
        self._error = ""

    def checkpoint(self) -> None:
        if self._stop.is_set():
            raise CheckCancelled

    def advance(self, has_issue: bool) -> None:
        with self._lock:
            self.checkpoint()
            self._done += 1
            self._issues += int(has_issue)
            if self._done == self._total:
                self._phase = "finishing"

    def before_write(self) -> None:
        # 取消请求和最终替换导出文件二选一，不能既写文件又报告已取消。
        with self._lock:
            self.checkpoint()
            self._phase = "writing"

    def cancel(self) -> None:
        with self._lock:
            if self._state == "running" and self._phase != "writing":
                self._state = "cancelling"
                self._stop.set()

    def active(self) -> bool:
        with self._lock:
            return self._state in ACTIVE

    def finish(self, result: list | dict | None = None, error: str = "") -> None:
        with self._lock:
            if self._stop.is_set():
                self._state = "cancelled"
            elif error or result is None or self._done != self._total:
                self._state = "failed"
                self._error = error or "未能核对全部商品，请重新校验"
            else:
                self._state = "completed"
                self._result = result

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "jobId": self.id,
                "kind": self.kind,
                "state": self._state,
                "phase": self._phase,
                "total": self._total,
                "done": self._done,
                "issues": self._issues,
                "error": self._error,
                "result": self._result,
            }


Runner = Callable[[CheckJob, list[int], str], list | dict]


class BatchChecks:
    """只保留最近一次任务。旧窗口迟到的取消请求不能停止新任务。"""

    def __init__(self, run: Runner) -> None:
        self._run = run
        self._lock = threading.Lock()
        self._job: CheckJob | None = None
        self._thread: threading.Thread | None = None
        self._closed = False

    def active(self) -> bool:
        with self._lock:
            return self._job is not None and self._job.active()

    def start(self, params: dict) -> dict:
        kind, ids, path = params.get("kind"), params.get("ids"), params.get("path", "")
        resume = resume_id(params)
        if resume is not None and kind != "plan":
            raise UserError("只有发布前核对可以指定续跑批次")
        if kind not in KINDS:
            raise UserError("不支持的批量校验类型")
        if (
            not isinstance(ids, list)
            or not ids
            or any(type(item) is not int or not 0 < item < 2**63 for item in ids)
        ):
            raise UserError("请先勾选有效商品")
        if len(set(ids)) != len(ids):
            raise UserError("同一款商品不能重复校验")
        if not isinstance(path, str) or (
            path and (kind != "export" or "\x00" in path or Path(path).suffix.lower() != ".json")
        ):
            raise UserError("请选择有效的 JSON 导出文件")
        with self._lock:
            if self._closed:
                raise UserError("程序正在退出")
            if self._job and self._job.active():
                raise UserError("已有校验正在进行，请等它完成或取消")
            job = CheckJob(kind, len(ids), resume)
            initial = job.snapshot()
            thread = threading.Thread(
                target=self._execute, args=(job, ids.copy(), path), name="batch-check"
            )
            thread.start()
            self._job, self._thread = job, thread
            return initial

    def _execute(self, job: CheckJob, ids: list[int], path: str) -> None:
        try:
            job.finish(self._run(job, ids, path))
        except CheckCancelled:
            job.finish()
        except UserError as exc:
            job.finish(error=str(exc))
        except Exception:
            logger.exception("批量校验失败")
            job.finish(error="校验失败，请检查商品资料和本地日志后重试")

    def status(self, job_id: str, *, cancel: bool = False) -> dict:
        with self._lock:
            job = self._job
            if job is None or job_id != job.id:
                raise UserError("校验任务已失效，请重新核对商品")
            if cancel:
                job.cancel()
            return job.snapshot()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._job:
                self._job.cancel()
            worker = self._thread
        if worker:
            worker.join()
