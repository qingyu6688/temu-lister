"""妙手专用浏览器。登录由用户自己完成，这里不接触账号密码。"""

import json
import logging
import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from .errors import UnsentError, UserError
from .secrets_store import decrypt, encrypt

HOME_URL = "https://erp.91miaoshou.com/"
TRUSTED_DOMAIN = "91miaoshou.com"
# 优先 Chrome，没有就用 Windows 自带的 Edge，不另外下载浏览器
CHANNELS = ("chrome", "msedge")
PAGE_TIMEOUT_MS = 60_000
LOGIN_COOKIE = "autoLoginToken"
SESSION_SAVE_SECONDS = 10
CLOSE_WAIT_SECONDS = 10
logger = logging.getLogger(__name__)


def is_trusted_url(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and (
        host == TRUSTED_DOMAIN or host.endswith(f".{TRUSTED_DOMAIN}")
    )


class BrowserService:
    """Playwright 的同步接口只能在创建它的线程里用，所以全部操作排队交给同一个线程。"""

    def __init__(self, profile_dir: Path) -> None:
        self._profile_dir = profile_dir
        self._session = SessionBackup(profile_dir.parent / "miaoshou-session.bin")
        self._jobs: queue.Queue[tuple[Callable[[], object], Future] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None

    def open(self, url: str = HOME_URL) -> dict:
        if not is_trusted_url(url):
            raise UserError("只能打开妙手的网页")
        return self.run(lambda: self._open(url))

    def status(self) -> dict:
        if self._thread is None:
            return {"open": False}
        return self.run(lambda: {"open": self._alive()})

    def run[T](self, job: Callable[[], T]) -> T:
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="browser", daemon=True)
                self._thread.start()
        future: Future = Future()
        self._jobs.put((job, future))
        return future.result()

    def ensure_context(self) -> BrowserContext:
        """只能在 run 的任务里调用。"""
        if self._alive() and self._context:
            return self._context
        self._profile_dir.mkdir(parents=True, exist_ok=True)
        if self._playwright is None:
            self._playwright = sync_playwright().start()
        for channel in CHANNELS:
            try:
                self._context = self._playwright.chromium.launch_persistent_context(
                    str(self._profile_dir), channel=channel, headless=False, no_viewport=True
                )
                self._context.set_default_timeout(PAGE_TIMEOUT_MS)
                self._session.restore(self._context)
                return self._context
            except PlaywrightError as exc:
                logger.warning("启动 %s 失败：%s", channel, exc)
        raise UnsentError("没能打开浏览器。请确认装有 Chrome 或 Edge，并关闭之前打开的妙手窗口")

    def close(self) -> None:
        if self._thread is None:
            return
        self._jobs.put(None)
        self._thread.join(timeout=CLOSE_WAIT_SECONDS)

    def _open(self, url: str) -> dict:
        context = self.ensure_context()
        page: Page = context.pages[0] if context.pages else context.new_page()
        page.goto(url, wait_until="domcontentloaded")
        page.bring_to_front()
        return {"open": True}

    def _alive(self) -> bool:
        # 用户手动关掉窗口后，页面列表会变空
        return self._context is not None and len(self._context.pages) > 0

    def _work(self) -> None:
        while True:
            try:
                item = self._jobs.get(timeout=SESSION_SAVE_SECONDS)
            except queue.Empty:
                self._save_session()
                continue
            if item is None:
                break
            job, future = item
            try:
                future.set_result(job())
            except UserError as exc:
                future.set_exception(exc)
            except PlaywrightError as exc:
                logger.exception("浏览器操作失败")
                error = UserError("浏览器操作失败，请重新打开妙手窗口再试")
                error.__cause__ = exc
                future.set_exception(error)
            except Exception as exc:
                future.set_exception(exc)
            self._save_session()
        self._save_session()
        try:
            if self._context:
                self._context.close()
            if self._playwright:
                self._playwright.stop()
        except PlaywrightError:
            logger.warning("关闭浏览器时出错", exc_info=True)

    def _save_session(self) -> None:
        try:
            # 用户可能正在窗口里登录，先让 Playwright 处理积压的事件，再判断窗口是否还在
            if self._context and self._context.pages:
                self._context.pages[0].wait_for_timeout(1)
            if self._alive() and self._context:
                self._session.save(self._context)
        except PlaywrightError:
            logger.info("保存妙手登录状态时浏览器已关闭")


class SessionBackup:
    """妙手登录信息的加密备份。

    妙手的自动登录凭证每用一次就换新。浏览器关闭时，新凭证可能还没写进它自己的资料目录，
    下次启动就掉登录，所以另存一份。用 DPAPI 加密，只有当前 Windows 用户能解开。
    """

    def __init__(self, file: Path) -> None:
        self._file = file
        self._saved = ""

    def save(self, context: BrowserContext) -> None:
        cookies = context.cookies(HOME_URL)
        if _login_expiry(cookies) == 0:
            # 没登录就不覆盖；登录失效时旧备份也不会更糟
            return
        text = json.dumps(cookies)
        if text != self._saved:
            self._file.write_text(encrypt(text), encoding="ascii")
            self._saved = text

    def restore(self, context: BrowserContext) -> None:
        try:
            cookies = json.loads(decrypt(self._file.read_text(encoding="ascii")))
        except FileNotFoundError:
            return
        except (UserError, ValueError):
            logger.warning("妙手登录备份无法读取，忽略")
            return
        # 凭证有效期固定，过期时间更晚的就是更新的
        if _login_expiry(cookies) >= _login_expiry(context.cookies(HOME_URL)):
            context.add_cookies(cookies)


def _login_expiry(cookies: list) -> float:
    return next((cookie["expires"] for cookie in cookies if cookie["name"] == LOGIN_COOKIE), 0)
