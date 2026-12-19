-- 按功能清单调整：状态改为原版的 11 种，记录导入批次，通用图改成整体启用
CREATE TABLE import_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_root TEXT NOT NULL,
    created_count INTEGER NOT NULL,
    updated_count INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

ALTER TABLE products ADD COLUMN import_batch_id INTEGER REFERENCES import_batches(id);
UPDATE products SET status = CASE status WHEN 'ready' THEN 'pending_config' ELSE 'needs_fix' END;

ALTER TABLE shared_images DROP COLUMN enabled;
