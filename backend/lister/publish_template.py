"""引用妙手里已保存的店铺模板：发布到哪家店、哪个站点、用哪个模板。"""

import json

from .connection import ConnectionService
from .database import Database, add_event
from .errors import UserError
from .settings import read_setting, write_setting

TEMPLATE_KEY = "publish.template"
NAME_MAX_LENGTH = 100
NAME_FIELDS = (
    "shopTemplate",
    "productTemplate",
    "skuTemplate",
    "freightTemplate",
    "warehouse",
    "sizeChart",
    "madeIn",
)
STOCK_MAX = 999_999


class PublishTemplateService:
    def __init__(self, db: Database, connection: ConnectionService) -> None:
        self._db = db
        self._connection = connection

    def get(self) -> dict | None:
        text = read_setting(self._db, TEMPLATE_KEY)
        return json.loads(text) if text else None

    def require(self) -> dict:
        template = self.get()
        if template is None:
            raise UserError("请先在「发布模板」里设置店铺、站点和店铺模板名称")
        return template

    def save(self, params: dict) -> dict:
        options = self._connection.options()
        shop = next((s for s in options["shops"] if s["shopId"] == params["shopId"]), None)
        site = next((s for s in options["sites"] if s["site"] == params["site"]), None)
        if shop is None:
            raise UserError("请选择店铺")
        if site is None:
            raise UserError("请选择站点")
        names = {key: str(params.get(key, "")).strip() for key in NAME_FIELDS}
        if not names["shopTemplate"] and not names["productTemplate"]:
            raise UserError("店铺模板和产品模板至少填一个，模板名称要和妙手里的完全一致")
        if any(len(name) > NAME_MAX_LENGTH for name in names.values()):
            raise UserError(f"模板名称不能超过 {NAME_MAX_LENGTH} 个字符")
        template = {
            "shopId": shop["shopId"],
            "shopName": shop["name"],
            "site": site["site"],
            "siteName": site["name"],
            **names,
            "stock": _parse_stock(str(params.get("stock", "")).strip()),
        }
        used = names["shopTemplate"] or names["productTemplate"]
        with self._db.transaction() as conn:
            write_setting(conn, TEMPLATE_KEY, json.dumps(template, ensure_ascii=False))
            add_event(conn, f"设置发布模板：{shop['name']}，{site['name']}，{used}")
        return template


def _parse_stock(text: str) -> str:
    """留空表示沿用 SKU 模板里的库存。"""
    if not text:
        return ""
    if not text.isascii() or not text.isdigit() or not 1 <= int(text) <= STOCK_MAX:
        raise UserError(f"库存要填 1 到 {STOCK_MAX} 的整数，留空则沿用 SKU 模板")
    return str(int(text))
