# 开发环境

2026-12-19 复核，适用于 0.10.0。使用项目内 Python 虚拟环境、npm 和 Rust stable 构建。

| 项目 | 版本 |
|---|---|
| 操作系统 | Windows 11 专业版 10.0.26200 |
| Node.js / npm / pnpm | 24.9.0 / 11.6.0 / 11.25.0 |
| Python / pip / uv | 3.12.3 / 25.2 / 0.10.7 |
| Rust | 1.96.0 |
| Java | 21.0.3（本项目不用） |
| Git | 2.47.1 |
| WebView2 | 159.0.4402.55 |
| MySQL 客户端 | 8.0.46（本项目使用 SQLite） |

- 界面开发端口：`1430`
- 环境变量：`LISTER_DATA_DIR` 指定数据目录；`LISTER_PYTHON` 指定开发时使用的 Python。
