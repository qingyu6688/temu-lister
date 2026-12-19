"""商品导入和历史任务按相同的目录规则识别同一款。"""

import os
from pathlib import Path

from .errors import UserError


def input_folder(path: str) -> Path:
    """空路径不能交给 Path，否则会误读后端工作目录。"""
    raw = path.strip().strip('"').strip()
    if not raw:
        raise UserError("请选择图片文件夹")
    try:
        return Path(canonical_folder(raw))
    except (OSError, ValueError, RuntimeError) as exc:
        raise UserError("文件夹路径无效，请重新选择") from exc


def canonical_folder(path: str | Path) -> str:
    """保存真实绝对路径，消除相对路径、上级目录和目录链接造成的别名。"""
    return str(Path(path).resolve(strict=False))


def folder_key(path: str | Path) -> str:
    """保留原路径用于读写文件，比较时统一 Windows 大小写和长路径前缀。"""
    key = os.path.normcase(canonical_folder(path))
    if key.startswith("\\\\?\\unc\\"):
        return "\\\\" + key[8:]
    if key.startswith("\\\\?\\") and key[5:7] == ":\\":
        return key[4:]
    return key
