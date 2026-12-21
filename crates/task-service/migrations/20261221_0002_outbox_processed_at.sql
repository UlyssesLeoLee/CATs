-- T-42 / 归属方案 P2：outbox 轮询 relay 的消费标记列
-- 引用: doc/03-详细设计/接口设计/CATs_长任务与CDC_serverless归属方案_v1.0.md §4 P2
--       doc/03-详细设计/接口设计/CATs_Debezium_outbox集成_v1.0.md §1（EventRouter wire 形状）
--
-- 背景：权威 outbox_event 形状（20261220_0001，与 project_db 同形）无消费标记。
-- Debezium 路径靠 WAL 位点追踪消费进度；轮询 relay 路径需要一个行级标记。
-- 本迁移**追加**可空列 processed_at（ additive，不改既有列）：
--   - Debezium EventRouter 不读此列，两路径可共存；
--   - relay 以 `processed_at IS NULL` 扫未投递行，投递成功后置 now()；
--   - 崩溃语义 at-least-once：produce 成功但标记前崩溃 → 重投，消费端按 event_id 幂等。
-- 不用 id 游标方案：BIGSERIAL 分配序 ≠ 提交序，游标会漏掉晚提交的低 id 行。

ALTER TABLE outbox_event ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ;

-- 部分索引：只索引未投递行，relay 扫描 O(未投递数) 而非全表
CREATE INDEX IF NOT EXISTS idx_task_db_outbox_unprocessed
    ON outbox_event (id) WHERE processed_at IS NULL;