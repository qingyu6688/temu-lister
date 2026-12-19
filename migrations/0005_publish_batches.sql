-- 只记录升级后明确确认过的整批范围。历史任务缺少未开始款，无法据此反推批次。
CREATE TABLE publish_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id TEXT NOT NULL,
    shop_name TEXT NOT NULL,
    site TEXT NOT NULL,
    site_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE publish_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES publish_batches(id),
    number INTEGER NOT NULL CHECK (number > 0),
    state TEXT NOT NULL CHECK (state IN ('running','stopped','interrupted','completed')),
    created_at TEXT NOT NULL,
    finished_at TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    UNIQUE (batch_id, number)
);
CREATE UNIQUE INDEX idx_publish_running ON publish_runs(state) WHERE state = 'running';

-- 一款在同一批次中只允许开始一次。尝试与款式的关联在联网前的同一事务写入。
CREATE TABLE publish_batch_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES publish_batches(id),
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    folder_name TEXT NOT NULL,
    title TEXT NOT NULL,
    sku TEXT NOT NULL,
    collect_box_id TEXT NOT NULL DEFAULT '',
    run_id INTEGER REFERENCES publish_runs(id),
    attempt_id INTEGER UNIQUE REFERENCES publish_attempts(id),
    skip_reason TEXT NOT NULL DEFAULT '',
    UNIQUE (batch_id, product_id),
    CHECK (attempt_id IS NULL OR run_id IS NOT NULL)
);
CREATE INDEX idx_batch_order ON publish_batch_items(batch_id, id);
CREATE INDEX idx_batch_product ON publish_batch_items(product_id, run_id);
CREATE INDEX idx_batch_run ON publish_batch_items(run_id);

-- 保存每轮确认的范围和顺序，未开始的款式可以出现在后续多轮清单中。
CREATE TABLE publish_run_items (
    run_id INTEGER NOT NULL REFERENCES publish_runs(id),
    item_id INTEGER NOT NULL REFERENCES publish_batch_items(id),
    position INTEGER NOT NULL,
    PRIMARY KEY (run_id, item_id),
    UNIQUE (run_id, position)
);

-- 同款另开批次并且已有尝试时，不能再从旧批次续跑，哪怕另一次明确失败。
CREATE VIEW publish_batch_progress AS
SELECT i.*,
       CASE
         WHEN i.run_id IS NOT NULL THEN ''
         WHEN i.product_id IS NULL THEN '商品已从本机删除'
         WHEN EXISTS (
             SELECT 1 FROM publish_batch_items other
             JOIN publish_batches b ON b.id = other.batch_id
             WHERE other.product_id = i.product_id AND other.attempt_id IS NOT NULL
               AND b.shop_id = original.shop_id AND b.site = original.site
               AND other.run_id > first_run.id
         ) THEN '此款已在其他批次开始提交，请核对发布任务'
         ELSE ''
       END AS reason
FROM publish_batch_items i
JOIN publish_batches original ON original.id = i.batch_id
JOIN publish_runs first_run ON first_run.batch_id = i.batch_id AND first_run.number = 1;
