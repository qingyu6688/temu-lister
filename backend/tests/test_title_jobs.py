"""覆盖标题计划、首图隐私、生成中断和本机文件竞争。所有服务均在内存中模拟。"""

import base64
import io
import json
import os
import threading
import time
from pathlib import Path

import httpx
import pytest
from conftest import Caller
from PIL import Image

from lister import title_assets
from lister.app import Application
from lister.errors import UserError
from lister.title_assets import IMAGE_EDGE, checked_title


class FakeServer:
    def __init__(self):
        self.requests = []
        self.responses = []
        self.wait = threading.Event()
        self.entered = threading.Event()
        self.wait.set()

    def handle(self, request):
        self.requests.append(request)
        self.entered.set()
        if not self.wait.wait(5):
            raise httpx.ReadTimeout("模拟响应超时")
        if self.responses:
            return self.responses.pop(0)
        return httpx.Response(200, json={"output_text": f"Flower Print {len(self.requests)}"})


@pytest.fixture
def library(tmp_path):
    server = FakeServer()
    app = Application(tmp_path / "db", title_transport=httpx.MockTransport(server.handle))
    call = Caller(app)
    try:
        root = tmp_path / "商品"
        for name in ("A", "B", "C", "D", "E", "F"):
            folder = root / name
            folder.mkdir(parents=True)
            exif = Image.Exif()
            exif[270] = "private description"
            Image.new("RGB", (1200, 800), "red").save(folder / "1.jpg", exif=exif)
            Image.new("RGB", (800, 800), "green").save(folder / "2.jpg")
        (root / "A" / "title.txt").write_text("From file", encoding="utf-8")
        titles = tmp_path / "titles.csv"
        titles.write_text("folder,title\nB,From CSV\n", encoding="utf-8")
        call("products.import", path=str(root), titleCsv=str(titles))
        ids = [p["id"] for p in sorted(call("products.list"), key=lambda p: p["folderName"])]
        call("products.update", id=ids[2], title="From editor", sku="sku-c")
        assert not call("titles.settings")["ready"]
        assert call("titles.save", baseUrl="http://127.0.0.1:18088/v1", model="demo")["ready"]
        yield call, server, ids, root
    finally:
        server.wait.set()
        app.close()


def _finish(call, job):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        result = call("titles.status", jobId=job["jobId"])
        if result["state"] not in ("running", "cancelling"):
            return result
        time.sleep(0.005)
    pytest.fail("模拟生成未能按时结束")


def _generate(call, ids):
    plan = call("titles.plan", ids=ids)
    approved = [i["id"] for i in plan["items"] if not i["reason"]]
    return _finish(call, call("titles.start", planId=plan["planId"], ids=approved))


def test_t02_manual_review_preserves_all_original_titles_and_images(library):
    call, server, ids, root = library
    original = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    call("titles.save", batchLimit=2)
    plan = call("titles.plan", ids=ids)
    assert [bool(row["reason"]) for row in plan["items"]] == [True] * 3 + [False, False, True]
    assert not server.requests
    approved = {"planId": plan["planId"], "ids": ids[3:5]}
    for wrong in (ids, ids[3:4], ids[4:2:-1], [ids[3], ids[3]], [True]):
        with pytest.raises(UserError):
            call("titles.start", planId=plan["planId"], ids=wrong)
    job = _finish(call, call("titles.start", **approved))
    assert job["state"] == "completed" and job["done"] == len(server.requests) == 2
    with pytest.raises(UserError):
        call("titles.start", **approved)
    body = json.loads(server.requests[0].content)
    data_url = body["input"][0]["content"][1]["image_url"]
    assert len(body["input"][0]["content"]) == 2 and str(root) not in str(body)
    image = base64.b64decode(data_url.split(",")[1])
    assert b"private description" not in image
    with Image.open(io.BytesIO(image)) as thumb:
        assert thumb.format == "JPEG" and max(thumb.size) == IMAGE_EDGE and not thumb.getexif()
        assert thumb.getpixel((0, 0))[0] > 240
    assert not (root / "D" / "title.txt").exists() and not call("products.get", id=ids[3])["title"]
    for index in (3, 4):
        edit = {"id": ids[index], "title": f"  Approved  \n  Title {index}  "}
        params = {"jobId": job["jobId"], "items": [edit]}
        assert call("titles.apply", **params) == {"saved": [ids[index]], "skipped": []}
        with pytest.raises(UserError):
            call("titles.apply", **params)
    assert (root / "D" / "title.txt").read_text(encoding="utf-8").strip() == "Approved Title 3"
    assert call("products.get", id=ids[3])["status"] == "pending_config"
    call("products.import", path=str(root))
    assert [call("products.get", id=i)["title"] for i in ids] == [
        "From file",
        "From CSV",
        "From editor",
        "Approved Title 3",
        "Approved Title 4",
        "",
    ]
    assert all(p.read_bytes() == data for p, data in original.items())
    assert not call("publish.tasks") and not call("publish.batches")


