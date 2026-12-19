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
| `products.import` | `path`、`titleCsv` | 按规范化后的目录匹配商品，CSV 可为空。仅新款套用默认主图，张数不足时使用第 1 张并附带提醒。返回 `created`、`updated` 和 `warnings`。有待核对款时另返回 `pending` 款数，不计入已更新 |
| `products.list` | `query`、`status` | 搜索标题、文件夹、货号、状态文字。可用 `status=material_pending` 单独筛选待核对款 |
| `products.counts` | — | 总款数、图片数、各状态数量、`reviewPending` 待核对款数和 `templateReady` |
| `products.get` | `id` | 商品详情和图片，`images[].sourcePosition` 是从 1 开始的文件名自然序号 |
| `products.update` | `id`、`title`、`sku` | 保存标题和货号 |
| `products.reorderImages` | `id`、`imageIds` | 必须包含该商品的全部图片 |
| `products.coverDefaults` | 无 | 返回 `enabled` 和 `position`，未设置时为关闭和第 1 张 |
| `products.saveCoverDefaults` | `enabled` 布尔值、`position` 为 1 到 10 的整数 | 保存并返回本机设置，不改变商品 |
| `products.applyCoverDefaults` | `ids`、`position` | 需开启且序号与保存值一致。按文件名顺序取图，返回处理款数 `updated` 和跳过的文件夹名数组 `skipped`。图数不足、不可排图时跳过 |
| `products.setCovers` | `ids`、`position` | 按当前图片顺序设置批量首图，返回处理款数和跳过的款式 |
| `materials.inspect` | `id` | 读取当前商品、源目录与版本记录，返回本次比对结果 |
| `materials.thumbnail` | `id`、`token`、`name` | 复核后返回当前图片的 WebP 数据网址 |
| `materials.accept` | `id`、`token` | 采纳本地素材，返回 `{version}` |
| `titles.settings`、`titles.save` | 读取无参数，保存见下文 | 返回标题服务公开设置，不返回密钥 |
| `titles.models` | 无 | 使用已保存的地址和凭据查询模型，返回名称数组 |
| `titles.plan` | `ids` | 返回待生成范围、跳过原因和本批设置 |
| `titles.cover` | `planId`、`id` | 返回即将发送的 JPEG 数据网址，仅本地预览 |
| `titles.start` | `planId`、`ids` | 用户确认后启动一次，返回任务进度 |
| `titles.status`、`titles.cancel` | `jobId` | 查询或停止后续请求，返回任务进度和已有结果 |
| `titles.apply` | `jobId`、`items: [{id, title}]` | 逐款写入审核通过的标题，返回 `saved` 编号数组和 `skipped: [{id, reason}]` |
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
| `publish.batches` | — | 按最近一轮倒序返回全部本机发布批次 |
| `publish.batch` | `batchId` | 批次汇总、各轮历史和逐款回执 |
| `publish.exportBatch` | `batchId`、可选 `path` | 导出原批次全部明细，返回 `{path}`。路径为空写入本机 exports，指定路径须以 .csv 结尾 |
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

当前确认页缺少 `planToken` 时会停止提交。普通新批次仍兼容未传摘要的旧调用，这类调用无法比较确认前后的内容。

### 1.2 回查与解除锁定

开始提交、回查与解锁互斥。队列尚在运行时不允许再次提交、回查、解锁或更换凭据。同步不会发起发布。

回查优先匹配远端任务号，再按同店采集箱匹配，核对站点和本次提交时间。没有箱号的本机待核对任务，只有在查全、同店同站点且同标题的本地和远端候选都唯一时才关联。过期回执不参与重试匹配。

仅本机 `publish_unknown` 且无远端任务号、平台商品号和远端状态的任务可申请解锁。须在最近一次尝试开始至少 2 分钟后发起完整回查，并确认没有匹配或可疑记录。提前回查后只等待不会生效。后端在写入事务中再次核对，回查失败或 `complete=false` 时不能沿用上次结果。

### 1.3 批次与续跑

批次编号为正整数。列表和详情提供 `id`、`shopId/shopName`、`site/siteName`、`createdAt/updatedAt`、`state`、`total`、`pending`、`resumable` 和 `rounds`。状态取最近一轮，可为运行中 `running`、已停止 `stopped`、中断 `interrupted`、本轮结束 `completed`。本轮结束后仍可能有缺资料的未开始款，不能据此判断最终上架结果。

