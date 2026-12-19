"""妙手连接设置。"""

import json
from collections.abc import Callable

from .database import Database, add_event
from .errors import UnsentError, UserError
from .miaoshou import MiaoshouClient
from .secrets_store import decrypt, encrypt
from .settings import read_setting, write_setting

KEY_NAME = "miaoshou.app_key"
SECRET_NAME = "miaoshou.app_secret"
OPTIONS_NAME = "miaoshou.options"

ClientFactory = Callable[[str, str], MiaoshouClient]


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
        if not secret and not self._read(SECRET_NAME):
            raise UserError("请填写 AppSecret")
        values = {KEY_NAME: key}
        if secret:
            values[SECRET_NAME] = encrypt(secret)
        with self._db.transaction() as conn:
            for name, value in values.items():
                write_setting(conn, name, value)
            add_event(conn, "更新妙手连接设置")
        return self.get()

    def test(self) -> dict:
        """读取店铺和站点并缓存，发布模板里选择时不用每次联网。"""
        client = self.client()
        options = {"shops": client.list_shops(), "sites": client.list_sites()}
        with self._db.transaction() as conn:
            write_setting(conn, OPTIONS_NAME, json.dumps(options, ensure_ascii=False))
        return options

    def options(self) -> dict:
        text = self._read(OPTIONS_NAME)
        return json.loads(text) if text else {"shops": [], "sites": []}

    def client(self) -> MiaoshouClient:
        key, secret = self._read(KEY_NAME), self._read(SECRET_NAME)
        if not key or not secret:
            raise UnsentError("请先在「连接设置」保存 AppKey 和 AppSecret")
        return self._make_client(key, decrypt(secret))

    def _read(self, name: str) -> str:
        return read_setting(self._db, name)
