"""商品状态和本地校验规则。"""

import hashlib
import re
from pathlib import Path

from PIL import Image

from .batch_work import CheckProgress

TITLE_MAX_LENGTH = 250
CAROUSEL_MAX_IMAGES = 10
CAROUSEL_MIN_IMAGES = 3
DIRECT_SUFFIXES = (".jpg", ".jpeg", ".png")
DIRECT_FORMATS = ("JPEG", "PNG")
DIRECT_MIN_EDGE = 800
DIRECT_MAX_BYTES = 2 * 1024 * 1024

# 准备阶段的两种状态由校验结果决定，其余由创建、发布流程写入
PREPARING_STATUSES = ("pending_config", "needs_fix")
STATUS_LABELS = {
    "pending_config": "待配置",
    "needs_fix": "需修正",
    "created": "已创建",
    "create_failed": "创建失败",
    "create_unknown": "创建待核对",
    "submitting": "正在提交",
    "submitted": "已提交发布",
    "processing": "发布处理中",
    "published": "发布成功",
    "publish_failed": "发布失败",
    "publish_unknown": "发布待核对",
}

_CJK_PATTERN = re.compile(r"[\u3400-\u9fff]")


def find_issues(title: str, sku: str, image_count: int, carousel_extra: int) -> list[str]:
    """carousel_extra 是会追加到轮播图里的通用图数量。"""
    issues: list[str] = []
    if not title:
        issues.append("缺少英文标题")
    elif len(title) > TITLE_MAX_LENGTH:
        issues.append(f"标题超出 {len(title) - TITLE_MAX_LENGTH} 个字符")
    if _CJK_PATTERN.search(title):
        issues.append("标题含有中文")
    if not sku:
        issues.append("缺少货号")
    if image_count == 0:
        issues.append("没有图片")
    overflow = image_count + carousel_extra - CAROUSEL_MAX_IMAGES
    if overflow > 0:
        issues.append(f"轮播图超出 {overflow} 张")
    return issues


def find_direct_image_issues(
    images: list[dict], carousel_extra: int, progress: CheckProgress | None = None
) -> list[str]:
    """妙手「创建产品」页面对轮播图的硬性要求，只影响新款直发。"""
    issues = find_live_image_issues(images, "图片", progress)
    total = len(images) + carousel_extra
    if total < CAROUSEL_MIN_IMAGES:
        issues.insert(0, f"轮播图只有 {total} 张，至少 {CAROUSEL_MIN_IMAGES} 张")
    return issues


def find_live_image_issues(
    entries: list[dict], kind: str, progress: CheckProgress | None = None
) -> list[str]:
    """只在预览和发布时读取磁盘，避免列表加载时重复解码所有款式的图片。"""
    issues: list[str] = []
    missing: list[str] = []
    changed: list[str] = []
    images = []
    for entry in entries:
        if progress is not None:
            progress.checkpoint()
        path = Path(entry["path"])
        try:
            size = path.stat().st_size
            if entry.get("digest") and size <= DIRECT_MAX_BYTES:
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != entry["digest"]:
                        changed.append(path.name)
            with Image.open(path) as image:
                # 仅打开文件头无法识别数据被截断的图片。已超限的文件无需解码。
                if size <= DIRECT_MAX_BYTES and image.format in DIRECT_FORMATS:
                    image.load()
                images.append(
                    {
                        "fileName": path.name,
                        "format": image.format,
                        "width": image.width,
                        "height": image.height,
                        "sizeBytes": size,
                    }
                )
        except FileNotFoundError:
            missing.append(path.name)
        except (OSError, SyntaxError, Image.DecompressionBombError):
            issues.append(f"{kind}无法读取：{path.name}")
    if missing:
        issues.insert(0, f"{len(missing)} 张{kind}找不到：{'、'.join(missing[:3])}")
    issues.extend(image_rule_issues(images, kind))
    if changed and not issues:
        issues.append(f"图片内容已改变，请先核对素材：{'、'.join(changed[:3])}")
    return issues


def _invalid_format(image: dict) -> bool:
    return (
        not image["fileName"].lower().endswith(DIRECT_SUFFIXES)
        or image["format"] not in DIRECT_FORMATS
    )


def image_rule_issues(images: list[dict], kind: str) -> list[str]:
    """商品图和通用图共用单图规则，轮播张数按款式合计。"""
    issues: list[str] = []
    checks = (
        ("不是 JPG 或 PNG", _invalid_format),
        ("不是正方形", lambda i: i["width"] != i["height"]),
        (f"边长小于 {DIRECT_MIN_EDGE}", lambda i: min(i["width"], i["height"]) < DIRECT_MIN_EDGE),
        ("超过 2MB", lambda i: i["sizeBytes"] > DIRECT_MAX_BYTES),
    )
    for label, failed in checks:
        names = [image["fileName"] for image in images if failed(image)]
        if names:
            issues.append(f"{len(names)} 张{kind}{label}：{'、'.join(names[:3])}")
    return issues


def preparing_status(issues: list[str]) -> str:
    return "needs_fix" if issues else "pending_config"
