"""妙手「创建产品」页面的操作。选择器对照 2026-12-19 的线上页面编写。

妙手改版后这里最可能失效。每一步都核对结果，对不上就停下，不带着不确定的内容往下走。
"""

import re
from collections.abc import Callable, Iterable
from pathlib import Path

from playwright.sync_api import Locator, Page, Request, Response, Route
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from .confirmation import verified_picture
from .errors import RejectedError, UnknownOutcomeError, UnsentError
from .miaoshou import check_response

COLLECT_BOX_URL = "https://erp.91miaoshou.com/pddkj_choice/collect_box/items"
EDITOR = ".collect-box-editor-dialog-V2"
STEP_TIMEOUT_MS = 20_000
SETTLE_MS = 800
UPLOAD_TIMEOUT_MS = 90_000
SUBMIT_TIMEOUT_MS = 90_000
CREATE_ACTION = "createCollectBoxItem"
PUBLISH_ACTION = "saveMoveCollectTask"
# 检查模板时只放行读取类请求，其余提交一律拦下，保证不会留下任何数据
# rematch、rebuild 是套用模板时在服务端换算表单内容，不保存
_READ_ACTION = re.compile(
    r"(get|search|list|query|check|rematchCollectItemInfo$|rebuildCollectItemInfoBySkuTemplate$)"
)

_MISSING_REQUIRED_JS = """
(editor) => [...editor.querySelectorAll('.jx-form-item.is-required')]
  .filter((item) => item.getBoundingClientRect().width > 0)
  .filter((item) => !item.parentElement.closest('.jx-form-item.is-required'))
  .filter((item) => {
    const controls = [...item.querySelectorAll('input, textarea')];
    const checked = controls.some((c) => ['checkbox', 'radio'].includes(c.type) && c.checked);
    const typed = controls.some(
      (c) => !['checkbox', 'radio', 'file', 'hidden'].includes(c.type) && c.value.trim() !== '');
    const picked = [...item.querySelectorAll('.jx-select__selected-item, .jx-tag')]
      .some((e) => e.innerText.trim() !== '' && !e.classList.contains('is-transparent')
        && !e.querySelector('.is-transparent') && !/^请选择/.test(e.innerText.trim()));
    return !(checked || typed || picked);
  })
  .map((item) => (item.querySelector('.jx-form-item__label')?.innerText || '')
    .split('\\n')[0].replace(/[:：]/g, '').trim())
  .filter(Boolean)
"""


_STOCK_VALUES_JS = """
(editor) => {
  const table = [...editor.querySelectorAll('.pro-virtual-table')].pop();
  if (!table) return [];
  const heads = [...table.querySelectorAll('[class*=header-cell]')];
  const index = heads.findIndex((head) => head.innerText.trim().startsWith('库存'));
  if (index < 0) return [];
  return [...table.querySelectorAll('.pro-virtual-table__row-body')].map((row) => {
    const cells = [...row.children].filter((cell) => cell.offsetWidth > 0);
    return cells[index]?.querySelector('input')?.value.trim() ?? '';
  });
}
"""


def is_read_action(action: str) -> bool:
    return bool(_READ_ACTION.match(action))


def block_writes(page: Page) -> None:
    def handle(route: Route) -> None:
        request = route.request
        action = request.url.split("?")[0].rsplit("/", 1)[-1]
        is_write = request.method != "GET" and not is_read_action(action)
        if is_write and "91miaoshou.com" in request.url:
            route.abort()
        else:
            route.continue_()

    page.route("**/*", handle)


