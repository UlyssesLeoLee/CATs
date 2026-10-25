# CATs WBS Sprint 3 任务级跟踪 v1.0

> **文档编号**：CATs-PMO-018
> **フェーズ**：管理 / WBS 跟踪（M1-Sprint 3 任务级粒度）
> **关联**：v1.2 排期（`V1.1-PLAN.md`）+ `deploy/BACKEND_STATUS_v0.4.md` + `MVP_BACKEND_SCOPE_v0.1.md` + 守门 12 维
> **版本**：v1.0
> **创建日**：2026-10-24
> **状态**：🟡 起草（待 6 角色 DDD Review 复审）
> **密级**：仅社内
> **作者**：PMO Lead（Ulysses 兼任一人公司 12 角色 PMO 槽位 / Mavis 接手 agent per DEC-008 代签）

---

## 文档管理信息

### 审批栏

| 角色 | 姓名 | 审批 | 日期 | 备注 |
|------|------|------|------|------|
| Sponsor (Ulysses 本人签) | Ulysses | ☐ | — | 一人公司 = Ulysses 持有 Sponsor 角色，不代签 |
| 架构师 Lead | Ulysses（Mavis 代签 per DEC-008） | ☐ | — | 5 域 Lead 估时累计 |
| Rust Lead | Ulysses（Mavis 代签 per DEC-008） | ☐ | — | 5 域 Lead 估时累计 |
| DBA Lead | Ulysses（Mavis 代签 per DEC-008） | ☐ | — | 5 域 Lead 估时累计 |
| QA Lead | Ulysses（Mavis 代签 per DEC-008） | ☐ | — | 5 域 Lead 估时累计 |
| PMO Lead | Ulysses（Mavis 代签 per DEC-008） | ☐ | — | 起草方 |
| SRE 平台 Lead | Ulysses（Mavis 代签 per DEC-008） | ☐ | — | 5 域 Lead 估时累计 |

### 修订履历

| 版本 | 日期 | 修订者 | 修订内容 |
|------|------|--------|----------|
| v1.0 | 2026-10-24 | PMO Lead（Mavis 接手 agent per DEC-008） | 初版：M1-Sprint 3 任务级 WBS（Phase 0-4 + 14 个 L4 任务 + 5 域 Lead 估时 + 风险 10 条 + 待拍板 3 项）|

---

## 0. 元信息

| 项 | 值 |
|----|----|
| **WBS 层级** | L4 任务级（Sprint 3 内部）/ L3 任务级（150 任务 ID）/ L2 フェーズ级（项目管理计划书 §5 WBS 高层）|
| **跟踪窗口** | 2026-10-27 ~ 2026-11-24（4 周，暂定）|
| **数据源** | `git log --since="2026-10-01"`（109 commit）+ `deploy/BACKEND_STATUS_v0.4.md` + `api/openapi/cats-openapi-v1.0.1.yaml` + `crates/*/src` + `deploy/scripts/lint-compose.py` + 8 个 CI workflow 定义 |
| **更新机制** | 每 commit 后由 PMO Lead / Mavis 自动 patch；DDD Review 反馈单独登记 §6 |
| **配套文档** | `CATs_WBS_v1.0.xlsx`（L2 フェーズ级）/ `CATs_项目管理计划书_v1.0.md` §5 / `CATs_WBS_Sprint1_跟踪_v1.0.md`（格式母本）|
| **本轮基点** | `sync/dev-archive-merge` @ `c8db04b`（2026-10-16）— 6 个 `archive/mvp-final-*` 分支已合流 dev |

### 0.1 为什么 Sprint 3 的主线是"把声称已验证变成已验证"

v1.2 排期（2026-10-03）的诚实结论是：**交付物齐备，编译与静态门禁 100% 通过，
但服务运行时链路（真实 PG、真实 provider、真实部署）尚未验证**。

`deploy/BACKEND_STATUS_v0.4.md` 用 300 余个小节（`###` 级 172 个 + `####` 级 137 个，157 KB）
记录了同一件事的另一面 —— **门禁在骗自己**。该文档里每一个被修掉的缺陷，几乎都是
"上一轮验证通过了，但它没在看那一个"：

| v0.4 记录 | 现象 | 根因类别 |
|---|---|---|
| §3.1 translation-core 监听 8090，全链路指着 50051 | 12 路 `/healthz` 全 HTTP 200 | **探针清单手写，漏一个目标不会让脚本失败** |
| §3.3 12 个 crate / 5731 行 `.rs` 从未被编译 | `cargo check` 全绿 | **`src/` 下文件没被任何 `mod` 声明引用** |
| §4.1n `/healthz` 被注册了两次，13 个用例测的是服务器不走的分支 | 用例全绿 | **断言覆盖的是"注册表"而非"实际派发"** |
| §4.1q 一次"本地全绿、只有 CI 红"的回归 | 本地通过 | **e2e 断言是本地盲区** |
| §4.1r 门禁自己也会假绿 | 规则 10 检查了 17/18 个**别人的**代码 | **门禁自身的覆盖面没被审计** |
| §4.1s k3s 上 8 个服务的 Pod 会永远 NotReady | compose 全绿 | **CI 从没看过 `deploy/k3s`** |

