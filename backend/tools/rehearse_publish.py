"""新款直发演练：用正式代码在真实妙手页面走完整流程，但不产生任何商品或发布任务。

妙手改版后先跑这个，再发真实商品。在 backend 目录执行：
    .venv/Scripts/python.exe tools/rehearse_publish.py 店铺名 站点名 图片目录 [字段=值 ...]
字段：shopTemplate productTemplate skuTemplate freightTemplate warehouse sizeChart madeIn stock
      fakeWarehouse=1 时用假的仓库数据，用于店铺授权失效时演练后面的步骤
      browserDir=目录 指定专用浏览器资料目录，默认用正式数据目录里的

只有图片会真实上传到妙手图片空间。创建、保存配置、发布三个接口返回假结果，其余写请求全部拦截。
"""

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import BrowserContext, Request, Route

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lister.browser import BrowserService  # noqa: E402
from lister.database import default_data_dir  # noqa: E402
from lister.direct_publish import DirectRequest, MiaoshouPagePublisher  # noqa: E402
from lister.errors import UserError  # noqa: E402
from lister.images import is_image  # noqa: E402
from lister.importer import natural_key  # noqa: E402
from lister.miaoshou_page import is_read_action  # noqa: E402

FAKE_BOX_ID = "900000001"
FAKED_ACTIONS = {"createCollectBoxItem", "saveSettingList", "saveMoveCollectTask"}
UPLOAD_ACTIONS = {"notifyUploadFinished"}
TEMPLATE_FIELDS = (
    "shopTemplate",
    "productTemplate",
    "skuTemplate",
    "freightTemplate",
    "warehouse",
    "sizeChart",
    "madeIn",
    "stock",
)


class Rehearsal:
    def __init__(self, site_name: str, fake_warehouse: str) -> None:
        self._site_name = site_name
        self._fake_warehouse = fake_warehouse
        self.faked: dict[str, str] = {}

    def install(self, context: BrowserContext) -> None:
        context.route("**/*", self._handle)

    def _handle(self, route: Route) -> None:
        request = route.request
        action = request.url.split("?")[0].rsplit("/", 1)[-1]
        if action in FAKED_ACTIONS:
            self.faked[action] = request.post_data or ""
            body = {"result": "success", "code": "success", "collectBoxDetailId": FAKE_BOX_ID}
            route.fulfill(content_type="application/json", body=json.dumps(body))
        elif action == "getShopWarehouse" and self._fake_warehouse:
            self._fulfill_warehouse(route)
        elif request.method == "GET" or is_read_action(action) or _is_upload(request, action):
            route.continue_()
        else:
            route.abort()

    def _fulfill_warehouse(self, route: Route) -> None:
        params = parse_qs(urlsplit(route.request.url).query)
        shop_id = next((v[0] for k, v in params.items() if k.startswith("shopId")), "")
        warehouse = {
            "warehouseId": "REHEARSAL",
            "warehouseName": self._fake_warehouse,
            "site": "US",
            "siteName": self._site_name,
            "shopId": shop_id,
            "warehouseDisable": "0",
            "managementType": None,
        }
        body = {"result": "success", "shopIdAndWarehouseListMap": {shop_id: [warehouse]}}
        route.fulfill(content_type="application/json", body=json.dumps(body))


def _is_upload(request: Request, action: str) -> bool:
    to_temp_dir = request.method == "PUT" and ".aliyuncs.com/temp_dir/" in request.url
    return action in UPLOAD_ACTIONS or to_temp_dir or request.method == "OPTIONS"


def main() -> int:
    shop_name, site_name, folder, *pairs = sys.argv[1:]
    options = dict(pair.split("=", 1) for pair in pairs)
    template = {
        "shopName": shop_name,
        "siteName": site_name,
        **{field: options.get(field, "") for field in TEMPLATE_FIELDS},
    }
    rehearsal = Rehearsal(site_name, template["warehouse"] if options.get("fakeWarehouse") else "")
    images = [path for path in Path(folder).iterdir() if is_image(path)]
    images.sort(key=lambda path: natural_key(path.name))
    browser = BrowserService(Path(options.get("browserDir") or default_data_dir() / "browser"))
    try:
        browser.run(lambda: rehearsal.install(browser.ensure_context()))
        request = DirectRequest("Rehearsal item, do not publish", "REHEARSAL-1", template, images)
        box_id = MiaoshouPagePublisher(browser).publish(request)
    except UserError as exc:
        print(f"演练没有通过：{exc}")
        return 1
    finally:
        browser.close()
        print(f"拦下并模拟的接口：{'、'.join(rehearsal.faked) or '无'}")
    print(f"演练通过，没有产生真实商品。采集箱 ID {box_id} 是假的")
    _print_payload(rehearsal.faked)
    return 0


def _print_payload(faked: dict[str, str]) -> None:
    item = json.loads(parse_qs(faked["createCollectBoxItem"])["siteCollectItemInfo"][0])
    print(f"标题：{item['title']}；货号：{item['itemNum']}；站点：{item['publishSiteList']}")
    print(f"轮播图 {len(item['imgUrls'])} 张，SKU {len(item['skuMap'])} 个")
    for sku in item["skuMap"].values():
        stock = sku["shopIdAndSiteAndWarehouseIdAndStockMap"]
        preview = "有" if sku["imgUrl"] else "没有"
        print(f"  {sku['itemNum']}：申报价 {sku['price']}，库存 {stock}，{preview}预览图")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
