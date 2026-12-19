"""使用临时目录核对批次导出，无需账号或网络。"""

import codecs
import csv
from pathlib import Path

import pytest

from lister.batch_export import export_batch
from lister.errors import UserError


@pytest.fixture
def batch():
    item = {
        "productId": 5,
        "folderName": "款式一",
        "title": 'Green, "Linen"\nPillow',
        "sku": "00123",
        "round": 1,
        "outcome": "accepted",
        "collectBoxId": "1234567890123456789",
        "message": "",
        "resumable": False,
        "reason": "",
        "updatedAt": "2026-12-19T08:20:34",
    }
    return {
        "id": 12,
        "total": 3,
        "state": "stopped",
        "createdAt": "2026-12-19T08:19:58",
        "shopName": "示例店铺",
        "shopId": "0001",
        "site": "US",
        "siteName": "美国",
        "items": [
            dict(item, productId=None),
            dict(
                item,
                round=2,
                folderName="款式二",
                outcome="unknown",
                message="等待回查",
                collectBoxId="",
            ),
            dict(
                item,
                productId=8,
                round=None,
                folderName="款式三",
                outcome="pending",
                resumable=True,
                collectBoxId="",
            ),
        ],
    }


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_all_items_in_original_order(tmp_path, batch):
    path = Path(export_batch(tmp_path, batch)["path"])
    assert path.parent == tmp_path / "exports" and path.suffix == ".csv"
    assert path.read_bytes().startswith(codecs.BOM_UTF8)
    rows = read_rows(path)
    assert [row["款式文件夹"] for row in rows] == ["款式一", "款式二", "款式三"]
    assert [row["轮次"] for row in rows] == ["1", "2", ""]
    assert [row["提交回执"] for row in rows] == ["已受理", "待核对", "未开始"]
    assert [row["可继续核对"] for row in rows] == ["否", "否", "是"]
    assert rows[0]["本机商品"] == "已删除"
    assert rows[0]["采集箱 ID"] == "'1234567890123456789"
    assert rows[0]["货号"] == "'00123"
    assert rows[0]["店铺 ID"] == "'0001"
    assert rows[0]["标题"] == batch["items"][0]["title"]
    assert rows[1]["明细更新时间"] == "2026-12-19 08:20:34"
    assert rows[1]["说明"] == "等待回查"
    assert all(row["批次编号"] == "12" and row["批次状态"] == "已停止" for row in rows)


def test_csv_text_protection_includes_remote_cells(tmp_path, batch):
    target = tmp_path / "明细.CSV"
    target.write_bytes(b"old")
    batch["shopName"] = "  +1"
    batch["items"][0].update(
        title="=1+1", folderName="-2", sku="@名称", message="\t=1", reason="\ufeff＝1"
    )
    assert export_batch(tmp_path, batch, str(target)) == {"path": str(target)}
    row = read_rows(target)[0]
    for field in ("标题", "款式文件夹", "货号", "说明", "限制原因", "店铺"):
        assert row[field].startswith("'")
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("path", [None, 1, " ", "旧库.db", "数据\x00.csv", ".csv", "库.db:流.csv"])
def test_invalid_path_rejected(tmp_path, batch, path):
    with pytest.raises(UserError, match="CSV"):
        export_batch(tmp_path, batch, path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("failure", ["encode", "replace", "empty", "incomplete"])
def test_does_not_damage_existing_file(tmp_path, batch, monkeypatch, failure):
    target = tmp_path / "原表.csv"
    target.write_bytes(b"old")

    def reject_replace(source, dest):
        assert Path(dest) == target
        assert Path(source).parent == target.parent and len(read_rows(Path(source))) == 3
        raise PermissionError

    if failure == "encode":
        batch["items"][-1]["message"] = "\ud800"
    elif failure == "empty":
        batch["items"] = []
    elif failure == "incomplete":
        batch["items"].pop()
    else:
        monkeypatch.setattr("lister.batch_export.os.replace", reject_replace)
    with pytest.raises(UserError, match="导出"):
        export_batch(tmp_path, batch, str(target))
    assert list(tmp_path.iterdir()) == [target]
    assert target.read_bytes() == b"old"
