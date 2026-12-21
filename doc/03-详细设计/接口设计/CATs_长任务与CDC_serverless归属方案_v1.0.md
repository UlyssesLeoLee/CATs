# CATs 长任务与 CDC 的 serverless 归属方案 v1.0（提案）

> **文档编号**：待评审分配（提案阶段，暂不占 CATs-DD 序号）
> **关联**：CATs-DD-049 批处理详细设计、CATs_Debezium_outbox集成_v1.0（T-22）、CATs-OPS-002 §5
> **日期**：2026-12-21
> **作者**：Hermes 代签 per DEC-008（SRE 平台 / 后端域）
> **状态**：提案 —— 选项与风险已列，**归属决策待 Ulysses 拍板**

---

## 1. 背景

v0.3.0 已把**读写 API** serverless 化（Vercel 原生 Rust runtime + Neon pooled），
生产端到端实测通过。但三类负载**无法**随函数模型走，归属未定：

| 负载 | 现状 | 为什么不能直接上 Vercel |
|------|------|------------------------|
| worker-service 长任务 | 每 30s 轮询 `tasks`（`FOR UPDATE SKIP LOCKED`），委托 translation-core | 函数无常驻进程；Hobby cron 每天至多 1 次，Pro 每分钟 1 次，都达不到 30s 节拍 |
| translation-core gRPC :50051 | 常驻 gRPC server | Vercel 函数只接 HTTP，gRPC 长连接不适用 |
| Kafka + Debezium CDC | k3s manifest 静态交付（T-22）；compose 有 Kafka 无 Connect | broker/Connect 需常驻进程与磁盘；函数无法托管 |

代码事实（2026-12-21 核实）：

- worker 的调度是 **DB 轮询**，不依赖 Kafka（`crates/worker-service/src/scheduler.rs`）。
- Kafka 消费端是 audit-service（`cats.audit.v1`）与 notification-service
  （`cats.notifications.v1`）；本地 compose 两 topic 已建。
- task-service crate **outbox 写侧未接线**（src 零 outbox 引用；表已由
  `20261220_0001_outbox_event.sql` 建好，形状与 project_db 权威一致）。
- serverless `POST /v1/tasks` **已同事务写 outbox**：Neon task_db.outbox_event
  实测 1 行（生产冒烟产物）。即写侧在 serverless 路径已通，crate 路径缺。

## 2. 硬约束（外部平台事实，均已查证）

### 2.1 Vercel 函数与 cron

| 计划 | 函数最长 | cron 最小间隔 |
|------|---------|--------------|
| Hobby | 300s | 每天 1 次（调度小时内任意时刻） |
| Pro | 800s（beta 1800s） | 每分钟 1 次 |

来源：vercel.com/docs/functions/configuring-functions/duration、
vercel.com/docs/schedules/cron-jobs/usage-and-pricing（2026-12-21 抓取）。
结论：**30s 节拍的轮询/长任务在 Vercel 上无解**（即便 Pro 每分钟 cron 也只够
分钟级批处理，且单批 ≤800s）。

### 2.2 Neon 逻辑复制（Debezium 的前提）

来源：neon.com/docs/guides/logical-replication-neon（2026-11-09 更新）。

- 支持：Console/CLI/API 一键启用（`enable_logical_replication`），
  `wal_level` replica→logical，插件 pgoutput / wal2json。
- **不可逆**：启用后不能改回；启用会重启所有 compute（断连）。
- **scale-to-zero 失效**：只要有逻辑复制订阅者在线，compute 永不休眠
  → 0.25 CU 按小时持续计费，**吃掉 serverless PG 的成本优势**。
- **非活跃复制槽约 40h 自动删除**：订阅者停机超 ~40h 丢槽，需重建快照。

### 2.3 小结

长任务与 CDC 的「常驻」属性是物理约束，不是改造技巧能消除的。
问题只剩：**常驻部分放哪里、用多重**。

## 3. 选项

### 选项 A（推荐）：混合 —— API serverless + 轻量常驻 + outbox 轮询替代 Debezium

