"""本地校验的进度、互斥、取消和关闭行为，不访问任何真实店铺。"""

import json
import threading
import time
from pathlib import Path

import pytest
from conftest import Caller
from PIL import Image
from test_publish import FakeDirect, FakeMiaoshou

from lister import publish_service
from lister.app import Application
from lister.batch import BatchChecks, CheckJob
from lister.errors import UserError


@pytest.fixture
def batch(tmp_path):
    direct, remote = FakeDirect(), FakeMiaoshou()
    app = Application(tmp_path / "data", remote.client, direct, submit_interval=0)
    call = Caller(app)
    try:
        call("connection.save", appKey="k", appSecret="s")
        call("connection.test")
        call("template.save", shopId="7", site="US", productTemplate="样例")
        for label in ["A", "B", "C"]:
            folder = tmp_path / "商品" / label
            folder.mkdir(parents=True)
            if label != "B":
                (folder / "title.txt").write_text(f"Test {label}", encoding="utf8")
            for index in range(3):
                Image.new("RGB", (800, 800)).save(folder / f"{index}.jpg")
        call("products.import", path=str(folder.parent))
        ids = [p["id"] for p in call("products.list")]
        yield call, ids, direct, remote
    finally:
        app.close()


def wait_for(call, job_id):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        status = call("batch.status", jobId=job_id)
        if status["state"] not in ("running", "cancelling"):
            return status
        time.sleep(0.005)
    pytest.fail("校验任务超时")


@pytest.mark.parametrize("kind", ["preview", "plan", "export"])
def test_complete_matches_sync_and_has_no_publish_side_effects(batch, tmp_path, kind):
    call, ids, direct, remote = batch
    args = {"path": str(tmp_path / "预览.json")} if kind == "export" else {}
    start = call("batch.start", kind=kind, ids=ids, **args)
    assert start["state"] == "running" and start["done"] == 0
    state = wait_for(call, start["jobId"])
    assert state["state"] == "completed"
    assert state["total"] == state["done"] == 3 and state["issues"] == 1
    if kind == "plan":
        assert state["result"] == call("publish.plan", ids=ids)
    else:
        report = state["result"]
        if kind == "export":
            report = json.loads(Path(report["path"]).read_text(encoding="utf8"))["products"]
        assert report == call("products.validate", ids=ids)
    assert not call("publish.tasks") and not direct.requests and not remote.published


@pytest.mark.parametrize("kind", ["preview", "plan", "export"])
def test_cancel_after_one_item_blocks_edits_and_discards_partial_results(
    batch, monkeypatch, tmp_path, kind
):
    call, ids, direct, remote = batch
    path = tmp_path / "原有预览.json"
    path.write_bytes(b"original")
    started = threading.Event()
    resume = threading.Event()
    advance = CheckJob.advance

    def pause(job, issue):
        advance(job, issue)
        started.set()
        assert resume.wait(5)

    monkeypatch.setattr(CheckJob, "advance", pause)
    args = {"path": str(path)} if kind == "export" else {}
    job = call("batch.start", kind=kind, ids=ids, **args)["jobId"]
    try:
        assert started.wait(5)
        assert call("batch.status", jobId=job)["done"] == 1
        with pytest.raises(UserError, match="正在批量校验"):
            call("batch.start", kind="preview", ids=ids)
        with pytest.raises(UserError, match="正在批量校验"):
            call("products.delete", ids=ids)
        with pytest.raises(UserError, match="正在批量校验"):
            call("publish.start", ids=ids, shopId="7", site="US")
        for _ in range(2):
            assert call("batch.cancel", jobId=job)["state"] == "cancelling"
    finally:
        resume.set()
    state = wait_for(call, job)
    assert state["state"] == "cancelled" and state["result"] is None
    assert path.read_bytes() == b"original"
    assert not call("publish.tasks") and not direct.requests and not remote.published
    retry = call("batch.start", kind="preview", ids=ids)
    with pytest.raises(UserError, match="失效"):
        call("batch.cancel", jobId=job)
    assert wait_for(call, retry["jobId"])["state"] == "completed"


@pytest.mark.parametrize("ids", [[], [1, 1], [0], [True], ["1"], None, [2**63]])
def test_bad_range_does_not_start(call, ids):
    with pytest.raises(UserError):
        call("batch.start", kind="preview", ids=ids)


def test_invalid_kind_or_path(call):
    with pytest.raises(UserError, match="类型"):
        call("batch.start", kind="publish", ids=[1])
    with pytest.raises(UserError, match="JSON"):
        call("batch.start", kind="export", ids=[1], path="preview.sqlite3")


def test_invalid_item_reports_failure_and_releases_slot(batch):
    call, ids, _, _ = batch
    job = call("batch.start", kind="preview", ids=[max(ids) + 1])
    state = wait_for(call, job["jobId"])
    assert state["state"] == "failed" and state["error"] and state["result"] is None
    retry = call("batch.start", kind="preview", ids=ids)
    assert wait_for(call, retry["jobId"])["state"] == "completed"


def test_commit_wins_over_late_cancel():
    job = CheckJob("export", 1)
    job.advance(False)
    job.before_write()
    job.cancel()
    assert job.snapshot()["phase"] == "writing"
    job.finish({"path": "output.json"})
    assert job.snapshot()["state"] == "completed"


def test_close_waits_for_worker():
    entered = threading.Event()

    def run(job, ids, path):
        entered.set()
        while True:
            job.checkpoint()
            time.sleep(0.002)

    manager = BatchChecks(run)
    request = {"kind": "preview", "ids": [1]}
    start = manager.start(request)
    assert entered.wait(3)
    manager.close()
    assert manager.status(start["jobId"])["state"] == "cancelled"
    with pytest.raises(UserError, match="退出"):
        manager.start(request)


def test_connection_refresh_cannot_invalidate_target_during_submission(batch, monkeypatch):
    call, ids, direct, _ = batch
    selected = [ids[0]]
    token = call("publish.plan", ids=selected)["planToken"]
    snapshot = publish_service.plan_snapshot

    def refresh(*args, **kwargs):
        with pytest.raises(UserError, match="刷新店铺"):
            call("connection.test")
        return snapshot(*args, **kwargs)

    monkeypatch.setattr(publish_service, "plan_snapshot", refresh)
    call("publish.start", ids=selected, shopId="7", site="US", planToken=token)
    call.app._publish.wait()
    assert len(direct.requests) == 1
    assert call("template.get")["shopId"] == "7"
