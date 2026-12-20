# CATs Debezium Outbox 集成设计 v1.0

**版本**: v1.0（T-22 静态交付）
**日期**: 2026-12-19
**作者**: Hermes 代签 per DEC-008（SRE 平台 / 后端域）
**判据**: Kafka K3s StatefulSet + Debezium outbox→Kafka e2e
**状态**: **静态交付**——运行时 e2e 需 k3s 集群，本机/CI 无集群；Sponsor 指令「推进到所有设计实施完毕后 release」全量实施，运行时实证待集群就绪（见 §6 诚实缺口登记）。

---

## §1 架构（文字图）

```
┌─────────────────────────── k3s namespace: cats-data ───────────────────────────┐
│                                                                                │
│  project-service ──(同一本地事务)──▶ PostgreSQL (CNPG cluster: cats-postgres)   │
│                                      └─ project_db.outbox_event                │
│                                         (id BIGSERIAL, event_id UUID,          │
│                                          aggregate_type, aggregate_id,         │
│                                          event_type, payload JSONB,            │
│                                          schema_version, created_at)           │
│                                              │                                 │
│                                              │ 逻辑复制 (pgoutput,             │
│                                              │  slot: cats_outbox_slot,        │
│                                              │  publication: filtered)         │
│                                              ▼                                 │
│  cats-debezium-connect (Deployment, quay.io/debezium/connect:2.7, REST :8083)  │
│    └─ connector: cats-outbox-connector                                         │
│       └─ SMT: io.debezium.transforms.outbox.EventRouter                        │
│          (event_id→消息id, aggregate_id→key, payload→value,                    │
│           aggregate_type→路由字段)                                              │
│                                              │                                 │
│                                              ▼                                 │
│  Kafka (MVP: cats-kafka-mvp StatefulSet 单 broker KRaft, PLAINTEXT :9092;      │
│         Sprint 2: cats-kafka StatefulSet 3 broker + SASL/SCRAM-SHA-512)        │
│    └─ topic: cats.outbox.<aggregate_type>  (如 cats.outbox.project)            │
│                                              │                                 │
│                                              ▼                                 │
│  下游消费者 (worker-service / notification-service / audit-service …)          │
└────────────────────────────────────────────────────────────────────────────────┘
```

**Outbox 模式语义**（per 微服务架构设计书 v1.0 §7.2）：业务写与事件写在**同一本地事务**落库，Debezium 经 WAL 逻辑复制异步投递到 Kafka——至少一次（at-least-once），消费端按 `event_id` 幂等去重。相比"业务代码直发 Kafka"，消除了"库写成功但消息丢失"的双写缺口。

## §2 现状盘点（实测仓库，2026-12-19）

### §2.1 Kafka 部署（已存在，本次不改）

| 文件 | 形态 |
|---|---|
| `deploy/k3s/cats-kafka-statefulset.yaml` | 3 broker KRaft + SASL/SCRAM-SHA-512（Sprint 2 阶段二），headless svc `cats-kafka` / `cats-kafka-headless`，namespace `cats-data` |
| `deploy/k3s/kafka/cats-kafka-mvp.yaml` | 单 broker KRaft PLAINTEXT（MVP），svc `cats-kafka-mvp`（headless）+ `cats-kafka-mvp-bootstrap`（ClusterIP），namespace `cats-data` |

本次 Debezium Bootstrap 指向 **MVP** service `cats-kafka-mvp-bootstrap.cats-data.svc.cluster.local:9092`（PLAINTEXT，无需 SASL 配置）。

### §2.2 outbox 表（已存在于 migrations，无需新建）

`git grep outbox crates/` 实测结果：

