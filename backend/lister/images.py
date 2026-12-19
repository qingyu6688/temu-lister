"""图片读取和缩略图。只读原图，缩略图写在数据目录。"""

import base64
import hashlib
import io
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from PIL import Image, ImageOps

from .errors import UserError

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
THUMB_SIZES = {"small": 160, "large": 640}
THUMB_QUALITY = 82
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImageInfo:
    path: Path
    width: int
    height: int
    size_bytes: int
    digest: str = ""


def is_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_SUFFIXES and path.is_file()


def probe(path: Path, *, fingerprint: bool = False, decode: bool = False) -> ImageInfo:
    """读取尺寸；文件损坏时抛 UserError。"""
    try:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest() if fingerprint else ""
            stream.seek(0, 2)
            size = stream.tell()
            stream.seek(0)
            with Image.open(stream) as image:
                width, height = image.size
                if decode:
                    image.load()
        return ImageInfo(path, width, height, size, digest)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise UserError(f"无法读取图片 {path.name}") from exc


def thumbnail_data_url(source: Path, cache_dir: Path, size: str) -> str:
    if size not in THUMB_SIZES:
        raise UserError("不支持的缩略图尺寸")
    try:
        # 同名替换可能同时保留文件大小和时间戳，必须用实际图像区分缓存。
        with source.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            cached = cache_dir / f"{digest}-{size}.webp"
            try:
                content = cached.read_bytes()
            except FileNotFoundError:
                stream.seek(0)
                content = _render(stream, THUMB_SIZES[size])
                _cache_thumbnail(cached, content)
    except FileNotFoundError as exc:
        raise UserError(f"图片已被移动或删除：{source.name}") from exc
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise UserError(f"无法读取图片 {source.name}") from exc
    return "data:image/webp;base64," + base64.b64encode(content).decode("ascii")


def _cache_thumbnail(cached: Path, content: bytes) -> None:
    # 多个窗口区域可能同时请求同一张图，不能让读者看到写到一半的文件。
    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cached.parent, delete_on_close=False) as temp:
            temp.write(content)
            temp.close()
            Path(temp.name).replace(cached)
    except OSError:
        logger.warning("缩略图缓存写入失败，继续显示本次结果", exc_info=True)


def _render(stream: BinaryIO, edge: int) -> bytes:
    with Image.open(stream) as image:
        image.draft("RGB", (edge, edge))
        fixed = ImageOps.exif_transpose(image)
        fixed.thumbnail((edge, edge))
        mode = "RGBA" if fixed.mode in ("RGBA", "LA", "P") else "RGB"
        buffer = io.BytesIO()
        fixed.convert(mode).save(buffer, "WEBP", quality=THUMB_QUALITY)
        return buffer.getvalue()
