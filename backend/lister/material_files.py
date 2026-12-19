"""对比单款的本地图片记录与目录内容，不读取通用图，不保存原始图片。"""

import base64
import hashlib
import io
from collections import Counter
from pathlib import Path

from PIL import Image

from .errors import UserError
from .images import THUMB_SIZES, ImageInfo, _render, is_image, probe
from .importer import StyleFolder, natural_key
from .titles import TITLE_FILE_NAME, read_title_file

CHANGED = "素材或商品信息已变化，请重新核对"
PENDING = "素材待核对，请在商品详情中打开「核对素材」"
PREVIEW_MAX_BYTES = 32 * 1024 * 1024
MAX_TITLE_BYTES = 64 * 1024


def _check_path(path: Path) -> None:
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise UserError("源目录或文件指向其他位置，请核对原路径")


def inspect_files(path: Path) -> tuple[StyleFolder, list[str]]:
    issues: list[str] = []
    images: list[ImageInfo] = []
    title = ""
    try:
        _check_path(path)
        files = sorted(
            (p for p in path.iterdir() if is_image(p)), key=lambda p: natural_key(p.name)
        )
        seen: set[str] = set()
        for file in files:
            try:
                _check_path(file)
                if file.name.lower() in seen:
                    raise UserError(f"文件名仅大小写不同，请先修改：{file.name}")
                seen.add(file.name.lower())
                images.append(probe(file, fingerprint=True, decode=True))
            except UserError as exc:
                issues.append(str(exc))
        if not images:
            issues.append("源目录没有可用图片，不能更新本地记录")
        source = path / TITLE_FILE_NAME
        if source.exists() or source.is_symlink():
            _check_path(source)
            if not source.is_file() or source.stat().st_size > MAX_TITLE_BYTES:
                raise UserError("请检查 title.txt 是否为有效的标题文件（最多 64 KB）")
            title = read_title_file(path)
    except UserError as exc:
        issues.append(str(exc))
    except (OSError, ValueError, RuntimeError):
        issues.append("无法完整读取源目录，请检查目录位置与访问权限")
    return StyleFolder(path, title, images), issues


def _size(image: ImageInfo) -> dict:
    return {"width": image.width, "height": image.height, "sizeBytes": image.size_bytes}


def _change(before: ImageInfo, after: ImageInfo | None) -> str:
    if after is None:
        return "removed"
    if _size(before) != _size(after):
        return "replaced"
    if not before.digest:
        return "unknown"
    return "unchanged" if before.digest == after.digest else "replaced"


def differences(previous: list[ImageInfo], current: list[ImageInfo]) -> list[dict]:
    """沿用手排的顺序，新图按自然顺序追加，最后列出将移除的文件。"""
    added = {img.path.name.lower(): img for img in current}
    kept, removed = [], []
    for image in previous:
        after = added.pop(image.path.name.lower(), None)
        row = {
            "name": (after or image).path.name,
            "kind": _change(image, after),
            "before": _size(image),
            "after": _size(after) if after else None,
        }
        (kept if after else removed).append(row)
    for image in added.values():
        kept.append(
            {"name": image.path.name, "kind": "added", "before": None, "after": _size(image)}
        )
    return kept + removed


def describe_changes(images: list[dict], title_changed: bool, legacy: bool) -> str:
    counts = Counter(item["kind"] for item in images)
    labels = {"added": "新增", "replaced": "替换", "removed": "移除"}
    changes = [f"{label} {counts[key]} 张" for key, label in labels.items() if counts[key]]
    if legacy:
        changes.append("首次记录图片摘要")
    if title_changed:
        changes.append("更新英文标题")
    return "，".join(changes)


def verified_thumbnail(image: ImageInfo) -> str:
    """预览只解码已经核对过的字节，不接受界面传来的磁盘路径。"""
    try:
        _check_path(image.path)
        with image.path.open("rb") as stream:
            data = stream.read(PREVIEW_MAX_BYTES + 1)
        if len(data) > PREVIEW_MAX_BYTES:
            raise UserError("图片超过 32 MB，请打开源文件夹查看")
        if hashlib.sha256(data).hexdigest() != image.digest:
            raise UserError(CHANGED)
        content = _render(io.BytesIO(data), THUMB_SIZES["large"])
        return "data:image/webp;base64," + base64.b64encode(content).decode("ascii")
    except (OSError, ValueError, RuntimeError, SyntaxError, Image.DecompressionBombError) as exc:
        raise UserError("图片预览失败，请检查源文件") from exc
