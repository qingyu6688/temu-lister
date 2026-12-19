"""扫描「总目录 / 款式 / 图片」。这里只读文件，不碰数据库。"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import UserError
from .images import ImageInfo, is_image, probe
from .paths import canonical_folder, folder_key
from .titles import read_title_file


@dataclass
class StyleFolder:
    path: Path
    title: str
    images: list[ImageInfo]
    csv_title: str = ""
    incomplete: bool = False


@dataclass
class ScanResult:
    folders: list[StyleFolder] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def natural_key(name: str) -> tuple[list[tuple[int, int, str]], str, str]:
    """数字相同的 2.jpg 与 02.jpg 也要有固定次序，反复应用同一序号才不会换图。"""
    parts = [
        (0, int(part), "") if part.isdecimal() else (1, 0, part)
        for part in re.split(r"(\d+)", name.lower())
        if part
    ]
    return parts, name.lower(), name


def read_images(folder: Path, *, fingerprint: bool = False) -> tuple[list[ImageInfo], list[str]]:
    """按自然顺序读取文件夹里的图片，损坏的跳过并给出提示。"""
    images: list[ImageInfo] = []
    warnings: list[str] = []
    files = sorted((p for p in folder.iterdir() if is_image(p)), key=lambda p: natural_key(p.name))
    for file in files:
        try:
            images.append(probe(file, fingerprint=fingerprint))
        except UserError as exc:
            warnings.append(f"{folder.name}：{exc}，已跳过")
    return images, warnings


def scan(root: Path, csv_titles: dict[str, str] | None = None) -> ScanResult:
    """同一款两处都有标题时以 title.txt 为准，CSV 只补缺。"""
    if not root.is_dir():
        raise UserError("目录不存在，请重新选择")
    result = ScanResult()
    try:
        children = sorted(
            (p for p in root.iterdir() if p.is_dir()), key=lambda p: natural_key(p.name)
        )
        seen: set[str] = set()
        for child in children:
            folder = Path(canonical_folder(child))
            key = folder_key(folder)
            if key in seen:
                result.warnings.append(f"{child.name}：指向已导入的同一目录，已跳过")
                continue
            seen.add(key)
            _scan_style(folder, csv_titles or {}, result)
        if not result.folders:
            if any(is_image(p) for p in root.iterdir()):
                raise UserError("这里直接放着图片。请选择上一级总目录，每个款式单独一个文件夹")
            raise UserError("没有找到含图片的款式文件夹，支持 jpg、png、webp")
    except OSError as exc:
        raise UserError("目录读取失败，请检查访问权限") from exc
    return result


def _scan_style(folder: Path, csv_titles: dict[str, str], result: ScanResult) -> None:
    images, warnings = read_images(folder, fingerprint=True)
    result.warnings.extend(warnings)
    if not images:
        result.warnings.append(f"{folder.name}：没有可用图片，已跳过")
        return
    title = ""
    incomplete = bool(warnings)
    try:
        title = read_title_file(folder)
    except UserError as exc:
        incomplete = True
        result.warnings.append(str(exc))
    fallback = "" if title else csv_titles.get(folder.name.lower(), "")
    result.folders.append(StyleFolder(folder, title or fallback, images, fallback, incomplete))
