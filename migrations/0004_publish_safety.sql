-- 仅在本次完整回查明确未命中后允许人工解锁。旧数据需重新核对。
ALTER TABLE publish_tasks ADD COLUMN unmatched_attempt_id INTEGER;

-- 同一采集箱重试时保留上次远端回执归属，避免旧记录误判本次提交。
CREATE TABLE retired_publish_receipts (
    remote_task_id TEXT PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES publish_tasks(id) ON DELETE CASCADE,
    retired_at TEXT NOT NULL
);
