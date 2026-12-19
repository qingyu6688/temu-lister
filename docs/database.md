# 数据库设计文档

SQLite，文件为数据目录下的 `lister.sqlite3`。默认数据目录 `%LOCALAPPDATA%\TemuLister\data`，可用环境变量 `LISTER_DATA_DIR` 指定。

| 表 | 用途 | 关键约束 |
|---|---|---|
| `products` | 商品款式 | `folder_path`、`sku` 唯一，均不区分大小写 |
| `product_images` | 商品图片和顺序 | 随商品级联删除，`(product_id, path)` 唯一 |
| `import_batches` | 每次导入的总目录和新增、更新数量 | `products.import_batch_id` 指向最近一次 |
| `shared_images` | 通用图及顺序；是否启用和追加位置存在 `settings` | `path` 唯一 |
| `settings` | 键值设置，密钥为 DPAPI 密文 | 主键 `key` |
| `sku_sequences` | 每日货号流水 | 主键 `day` |
| `publish_tasks` | 发布任务，存标题、货号、店铺等快照 | 同一商品、店铺、站点只有一条；商品删除后保留 |
| `publish_attempts` | 每次提交的时间和结果 | 随任务级联删除 |
| `events` | 操作记录 | 商品删除后保留记录，`product_id` 置空 |
| `schema_migrations` | 已执行的迁移 | 主键 `version` |

`products.status` 取值与原软件的 11 种状态对应：

| 值 | 显示 | 由谁写入 |
|---|---|---|
| `pending_config`、`needs_fix` | 待配置、需修正 | 本地校验自动判断 |
| `created`、`create_failed`、`create_unknown` | 已创建、创建失败、创建待核对 | 创建流程|
| `submitting`、`submitted` | 正在提交、已提交发布 | 提交流程|
| `processing`、`published`、`publish_failed`、`publish_unknown` | 发布处理中、发布成功、发布失败、发布待核对 | 回查流程|

进入创建或发布阶段后，本地校验不再改动状态，图片顺序也会锁定。

从 0.4.1 起，新款在收到妙手的创建回执时单独提交一次事务。按本次任务和尝试编号核对提交状态，写入 `publish_tasks.collect_box_id`，并在商品的采集箱 ID 为空时同步补上。其他店铺已有的 ID 保持不变，各店铺和站点以自己的任务记录为准。此时仍是 `submitting`，取得发布回执后才改为 `submitted`。

异常退出后，重启会把中断的任务标记为 `publish_unknown`，保留已写入的 ID。已恢复的尝试不会再被旧进程的迟到回执覆盖。此修复沿用现有字段，无需迁移。

迁移文件按文件名顺序执行，每个文件一个事务。
