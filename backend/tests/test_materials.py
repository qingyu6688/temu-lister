"""素材确认依赖商品状态和实际文件，所有测试都在临时目录执行。"""

import base64
import io
import os
import sqlite3

import pytest
from PIL import Image

from lister.errors import UserError


@pytest.fixture
def item(call, tmp_path):
    directory = tmp_path / "总目录" / "款式甲"
    directory.mkdir(parents=True)
    for name in ("2.png", "3.png", "1.png"):
        Image.new("RGB", (120, 120), "red").save(directory / name, compress_level=0)
    (directory / "title.txt").write_text("Cotton Wall Art", encoding="utf-8")
    call("products.import", path=str(directory.parent))
    return call("products.list")[0]["id"], directory


def replace(folder, name="1.png", color="blue"):
    file = folder / name
    stamp = file.stat()
    Image.new("RGB", (120, 120), color).save(file, compress_level=0)
    os.utime(file, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert file.stat().st_size == stamp.st_size


def accept(call, key, review):
    return call("materials.accept", id=key, token=review["token"])


def test_content_and_title_review_preserves_order_and_does_not_write_sources(call, item):
    key, directory = item
    old = call("products.get", id=key)
    order = [image["id"] for image in reversed(old["images"])]
    call("products.reorderImages", id=key, imageIds=order)
    replace(directory)
    (directory / "2.png").unlink()
    for name in ("10.png", "9.png"):
        Image.new("RGB", (100, 300)).save(directory / name)
    (directory / "title.txt").write_text("Linen  Canvas", encoding="utf-8")
    source = {file: file.read_bytes() for file in directory.iterdir()}
    review = call("materials.inspect", id=key)
    assert review["changed"] and review["canAccept"] and not review["legacy"]
    assert review["title"] == old["title"] and review["nextTitle"] == "Linen Canvas"
    assert [(i["name"], i["kind"]) for i in review["images"]] == [
        ("3.png", "unchanged"),
        ("1.png", "replaced"),
        ("9.png", "added"),
        ("10.png", "added"),
        ("2.png", "removed"),
    ]
    assert call("products.get", id=key)["title"] == old["title"]
    result = accept(call, key, review)
    assert result == {"version": 2}
    new = call("products.get", id=key)
    assert new["title"] == "Linen Canvas" and new["sku"] == old["sku"]
    assert [i["fileName"] for i in new["images"]] == ["3.png", "1.png", "9.png", "10.png"]
    assert new["coverImageId"] == order[0] and old["id"] == new["id"]
    assert {file: file.read_bytes() for file in directory.iterdir()} == source
    updated = call("materials.inspect", id=key)
    assert not updated["changed"] and not updated["canAccept"]
    assert [h["version"] for h in updated["history"]] == [2, 1]
    assert "替换 1 张" in updated["history"][0]["summary"]
    with pytest.raises(UserError):
        accept(call, key, review)
    with pytest.raises(UserError):
        accept(call, key, updated)


def test_reimport_holds_replacement_and_manual_title(call, item):
    key, folder = item
    call("products.update", id=key, title="Hand edited", sku="SKU-1")
    replace(folder)
    for _ in range(2):
        result = call("products.import", path=str(folder.parent))
        assert result["updated"] == 0 and result["pending"] == 1
        assert result["warnings"] and call("products.counts")["reviewPending"] == 1
    assert call("products.list", status="material_pending") == call(
        "products.list", query="素材待核对"
    )
    assert not call("products.get", id=key)["canReorder"]
    assert call("products.setCovers", ids=[key], position=2)["updated"] == 0
    review = call("materials.inspect", id=key)
    assert review["manualTitle"] and review["nextTitle"] == "Hand edited"
    assert review["fileTitle"] == "Cotton Wall Art"
    assert len(review["history"]) == 1
    accept(call, key, review)
    assert call("products.counts")["reviewPending"] == 0
    assert not call("products.list", status="material_pending")
    fresh = call("products.get", id=key)
    assert fresh["title"] == "Hand edited" and fresh["titleSource"] == "manual"
    assert fresh["canReorder"] and fresh["sku"] == "SKU-1"


@pytest.mark.parametrize(
    "change", ["bytes", "title", "sku", "order", "removed", "added", "deleted"]
)
def test_changed_during_review_refused(call, item, change):
    key, folder = item
    replace(folder)
    review = call("materials.inspect", id=key)
    if change == "bytes":
        replace(folder, color="green")
    elif change == "title":
        (folder / "title.txt").write_text("Changed title", encoding="utf-8")
    elif change == "sku":
        call("products.update", id=key, title=review["title"], sku="New")
    elif change == "order":
        ids = [i["id"] for i in call("products.get", id=key)["images"]]
        call("products.reorderImages", id=key, imageIds=ids[::-1])
    elif change == "removed":
        (folder / "2.png").unlink()
    elif change == "added":
        Image.new("RGB", (10, 10)).save(folder / "4.png")
    else:
        call("products.delete", ids=[key])
    with pytest.raises(UserError):
        accept(call, key, review)
    assert len(call.app._db.query("SELECT * FROM material_versions")) == 1


def test_review_legacy_baseline_is_explicit_and_history_survives_deletion(call, item):
    key, folder = item
    with call.app._db.transaction() as conn:
        conn.execute("UPDATE product_images SET content_digest=''")
        conn.execute("DELETE FROM material_versions")
    replace(folder)
    review = call("materials.inspect", id=key)
    assert review["legacy"] and all(i["kind"] == "unknown" for i in review["images"])
    assert review["history"] == []
    assert call("products.import", path=str(folder.parent))["pending"] == 1
    assert accept(call, key, call("materials.inspect", id=key)) == {"version": 1}
    assert not call("materials.inspect", id=key)["legacy"]
    call("products.delete", ids=[key])
    call("products.import", path=str(folder.parent))
    next_key = call("products.list")[0]["id"]
    rows = call("materials.inspect", id=next_key)["history"]
    assert [i["version"] for i in rows] == [2, 1]


@pytest.mark.parametrize("error", ["empty", "missing", "broken", "truncated", "large_title"])
def test_review_read_error_does_not_remove_original_records(call, item, error):
    key, folder = item
    before = call("products.get", id=key)
    if error == "empty":
        for path in folder.glob("*.png"):
            path.unlink()
    elif error == "missing":
        folder.rename(folder.with_name("已移动"))
    elif error == "broken":
        (folder / "4.png").write_bytes(b"invalid")
    elif error == "truncated":
        file = folder / "1.png"
        file.write_bytes(file.read_bytes()[:256])
    else:
        (folder / "title.txt").write_bytes(b"x" * 65537)
    report = call("materials.inspect", id=key)
    assert report["issues"] and not report["canAccept"]
    with pytest.raises(UserError):
        accept(call, key, report)
    assert call("products.get", id=key) == before


def test_preview_must_belong_to_the_confirmed_review(call, item):
    key, folder = item
    token = call("materials.inspect", id=key)["token"]
    data = call("materials.thumbnail", id=key, token=token, name="1.png")
    assert data.startswith("data:image/webp;base64,")
    with Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))) as image:
        assert image.size == (120, 120)
    for path in ("../1.png", "title.txt", str(folder / "1.png"), None):
        with pytest.raises(UserError):
            call("materials.thumbnail", id=key, token=token, name=path)
    replace(folder)
    with pytest.raises(UserError):
        call("materials.thumbnail", id=key, token=token, name="1.png")