def test_cancel_preserves_inflight_suggestion_and_prevents_new_requests(library):
    call, server, ids, _ = library
    server.wait.clear()
    plan = call("titles.plan", ids=ids)
    job = call("titles.start", planId=plan["planId"], ids=ids[3:])
    assert server.entered.wait(2)
    for method, args in [
        ("titles.save", dict(model="other")),
        ("titles.start", dict(planId=plan["planId"], ids=ids[3:])),
        ("products.delete", dict(ids=ids)),
        ("batch.start", dict(kind="preview", ids=ids)),
        ("publish.start", dict(ids=ids, shopId="7", site="US")),
        ("titles.apply", dict(jobId=job["jobId"], items=[])),
    ]:
        with pytest.raises(UserError, match="正在生成"):
            call(method, **args)
    with pytest.raises(UserError):
        call("titles.cancel", jobId="过期")
    assert call("titles.cancel", jobId=job["jobId"])["state"] == "cancelling"
    server.wait.set()
    state = _finish(call, job)
    assert state["state"] == "cancelled" and len(state["items"]) == len(server.requests) == 1
    assert state["items"][0]["title"]
    assert not call("products.get", id=ids[3])["title"]
    assert _generate(call, ids[3:4])["state"] == "completed"
    with pytest.raises(UserError):
        call("titles.status", jobId=job["jobId"])


def test_changed_settings_and_superseded_plan_cannot_send(library):
    call, server, ids, _ = library
    old = call("titles.plan", ids=ids)
    new = call("titles.plan", ids=ids)
    with pytest.raises(UserError):
        call("titles.start", planId=old["planId"], ids=ids[3:])
    call("titles.save", apiKey="test-value")
    with pytest.raises(UserError):
        call("titles.start", planId=new["planId"], ids=ids[3:])
    call("titles.save", model="")
    plan = call("titles.plan", ids=ids)
    assert not plan["ready"]
    with pytest.raises(UserError):
        call("titles.start", planId=plan["planId"], ids=ids[3:])
    assert not server.requests


def test_provider_failure_stops_without_retry_and_partial_results_are_usable(library):
    call, server, ids, root = library
    server.responses = [httpx.Response(200, json={"output_text": "Blue Leaf"}), httpx.Response(429)]
    job = _generate(call, ids)
    assert job["state"] == "failed" and job["error"] and job["done"] == len(server.requests) == 2
    item = {"id": ids[3], "title": "Edited Leaf"}
    for rows in (
        [item, item],
        [item, {"id": ids[4], "title": "Invalid"}],
        [{**item, "title": "中文"}],
    ):
        with pytest.raises(UserError):
            call("titles.apply", jobId=job["jobId"], items=rows)
    assert not (root / "D" / "title.txt").exists()
    assert call("titles.apply", jobId=job["jobId"], items=[item])["saved"] == [ids[3]]


def test_invalid_single_suggestion_does_not_poison_the_rest(library):
    call, server, ids, _ = library
    server.responses = [httpx.Response(200, json={"output_text": "这是中文"})]
    job = _generate(call, ids)
    assert job["state"] == "completed" and job["done"] == 3
    assert job["items"][0]["error"] and not job["items"][0]["title"]
    assert job["items"][1]["title"] and len(server.requests) == 3