| 库 | 表 | 形状 | 来源 migration |
|---|---|---|---|
| project_db | `outbox_event` | id BIGSERIAL PK / event_id UUID / aggregate_type / aggregate_id / event_type / payload JSONB / schema_version / created_at | `crates/project-service/migrations/20260919_0001_init.sql` |
| user_db | `outbox_event` | 同上标准形状 | `crates/user-service/migrations/20260919_0002_align_v2.sql` |
| file_db | `outbox_event` | 同上标准形状 | `crates/file-service/migrations/20260919_0001_init.sql` |
| task_db | `task_events_outbox` | **两种定义并存**：`0001_init_task_db.sql`（UUID id / task_id / event_type / payload / created_at / processed_at，先执行生效）与 `20260919_0001_init.sql`（标准形状，因 IF NOT EXISTS 被跳过） | `crates/task-service/migrations/` |

**本次 connector 只接 project_db.outbox_event**（标准形状，EventRouter 直接可用）。user_db / file_db 同形状可复制 connector 配置改 `database.dbname` / `slot.name` / `publication.name` 扩展；task_db 的 `task_events_outbox` 实际生效形状非标准（无 aggregate_type/event_id），接入前需先统一 schema——登记为缺口（§6），本次不动 crates/。

## §3 部署步骤

前置：k3s 集群就绪 + Strimzi operator（topics CRD 用）+ CNPG operator（Postgres 用），`cats-data` namespace 已建。

```bash
# 1. Kafka MVP broker（已存在则跳过）
kubectl apply -f deploy/k3s/kafka/cats-kafka-mvp.yaml
kubectl -n cats-data rollout status statefulset/cats-kafka-mvp

# 2. PostgreSQL（CNPG cluster cats-postgres，已存在则跳过）
kubectl apply -f deploy/k3s/postgres/cloudnative-pg-cluster.yaml
#    CDC 前置: wal_level=logical（CNPG 默认 replica 即满足逻辑复制）、
#    CDC 用户需 REPLICATION 属性 + project_db.outbox_event 的 SELECT。
#    可复用 cats-app 用户，或建专用角色:
#      CREATE ROLE debezium WITH LOGIN REPLICATION PASSWORD '<secret>';
#      GRANT SELECT ON public.outbox_event TO debezium;  -- 在 project_db 内
#      GRANT CREATE ON DATABASE project_db TO debezium;  -- publication.autocreate.mode=filtered 需要

# 3. DB 凭据 Secret（不写进任何 YAML/仓库）
kubectl -n cats-data create secret generic cats-debezium-db-credentials \
  --from-literal=username=debezium --from-literal=password='<真实密码>'

# 4. Connect worker + Service + ConfigMap
kubectl apply -f deploy/k3s/kafka/cats-debezium-connect.yaml
kubectl -n cats-data rollout status deployment/cats-debezium-connect

# 5. 预建目标 topic（broker auto.create.topics.enable=false，必须显式建）
kubectl -n cats-data exec cats-kafka-mvp-0 -- /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server localhost:9092 --create --topic cats.outbox.project \
  --partitions 1 --replication-factor 1
#    按 aggregate_type 实际取值逐个建；或加 KafkaTopic CRD 进 cats-kafka-topics-mvp.yaml（本次不改现有 yaml）

# 6. 注册 connector（幂等）
kubectl -n cats-data port-forward svc/cats-debezium-connect 8083:8083 &
bash deploy/scripts/register-debezium-connector.sh
```

Connect 内部 topic（`cats-debezium-connect-configs/offsets/status`）由 Connect worker 启动时经 AdminClient 显式创建（副本因子 1，MVP 单 broker），不依赖 auto-create。

## §4 交付物清单

| 文件 | 内容 |
|---|---|
| `deploy/k3s/kafka/cats-debezium-connect.yaml` | ConfigMap（connector 配置副本）+ Deployment（debezium/connect:2.7）+ Service（8083） |
| `deploy/k3s/kafka/debezium-outbox-connector.json` | Postgres outbox connector 配置（EventRouter SMT，pgoutput，snapshot.mode=no_data） |
| `deploy/scripts/register-debezium-connector.sh` | 幂等注册：不存在→POST，已存在→PUT config；等 RUNNING，FAILED 带状态退出 |
| 本文档 | 架构 / 部署 / e2e 验证 / 缺口登记 |