@pytest.mark.parametrize("invalid", [True, -1, 0, 2**63, "1", None])
def test_invalid_ids_are_rejected(call, item, invalid):
    with pytest.raises(UserError, match="有效的商品"):
        call("materials.inspect", id=invalid)


def test_rollback_if_history_cannot_be_written(call, item):
    key, folder = item
    (folder / "title.txt").write_text("New title", encoding="utf-8")
    replace(folder)
    call("products.import", path=str(folder.parent))
    old = call("products.get", id=key)
    review = call("materials.inspect", id=key)
    with call.app._db.transaction() as conn:
        conn.execute(
            "CREATE TRIGGER full BEFORE INSERT ON material_versions "
            "BEGIN SELECT RAISE(ABORT, '模拟磁盘错误'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        call.app._materials.accept({"id": key, "token": review["token"]})
    assert call("products.get", id=key) == old


def test_deferred_csv_and_history_limit(call, item, tmp_path):
    key, folder = item
    (folder / "title.txt").unlink()
    csv = tmp_path / "批次.csv"
    csv.write_text("款式,标题\n款式甲,From CSV", encoding="utf-8")
    replace(folder)
    call("products.import", path=str(folder.parent), titleCsv=str(csv))
    review = call("materials.inspect", id=key)
    assert review["nextTitle"] == "From CSV"
    accept(call, key, review)
    for index in range(22):
        (folder / "title.txt").write_text(f"Title {index}", encoding="utf-8")
        call("products.import", path=str(folder.parent))
    history = call("materials.inspect", id=key)["history"]
    assert [row["version"] for row in history] == list(range(24, 4, -1))
