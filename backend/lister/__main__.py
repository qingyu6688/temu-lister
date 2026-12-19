"""标准输入输出上的 JSON 行协议：每行一个请求，每行一个响应。"""

import json
import logging
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from logging.handlers import RotatingFileHandler
from pathlib import Path

from lister.app import Application
from lister.database import default_data_dir
from lister.errors import UserError
from lister.instance import own_data_dir

WORKER_COUNT = 4
LOG_MAX_BYTES = 2 * 1024 * 1024


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    target = sys.stdout
    # 第三方库万一 print，不能混进协议流
    sys.stdout = sys.stderr

    data_dir = default_data_dir()
    try:
        with own_data_dir(data_dir):
            serve(data_dir, target)
    except UserError as exc:
        # 保留通信通道，让第二个窗口显示具体原因，不接触首个窗口的库。
        for line in sys.stdin:
            try:
                request_id = json.loads(line).get("id")
            except (ValueError, AttributeError):
                request_id = None
            reply = {"id": request_id, "ok": False, "error": str(exc)}
            target.write(json.dumps(reply, ensure_ascii=False) + "\n")
            target.flush()


def serve(data_dir: Path, target) -> None:
    log_file = RotatingFileHandler(
        data_dir / "lister.log", maxBytes=LOG_MAX_BYTES, backupCount=2, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[log_file],
    )
    # httpx 的 INFO 日志会记录每次请求地址，没有必要
    logging.getLogger("httpx").setLevel(logging.WARNING)

    app = Application(data_dir)
    write_lock = threading.Lock()

    def respond(line: str) -> None:
        try:
            response = app.handle(json.loads(line))
        except (json.JSONDecodeError, AttributeError):
            response = {"id": None, "ok": False, "error": "请求格式错误"}
        with write_lock:
            target.write(json.dumps(response, ensure_ascii=False) + "\n")
            target.flush()

    with ThreadPoolExecutor(max_workers=WORKER_COUNT) as pool:
        for line in sys.stdin:
            if line.strip():
                pool.submit(respond, line)
    app.close()


if __name__ == "__main__":
    main()
