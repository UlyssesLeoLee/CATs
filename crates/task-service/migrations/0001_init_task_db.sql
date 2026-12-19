-- CATs task_db schema (per 数据库设计书 v2.0 §6.6 + 接口设计 v2.0 §6.4)
-- 引用: doc/02-基础设计/架构设计/CATs_微服务架构设计书_v1.0.md §5.1
-- 引用: doc/03-详细设计/数据库设计/CATs_数据库设计书_v2.0.md §6.6
-- 引用: doc/03-详细设计/接口设计/CATs_接口设计书_v2.0.md §6.4
--
-- ---------------------------------------------------------------------
-- 已停用 (per 2026-12-20 Sprint4 T-28 真实 PG 验证，PR #27 e2e 实证)
--
-- 本文件描述的是"翻译任务队列"模型 (org_id / title / media_type /
-- assigned_to / qa_violations)，与 task-service 实际代码不符：
-- src/db.rs / handlers.rs / models.rs 读写的是"通用任务"模型
-- (task_type / input_payload / output_payload / progress / error_message)。
--
-- 三份 init 都以 IF NOT EXISTS 建同名 tasks 表，而本文件文件名排序
-- 最前、最先执行，于是它抢先建成旧模型表，后两份 init 的 CREATE TABLE
-- 被静默跳过。生产 POST /v1/tasks 写 task_type / input_payload 列时
-- 直接 500（CI e2e 实证：4 条用例 left: 500, right: 201）。
--
-- 处理：以 src/db.rs 实际使用的列为权威，即 20260920_0001_init.sql
-- （与 notification-service / file-service 2026-10-03 的停用先例同策）。
-- 本文件因此不再建表；org_id 多租户 / QA 阻断语义如需保留，应另起
-- 新 migration 增列，不要复活旧模型。task_events_outbox 亦停用
-- （当前 outbox 正主是 project_db.outbox_event，见 T-22 集成设计书）。
-- ---------------------------------------------------------------------

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 故意留空：权威 schema 见 20260920_0001_init.sql
