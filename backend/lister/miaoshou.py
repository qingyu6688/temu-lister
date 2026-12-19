"""妙手开放平台客户端。会产生远程任务的只有 publish_collect_box。"""

import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta

import httpx

from .errors import RejectedError, UnknownOutcomeError, UnsentError, UserError

BASE_URL = "https://openapi-erp.91miaoshou.com"
TIMEOUT_SECONDS = 20
PAGE_SIZE = 100
MAX_PAGES = 50
SHOP_LIST_PATH = "/open/v1/product/shop/shop/get_shop_list"
_CHOICE = "/open/v1/product/collect_box/pddkj_choice"
SITE_OPTIONS_PATH = f"{_CHOICE}/collect_box/get_publish_site_options"
SITE_ITEM_PATH = f"{_CHOICE}/collect_box/get_site_collect_item_info"
PUBLISH_PATH = f"{_CHOICE}/move_collect/save_move_collect_task"
PUBLISH_RECORDS_PATH = f"{_CHOICE}/move_collect/search_move_collect_list"
# 接口文档规定每页最多 20 条
RECORD_PAGE_SIZE = 20
RECORD_MAX_PAGES = 100
RECORD_DEFAULT_DAYS = 30
PAGE_INTERVAL_SECONDS = 0.3
# Temu 半托在妙手里统一用这个站点值，实际销售站点保存在商品里
PLATFORM_SITE = "PDDKJCHOICE"

_ERROR_HINTS = {
    "appNotFound": "应用不存在或已停用，请检查 AppKey",
    "signInvalid": "签名不通过，请检查 AppSecret",
    "signExpired": "请求已过期，请校准电脑时间",
    "appNoPermission": "应用没有该接口的权限，请在妙手开放平台开通",
    "ipNotInWhitelist": "当前 IP 不在妙手白名单中",
}


# 网关或下游出错时，请求可能已经被处理，不能当作失败
_UNCERTAIN_CODE_PREFIXES = ("upstream", "system", "redis")


def sign(secret: str, path: str, timestamp: int, key: str, body: str) -> str:
    content = f"{secret}{path}{timestamp}{key}{body}{secret}"
    return hmac.new(secret.encode(), content.encode(), hashlib.sha256).hexdigest()


