"""用本地数据库和模拟回执验证批次续跑，不访问真实店铺。"""

import csv
import sqlite3
import threading
from contextlib import closing

import pytest
from conftest import Caller
from PIL import Image
from test_batch_rpc import wait_for
from test_publish import FakeDirect, FakeMiaoshou, products, publish, record, set_box

from lister.app import Application
from lister.database import DB_FILE_NAME
from lister.errors import UnknownOutcomeError, UnsentError, UserError

TARGET = {"shopId": "7", "site": "US"}


@pytest.fixture
def workspace(tmp_path):
    direct, remote = FakeDirect(), FakeMiaoshou()
    app = Application(tmp_path / "data", remote.client, direct, submit_interval=0)
    call = Caller(app)
    try:
        call("connection.save", appKey="k", appSecret="s")
        call("connection.test")
        call("template.save", **TARGET, shopTemplate="测试模板")
        root = tmp_path / "款式"
        for label in "ABCD":
            folder = root / label
            folder.mkdir(parents=True)
            (folder / "title.txt").write_text(f"Item {label}", encoding="utf-8")
            for number in range(3):
                Image.new("RGB", (800, 800)).save(folder / f"{number}.jpg")
        call("products.import", path=str(root))
        items = products(call)
        # 选择顺序特意不同于导入顺序和数据库主键顺序。
        yield call, direct, remote, [items[name]["id"] for name in "CABD"]
    finally:
        app.close()


def _stopped(call, direct, ids):
    direct.error = UnsentError("模拟断网")
    try:
        assert publish(call, *ids)["unsent"] == 1
    finally:
        direct.error = None
    batch = call("publish.batches")[0]
    assert batch["state"] == "stopped" and batch["pending"] == len(ids) - 1
    return batch["id"]


def _resume_params(call, batch_id, ids):
    job = call("batch.start", kind="plan", ids=ids, resumeBatchId=batch_id)
    state = wait_for(call, job["jobId"])
    assert state["state"] == "completed", state["error"]
    plan = state["result"]
    assert plan["resumeBatchId"] == batch_id
    assert [row["id"] for row in plan["items"]] == ids
    return {
        **TARGET,
        "ids": [row["id"] for row in plan["items"] if not row["blockers"]],
        "resumeBatchId": batch_id,
        "planToken": plan["planToken"],
    }


def _copy_database(call, destination):
    destination.mkdir()
    original = call.app._db.data_dir / DB_FILE_NAME
    with (
        closing(sqlite3.connect(original)) as source,
        closing(sqlite3.connect(destination / DB_FILE_NAME)) as target,
    ):
        source.backup(target)


def test_t11_stop_resume_twice_and_keep_deleted_receipt(workspace, monkeypatch):
    call, direct, remote, ids = workspace
    set_box(call, "D", "906")
    plan = call("publish.plan", ids=ids)
    assert call("publish.batches") == []
    submit = direct.publish

    def stop_during_submit(request):
        call("publish.stop")
        return submit(request)

    with monkeypatch.context() as patch:
        patch.setattr(direct, "publish", stop_during_submit)
        call("publish.start", ids=ids, planToken=plan["planToken"], **TARGET)
        call.app._publish.wait()
        first = call("publish.batches")[0]
        batch_id = first["id"]
        assert first["state"] == "stopped" and first["pending"] == first["resumable"] == 3
        params = _resume_params(call, batch_id, ids[1:])
        assert call("publish.batches") == [first] and len(direct.requests) == 1
        call("publish.start", **params)
        call.app._publish.wait()
    params = _resume_params(call, batch_id, ids[2:])
    call("publish.start", **params)
    call.app._publish.wait()
    assert [req.title for req in direct.requests] == ["Item C", "Item A", "Item B"]
    assert [req["detailIds"] for req in remote.published] == [[906]]
    assert len(call("publish.batches")) == 1
    call("products.delete", ids=[ids[0]])
    detail = call("publish.batch", batchId=batch_id)
    assert detail["state"] == "completed" and detail["total"] == 4
    assert detail["pending"] == detail["resumable"] == 0
    assert detail["rounds"] == len(detail["runs"]) == 3
    runs = sorted(detail["runs"], key=lambda run: run["number"])
    assert [(r["total"], r["started"]) for r in runs] == [(4, 1), (3, 1), (2, 2)]
    rows = detail["items"]
    assert [row["round"] for row in rows] == [1, 2, 3, 3]
    assert [row["collectBoxId"] for row in rows] == ["7001", "7002", "7003", "906"]
    assert rows[0]["productId"] is None and rows[0]["title"] == "Item C"
    assert all(row["outcome"] == "accepted" and not row["resumable"] for row in rows)