- 读写 API：维持 Vercel + Neon（现状不动）。
- worker + translation-core：打包为**一个常驻进程组**（现成 compose/k3s
  镜像），宿主三选一（§5 决策点）：既有 k3s、廉价 VPS/Fly.io/Railway、
  或用户本机 docker（仅开发）。
- CDC：**MVP 用 outbox 轮询中继**替代 Debezium——worker（或独立 relay）
  每 N 秒扫 `outbox_event WHERE processed_at IS NULL`，投 Kafka
  `cats.outbox.*`（或直接投 audit/notification 直发 topic），标记 processed。
  语义与 Debezium at-least-once 等价（消费端本就需幂等），**不需要
  wal_level=logical、不需要 Connect、不破坏 Neon scale-to-zero**。
- Debezium 保留为**可选升级**：真需要行级 CDC（非 outbox 表）时再启用，
  届时接受 compute 常开成本。

| 维度 | 评估 |
|------|------|
| 成本 | 常驻宿主最小规格即可（worker 轮询是轻负载）；Neon 保持 scale-to-zero |
| 复杂度 | 低：outbox 表/形状已就绪，relay 是 ~100 行 Rust；不引入 Connect |
| 风险 | 轮询延迟 = 轮询间隔（秒级，业务可接受）；relay 与 worker 同宿主单点（k3s 可多副本 SKIP LOCKED） |
| 与既有设计冲突 | 无：T-22 的 EventRouter/topic 族原样复用，只是生产者从 Connect 换成 relay |

### 选项 B：全托管消息队列 + Neon 逻辑复制 + Debezium Cloud

- Upstash QStash/Kafka 兼容服务做队列，Debezium Cloud/自建 Connect 订阅 Neon。
- 成本：Neon compute 常开（§2.2）+ 托管队列月费 + Connect 宿主；
  40h 槽清理需监控告警。
- 复杂度：高（SASL、槽监控、快照重建 SOP）。
- 适用：真·行级 CDC 需求出现后。现在没有。

### 选项 C：全部回退常驻 k3s（放弃 API serverless）

- 与用户定策「其他改造成适合 serverless 的模式」相悖；
  丢掉已验证的 Vercel 链路。仅当 Vercel/Neon 出现不可接受的平台问题时考虑。

## 4. 推荐实施顺序（选项 A）

1. **P1 写侧接线（T-42 收尾）**：task-service crate 的 POST/PATCH 事务内
   写 `outbox_event`（对齐 serverless 已验证的形状与事件信封）。
   判据：real-PG e2e 断言 outbox 行与业务行同事务可见。
2. **P2 outbox relay**：worker-service 内新增轮询循环（或独立 bin），
   `SELECT … WHERE processed_at IS NULL FOR UPDATE SKIP LOCKED LIMIT n`
   → 投 Kafka → `UPDATE processed_at`。判据：本地 compose 端到端
   （INSERT outbox → Kafka topic 收到 → audit/notification 消费）。
   **这一步同时给 T-47 提供不依赖 k3s 的运行时实证路径**。
3. **P3 常驻宿主落地**：按 §5 决策选宿主，部署 worker+translation-core
   (+relay)；k3s 路径则 T-47 原案（Debezium e2e）改为 relay e2e。
4. **P4（可选）**：行级 CDC 需求出现 → 评估选项 B，接受常开成本。

## 5. 待 Ulysses 决策

| # | 决策点 | 推荐 | 备选 |
|---|--------|------|------|
| D1 | 常驻宿主 | 既有 k3s（manifest 已备） | 廉价 VPS / Fly.io；本机 docker 仅开发 |
| D2 | CDC 生产者 | outbox 轮询 relay（MVP） | Debezium（接受 Neon 常开） |
| D3 | translation-core 暴露方式 | 维持 gRPC，仅常驻网内调用 | 加 HTTP 门面供 serverless 直调（不推荐，翻译是长任务） |

## 6. 诚实登记