关键配置决策：
- `snapshot.mode=no_data`：只取 schema 不快照存量行（outbox 只关心增量事件）。
- `publication.autocreate.mode=filtered`：publication 只含 `table.include.list` 的表，避免把整库 WAL 拉给 connector。
- `tombstones.on.delete=false`：outbox 行被清理时不发 null 墓碑消息。
- DB 凭据经 Secret → env → `${env:...}` config provider 解析，YAML/JSON 零真实凭据。
- EventRouter：`aggregate_id`→消息 key（同聚合有序），`payload`→value（JSON 展开），`event_type`/`schema_version`→header，路由 `cats.outbox.<aggregate_type>`。

## §5 e2e 验证步骤（插 outbox 行 → 观察 Kafka topic）

**需 k3s 集群 + §3 全部就绪后执行**（本次静态交付未运行，见 §6）：

```bash
# 1. 起消费者（另开终端，保持运行）
kubectl -n cats-data exec -it cats-kafka-mvp-0 -- /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server localhost:9092 --topic cats.outbox.project \
  --from-beginning --property print.key=true --property print.headers=true

# 2. 向 project_db.outbox_event 插一行（模拟业务事务的事件写）
kubectl -n cats-data exec -it cats-postgres-1 -- psql -U postgres -d project_db -c "
INSERT INTO outbox_event (aggregate_type, aggregate_id, event_type, payload)
VALUES ('project', 'e2e-proj-001', 'project.created.v1',
        '{\"project_id\":\"e2e-proj-001\",\"name\":\"debezium-e2e\"}'::jsonb);"

# 3. 期望: 消费者在秒级内输出一条消息——
#    key = e2e-proj-001，header event_type=project.created.v1，
#    value = {"project_id":"e2e-proj-001","name":"debezium-e2e"}
#    （EventRouter 展开后的 payload，而非整行 envelope）

# 4. 幂等/状态检查
curl -s http://localhost:8083/connectors/cats-outbox-connector/status   # RUNNING
# 重复执行 register-debezium-connector.sh → 走 PUT 分支，不重复创建、offset 不丢

# 5. 清理验证（可选）：删除该行不应产生墓碑消息（tombstones.on.delete=false）
```

通过判据：插入后 ≤10s 消费者收到 key/payload 正确的消息；connector 状态 RUNNING；注册脚本重复执行结果一致。

## §6 诚实缺口登记

1. **运行时 e2e 未执行**：本机无 k3s 集群、无 docker daemon，CI（ci-rust-test）亦无集群。本次为**静态交付**（YAML 语法自检通过 + 脚本 bash -n 通过 + 配置对照现有 service/migration 核实）。Sponsor 指令全量实施，运行时实证待集群就绪后按 §5 执行并回填结果。
2. **task_db.task_events_outbox schema 分裂**：两份 migration 定义不同形状，实际生效的是非标准形状（UUID id / processed_at），EventRouter 不可直接用。需后端域统一 schema 后再接第二个 connector（本次不动 crates/）。
3. **Sprint 2 SASL 切换**：3 broker StatefulSet 启用 SCRAM-SHA-512 后，Connect 需补 `security.protocol=SASL_PLAINTEXT` / `sasl.mechanism=SCRAM-SHA-512` / JAAS 配置（producer/consumer/admin 三套），Bootstrap 改指 `cats-kafka` headless；本次 MVP 配置不含 SASL。
4. **目标 topic 与现有 10 topic 的关系**：`cats.outbox.*` 是新增 CDC topic 族，与接口设计书 v2.0 §5 的 `task.*.v1` / `cats.audit.v1` 等直发 topic 并存；消费端迁移/桥接策略属后续设计，本次不声称替代直发链路。
5. **outbox 写入方未接线**：project-service 当前代码是否已在业务事务内写 outbox_event 未在本次核实范围内（T-22 边界为 CDC 链路静态交付）；若写入方缺位，§5 的手工 INSERT 仍可验证 CDC 链路本身。
6. **CNPG 主服务名假设**：`cats-postgres-rw` 为 CloudNativePG 对 cluster `cats-postgres` 的标准 RW service 命名；集群就绪后以 `kubectl -n cats-data get svc` 实测为准。

