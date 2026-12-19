"""默认主图按每款的文件名自然顺序取图，不受手调后的展示位置影响。"""

from contextlib import closing

import pytest
from conftest import Caller
from PIL import Image
from test_backend import make_style

from lister.app import Application
from lister.cover_defaults import COVER_KEY
from lister.errors import UserError
from lister.settings import write_setting

FILES = ["1.jpg", "2.jpg", "10.jpg"]


def _ids(call):
    return {item["folderName"]: item["id"] for item in call("products.list")}


def _order(call, key):
    detail = call("products.get", id=key)
    images = detail["images"]
    summary = next(item for item in call("products.list") if item["id"] == key)
    assert images[0]["id"] == detail["coverImageId"] == summary["coverImageId"]
    return [image["fileName"] for image in images]


def _save(call, position, *, enabled=True):
    expected = {"enabled": enabled, "position": position}
    assert call("products.saveCoverDefaults", **expected) == expected
    assert call("products.coverDefaults") == expected


def test_defaults_survive_restart_and_only_affect_new_products(tmp_path):
    data = tmp_path / "data"
    source = tmp_path / "款式"
    make_style(source, "A", FILES)
    with closing(Application(data)) as app:
        call = Caller(app)
        assert call("products.coverDefaults") == {"enabled": False, "position": 1}
        call("products.import", path=str(source))
        _save(call, 2)
        assert _order(call, _ids(call)["A"]) == FILES

    with closing(Application(data)) as app:
        call = Caller(app)
        assert call("products.coverDefaults") == {"enabled": True, "position": 2}
        make_style(source, "B", FILES)
        call("products.import", path=str(source))
        ids = _ids(call)
        assert _order(call, ids["A"]) == FILES
        assert _order(call, ids["B"]) == ["2.jpg", "1.jpg", "10.jpg"]
        _save(call, 2, enabled=False)

    with closing(Application(data)) as app:
        call = Caller(app)
        assert call("products.coverDefaults") == {"enabled": False, "position": 2}
        make_style(source, "C", FILES)
        assert not call("products.import", path=str(source))["warnings"]
        ids = _ids(call)
        assert _order(call, ids["B"]) == ["2.jpg", "1.jpg", "10.jpg"]
        assert _order(call, ids["C"]) == FILES


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"enabled": True},
        {"position": 2},
        {"enabled": "false", "position": 2},
        {"enabled": 1, "position": 2},
        {"enabled": None, "position": 2},
        {"enabled": True, "position": True},
        {"enabled": True, "position": "3"},
        {"enabled": True, "position": 1.5},
        {"enabled": False, "position": 0},
        {"enabled": True, "position": 11},
    ],
)
def test_invalid_setting_keeps_previous_choice(call, params):
    _save(call, 3)
    with pytest.raises(UserError):
        call("products.saveCoverDefaults", **params)
    assert call("products.coverDefaults") == {"enabled": True, "position": 3}


@pytest.mark.parametrize("raw", ["{", "[]", '{"enabled":true,"position":0}'])
def test_corrupt_setting_falls_back_to_first_and_does_not_block_import(call, tmp_path, raw):
    source = tmp_path / "款式"
    make_style(source, "A", FILES)
    with call.app._db.transaction() as conn:
        write_setting(conn, COVER_KEY, raw)
    assert call("products.coverDefaults") == {"enabled": False, "position": 1}
    call("products.import", path=str(source))
    assert _order(call, _ids(call)["A"]) == FILES


@pytest.mark.parametrize("position", [1, 10])
def test_position_limits_are_inclusive(call, tmp_path, position):
    source = tmp_path / "款式"
    files = [f"{i}.jpg" for i in range(1, 11)]
    make_style(source, "A", files[::-1])
    _save(call, position)
    assert not call("products.import", path=str(source))["warnings"]
    files.insert(0, files.pop(position - 1))
    assert _order(call, _ids(call)["A"]) == files


def test_import_only_counts_valid_style_images_and_warns_for_short_style(call, tmp_path):
    source = tmp_path / "款式"
    folder = make_style(source, "齐全", FILES)
    (folder / "0.png").write_bytes(b"invalid")
    make_style(source, "短款A", ["2.jpg", "1.jpg"])
    shared = make_style(tmp_path, "通用图", ["0.jpg"])
    original = {path: path.read_bytes() for path in source.glob("*/*")}
    call("sharedImages.loadFolder", path=str(shared))
    _save(call, 3)
    result = call("products.import", path=str(source))
    ids = _ids(call)
    assert _order(call, ids["齐全"]) == ["10.jpg", "1.jpg", "2.jpg"]
    assert _order(call, ids["短款A"]) == ["1.jpg", "2.jpg"]
    assert any("0.png" in message for message in result["warnings"])
    assert any("短款A" in message and "第 1 张" in message for message in result["warnings"])
    assert {path: path.read_bytes() for path in source.glob("*/*")} == original


