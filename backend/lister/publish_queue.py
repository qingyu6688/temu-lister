"""发布队列：逐款提交，一次只有一款在途。"""

import logging
import threading
from collections.abc import Callable

from .errors import UserError
from .publish_tasks import Attempt, PublishTaskStore, Target

# 两款之间的间隔，避免触发妙手的频率限制
SUBMIT_INTERVAL_SECONDS = 1.0
CLOSE_WAIT_SECONDS = 4
logger = logging.getLogger(__name__)

# 返回（结果，说明，采集箱 ID）
Submit = Callable[[dict, Target, Attempt], tuple[str, str, str]]


class PublishQueue:
    def __init__(self, store: PublishTaskStore, interval: float) -> None:
        self._store = store
        self._interval = interval
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state = _idle_state()

    def start(self, products: list[dict], target: Target, submit: Submit) -> dict:
        with self._lock:
            if self._state["running"]:
                raise UserError("还有发布任务在进行，请等它结束或先停止")
            self._stop.clear()
            self._state = {**_idle_state(), "running": True, "total": len(products)}
            self._thread = threading.Thread(
                target=self._work, args=(products, target, submit), name="publish", daemon=True
            )
            self._thread.start()
            return dict(self._state)

    def state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def stop(self) -> dict:
        """不再提交下一款；正在提交的这一款等它返回结果。"""
        self._stop.set()
        with self._lock:
            if self._state["running"]:
                self._state["stopping"] = True
            return dict(self._state)

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=CLOSE_WAIT_SECONDS)

    def wait(self, timeout: float) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _work(self, products: list[dict], target: Target, submit: Submit) -> None:
        note = ""
        try:
            for index, product in enumerate(products):
                if index > 0 and self._stop.wait(self._interval):
                    break
                if self._stop.is_set():
                    break
                self._update(current=product["folderName"])
                outcome, message = self._submit_one(product, target, submit)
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
                stopped = self._stop.is_set() and self._state["done"] < self._state["total"]
                self._state.update(
                    running=False,
                    stopping=False,
                    current="",
                    note=note or ("已停止，剩余商品没有提交" if stopped else ""),
                )

    def _submit_one(self, product: dict, target: Target, submit: Submit) -> tuple[str, str]:
        route = "collect_box" if product["collectBoxId"] else "direct"
        try:
            attempt: Attempt = self._store.begin(product, target, route)
        except UserError as exc:
            # 排队期间状态变了，例如刚同步到它已经发布
            return "skipped", str(exc)
        try:
            outcome, message, collect_box_id = submit(product, target, attempt)
        except Exception:
            logger.exception("提交 %s 时出现意外错误", product["sku"])
            outcome, message, collect_box_id = "unknown", "提交时出现意外错误", ""
        self._store.finish(attempt, outcome, message, collect_box_id)
        return outcome, message

    def _update(self, **values: object) -> None:
        with self._lock:
            self._state.update(values)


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
