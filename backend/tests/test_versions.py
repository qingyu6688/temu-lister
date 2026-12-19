"""公开版本以 package.json 为准，防止安装包、进程和锁文件标识不同。"""

import json
import re
import tomllib
from pathlib import Path

from lister import VERSION

ROOT = Path(__file__).resolve().parents[2]


def _config(path: str) -> dict:
    data = (ROOT / path).read_text(encoding="utf-8-sig")
    return json.loads(data) if path.endswith(".json") else tomllib.loads(data)


def _locked(path: str, name: str) -> str:
    return next(row["version"] for row in _config(path)["package"] if row["name"] == name)


def test_release_version_consistency():
    frontend = _config("package.json")
    npm = _config("package-lock.json")
    python = _config("backend/pyproject.toml")["project"]
    rust = _config("src-tauri/Cargo.toml")["package"]
    versions = {
        VERSION,
        frontend["version"],
        npm["version"],
        npm["packages"][""]["version"],
        python["version"],
        _locked("backend/uv.lock", python["name"]),
        rust["version"],
        _locked("Cargo.lock", rust["name"]),
        _config("src-tauri/tauri.conf.json")["version"],
    }
    assert versions == {VERSION}
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
    changelog = (ROOT / "docs/changelog.md").read_text(encoding="utf-8-sig")
    assert changelog.split("\n## ", 1)[1].startswith(f"{VERSION}（")
