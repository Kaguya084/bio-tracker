-- Project Labyrinth · bio-tracker
-- 全量快照模式迁移：删除旧逐条同步遗留的 4 列
--
-- 背景：同步改为「每用户一行完整快照」后，以下列不再使用：
--   sync_code : 旧配对码方案隔离键（已改用 owner_uid）
--   device_id : 旧逐条 LWW 的设备标识（快照模式无需）
--   deleted   : 旧 tombstone 标记（全量覆盖天然传播删除）
--   id        : 主键，保留（PostgreSQL 主键约束不可直接 DROP）
--
-- 执行前注意：请先确认云函数 bio-api 已更新为快照模式（不再写这 4 列），
-- 否则 DROP 后 INSERT 会因引用不存在的列而失败。
-- 关联索引一并清理（依赖 sync_code 列）。

ALTER TABLE health_sync DROP COLUMN IF EXISTS sync_code;
ALTER TABLE health_sync DROP COLUMN IF EXISTS device_id;
ALTER TABLE health_sync DROP COLUMN IF EXISTS deleted;

DROP INDEX IF EXISTS idx_health_sync_code_bucket;
DROP INDEX IF EXISTS idx_health_sync_updated;

-- idx_health_sync_owner_bucket 仍适用于快照查询（owner_uid+bucket+rec_key），保留。
-- 快照模式每个 owner_uid 只有一行，若需强约束可改为唯一索引；
-- 当前旧数据尚未清理，先不建 UNIQUE，待首次 push 清完旧行后再评估。

-- 旧逐条记录清理：迁移后首次 push 会 DELETE 全用户旧行再写快照，
-- 若需提前清理可执行（谨慎）：
-- DELETE FROM health_sync WHERE bucket <> '_snapshot';
