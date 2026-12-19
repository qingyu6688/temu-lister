"""回查、重试、解锁只使用模拟页面和内存中的妙手响应。"""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from conftest import Caller
from PIL import Image
from test_publish import (
    FakeDirect,
    FakeMiaoshou,
    age_attempts,
    products,
    publish,
    record,
    set_box,
)

from lister.app import Application
from lister.errors import RejectedError, UnknownOutcomeError, UserError
from lister.publish_sync import merge_records


@pytest.fixture
def workspace(tmp_path):
    remote, direct = FakeMiaoshou(), FakeDirect()
    app = Application(tmp_path / "data", remote.client, direct, submit_interval=0)
    call = Caller(app)
    try:
        call("connection.save", appKey="k", appSecret="s")
        call("connection.test")
        call("template.save", shopId="7", site="US", shopTemplate="测试模板")
        folder = tmp_path / "款式" / "A"
        folder.mkdir(parents=True)
        for n in range(3):
            Image.new("RGB", (800, 800)).save(folder / f"{n}.jpg")
        (folder / "title.txt").write_text("Test item", encoding="utf-8")
        call("products.import", path=str(folder.parent))
        yield call, remote, direct, products(call)["A"]["id"]
    finally:
        app.close()


def test_rejected_box_survives_delete_and_reimport_by_alias(workspace, tmp_path):
    call, remote, direct, item = workspace
    direct.error = RejectedError("模拟拒绝", collect_box_id="900")
    assert publish(call, item)["rejected"] == 1
    call("products.delete", ids=[item])
    alias = str(tmp_path / "款式" / "历史" / ".." / "A")
    with call.app._db.transaction() as conn:
        conn.execute("UPDATE publish_tasks SET folder_path = ?", (alias,))
    call("products.import", path=str(tmp_path / "款式"))
    new_id = products(call)["A"]["id"]
    plan = call("publish.plan", ids=[new_id])["items"][0]
    assert (plan["route"], plan["collectBoxId"]) == ("collect_box", "900")
    assert publish(call, new_id)["accepted"] == 1
    assert remote.published[0]["detailIds"] == [900]
    assert len(direct.requests) == 1


def test_duplicate_product_ids_cannot_create_twice(workspace):
    call, _, direct, item = workspace
    with pytest.raises(UserError, match="重复"):
        publish(call, item, item)
    assert not direct.requests


def test_failed_record_within_five_minutes_cannot_unlock_new_attempt(workspace):
    call, remote, _, item = workspace
    set_box(call, "A", "900")
    publish(call, item)
    remote.records = [
        record(3, box="900", status="fail", created=datetime.now() - timedelta(minutes=1))
    ]
    call("publish.sync")
    assert products(call)["A"]["status"] == "submitted"
    with pytest.raises(UserError, match="已经提交"):
        publish(call, item)


def test_already_observed_receipt_cannot_be_reused_even_in_same_second(workspace):
    call, remote, _, item = workspace
    set_box(call, "A", "900")
    publish(call, item)
    remote.records = [
        record(3, box="900", status="fail", created=datetime.now() + timedelta(seconds=5))
    ]
    call("publish.sync")
    assert products(call)["A"]["status"] == "publish_failed"
    publish(call, item)
    call("publish.sync")
    assert products(call)["A"]["status"] == "submitted"
    remote.records.append(record(4, box="900"))
    call("publish.sync")
    assert products(call)["A"]["status"] == "published"


def test_remote_unknown_status_cannot_be_released(workspace):
    call, remote, _, item = workspace
    set_box(call, "A", "900")
    publish(call, item)
    age_attempts(call, 10)
    remote.records = [record(3, box="900", status="pending_review")]
    call("publish.sync")
    task = call("publish.tasks")[0]
    assert task["status"] == "publish_unknown"
    assert (task["remoteTaskId"], task["canRelease"]) == ("3", False)
    with pytest.raises(UserError, match="已有发布记录"):
        call("publish.release", id=task["id"])
    assert products(call)["A"]["status"] == "publish_unknown"


def test_failed_sync_revokes_release_and_new_check_can_restore_it(workspace, monkeypatch):
    call, _, direct, item = workspace
    direct.error = UnknownOutcomeError("模拟超时")
    publish(call, item)
    task = call("publish.tasks")[0]
    assert (task["remoteTaskId"], task["canRelease"]) == ("", False)
    call("publish.sync")
    assert call("publish.tasks")[0]["canRelease"] is False
    age_attempts(call, 10)
    call("publish.sync")
    assert call("publish.tasks")[0]["canRelease"] is True

    def interrupted(*args):
        raise UserError("模拟回查异常")

    with monkeypatch.context() as patch:
        patch.setattr("lister.miaoshou.MiaoshouClient.list_publish_records", interrupted)
        with pytest.raises(UserError, match="模拟回查异常"):
            call("publish.sync")
    assert call("publish.tasks")[0]["canRelease"] is False
    with pytest.raises(UserError, match="先同步"):
        call("publish.release", id=task["id"])
    call("publish.sync")
    assert call("publish.tasks")[0]["canRelease"] is True
    call("publish.release", id=task["id"])
    assert call("publish.tasks")[0]["canRelease"] is False


def test_receipt_missing_expected_box_is_not_proof_of_non_submission(workspace):
    call, remote, direct, item = workspace
    direct.error = UnknownOutcomeError("模拟超时", collect_box_id="900")
    publish(call, item)
    age_attempts(call, 10)
    remote.records = [record(3, title="Test item", status="fail")]
    call("publish.sync")
    task = call("publish.tasks")[0]
    assert (task["status"], task["collectBoxId"]) == ("publish_unknown", "900")
    assert not task["remoteTaskId"] and not task["canRelease"]
    with pytest.raises(UserError, match="先同步"):
        call("publish.release", id=task["id"])


