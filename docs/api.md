# 接口设计文档

## 1. 界面与后端

桌面端通过标准输入输出传递 UTF-8 JSON，每行一条。并发响应按 `id` 匹配。业务错误只结束对应请求。响应损坏、编号不匹配或进程断开时，桌面端结束所有等待请求并提示重启，不自动重放。若涉及发布，重启后先回查。

```text
请求  {"id": 1, "method": "products.get", "params": {"id": 3}}
成功  {"id": 1, "ok": true, "result": {...}}
失败  {"id": 1, "ok": false, "error": "可直接展示的中文提示"}
```

| 方法 | 参数 | 说明 |
|---|---|---|
| `app.info` / `app.openDataDir` | — | 版本和数据目录 / 打开数据目录 |
| `events.list` | — | 最近 300 条操作记录 |
| `products.import` | `path`、`titleCsv` | 按规范化后的目录匹配商品，CSV 可为空。返回 `created`、`updated` 和 `warnings` |
| `products.list` | `query`、`status` | 搜索标题、文件夹、货号、状态文字 |
| `products.counts` | — | 总款数、图片数、各状态数量和 `templateReady` |
| `products.get` | `id` | 商品详情和图片 |
| `products.update` | `id`、`title`、`sku` | 保存标题和货号 |
| `products.reorderImages` | `id`、`imageIds` | 必须包含该商品的全部图片 |
| `products.setCovers` | `ids`、`position` | 批量首图，返回跳过的款式 |
| `batch.start` | `kind`、`ids`、可选 `path` | 启动本地批量校验，返回初始进度 |
| `batch.status` / `batch.cancel` | `jobId` | 查询或请求取消，返回当前进度 |
| `products.validate` | `ids` | 返回预览数据和 `issues`，无采集箱 ID 的款式重读本地商品图和启用的轮播通用图 |
| `products.exportPreview` | `ids`、`path` | 重新校验并导出含图片路径与问题的 JSON。路径为空时写到数据目录 `exports` |
| `products.delete` / `products.openFolder` | `ids` / `id` | 删除记录 / 打开源文件夹 |
| `images.thumb` | `kind`、`id`、`size` | 返回 webp 的 data URL |
| `sharedImages.get` | — | 通用图设置 |
| `sharedImages.loadFolder` | `path` | 用文件夹内容替换通用图并启用 |
| `sharedImages.configure` | `enabled`、`placement` | 可选 `both`、`carousel`、`detail`。新款直发不支持启用的 `detail` |
| `sharedImages.reorder` / `sharedImages.remove` | `imageIds` / `ids` | 排序 / 移除 |
| `connection.get` / `connection.save` | 无 / `appKey`、`appSecret` | 返回 `appKey` 和 `hasSecret`。更换 AppKey 须同时提供 AppSecret |
| `connection.test` / `connection.options` | — | 以已保存凭据读取并缓存店铺和站点 / 仅读缓存。更换凭据清除缓存，原模板转为无目标的草稿 |
| `browser.open` / `browser.status` | — | 打开妙手专用浏览器 / 是否打开 |
| `template.get` / `template.save` | 无 / 发布目标、模板、发货、库存字段 | 读取生效模板或草稿 / 校验店铺和站点的名称与编号后保存 |
| `template.check` | — | 在妙手空白表单检查已保存模板，返回缺失项 `missing` 和 `skuCount`，不创建商品 |
| `publish.plan` | `ids` | 本地核对，返回 `template`、`items`、`planToken`，不访问妙手 |
| `publish.start` | `ids`、`shopId`、`site`、`planToken` | **启动真实提交队列**。复核本批内容，返回队列状态 |
| `publish.queue` / `publish.stop` | — | 读取进度 / 停止后续提交，等待在途商品返回 |
| `publish.sync` | — | 读取妙手记录并更新本地，返回 `total`、`updated`、`added`、`complete` |
| `publish.tasks` / `publish.export` | 无 / `path` | 返回全部任务及 `canRelease` 等字段 / 导出全部任务 CSV |
| `publish.release` | `id` | 以本地任务编号申请人工解锁，成功后标记为发布失败，不会自动重发 |
| `publish.openEditor` | `id` | 在专用浏览器打开妙手编辑页，只允许妙手域名 |

### 批量校验

`kind` 可取 `preview`、`plan` 或 `export`。编号列表不能为空，须为不重复的正整数。仅导出可传非空路径，扩展名须为 `.json`。同一进程只保留最近一项，旧编号失效。原同步方法继续可用。