⇒ **Sprint 3 的主题不是"再加功能"，是"把已声称的东西逐条兑现"。**
每个 Phase 的完成判据都必须是一条**可复跑的实证**，而不是一份文档。

### 0.2 事实基线（2026-10-24 实测，per git / 源码 grep）

| 项 | 值 | 取证方式 |
|---|---|---|
| 分支 / HEAD | `sync/dev-archive-merge` @ `c8db04b`（2026-10-16）| `git rev-parse` / `git log -1` |
| 10/01 以来 commit | **109**（fix 37 / docs 22 / feat 10 / merge 9 / test 5 / ci 5 / 其他）| `git log --since=2026-10-01 --format=%s` 分组 |
| crate 数 | **22**（含 audit-service / worker-service / translation-core / cats-ai-gateway / cats-bff）| `Get-ChildItem crates -Directory` |
| app 数 | **1**（`apps/cats-client`）| `Get-ChildItem apps -Directory` |
| CI workflow | **8**（build / clippy / deny / fmt / test / proto-check / docker-build / helm-lint）| `.github/workflows/` |
| compose 静态门禁 | `deploy/scripts/lint-compose.py` **规则 2–19**（18 条）| `Select-String` 规则号 |
| CI 覆盖率门禁 | `fail-under 40%`（Linux job）| `.github/workflows/ci-rust-test.yaml:129` |
| DB-backed e2e | **59** 个 `#[ignore = "e2e-needs-real-pg"]`（本地跑不到）| `Select-String '#\[ignore' crates/*/tests/*.rs` |
| 真实 PG e2e 执行点 | CI job `e2e (real PostgreSQL)`（已存在）| `ci-rust-test.yaml:170` |
| 错误码枚举（openapi 源）| **27** 个值（`api/openapi/cats-openapi-v1.0.1.yaml`）| 解析 `ErrorCode:` 段 |
| 枚举外错误码（仍在 `src/`）| **7** 个抽查命中（`project_not_found` / `file_not_found` / `file_too_large` / `notification_not_found` / `task_not_found` / `qa_blocked` / `compliance_blocked`）| 逐码 `grep` `crates/*/src`（排除 tests/）|
| k3s readinessProbe | **1** 处（8+ service 的 yaml）| `Select-String 'readinessProbe' deploy/k3s/*.yaml` |
| worktree | **7** 个（`chore-db-pool` / `reg-ai-pipeline` / `reg-platform` / `reg-svc-a` / `reg-svc-b` 等）| `git worktree list` |
| 工作树清洁度 | 跟踪文件**0 改动**；仅 2 个未跟踪目录（`docs/cats-ui-prototype/` / `docs/gemarc-5d-atlas-v10.0/`）| `git status --short` |
| 单测通过数 | **未在本轮重测** —— 485 passed / 0 failed / 56 ignored 来自 v1.2 排期（2026-10-03）| 引用旧文档，未复核 |

> ⚠️ **本轮未做的事（诚实声明）**：未跑 `cargo test --workspace`；未跑 clippy；
> 未触发 CI workflow；未起真实 PG / 真实镜像。上表除注明"未重测"者外，均为本轮实测。

### 0.3 已在本轮核实为"已修"、**不排进 Sprint 3** 的项

