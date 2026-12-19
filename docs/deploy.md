# 部署说明文档

以下命令在项目根目录的 PowerShell 中执行。

## 1. 首次准备

```powershell
npm ci
uv sync --directory backend --locked
```

## 2. 开发

```powershell
npm run dev
```

浏览器打开 `http://127.0.0.1:1430/`，数据默认写在 `.dev-data`。没有系统选目录窗口，需要手动填路径。切换到桌面调试前先停止这个开发服务器。

```powershell
npm run app
```

启动桌面窗口。数据默认写在 `%LOCALAPPDATA%\TemuLister\data`，可用 `LISTER_DATA_DIR` 改到别处。安装位置与数据目录相互独立，升级时应沿用原来的安装目录，事先退出应用并备份数据目录。

## 3. 打包

```powershell
npm run bundle
```

先用 PyInstaller 打包后端，再生成安装包：`target\release\bundle\nsis\TemuLister_版本号_x64-setup.exe`。目标电脑不用装 Python，需要 WebView2（Windows 11 自带）。

## 4. 检查

```powershell
npm run lint
npm test
uv run --directory backend pytest
uv run --directory backend ruff check .
cargo clippy --manifest-path src-tauri/Cargo.toml
```