def test_reimport_and_title_edits_never_override_manual_cover(call, tmp_path):
    source = tmp_path / "款式"
    folder = make_style(source, "A", FILES, b"Initial")
    _save(call, 2)
    call("products.import", path=str(source))
    key = _ids(call)["A"]
    images = call("products.get", id=key)["images"]
    by_name = {image["fileName"]: image["id"] for image in images}
    manual = ["10.jpg", "2.jpg", "1.jpg"]
    call("products.reorderImages", id=key, imageIds=[by_name[name] for name in manual])
    call("products.update", id=key, title="Updated", sku="Custom")
    assert _order(call, key) == manual
    _save(call, 1)
    Image.new("RGB", (40, 60), "blue").save(folder / "0.jpg")
    call("products.import", path=str(source))
    assert _order(call, key) == [*manual, "0.jpg"]
    assert call("products.get", id=key)["title"] == "Updated"


def test_apply_uses_original_number_preserves_other_positions_and_never_rotates(call, tmp_path):
    source = tmp_path / "款式"
    make_style(source, "A", FILES)
    make_style(source, "B", FILES)
    call("products.import", path=str(source))
    ids = _ids(call)
    # 先把第 3 张移到最前，当前第 2 张和文件名排序第 2 张已经不同。
    call("products.setCovers", ids=[ids["A"]], position=3)
    assert _order(call, ids["A"]) == ["10.jpg", "1.jpg", "2.jpg"]
    images = call("products.get", id=ids["A"])["images"]
    assert [image["sourcePosition"] for image in images] == [3, 1, 2]
    _save(call, 2)
    for _ in range(2):
        call("products.applyCoverDefaults", ids=[ids["A"]], position=2)
        assert _order(call, ids["A"]) == ["2.jpg", "10.jpg", "1.jpg"]
        assert _order(call, ids["B"]) == FILES
    assert not call("publish.tasks")


def test_equal_natural_sort_keys_are_stable(call, tmp_path):
    source = tmp_path / "款式"
    make_style(source, "A", ["02.jpg", "2.jpg", "10.jpg"])
    _save(call, 2)
    call("products.import", path=str(source))
    key = _ids(call)["A"]
    initial = _order(call, key)
    for _ in range(2):
        call("products.applyCoverDefaults", ids=[key], position=2)
        assert _order(call, key) == initial


def test_apply_skips_short_created_and_pending_styles_without_resetting_cover(call, tmp_path):
    source = tmp_path / "款式"
    for name in ("正常", "已创建", "待核对"):
        make_style(source, name, FILES)
    make_style(source, "图少", FILES[:2])
    call("products.import", path=str(source))
    ids = _ids(call)
    call("products.setCovers", ids=list(ids.values()), position=2)
    with call.app._db.transaction() as conn:
        conn.execute("UPDATE products SET collect_box_id='501' WHERE id=?", (ids["已创建"],))
    Image.new("RGB", (40, 60), "blue").save(source / "待核对" / "1.jpg")
    call("products.import", path=str(source))
    assert call("products.get", id=ids["待核对"])["reviewPending"]
    _save(call, 3)
    before = {name: _order(call, key) for name, key in ids.items()}
    result = call("products.applyCoverDefaults", ids=list(ids.values()), position=3)
    assert result["updated"] == 1
    assert sorted(result["skipped"]) == sorted(["图少", "已创建", "待核对"])
    assert _order(call, ids["正常"]) == ["10.jpg", "2.jpg", "1.jpg"]
    for name in result["skipped"]:
        assert _order(call, ids[name]) == before[name]


def test_apply_rejects_disabled_or_stale_setting(call, tmp_path):
    source = tmp_path / "款式"
    make_style(source, "A", FILES)
    call("products.import", path=str(source))
    key = _ids(call)["A"]
    for enabled, saved in [(False, 3), (True, 2)]:
        _save(call, saved, enabled=enabled)
        with pytest.raises(UserError):
            call("products.applyCoverDefaults", ids=[key], position=3)
        assert _order(call, key) == FILES


def test_apply_rejects_invalid_ids_and_position_without_changing_cover(call, tmp_path):
    source = tmp_path / "款式"
    make_style(source, "A", FILES)
    call("products.import", path=str(source))
    key = _ids(call)["A"]
    call("products.setCovers", ids=[key], position=3)
    _save(call, 1)
    for ids, position in [([], 1), ([key, key], 1), ([True], 1), ([key], True), ([key], "1")]:
        with pytest.raises(UserError):
            call("products.applyCoverDefaults", ids=ids, position=position)
        assert _order(call, key) == ["10.jpg", "1.jpg", "2.jpg"]