- T-22 静态交付 ✅；T-47 k3s 运行时 e2e 仍待集群（本方案 P2 提供替代实证）。
- Neon 逻辑复制「不可逆 + 常开」是平台硬约束，任何 Debezium 方案都必须接受。
- 本文档为提案：P1/P2 代码未动，待 §5 拍板后按 implement 流程实施。

---

## 7. 实施记录（2026-12-21，用户授权「按照推荐即可」代拍板 D1–D3 = 推荐 A）

> 本节取代 §6 中「P1/P2 代码未动，待拍板」的状态描述。归属决策经用户概括授权
> （「按照推荐即可」）按推荐 A 定案；正式追认仍留审批栏。

- **P1 已实施**（`feat/outbox-relay`）：`crates/task-service/src/db.rs` 的 `create` /
  `update_status` 改为事务包裹，同事务写 `outbox_event`（`task.created` /
  `task.status_changed`，信封与 `apps/cats-serverless` 已生产验证写法逐字段对齐；
  状态未变/终态拒绝不发事件）。新增信封单元测试 2 条。
- **P2 已实施**（同分支）：`crates/worker-service/src/outbox_relay.rs` 轮询 relay——
  传输选 **Kafka REST Proxy v3 records API HTTP produce**（与 audit/notification
  consumer 同 REST 集成模式，不引 rdkafka，规避 cmake/librdkafka 负担；初版用 v2
  JSON embed，本地真 broker e2e 实测 422 "Unrecognized field: headers"——v2 不支持
  headers，遂切 v3，单条 produce + cluster 发现 + headers base64）；`KAFKA_REST_URL`
  未设降级 30s no-op（同消费端约定）；wire 形状与 EventRouter 逐字段对齐
  （topic `cats.outbox.<aggregate_type>`、key=aggregate_id、value=payload 展开、
  headers=event_id/event_type/schema_version），下游消费者无感切换生产者。
  认领语义：事务内 `FOR UPDATE SKIP LOCKED` → produce → 标记 `processed_at` →
  commit；produce 失败回滚重试，崩溃重投靠消费端 event_id 幂等（at-least-once）。
- **迁移**：`crates/task-service/migrations/20261221_0002_outbox_processed_at.sql`
  追加可空 `processed_at` 列 + 未投递部分索引（additive，Debezium EventRouter 不读
  此列，两路径可共存；不用 id 游标——BIGSERIAL 分配序 ≠ 提交序会漏行）。
  已应用本地 task_db 与 Neon task_db。
- **验证**：`cargo test -p task-service -p worker-service`（rustc 1.98.0，与 CI 同版）
  **85 passed / 0 failed / 6 ignored / 0 warnings**（含 relay 路由/wire 形状单测 3 条；
  v3 修正后 worker-service 27 = 24 + 3 复跑全绿）。运行时 e2e 已通过：Linux 容器内
  真 worker 二进制 → REST Proxy v3 → Kafka topic `cats.outbox.task` →
  console-consumer 断言 headers（event_id/event_type/schema_version）+
  key=aggregate_id + value=payload 展开 + `processed_at` 标记，逐字段与 EventRouter
  对齐（2026-12-21 本地 compose 栈实测）。
- **D3 登记**：translation-core gRPC 常驻边界维持 §3 结论，本分支不动。

## 审批栏

| 角色 | 审批 | 日期 |
|------|------|------|
| Ulysses（归属决策） | ☐ | — |
| 架构师 | ☐ | — |
| SRE | ☐ | — |

## 修订履历

| 版本 | 日期 | 修订人 | 内容 |
|------|------|--------|------|
| v1.0 | 2026-12-21 | Hermes 代签 per DEC-008 | 首版提案：约束查证 + 三选项 + 推荐 A + 分阶段计划 |
| v1.0 | 2026-12-21 | Hermes 代签 per DEC-008 | §7 实施记录：用户授权按推荐定案，P1/P2 落地（outbox 写侧 + REST Proxy relay），85 测试绿 |
| v1.0 | 2026-12-21 | Hermes 代签 per DEC-008 | §7 修正：relay 传输 v2→v3（真 broker e2e 实测 v2 不支持 headers）；e2e 全链路通过 |