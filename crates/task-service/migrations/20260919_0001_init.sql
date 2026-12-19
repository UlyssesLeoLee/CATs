-- =====================================================================
-- CATs task_db schema  (per 数据库设计书 v2.0 §4.4)
-- 引用:
--   doc/03-详细设计/数据库设计/CATs_数据库设计书_v2.0.md §4.4
--   doc/03-详细设计/数据库设计/CATs_数据库设计书_v2.0.md §5.1
-- 引擎: PostgreSQL 18.6 (per 技术基线 v1.0 §1)
-- =====================================================================
--
-- ---------------------------------------------------------------------
-- 已停用 (per 2026-12-20 Sprint4 T-28 真实 PG 验证，PR #27 e2e 实证)
--
-- 本文件描述的是"媒体处理任务"模型 (org_id / media_type / source_file_id /
-- task_media_items / media_assets / asr_transcripts / subtitle_segments)，
-- 与 task-service 实际代码不符：src/db.rs / handlers.rs / models.rs 读写的是
-- "通用任务"模型 (task_type / input_payload / output_payload / progress)。
-- 媒体派生表 (task_media_items / media_assets / asr_transcripts /
-- subtitle_segments / task_events_outbox) 在当前 src 中零引用。
--
-- 三份 init 都以 IF NOT EXISTS 建同名 tasks 表；本文件与 0001 排序先于
-- 权威 20260920_0001_init.sql，抢先建表后权威 CREATE TABLE 被静默跳过，
-- 生产 POST /v1/tasks 直接 500（CI e2e 实证）。
--
-- 处理：以 src/db.rs 实际使用的列为权威，即 20260920_0001_init.sql
-- （与 notification-service / file-service 2026-10-03 的停用先例同策）。
-- 媒体处理子阶段如立项，应另起新 migration，不要复活旧模型。
-- ---------------------------------------------------------------------

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 故意留空：权威 schema 见 20260920_0001_init.sql
