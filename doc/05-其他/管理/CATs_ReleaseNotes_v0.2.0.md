# CATs v0.2.0 Release Notes（Sprint 5 完成版）

> 日期: 2026-12-20 · 主线: dev → main · 前版: v0.1.0
> 范围: Sprint 5 WBS 8 条（CATs-PMO-023）；实施批 PR #32（sync/sprint5-impl → dev）。

## 1. 本版本交付

### 1.1 代码

| 项 | 内容 | 实证 |
|---|---|---|
| T-41 gameloc Phase 2a | `game-localization-service` 5 端点（extract/inject/units/snapshot/diff）+ project_db 持久化（`game_locale_units`，迁移 20261219_0001）；RBAC inline enforce 前置（Resource::Project：GET→Read / POST→Update）；lazy pool + DATABASE_URL fail-fast；端口 8098 | contract 18/0、routes 10/0、**real-PG e2e 3/3（CI）**：extract 持久化+快照流、diff added/orphaned、inject 字节级往返 |
| T-42 task_db CDC | 标准 `outbox_event` 迁移（20261220_0001，与 project_db 逐项同形）+ Debezium 第二 connector（独立 publication/slot，EventRouter → `cats.outbox.task`）+ 集成文档 §8 | 迁移/JSON 校验过；注册脚本已参数化 CONNECTOR_FILE；运行时注册归 T-47 |
| T-43 容器 healthcheck | `cats-common::healthcheck`（std-only TcpStream GET /healthz，3s 超时）+ 12 服务 main 首行 `--healthcheck` 旗标 + compose 12 healthcheck（CMD exec 形，distroless 无 shell 兼容） | cats-common 单测 4/4；12 binary cargo check 全绿；lint-compose 规则 19（12/12）rc=0 |

### 1.2 文档 / 治理

- T-44 错误码权威 **27 条**对齐（模块/接口/MVP 3 文档 9 处「28→27」）；lint-error-codes 27==27 漂移 0。
- T-45 权限矩阵 A-9 回填；T-46 WBS4 §2.2 22 行实证回填 + DDD 收口附记（append-only，原文零改动）。
- T-48 Sprint 5 复盘（CATs-PMO-024）：CI 三轮修复实录 + 5 条教训登记。
- ignored 基线 **61 条**（+3 gameloc real-PG e2e），官方工具重生成 + reason 登记，lint-ignored-count PASS。

## 2. 门禁状态

- WBS：**7/8 收口**；T-47（T-22 运行时部署 + 注册冒烟）按判据第三次顺延（需 k3s/Kafka，manifest 就绪）。
- 本地：fmt / 各 crate 测试 / 12 binary check / lint-compose（19 规则）/ lint-selfcheck（18 条）/ lint-ignored-count（61/61）/ lint-error-codes（27/27）全绿。
- CI（PR #32，head 3f32608）：fmt / clippy×3 平台 / deny / helm / build×3 平台 / test×3 平台 / **e2e real-PG（9 库，含 gameloc project_db）** / docker matrix×19 全绿。

## 3. 已知限制 / 顺延

1. **T-22 / T-47 Kafka 实际部署 + outbox→topic e2e**：manifest/connector/注册脚本就绪，需 k3s 集群 + Kafka。
2. **T-43 容器 healthy 运行时实证**：需 Docker/k3s；静态门禁（规则 19）已全过。
3. **gameloc Phase 2b**：部署接线（compose/k8s/envoy 第 13 服务 + Dockerfile.runtime 第 13 binary）、翻译任务联动（§10.3）、orphan 宽限期清理 job、task-service 写侧 outbox 接线。
4. **Godot PO diff 语义**：unit_id=msgid_hash（设计书 §3，gettext 语义）——源文本编辑=added+orphaned，changed 分支由 Unity/Unreal 稳定 ID 引擎承载（e2e 已覆盖）。
5. T-40 清理提案 17 项待 Ulysses 逐项确认；A-10/A-11/A-15 待 Sponsor 决策。

## 4. 升级说明

- task_db：新增 `outbox_event` 表（ additive，无存量影响）；旧 `task_events_outbox` 停用不迁移。
- gameloc：`DATABASE_URL` 必配（指 project_db），缺失 fail-fast；新服务端口 **8098**。
- 12 服务二进制新增 `--healthcheck` 旗标（纯 std 探针，不连 DB）；compose healthcheck 已接线。