## §7 签批

| 角色 | 姓名 | 签字日 | 结论 |
|---|---|---|---|
| SRE 平台 Lead | Hermes 代签 per DEC-008 | 2026-12-19 | ✅ 静态交付（Connect 清单 + connector 配置 + 幂等注册脚本 + 本文档）；运行时 e2e 待集群就绪 |
| 后端域 Lead | Hermes 代签 per DEC-008 | 2026-12-19 | ✅ outbox 表盘点属实；task_events_outbox schema 分裂已登记 |

> 代签依据: Sponsor 指令「推进到所有设计实施完毕后 release」+ 守门 #14 v3 永久代签。真人到位后追溯签字覆盖。

---

## §8 task_db 扩展（Sprint 5 T-42，2026-12-20，append-only）

> 本节由 Sprint 5 T-42 追加，收口 §6 登记的「task_events_outbox schema 分裂」。原文零改动。

### §8.1 统一后的形状

- **task_db 补标准 outbox_event**：`crates/task-service/migrations/20261220_0001_outbox_event.sql`，与 project_db 权威形状（`20260919_0001_init.sql`）逐项同形：BIGSERIAL id + event_id UUID + aggregate_type/aggregate_id TEXT + event_type + payload JSONB + schema_version INT + created_at。
- **旧 task_events_outbox（UUID id 版）维持停用**：随两份桩 init 失效，不复活、不做数据迁移（MVP 期无生产数据）。
- **第二 connector**：`deploy/k3s/kafka/debezium-outbox-task-connector.json`（name `cats-outbox-task-connector`，dbname `task_db`，独立 slot `cats_outbox_task_slot` / publication `cats_outbox_task_publication`）。EventRouter 路由规则与 project_db 一致：`cats.outbox.<aggregate_type>`，两库 aggregate_type 取值不重叠即无 topic 冲突。

### §8.2 注册（脚本已参数化，无需改脚本）

```bash
kubectl -n cats-data port-forward svc/cats-debezium-connect 8083:8083 &
# project_db（原有）
bash deploy/scripts/register-debezium-connector.sh
# task_db（新增）
CONNECTOR_FILE=deploy/k3s/kafka/debezium-outbox-task-connector.json \
  bash deploy/scripts/register-debezium-connector.sh
```

CDC 前置同 §3：debezium 角色需 REPLICATION + task_db.outbox_event SELECT + task_db CREATE（filtered publication）。预建 topic 同 §3 步骤 5（auto-create=false）。

### §8.3 仍开放（诚实登记）

- **事件写侧未接线**：task-service 业务事务尚未同事务写 outbox_event（src 零 outbox 引用，2026-12-20 实测）；写侧接线与 gameloc Phase 2 同属后续开发项。
- **运行时 e2e 仍待集群**（T-47，第三次顺延）：本机/CI 无 k3s/Kafka；manifest + 双 connector + 脚本就绪，集群到位即可跑 §5 流程（task_db 版把 INSERT 目标换为 task_db.outbox_event、topic 换为 cats.outbox.task）。

| 版本 | 日期 | 修订者 | 内容 |
|------|------|--------|------|
| v1.0+1 | 2026-12-20 | 后端域 Lead（Hermes 代签 per DEC-008） | Sprint 5 T-42：§8 task_db 标准 outbox + 第二 connector；§6 schema 分裂缺口收口（代码部分） |
