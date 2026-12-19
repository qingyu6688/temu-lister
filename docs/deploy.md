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

## 5. 版本升级与回退

1. 核对[发布页](https://github.com/qingyu6688/temu-lister/releases)的版本和安装包名。在下载目录执行下方命令，确认输出与同版本 SHA256SUMS.txt 一致。
2. 先完成队列并退出上架台。备份整个安装目录和数据目录，包含数据库的 WAL、SHM 文件及本机账号配置。备份仅在本机保存。
3. 将新版安装到原位置。首次启动后端时自动执行尚未登记的迁移。0.10.0 沿用 0.9.0 的迁移 0006，保留原商品、图片顺序和任务。升级时不会扫描用户目录，旧图片的内容摘要留空。首次核对时看过实际文件再建立本机比对记录。旧批次缺少完整范围，升级后不生成历史续跑入口。打开「任务记录」和「商品」核对历史记录。遇到待核对状态先查明结果。
4. 回退前先退出程序，另存升级后的完整数据。核对此后新增的任务及远端结果，再恢复原版本及配套数据。不要混用两个时期的数据库和日志文件，也不要用旧记录重新发布结果不明的商品。

从下载目录使用 PowerShell 核对 0.10.0 安装包。

~~~powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\TemuLister_0.10.0_x64-setup.exe
~~~

### 可选的标题服务

默认不配置密钥或模型。标题服务复用 httpx、Pillow 和 Windows DPAPI，无新增环境变量、常驻端口或数据库迁移。只允许远端 HTTPS 或本机回环服务，地址须指向 API 根目录。更换 Windows 用户后如无法解密，请重新填写本机密钥。分发安装包和提交故障报告时不要附带用户数据库、商品文件或密钥。

## 6. 维护版本

在项目根目录同步修改前端、Tauri、Cargo、Python 的项目版本和各自锁文件，并在更新日志顶部记录变更。测试中的 test_versions.py 会检查这些位置。全量验证通过后再创建对应的 Git 标签。源码、安装包和校验值应指向同一版本。
