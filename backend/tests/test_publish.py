"""发布流程测试。全部使用模拟的妙手服务，不联网。"""

import json
import threading
from datetime import datetime, timedelta
from unittest.mock import Mock

import httpx
import pytest
from conftest import Caller
from PIL import Image

from lister import miaoshou
from lister.app import Application
from lister.browser import is_trusted_url
from lister.direct_publish import MiaoshouPagePublisher
from lister.errors import RejectedError, UnknownOutcomeError, UserError
from lister.miaoshou import MiaoshouClient
from lister.miaoshou_page import ProductEditor, is_read_action

SHOP = {"shopId": 7, "shopNick": "一号店", "siteName": "美国"}


class FakeMiaoshou:
    def __init__(self) -> None:
        self.published: list[dict] = []
        self.records: list[dict] = []
        self.pages_read = 0
        self.saved_sites = ["US"]
        self.publish_error: Exception | dict | None = None
        self.before_publish = lambda: None

    def client(self, key: str, secret: str) -> MiaoshouClient:
        return MiaoshouClient(key, secret, httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        path = request.url.path
        if path == miaoshou.SHOP_LIST_PATH:
            return _ok({"shopList": [SHOP, {**SHOP, "shopId": 8, "shopNick": "二号店"}]})
        if path == miaoshou.SITE_OPTIONS_PATH:
            return _ok({"publishSiteOptions": [{"key": "US", "value": "美国站"}]})
        if path == miaoshou.SITE_ITEM_PATH:
            return _ok({"siteCollectItemInfo": {"publishSiteList": self.saved_sites}})
        if path == miaoshou.PUBLISH_PATH:
            self.before_publish()
            self.published.append(body)
            if isinstance(self.publish_error, Exception):
                raise self.publish_error
            return httpx.Response(200, json=self.publish_error or {"result": "success"})
        assert path == miaoshou.PUBLISH_RECORDS_PATH
        assert body["pageSize"] == 20
        self.pages_read += 1
        start = (body["pageNo"] - 1) * 20
        page = self.records[start : start + 20]
        return _ok({"moveCollectDetailList": page, "total": len(self.records)})


class FakeDirect:
    """新款直发：成功时返回新建的采集箱 ID。"""

    def __init__(self) -> None:
        self.requests = []
        self.error: Exception | None = None

    def publish(self, request) -> str:
        self.requests.append(request)
        if self.error:
            raise self.error
        return str(7000 + len(self.requests))


def _ok(data: dict) -> httpx.Response:
    return httpx.Response(200, json={"result": "success", "data": data})


def record(task_id, *, box="", title="", status="success", created=None, shop="7", **extra):
    """字段和取值照 2026-12-19 看到的真实记录：itemNum 为空，site 固定。"""
    created = created or datetime.now()
    return {
        "moveCollectTaskDetailId": str(task_id),
        "collectBoxDetailId": box,
        "shopId": shop,
        "site": "PDDKJCHOICE",
        "siteName": "美国",
        "itemNum": None,
        "title": title,
        "status": status,
        "gmtCreate": created.strftime("%Y-%m-%d %H:%M:%S"),
        **extra,
    }


@pytest.fixture
def remote():
    return FakeMiaoshou()


@pytest.fixture
def direct():
    return FakeDirect()


@pytest.fixture
def start_app(tmp_path, remote, direct, monkeypatch):
    monkeypatch.setattr(miaoshou, "PAGE_INTERVAL_SECONDS", 0)
    apps = []

    def start() -> Caller:
        app = Application(tmp_path / "data", remote.client, direct, submit_interval=0)
        apps.append(app)
        return Caller(app)

    yield start
    for app in apps:
        app.close()


@pytest.fixture
def ready(start_app, tmp_path):
    """已连接、已设置模板、导入三款商品。"""
    call = start_app()
    call("connection.save", appKey="k", appSecret="s")
    call("connection.test")
    call("template.save", shopId="7", site="US", shopTemplate="挂布模板")
    for name in ("A", "B", "C"):
        folder = tmp_path / "款式" / name
        folder.mkdir(parents=True)
        for n in (1, 2, 3):
            Image.new("RGB", (800, 800)).save(folder / f"{n}.jpg")
        (folder / "title.txt").write_text(f"Tapestry {name}", encoding="utf-8")
    call("products.import", path=str(tmp_path / "款式"))
    return call


def products(call) -> dict[str, dict]:
    return {p["folderName"]: p for p in call("products.list")}


def set_box(call, name: str, box: str) -> int:
    product_id = products(call)[name]["id"]
    with call.app._db.transaction() as conn:
        conn.execute("UPDATE products SET collect_box_id = ? WHERE id = ?", (box, product_id))
    return product_id


def publish(call, *ids: int) -> dict:
    call("publish.start", ids=list(ids), shopId="7", site="US")
    call.app._publish.wait()
    return call("publish.queue")


def age_attempts(call, minutes: int) -> None:
    """把提交时间往前推，模拟过了一段时间再回查。"""
    past = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with call.app._db.transaction() as conn:
        conn.execute("UPDATE publish_attempts SET started_at = ?", (past,))


def test_t07_new_product_goes_direct_and_boxed_product_reuses_id(ready, remote, direct):
    boxed, new = set_box(ready, "A", "9001"), products(ready)["B"]["id"]
    plan = ready("publish.plan", ids=[boxed, new])
    assert [item["route"] for item in plan["items"]] == ["collect_box", "direct"]
    state = publish(ready, boxed, new)
    assert (state["done"], state["accepted"], state["running"]) == (2, 2, False)
    assert remote.published == [{"detailIds": [9001], "shopIdAndSitesMap": {"7": ["PDDKJCHOICE"]}}]
    assert [r.title for r in direct.requests] == ["Tapestry B"]
    assert direct.requests[0].template["shopTemplate"] == "挂布模板"
    assert products(ready)["A"]["status"] == products(ready)["B"]["status"] == "submitted"


def test_plan_makes_no_remote_request(ready, remote, direct):
    ready("publish.plan", ids=[p["id"] for p in products(ready).values()])
    assert remote.published == [] and direct.requests == []
    assert ready("publish.tasks") == []


def test_t06_target_mismatch_is_blocked(ready, direct):
    product_id = products(ready)["A"]["id"]
    with pytest.raises(UserError, match="不一致"):
        ready("publish.start", ids=[product_id], shopId="8", site="US")
    assert direct.requests == []


def test_template_must_use_known_shop_and_site(ready):
    with pytest.raises(UserError, match="店铺"):
        ready("template.save", shopId="999", site="US", shopTemplate="x")
    with pytest.raises(UserError, match="至少填一个"):
        ready("template.save", shopId="7", site="US", shopTemplate=" ")
    saved = ready(
        "template.save", shopId="7", site="US", productTemplate="毛毯", skuTemplate="5 尺寸"
    )
    assert (saved["shopTemplate"], saved["productTemplate"]) == ("", "毛毯")


def test_submitted_product_cannot_be_sent_twice(ready, direct):
    product_id = products(ready)["A"]["id"]
    publish(ready, product_id)
    assert "已经提交过" in ready("publish.plan", ids=[product_id])["items"][0]["blockers"][0]
    with pytest.raises(UserError, match="已经提交过"):
        ready("publish.start", ids=[product_id], shopId="7", site="US")
    assert len(direct.requests) == 1


def test_same_product_can_go_to_another_shop(ready, direct):
    product_id = products(ready)["A"]["id"]
    publish(ready, product_id)
    ready("template.save", shopId="8", site="US", shopTemplate="二店模板")
    ready("publish.start", ids=[product_id], shopId="8", site="US")
    ready.app._publish.wait()
    assert [r.template["shopName"] for r in direct.requests] == ["一号店", "二号店"]


def test_rejected_product_can_be_retried_and_queue_continues(ready, remote):
    first, second = set_box(ready, "A", "1"), set_box(ready, "B", "2")
    remote.publish_error = {"result": "fail", "code": "paramError", "reason": "类目缺少属性"}
    state = publish(ready, first, second)
    assert state["rejected"] == 2
    assert products(ready)["A"]["status"] == "publish_failed"
    assert "类目缺少属性" in ready("publish.tasks")[0]["message"]
    remote.publish_error = None
    assert publish(ready, first)["accepted"] == 1


@pytest.mark.parametrize(
    "error",
    [
        httpx.ReadTimeout("超时"),
        httpx.RemoteProtocolError("断开"),
        {"result": "fail", "code": "upstreamReadTimeout", "message": "下游超时"},
    ],
)
def test_t09_uncertain_result_locks_product(ready, remote, error):
    product_id = set_box(ready, "A", "1")
    remote.publish_error = error
    assert publish(ready, product_id)["unknown"] == 1
    assert products(ready)["A"]["status"] == "publish_unknown"
    remote.publish_error = None
    with pytest.raises(UserError, match="先回查"):
        ready("publish.start", ids=[product_id], shopId="7", site="US")
    assert len(remote.published) == 1


def test_connection_failure_stops_queue_and_allows_retry(ready, remote):
    ids = [set_box(ready, name, str(n)) for n, name in enumerate("ABC", 1)]
    remote.publish_error = httpx.ConnectError("断网")
    state = publish(ready, *ids)
    assert (state["done"], state["unsent"]) == (1, 1)
    assert "队列已停止" in state["note"]
    assert products(ready)["B"]["status"] == "pending_config"
    remote.publish_error = None
    assert publish(ready, *ids)["accepted"] == 3


def test_stop_finishes_current_product_only(ready, remote):
    ids = [set_box(ready, name, str(n)) for n, name in enumerate("ABC", 1)]
    started, release = threading.Event(), threading.Event()

    def hold():
        started.set()
        release.wait(5)

    remote.before_publish = hold
    ready("publish.start", ids=ids, shopId="7", site="US")
    assert started.wait(5)
    with pytest.raises(UserError, match="还有发布任务"):
        ready("publish.start", ids=ids[1:], shopId="7", site="US")
    assert ready("publish.stop")["stopping"] is True
    release.set()
    ready.app._publish.wait()
    state = ready("publish.queue")
    assert (state["done"], state["accepted"], state["running"]) == (1, 1, False)
    assert "没有提交" in state["note"]


def test_confirmed_template_is_fixed_for_the_whole_queue(ready, direct):
    ids = [p["id"] for p in products(ready).values()]
    original = direct.publish

    def publish_and_change_template(request):
        if not direct.requests:
            ready("template.save", shopId="8", site="US", shopTemplate="别的模板")
        return original(request)

    direct.publish = publish_and_change_template
    publish(ready, *ids)
    assert {r.template["shopTemplate"] for r in direct.requests} == {"挂布模板"}
    assert {t["shopName"] for t in ready("publish.tasks")} == {"一号店"}


def test_t09_restart_marks_interrupted_submission_unknown(ready, start_app, direct):
    product_id = products(ready)["A"]["id"]
    publish(ready, product_id)
    with ready.app._db.transaction() as conn:
        conn.execute("UPDATE publish_tasks SET status = 'submitting'")
        conn.execute("UPDATE publish_attempts SET outcome = 'submitting'")
    restarted = start_app()
    assert products(restarted)["A"]["status"] == "publish_unknown"
    with pytest.raises(UserError, match="先回查"):
        restarted("publish.start", ids=[product_id], shopId="7", site="US")
    assert len(direct.requests) == 1


@pytest.fixture
def direct_editor(ready, direct, monkeypatch):
    """走正式的创建、保存和发布顺序，只替换网页交互。"""
    editor = Mock(spec=ProductEditor)
    editor.create.return_value = "7199"
    publisher = MiaoshouPagePublisher(ready.app._browser)
    monkeypatch.setattr(direct, "publish", lambda request: publisher._submit(editor, request))
    return editor


def test_restart_between_creation_and_publish_keeps_box(ready, direct_editor, start_app, remote):
    product_id = products(ready)["A"]["id"]
    entered, resume = threading.Event(), threading.Event()

    def hold_publish(*args):
        entered.set()
        resume.wait(5)

    direct_editor.publish_created.side_effect = hold_publish
    ready("publish.start", ids=[product_id], shopId="7", site="US")
    try:
        assert entered.wait(5)
        task = ready("publish.tasks")[0]
        assert (task["collectBoxId"], task["status"]) == ("7199", "submitting")
        # 在原队列收尾前，另开数据库连接执行重启恢复。
        restarted = start_app()
        product = products(restarted)["A"]
        assert (product["collectBoxId"], product["status"]) == ("7199", "publish_unknown")
        with pytest.raises(UserError, match="先回查"):
            publish(restarted, product_id)
    finally:
        resume.set()
        ready.app._publish.wait()

    assert restarted("publish.tasks")[0]["status"] == "publish_unknown"
    age_attempts(restarted, 10)
    restarted("publish.sync")
    restarted("publish.release", id=task["id"])
    assert publish(restarted, product_id)["accepted"] == 1
    assert remote.published[0]["detailIds"] == [7199]
    direct_editor.create.assert_called_once()


def test_box_write_failure_prevents_publish(ready, direct_editor):
    """仅让首次保存回执失败，队列收尾时仍可补存 ID。"""
    with ready.app._db.transaction() as conn:
        conn.execute(
            "CREATE TEMP TRIGGER fail_receipt BEFORE UPDATE OF collect_box_id ON publish_tasks "
            "WHEN NEW.status = 'submitting' BEGIN SELECT RAISE(ABORT, '模拟写入失败'); END"
        )
    assert publish(ready, products(ready)["A"]["id"])["unknown"] == 1
    direct_editor.publish_created.assert_not_called()
    task = ready("publish.tasks")[0]
    assert (task["collectBoxId"], task["status"]) == ("7199", "publish_unknown")
    assert "写入失败" in task["message"]


def test_sync_confirms_direct_publish_by_box_id(ready, remote):
    product = products(ready)["A"]
    publish(ready, product["id"])
    assert products(ready)["A"]["collectBoxId"] == "7001"
    url = "https://erp.91miaoshou.com/edit/7001"
    remote.records = [record(1, box="7001", platformItemId="60011", itemEditUrl=url)]
    assert ready("publish.sync")["updated"] == 1
    assert products(ready)["A"]["status"] == "published"
    assert ready("publish.tasks")[0]["platformItemId"] == "60011"


def test_created_but_not_published_is_retried_with_the_same_box(ready, remote, direct):
    """建好了采集箱、但发布没提交：重试要沿用原 ID，不能再建一份。"""
    product_id = products(ready)["A"]["id"]
    direct.error = RejectedError("没有提交发布", collect_box_id="7009")
    assert publish(ready, product_id)["rejected"] == 1
    assert products(ready)["A"]["collectBoxId"] == "7009"
    assert ready("publish.plan", ids=[product_id])["items"][0]["route"] == "collect_box"
    assert publish(ready, product_id)["accepted"] == 1
    assert len(direct.requests) == 1
    assert remote.published[0]["detailIds"] == [7009]


def test_unknown_direct_publish_is_found_by_title(ready, remote, direct):
    product = products(ready)["A"]
    direct.error = UnknownOutcomeError("页面没有返回结果")
    publish(ready, product["id"])
    remote.records = [record(1, box="7100", title=product["title"], status="processing")]
    ready("publish.sync")
    saved = products(ready)["A"]
    assert (saved["status"], saved["collectBoxId"]) == ("processing", "7100")


def test_same_title_is_left_for_manual_check(ready, remote, direct):
    """两款同名商品都没有结果时，不能猜是哪一款。"""
    direct.error = UnknownOutcomeError("页面没有返回结果")
    ids = []
    for name in ("A", "B"):
        product = products(ready)[name]
        ready("products.update", id=product["id"], title="Same title", sku=product["sku"])
        ids.append(product["id"])
    publish(ready, *ids)
    remote.records = [record(1, box="7100", title="Same title")]
    ready("publish.sync")
    assert {products(ready)[n]["status"] for n in ("A", "B")} == {"publish_unknown"}


def test_box_with_other_sites_is_not_published(ready, remote):
    first, second = set_box(ready, "A", "1"), set_box(ready, "B", "2")
    remote.saved_sites = ["US", "CA"]
    state = publish(ready, first, second)
    assert (state["done"], state["rejected"]) == (2, 2)
    assert remote.published == []
    assert "US、CA" in ready("publish.tasks")[0]["message"]


def test_sync_stops_reading_once_old_enough(ready, remote):
    old = datetime.now() - timedelta(days=90)
    recent = [record(n, box=str(n)) for n in range(1, 11)]
    remote.records = recent + [record(n, box=str(n), created=old) for n in range(100, 400)]
    assert ready("publish.sync")["complete"] is True
    assert remote.pages_read == 2


def test_sync_does_not_use_records_older_than_the_attempt(ready, remote):
    product_id = set_box(ready, "A", "1")
    publish(ready, product_id)
    yesterday = datetime.now() - timedelta(days=1)
    remote.records = [record(1, box="1", status="fail", reason="旧的失败", created=yesterday)]
    ready("publish.sync")
    assert products(ready)["A"]["status"] == "submitted"


def test_sync_uses_newest_record_and_keeps_failure_reason(ready, remote):
    product_id = set_box(ready, "A", "1")
    publish(ready, product_id)
    later = datetime.now() + timedelta(seconds=30)
    remote.records = [
        record(2, box="1", status="fail", reason="主图不合规", created=later),
        record(1, box="1", status="processing"),
    ]
    ready("publish.sync")
    task = ready("publish.tasks")[0]
    assert (task["status"], task["message"]) == ("publish_failed", "主图不合规")


def test_t10_sync_21_records_twice_without_duplicates(ready, remote):
    remote.records = [record(n, box=str(n), shop=str(7 + n % 2), title=f"T{n}") for n in range(21)]
    assert ready("publish.sync")["added"] == 21
    assert ready("publish.sync")["added"] == 0
    tasks = ready("publish.tasks")
    assert len(tasks) == 21
    assert {t["shopName"] for t in tasks} == {"7", "8"}


def test_t10_synced_history_prevents_duplicate_publish(ready, remote):
    product_id = set_box(ready, "A", "55")
    remote.records = [record(1, box="55")]
    ready("publish.sync")
    task = ready("publish.tasks")[0]
    assert (task["siteName"], products(ready)["A"]["status"]) == ("美国", "published")
    with pytest.raises(UserError, match="已经发布成功"):
        ready("publish.start", ids=[product_id], shopId="7", site="US")
    assert remote.published == []


def test_unknown_remote_status_needs_attention(ready, remote):
    product_id = set_box(ready, "A", "1")
    publish(ready, product_id)
    remote.records = [record(1, box="1", status="brand_new_status")]
    ready("publish.sync")
    assert products(ready)["A"]["status"] == "publish_unknown"


def test_release_requires_a_late_enough_check(ready, remote):
    product_id = set_box(ready, "A", "1")
    remote.publish_error = httpx.ReadTimeout("超时")
    publish(ready, product_id)
    task_id = ready("publish.tasks")[0]["id"]
    with pytest.raises(UserError, match="先同步"):
        ready("publish.release", id=task_id)
    age_attempts(ready, 1)
    ready("publish.sync")
    with pytest.raises(UserError, match="2 分钟"):
        ready("publish.release", id=task_id)
    age_attempts(ready, 10)
    ready("publish.sync")
    ready("publish.release", id=task_id)
    remote.publish_error = None
    assert publish(ready, product_id)["accepted"] == 1


def test_deleted_and_reimported_product_is_still_protected(ready, direct, tmp_path):
    publish(ready, products(ready)["A"]["id"])
    ready("products.delete", ids=[products(ready)["A"]["id"]])
    assert ready("publish.tasks")[0]["title"] == "Tapestry A"
    ready("products.import", path=str(tmp_path / "款式"))
    again = products(ready)["A"]["id"]
    with pytest.raises(UserError, match="已经提交过"):
        ready("publish.start", ids=[again], shopId="7", site="US")
    assert len(direct.requests) == 1


def test_direct_publish_error_after_click_is_unknown(ready, direct):
    direct.error = UnknownOutcomeError("点击后页面没有返回结果")
    assert publish(ready, products(ready)["A"]["id"])["unknown"] == 1


def test_shared_images_are_appended_to_carousel(ready, direct, tmp_path):
    folder = tmp_path / "通用"
    folder.mkdir()
    Image.new("RGB", (800, 800)).save(folder / "size.jpg")
    ready("sharedImages.loadFolder", path=str(folder))
    ready("sharedImages.configure", enabled=True, placement="carousel")
    publish(ready, products(ready)["A"]["id"])
    names = [image.name for image in direct.requests[0].images]
    assert names == ["1.jpg", "2.jpg", "3.jpg", "size.jpg"]
    ready("sharedImages.configure", enabled=True, placement="detail")
    blockers = ready("publish.plan", ids=[products(ready)["B"]["id"]])["items"][0]["blockers"]
    assert "仅详情图" in blockers[0]


def test_shared_images_checked_for_direct_products_only(ready, tmp_path, direct):
    folder = tmp_path / "通用"
    folder.mkdir()
    Image.new("RGB", (800, 800)).save(folder / "format.webp")
    Image.new("RGB", (800, 900)).save(folder / "shape.png")
    Image.new("RGB", (40, 40)).save(folder / "small.jpg")
    Image.new("RGB", (900, 900)).save(folder / "large.png", compress_level=0)
    ready("sharedImages.loadFolder", path=str(folder))
    boxed = set_box(ready, "B", "9001")
    new = products(ready)["A"]["id"]
    items = ready("publish.plan", ids=[new, boxed])["items"]
    assert items[0]["blockers"] == [
        "1 张通用图不是 JPG 或 PNG：format.webp",
        "1 张通用图不是正方形：shape.png",
        "1 张通用图边长小于 800：small.jpg",
        "1 张通用图超过 2MB：large.png",
    ]
    assert items[1]["blockers"] == []
    assert publish(ready, boxed)["accepted"] == 1
    ready("sharedImages.configure", enabled=False, placement="carousel")
    assert publish(ready, new)["accepted"] == 1
    assert len(direct.requests[0].images) == 3


def test_shared_image_issues_in_local_preview_and_export(call, tmp_path):
    folder = tmp_path / "通用"
    folder.mkdir()
    Image.new("RGB", (500, 500)).save(folder / "small.png")
    style = tmp_path / "款式" / "A"
    style.mkdir(parents=True)
    Image.new("RGB", (800, 800)).save(style / "1.jpg")
    (style / "title.txt").write_text("Forest", encoding="utf-8")
    call("products.import", path=str(style.parent))
    call("sharedImages.loadFolder", path=str(folder))
    ids = [products(call)["A"]["id"]]
    report = call("products.validate", ids=ids)
    assert report[0]["issues"] == ["1 张通用图边长小于 800：small.png"]
    path = tmp_path / "preview.json"
    call("products.exportPreview", ids=ids, path=str(path))
    assert json.loads(path.read_text(encoding="utf-8"))["products"] == report
    call("sharedImages.configure", enabled=True, placement="detail")
    assert call("products.validate", ids=ids)[0]["issues"] == []


def test_shared_images_checked_once_and_kept_for_whole_batch(ready, tmp_path, direct, monkeypatch):
    folder = tmp_path / "通用"
    folder.mkdir()
    path = folder / "size.png"
    Image.new("RGB", (800, 800)).save(path)
    ready("sharedImages.loadFolder", path=str(folder))
    opened = []
    open_image = Image.open

    def open_and_disable(file):
        # 从服务层模拟校验期间的设置变化，避免在同一线程重入界面操作锁。
        if file == path:
            opened.append(file)
            ready.app._shared.configure(enabled=False, placement="carousel")
        return open_image(file)

    monkeypatch.setattr(Image, "open", open_and_disable)
    ids = [p["id"] for p in products(ready).values()]
    assert publish(ready, *ids)["accepted"] == len(ids)
    assert opened == [path]
    assert all(request.images[-1] == path for request in direct.requests)


@pytest.mark.parametrize(
    ("change", "reason"),
    [("delete", "找不到"), ("corrupt", "无法读取"), ("replace", "边长小于"), ("webp", "不是 JPG")],
)
def test_shared_images_rechecked_before_start(ready, tmp_path, direct, change, reason):
    folder = tmp_path / "通用"
    folder.mkdir()
    path = folder / "size.jpg"
    Image.new("RGB", (800, 800)).save(path)
    ready("sharedImages.loadFolder", path=str(folder))
    product_id = products(ready)["A"]["id"]
    assert ready("publish.plan", ids=[product_id])["items"][0]["blockers"] == []
    if change == "delete":
        path.unlink()
    elif change == "corrupt":
        path.write_bytes(path.read_bytes()[:-100])
    elif change == "replace":
        Image.new("RGB", (40, 40)).save(path)
    else:
        Image.new("RGB", (800, 800)).save(path, format="WEBP")
    with pytest.raises(UserError, match=rf"通用图.*{reason}.*size\.jpg"):
        publish(ready, product_id)
    assert direct.requests == []
    assert ready("publish.tasks") == []


def test_export_csv_escapes_formulas(ready, tmp_path):
    product = products(ready)["A"]
    ready("products.update", id=product["id"], title="=cmd()", sku=product["sku"])
    publish(ready, product["id"])
    target = tmp_path / "out.csv"
    ready("publish.export", path=str(target))
    text = target.read_text(encoding="utf-8-sig")
    assert "'=cmd()" in text and "已提交发布" in text


def test_only_miaoshou_pages_are_opened():
    assert is_trusted_url("https://erp.91miaoshou.com/edit?id=1")
    assert not is_trusted_url("http://erp.91miaoshou.com/")
    assert not is_trusted_url("https://91miaoshou.com.evil.com/")
    assert not is_trusted_url("file:///C:/x")


def test_direct_publish_enforces_miaoshou_image_rules(ready, tmp_path):
    folder = tmp_path / "款式" / "A"
    (folder / "3.jpg").unlink()
    Image.new("RGB", (800, 600)).save(folder / "2.jpg")
    ready("products.import", path=str(tmp_path / "款式"))
    product_id = products(ready)["A"]["id"]
    # 同名换图需核对后才生效。采纳不能绕过原有的平台尺寸和张数校验。
    assert ready("products.get", id=product_id)["reviewPending"]
    review = ready("materials.inspect", id=product_id)
    ready("materials.accept", id=product_id, token=review["token"])
    blockers = ready("publish.plan", ids=[product_id])["items"][0]["blockers"]
    assert blockers == [
        "轮播图只有 2 张，至少 3 张",
        "1 张图片不是正方形：2.jpg",
        "1 张图片边长小于 800：2.jpg",
    ]
    # 已有采集箱的商品用的是妙手里的图片，本地图片不影响
    set_box(ready, "A", "9")
    assert ready("publish.plan", ids=[product_id])["items"][0]["blockers"] == []


@pytest.mark.parametrize(
    ("action", "allowed"),
    [
        ("getShopList", True),
        ("searchCollectBoxDetail", True),
        ("rebuildCollectItemInfoBySkuTemplate", True),
        ("saveMoveCollectTask", False),
        ("createCollectBoxItem", False),
        ("uploadPictureLink", False),
        ("setWsClientId", False),
    ],
)
def test_template_check_only_lets_reads_through(action, allowed):
    assert is_read_action(action) is allowed


@pytest.mark.parametrize("stock", ["0", "-5", "1.5", "很多", "1000000"])
def test_template_rejects_invalid_stock(ready, stock):
    with pytest.raises(UserError, match="库存"):
        ready("template.save", shopId="7", site="US", shopTemplate="x", stock=stock)