class ProductEditor:
    """一次「创建产品」表单。"""

    def __init__(self, page: Page) -> None:
        self._page = page
        self._form = page.locator(EDITOR)

    def open(self) -> None:
        self._page.goto(COLLECT_BOX_URL, wait_until="domcontentloaded")
        button = self._page.get_by_role("button", name="创建产品", exact=True)
        try:
            button.wait_for(timeout=STEP_TIMEOUT_MS)
        except PlaywrightTimeout as exc:
            raise UnsentError("妙手还没登录或登录已过期，请先在妙手窗口登录") from exc
        button.click()
        self._form.wait_for(timeout=STEP_TIMEOUT_MS)
        self._settle()

    def choose_target(self, shop_name: str, site_name: str) -> None:
        self._choose_shop(shop_name)
        self._choose_site(site_name)
        self.verify_target(shop_name, site_name)

    def verify_target(self, shop_name: str, site_name: str) -> None:
        """套用模板可能改动店铺和站点，提交前必须再核对一次。"""
        shops, sites = self._selected_shops(), self._selected_sites()
        if shops != [shop_name]:
            raise UnsentError(f"妙手页面选中了店铺「{_join(shops)}」，目标是「{shop_name}」")
        if sites != [site_name]:
            raise UnsentError(f"妙手页面选中了站点「{_join(sites)}」，目标是「{site_name}」")

    def apply_product_template(self, name: str, kind: str) -> None:
        """kind 是弹层里的页签名：「店铺模板」或「产品模板」。"""
        popup = self._open_dropdown("引用模板")
        popup.get_by_text(kind, exact=True).click()
        self._settle()
        self._pick_template(popup, name, kind)
        confirm = self._page.locator(".jx-message-box:visible").filter(has_text="引用此模板")
        confirm.get_by_role("button", name="确定", exact=True).click()
        self._wait_category(name)

    def apply_sku_template(self, name: str) -> None:
        self._pick_template(self._open_dropdown("引用SKU模板"), name, "SKU 模板")
        dialog = self._page.locator(".jx-dialog:visible").filter(has_text="引用方式")
        dialog.get_by_text("直接以模板内容覆盖").click()
        # 同规格数的模板也可能改价，不能靠行数变化推断已经套用成功。
        try:
            with self._page.expect_response(
                lambda r: r.url.split("?")[0].endswith("/rebuildCollectItemInfoBySkuTemplate"),
                timeout=STEP_TIMEOUT_MS,
            ) as result:
                dialog.get_by_role("button", name="确定", exact=True).click()
            response = result.value
            body = response.json()
        except (PlaywrightTimeout, ValueError) as exc:
            raise UnsentError("没有收到 SKU 模板应用回执，请核对规格和价格") from exc
        if not response.ok or not isinstance(body, dict) or body.get("result") != "success":
            raise UnsentError("SKU 模板应用失败，请在妙手核对该模板")
        self._settle()
        if not self._wait_until(lambda: self.sku_count() > 0):
            raise UnsentError("SKU 模板没有带出规格，请在妙手检查")

    def choose_freight(self, name: str) -> None:
        self._pick_option(self._item("运费模板"), name, "运费模板")

    def choose_warehouse(self, name: str) -> None:
        """仓库分两级：先是仓库类型，展开后才是具体仓库。"""
        if self._selected_warehouses():
            self.verify_warehouse(name)
            return
        self._item("发货仓库").locator(".jx-cascader__search-input").click()
        self._settle()
        menus = self._page.locator(".jx-cascader-menu:visible")
        types = menus.first.locator(".jx-cascader-node")
        self._appears(types)
        for index in range(types.count()):
            types.nth(index).locator(".jx-cascader-node__label").click()
            self._settle()
            target = menus.last.locator(".jx-cascader-node").filter(has_text=_exact(name))
            if target.count():
                self._require_unique(target, "发货仓库")
                checkbox = target.locator(".jx-checkbox")
                if "is-checked" not in (checkbox.get_attribute("class") or "").split():
                    checkbox.click()
                self._close_popup()
                self.verify_warehouse(name)
                return
        raise UnsentError(f"发货仓库里没有「{name}」。店铺授权过期时仓库会是空的，请到妙手检查")

    def _selected_warehouses(self) -> list[str]:
        tags = self._item("发货仓库").locator(".jx-tag:visible").all_inner_texts()
        return [tag.rsplit(" / ", 1)[-1].strip() for tag in tags if tag.strip()]

    def verify_warehouse(self, name: str) -> None:
        if self._selected_warehouses() != [name]:
            raise UnsentError(f"未能确认发货仓库为「{name}」，请核对妙手模板的预选仓库")

    def choose_size_chart(self, name: str) -> None:
        self._pick_option(self._item("尺码表"), name, "尺码表")

    def choose_made_in(self, name: str) -> None:
        item = self._item("制造地点")
        if name in [tag.strip() for tag in item.locator(".jx-tag").all_inner_texts()]:
            return
        item.locator(".jx-cascader__search-input").click()
        option = self._page.locator(".jx-cascader-node:visible").filter(has_text=_exact(name))
        if not self._appears(option):
            raise UnsentError(f"制造地点里没有「{name}」")
        self._require_unique(option, "制造地点")
        option.click()
        self._close_popup()

    def set_stock(self, stock: int) -> None:
        """所有规格、所有已选仓库统一设为同一个数量。"""
        self._open_column_menu("库存")
        dialog = self._page.locator(".jx-dialog:visible").filter(has_text="批量修改库存")
        dialog.locator("input[type=text]").nth(1).fill(str(stock))
        dialog.get_by_role("button", name="应用", exact=True).click()
        self._settle()
        dialog.get_by_role("button", name="确定", exact=True).click()
        self._settle()

    def upload_carousel(self, images: list[Path], digests: dict[Path, str] | None = None) -> None:
        """逐张上传，保证妙手里的顺序和本地一致。"""
        for count, image in enumerate(images, 1):
            self._form.get_by_text("上传图片", exact=True).first.click()
            popup = self._page.locator(".jx-popper:visible").filter(has_text="本地上传").last
            chooser = popup.locator("input[type=file]")
            if digests is None:
                # 独立演练没有本地发布计划。
                chooser.set_input_files(str(image))
            else:
                data = verified_picture(image, digests.get(image, ""))
                mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
                chooser.set_input_files({"name": image.name, "mimeType": mime, "buffer": data})
            uploaded = self._wait_until(
                lambda expected=count: self._carousel_count() == expected, UPLOAD_TIMEOUT_MS
            )
            if not uploaded:
                raise UnsentError(f"图片 {image.name} 上传失败，请检查网络或图片要求")
            self._close_popup()

    def fill_sku_previews(self) -> None:
        """用轮播第一张作为所有 SKU 的预览图。"""
        table = self._form.locator(".pro-virtual-table").last
        select_all = table.locator("[class*=header] .jx-checkbox").first
        if "is-checked" not in (select_all.get_attribute("class") or ""):
            select_all.click()
        self._open_column_menu("预览图")
        self._page.locator(".jx-popper:visible").get_by_text("一键填充", exact=True).click()
        dialog = self._page.locator(".jx-dialog:visible").filter(has_text="填充规则")
        dialog.get_by_text("使用轮播图第一张填充预览图").click()
        dialog.get_by_role("button", name="确定", exact=True).click()
        self._settle(2)

    def create(self) -> str:
        """点「创建并发布」，返回新建的采集箱 ID。这一步还没有提交发布。"""
        button = self._form.get_by_role("button", name="创建并发布", exact=True)
        data = self._submit(button, CREATE_ACTION)
        if data is None:
            raise UnsentError(f"妙手没有接受表单：{_join(self._form_errors())}")
        collect_box_id = str(data.get("collectBoxDetailId") or "")
        if not collect_box_id:
            raise UnknownOutcomeError("妙手创建了商品但没有返回采集箱 ID，请到采集箱核对")
        return collect_box_id

    def publish_created(self, collect_box_id: str, shop_name: str, site_name: str) -> None:
        """在随后弹出的「发布产品」窗口里核对并提交。"""
        dialog = self._page.locator(".jx-dialog:visible").filter(has_text="选择发布店铺")
        if not self._appears(dialog):
            raise RejectedError("商品已存入采集箱，但没有出现发布窗口", collect_box_id)
        self._settle(2)
        problem = self._check_publish_dialog(dialog, shop_name, site_name)
        if problem:
            raise RejectedError(f"商品已存入采集箱，没有提交发布：{problem}", collect_box_id)
        button = dialog.get_by_role("button", name="发布到选中店铺", exact=True)
        try:
            data = self._submit(button, PUBLISH_ACTION)
        except (RejectedError, UnknownOutcomeError) as exc:
            exc.collect_box_id = collect_box_id
            raise
        if data is None:
            raise RejectedError("商品已存入采集箱，但妙手没有提交发布", collect_box_id)

    def fill_texts(self, title: str, sku: str) -> None:
        values = {"产品标题": title, "英语标题": title, "主货号": sku}
        for label, value in values.items():
            field = self._item(label).locator("input[type=text]").first
            field.fill(value)
            if field.input_value() != value:
                raise UnsentError(f"「{label}」没有填进去，妙手页面可能改版了")

    def sku_count(self) -> int:
        match = re.search(r"SKU列表\s*[（(]\s*(\d+)\s*个", self._form.inner_text())
        return int(match.group(1)) if match else 0

    def missing_required(self) -> list[str]:
        return list(dict.fromkeys(self._form.evaluate(_MISSING_REQUIRED_JS)))

    def stock_is_empty(self, expected: str = "") -> bool:
        """先确认所有行可读且符合配置，留空沿用模板时才接受不同库存。"""
        values = self._form.evaluate(_STOCK_VALUES_JS)
        if (
            not values
            or len(values) != self.sku_count()
            or any(not re.fullmatch(r"[0-9]+", value) for value in values)
        ):
            raise UnsentError("无法核对全部 SKU 库存，请检查店铺授权、发货仓库和规格行")
        if expected and any(int(value) != int(expected) for value in values):
            raise UnsentError("妙手库存与填写的库存不一致，请核对每个 SKU 的库存")
        return all(int(value) == 0 for value in values)

    def _submit(self, button: Locator, action: str) -> dict | None:
        """点击按钮并等待指定接口的结果；页面校验没通过、请求没有发出时返回 None。"""
        sent: list[Request] = []
        received: list[Response] = []

        def matches(url: str) -> bool:
            return url.split("?")[0].endswith(f"/{action}")

        def on_request(request: Request) -> None:
            if matches(request.url):
                sent.append(request)

        def on_response(response: Response) -> None:
            if matches(response.url):
                received.append(response)

        self._page.on("request", on_request)
        self._page.on("response", on_response)
        button.click()
        if not self._wait_until(lambda: bool(sent), STEP_TIMEOUT_MS):
            # 先封住这个接口再确认一次，避免判定「没发出」之后它才发出去
            self._page.route(f"**/{action}*", lambda route: route.abort())
            self._settle()
            if not sent:
                return None
        if not self._wait_until(lambda: bool(received), SUBMIT_TIMEOUT_MS):
            raise UnknownOutcomeError("妙手没有返回结果")
        try:
            data = received[0].json()
        except ValueError as exc:
            raise UnknownOutcomeError("妙手返回了无法识别的内容") from exc
        check_response(received[0].status, data)
        return data

    def _check_publish_dialog(self, dialog: Locator, shop_name: str, site_name: str) -> str:
        checked = dialog.locator("label.jx-checkbox.is-checked").all_inner_texts()
        shops = [text.strip() for text in checked if text.strip() != "全选"]
        if shops != [shop_name]:
            return f"发布窗口勾选的是「{_join(shops)}」，目标是「{shop_name}」"
        text = dialog.inner_text()
        if site_name not in text.split("选择发布店铺")[0]:
            return f"发布窗口里没有站点「{site_name}」"
        timing = dialog.locator("label.jx-radio.is-checked").all_inner_texts()
        if "立即发布" not in [value.strip() for value in timing]:
            return "发布时间不是「立即发布」"
        translations = dialog.locator(
            ".jx-select__selected-item:visible, label.jx-radio.is-checked"
        ).all_inner_texts()
        if "不翻译" not in [value.strip() for value in translations]:
            return "自动翻译不是「不翻译」"
        return ""

    def _form_errors(self) -> list[str]:
        texts = self._form.locator(".jx-form-item__error:visible").all_inner_texts()
        return list(dict.fromkeys(text.strip() for text in texts if text.strip()))

    def _carousel_count(self) -> int:
        header = self._form.locator(".product-pucture-header").first.inner_text()
        match = re.search(r"当前\s*(\d+)", header)
        return int(match.group(1)) if match else 0

    def _open_column_menu(self, column: str) -> None:
        header = self._form.locator("[class*=header-cell]").filter(has_text=column).first
        header.get_by_text("批量", exact=True).click()
        self._settle()

    def _pick_option(self, item: Locator, name: str, label: str) -> None:
        item.locator(".jx-select").last.click()
        option = self._page.locator(".jx-select-dropdown__item:visible").filter(
            has_text=_exact(name)
        )
        if not self._appears(option):
            raise UnsentError(f"{label}里没有「{name}」，请检查名称或在妙手里同步")
        self._require_unique(option, label)
        option.click()
        self._settle()

    def _close_popup(self) -> None:
        """点表单标题栏的空白处收起弹层，Esc 会把整个表单关掉。"""
        self._form.locator(".jx-dialog__header, .jx-tabs__nav-wrap").first.click(
            position={"x": 900, "y": 12}, force=True
        )
        self._settle()

    def _choose_shop(self, name: str) -> None:
        # 页面会记住上次选的店铺，先取消不是目标的
        for shop in self._selected_shops():
            if shop != name:
                tag = self._item("店铺").locator(".jx-tag").filter(has_text=_exact(shop))
                tag.locator(".jx-tag__close").click()
                self._settle()
        if name in self._selected_shops():
            return
        self._item("店铺").locator(".jx-select, .jx-cascader").last.click()
        option = self._page.locator(
            ".jx-select-dropdown__item:visible, .jx-cascader-node:visible"
        ).filter(has_text=_exact(name))
        if not self._appears(option):
            raise UnsentError(f"妙手里找不到店铺「{name}」，可能授权已失效")
        self._require_unique(option, "店铺")
        option.click()
        self._settle(2)

    def _choose_site(self, name: str) -> None:
        boxes = self._item("发布站点").locator("label.jx-checkbox")
        for site in self._selected_sites():
            if site != name:
                boxes.filter(has_text=_exact(site)).click()
                self._settle()
        if name not in self._selected_sites():
            box = boxes.filter(has_text=_exact(name))
            if box.count() != 1:
                raise UnsentError(f"妙手页面没有站点「{name}」")
            box.click()
            self._settle(3)

    def _selected_shops(self) -> list[str]:
        tags = self._item("店铺").locator(".jx-tag").all_inner_texts()
        return list(dict.fromkeys(text.strip() for text in tags if text.strip()))

    def _selected_sites(self) -> list[str]:
        labels = self._item("发布站点").locator("label.jx-checkbox.is-checked").all_inner_texts()
        return [text.strip() for text in labels if text.strip() != "全选"]

    def _item(self, label: str) -> Locator:
        name = self._page.locator(".jx-form-item__label").filter(
            has_text=re.compile(rf"^\s*{re.escape(label)}")
        )
        return self._form.locator(".jx-form-item").filter(has=name).first

    def _open_dropdown(self, name: str) -> Locator:
        self._form.get_by_role("button", name=name).click()
        popup = self._page.locator(".jx-dropdown__popper:visible").last
        popup.locator(".template-dropdown-tip").wait_for(timeout=STEP_TIMEOUT_MS)
        return popup

    def _pick_template(self, popup: Locator, name: str, kind: str) -> None:
        item = popup.locator(".template-item").filter(has_text=_exact(name))
        if not self._appears(item):
            raise UnsentError(f"妙手的{kind}里没有「{name}」，名称要完全一致")
        self._require_unique(item, kind)
        item.click()

    @staticmethod
    def _require_unique(options: Locator, label: str) -> None:
        if options.count() != 1:
            raise UnsentError(f"妙手中有多个同名{label}，请修改名称后再试")

    def _appears(self, locator: Locator) -> bool:
        try:
            locator.first.wait_for(timeout=STEP_TIMEOUT_MS // 2)
        except PlaywrightTimeout:
            return False
        return True

    def _wait_category(self, template: str) -> None:
        """套用模板耗时不固定，以「产品类别」填上为准。"""
        category = self._item("产品类别").locator("input").first
        if not self._wait_until(lambda: bool(category.input_value())):
            raise UnsentError(f"套用「{template}」后没有带出产品类别，请到妙手检查这个模板")
        self._settle(2)

    def _wait_until(self, ready: Callable[[], bool], timeout: int = STEP_TIMEOUT_MS) -> bool:
        for _ in range(timeout // SETTLE_MS):
            if ready():
                return True
            self._settle()
        return False

    def _settle(self, times: int = 1) -> None:
        """页面联动没有明确的完成标志，只能等请求停下来再多留一点时间。"""
        self._page.wait_for_timeout(SETTLE_MS * times)


def _exact(text: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*{re.escape(text)}\s*$")


def _join(values: Iterable[str]) -> str:
    return "、".join(values) or "空"
