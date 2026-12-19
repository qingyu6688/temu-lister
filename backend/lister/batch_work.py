"""按款并行检查图片，限制同时解码和等待交付的款数。"""

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from itertools import islice
from typing import Protocol

CHECK_WORKERS = 3
MAX_PENDING = CHECK_WORKERS * 2


class CheckProgress(Protocol):
    def checkpoint(self) -> None:
        """调用方和解码线程均可检查取消，取消时抛出异常。"""
        ...

    def advance(self, has_issue: bool) -> None:
        """由调用方按输入顺序记录已完成的款式。"""
        ...


def ordered_map[T, R](
    fn: Callable[[T], R], items: Iterable[T], progress: CheckProgress | None = None
) -> Iterator[R]:
    """按输入顺序交付，取消或校验异常时丢弃排队工作，等在途检查退出。"""
    source = iter(items)
    pending: deque[Future[R]] = deque()

    def run(item: T) -> R:
        if progress is not None:
            progress.checkpoint()
        return fn(item)

    # Python 3.12 的 Executor.map 会先取完整个输入，不能直接用于分批读库。
    pool = ThreadPoolExecutor(max_workers=CHECK_WORKERS, thread_name_prefix="image-check")
    try:
        while True:
            if progress is not None:
                progress.checkpoint()
            for item in islice(source, MAX_PENDING - len(pending)):
                pending.append(pool.submit(run, item))
            if not pending:
                return
            result = pending.popleft().result()
            if progress is not None:
                progress.checkpoint()
            yield result
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
