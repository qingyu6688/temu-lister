import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from PIL import Image

from lister.errors import UserError
from lister.importer import natural_key, scan
from lister.miaoshou import MiaoshouClient, sign
from lister.secrets_store import decrypt, encrypt
from lister.titles import read_title_csv


def make_style(root: Path, name: str, images: list[str], title: bytes | None = None) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    for image in images:
        Image.new("RGB", (40, 60), "red").save(folder / image)
    if title is not None:
        (folder / "title.txt").write_bytes(title)
    return folder


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "款式"
    make_style(root, "A01", ["10.jpg", "2.jpg", "1.jpg"], b"Linen  Wall Art\n")
    make_style(root, "A02", ["main.png"])
    return root


@pytest.fixture
def product(call, source):
    """已导入的 A01，标题和图片齐全。"""
    call("products.import", path=str(source))
    return next(p for p in call("products.list") if p["folderName"] == "A01")


def test_natural_order():
    assert sorted(["10.jpg", "2.jpg", "a1.jpg"], key=natural_key) == ["2.jpg", "10.jpg", "a1.jpg"]


def test_import_reads_title_and_order(call, source):
    result = call("products.import", path=str(source))
    assert result == {"created": 2, "updated": 0, "warnings": []}
    items = {item["folderName"]: item for item in call("products.list")}
    assert items["A01"]["title"] == "Linen Wall Art"
    assert items["A01"]["status"] == "pending_config"
    assert items["A02"]["issues"] == ["缺少英文标题"]
    assert items["A01"]["sku"] != items["A02"]["sku"]
    names = [i["fileName"] for i in call("products.get", id=items["A01"]["id"])["images"]]
    assert names == ["1.jpg", "2.jpg", "10.jpg"]


def test_gbk_title(tmp_path):
    make_style(tmp_path, "B", ["1.jpg"], "挂布 Wall".encode("gbk"))
    assert scan(tmp_path).folders[0].title == "挂布 Wall"


def test_broken_image_is_reported(tmp_path):
    folder = make_style(tmp_path, "C", ["1.jpg"])
    (folder / "2.jpg").write_bytes(b"not an image")
    result = scan(tmp_path)
    assert len(result.folders[0].images) == 1
    assert "2.jpg" in result.warnings[0]


def test_wrong_level_has_clear_hint(tmp_path):
    make_style(tmp_path, "D", ["1.jpg"])
    with pytest.raises(UserError, match="上一级总目录"):
        scan(tmp_path / "D")


def test_reimport_keeps_manual_title_and_order(call, source, product):
    call("products.update", id=product["id"], title="Manual title", sku=product["sku"])
    ids = [i["id"] for i in call("products.get", id=product["id"])["images"]]
    call("products.reorderImages", id=product["id"], imageIds=ids[::-1])

    (source / "A01" / "2.jpg").unlink()
    Image.new("RGB", (10, 10)).save(source / "A01" / "3.jpg")
    assert call("products.import", path=str(source))["updated"] == 2

    detail = call("products.get", id=product["id"])
    assert detail["title"] == "Manual title"
    assert [i["fileName"] for i in detail["images"]] == ["10.jpg", "1.jpg", "3.jpg"]


def test_sku_must_be_unique_ignoring_case(call, product):
    other = next(p for p in call("products.list") if p["id"] != product["id"])
    call("products.update", id=product["id"], title="x", sku="abc")
    with pytest.raises(UserError, match="已被其他商品使用"):
        call("products.update", id=other["id"], title="y", sku="ABC")


def test_title_limit(call, product):
    saved = call("products.update", id=product["id"], title="a" * 251, sku=product["sku"])
    assert saved["status"] == "needs_fix"
    assert saved["issues"] == ["标题超出 1 个字符"]


def test_reorder_rejects_foreign_ids(call, product):
    with pytest.raises(UserError):
        call("products.reorderImages", id=product["id"], imageIds=[9999])


def test_search_treats_percent_literally(call, product):
    assert call("products.list", query="%") == []
    assert len(call("products.list", query="a0")) == 2
    assert len(call("products.list", query="需修正")) == 1
    assert len(call("products.list", status="pending_config")) == 1


def test_delete_keeps_source_files(call, source, product):
    ids = [p["id"] for p in call("products.list")]
    assert call("products.delete", ids=ids) == {"deleted": 2}
    assert (source / "A01" / "1.jpg").exists()


def test_validate_finds_missing_file(call, source, product):
    (source / "A01" / "1.jpg").unlink()
    assert "1 张图片找不到" in call("products.validate", ids=[product["id"]])[0]["issues"][0]


def test_thumbnail(call, product):
    url = call("images.thumb", kind="product", id=product["coverImageId"])
    assert url.startswith("data:image/webp;base64,")