- 详情的 `runs` 按轮次排序。每轮含 `id, number, state, createdAt, finishedAt, total, started, note`，其中 `started` 为已登记尝试数。
- `items` 按原批顺序返回 `productId, folderName, title, sku, round, outcome, collectBoxId, message, reason, resumable, updatedAt`。已删除商品编号为空。提交回执可能是 `pending, submitting, accepted, rejected, unknown, unsent, skipped`。只有 `pending` 且 `resumable` 为真的行可进入续跑核对。运行期间不可续跑。
- `publish.plan` 或 `batch.start` 的 `plan` 类型可额外传 `resumeBatchId` 和全部可核对的原序编号。返回计划会带同一批次编号。后端限制原店铺和站点，按当前模板和资料重新计算阻断项。
- `publish.start` 续跑须传同一 `resumeBatchId`、`shopId`、`site`、`planToken` 及全部通过核对的原序 `ids`。摘要同时绑定批次、轮次和未开始款范围。普通计划、旧轮计划和跨批计划不能互换。复核变化需重新确认，接口不会重试提交。
- `publish.queue` 在成功入队后增加 `batchId`，可据此打开对应批次。新批次调用省略 `resumeBatchId`，不传空值。发布队列运行时 `products.delete` 会被拒绝。

### 商品素材核对

商品摘要的 `reviewPending` 为布尔值，和商品处理状态分别保存。详情的 `materialRevision` 是最新素材记录编号，旧商品可以为空。旧图片没有历史摘要时 `digest` 为空字符串。

- `materials.inspect` 只接受本机商品正整数编号。返回 `id`、`folderName`、`sku`、`title`、`nextTitle`、`fileTitle`、`manualTitle`、`protected`、`legacy`、`changed`、`canAccept`、`issues`、`images`、`history`、`token`。其中 `protected` 表示关联创建或发布记录，`legacy` 表示缺少图片内容摘要，`changed` 包括待建立摘要或待清除的重导标记。存在读取异常时不可采纳。
- 每张图包含 `name`、`kind`、`before` 和 `after`。变化类型为 `added`、`removed`、`replaced`、`unchanged`、`unknown`。尺寸信息含 `width`、`height` 和 `sizeBytes`，缺少的一侧为空。版本记录按倒序返回最近 20 条 `{version, createdAt, summary}`。
- 预览和采纳均须传回同款的确认摘要，不能自选路径或传入替换标题。预览只接受本次目录中的文件名，文件超过 32 MiB 时提示在本机查看。商品或文件已变更时必须重新核对。无变化时不新增版本。批量操作顺序调用单款核对，停止后不再启动下一款。

### AI 英文标题

- 设置包含 `baseUrl`、`protocol`（`responses` 或 `chat`）、`model`、`prompt`（1 至 4000 字符）、`maxLength`（1 至 250，默认 250）和 `batchLimit`（1 至 50，默认 10）。保存可另传 `apiKey` 或 `clearKey`。原有密钥时更换地址，须重新提供密钥或清除原密钥。返回值另含 `hasKey`、`ready` 和 `defaultPrompt`。配置齐全不代表模型一定支持图片。
- 本地核对接收有序、不重复的正整数编号。返回 `planId`、`baseUrl`、`model`、`ready`、`maxLength`、`batchLimit` 和 `items: [{id, folderName, coverImageId, reason}]`。启动时只传 `reason` 为空的编号，数量和顺序必须完全一致。重新核对或保存设置会使旧计划失效。
- 进度含 `jobId`、`state`、`total`、`done`、`error` 和 `items: [{id, title, error}]`。状态为 `running`、`cancelling`、`completed`、`cancelled` 或 `failed`。只保留当前任务，停止或失败后仍可审核已成功的款。
- 远程服务使用 HTTPS，本机回环地址也允许 HTTP 和省略密钥。读取模型调用 `GET /models`，不传图。确认后按协议调用 `POST /responses` 或 `POST /chat/completions`。每次只发送一款的首图、提示词和生成参数，输出上限 1024 个令牌，请求带 `store: false`。数据留存和计费以服务商约定为准。
- 请求超时参数为 45 秒，响应正文上限 1 MiB，禁用重定向、环境代理和自动重试。取消无法撤回已发出的请求。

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

**验证边界**　0.10.0 未实发。历史演练脚本 `backend/tools/rehearse_publish.py` 会真实上传图片，创建和发布使用模拟回执，不属于离线测试。

登录信息存在数据目录的 `miaoshou-session.bin`，用 DPAPI 加密。妙手的自动登录凭证每用一次就换新，浏览器关闭时可能来不及写盘，所以另存一份。
