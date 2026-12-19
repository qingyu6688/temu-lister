# 上架台 · TemuLister

上架台是一款 Windows 桌面工具，帮助 Temu 半托管商家按款式整理商品图、英文标题和货号，再通过妙手 ERP 核对模板、提交商品并查看处理结果。

**只想整理商品时，使用「校验并预览」即可。** 导入、排图和本地校验都可以离线进行。确认发布后，程序会向妙手提交真实请求。新款可能先生成采集箱记录，遇到超时请先回查，避免重复提交。

## Windows 版 0.8.0

[下载 x64 安装包和校验文件](https://github.com/qingyu6688/temu-lister/releases/tag/v0.8.0) · [问题清单与优化计划](docs/问题清单与优化计划.md) · [更新日志](docs/changelog.md)

**缺英文标题时，可以选用 AI 补标题。** 在「连接设置 → AI 英文标题」配置支持图片输入的模型，回到「商品」勾选款式，点击「AI 补标题」。可先放大核对将发送的首图。确认生成后才会请求所选服务，按款调用可能收费。审核并勾选后才写入商品库和新建 `title.txt`。已有标题和文件都会跳过。[配置与审核步骤](docs/用户使用手册.md#用-ai-补英文标题)

**发布队列停了，从「任务记录 → 发布批次」继续。** 选择原批次，查看每轮处理结果，点「核对未开始款」。先核对原店铺、站点、跳过原因和实际提交数，手动确认后才会继续。可导出整批 CSV，具体见[使用手册](docs/用户使用手册.md)。

校验预览、发布前核对和导出都能查看进度并取消。结果每页 25 款，可只看问题款。翻页和筛选不改变导出或待提交的范围。完整校验的耗时和内存对比见[离线测试报告](docs/test.md)。

升级前先退出程序，备份 %LOCALAPPDATA%\TemuLister\data，再安装到原目录。首次启动会补齐数据库迁移。只有 0.7.0 起确认的新批次支持续跑，0.6.0 及更早的记录仍在「发布任务」中。程序不会自动提交商品。当前版本以离线测试和模拟回执验证，尚未完成真实店铺端到端发布验收。

## 从一批商品开始

将每款商品放入单独的文件夹。导入时选择上层的「本月新款」目录。

```text
本月新款/
├── 挂布-01/
│   ├── 1.jpg
│   ├── 2.jpg
│   ├── 3.jpg
│   └── title.txt
└── 挂布-02/
    ├── 1.jpg
    ├── 2.jpg
    └── 3.jpg
```

1. 在「商品」页导入目录。每款优先读取 `title.txt`，缺少的标题可以用 CSV 补充，或在详情面板里手动填写。
2. 选择商品，核对货号并调整首图。图片排序自动保存，标题和货号要点击「保存」。源图片保持原样。
3. 勾选商品，点击「校验并预览」。批量操作只处理当前筛选范围内勾选的款式。
4. 需要发布时，在「连接设置」测试妙手接口并登录专用浏览器，再到「发布模板」选择店铺和站点。分别核对产品模板、SKU 模板、仓库与库存。
5. 在确认页检查本次会提交和跳过的商品。提交后，在「任务记录」回查结果。妙手受理后仍需等待平台处理。

## 本地开发

Windows 环境使用 Node.js、Python 3.12 或更高版本、uv、Rust stable、MSVC 构建工具和 WebView2。新款直发使用本机 Chrome 或 Edge。界面采用 React 和 TypeScript，Tauri 负责桌面窗口，Python 后端管理 SQLite 数据和妙手连接。

在项目根目录的 PowerShell 中执行以下命令。

```powershell
npm ci
uv sync --directory backend --locked
npm run dev
```

打开 [本地开发页面](http://127.0.0.1:1430/)。网页开发模式默认使用项目下的 `.dev-data`。切换到桌面调试前先停止开发服务器，两个模式使用同一端口。

桌面版默认从 `%LOCALAPPDATA%\TemuLister\data` 读取数据。调试时可在单独的 PowerShell 窗口里指定独立目录，避免使用日常店铺数据。

```powershell
$env:LISTER_DATA_DIR = Join-Path $PWD '.dev-data\desktop'
npm run app
```

## 测试和打包

在项目根目录执行以下命令。Windows 安装包输出到 `target\release\bundle\nsis\`。

```powershell
npm run lint
npm test
uv run --directory backend pytest
cargo test --locked
npm run bundle
```

自动化测试使用模拟发布服务。单独的 `backend/tools/rehearse_publish.py` 会访问真实妙手页面并上传图片，运行前请确认素材和账号。请勿将本地商品库、登录会话、店铺凭据或包含这些内容的日志提交到仓库。

## 项目文档

[用户使用手册](docs/用户使用手册.md) · [需求与验证范围](docs/requirements.md) · [系统设计](docs/design.md) · [详细设计](docs/详细设计说明书.md) · [数据库](docs/database.md) · [接口说明](docs/api.md) · [测试记录](docs/test.md) · [开发与打包](docs/deploy.md) · [更新日志](docs/changelog.md)

## 许可证

本项目使用 [MIT 许可证](LICENSE)。本工具由社区独立开发，使用妙手服务需自行配置账号和店铺授权。
