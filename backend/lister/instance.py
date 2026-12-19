"""同一数据目录只允许一个业务后端，防止活跃任务被当作上次中断。"""

import msvcrt
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .errors import UserError


@contextmanager
def own_data_dir(data_dir: Path) -> Iterator[None]:
    """使用内核文件锁，进程异常退出时也会自动释放，无需清理过期标记。"""
    data_dir.mkdir(parents=True, exist_ok=True)
    with (data_dir / "lister.lock").open("a+b") as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise UserError("此数据目录正在使用，请切换到已打开的上架台或关闭其他实例") from exc
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
