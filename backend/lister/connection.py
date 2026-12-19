"""妙手连接设置。"""

import json
import sqlite3
from collections.abc import Callable

from .database import Database, add_event
from .errors import UnsentError, UserError
from .miaoshou import MiaoshouClient
from .secrets_store import decrypt, encrypt
from .settings import read_setting, write_setting

KEY_NAME = "miaoshou.app_key"
SECRET_NAME = "miaoshou.app_secret"
OPTIONS_NAME = "miaoshou.options"
TEMPLATE_KEY = "publish.template"
DRAFT_KEY = "publish.template.draft"

ClientFactory = Callable[[str, str], MiaoshouClient]


def target_matches(template: dict, options: dict) -> bool:
    """网页按名称选店，只能接受名称唯一且与已保存标识相同的选项。"""
    shops = [s["shopId"] for s in options["shops"] if s["name"] == template["shopName"]]
    sites = [s["site"] for s in options["sites"] if s["name"] == template["siteName"]]
    return shops == [template["shopId"]] and sites == [template["site"]]


def _suspend_template(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (TEMPLATE_KEY,)).fetchone()
    if row:
        template = json.loads(row["value"])
        template.update(shopId="", site="", shopName="", siteName="")
        write_setting(conn, DRAFT_KEY, json.dumps(template, ensure_ascii=False))
        conn.execute("DELETE FROM settings WHERE key = ?", (TEMPLATE_KEY,))
        add_event(conn, "原发布模板已转为草稿，请重新核对店铺和站点")


class ConnectionService:
    def __init__(self, db: Database, make_client: ClientFactory = MiaoshouClient) -> None:
        self._db = db
        self._make_client = make_client

    def get(self) -> dict:
        return {"appKey": self._read(KEY_NAME), "hasSecret": bool(self._read(SECRET_NAME))}

    def save(self, app_key: str, app_secret: str) -> dict:
        key, secret = app_key.strip(), app_secret.strip()
        if not key:
            raise UserError("请填写 AppKey")
        old_key = self._read(KEY_NAME)
        if not secret and key != old_key and old_key:
            raise UserError("更换 AppKey 时请填写对应的 AppSecret")
        if not secret and not self._read(SECRET_NAME):
            raise UserError("请填写 AppSecret")
        values = {KEY_NAME: key}
        if secret:
            values[SECRET_NAME] = encrypt(secret)
        with self._db.transaction() as conn:
            if key != old_key or secret:
                conn.execute("DELETE FROM settings WHERE key = ?", (OPTIONS_NAME,))
                _suspend_template(conn)
            for name, value in values.items():
                write_setting(conn, name, value)
            add_event(conn, "更新妙手连接设置")
        return self.get()

    def test(self) -> dict:
        """读取店铺和站点并缓存，发布模板里选择时不用每次联网。"""
        credentials = self._credentials()
        client = self._client(credentials)
        options = {"shops": client.list_shops(), "sites": client.list_sites()}
        with self._db.transaction() as conn:
            if self._credentials() != credentials:
                raise UserError("连接信息已改变，请重新测试连接")
            template = self._read(TEMPLATE_KEY)
            if template and not target_matches(json.loads(template), options):
                _suspend_template(conn)
            write_setting(conn, OPTIONS_NAME, json.dumps(options, ensure_ascii=False))
        return options

    def options(self) -> dict:
        text = self._read(OPTIONS_NAME)
        return json.loads(text) if text else {"shops": [], "sites": []}

    def client(self) -> MiaoshouClient:
        return self._client(self._credentials())

    def _credentials(self) -> tuple[str, str]:
        rows = self._db.query(
            "SELECT key, value FROM settings WHERE key IN (?, ?)", (KEY_NAME, SECRET_NAME)
        )
        values = {row["key"]: row["value"] for row in rows}
        return values.get(KEY_NAME, ""), values.get(SECRET_NAME, "")

    def _client(self, credentials: tuple[str, str]) -> MiaoshouClient:
        key, secret = credentials
        if not key or not secret:
            raise UnsentError("请先在「连接设置」保存 AppKey 和 AppSecret")
        return self._make_client(key, decrypt(secret))

    def _read(self, name: str) -> str:
        return read_setting(self._db, name)
