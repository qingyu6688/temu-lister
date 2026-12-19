"""按原批次顺序导出每款的提交回执，保留已删除商品的快照。"""

import csv
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .errors import UserError

STATE_LABELS = {
    "running": "进行中",
    "stopped": "已停止",
    "interrupted": "已中断",
    "completed": "已结束",
}
OUTCOME_LABELS = {
    "pending": "未开始",
    "submitting": "提交中",
    "accepted": "已受理",
    "rejected": "被拒绝",
    "unknown": "待核对",
    "unsent": "未发出",
    "skipped": "已跳过",
}
EXCEL_DIGITS = 15
FORMULA_PREFIX = re.compile(r"^[\s\ufeff\u200b\x00]*[=+@\-＝＋＠－]")


def _cell(value: str | int | None) -> str:
    text = "" if value is None else str(value)
    digits = text.strip()
    # 直接在 Excel 打开时，纯数字的货号或采集箱编号可能丢掉前导零或末位。
    if digits.isdecimal() and (len(digits) > EXCEL_DIGITS or digits.startswith("0")):
        return "'" + text
    if text.startswith(("\t", "\r", "\n")) or FORMULA_PREFIX.match(text):
        return "'" + text
    return text


def _row(batch: dict, item: dict) -> dict:
    return {
        "批次编号": batch["id"],
        "轮次": item["round"],
        "批次状态": STATE_LABELS[batch["state"]],
        "店铺": batch["shopName"],
        "店铺 ID": batch["shopId"],
        "站点": batch["siteName"],
        "站点编号": batch["site"],
        "款式文件夹": item["folderName"],
        "货号": item["sku"],
        "标题": item["title"],
        "提交回执": OUTCOME_LABELS[item["outcome"]],
        "采集箱 ID": item["collectBoxId"],
        "说明": item["message"],
        "可继续核对": "是" if item["resumable"] else "否",
        "限制原因": item["reason"],
        "本机商品": "已删除" if item["productId"] is None else item["productId"],
        "批次创建时间": batch["createdAt"].replace("T", " "),
        "明细更新时间": item["updatedAt"].replace("T", " "),
    }


def _target(data_dir: Path, batch_id: int, path: str) -> Path:
    if path == "":
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        return data_dir / "exports" / f"batch-{batch_id}-{stamp}.csv"
    if not isinstance(path, str) or "\x00" in path or not path.lower().endswith(".csv"):
        raise UserError("请选择有效的 CSV 导出文件")
    target = Path(path)
    if target.suffix.lower() != ".csv" or ":" in target.name:
        raise UserError("请选择有效的 CSV 导出文件")
    return target


def export_batch(data_dir: Path, batch: dict, path: str = "") -> dict:
    """只使用同一次本地读取的结果。写入并关闭成功后再替换用户选择的文件。"""
    target = _target(data_dir, batch["id"], path)
    if not batch["items"]:
        raise UserError("此批次没有可导出的商品")
    if len(batch["items"]) != batch["total"]:
        raise UserError("批次明细不完整，请刷新后重新导出")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            mode="w", encoding="utf-8-sig", newline="", dir=target.parent, delete_on_close=False
        ) as stream:
            writer = csv.writer(stream)
            for index, item in enumerate(batch["items"]):
                row = _row(batch, item)
                if index == 0:
                    writer.writerow(row.keys())
                writer.writerow(map(_cell, row.values()))
            stream.close()
            os.replace(stream.name, target)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise UserError("批次导出失败，请关闭已打开的表格或换一个保存位置") from exc
    return {"path": str(target)}
