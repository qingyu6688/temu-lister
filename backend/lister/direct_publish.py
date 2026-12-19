"""新款网页直发：在妙手「创建产品」页套用模板、上传图片，再创建并发布。"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from playwright.sync_api import Error as PlaywrightError

from .browser import BrowserService
from .errors import UnknownOutcomeError, UnsentError
from .miaoshou_page import ProductEditor, block_writes


@dataclass(frozen=True)
class DirectRequest:
    title: str
    sku: str
    template: dict
    # 顺序就是妙手里的轮播顺序，第一张同时用作 SKU 预览图
    images: list[Path]
    # 正式队列在此保存采集箱回执。独立演练没有本地任务。
    on_created: Callable[[str], None] | None = None
    digests: dict[Path, str] | None = None


class DirectPublisher(Protocol):
    def publish(self, request: DirectRequest) -> str:
        """提交并返回采集箱 ID；失败时抛 SubmissionError 的子类。"""
        ...


# 这些由每款商品自己提供，检查模板时为空是正常的
_FILLED_PER_PRODUCT = {"产品标题", "英语标题", "产品轮播图", "产品素材图"}


class MiaoshouPagePublisher:
    def __init__(self, browser: BrowserService) -> None:
        self._browser = browser

    def publish(self, request: DirectRequest) -> str:
        return self._browser.run(lambda: self._publish(request))

    def check_template(self, template: dict) -> dict:
        """在妙手空白表单里套用模板，列出还缺的必填项。全程拦截写请求，结束后关闭页面。"""
        return self._browser.run(lambda: self._check(template))

    def _publish(self, request: DirectRequest) -> str:
        page = self._browser.ensure_context().new_page()
        try:
            editor = ProductEditor(page)
            try:
                self._fill(editor, request)
            except PlaywrightError as exc:
                raise UnsentError("填写妙手表单时出错，页面可能改版或没有加载完") from exc
            return self._submit(editor, request)
        finally:
            page.close()

    def _fill(self, editor: ProductEditor, request: DirectRequest) -> None:
        template = request.template
        editor.open()
        apply_template(editor, template)
        editor.fill_texts(request.title, request.sku)
        if editor.stock_is_empty(template.get("stock", "")):
            raise UnsentError("所有规格的库存都是 0，请在发布模板里填写库存")
        editor.verify_target(template["shopName"], template["siteName"])
        if template.get("warehouse"):
            editor.verify_warehouse(template["warehouse"])
        editor.upload_carousel(request.images, request.digests)
        editor.fill_sku_previews()
        editor.verify_target(template["shopName"], template["siteName"])
        if template.get("warehouse"):
            editor.verify_warehouse(template["warehouse"])
        missing = editor.missing_required()
        if missing:
            raise UnsentError(f"妙手表单还缺必填项：{'、'.join(missing)}")
        if editor.stock_is_empty(template.get("stock", "")):
            raise UnsentError("所有规格的库存都是 0，请在发布模板里填写库存")

    def _submit(self, editor: ProductEditor, request: DirectRequest) -> str:
        template = request.template
        collect_box_id = ""
        try:
            collect_box_id = editor.create()
            if request.on_created is not None:
                request.on_created(collect_box_id)
            editor.publish_created(collect_box_id, template["shopName"], template["siteName"])
            return collect_box_id
        except PlaywrightError as exc:
            # 按钮已经点过，页面出错也不能当作没提交
            raise UnknownOutcomeError("提交时页面出错，不确定结果", collect_box_id) from exc

    def _check(self, template: dict) -> dict:
        page = self._browser.ensure_context().new_page()
        try:
            editor = ProductEditor(page)
            editor.open()
            # 打开之后再拦截：重启浏览器后，妙手要先发请求自动恢复登录
            block_writes(page)
            apply_template(editor, template)
            editor.verify_target(template["shopName"], template["siteName"])
            missing = [m for m in editor.missing_required() if m not in _FILLED_PER_PRODUCT]
            sku_count = editor.sku_count()
            if sku_count == 0:
                missing.append("SKU")
            elif editor.stock_is_empty(template.get("stock", "")):
                missing.append("库存")
            return {"missing": missing, "skuCount": sku_count}
        finally:
            page.close()


def apply_template(editor: ProductEditor, template: dict) -> None:
    """先选店铺和站点：运费、仓库等字段选了站点才会出现。没填的项沿用模板里的值。"""
    editor.choose_target(template["shopName"], template["siteName"])
    if template["shopTemplate"]:
        editor.apply_product_template(template["shopTemplate"], "店铺模板")
    if template["productTemplate"]:
        editor.apply_product_template(template["productTemplate"], "产品模板")
    if template["skuTemplate"]:
        editor.apply_sku_template(template["skuTemplate"])
    steps = (
        ("freightTemplate", editor.choose_freight),
        ("warehouse", editor.choose_warehouse),
        ("sizeChart", editor.choose_size_chart),
        ("madeIn", editor.choose_made_in),
    )
    for key, choose in steps:
        if template.get(key):
            choose(template[key])
    if template.get("stock"):
        editor.set_stock(int(template["stock"]))
