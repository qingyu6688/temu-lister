"""本地素材审核与发布防重的交叉场景。只用临时目录、模拟店铺和模拟回执。"""

import os
import threading

import pytest
from conftest import Caller
from PIL import Image
from test_batch_rpc import wait_for
from test_publish import FakeDirect, FakeMiaoshou, products, publish, set_box

from lister.app import Application
from lister.errors import RejectedError, UnknownOutcomeError, UnsentError, UserError

TARGET = {"shopId": "7", "site": "US"}
SIZE = (800, 800)


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "款式"
    direct, remote = FakeDirect(), FakeMiaoshou()
    app = Application(tmp_path / "data", remote.client, direct, submit_interval=0)
    call = Caller(app)
    try:
        call("connection.save", appKey="k", appSecret="s")
        call("connection.test")
        call("template.save", **TARGET, shopTemplate="测试模板")
        for name in ("A", "B"):
            folder = root / name
            folder.mkdir(parents=True)
            (folder / "title.txt").write_text(f"Item {name}", encoding="utf-8")
            Image.new("L", SIZE, 0).save(folder / "1.png", compress_level=0)
            for number in (2, 3):
                Image.new("RGB", SIZE).save(folder / f"{number}.jpg")
        call("products.import", path=str(root))
        yield call, root, direct, remote
    finally:
        app.close()


def _replace_cover(root):
    # 有效图片、尺寸、文件大小、修改时间都相同，只有内容不同。
    path = root / "A" / "1.png"
    saved = path.stat()
    Image.new("L", SIZE, 255).save(path, compress_level=0)
    os.utime(path, ns=(saved.st_atime_ns, saved.st_mtime_ns))
    assert path.stat().st_size == saved.st_size


def _accept(call, key):
    assert call("products.get", id=key)["reviewPending"]
    token = call("materials.inspect", id=key)["token"]
    assert token
    call("materials.accept", id=key, token=token)
    current = call("products.get", id=key)
    assert not current["reviewPending"]
    return current


def _assert_blocked(call, key):
    assert call("publish.plan", ids=[key])["items"][0]["blockers"]
    # 兼容旧客户端的无令牌入口也必须执行后端复核。
    with pytest.raises(UserError):
        call("publish.start", ids=[key], **TARGET)


def test_same_name_replacement_blocks_direct_even_before_reimport(library):
    call, root, direct, remote = library
    key = products(call)["A"]["id"]
    old_plan = call("publish.plan", ids=[key])
    assert not old_plan["items"][0]["blockers"]
    _replace_cover(root)
    _assert_blocked(call, key)
    with pytest.raises(UserError):
        call("publish.start", ids=[key], planToken=old_plan["planToken"], **TARGET)
    call("products.import", path=str(root))
    _assert_blocked(call, key)
    _accept(call, key)
    assert not call("publish.tasks") and not call("publish.batches")
    assert not direct.requests and not remote.published
    assert publish(call, key)["accepted"] == 1
    assert len(direct.requests) == 1


def test_review_never_switches_rejected_box_to_new_listing(library):
    call, root, direct, remote = library
    key = products(call)["A"]["id"]
    direct.error = RejectedError("模拟建箱后拒绝", collect_box_id="901")
    assert publish(call, key)["rejected"] == 1
    direct.error = None
    original = call("publish.tasks")
    (root / "A" / "title.txt").write_text("New item", encoding="utf-8")
    call("products.import", path=str(root))
    assert call("products.get", id=key)["title"] == "Item A"
    _assert_blocked(call, key)
    current = _accept(call, key)
    assert current["collectBoxId"] == "901" and current["title"] == "New item"
    assert call("publish.tasks") == original
    assert len(direct.requests) == 1 and not remote.published
    # 已审核的原箱按远端资料重试，不再依赖本地图片是否存在。
    (root / "A" / "1.png").unlink()
    assert publish(call, key)["accepted"] == 1
    assert [request["detailIds"] for request in remote.published] == [[901]]
    assert len(direct.requests) == 1


@pytest.mark.parametrize("deleted", [False, True])
def test_material_review_cannot_unlock_submitted_source(library, deleted):
    call, root, direct, remote = library
    key = products(call)["A"]["id"]
    assert publish(call, key)["accepted"] == 1
    if deleted:
        call("products.delete", ids=[key])
        call("products.import", path=str(root / ".." / root.name))
        new_key = products(call)["A"]["id"]
        assert new_key != key
        key = new_key
    before = call("publish.tasks")
    _assert_blocked(call, key)
    _replace_cover(root)
    call("products.import", path=str(root))
    _accept(call, key)
    _assert_blocked(call, key)
    assert call("publish.tasks") == before
    assert len(direct.requests) == 1 and not remote.published


def test_review_preserves_unknown_result_and_lock(library):
    call, root, direct, remote = library
    key = products(call)["A"]["id"]
    direct.error = UnknownOutcomeError("模拟提交后断线")
    assert publish(call, key)["unknown"] == 1
    original = call("publish.tasks")
    (root / "A" / "3.jpg").unlink()
    call("products.import", path=str(root))
    assert call("products.get", id=key)["imageCount"] == 3
    current = _accept(call, key)
    assert current["status"] == "publish_unknown" and current["imageCount"] == 2
    assert call("publish.tasks") == original
    with pytest.raises(UserError, match="回查"):
        publish(call, key)
    assert len(direct.requests) == 1 and not remote.published


def test_resume_rechecks_pending_box_and_preserves_original_round(library):
    call, root, direct, remote = library
    first = products(call)["B"]["id"]
    second = set_box(call, "A", "903")
    direct.error = UnsentError("模拟断网")
    assert publish(call, first, second)["unsent"] == 1
    direct.error = None
    batch = call("publish.batches")[0]
    scope = {"ids": [second], "resumeBatchId": batch["id"]}
    old = call("publish.plan", **scope)
    assert not old["items"][0]["blockers"]
    _replace_cover(root)
    call("products.import", path=str(root))
    job = call("batch.start", kind="plan", **scope)
    state = wait_for(call, job["jobId"])
    assert state["state"] == "completed" and state["result"]["items"][0]["blockers"]
    with pytest.raises(UserError):
        call("publish.start", **TARGET, **scope, planToken=old["planToken"])
    assert call("publish.batches") == [batch]
    _accept(call, second)
    assert len(direct.requests) == 1 and not remote.published
    with pytest.raises(UserError, match="重新打开确认页"):
        call("publish.start", **TARGET, **scope, planToken=old["planToken"])
    fresh = call("publish.plan", **scope)
    call("publish.start", **TARGET, **scope, planToken=fresh["planToken"])
    call.app._publish.wait()
    assert [request["detailIds"] for request in remote.published] == [[903]]
    assert call("publish.batches")[0]["rounds"] == 2 and len(direct.requests) == 1


def test_queue_excludes_import_and_review_writes(library):
    call, root, direct, remote = library
    first = set_box(call, "B", "904")
    pending = products(call)["A"]["id"]
    _replace_cover(root)
    call("products.import", path=str(root))
    token = call("materials.inspect", id=pending)["token"]
    started, release = threading.Event(), threading.Event()

    def hold():
        started.set()
        release.wait(5)

    remote.before_publish = hold
    call("publish.start", ids=[first], **TARGET)
    try:
        assert started.wait(5)
        with pytest.raises(UserError):
            call("products.import", path=str(root))
        with pytest.raises(UserError):
            call("materials.accept", id=pending, token=token)
    finally:
        release.set()
        call.app._publish.wait()
    assert call("products.get", id=pending)["reviewPending"]
    assert not direct.requests and len(remote.published) == 1
