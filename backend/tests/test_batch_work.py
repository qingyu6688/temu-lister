"""离线验证分批读取、并行校验、取消和导出文件替换。"""

import json
import threading
from math import ceil
from pathlib import Path

import pytest
from PIL import Image

from lister.batch_work import CHECK_WORKERS, MAX_PENDING, ordered_map
from lister.errors import UserError
from lister.products import DETAIL_BATCH_SIZE, preview_item
from lister.validation import find_direct_image_issues


class Cancelled(Exception):
    pass


class Progress:
    def __init__(self):
        self.cancel = threading.Event()
        self.issues = []
        self.owner = threading.get_ident()

    def checkpoint(self):
        if self.cancel.is_set():
            raise Cancelled

    def advance(self, has_issue):
        assert threading.get_ident() == self.owner
        self.issues.append(has_issue)


@pytest.fixture
def styles(app, tmp_path):
    root = tmp_path / "款式"
    for name in ("A", "B", "C"):
        folder = root / name
        folder.mkdir(parents=True)
        (folder / "title.txt").write_text(name, encoding="utf-8")
        for index in (1, 2):
            Image.new("RGB", (800, 800)).save(folder / f"{index}.jpg")
    app._products.import_folder(str(root))
    (root / "B" / "1.jpg").unlink()
    (root / "C" / "1.jpg").unlink()
    with app._db.transaction() as conn:
        conn.execute("UPDATE products SET collect_box_id = '77' WHERE folder_name = 'C'")
    return [p["id"] for p in app._products.search()]


def test_read_details_uses_two_queries_per_batch(app, monkeypatch):
    total = 1000
    with app._db.transaction() as conn:
        conn.executemany(
            "INSERT INTO products (id, folder_path, folder_name, sku, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, '', '')",
            [(i, str(i), str(i), str(i)) for i in range(1, total + 1)],
        )
    ids = [total, *range(total, 0, -1), total]
    calls = []
    query = app._db.query

    def count(sql, params=()):
        calls.append(params)
        return query(sql, params)

    monkeypatch.setattr(app._db, "query", count)
    details = app._products.iter_details(ids)
    first = next(details)
    assert len(calls) == 2
    assert [first["id"], *(p["id"] for p in details)] == ids
    assert len(calls) == 2 * ceil(len(ids) / DETAIL_BATCH_SIZE)
    assert max(map(len, calls)) <= 64
    assert first["images"] == [] and "没有图片" in first["issues"]
    with pytest.raises(UserError, match="不存在"):
        app._products.validate([total + 1])


def test_batch_reuses_details_and_preserves_box_exception(app, styles, monkeypatch):
    def unexpected(*args):
        pytest.fail("批量校验不应逐款回读")

    monkeypatch.setattr(app._products, "get", unexpected)
    ids = [*styles, styles[1]]
    progress = Progress()
    report = app._products.validate(ids, progress=progress)
    assert [p["id"] for p in report] == ids
    assert [p["folderName"] for p in report] == ["C", "B", "A", "B"]
    assert progress.issues == [False, True, False, True]
    assert [Path(path).name for path in report[1]["imagePaths"]] == ["1.jpg", "2.jpg"]
    assert report[0]["collectBoxId"] == "77"
    assert report[1]["issues"] == ["1 张图片找不到：1.jpg"]
    assert app._products.validate(ids, ["通用图有误"])[0]["issues"] == []
    base = app._products.validate(ids, ["通用图有误"], for_publish=True)
    assert all(p["issues"] == [] for p in base)
    product = next(app._products.iter_details(styles))
    assert preview_item(product) == base[0]
    assert preview_item(product, ["异常"])["issues"] == ["异常"]
    assert product["issues"] == []


def test_ordered_map_keeps_bounded_window_and_output_order():
    gate = threading.Barrier(CHECK_WORKERS, timeout=5)
    other_done = threading.Event()
    requested = []
    workers = set()

    def source():
        for number in range(100):
            requested.append(number)
            yield number

    def check(number):
        workers.add(threading.get_ident())
        if number < CHECK_WORKERS:
            gate.wait()
        if number == 0:
            assert other_done.wait(5)
        else:
            other_done.set()
        return number

    results = ordered_map(check, source())
    assert next(results) == 0
    assert len(requested) <= MAX_PENDING
    assert list(results) == list(range(1, 100))
    assert len(workers) == CHECK_WORKERS


@pytest.mark.parametrize("kind", ["preview", "direct", "shared"])
def test_cancel_between_files(app, styles, monkeypatch, kind):
    product = app._products.get(styles[-1])
    app._shared.load_folder(product["folderPath"])
    progress = Progress()
    opened = []
    original = Image.open

    def open_first(path):
        opened.append(path.name)
        progress.cancel.set()
        return original(path)

    monkeypatch.setattr(Image, "open", open_first)
    with pytest.raises(Cancelled):
        if kind == "preview":
            app._products.validate([product["id"]], progress=progress)
        elif kind == "direct":
            find_direct_image_issues(product["images"], 0, progress)
        else:
            app._shared.preview_issues(progress)
    assert opened == ["1.jpg"] and progress.issues == []


@pytest.mark.parametrize("failure", ["cancel", "commit", "replace", "none"])
def test_export_stages_before_replacing(app, styles, tmp_path, monkeypatch, failure):
    folder = tmp_path / "导出"
    folder.mkdir()
    target = folder / "预览.json"
    target.write_bytes(b"old")
    expected = app._products.validate(styles)
    progress = Progress()
    commits = []

    def before_write():
        commits.append(True)
        assert progress.issues == [False, True, False]
        assert target.read_bytes() == b"old"
        (staged,) = set(folder.iterdir()) - {target}
        assert json.loads(staged.read_text(encoding="utf-8"))["products"] == expected
        if failure == "commit":
            raise Cancelled

    def cancel_after_one(has_issue):
        progress.cancel.set()

    def fail_replace(source, dest):
        raise PermissionError

    if failure == "cancel":
        progress.advance = cancel_after_one
    if failure == "replace":
        monkeypatch.setattr("lister.products.os.replace", fail_replace)

    def export():
        return app._products.export_preview(
            styles, str(target), progress=progress, before_write=before_write
        )

    if failure == "none":
        assert export() == {"path": str(target)}
        content = json.loads(target.read_text(encoding="utf-8"))
        assert content["products"] == expected and content["sharedImagesInCarousel"] == 0
    else:
        with pytest.raises(UserError if failure == "replace" else Cancelled):
            export()
        assert target.read_bytes() == b"old"
    assert commits == ([] if failure == "cancel" else [True])
    assert list(folder.iterdir()) == [target]
