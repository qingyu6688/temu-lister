"""将本次发布绑定到确认过的内容，文件路径和摘要表仅保存在进程内。"""

import hashlib
import json
from pathlib import Path

from .batch_work import CheckProgress
from .errors import UnsentError
from .validation import DIRECT_MAX_BYTES


def _read_picture(path: Path) -> bytes:
    try:
        with path.open("rb") as stream:
            data = stream.read(DIRECT_MAX_BYTES + 1)
    except OSError as exc:
        raise UnsentError(f"无法读取图片 {path.name}，请重新核对商品") from exc
    if not data or len(data) > DIRECT_MAX_BYTES:
        raise UnsentError(f"图片 {path.name} 为空或超过大小限制，请重新核对商品")
    return data


def verified_picture(path: Path, expected: str) -> bytes:
    """上传校验过的同一份字节，避免排队后按路径重新读取了另一张图。"""
    data = _read_picture(path)
    if hashlib.sha256(data).hexdigest() != expected:
        raise UnsentError(f"排队期间图片 {path.name} 已改变，请重新核对商品")
    return data


def plan_snapshot(
    template: dict, shared: dict, products: list[dict], progress: CheckProgress | None = None
) -> tuple[str, dict[Path, str]]:
    """仅计算可提交款。沿用采集箱时跳过本地素材，通用图只读取一次。"""
    digests: dict[Path, str] = {}

    def picture(image: dict) -> tuple:
        if progress:
            progress.checkpoint()
        path = Path(image["path"])
        if path not in digests:
            digests[path] = hashlib.sha256(_read_picture(path)).hexdigest()
        return image["id"], str(path), digests[path]

    rows: list[tuple] = []
    include_shared = False
    for product in products:
        if progress:
            progress.checkpoint()
        box = product["collectBoxId"]
        if box:
            rows.append((product["id"], box))
            continue
        include_shared = True
        images = [picture(image) for image in product["images"]]
        rows.append((product["id"], product["title"], product["sku"], images))
    extras = []
    if include_shared and shared["enabled"]:
        extras = [picture(image) for image in shared["images"]]
    snapshot = json.dumps([template, rows, extras], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest(), digests
