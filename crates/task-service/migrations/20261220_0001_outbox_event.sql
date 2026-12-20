-- Sprint 5 T-42（T-22 收尾·代码部分）：task_db 标准 outbox_event
-- 引用: doc/03-详细设计/接口设计/CATs_Debezium_outbox集成_v1.0.md §8
--       crates/project-service/migrations/20260919_0001_init.sql（project_db 权威形状）
--
-- 背景：旧 task_events_outbox（UUID id 版）随 0001_init_task_db.sql /
-- 20260919_0001_init.sql 停用而失效（两份 init 已降级为桩，见
-- deploy/E2E_FINDINGS_v1.0.md §1）；权威 20260920_0001_init.sql 无 outbox 表。
-- 本迁移按 project_db.outbox_event **同形**补建，统一两库 outbox 形状，
-- 供第二 Debezium connector（debezium-outbox-task-connector.json）捕获。
--
-- 形状要点（与 project_db 逐项一致）：
--   id BIGSERIAL 主键（Debezium 表键）+ event_id UUID（EventRouter event.id）
--   aggregate_id TEXT（EventRouter event.key）
--   schema_version INT（header 透传）
-- 事件写侧（task 域事件同事务写入）属后续接线，本迁移只建表。

CREATE TABLE IF NOT EXISTS outbox_event (
    id              BIGSERIAL PRIMARY KEY,
    event_id        UUID NOT NULL DEFAULT gen_random_uuid(),
    aggregate_type  TEXT NOT NULL,
    aggregate_id    TEXT NOT NULL,
    event_type      TEXT NOT NULL,
    payload         JSONB NOT NULL,
    schema_version  INT NOT NULL DEFAULT 1,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_task_db_outbox_created_at
    ON outbox_event (created_at);