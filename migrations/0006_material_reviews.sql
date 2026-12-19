-- 旧库未保存文件内容，不能用升级时的磁盘文件冒充过去的原图。
ALTER TABLE product_images ADD COLUMN content_digest TEXT NOT NULL DEFAULT '';
ALTER TABLE products ADD COLUMN material_pending INTEGER NOT NULL DEFAULT 0;
ALTER TABLE products ADD COLUMN material_csv_title TEXT NOT NULL DEFAULT '';

-- 审核历史按来源目录延续，本地商品被删除时保留摘要，不保留图片或标题正文。
CREATE TABLE material_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    folder_key TEXT NOT NULL,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    version INTEGER NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(folder_key, version)
);
CREATE INDEX idx_material_versions_product ON material_versions(product_id);
