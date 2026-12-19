"""离线校验基准。在仓库根目录运行，需使用已安装项目依赖的 Python。

    backend/.venv/Scripts/python.exe -B backend/tools/benchmark_validation.py --baseline
    backend/.venv/Scripts/python.exe -B backend/tools/benchmark_validation.py

默认测当前源码，--baseline 只导出 v0.5.0 的后端包和迁移。每组单独创建临时
素材、数据库和测试进程，输出一行 JSON。可用 --case solid 或 --case noise 单测。
不清系统文件缓存，不计素材生成、界面和网络耗时。噪声图使用硬链接节省磁盘。
"""

import argparse
import ctypes
import gc
import json
import multiprocessing
import os
import platform
import random
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import closing
from pathlib import Path
from statistics import median

import PIL
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
BASELINE = "v0.5.0"
CASES = {"solid": (1000, 800, 85), "noise": (120, 1600, 72)}
COLORS = ((54, 95, 132), (204, 137, 76), (210, 168, 118))
LIST_ROUNDS = 5
VALIDATE_ROUNDS = 3
MIB = 1024 * 1024


def _archive(directory: Path) -> Path:
    archive = directory / "baseline.tar"
    source = directory / "baseline"
    subprocess.run(
        ["git", "archive", "--format=tar", "-o", archive, BASELINE, "backend/lister", "migrations"],
        cwd=ROOT,
        check=True,
    )
    with tarfile.open(archive) as bundle:
        bundle.extractall(source, filter="data")
    return source


def _prepare(directory: Path, case: str) -> list[int]:
    count, edge, quality = CASES[case]
    templates = []
    for seed, color in enumerate(COLORS):
        path = directory / f"{seed + 1}.jpg"
        if case == "solid":
            image = Image.new("RGB", (edge, edge), color)
        else:
            pixels = random.Random(seed).randbytes(edge * edge * 3)
            image = Image.frombytes("RGB", (edge, edge), pixels)
        with image:
            image.save(path, "JPEG", quality=quality)
        if path.stat().st_size >= 2 * MIB:
            raise ValueError("合成样本超过 2 MiB，请检查 Pillow 版本和编码参数")
        templates.append(path)

    products = directory / "products"
    products.mkdir()
    for index in range(count):
        folder = products / f"style-{index:04d}"
        folder.mkdir()
        (folder / "title.txt").write_text(f"Sample Product {index:04d}", encoding="utf-8")
        for template in templates:
            path = folder / template.name
            if case == "solid":
                path.write_bytes(template.read_bytes())
            else:
                path.hardlink_to(template)
    return [path.stat().st_size for path in templates]


def _peak_mib() -> float:
    """当前测试进程从启动至今的峰值工作集，不包含创建样本的父进程。"""
    if os.name == "nt":

        class Counters(ctypes.Structure):
            _fields_ = [
                ("size", ctypes.c_uint32),
                ("faults", ctypes.c_uint32),
                ("peak_working_set", ctypes.c_size_t),
                ("others", ctypes.c_size_t * 7),
            ]

        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
        if not get_memory(ctypes.c_void_p(-1), ctypes.byref(counters), counters.size):
            raise ctypes.WinError()
        return round(counters.peak_working_set / MIB, 2)
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (MIB if sys.platform == "darwin" else 1024), 2)


def _time(function, *args):
    gc.collect()
    started = time.perf_counter()
    result = function(*args)
    return round((time.perf_counter() - started) * 1000, 3), result


def _check_order(rows: list[dict], ids: list[int]) -> None:
    if [row["id"] for row in rows] != ids:
        raise RuntimeError("校验结果数量或款式顺序不符")
    names = ["1.jpg", "2.jpg", "3.jpg"]
    if any([Path(p).name for p in row["imagePaths"]] != names for row in rows):
        raise RuntimeError("校验结果图片数量或顺序不符")


