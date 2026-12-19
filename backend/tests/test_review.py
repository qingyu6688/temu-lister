"""使用临时库、模拟接口和页面控件验证提交前后的保护。"""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, Mock

import httpx
import pytest
from conftest import Caller
from PIL import Image
from test_publish import FakeDirect, FakeMiaoshou

from lister.app import Application
from lister.errors import UnknownOutcomeError, UnsentError, UserError
from lister.instance import own_data_dir
from lister.miaoshou import MiaoshouClient, check_response
from lister.miaoshou_page import ProductEditor


@pytest.fixture
def order(tmp_path):
    direct = FakeDirect()
    app = Application(tmp_path / "data", FakeMiaoshou().client, direct, submit_interval=0)
    try:
        call = Caller(app)
        call("connection.save", appKey="k", appSecret="s")
        call("connection.test")
        call("template.save", shopId="7", site="US", productTemplate="挂布")
        style = tmp_path / "styles" / "A"
        style.mkdir(parents=True)
        (style / "title.txt").write_text("Tapestry", encoding="utf8")
        for i in range(3):
            Image.new("RGB", (800, 800)).save(style / f"{i}.jpg")
        call("products.import", path=str(style.parent))
        yield call, call("products.list")[0]["id"], direct
    finally:
        app.close()


def test_account_switch_requires_fresh_test_and_target(order):
    call, item, _ = order
    with pytest.raises(UserError, match="AppSecret"):
        call("connection.save", appKey="new")
    call("connection.save", appKey="new", appSecret="new")
    assert call("connection.options") == {"sites": [], "shops": []}
    assert not call("products.counts")["templateReady"]
    template = call("template.get")
    assert template["productTemplate"] == "挂布" and not template["shopId"]
    call("connection.test")
    with pytest.raises(UserError, match="核对发布模板"):
        call("publish.plan", ids=[item])
    call("template.save", shopId="8", site="US", productTemplate="挂布")
    assert call("publish.plan", ids=[item])["template"]["shopId"] == "8"


def test_changed_shop_list_invalidates_target(order, monkeypatch):
    call, item, _ = order
    monkeypatch.setattr(MiaoshouClient, "list_shops", lambda self: [])
    call("connection.test")
    with pytest.raises(UserError, match="店铺"):
        call("publish.start", ids=[item], shopId="7", site="US")


def test_old_connection_response_does_not_replace_new_options(order, monkeypatch):
    call, _, _ = order

    def changed(self):
        call("connection.save", appKey="new", appSecret="new")
        return []

    monkeypatch.setattr(MiaoshouClient, "list_sites", changed)
    with pytest.raises(UserError, match="连接信息已改变"):
        call("connection.test")
    assert not call("connection.options")["shops"]


@pytest.mark.parametrize("change", ["template", "title", "images"])
def test_changed_plan_does_not_publish(order, change):
    call, item, direct = order
    plan = call("publish.plan", ids=[item])
    if change == "template":
        call("template.save", shopId="7", site="US", productTemplate="新版")
    elif change == "title":
        call("products.update", id=item, title="Changed", sku="New")
    else:
        images = call("products.get", id=item)["images"]
        call("products.reorderImages", id=item, imageIds=[im["id"] for im in reversed(images)])
    with pytest.raises(UserError, match="重新打开确认页"):
        call("publish.start", ids=[item], shopId="7", site="US", planToken=plan["planToken"])
    assert direct.requests == []


def test_fresh_plan_allows_mock_submission(order):
    call, item, direct = order
    token = call("publish.plan", ids=[item])["planToken"]
    call("publish.start", ids=[item], shopId="7", site="US", planToken=token)
    call.app._publish.wait()
    assert len(direct.requests) == 1


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (502, {"result": "fail", "reason": "网关错误"}),
        (200, {}),
        (200, []),
        (200, {"result": "fail", "reason": ["异常"]}),
        (200, {"result": "fail", "message": "请求处理超时"}),
        (200, {"result": "fail", "reason": "Gateway timed out"}),
        (200, {"result": "fail", "code": "upstreamReadTimeout"}),
        (503, {"result": "success"}),
    ],
)
def test_uncertain_response(status, body):
    with pytest.raises(UnknownOutcomeError):
        check_response(status, body)
    remote = httpx.MockTransport(lambda req: httpx.Response(status, json=body))
    with pytest.raises(UnknownOutcomeError):
        MiaoshouClient("k", "s", remote).publish_collect_box("1", "2")


def test_bad_history_is_not_a_complete_search():
    remote = httpx.MockTransport(lambda req: httpx.Response(200, json={"result": "success"}))
    with pytest.raises(UserError, match="未完成回查"):
        MiaoshouClient("k", "s", remote).list_publish_records(None)


