"""标题补缺只能使用确认过的本款首图，不能替换已有的标题文件。"""

import hashlib
import io
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageOps

from .errors import UserError
from .images import IMAGE_SUFFIXES
from .titles import TITLE_FILE_NAME, normalize
from .validation import PREPARING_STATUSES

IMAGE_EDGE = 768
JPEG_QUALITY = 85
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 32_000_000
EXISTING_FILE = "已有 title.txt，保留原文件"
CHANGED = "商品或首图已变化，请重新核对"


@dataclass(frozen=True)
class Cover:
    product_id: int
    folder: Path
    image_id: int
    path: Path
    digest: str


def checked_title(text: str, limit: int) -> str:
    if not isinstance(text, str):
        raise UserError("英文标题格式有误")
    title = normalize(text)
    if not title or len(title) > limit:
        raise UserError(f"标题须为 1 至 {limit} 个字符")
    if not re.search(r"[A-Za-z]", title) or re.search(r"[\u3400-\u9fff]", title):
        raise UserError("请输入英文标题，不要包含中文")
    if any(unicodedata.category(char) in ("Cc", "Cf", "Cs") for char in title):
        raise UserError("标题含有不可见字符，请修改")
    return title


def _checked_folder(folder: Path) -> None:
    if not folder.is_absolute() or folder.resolve(strict=True) != folder or not folder.is_dir():
        raise UserError("款式文件夹已变化，请重新导入")
    if os.path.lexists(folder / TITLE_FILE_NAME):
        raise UserError(EXISTING_FILE)


def inspect_cover(product: dict, expected: Cover | None = None) -> tuple[Cover, bytes]:
    """计划、发送和保存各核对一次，时间戳与文件名相同也要比较内容。"""
    if product.get("reviewPending"):
        raise UserError("请先核对素材，再补英文标题")
    if product["title"].strip():
        raise UserError("已有标题，保留原文")
    if product["collectBoxId"] or product["status"] not in PREPARING_STATUSES:
        raise UserError("仅为准备中的本地商品补标题")
    if not product["images"]:
        raise UserError("没有商品首图")
    folder = Path(product["folderPath"])
    first = product["images"][0]
    path = Path(first["path"])
    try:
        _checked_folder(folder)
        if (
            path.parent != folder
            or path.suffix.lower() not in IMAGE_SUFFIXES
            or path.resolve(strict=True) != path
            or not path.is_file()
        ):
            raise UserError("首图须为本款目录内的图片文件")
        with path.open("rb") as stream:
            content = stream.read(MAX_SOURCE_BYTES + 1)
    except (OSError, ValueError, RuntimeError) as exc:
        raise UserError("无法读取本款目录或首图，请检查源文件") from exc
    if not content or len(content) > MAX_SOURCE_BYTES:
        raise UserError("首图为空或大于 16 MB")
    cover = Cover(product["id"], folder, first["id"], path, hashlib.sha256(content).hexdigest())
    if expected is not None and cover != expected:
        raise UserError(CHANGED)
    if first.get("digest") and cover.digest != first["digest"]:
        raise UserError("首图内容已变化，请先核对素材")
    return cover, content


def thumbnail(content: bytes) -> bytes:
    """只输出缩小后的像素，去掉定位、注释及其他元数据，透明处使用白底。"""
    try:
        with Image.open(io.BytesIO(content), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > MAX_PIXELS:
                raise UserError("首图超过 3200 万像素，请先缩小图片")
            source.draft("RGB", (IMAGE_EDGE, IMAGE_EDGE))
            image = ImageOps.exif_transpose(source)
            image.thumbnail((IMAGE_EDGE, IMAGE_EDGE))
            rgba = image.convert("RGBA")
            canvas = Image.new("RGB", rgba.size, "white")
            canvas.paste(rgba, mask=rgba.getchannel("A"))
            output = io.BytesIO()
            canvas.save(output, format="JPEG", quality=JPEG_QUALITY)
            return output.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise UserError("无法处理首图，请检查图片格式或尺寸") from exc


def create_title(folder: Path, text: str) -> None:
    """在同目录写完整后才创建目标。最后一步仍拒绝覆盖并发出现的文件。"""
    try:
        _checked_folder(folder)
        with NamedTemporaryFile(dir=folder, delete_on_close=False) as stream:
            stream.write((text + "\n").encode("utf-8"))
            stream.close()
            target = folder / TITLE_FILE_NAME
            _checked_folder(folder)
            if os.name == "nt":
                # Windows 的 rename 在目标存在时失败。其他平台用独占创建硬链接。
                os.rename(stream.name, target)
            else:
                os.link(stream.name, target)
    except FileExistsError as exc:
        raise UserError(EXISTING_FILE) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise UserError("无法新建 title.txt，请检查文件夹和写入权限") from exc
