-- 同一商品在同一店铺、同一站点只有一条任务，每次提交记在 publish_attempts。
-- 标题、货号等存快照，商品删除后仍能查历史。
CREATE TABLE publish_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    sku TEXT NOT NULL,
    -- 商品删除后重新导入会换 id，靠来源目录认出以前提交过
    folder_path TEXT NOT NULL DEFAULT '' COLLATE NOCASE,
    shop_id TEXT NOT NULL,
    shop_name TEXT NOT NULL DEFAULT '',
    site TEXT NOT NULL,
    site_name TEXT NOT NULL DEFAULT '',
    -- direct：新款网页直发；collect_box：已有采集箱 ID，走开放接口；synced：从妙手同步来的
    route TEXT NOT NULL,
    status TEXT NOT NULL,
    remote_status TEXT NOT NULL DEFAULT '',
    remote_task_id TEXT NOT NULL DEFAULT '',
    collect_box_id TEXT NOT NULL DEFAULT '',
    platform_item_id TEXT NOT NULL DEFAULT '',
    edit_url TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '',
    -- 最近一次向妙手核对的时间，空表示还没核对过
    checked_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_publish_tasks_target ON publish_tasks(product_id, shop_id, site)
    WHERE product_id IS NOT NULL;
CREATE UNIQUE INDEX idx_publish_tasks_remote ON publish_tasks(remote_task_id)
    WHERE remote_task_id <> '';
CREATE INDEX idx_publish_tasks_folder ON publish_tasks(folder_path);
CREATE INDEX idx_publish_tasks_status ON publish_tasks(status);

CREATE TABLE publish_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES publish_tasks(id) ON DELETE CASCADE,
    -- submitting / accepted / rejected / unsent / unknown
    outcome TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_publish_attempts_task ON publish_attempts(task_id, id);
