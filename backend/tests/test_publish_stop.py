"""用模拟服务核对停止请求与入队之间的时序。"""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import Caller
from PIL import Image
from test_publish import FakeDirect, FakeMiaoshou, products, set_box

from lister import publish_service
from lister.app import Application
from lister.errors import UserError


@pytest.fixture
def submission(tmp_path):
    direct, remote = FakeDirect(), FakeMiaoshou()
    app = Application(tmp_path / "data", remote.client, direct, submit_interval=0)
    call = Caller(app)
    try:
        call("connection.save", appKey="k", appSecret="s")
        call("connection.test")
        call("template.save", shopId="7", site="US", productTemplate="测试")
        root = tmp_path / "款式"
        for label in ("A", "B"):
            folder = root / label
            folder.mkdir(parents=True)
            (folder / "title.txt").write_text(f"Item {label}", encoding="utf-8")
            for index in range(3):
                Image.new("RGB", (800, 800)).save(folder / f"{index}.jpg")
        call("products.import", path=str(root))
        ids = [products(call)["A"]["id"], set_box(call, "B", "23")]
        token = call("publish.plan", ids=ids)["planToken"]
        yield call, {"ids": ids, "shopId": "7", "site": "US", "planToken": token}, direct, remote
    finally:
        app.close()


@pytest.mark.parametrize("phase", ["find_direct_image_issues", "plan_snapshot", "start"])
def test_stop_during_review_never_submits(submission, monkeypatch, phase):
    call, params, direct, remote = submission
    entered, resume = threading.Event(), threading.Event()
    owner = call.app._publish._queue if phase == "start" else publish_service
    original = getattr(owner, phase)

    def hold(*args, **kwargs):
        entered.set()
        assert resume.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, phase, hold)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(call, "publish.start", **params)
        try:
            assert entered.wait(5)
            assert call("publish.queue")["running"]
            assert call("publish.stop")["stopping"]
            assert call("publish.stop")["stopping"]
        finally:
            resume.set()
        with pytest.raises(UserError, match="没有提交商品"):
            pending.result(timeout=5)

    state = call("publish.queue")
    assert not state["running"] and not state["stopping"]
    assert state["done"] == 0 and state["total"] == 2 and "没有提交" in state["note"]
    assert not direct.requests and not remote.published and not call("publish.tasks")
    assert all("确认发布" not in event["message"] for event in call("events.list"))

    # 用户重新确认可以再次开始，不继承上一次复核的停止信号。
    call("publish.start", **params)
    call.app._publish.wait()
    assert call("publish.queue")["accepted"] == 2
    assert len(direct.requests) == len(remote.published) == 1