def _faults(service, rows: list[dict]) -> dict:
    """完整校验后再换图，覆盖已校验样本发生变化的情况。先断开硬链接再写。"""
    faults = ["找不到", "无法读取", "不是正方形", "超过 2MB"]
    paths = [Path(row["imagePaths"][1]) for row in rows[: len(faults)]]
    original = paths[1].read_bytes()
    for path in paths:
        path.unlink()
    paths[1].write_bytes(original[:-256])
    with Image.new("RGB", (800, 900)) as image:
        image.save(paths[2])
    paths[3].write_bytes(original.ljust(2 * MIB + 1, b"\0"))

    expected = {row["id"]: kind for row, kind in zip(rows[: len(faults)], faults, strict=True)}
    ids = [rows[index]["id"] for index in (1, 5, 0, 6, 3, 4, 2, 7)]
    report = service.validate(ids)
    _check_order(report, ids)
    for row in report:
        reason = expected.get(row["id"])
        issues = row["issues"]
        if not reason and issues:
            raise RuntimeError(f"正常款误报，商品编号 {row['id']}，问题 {issues}")
        if reason and not any(reason in issue and "2.jpg" in issue for issue in issues):
            raise RuntimeError(f"故障图漏报或定位错误，预期 {reason}，实际 {issues}")
    return {"detected": len(faults), "controls": len(ids) - len(faults), "order_ok": True}


def _measure(service, products: Path, count: int) -> dict:
    import_ms, result = _time(service.import_folder, str(products))
    if result != {"created": count, "updated": 0, "warnings": []}:
        raise RuntimeError(f"样本导入数量或警告不符合预期，实际 {result}")
    list_ms = []
    for _ in range(LIST_ROUNDS):
        elapsed, rows = _time(service.search)
        if len(rows) != count or any(row["imageCount"] != len(COLORS) for row in rows):
            raise RuntimeError("列表数量或图片数量不符")
        list_ms.append(elapsed)
        ids = [row["id"] for row in rows]
        del rows
    validation_ms = []
    for index in range(VALIDATE_ROUNDS):
        elapsed, report = _time(service.validate, ids)
        validation_ms.append(elapsed)
        _check_order(report, ids)
        if any(row["issues"] for row in report):
            raise RuntimeError("正常样本被误报")
        if index + 1 < VALIDATE_ROUNDS:
            del report
    return {
        "import_ms": import_ms,
        "list_ms": list_ms,
        "list_median_ms": median(list_ms),
        "validation_ms": validation_ms,
        "validation_median_ms": median(validation_ms),
        "peak_mib": _peak_mib(),
        "faults": _faults(service, report),
    }


def _worker(source: Path, directory: Path, case: str, sizes: list[int]) -> None:
    # 仅从给定的源码目录加载业务包，数据库自动使用该版本附带的迁移。
    sys.path.insert(0, str(source / "backend"))
    from lister import VERSION
    from lister.database import Database, migrations_dir
    from lister.products import ProductService

    if migrations_dir().resolve() != source / "migrations":
        raise RuntimeError("业务包未从指定版本加载")
    count, edge, quality = CASES[case]
    info = {
        "version": VERSION,
        "python": platform.python_version(),
        "pillow": PIL.__version__,
        "sqlite": sqlite3.sqlite_version,
        "case": case,
        "products": count,
        "images": count * len(sizes),
        "edge": edge,
        "quality": quality,
        "template_bytes": sizes,
        "hardlinks": case == "noise",
    }
    with closing(Database(directory / "data")) as db:
        stats = _measure(ProductService(db), directory / "products", count)
    print(json.dumps({**info, **stats}), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help=f"从 Git 只读导出 {BASELINE}")
    parser.add_argument("--case", choices=CASES, help="默认两组都测")
    args = parser.parse_args()
    context = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(prefix="temu-lister-benchmark-") as temp:
        directory = Path(temp).resolve()
        source = _archive(directory) if args.baseline else ROOT
        for case in [args.case] if args.case else CASES:
            sample = directory / case
            sample.mkdir()
            sizes = _prepare(sample, case)
            with closing(
                context.Process(target=_worker, args=(source, sample, case, sizes))
            ) as job:
                job.start()
                job.join()
                if job.exitcode:
                    raise SystemExit(f"{case} 基准失败，退出码 {job.exitcode}")


if __name__ == "__main__":
    main()