- 三个接口都返回 `jobId`、`kind`、`state`、`phase`、`total`、`done`、`issues`、`error` 和 `result`。计数单位为款，一款有多个问题也只计一次。
- `state` 从 `running` 进入 `completed` 或 `failed`。接受取消后先到 `cancelling`，待当前工作停止后到 `cancelled`。重复取消不会启动新任务。失败提示见 `error`。
- `phase` 依次为 `checking`、`finishing`，导出最终替换文件时进入 `writing`。此时取消已来不及，按实际结果显示。即使进度达到总数，也须等到终态。
- 仅 `completed` 具备结果。预览和计划分别沿用 `products.validate` 和 `publish.plan` 的结构，导出返回 `{path}`。其他状态的 `result` 为 `null`。通信中断后只能重查状态，不能自动重发启动命令。
- `batch.cancel` 仅适用于本地工作。确认提交后若后端在复核期间收到 `publish.stop`，复核后不启动队列。队列运行时仍需等待在途请求结束。

### 1.1 确认与提交

1. `publish.plan` 接收无重复的正整数商品编号。每项返回发布路径 `route`、适用的 `collectBoxId` 和拦截原因 `blockers`。新款 `direct` 重读商品图和通用图。已有目标采集箱的 `collect_box` 沿用妙手内容。
2. 界面只按原顺序提交 `blockers` 为空的商品编号，并带回原目标和 `planToken`。该值是模板及可提交款式的 SHA-256 摘要。直发款纳入标题、货号和有序图片信息，含实际使用的通用图。每张图片取编号、路径和实际文件内容的 SHA-256。排队时只保留摘要，轮到上传时逐张复核并把同一份字节交给文件输入框。沿用采集箱的款式只纳入商品编号和采集箱 ID。
3. 开始时重新检查目标、图片和防重条件。任一款被拦截或摘要有变化，整批退回重新核对。队列按确认时的配置逐款处理，`accepted` 只表示妙手已受理，发布结果需回查。

当前确认页缺少 `planToken` 时会停止提交。后端仍兼容未传摘要的旧调用，这类调用无法比较确认前后的内容。

### 1.2 回查与解除锁定

开始提交、回查与解锁互斥。队列尚在运行时不允许再次提交、回查、解锁或更换凭据。同步不会发起发布。

回查优先匹配远端任务号，再按同店采集箱匹配，核对站点和本次提交时间。没有箱号的本机待核对任务，只有在查全、同店同站点且同标题的本地和远端候选都唯一时才关联。过期回执不参与重试匹配。

仅本机 `publish_unknown` 且无远端任务号、平台商品号和远端状态的任务可申请解锁。须在最近一次尝试开始至少 2 分钟后发起完整回查，并确认没有匹配或可疑记录。提前回查后只等待不会生效。后端在写入事务中再次核对，回查失败或 `complete=false` 时不能沿用上次结果。

## 2. 妙手开放平台

签名见 `backend/lister/miaoshou.py`。

| 接口 | 用途 | 是否写入 |
|---|---|---|
| `get_shop_list`、`get_publish_site_options` | 店铺和站点 | 否 |
| `search_move_collect_list` | 发布记录，每页 20 条，最多 100 页，按任务号去重 | 否 |
| `get_site_collect_item_info` | 采集箱商品保存的站点，提交前核对 | 否 |
| `save_move_collect_task` | 发布已有采集箱商品 | **是** |

明确业务拒绝归为 `RejectedError`。确定未发出时归为 `UnsentError` 并停止后续队列。提交后遇到非 2xx、响应残缺、网关或下游错误、结果不明的超时，按 `UnknownOutcomeError` 处理，先回查再决定下一步。

## 3. 妙手网页

选择器集中在 `backend/lister/miaoshou_page.py`，对照 2026-12-19 的线上页面编写，妙手改版后优先检查这里。

新款通过网页先创建采集箱商品，保存箱号后再提交发布。已有采集箱商品仅在保存的站点列表恰好包含目标站点一项时，才通过开放接口提交。

**验证边界**　0.6.0 未实发。历史演练脚本 `backend/tools/rehearse_publish.py` 会真实上传图片，创建和发布使用模拟回执，不属于离线测试。

登录信息存在数据目录的 `miaoshou-session.bin`，用 DPAPI 加密。妙手的自动登录凭证每用一次就换新，浏览器关闭时可能来不及写盘，所以另存一份。