def test_existing_platform_id_blocks_release_even_when_remote_id_is_missing(workspace):
    call, _, direct, item = workspace
    direct.error = UnknownOutcomeError("模拟超时")
    publish(call, item)
    age_attempts(call, 10)
    with call.app._db.transaction() as conn:
        conn.execute("UPDATE publish_tasks SET platform_item_id = '9912'")
    call("publish.sync")
    task = call("publish.tasks")[0]
    assert not task["canRelease"]
    with pytest.raises(UserError, match="已有发布记录"):
        call("publish.release", id=task["id"])


@pytest.mark.parametrize("kind", ["重复", "无时间", "无任务号", "分页不完整"])
def test_incomplete_or_ambiguous_results_revoke_earlier_release_permission(workspace, kind):
    call, _, direct, item = workspace
    direct.error = UnknownOutcomeError("模拟超时")
    publish(call, item)
    age_attempts(call, 10)
    call("publish.sync")
    records = [record(1, box="1", title="Test item")]
    if kind == "重复":
        records.append(record(2, box="2", title="Test item"))
    elif kind == "无时间":
        records[0]["gmtCreate"] = ""
    elif kind == "无任务号":
        records[0]["moveCollectTaskDetailId"] = ""
    merge_records(call.app._db, records, kind != "分页不完整", {"美国站": "US"})
    task = call("publish.tasks")[0]
    assert (task["status"], task["collectBoxId"]) == ("publish_unknown", "")
    assert task["canRelease"] is False
    with pytest.raises(UserError, match="先同步"):
        call("publish.release", id=task["id"])


def test_title_match_uses_site_and_needs_unique_counterpart(workspace):
    call, remote, direct, item = workspace
    direct.error = UnknownOutcomeError("模拟超时")
    publish(call, item)
    remote.records = [record(1, box="810", title="Test item", siteName="加拿大", publishSite="CA")]
    call("publish.sync")
    assert products(call)["A"]["status"] == "publish_unknown"
    remote.records.append(record(2, box="820", title="Test item"))
    call("publish.sync")
    assert products(call)["A"]["collectBoxId"] == "820"


def test_synced_earlier_failure_cannot_hide_later_success(workspace):
    call, remote, _, item = workspace
    set_box(call, "A", "900")
    old = datetime.now() - timedelta(minutes=5)
    remote.records = [record(1, box="900", status="fail", created=old), record(2, box="900")]
    call("publish.sync")
    call("publish.sync")
    assert len(call("publish.tasks")) == 2
    assert products(call)["A"]["status"] == "published"
    with pytest.raises(UserError, match="已经发布"):
        publish(call, item)


@pytest.mark.parametrize("local_attempt", [True, False])
def test_later_manual_publish_after_observed_failure_is_still_protected(workspace, local_attempt):
    call, remote, _, item = workspace
    set_box(call, "A", "900")
    if local_attempt:
        publish(call, item)
    remote.records = [record(1, box="900", status="fail")]
    call("publish.sync")
    assert products(call)["A"]["status"] == "publish_failed"
    remote.records.append(record(2, box="900"))
    call("publish.sync")
    call("publish.sync")
    assert products(call)["A"]["status"] == "published"
    with pytest.raises(UserError, match="已经发布"):
        publish(call, item)


def test_superseded_processing_record_does_not_reappear_as_an_external_task(workspace):
    call, remote, _, item = workspace
    set_box(call, "A", "900")
    publish(call, item)
    remote.records = [
        record(1, box="900", status="processing"),
        record(2, box="900", status="fail", created=datetime.now() + timedelta(seconds=10)),
    ]
    call("publish.sync")
    call("publish.sync")
    assert len(call("publish.tasks")) == 1
    assert publish(call, item)["accepted"] == 1


def test_different_live_products_with_same_source_block_publish(workspace, tmp_path):
    call, _, direct, item = workspace
    alias = str(tmp_path / "款式" / "历史" / ".." / "A")
    with call.app._db.transaction() as conn:
        conn.execute(
            "INSERT INTO products(folder_name,folder_path,title,sku,status,created_at,updated_at) "
            "VALUES ('A', ?, 'Test', 'other', 'pending_config', '', '')",
            (alias,),
        )
    with pytest.raises(UserError, match="同一来源"):
        publish(call, item)
    assert not direct.requests


def test_pending_sync_prevents_start_release_and_parallel_sync(workspace, monkeypatch):
    call, _, direct, item = workspace
    service = call.app._publish
    entered, finish = threading.Event(), threading.Event()

    def pause(*args):
        entered.set()
        assert finish.wait(5)
        return [], True

    monkeypatch.setattr("lister.miaoshou.MiaoshouClient.list_publish_records", pause)
    with ThreadPoolExecutor(max_workers=1) as executor:
        job = executor.submit(service.sync)
        try:
            assert entered.wait(5)
            assert service.is_busy()
            with pytest.raises(UserError, match="回查"):
                service.start([item], "7", "US")
            with pytest.raises(UserError, match="回查"):
                service.release(1)
            with pytest.raises(UserError, match="回查"):
                service.sync()
        finally:
            finish.set()
        assert job.result()["complete"]
    assert not service.is_busy()
    assert not direct.requests


def test_confirmed_plan_rejects_changed_template(workspace):
    call, _, direct, item = workspace
    token = call("publish.plan", ids=[item])["planToken"]
    call("template.save", shopId="7", site="US", shopTemplate="不同模板")
    with pytest.raises(UserError, match="重新打开确认页"):
        call("publish.start", ids=[item], shopId="7", site="US", planToken=token)
    assert not direct.requests
