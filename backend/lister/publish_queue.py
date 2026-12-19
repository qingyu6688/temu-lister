"""发布队列：逐款提交，一次只有一款在途。"""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from .errors import UserError
from .publish_batches import PublishBatches, Resume, Run
from .publish_tasks import Attempt, PublishTaskStore, Target

# 两款之间的间隔，避免触发妙手的频率限制
SUBMIT_INTERVAL_SECONDS = 1.0
CLOSE_WAIT_SECONDS = 4
STOPPED_BEFORE_START = "已停止发布前复核，本次没有提交商品"
logger = logging.getLogger(__name__)

# 返回（结果，说明，采集箱 ID）
Submit = Callable[[dict, Target, Attempt], tuple[str, str, str]]


class PublishQueue:
    def __init__(self, store: PublishTaskStore, interval: float, batches: PublishBatches) -> None:
        self._batches = batches
        self._store = store
        self._interval = interval
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._reviewing = False
        self._thread: threading.Thread | None = None
        self._state = _idle_state()

    @contextmanager
    def reviewing(self, total: int) -> Iterator[None]:
        """从复核开始接受停止请求。只有本次复核成功交给提交线程后才保留运行状态。"""
        with self._lock:
            if self._state["running"]:
                raise UserError("还有发布任务在进行，请等它结束或先停止")
            previous = self._state
            self._stop.clear()
            self._reviewing = True
            self._state = {**_idle_state(), "running": True, "total": total}
        try:
            yield
        finally:
            with self._lock:
                if self._reviewing:
                    self._reviewing = False
                    self._state = previous
                    if self._stop.is_set():
                        self._state = {
                            **_idle_state(),
                            "total": total,
                            "note": STOPPED_BEFORE_START,
                        }

    def checkpoint(self) -> None:
        if self._stop.is_set():
            raise UserError(STOPPED_BEFORE_START)

    def advance(self, has_issue: bool) -> None:
        # 复核的款数不能计入实际提交数。
        self.checkpoint()

    def start(
        self, products: list[dict], target: Target, submit: Submit, resume: Resume | None = None
    ) -> dict:
        with self._lock:
            if self._reviewing:
                # 最后一次检查和启动线程共用停止锁，不能清掉复核期间收到的停止信号。
                self.checkpoint()
            elif self._state["running"]:
                raise UserError("还有发布任务在进行，请等它结束或先停止")
            else:
                self._stop.clear()
            run = self._batches.start(products, target, resume)
            self._state = {
                **_idle_state(),
                "running": True,
                "total": len(products),
                "batchId": run.batch_id,
            }
            thread = threading.Thread(
                target=self._work, args=(products, target, submit, run), name="publish", daemon=True
            )
            try:
                thread.start()
            except RuntimeError as exc:
                note = "队列启动失败，未提交商品，请到发布批次重新核对"
                self._batches.finish(run, note, False)
                raise UserError(note) from exc
            self._thread = thread
            self._reviewing = False
            return dict(self._state)

    def state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def stop(self) -> dict:
        """复核中停止整批，已开始提交的这一款等它返回结果。"""
        with self._lock:
            self._stop.set()
            if self._state["running"]:
                self._state["stopping"] = True
            return dict(self._state)

    def close(self) -> None:
        self.stop()
        if self._thread is not None:
            self._thread.join(timeout=CLOSE_WAIT_SECONDS)

    def wait(self, timeout: float) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _work(self, products: list[dict], target: Target, submit: Submit, run: Run) -> None:
        note = ""
        try:
            for index, product in enumerate(products):
                if index > 0 and self._stop.wait(self._interval):
                    break
                with self._lock:
                    if self._stop.is_set():
                        break
                    self._state["current"] = product["folderName"]
                outcome, message = self._submit_one(product, target, submit, run, index)
                with self._lock:
                    self._state["done"] += 1
                    self._state[outcome] += 1
                if outcome == "unsent":
                    # 网络或登录有问题时，后面的也发不出去，没必要逐款失败
                    note = f"{product['folderName']} 没有发出，队列已停止：{message}"
                    break
        except Exception:
            logger.exception("发布队列异常")
            note = "发布队列异常停止，请到任务记录核对"
        finally:
            with self._lock:
                completed = self._state["done"] == self._state["total"]
                if not completed and not note:
                    note = "已停止，剩余商品没有提交"
                try:
                    self._batches.finish(run, note, completed and not note)
                except Exception:
                    logger.exception("发布批次收尾失败")
                    note = "无法保存批次结束状态，请重启并核对任务记录"
                self._state.update(running=False, stopping=False, current="", note=note)

    def _submit_one(
        self, product: dict, target: Target, submit: Submit, run: Run, index: int
    ) -> tuple[str, str]:
        route = "collect_box" if product["collectBoxId"] else "direct"
        try:
            attempt: Attempt = self._store.begin(
                product, target, route, run.id, run.item_ids[index]
            )
        except UserError as exc:
            # 排队期间状态变了，例如刚同步到它已经发布
            self._batches.skip(run, index, str(exc))
            return "skipped", str(exc)
        try:
            outcome, message, collect_box_id = submit(product, target, attempt)
        except Exception:
            logger.exception("提交 %s 时出现意外错误", product["sku"])
            outcome, message, collect_box_id = "unknown", "提交时出现意外错误", ""
        self._store.finish(attempt, outcome, message, collect_box_id)
        return outcome, message


def _idle_state() -> dict:
    return {
        "running": False,
        "stopping": False,
        "total": 0,
        "done": 0,
        "accepted": 0,
        "rejected": 0,
        "unsent": 0,
        "unknown": 0,
        "skipped": 0,
        "current": "",
        "note": "",
    }
