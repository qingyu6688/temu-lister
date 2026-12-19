// 用 PyInstaller 把后端打成独立程序，目标电脑不用装 Python
import { spawnSync } from "node:child_process";
import { cpSync, rmSync } from "node:fs";
import path from "node:path";
import process from "node:process";

const root = path.resolve(import.meta.dirname, "..");
const backend = path.join(root, "backend");
const output = path.join(backend, "build");
const target = path.join(root, "src-tauri", "backend");

const result = spawnSync(
  path.join(backend, ".venv/Scripts/python.exe"),
  [
    "-m",
    "PyInstaller",
    "lister/__main__.py",
    "--name",
    "lister-backend",
    "--noconfirm",
    "--clean",
    "--console",
    "--paths",
    ".",
    "--add-data",
    `${path.join(root, "migrations")}${path.delimiter}migrations`,
    // Playwright 的驱动是数据文件，不显式收集会漏掉
    "--collect-all",
    "playwright",
    "--distpath",
    path.join(output, "dist"),
    "--workpath",
    path.join(output, "work"),
    "--specpath",
    output,
  ],
  { cwd: backend, stdio: "inherit" },
);
if (result.status !== 0) process.exit(result.status ?? 1);

rmSync(target, { recursive: true, force: true });
cpSync(path.join(output, "dist", "lister-backend"), target, { recursive: true });
