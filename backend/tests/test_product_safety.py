"""商品素材复查和同一来源目录的防重回归，全程使用临时文件与模拟服务。"""

import json
import os
from pathlib import Path

import pytest
from conftest import Caller
from PIL import Image
from test_publish import FakeDirect, FakeMiaoshou, publish, set_box

from lister.app import Application
from lister.errors import UserError
from lister.images import thumbnail_data_url
from lister.paths import folder_key


@pytest.fixture
def listing(tmp_path):
    root = tmp_path / "商品"
    folder = root / "A"
    folder.mkdir(parents=True)
    for number in range(1, 4):
        Image.new("RGB", (800, 800)).save(folder / f"{number}.jpg")
    (folder / "title.txt").write_text("Cotton", encoding="utf-8")
    remote, direct = FakeMiaoshou(), FakeDirect()
    app = Application(tmp_path / "data", remote.client, direct, submit_interval=0)
    try:
        call = Caller(app)
        call("connection.save", appKey="k", appSecret="s")
        call("connection.test")
        call("template.save", shopId="7", site="US", shopTemplate="店铺模板")
        call("products.import", path=str(root))
        yield call, folder, call("products.list")[0]["id"], direct
    finally:
        app.close()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("replace", "边长小于 800"),
        ("rectangle", "不是正方形"),
        ("webp", "不是 JPG 或 PNG"),
        ("oversize", "超过 2MB"),
        ("truncated", "无法读取"),
        ("missing", "找不到"),
    ],
)
def test_changed_product_image_blocked_at_preview_and_submission(listing, change, reason):
    call, folder, product_id, direct = listing
    ids = [product_id]
    assert call("publish.plan", ids=ids)["items"][0]["blockers"] == []
    file = folder / "1.jpg"
    if change == "replace":
        Image.new("RGB", (40, 40)).save(file)
    elif change == "rectangle":
        Image.new("RGB", (800, 900)).save(file)
    elif change == "webp":
        Image.new("RGB", (800, 800)).save(file, format="WEBP")
    elif change == "oversize":
        Image.new("RGB", (900, 900)).save(file, format="PNG", compress_level=0)
    elif change == "truncated":
        file.write_bytes(file.read_bytes()[:-100])
    else:
        file.unlink()

    report = call("products.validate", ids=ids)
    issues = report[0]["issues"]
    assert len(issues) == 1 and reason in issues[0] and file.name in issues[0]
    path = Path(call("products.exportPreview", ids=ids)["path"])
    assert json.loads(path.read_text(encoding="utf-8"))["products"] == report
    assert call("publish.plan", ids=ids)["items"][0]["blockers"] == issues
    with pytest.raises(UserError, match=reason):
        publish(call, product_id)
    assert not direct.requests and not call("publish.tasks")


def test_cached_list_and_existing_box_do_not_decode_product_images(listing, monkeypatch):
    call, folder, product_id, direct = listing
    (folder / "2.jpg").write_bytes(b"broken")
    set_box(call, "A", "509")

    def fail_if_read(*args, **kwargs):
        pytest.fail("浏览列表或复用采集箱时不应解码商品图")

    monkeypatch.setattr(Image, "open", fail_if_read)
    assert call("products.list")[0]["id"] == product_id
    assert call("products.validate", ids=[product_id])[0]["issues"] == []
    assert publish(call, product_id)["accepted"] == 1
    assert not direct.requests


def test_alias_import_reuses_product_and_submission_lock(listing, monkeypatch):
    call, folder, product_id, direct = listing
    root = folder.parent
    assert publish(call, product_id)["accepted"] == 1
    monkeypatch.chdir(root.parent)
    for alias in (root / ".." / root.name, Path(root.name)):
        assert call("products.import", path=str(alias))["updated"] == 1
    assert [p["id"] for p in call("products.list")] == [product_id]
    with pytest.raises(UserError, match="已经提交过"):
        publish(call, product_id)
    assert len(direct.requests) == 1


def test_legacy_alias_keeps_sku_manual_title_and_image_order(listing):
    call, folder, product_id, _ = listing
    call("products.update", id=product_id, title="Manual", sku="Custom")
    image_ids = [i["id"] for i in call("products.get", id=product_id)["images"]][::-1]
    call("products.reorderImages", id=product_id, imageIds=image_ids)
    alias = folder / ".." / folder.name
    with call.app._db.transaction() as conn:
        conn.execute("UPDATE products SET folder_path = ?", (str(alias),))
        for row in conn.execute("SELECT id, file_name FROM product_images").fetchall():
            conn.execute(
                "UPDATE product_images SET path = ? WHERE id = ?",
                (str(alias / row["file_name"]), row["id"]),
            )
    assert call("products.import", path=str(folder.parent))["updated"] == 1
    saved = call("products.get", id=product_id)
    assert (saved["sku"], saved["title"], saved["folderPath"]) == ("Custom", "Manual", str(folder))
    assert [i["id"] for i in saved["images"]] == image_ids
    assert all(Path(i["path"]).parent == folder for i in saved["images"])


def test_legacy_duplicate_folders_do_not_silently_merge(listing):
    call, folder, _, _ = listing
    alias = folder / ".." / folder.name
    assert folder_key(alias) == folder_key(folder)
    with call.app._db.transaction() as conn:
        conn.execute(
            "INSERT INTO products(folder_path, folder_name, sku, title, created_at, updated_at) "
            "SELECT ?, folder_name, 'Other', 'Other product', created_at, updated_at FROM products",
            (str(alias),),
        )
    before = call("products.list")
    with pytest.raises(UserError, match="多款商品指向同一目录"):
        call("products.import", path=str(folder.parent))
    assert call("products.list") == before


def test_thumbnail_tracks_content_even_if_size_and_timestamp_are_preserved(tmp_path):
    image = tmp_path / "cover.png"
    cache = tmp_path / "cache"
    Image.new("RGB", (160, 160), "red").save(image, compress_level=0)
    info = image.stat()
    before = thumbnail_data_url(image, cache, "small")
    assert len(list(cache.glob("*.webp"))) == 1
    Image.new("RGB", (160, 160), "blue").save(image, compress_level=0)
    os.utime(image, ns=(info.st_atime_ns, info.st_mtime_ns))
    assert image.stat().st_size == info.st_size
    after = thumbnail_data_url(image, cache, "small")
    assert after != before
    assert after == thumbnail_data_url(image, cache, "small")
    assert len(list(cache.glob("*.webp"))) == 2