def test_second_process_cannot_recover_active_queue(tmp_path):
    def probe():
        reply = subprocess.run(
            [sys.executable, "-m", "lister"],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "LISTER_DATA_DIR": str(tmp_path)},
            input=b'{"id":42,"method":"app.info"}\n',
            capture_output=True,
            timeout=15,
            check=True,
        )
        return json.loads(reply.stdout)

    with own_data_dir(tmp_path):
        conflict = probe()
        assert not conflict["ok"] and "数据目录正在使用" in conflict["error"]
        assert not (tmp_path / "lister.sqlite3").exists()
    assert probe()["ok"]


def test_warehouse_preselected_and_conflict():
    page = Mock()
    editor = ProductEditor(page)
    selected = page.locator.return_value.locator.return_value.filter.return_value.first
    tags = selected.locator.return_value.all_inner_texts
    tags.return_value = ["本地 / A"]
    editor.choose_warehouse("A")
    selected.locator.return_value.click.assert_not_called()
    tags.return_value = ["A", "B"]
    with pytest.raises(UnsentError, match="发货仓库"):
        editor.choose_warehouse("A")


@pytest.mark.parametrize("values", [[], ["0"], ["3", ""], ["3", "未知"]])
def test_inventory_must_be_readable(values):
    page = Mock()
    editor = ProductEditor(page)
    page.locator.return_value.evaluate.return_value = values
    page.locator.return_value.inner_text.return_value = "SKU列表（2个）"
    with pytest.raises(UnsentError, match="核对全部"):
        editor.stock_is_empty()


def test_duplicate_template_and_unselected_translation():
    with pytest.raises(UnsentError, match="同名"):
        ProductEditor._require_unique(Mock(count=lambda: 2), "产品模板")
    dialog = Mock()
    dialog.inner_text.return_value = "美国站 选择发布店铺 不翻译"
    dialog.locator.return_value.all_inner_texts.side_effect = [["店铺"], ["立即发布"], ["自动翻译"]]
    assert "不翻译" in ProductEditor(Mock())._check_publish_dialog(dialog, "店铺", "美国站")


def test_credential_change_excludes_sync(order, monkeypatch):
    call, _, _ = order
    connection = call.app._connection
    original = connection.save

    def update(key, secret):
        with pytest.raises(UserError, match="正在处理发布或回查"):
            call("publish.sync")
        return original(key, secret)

    monkeypatch.setattr(connection, "save", update)
    assert call("connection.save", appKey="next", appSecret="test")["appKey"] == "next"


def test_inventory_must_match_explicit_stock():
    page = Mock()
    editor = ProductEditor(page)
    page.locator.return_value.evaluate.return_value = ["3", "4"]
    page.locator.return_value.inner_text.return_value = "SKU列表（2个）"
    assert not editor.stock_is_empty()
    with pytest.raises(UnsentError, match="库存不一致"):
        editor.stock_is_empty("3")


def test_changed_image_while_queued_is_not_uploaded(order, monkeypatch):
    call, item, direct = order
    token = call("publish.plan", ids=[item])["planToken"]
    call("publish.start", ids=[item], shopId="7", site="US", planToken=token)
    call.app._publish.wait()
    request = direct.requests[0]
    path = request.images[0]
    original = path.read_bytes()
    info = path.stat()
    page = Mock()
    editor = ProductEditor(page)
    monkeypatch.setattr(editor, "_wait_until", lambda *_: True)
    monkeypatch.setattr(editor, "_close_popup", lambda: None)
    chooser = page.locator.return_value.filter.return_value.last.locator.return_value
    editor.upload_carousel([path], request.digests)
    chooser.set_input_files.assert_called_once_with(
        {"name": path.name, "mimeType": "image/jpeg", "buffer": original}
    )
    path.write_bytes(original[:-1] + b"0")
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    with pytest.raises(UnsentError, match="排队期间图片"):
        editor.upload_carousel([path], request.digests)
    assert chooser.set_input_files.call_count == 1


@pytest.mark.parametrize("reply", [{"result": "fail"}, {}, None])
def test_sku_template_missing_receipt_stops_before_upload(monkeypatch, reply):
    page = MagicMock()
    editor = ProductEditor(page)
    monkeypatch.setattr(editor, "_pick_template", Mock())
    monkeypatch.setattr(editor, "_open_dropdown", Mock())
    page.expect_response.return_value.__enter__.return_value.value.json.return_value = reply
    with pytest.raises(UnsentError, match="SKU 模板应用失败"):
        editor.apply_sku_template("测试规格")
