"""本机默认主图规则。序号只计算本款按文件名自然排序的有效图片。"""

import json

from .database import Database, add_event
from .errors import UserError
from .importer import StyleFolder
from .settings import read_setting, write_setting
from .validation import CAROUSEL_MAX_IMAGES

COVER_KEY = "products.cover_defaults"
DEFAULT_COVER = {"enabled": False, "position": 1}


def validate_rule(params: dict) -> dict:
    enabled, position = params.get("enabled"), params.get("position")
    if type(enabled) is not bool:
        raise UserError("请明确选择是否开启默认主图")
    if type(position) is not int or not 1 <= position <= CAROUSEL_MAX_IMAGES:
        raise UserError(f"默认主图序号须为 1 至 {CAROUSEL_MAX_IMAGES} 的整数")
    return {"enabled": enabled, "position": position}


def read_defaults(db: Database) -> dict:
    raw = read_setting(db, COVER_KEY)
    if not raw:
        return DEFAULT_COVER.copy()
    try:
        rule = json.loads(raw)
        if isinstance(rule, dict):
            return validate_rule(rule)
    except (ValueError, RecursionError, UserError):
        # 旧设置损坏不应阻止导入，也不能擅自启用自定义主图。
        return DEFAULT_COVER.copy()
    return DEFAULT_COVER.copy()


def save_defaults(db: Database, params: dict) -> dict:
    rule = validate_rule(params)
    label = (
        f"新款默认使用第 {rule['position']} 张主图"
        if rule["enabled"]
        else "已关闭默认主图，新款使用第一张"
    )
    with db.transaction() as conn:
        write_setting(conn, COVER_KEY, json.dumps(rule))
        add_event(conn, label)
    return rule


def choose_new_cover(folder: StyleFolder, position: int, warnings: list[str]) -> None:
    """导入器已排好自然顺序，置顶后保留其他图片的相对位置。"""
    if position > len(folder.images):
        warnings.append(
            f"{folder.path.name}：只有 {len(folder.images)} 张可用商品图，"
            f"不足第 {position} 张，已用第 1 张作为主图"
        )
    elif position > 1:
        folder.images.insert(0, folder.images.pop(position - 1))