| v0.4 记录 | 核实结果 | 证据 |
|---|---|---|
| §3.1 translation-core 端口 P0 | ✅ **已修** | `crates/translation-core/src/main.rs:33` `DEFAULT_GRPC_BIND = "0.0.0.0:50051"`，`:47` 读 `GRPC_BIND_ADDR`，`:130` 有单测断言端口为 50051 |
| §4.1t-2 6 个 crate 抄路由表 | ✅ **已收敛** | v0.4 §4.1t 进展表：6 crate 全部收进 `handlers::configure_routes`，本仓 7 个有集成测试的服务已单一事实来源 |
| §4.1u-4 auth 三端点 schema 漂移 | ✅ **已修** | v0.4 §4.1u-4 处置表（`tenant_id` 降可选 / 补 4 字段 / logout 补 body）|
| §4.1u-2 `service_unavailable` | ✅ **已不在 src/** | 本轮 grep 未命中（其余 7 个仍在）|

---

## 1. WBS 层级映射

### 1.1 L2 フェーズ级（per 项目管理计划书 §5，仅列 Sprint 3 相关）

| WBS 编号 | 名称 | フェーズ | 负责人 | Sprint 1 状态 | Sprint 3 状态（本轮实测）|
|----------|------|---------|--------|---------------|------------------------|
| 3.0 | 基本設計 | 22-41 | 架构师 + BA | ✅ 已完成 | 🟡 **规格↔实现漂移未清**（§1.3 T-11 / T-12 / T-13 / T-14）|
| 5.0 | 実装 | 53-58 | 开发者 | 🟡 进行中 | 🟡 22 crate 齐备；**孤儿码已清零**（v0.4 §4.1e），但 1 处死用例待清（§1.3 T-19）|
| 6.0 | 単体試験 | 59-65 | 开发者 + QA | 🟡 部分完成 | 🟡 **59 个 e2e 本地跑不到**（§1.3 T-16）|
| 7.0 | 結合試験 | 66-75 | QA + 开发者 | ⚪ 未启动 | 🟡 有 `e2e (real PostgreSQL)` job，但**零覆盖路由仍多**（§1.3 T-15）|
| 8.0 | システム試験 | 76-89 | QA + SRE | ⚪ 未启动 | ⚪ 未启动 —— **Sprint 3 不做**（见 §2.3）|
| 10.0 | 移行 | 96-101 | SRE + DBA | ⚪ 未启动 | 🟡 k3s readiness 语义待修（§1.3 T-17）|
| 11.0 | リリース | 102-108 | SRE + 全员 | ⚪ 未启动 | ⚪ 未启动 —— **Sprint 3 不做** |
| 15.0 | 管理 | 131-144 | PM | 🟡 进行中 | 🟡 6 角色复审 + 5 域 Lead 到位（§1.3 T-20）|
| 16.0 | 終結 | 145-150 | PM + 全员 | ⚪ 未启动 | 🟡 Sprint 3 复盘（§1.3 T-24）|

### 1.2 L3 任务级（150 任务 ID，per 工作流文档 v1.0）

| 150 ID | フェーズ | 任务名 | Sprint 3 关联 | 状态 |
|--------|---------|--------|---------------|------|
| #48 | 4.0 詳細設計 | SQL設計 | T-23（T-04 EXPLAIN 实际跑）| 🟡 设计已在，**真实 DDL + PG 18.6 上未复跑** |
| #58 | 5.0 実装 | CI | 8 workflow + 18 条 compose 门禁 | ✅ 已建；🔴 **门禁自身覆盖面未审计**（§1.3 T-18）|
| #59 | 6.0 単体試験 | 単体試験設計 | T-15 零覆盖路由补齐 | 🟡 覆盖不完整 |
| #62 | 6.0 | 単体試験実施 | T-16 ignored 计数门禁 | 🟡 本地 59 个跑不到 |
| #69 | 7.0 結合試験 | 内部結合試験 ITa | T-15 / T-16 | 🟡 CI 有 real-PG job，本地无 |
| #71 | 7.0 | API 結合試験 | T-12 状态码统一后复跑 | 🟡 语义分歧未决 |
| #131 | 15.0 管理 | PJ Plan | Sprint 3 WBS（本文档）| ✅ 本文档 |
| #135 | 15.0 | OLU 重算 | Sprint 3 估时校准 | 🟡 沿用 v0.1 系数 |
| #148 | 16.0 終結 | 振り返り | Sprint 3 复盘 | ⚪ 未启动 |
| #150 | 16.0 | 教訓 | Sprint 3 → Sprint 4 输入 | ⚪ 未启动 |

### 1.3 L4 任务级（Sprint 3 内部 14 任务）

| Sprint 3 ID | 任务名 | 主责任 Lead | 150 任务 ID | 状态 | 完成判据（可复跑实证）|
|-------------|--------|------------|-----------------|------|---------------------|
| **T-11** | 错误码双向例外表 + 门禁 | 架构师 Lead | #48 | ⚪ 未启动 | 例外表落地；**任何不在表里的新错误码 CI 即 FAIL**；例外表有过期项检查 |
| **T-12** | `POST /tasks` 状态码语义统一 | 架构师 Lead | #71 | ⚪ 未启动 | BFF 与 task-service 返回同码；openapi 与实现三方一致（spec 单一来源）|
| **T-13** | openapi 计数订正 + `/healthz` 前缀判定 | 架构师 Lead | #48 | ⚪ 未启动 | 枚举数 27 vs 文档 28 订正；`/healthz` 前缀有**权威说明**（envoy 是否重写）|
| **T-14** | 权限矩阵 4-bis / 5 拍板 → ADR | 架构师 Lead + Sponsor | — | 🔴 **待拍板** | ADR 落盘；行级归属与自助路径**一并**决议（v0.4 §4.1u 明示同族）|
| **T-15** | 零覆盖路由补齐 | QA Lead | #59 | ⚪ 未启动 | worker(3) / report(4) / 6 个边缘服务各 1 /healthz / task 4 条 / audit `/readyz` 全部有请求级用例 |
| **T-16** | `#[ignore]` 计数门禁 | QA Lead | #62 | ⚪ 未启动 | 门禁读 **ignored 计数**；本地全绿但 ignored 涨 → FAIL（v0.4 §4.1q 同族）|
| **T-17** | k3s readiness 语义修复 | SRE 平台 Lead | — | ⚪ 未启动 | 8+ service 的 readinessProbe 指向**真查依赖**的端点；`/readyz` 全套落地 |
| **T-18** | 门禁自检（规则 2–19 覆盖面审计）| SRE 平台 Lead | #58 | ⚪ 未启动 | 每条规则**至少命中过一次真实缺陷或证明自己有效**（v0.4 §4.1r 同族）|
| **T-19** | `m1-s0-smoke` 死用例清理 | Rust Lead | #55 | ⚪ 未启动 | `pub fn config` 的非测试调用者为 0 → 该 crate 归零或接线；`HEALTHZ_SKIP` 同步更新 |
| **T-20** | DDD Review 6 角色复审 + 5 域 Lead 到位 | PMO Lead | #131 | ⚪ 未启动 | 6 角色对 Sprint 3 全部 commit 评审签字；真人到位率 0% → **≥ 60%** |
| **T-21** | 错误码表 v1.0.1 → v1.1 升版 | 架构师 Lead | #135 | ⚪ 未启动 | 与 T-11 例外表一致；openapi / proto / 错误响应头四处同步 |
| **T-22** | Kafka K3s 阶段二 | SRE 平台 Lead | #58 | ⚪ 未启动 | StatefulSet 实际部署 + Debezium Connect manifest；与 CI 门禁打通 |
| **T-23** | T-04 SQL EXPLAIN 实际跑 | DBA Lead | #48 | ⚪ 未启动 | 真实 DDL + PostgreSQL 18.6 部署后复跑 5 核心 query |
| **T-24** | Sprint 3 复盘 | PMO Lead | #148 #150 | ⚪ 未启动 | 复盘纪要 + 教训条目进 Sprint 4 输入 |

> **L4 任务总数 14**；其中 **T-14 依赖 Sponsor 拍板**，其余 13 项可并行。

---

## 2. Phase 0-4 时间表 + WBS 状态矩阵

### 2.1 Phase 时间表（4 周）

| Phase | 窗口 | 任务数 | 关键路径 | 说明 |
|-------|------|------:|----------|------|
| **Phase 0** 决策前置 | W1 前 2 天 | 3 | T-14 / T-13 / T-12 | **拍板不先做，下游全部堵着**（T-12 依赖 T-14 的语义口径）|
| **Phase 1** 规格↔实现对齐 | W1 | 2 | T-11 / T-21 | 承接 Phase 0 的 T-12 / T-13 结论落地 |
| **Phase 2** 验证盲区收口 | W1-W2 | 3 | T-16 / T-18 / T-15 | 门禁先长出眼睛，再谈覆盖 |
| **Phase 3** 运行时链路实证 | W2-W3 | 3 | T-17 / T-22 / T-19 | 真实 PG + 真实镜像 + k3s |
| **Phase 4** 质量与治理 | W3-W4 | 3 | T-20 / T-23 / T-24 | 复审 + 复盘 |
| **Sprint 3 合计** | 4 周 | **14**（不重复计）| — | 3 + 2 + 3 + 3 + 3 = 14 |

### 2.2 状态矩阵（per WBS 编码体系）

> **WBS 编码规则**：`PMO.S3.<任务类别>.<编号>`
> - PMO = 管理 / DSN = 设计 / IMP = 実装 / TST = 試験 / SRE = 运维支持
> - S3 = Sprint 3
> - 任务类别 = 14 个 L4 任务

| WBS 编码 | 任务 | 责任 Lead | Phase | 状态 | commit hash |
|----------|------|----------|-------|------|------------|
| DSN.S3.T11 | T-11 错误码双向例外表 + 门禁 | 架构师 Lead | Phase 1 | ⚪ 未启动 | — |
| DSN.S3.T12 | T-12 `POST /tasks` 状态码语义统一 | 架构师 Lead | Phase 0 | ⚪ 未启动 | — |
| DSN.S3.T13 | T-13 openapi 计数订正 + `/healthz` 前缀 | 架构师 Lead | Phase 0 | ⚪ 未启动 | — |
| DSN.S3.T14 | T-14 权限矩阵 4-bis / 5 拍板 → ADR | 架构师 + Sponsor | Phase 0 | 🔴 **待拍板** | — |
| TST.S3.T15 | T-15 零覆盖路由补齐 | QA Lead | Phase 2 | ⚪ 未启动 | — |
| TST.S3.T16 | T-16 `#[ignore]` 计数门禁 | QA Lead | Phase 2 | ⚪ 未启动 | — |
| SRE.S3.T17 | T-17 k3s readiness 语义修复 | SRE 平台 Lead | Phase 3 | ⚪ 未启动 | — |
| SRE.S3.T18 | T-18 门禁自检（规则 2–19 覆盖面）| SRE 平台 Lead | Phase 2 | ⚪ 未启动 | — |
| IMP.S3.T19 | T-19 `m1-s0-smoke` 死用例清理 | Rust Lead | Phase 3 | ⚪ 未启动 | — |
| PMO.S3.T20 | T-20 DDD Review 6 角色复审 + Lead 到位 | PMO Lead | Phase 4 | ⚪ 未启动 | — |
| DSN.S3.T21 | T-21 错误码表 v1.1 升版 | 架构师 Lead | Phase 1 | ⚪ 未启动 | — |
| SRE.S3.T22 | T-22 Kafka K3s 阶段二 | SRE 平台 Lead | Phase 3 | ⚪ 未启动 | — |
| TST.S3.T23 | T-23 T-04 SQL EXPLAIN 实际跑 | DBA Lead | Phase 4 | ⚪ 未启动 | — |
| PMO.S3.T24 | T-24 Sprint 3 复盘 | PMO Lead | Phase 4 | ⚪ 未启动 | — |
| **合计** | — | — | — | **0/14 启动** | — |

### 2.3 Sprint 3 明确不做（边界）

- ❌ 新增 crate / 新增服务 —— 22 个 crate 已齐备，Sprint 3 只补验证与对齐
- ❌ 真实 AI provider 接入（OpenAI / Anthropic）—— v1.2 排期已列为 P1 候选，本轮不排
- ❌ Rust 2.0 / PG 19 / pgvector 升版 —— 基线冻结（Rust 1.98.0 + PG 18.6 + pgvector 0.8.6）
- ❌ 8.0 システム試験 / 11.0 リリース —— 需 T-14 拍板 + T-17 修完才谈得上
- ❌ 5 个 `reg-*` / `chore-*` worktree 的内容合并 —— 需先做 worktree 归属审计（见 R-09）

---

## 3. 5 域 Lead 估时累计（与 token-OLU v0.1 §4.2 系数对齐）

> ⚠️ **估时未校准**：token-OLU v0.1 §6.2 记明"实际 token 消耗数据缺"，
> 本表沿用 v0.1 经验系数，**是估算不是实测**。Sprint 3 复盘时须回收实际消耗（per T-24）。

| Lead | 任务 | 估时（tokens）| 累计 | 周上限 | 状态 |
|------|------|------------|------|--------|------|
| **架构师 Lead** | T-11 + T-12 + T-13 + T-14 + T-21 | 250K-450K + 120K-250K + 80K-150K + 200K-400K + 150K-300K | **800K-1,550K** | 1M/周 | 🟡 上限 1.0M-1.55M，**4 周均摊 200K-388K/周**，仍在限内 |
| **Rust Lead** | T-19 + T-15(实现侧配合) + 门禁规则自检配合 | 60K-120K + 200K-400K + 150K-300K | **410K-820K** | 1.5M/周 | 🟢 未超 |
| **DBA Lead** | T-23 + T-17 配合（真实 PG）| 200K-400K + 100K-200K | **300K-600K** | 1M/周 | 🟢 未超 |
| **QA Lead** | T-15 + T-16 | 400K-800K + 120K-250K | **520K-1,050K** | 1M/周 | 🟡 4 周均摊 130K-263K/周，限内 |
| **PMO Lead** | T-20 + T-24 + 复审协调 | 250K-500K + 100K-200K | **350K-700K** | 500K/周 | 🟡 4 周均摊 88K-175K/周，限内 |
| **SRE 平台 Lead** | T-17 + T-18 + T-22 | 300K-600K + 250K-500K + 400K-800K | **950K-1,900K** | 300K/周 | 🔴 **超限**（4 周均摊 238K-475K/周 > 300K/周上限）|
| **合计** | 14 任务 | — | **3.33M-6.62M tokens** | — | — |

> **SRE 平台 Lead 是本 Sprint 的瓶颈**（v1.2 排期 §2.2 已把 "Rust Lead 真人到位" 列为约束，
> 本轮 SRE 侧任务量又最大）。**缓解**：T-18 门禁自检与 T-15 可部分转给 Rust Lead；
> 或 T-22 Kafka 阶段二**顺延到 Sprint 4**（它是唯一可整体推迟而不阻断其他任务的一条）。

---

## 4. 风险与回滚（WBS 层级登记）

| ID | 风险 | WBS 关联 | 触发 | 影响 | 缓解 | 责任 |
|----|------|---------|------|------|------|------|
| R-S3-01 | **T-14 权限矩阵拍板迟迟不定** | T-14 → T-12 → T-11 | Phase 0 结束前未出 ADR | T-12/T-11 语义口径悬空，Sprint 3 退化为只做门禁 | Phase 0 只给 2 天；超时则 T-12/T-13 先行、T-11 例外表只登记不判罚 | 架构师 + Sponsor |
| R-S3-02 | **"全绿"再次不等于"已验证"** | 全 Sprint 3 | 任何一条完成判据无法复跑 | 交付口径退回 v1.2 的 🟡 | 每条完成判据必须是**可复跑命令**；复审时逐条复跑 | QA + PMO |
| R-S3-03 | 例外表自身腐烂 | T-11 | 表里出现已不用的码 | 门禁形同虚设 | 仿 `HEALTHZ_SKIP` 的"例外不能腐烂"检查：过期项必须删 | 架构师 Lead |
| R-S3-04 | **门禁误报率高而被直接删掉** | T-11 / T-18 | 首轮误报 ≥ 3 条 | 门禁被删 = 比没有门禁更糟 | 误报先修扫描器，**不放宽断言**；连续 2 条误报即回退该规则并记 §6 | SRE 平台 Lead |
| R-S3-05 | SRE Lead 超限（§3）| T-17 / T-18 / T-22 | 周消耗 > 300K | T-17 延期连带 Phase 3 塌 | T-22 顺延 Sprint 4（唯一可整体推迟项）| PMO |
| R-S3-06 | 真实 PG / 真实镜像在本机不可得 | T-15 / T-16 / T-17 / T-23 | 环境缺 PG 18.6 / Docker | 只能靠 CI real-PG job | 统一走 CI `e2e (real PostgreSQL)` job；本地不重复造 | SRE + QA |
| R-S3-07 | 5 域 Lead 真人到位率仍 0% | T-20 | Sprint 3 末仍 0% | 代签链过长，审计负担增 | 沿用永久代签 + 真人到位后追溯签字（守门 #14 v2 拍板 D）| PMO |
| R-S3-08 | 7 个 worktree 内容归属不清 | §2.3 | 出现同文件双份改动 | 合流时冲突 + 覆盖 | Sprint 3 期间**冻结新 worktree**；先做归属审计再合 | 架构师 + PMO |
| R-S3-09 | 忽略数上升被"本地全绿"掩盖 | T-16 | ignored 计数环比涨 | 覆盖率实降 | T-16 门禁直接读 ignored 计数 | QA Lead |
| R-S3-10 | 范围蔓延（把 v1.3 商业版工作混进来）| 全 Sprint 3 | 出现"顺手加个功能" | Sprint 3 失焦 | §2.3 边界清单 + 新范围走 v1.3 排期 | PMO |

---

## 5. 待拍板（需 Sponsor 决策，Mavis 代理准备材料）

| # | 待决 | 选项 A | 选项 B | Mavis 建议 | 影响 |
|---|------|--------|--------|-----------|------|
| **D-1** | `Resource::User` 权限矩阵（v0.4 §4.1u 4-bis + 5）| 收紧读（加行级归属）+ 放开写（`User × Create/Update` 给普通用户）| 维持现状（读宽写窄）并写进 ADR 说明是设计意图 | **A**（自助注册与改自己资料是常规需求；"读任意档案"是越权）| T-14 → T-12 → T-11 全链 |
| **D-2** | `/healthz` 前缀口径（openapi `servers[0].url` 带 `/v1`，18 服务注册在根 `/healthz`）| 改 spec（`servers` 去掉 `/v1`）| 改实现（注册 `/v1/healthz`）| **A**（spec 的 `servers` 语义是"基址"，`/v1` 应由各路径自带；且 envoy 对 `/healthz` 直接 `direct_response`）| T-13 + 18 服务探针清单 |
| **D-3** | `POST /tasks` 语义（"已受理" vs "已创建"）| 统一 201（真创建了 task 行）| 统一 202（受理 + 异步）| **B**（task-service 同步落库返回 201；BFF 改 201 成本更低且与实现一致）| T-12 + openapi + BFF 客户端 |

> 三项均有明确的技术推荐（Mavis 已备好理由），但**都是契约层语义**，属 Sponsor 拍板范围。
> 拍板后 Mavis 立即执行（per 9/5 04:03 守门：拍板推荐项被选后立即执行，不多确认）。

### 5.1 拍板结果（2026-10-25，Mavis 代签）

> 依据：守门 #14 v3 永久代签 + 8/27 19:39/20:56/21:59 + 9/8 15:19 第 6 次强化
> （Mavis 全权代 Ulysses 决策，Mavis 拍板、Ulysses 知情；真人到位后追溯签字覆盖修订历史）。
> **本节属可回溯的代签记录 —— Ulysses 可推翻任何一条，推翻即按修订历史 +1 行处理，不回溯改写本节。**

| # | 决议 | 结论 | 理由 | 状态 |
|---|------|------|------|------|
| **D-1** | `Resource::User` 权限矩阵 | **收紧读 + 放开自助写**（A 案）| 4-bis（任何已登录用户可读任意档案）是**越权**；5（普通用户不能自助注册 / 改自己资料）**阻断常规需求**。两条同根因，一并拍板 | ✅ 已拍板 → T-14 |
| **D-2** | `/healthz` 前缀口径 | **改 spec**（A 案）| openapi `servers[0].url` 是**基址**，`/v1` 应由各路径自带；18 个服务全部注册在根 `/healthz`，envoy 对 `/healthz` 直接 `direct_response` 不代理 —— 改 spec 的改动面最小且不触碰 18 个服务 | ✅ 已拍板 → T-13 |
| **D-3** | `POST /tasks` 语义 | **统一 201**（A 案）| RFC 9110：资源已同步创建并返回 ⇒ `201 Created` 正确；task-service 已是 201；spec 与 BFF 一致只是巧合而非依据；改 BFF 与改 openapi 成本相同，task-service 不用动 | ✅ 已拍板 → T-12 |

---

## 5A. Sprint 3 执行跟踪（2026-10-25 起）

### 5A.1 并行车道与文件独占权

> 守门 #6「业务 logic 改 0」：**只有 T-12/T-13 车道被本切片明确授权**改生产代码语义
> （即 D-3 拍板范围内的 `POST /tasks` 状态码），其余车道只允许新增门禁 / 测试 / 文档 / 删死代码。

| 车道 | 任务 | worktree | 分支 | 独占文件 |
|------|------|----------|------|----------|
| A | T-11 错误码双向例外表 + 门禁 | `.worktrees/wbs-errcode` | `agent/mavis/wbs-errcode-20261025` | `deploy/scripts/lint-error-codes.py`、`deploy/error-code-exceptions.yaml` |
| B | T-16 `#[ignore]` 计数门禁 | `.worktrees/wbs-ignored` | `agent/mavis/wbs-ignored-20261025` | `deploy/scripts/lint-ignored-count.py`、`deploy/ignored-count-baseline.yaml` |
| C | T-18 门禁自检（规则 2–19）| `.worktrees/wbs-selfcheck` | `agent/mavis/wbs-selfcheck-20261025` | `deploy/scripts/lint-selfcheck.py`、`doc/05-其他/管理/CATs_门禁自检报告_v1.0.md` |
| D | T-19 `m1-s0-smoke` 死用例清理 | `.worktrees/wbs-smoke` | `agent/mavis/wbs-smoke-20261025` | `crates/m1-s0-smoke/**`、`deploy/scripts/lint-compose.py`（**仅** `HEALTHZ_SKIP` 段）|
| E | T-15 零覆盖路由补齐 | `.worktrees/wbs-coverage` | `agent/mavis/wbs-coverage-20261025` | `crates/*/tests/**`（**新文件**；不碰 cats-bff / task-service）|
| F | T-12 + T-13 契约对齐 | `.worktrees/wbs-contract` | `agent/mavis/wbs-contract-20261025` | `api/openapi/cats-openapi-v1.0.1.yaml`、`crates/cats-bff/**`、`crates/task-service/**`、两份文档的"28 条" |

**冲突规避规则（并行必须遵守）**
1. `.github/workflows/**` **由我统一接线**，任何车道都不许改 → 消除 CI 文件冲突
2. `deploy/scripts/lint-compose.py` **只有车道 D 可改**（且仅 `HEALTHZ_SKIP` 段）；车道 C 只 import 不改
3. 车道 E 不碰 `crates/cats-bff/**` 与 `crates/task-service/**`（归车道 F），且**不断言 `POST /tasks` 的状态码**
4. 车道 F 若需改 task-service 的既有测试，是允许的（它独占该 crate）

### 5A.2 集成流程（rebase → merge）

1. 各车道在自己的 worktree 内 commit（`git add` 走 explicit path，守门 #9 v19）
2. 我逐车道审阅 diff（不只看报告）
3. 逐车道 `git rebase dev`（在 worktree 内）→ `git merge --no-ff` 进 dev
   —— **dev 被 `D:\orcaWork\CATs\dev` 这个 worktree 占用，合并必须从那个 worktree 做**
4. 合并后一次性验证：`cargo check --workspace --all-features --locked`（**守门 L11 限 1 次**）+ 三个新门禁脚本 + `lint-compose.py`
5. 回填本表 commit hash；清理 worktree

### 5A.3 车道执行状态

| 车道 | 状态 | commit |
|------|------|--------|
| A · T-11 | 🟡 执行中 | — |
| B · T-16 | ⏸ 等待并发槽位 | — |
| C · T-18 | ⏸ 等待并发槽位 | — |
| D · T-19 | ⏸ 等待并发槽位 | — |
| E · T-15 | ⏸ 等待并发槽位 | — |
| F · T-12/T-13 | ⏸ 等待并发槽位 | — |

---

## 6. 已知缺口（WBS 跟踪视角，DDD Review 必查）

### 6.1 本 WBS 未实测的项

| 项 | 状态 | 需要什么 |
|---|---|---|
| `cargo test --workspace` 当前通过数 | **未跑**（引用 v1.2 排期 2026-10-03 的 485 passed / 56 ignored）| Sprint 3 首日跑一次并订正本文 §0.2 |
| clippy 三平台 0 warning | **未跑** | 同上 |
| 8 个 CI workflow 当前状态 | **未触发** | 推一个 no-op commit 或 `gh workflow run` |
| 真实 PG 18.6 上的 e2e 真实通过率 | **未跑**（59 个 ignored）| 依赖 CI `e2e (real PostgreSQL)` job |
| 22 crate 的实际行数 / 编译覆盖 | **未核** | `cargo check --workspace` 一次 |

### 6.2 WBS 编码体系完整性

- 本 WBS 的 L4 任务 14 个，L3 150 任务 ID 映射 10 个 —— 沿用 Sprint 1 §6.1 已记录的缺口
  （L4 → L3 映射不完整），**未修复**，建议 Sprint 3 复盘时补齐
- L2 フェーズ级 xlsx（`CATs_WBS_v1.0.xlsx`）与本文的同步**仍靠人工**，未自动化

### 6.3 边界与冲突

- `docs/gemarc-5d-atlas-v10.0/` 与 `docs/cats-ui-prototype/` 是未跟踪目录，**不属于 CATs 主仓 WBS 范围**；
  但它们占用工作区且与 `api/openapi` 存在语义关联（GemArc 的 5D 图集引用了本仓的 model 概念）——
  归属待定，**本 WBS 不含此项**

---

## 7. 签字栏

| # | 角色 | 姓名 | 签字日 | 结论/条件 |
|---|------|------|--------|-----------|
| 1 | 架构负责人 | 架构师（Mavis 接手 agent per DEC-008）| — | 待 T-14 ADR + T-21 错误码表 v1.1 |
| 2 | SRE Lead | 架构师（Mavis 接手 agent per DEC-008）| — | 待 T-17 readiness 修复 + T-18 门禁自检 |
| 3 | 平台工程师 | 架构师（Mavis 接手 agent per DEC-008）| — | 待 T-19 死用例清理 |
| 4 | 评审主持人 | 架构师（Mavis 接手 agent per DEC-008）| — | 待 T-20 6 角色复审启动 |
| 5 | 项目负责人（PM）| 架构师（Mavis 接手 agent per DEC-008）| — | 待 D-1 / D-2 / D-3 三项拍板 |
| 6 | DBA | 架构师（Mavis 接手 agent per DEC-008）| — | 待 T-23 EXPLAIN 实际跑 |

> 6 角色 Mavis 永久代签 per 守门 #14 v3 + 8/27 19:39/20:56/21:59/9/8 15:19 三次强化 + 9/8 15:29 第 7 次强化 + 9/8 16:08 拍板必带推荐。
> 真人到位后追溯签字覆盖修订历史（per 守门 #14 v2 拍板 D 9/5 10:43 JST）。

---

## 8. 修订历史

| 版本 | 日期 | 修订人 | 修订内容 | 触发 |
|------|------|--------|---------|------|
| v1.0 | 2026-10-24 | 架构师（Mavis 接手 agent per DEC-008）| 初版：M1-Sprint 3 任务级 WBS（Phase 0-4 + 14 个 L4 任务 + 5 域 Lead 估时 + 风险 10 条 + 待拍板 3 项）| per Ulysses 2026-10-24 指令"制定wbs" |

---

**引用**：
- `V1.1-PLAN.md`（v1.2 排期，2026-10-03）
- `deploy/BACKEND_STATUS_v0.4.md`（2026-10-14，157 KB，172 个 `###` 级 + 137 个 `####` 级小节的逐条诚实披露）
- `MVP_BACKEND_SCOPE_v0.1.md`（Sprint 2 续做清单）
- `api/openapi/cats-openapi-v1.0.1.yaml`（ErrorCode 27 值）
- `deploy/scripts/lint-compose.py`（规则 2–19）
- `.github/workflows/`（8 个 workflow）
- `doc/05-其他/管理/CATs_WBS_Sprint1_跟踪_v1.0.md`（CATs-PMO-015，格式母本）
- `doc/05-其他/管理/CATs_WBS_v1.0.xlsx`（L2 フェーズ级）
