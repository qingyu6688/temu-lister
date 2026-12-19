# 数据库设计文档

使用 SQLite，开启外键和 WAL。数据库文件为数据目录下的 `lister.sqlite3`。默认目录为 `%LOCALAPPDATA%\TemuLister\data`，可用环境变量 `LISTER_DATA_DIR` 指定。后端先取得 `lister.lock` 的系统文件锁再打开数据库。第二个实例不能在同一目录执行迁移或恢复任务，进程退出后系统释放锁。

| 表 | 用途 | 关键约束 |
|---|---|---|
| `products` | 商品款式 | `folder_path`、`sku` 唯一，均不区分大小写 |
| `material_versions` | 来源目录的本机素材版本摘要 | `(folder_key, version)` 唯一，原商品删除后 `product_id` 置空 |
| `product_images` | 商品图片和顺序 | 随商品级联删除，`(product_id, path)` 唯一 |
| `import_batches` | 每次导入的总目录和新增、更新数量 | `products.import_batch_id` 指向最近一次 |
| `shared_images` | 通用图及顺序，启用状态和追加位置存在 `settings` | `path` 唯一 |
| `settings` | 连接凭据、店铺与站点缓存、模板和通用图设置，AppSecret 为 DPAPI 密文 | 主键 `key` |
| `sku_sequences` | 每日货号流水 | 主键 `day` |
| `publish_tasks` | 发布任务，保留标题、货号、目录、店铺和站点快照 | 已关联商品的 `(product_id, shop_id, site)` 唯一，非空字符串的 `remote_task_id` 唯一 |
| `publish_attempts` | 每次提交的时间和结果 | 随任务级联删除 |
| `retired_publish_receipts` | 重试前的旧回执及同一采集箱已排除的历史回执 | 主键 `remote_task_id`，`task_id` 外键随任务级联删除，`retired_at` 记录归档时间 |
| `publish_batches` | 发布批次、店铺与站点 | 一批对应多轮，编号与导入批次独立 |
| `publish_runs` | 轮次、起止时间、状态与停止说明 | `(batch_id, number)` 唯一，运行中的轮次至多一个 |
| `publish_batch_items` | 保存确认商品的名称、货号、箱号及实际开始轮次 | 同批商品唯一，删除时关联编号置空，`attempt_id` 唯一 |
| `publish_run_items` | 每轮确认的商品及顺序 | `(run_id, item_id)` 为主键，每轮位置唯一 |
| `events` | 操作记录 | 商品删除后保留记录，`product_id` 置空 |
| `schema_migrations` | 已执行的迁移 | 主键 `version` |

## 商品状态

`products.status` 保留 11 种状态。模板可用时，界面把 `pending_config` 显示为「待发布」。任务页的「待核对」「失败」「进行中」「已发布」是筛选分组，不新增数据库状态。

| 值 | 显示 | 产生时机 |
|---|---|---|
| `pending_config`、`needs_fix` | 待配置、需修正 | 本地校验自动判断 |
| `created`、`create_failed`、`create_unknown` | 已创建、创建失败、创建待核对 | 保留的创建阶段状态 |
| `submitting`、`submitted` | 正在提交、已提交发布 | 提交前、妙手受理后 |
| `processing`、`published` | 发布处理中、发布成功 | 回查发布记录 |
| `publish_failed`、`publish_unknown` | 发布失败、发布待核对 | 提交和回查结果、中断恢复或人工核对 |

进入创建或发布阶段后，本地校验不再改动状态，图片顺序也会锁定。

## 商品身份和发布历史

导入与历史匹配统一解析绝对路径、目录链接、大小写和 Windows 长路径前缀。删除商品会把任务的 `product_id` 置空。重导后仍按目录、店铺和站点查找历史。遇到同一来源对应多款商品，或同一目标有多个采集箱 ID，暂停该款发布，保留原记录供核对。

每次联网提交前，先写任务和一条 `submitting` 尝试。新款收到创建回执后单独提交事务，写入目标任务的 `collect_box_id`，仅当商品的采集箱 ID 为空时补上。此时仍在提交，按店铺和站点查看任务才能判断实际结果。