def test_unsent_is_not_pending_and_cannot_be_replayed(workspace):
    call, direct, _, ids = workspace
    batch_id = _stopped(call, direct, ids)
    rows = call("publish.batch", batchId=batch_id)["items"]
    assert rows[0]["outcome"] == "unsent" and not rows[0]["resumable"]
    assert "模拟断网" in rows[0]["message"]
    assert [row["productId"] for row in rows if row["resumable"]] == ids[1:]
    params = _resume_params(call, batch_id, ids[1:])
    call("publish.start", **params)
    call.app._publish.wait()
    with pytest.raises(UserError):
        call("publish.start", **params)
    assert [req.title for req in direct.requests] == [f"Item {name}" for name in "CABD"]
    assert call("publish.batch", batchId=batch_id)["items"][0]["outcome"] == "unsent"


def test_resume_refuses_other_batch_wrong_order_or_missing_confirmation(workspace):
    call, direct, _, ids = workspace
    first = _stopped(call, direct, ids[:3])
    second = _stopped(call, direct, [ids[3], ids[1], ids[2]])
    pending = ids[1:3]
    params = _resume_params(call, first, pending)
    normal = call("publish.plan", ids=pending)
    for changed in [
        {"resumeBatchId": second},
        {"planToken": normal["planToken"]},
        {"planToken": ""},
        {"ids": ids[:3]},
        {"ids": pending[::-1]},
        {"ids": [ids[1], ids[1]]},
        {"ids": [ids[1], ids[3]]},
    ]:
        with pytest.raises(UserError):
            call("publish.start", **(params | changed))
    with pytest.raises(UserError):
        call("publish.start", ids=pending, resumeBatchId=first, **TARGET)
    for wrong_ids in [ids[:3], pending[::-1], [ids[3]]]:
        with pytest.raises(UserError):
            call("publish.plan", ids=wrong_ids, resumeBatchId=first)
    assert len(direct.requests) == 2 and all(b["rounds"] == 1 for b in call("publish.batches"))


def test_invalid_batch_id_cannot_fall_back_to_new_batch(workspace):
    call, direct, _, ids = workspace
    _stopped(call, direct, ids)
    pending = ids[1:]
    token = call("publish.plan", ids=pending)["planToken"]
    for value in [False, True, 0, -1, 1.0, "1", 2**63, 999]:
        with pytest.raises(UserError):
            call("publish.batch", batchId=value)
        with pytest.raises(UserError):
            call("publish.start", ids=pending, planToken=token, resumeBatchId=value, **TARGET)
    assert len(direct.requests) == len(call("publish.batches")) == 1


def test_resume_rechecks_shop_and_files_before_start(workspace, tmp_path):
    call, direct, _, ids = workspace
    batch_id = _stopped(call, direct, ids)
    params = _resume_params(call, batch_id, ids[1:])
    Image.new("RGB", (800, 800), "red").save(tmp_path / "款式" / "A" / "0.jpg")
    with pytest.raises(UserError):
        call("publish.start", **params)
    call("template.save", shopId="8", site="US", shopTemplate="二店模板")
    with pytest.raises(UserError):
        call("publish.plan", ids=ids[1:], resumeBatchId=batch_id)
    with pytest.raises(UserError):
        call("publish.start", **(params | {"shopId": "8"}))
    assert len(direct.requests) == 1 and call("publish.batches")[0]["rounds"] == 1


def test_deleted_pending_product_is_not_restored_by_reimport(workspace, tmp_path):
    call, direct, _, ids = workspace
    batch_id = _stopped(call, direct, ids)
    call("products.delete", ids=[ids[1]])
    call("products.import", path=str(tmp_path / "款式"))
    detail = call("publish.batch", batchId=batch_id)
    deleted = detail["items"][1]
    assert deleted["productId"] is None and deleted["reason"] and not deleted["resumable"]
    assert detail["pending"] == 3 and detail["resumable"] == 2
    params = _resume_params(call, batch_id, ids[2:])
    call("publish.start", **params)
    call.app._publish.wait()
    assert [req.title for req in direct.requests] == ["Item C", "Item B", "Item D"]


def test_another_batch_attempt_prevents_resume_even_if_unsent(workspace):
    call, direct, _, ids = workspace
    original = _stopped(call, direct, ids)
    params = _resume_params(call, original, ids[1:])
    _stopped(call, direct, ids[1:])
    # 另一个批次也因断网而停止。只检查商品当前状态不足以识别这次尝试。
    detail = call("publish.batch", batchId=original)
    assert detail["pending"] == 3 and detail["resumable"] == 2
    attempted = detail["items"][1]
    assert attempted["reason"] and not attempted["resumable"]
    with pytest.raises(UserError):
        call("publish.start", **params)
    assert len(direct.requests) == 2