def test_change_between_plan_and_send(library):
    call, server, ids, root = library
    plan = call("titles.plan", ids=ids)
    (root / "D" / "title.txt").write_bytes(b"")
    first = root / "E" / "1.jpg"
    stamp = first.stat().st_mtime_ns
    first.write_bytes((root / "E" / "2.jpg").read_bytes())
    os.utime(first, ns=(stamp, stamp))
    call("products.update", id=ids[-1], sku="keep", title="Manual")
    job = _finish(call, call("titles.start", planId=plan["planId"], ids=ids[3:]))
    assert all(i["error"] for i in job["items"])
    assert not server.requests
    assert all(i["reason"] for i in call("titles.plan", ids=ids[:4])["items"])


def test_recheck_cover_manual_title_and_deleted_item_before_apply(library):
    call, _, ids, root = library
    job = _generate(call, ids)
    images = call("products.get", id=ids[3])["images"]
    call("products.reorderImages", id=ids[3], imageIds=[i["id"] for i in reversed(images)])
    call("products.update", id=ids[4], title="Customer Title", sku="sku-e")
    call("products.delete", ids=[ids[-1]])
    edits = [{"id": i, "title": "Edited"} for i in ids[3:]]
    result = call("titles.apply", jobId=job["jobId"], items=edits)
    assert len(result["skipped"]) == 3 and not result["saved"]
    assert not any((root / f / "title.txt").exists() for f in "DEF")
    assert call("products.get", id=ids[4])["title"] == "Customer Title"


def test_external_file_wins_final_rename_and_database_rolls_back(library, monkeypatch):
    call, _, ids, root = library
    job = _generate(call, ids)
    original = os.rename

    def race(src, dst):
        if Path(dst).parent.name == "D":
            Path(dst).write_text("Other editor", encoding="utf-8")
        elif Path(dst).parent.name == "E":
            raise PermissionError
        original(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(title_assets.os, "rename", race)
        result = call(
            "titles.apply", jobId=job["jobId"], items=[{"id": i, "title": "Title"} for i in ids[3:]]
        )
    assert result["saved"] == [ids[5]] and len(result["skipped"]) == 2
    assert (root / "D" / "title.txt").read_text(encoding="utf-8") == "Other editor"
    assert not (root / "E" / "title.txt").exists()
    assert all(not call("products.get", id=i)["title"] for i in ids[3:5])
    assert not list(root.rglob("tmp*"))


def test_cannot_send_external_or_damaged_picture(library):
    call, server, ids, root = library
    with call.app._db.transaction() as conn:
        conn.execute(
            "UPDATE product_images SET path=? WHERE product_id=? AND position=0",
            (str(root / "A" / "2.jpg"), ids[3]),
        )
    (root / "E" / "1.jpg").write_bytes(b"not an image")
    (root / "F" / "1.jpg").unlink()
    plan = call("titles.plan", ids=ids)
    assert all(row["reason"] for row in plan["items"]) and not server.requests


def test_damaged_file_takes_no_quota_and_preview_matches_request(library):
    call, server, ids, root = library
    call("titles.save", batchLimit=1)
    (root / "D" / "1.jpg").write_bytes(b"broken")
    plan = call("titles.plan", ids=ids)
    assert [i["id"] for i in plan["items"] if not i["reason"]] == [ids[4]]
    for key in [ids[0], ids[3], ids[5], True]:
        with pytest.raises(UserError):
            call("titles.cover", planId=plan["planId"], id=key)
    preview = call("titles.cover", planId=plan["planId"], id=ids[4])
    assert not server.requests
    initial = call("titles.start", planId=plan["planId"], ids=[ids[4]])
    assert _finish(call, initial)["state"] == "completed"
    body = json.loads(server.requests[0].content)
    assert preview == body["input"][0]["content"][1]["image_url"]
    with pytest.raises(UserError):
        call("titles.cover", planId=plan["planId"], id=ids[4])
    assert not call.app._titles._job.plan.previews


@pytest.mark.parametrize(
    "value", ["", "  ", "数字", "Hello 世界", "123", "a\u200bb", "test" * 8, None]
)
def test_reject_bad_titles(value):
    with pytest.raises(UserError):
        checked_title(value, 20)
