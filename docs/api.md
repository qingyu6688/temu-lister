# 接口设计文档

## 1. 界面与后端

标准输入输出，每行一个 JSON。

```text
请求  {"id": 1, "method": "products.get", "params": {"id": 3}}
成功  {"id": 1, "ok": true, "result": {...}}
失败  {"id": 1, "ok": false, "error": "可直接展示的中文提示"}
```

| 方法 | 参数 | 说明 |
|---|---|---|
| `app.info` / `app.openDataDir` | — | 版本和数据目录 / 打开数据目录 |
| `events.list` | — | 最近 300 条操作记录 |
| `products.import` | `path`、`titleCsv` | 导入总目录，CSV 可为空 |
| `products.list` | `query`、`status` | 搜索标题、文件夹、货号、状态文字 |
| `products.counts` | — | 总款数、图片数、各状态数量 |
| `products.get` | `id` | 商品详情和图片 |
| `products.update` | `id`、`title`、`sku` | 保存标题和货号 |
| `products.reorderImages` | `id`、`imageIds` | 必须包含该商品的全部图片 |
| `products.setCovers` | `ids`、`position` | 批量首图，返回跳过的款式 |
| `products.validate` | `ids` | 预览数据和阻塞原因，含本地新款的轮播通用图问题 |
| `products.exportPreview` | `ids`、`path` | 导出前重新检查通用图。路径为空时写到数据目录 `exports` |
| `products.delete` / `products.openFolder` | `ids` / `id` | 删除记录 / 打开源文件夹 |
| `images.thumb` | `kind`、`id`、`size` | 返回 webp 的 data URL |
| `sharedImages.get` | — | 通用图设置 |
| `sharedImages.loadFolder` | `path` | 用文件夹内容替换通用图并启用 |
| `sharedImages.configure` | `enabled`、`placement` | 位置：`both`、`carousel`、`detail` |
| `sharedImages.reorder` / `remove` | `imageIds` / `ids` | 排序 / 移除 |
| `connection.get` / `save` / `test` | `appKey`、`appSecret` | 不返回密钥；`test` 只读取店铺列表 |
| `connection.options` | — | 已缓存的店铺和站点 |
| `browser.open` / `status` | — | 打开妙手专用浏览器 / 是否打开 |
| `template.get` / `save` / `check` | 店铺、站点、模板名称、仓库、尺码表、制造地点、库存 | `check` 在空白表单里套用模板并列出缺少的必填项 |
| `publish.plan` | `ids` | 确认页数据。按目标判断是否直发，直发时检查轮播通用图，不产生远程操作 |
| `publish.start` | `ids`、`shopId`、`site` | **提交真实任务**。重新检查店铺、站点与图片，队列使用本次检查过的模板和通用图配置 |
| `publish.queue` / `stop` | — | 队列进度 / 停止 |
| `publish.sync` | — | 读取妙手发布记录并更新本地状态 |
| `publish.tasks` / `export` | `path` | 任务列表 / 导出 CSV |
| `publish.release` | `id` | 人工确认没有提交成功，解除锁定；必须先同步过 |
| `publish.openEditor` | `id` | 在专用浏览器打开妙手编辑页，只允许妙手域名 |

## 2. 妙手开放平台

签名见 `backend/lister/miaoshou.py`。

| 接口 | 用途 | 是否写入 |
|---|---|---|
| `get_shop_list`、`get_publish_site_options` | 店铺和站点 | 否 |
| `search_move_collect_list` | 发布记录，每页 20 条 | 否 |
| `get_site_collect_item_info` | 采集箱商品保存的站点，提交前核对 | 否 |
| `save_move_collect_task` | 发布已有采集箱商品 | **是** |

错误分三类：`RejectedError` 妙手明确拒绝；`UnsentError` 没有发出，可重试；`UnknownOutcomeError` 可能已收到，必须先回查。网关和下游错误（`upstream*`、`system*`、`redis*`）按最后一类处理。

## 3. 妙手网页

选择器集中在 `backend/lister/miaoshou_page.py`，对照 2026-12-19 的线上页面编写，妙手改版后优先检查这里。

妙手改版后，先用 `backend/tools/rehearse_publish.py` 演练，再发布真实商品。用法写在文件开头。

登录信息存在数据目录的 `miaoshou-session.bin`，用 DPAPI 加密。妙手的自动登录凭证每用一次就换新，浏览器关闭时可能来不及写盘，所以另存一份。