def test_blocked_item_can_be_fixed_and_checked_in_another_round(workspace):
    call, direct, _, ids = workspace
    original = _stopped(call, direct, ids)
    call("products.update", id=ids[2], title="", sku="B")
    params = _resume_params(call, original, ids[1:])
    assert params["ids"] == [ids[1], ids[3]]
    call("publish.start", **params)
    call.app._publish.wait()
    detail = call("publish.batch", batchId=original)
    assert detail["pending"] == detail["resumable"] == 1
    assert detail["items"][2]["round"] is None
    call("products.update", id=ids[2], title="Item B", sku="B")
    call("publish.start", **_resume_params(call, original, [ids[2]]))
    call.app._publish.wait()
    detail = call("publish.batch", batchId=original)
    assert [item["round"] for item in detail["items"]] == [1, 2, 3, 2]
    assert [req.title for req in direct.requests] == [f"Item {name}" for name in "CADB"]


def test_restart_during_submit_keeps_inflight_out_of_resume(workspace, tmp_path, monkeypatch):
    call, direct, remote, ids = workspace
    entered, release = threading.Event(), threading.Event()
    submit = direct.publish

    def hold_submit(request):
        request.on_created("7001")
        entered.set()
        assert release.wait(10)
        return submit(request)

    with monkeypatch.context() as patch:
        patch.setattr(direct, "publish", hold_submit)
        call("publish.start", ids=ids, **TARGET)
        try:
            assert entered.wait(5)
            batch_id = call("publish.batches")[0]["id"]
            live = call("publish.batch", batchId=batch_id)
            assert live["state"] == "running" and live["total"] == 4
            assert live["items"][0]["outcome"] == "submitting"
            # 复制程序中断时的数据库，保留正在提交的记录，独立验证重启。
            _copy_database(call, tmp_path / "恢复")
        finally:
            call("publish.stop")
            release.set()
            call.app._publish.wait()
    restarted = Application(tmp_path / "恢复", remote.client, direct, submit_interval=0)
    try:
        restored = Caller(restarted)
        detail = restored("publish.batch", batchId=batch_id)
        assert detail["state"] == "interrupted" and detail["resumable"] == 3
        assert detail["items"][0]["outcome"] == "unknown"
        assert detail["items"][0]["collectBoxId"] == "7001"
        assert not detail["items"][0]["resumable"]
        params = _resume_params(restored, batch_id, ids[1:])
        assert len(direct.requests) == 1
        restored("publish.start", **params)
        restarted._publish.wait()
        assert [req.title for req in direct.requests] == [f"Item {name}" for name in "CABD"]
    finally:
        restarted.close()


def test_export_includes_pending_and_escapes_spreadsheet_formulas(workspace, tmp_path):
    call, direct, _, ids = workspace
    call("products.update", id=ids[0], title="Item C", sku="=1+1")
    batch_id = _stopped(call, direct, ids)
    path = tmp_path / "本批.csv"
    result = call("publish.exportBatch", batchId=batch_id, path=str(path))
    assert result["path"] == str(path)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header, *rows = csv.reader(stream)
    assert len(rows) == 4 and all(len(row) == len(header) for row in rows)
    assert "'=1+1" in rows[0] and "模拟断网" in ",".join(rows[0])
    assert all(row[header.index("提交回执")] == "未开始" for row in rows[1:])
    assert all(f"Item {name}" in row for row, name in zip(rows, "CABD", strict=True))
    assert len(direct.requests) == 1


def test_delete_while_publishing_cannot_break_following_items(workspace, monkeypatch):
    call, direct, _, ids = workspace
    submit = direct.publish
    attempted = []

    def try_delete(request):
        if not attempted:
            with pytest.raises(UserError, match="队列"):
                call("products.delete", ids=ids[1:])
            attempted.append(True)
        return submit(request)

    monkeypatch.setattr(direct, "publish", try_delete)
    assert publish(call, *ids)["accepted"] == 4
    assert attempted and len(direct.requests) == 4


def test_interrupted_round_cannot_consume_more_items(workspace, monkeypatch):
    call, direct, _, ids = workspace
    submit = direct.publish

    def recover(request):
        call.app._publish._store.recover_interrupted()
        return submit(request)

    monkeypatch.setattr(direct, "publish", recover)
    publish(call, *ids)
    detail = call("publish.batch", batchId=1)
    assert detail["state"] == "interrupted" and detail["resumable"] == 3
    assert [i["outcome"] for i in detail["items"]] == ["unknown"] + ["pending"] * 3
    assert len(direct.requests) == 1


def test_sync_backfills_box_without_rewriting_attempt(workspace, tmp_path):
    call, direct, remote, ids = workspace
    direct.error = UnknownOutcomeError("模拟创建超时")
    assert publish(call, ids[0])["unknown"] == 1
    remote.records = [record(901, title="Item C", box="812")]
    assert call("publish.sync")["updated"] == 1
    row = call("publish.batch", batchId=1)["items"][0]
    assert row["collectBoxId"] == "812" and row["outcome"] == "unknown"
    assert call("publish.tasks")[0]["status"] == "published"
    export = call("publish.exportBatch", batchId=1, path=str(tmp_path / "补全.csv"))
    with open(export["path"], encoding="utf-8-sig", newline="") as f:
        assert next(csv.DictReader(f))["采集箱 ID"] == "812"