class MiaoshouClient:
    def __init__(self, key: str, secret: str, transport: httpx.BaseTransport | None = None) -> None:
        self._key = key
        self._secret = secret
        self._transport = transport

    def post(self, path: str, payload: dict) -> dict:
        # 签名用的字符串必须和实际发送的字节一致，所以自己序列化，不交给 httpx
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        timestamp = int(time.time())
        headers = {
            "Content-Type": "application/json",
            "x-app-key": self._key,
            "x-timestamp": str(timestamp),
            "x-sign": sign(self._secret, path, timestamp, self._key, body),
        }
        try:
            with httpx.Client(
                base_url=BASE_URL, timeout=TIMEOUT_SECONDS, transport=self._transport
            ) as client:
                response = client.post(path, content=body.encode(), headers=headers)
                data = response.json()
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise UnsentError("连接不上妙手，请检查网络或代理") from exc
        except httpx.TimeoutException as exc:
            raise UnknownOutcomeError("妙手响应超时") from exc
        except httpx.HTTPError as exc:
            raise UnknownOutcomeError("和妙手的连接中断") from exc
        except ValueError as exc:
            raise UnknownOutcomeError("妙手返回了无法识别的内容") from exc
        check_response(response.status_code, data)
        result = data.get("data")
        if result is not None and not isinstance(result, dict):
            raise UnknownOutcomeError("妙手返回的数据格式异常，请核对结果")
        return result or {}

    def list_shops(self) -> list[dict]:
        shops: list[dict] = []
        for page in range(1, MAX_PAGES + 1):
            query = {
                "platform": "pddkjChoice",
                "site": PLATFORM_SITE,
                "pageNo": page,
                "pageSize": PAGE_SIZE,
            }
            batch = self.post(SHOP_LIST_PATH, query).get("shopList") or []
            shops.extend(_to_shop(shop) for shop in batch)
            if len(batch) < PAGE_SIZE:
                break
        return shops

    def list_sites(self) -> list[dict]:
        options = self.post(SITE_OPTIONS_PATH, {}).get("publishSiteOptions") or []
        return [{"site": str(o.get("key", "")), "name": str(o.get("value", ""))} for o in options]

    def get_publish_sites(self, collect_box_id: str) -> list[str]:
        """采集箱商品自己保存的发布站点。发布接口不能另外指定站点，提交前要核对。"""
        data = self.post(SITE_ITEM_PATH, {"detailId": int(collect_box_id)})
        item = data.get("siteCollectItemInfo") or {}
        return [str(site) for site in item.get("publishSiteList") or []]

    def publish_collect_box(self, collect_box_id: str, shop_id: str) -> None:
        """提交真实发布任务。接口只确认受理，不返回任务号。"""
        self.post(
            PUBLISH_PATH,
            {"detailIds": [int(collect_box_id)], "shopIdAndSitesMap": {shop_id: [PLATFORM_SITE]}},
        )

    def list_publish_records(self, since: datetime | None) -> tuple[list[dict], bool]:
        """返回去重后的发布记录，以及需要的范围是否已读完。

        记录按时间倒序，有几千条，只读到 since 之前一天；没有待确认的任务时读最近 30 天。
        """
        oldest = since or datetime.now() - timedelta(days=RECORD_DEFAULT_DAYS)
        cutoff = (oldest - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        records: dict[str, dict] = {}
        for page in range(1, RECORD_MAX_PAGES + 1):
            if page > 1:
                time.sleep(PAGE_INTERVAL_SECONDS)
            query = {"pageNo": page, "pageSize": RECORD_PAGE_SIZE, "filter": {}}
            data = self.post(PUBLISH_RECORDS_PATH, query)
            batch = data.get("moveCollectDetailList")
            if not isinstance(batch, list) or any(
                not isinstance(row, dict)
                or not row.get("moveCollectTaskDetailId")
                or not row.get("gmtCreate")
                or not row.get("shopId")
                for row in batch
            ):
                raise UserError("妙手发布记录缺少关键字段，未完成回查，请稍后重试")
            for record in batch:
                # 翻页期间有新任务插入时，同一条会出现在相邻两页
                records[str(record.get("moveCollectTaskDetailId", ""))] = record
            times = [str(record.get("gmtCreate") or "") for record in batch]
            if len(batch) < RECORD_PAGE_SIZE or max(times) < cutoff:
                return list(records.values()), True
        return list(records.values()), False


def _to_shop(shop: dict) -> dict:
    return {
        "shopId": str(shop.get("shopId", "")),
        "name": shop.get("shopNick") or shop.get("platformShopName") or "未命名店铺",
        "siteName": shop.get("siteName") or "",
        "status": shop.get("status") or "",
        "expiresAt": shop.get("gmtExpire") or "",
    }


def check_response(status: int, data: object) -> None:
    """只有正常响应中的明确业务拒绝才可重试，网关错误不能视为未提交。"""
    if not 200 <= status < 300 or not isinstance(data, dict):
        raise UnknownOutcomeError("妙手返回状态异常，无法确认操作结果，请先回查")
    if data.get("result") == "success":
        return
    detail = [data.get(key) for key in ("code", "reason", "message")]
    if data.get("result") != "fail" or not any(
        isinstance(value, str) and value.strip() for value in detail
    ):
        raise UnknownOutcomeError("妙手没有返回明确结果，请先回查")
    raise _to_error(data)


def _to_error(data: dict) -> UserError:
    code = str(data.get("code") or "")
    message = _describe_failure(data)
    failure = " ".join(str(data.get(k) or "") for k in ("code", "message", "reason")).lower()
    if code.lower().startswith(_UNCERTAIN_CODE_PREFIXES) or any(
        word in failure for word in ("timeout", "timed out", "gateway", "超时", "网关异常")
    ):
        return UnknownOutcomeError(message)
    if "RateLimit" in code:
        return UnsentError(message)
    return RejectedError(message)


def _describe_failure(data: dict) -> str:
    code = str(data.get("code") or "")
    if code in _ERROR_HINTS:
        return _ERROR_HINTS[code]
    if "RateLimit" in code:
        return "请求太频繁，请稍后再试"
    # 接入说明里叫 message，各接口文档里叫 reason，两个都认
    return f"妙手返回错误：{data.get('message') or data.get('reason') or code or '未知原因'}"
