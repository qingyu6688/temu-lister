"""图片读取和缩略图。只读原图，缩略图写在数据目录。"""

import base64
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from .errors import UserError

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
THUMB_SIZES = {"small": 160, "large": 640}
THUMB_QUALITY = 82


@dataclass(frozen=True)
class ImageInfo:
    path: Path
    width: int
    height: int
    size_bytes: int


def is_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_SUFFIXES and path.is_file()


def probe(path: Path) -> ImageInfo:
    """读取尺寸；文件损坏时抛 UserError。"""
    try:
        with Image.open(path) as image:
            width, height = image.size
        return ImageInfo(path, width, height, path.stat().st_size)
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise UserError(f"无法读取图片 {path.name}") from exc


def thumbnail_data_url(source: Path, cache_dir: Path, size: str) -> str:
    if size not in THUMB_SIZES:
        raise UserError("不支持的缩略图尺寸")
    try:
        stat = source.stat()
    except OSError as exc:
        raise UserError(f"图片已被移动或删除：{source.name}") from exc
    # 带上修改时间和大小，原图被替换后自动失效
    key = f"{source}|{stat.st_mtime_ns}|{stat.st_size}|{size}"
    cached = cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.webp"
    try:
        content = cached.read_bytes()
    except FileNotFoundError:
        content = _render(source, THUMB_SIZES[size])
        cache_dir.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(content)
    return "data:image/webp;base64," + base64.b64encode(content).decode("ascii")


def _render(source: Path, edge: int) -> bytes:
    try:
        with Image.open(source) as image:
            image.draft("RGB", (edge, edge))
            fixed = ImageOps.exif_transpose(image)
            fixed.thumbnail((edge, edge))
            mode = "RGBA" if fixed.mode in ("RGBA", "LA", "P") else "RGB"
            buffer = io.BytesIO()
            fixed.convert(mode).save(buffer, "WEBP", quality=THUMB_QUALITY)
            return buffer.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise UserError(f"无法读取图片 {source.name}") from exc
