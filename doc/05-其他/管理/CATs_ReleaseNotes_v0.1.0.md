# CATs v0.1.0 Release Notes（Sprint 4 完成版）

> 日期: 2026-12-20 · 首个正式 release · 主线: dev → main
> 范围: Sprint 4 WBS 22 条（CATs-PMO-019）全部实施完毕；合流 5 条真实领先分支（PR #26）+ 实施批（PR #27）。

## 1. 本版本交付

### 1.1 代码

| 项 | 内容 | 实证 |
|---|---|---|
| T-14 权限矩阵 A 案 | ADR-011；RBAC +User×User×{Create,Update}；`check_user_row_access` 行级归属（越权→403）接入 GET/PUT /v1/users/{id} | cats-rbac 21/0、user-service 19/0 |
| T-38 游戏本地化域骨架 | `game-localization-service`：Godot po/csv + Unity + Unreal 三适配器、content_hash/增量快照契约、`game_locale_units` 迁移；端口 8098；零新增依赖 | 18/0，零警告 |
| T-26 translation-core /healthz | healthz 移入 lib + 请求级用例 | 1/0，零新增 ignored |
| T-27 task-service 路由覆盖 | tests/t27_routes.rs 6 条请求级用例（401/400/Guest 语义），本地可跑 | 6/0 |
| T-28 real-PG e2e 扩容 | audit +2 / task +5 ignored 用例接进 CI e2e job；**修复 task_db 三份 init 冲突根因**（旧 schema 抢先建表→POST 500，按 2026-10-03 先例停用旧 init） | **CI e2e 三轮全绿**（run 50536775493 / 50537895084 / 50539257967，8 库） |
| T-29/T-30 lint 自检 | 规则 5 覆盖全部 envoy 配置（含 k3s ConfigMap）；raw-string 扫描器修复；sabotage 锚点同步 | lint-compose exit 0 + selfcheck 19 规则全绿 |
| T-36 design tokens | packages/tokens 三件套（30 令牌，sync-tokens.mjs 确定性生成）+ 五方逐值 parity 门禁 | exit 0 + 故障注入实证 |
| T-22 Debezium outbox CDC | Connect StatefulSet 清单 + outbox connector（Event Router → cats.domain.events）+ 注册脚本 + 集成设计书 | YAML/JSON 校验过；**部署顺延 Sprint 5**（判据允许，需 k3s 集群） |
| T-23 EXPLAIN 实证 | explain-hot-queries.sql（6 查询 7 计划，含 Q6 game_locale_units 双索引）+ CI 归档步骤 + artifact | **run 50539257967 全净**：Q2 0.051ms / Q3 分区裁剪 2.434ms / Q4 HNSW 3.710ms；plan 落盘 explain-archive-v1.2/ + 报告 v1.2 |

### 1.2 文档 / 治理

- T-20 DDD Review（PMO-022）：6 角色 × 261 commit，代签如实登记。
- T-21 错误码表 v1.1 正本；T-24 PMO-020；T-31/T-33 合流与 CI 收口。
- T-32 BACKEND_STATUS §4.1t-3 v0.5 订正节；T-34 cats-mock 回归报告（206/0）。
- T-35 判据订正（client CI 绿；Tauri 壳未立项 N/A）；T-17 readinessProbe 静态收口。
- T-37 UI 设计书 v1.4（OI-1 关闭）；T-40 复盘 + 17 项清理提案（**零删除**，待 Ulysses 逐项确认）。
- ignored 基线 58 条登记 + Mavis 代签（DEC-008），lint-ignored-count PASS。

## 2. 门禁状态

- WBS：**21/22 收口**；T-22 实施完成、部署按判据顺延 Sprint 5（唯一顺延项）。
- 本地：fmt / clippy（-D warnings）/ 各 crate 测试 / lint-compose / lint-selfcheck / lint-ignored-count（58/58）/ check-token-parity 全绿。
- CI（PR #27）：YAML / client / fmt / clippy / helm / proto / test×3 平台 / e2e real-PG（8 库，三轮绿）/ EXPLAIN 归档 / docker matrix / build×3 平台。

## 3. 已知限制 / 顺延

1. **T-22 Kafka 实际部署**：manifest 就绪，需 k3s 集群 + Kafka；按 WBS 判据顺延 Sprint 5。
2. **T-17 运行时实证**（杀 PG → NotReady）：需集群，静态已收口。
3. **Tauri 客户端壳**：src-tauri 空壳未立项，cargo 构建判据 N/A。
4. 本机无 Docker/PG：运行时实证一律以 CI 为权威（本报告 CI 证据见 PR #27 checks 与 artifact）。

## 4. 升级说明

- task_db：**旧 init（0001/20260919）已停用**。全新部署直接得到权威 schema（20260920）。已在旧 schema 上运行过的环境需人工迁移（本版本无生产部署，无存量影响）。
- 新服务 game-localization-service 端口 **8098**（8095 已被 office-converter 占用）。