尝试结果 `accepted` 表示已受理，`rejected` 和 `unsent` 分别表示被拒绝和未发出，`unknown` 表示待核对。重启时将中断的尝试置为 `unknown`，对应任务置为 `publish_unknown`。已保存的采集箱 ID 保留，迟到回执不能覆盖已恢复的尝试。

## 0.10.0 默认主图

沿用迁移 0006。`settings` 的 `products.cover_defaults` 保存 JSON，例如 `{"enabled":true,"position":3}`。开关是布尔值，序号是 1 到 10 的整数。未设置或值无效时按关闭、第 1 张处理。关闭时保留上次选择的有效序号。应用后直接保存本款图片顺序，文件名序号按需计算，不增加字段。

## 0.9.0 素材版本

迁移 `0006_material_reviews.sql` 新增商品图字段 `content_digest`。保存商品图的 SHA-256，旧库为空字符串，升级时不扫描商品目录、不补造历史。商品表新增 `material_pending`（默认 0）和 `material_csv_title`（默认空），分别保存重导待核对标记和当次 CSV 补缺标题。采纳时清除这两个字段。

`material_versions` 保存编号、规范化目录键、关联商品、同目录递增版本号、变更摘要和时间。通过 `product_id` 索引按商品获取最新记录编号，用于提交前复核。重导未变不重复记版本，采纳和记录同事务。删除本地商品不清除同目录的版本摘要。表中没有原图副本，不能作为素材备份。发布任务、回执和批次继续沿用原表。

## 0.8.0 英文标题

沿用迁移 0005。现有 `settings` 表以 `title.provider` 存放服务地址、协议、模型、提示词、标题长度和单批上限，以 `title.api_key` 存放当前 Windows 用户的 DPAPI 密文。清除密钥会删除对应记录。密钥不与妙手共用。核对计划、压缩首图和待审核建议仅保留在内存，重启后不恢复。

审核写入时逐款开启事务，检查商品仍符合条件，更新标题并将 `title_source` 设为 `file`，记录操作。通过同目录临时文件创建 UTF-8 的 `title.txt`，目标已存在时拒绝覆盖并回滚该款。文件系统和 SQLite 无法共同提交。若文件已落盘、数据库尚未提交时意外退出，先核对文件，再重新导入恢复标题。

## 0.7.0 发布批次

新增迁移 `0005_publish_batches.sql`。保留旧任务与尝试，不从历史任务反推缺失清单。批次明细在首次确认时记录，某款开始时更新为本轮确认过的标题、货号和箱号，之后只依据对应尝试补充回执。原商品删除后，历史回执仍由尝试编号关联。

视图 `publish_batch_progress` 按本批次首轮与其他批次的实际尝试比较，排除目标相同且另行处理过的商品。未开始数包含已删除款，可核对数排除这部分。读取只看本机数据，提交前还要复查商品和发布锁。中断恢复不会发起网络请求。

## 0.6.0 批量校验

沿用 0004。校验进度、取消标记和最近一次结果只在进程内保存。退出后需重新校验，预览、导出和准备确认页均不写入发布任务。旧库未完成的迁移仍在启动时补齐。

## 0.5.0 迁移

按文件名顺序执行迁移，每个文件一个事务。[0004_publish_safety.sql](../migrations/0004_publish_safety.sql) 增加旧回执表及可空整数列 `publish_tasks.unmatched_attempt_id`。

- 回查忽略已归档的远端任务号，避免旧失败记录覆盖重试结果。
- 完整回查无匹配、无歧义时记录最近一次尝试编号。新回查开始、找到记录、重试或人工解除锁定都会清除该值。旧库只有 `checked_at` 的任务须重新回查，解锁条件见[接口设计文档](./api.md)。
- `settings` 中的 `publish.template` 表示已保存模板。更换凭据或测试连接发现目标已变化时，清空模板中的店铺和站点，保留其他字段至 `publish.template.draft`。重新确认并保存后移除草稿。
