"""标题来源：每款的 title.txt 和导入时选的 CSV。"""

import csv
import io
from pathlib import Path

from .errors import UserError

TITLE_FILE_NAME = "title.txt"
_ENCODINGS = ("utf-8-sig", "gb18030")
_FOLDER_HEADERS = {"folder", "款式", "款式文件夹", "文件夹"}
_TITLE_HEADERS = {"title", "标题", "英文标题", "商品标题"}


def _decode(content: bytes, label: str) -> str:
    for encoding in _ENCODINGS:
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UserError(f"{label} 编码无法识别，请另存为 UTF-8")


def normalize(title: str) -> str:
    return " ".join(title.split())


def read_title_file(folder: Path) -> str:
    file = folder / TITLE_FILE_NAME
    if not file.is_file():
        return ""
    return normalize(_decode(file.read_bytes(), f"{folder.name} 的 title.txt"))


def read_title_csv(path: Path) -> dict[str, str]:
    """返回「小写文件夹名 → 标题」。有表头按列名找，没有表头取前两列。"""
    try:
        text = _decode(path.read_bytes(), path.name)
    except OSError as exc:
        raise UserError("标题 CSV 读取失败，请检查路径") from exc
    rows = [row for row in csv.reader(io.StringIO(text)) if any(cell.strip() for cell in row)]
    if not rows:
        raise UserError("标题 CSV 是空的")
    header = [cell.strip().lower() for cell in rows[0]]
    folder_column = next((i for i, name in enumerate(header) if name in _FOLDER_HEADERS), None)
    title_column = next((i for i, name in enumerate(header) if name in _TITLE_HEADERS), None)
    if folder_column is None and title_column is None:
        folder_column, title_column = 0, 1
    elif folder_column is None or title_column is None:
        raise UserError("标题 CSV 需要「文件夹」和「标题」两列")
    else:
        rows = rows[1:]
    width = max(folder_column, title_column) + 1
    titles = {
        row[folder_column].strip().lower(): normalize(row[title_column])
        for row in rows
        if len(row) >= width
    }
    if not titles:
        raise UserError("标题 CSV 需要「文件夹」和「标题」两列")
    return titles