def test_shared_images_count_towards_carousel_limit(call, source, tmp_path):
    """清单 T05：7 张商品图加 3 张通用图通过，加 4 张提示超限。"""
    make_style(source, "A03", [f"{n}.jpg" for n in range(1, 8)], b"Seven")
    shared = make_style(tmp_path, "通用图", ["a.jpg", "b.jpg", "c.jpg", "d.jpg"])
    call("products.import", path=str(source))

    def seven():
        return next(p for p in call("products.list") if p["folderName"] == "A03")

    config = call("sharedImages.loadFolder", path=str(shared))
    assert config["enabled"] and len(config["images"]) == 4
    assert seven()["issues"] == ["轮播图超出 1 张"]
    assert seven()["status"] == "needs_fix"
    call("sharedImages.configure", enabled=True, placement="detail")
    assert seven()["status"] == "pending_config"
    call("sharedImages.configure", enabled=True, placement="both")
    call("sharedImages.remove", ids=[config["images"][0]["id"]])
    assert seven()["issues"] == []
    call("sharedImages.loadFolder", path=str(shared))
    call("sharedImages.configure", enabled=False, placement="both")
    assert seven()["issues"] == []


def test_csv_only_fills_missing_titles(call, source, tmp_path):
    file = tmp_path / "titles.csv"
    file.write_text("款式文件夹,英文标题\nA01,From CSV\na02,Second  one\n", encoding="utf-8-sig")
    call("products.import", path=str(source), titleCsv=str(file))
    titles = {p["folderName"]: p["title"] for p in call("products.list")}
    assert titles == {"A01": "Linen Wall Art", "A02": "Second one"}


def test_csv_without_header_and_with_missing_column(tmp_path):
    file = tmp_path / "titles.csv"
    file.write_text("A01,Plain title\n", encoding="utf-8")
    assert read_title_csv(file) == {"a01": "Plain title"}
    file.write_text("款式,备注\nA01,x\n", encoding="utf-8")
    with pytest.raises(UserError, match="两列"):
        read_title_csv(file)


def test_batch_cover_skips_short_products(call, product):
    ids = [p["id"] for p in call("products.list")]
    result = call("products.setCovers", ids=ids, position=3)
    assert result == {"updated": 1, "skipped": ["A02"]}
    images = call("products.get", id=product["id"])["images"]
    assert [i["fileName"] for i in images] == ["10.jpg", "1.jpg", "2.jpg"]


def test_created_product_is_locked(app, call, product):
    with app._db.transaction() as conn:
        conn.execute(
            "UPDATE products SET status = 'created', collect_box_id = '88' WHERE id = ?",
            (product["id"],),
        )
    ids = [i["id"] for i in call("products.get", id=product["id"])["images"]]
    with pytest.raises(UserError, match="已创建"):
        call("products.reorderImages", id=product["id"], imageIds=ids[::-1])
    call("products.update", id=product["id"], title="", sku="x")
    assert call("products.get", id=product["id"])["status"] == "created"


def test_export_preview(call, product, tmp_path):
    target = tmp_path / "out" / "preview.json"
    call("products.exportPreview", ids=[product["id"]], path=str(target))
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["products"][0]["sku"] == product["sku"]
    assert len(data["products"][0]["imagePaths"]) == 3


def test_secret_is_encrypted_and_never_returned(app, call):
    assert decrypt(encrypt("密钥 abc")) == "密钥 abc"
    result = call("connection.save", appKey="ak", appSecret="plain-secret")
    assert result == {"appKey": "ak", "hasSecret": True}
    stored = app._db.query("SELECT value FROM settings")
    assert all("plain-secret" not in row["value"] for row in stored)


def test_unknown_method_is_rejected(app):
    response = app.handle({"id": 7, "method": "os.system"})
    assert response == {"id": 7, "ok": False, "error": "不支持的操作"}


def test_miaoshou_request_is_signed_over_sent_body():
    def handler(request: httpx.Request) -> httpx.Response:
        timestamp = int(request.headers["x-timestamp"])
        expected = sign("s", request.url.path, timestamp, "k", request.content.decode())
        assert request.headers["x-sign"] == expected
        assert json.loads(request.content)["platform"] == "pddkjChoice"
        shop = {"shopId": 5, "shopNick": "一号店", "siteName": "美国"}
        return httpx.Response(200, json={"result": "success", "data": {"shopList": [shop]}})

    shops = MiaoshouClient("k", "s", httpx.MockTransport(handler)).list_shops()
    assert shops[0]["shopId"] == "5"
    assert shops[0]["name"] == "一号店"


def test_miaoshou_failure_is_readable():
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"result": "fail", "code": "signInvalid"})
    )
    with pytest.raises(UserError, match="AppSecret"):
        MiaoshouClient("k", "s", transport).list_shops()


def test_process_speaks_json_lines_and_exits_cleanly(source, tmp_path):
    requests = [
        {"id": 1, "method": "products.import", "params": {"path": str(source)}},
        "这不是请求",
    ]
    result = subprocess.run(
        [sys.executable, "-m", "lister"],
        input="".join(json.dumps(r, ensure_ascii=False) + "\n" for r in requests).encode(),
        capture_output=True,
        cwd=Path(__file__).parents[1],
        env={**os.environ, "LISTER_DATA_DIR": str(tmp_path / "数据")},
        timeout=30,
    )
    responses = {r["id"]: r for r in map(json.loads, result.stdout.decode().splitlines())}
    assert responses[1]["result"]["created"] == 2
    assert responses[None]["error"] == "请求格式错误"
    assert (result.returncode, result.stderr) == (0, b"")
