# CATs WBS Sprint 5 跟踪 v1.0（CATs-PMO-023）

> **版本**：v1.0（2026-12-20 创建）
> **前序**：CATs-PMO-019《Sprint 4 跟踪》21/22 ✅ + T-22 ⏸；v0.1.0 已发布（main `4780da4`）
> **Sponsor 指令**：「继续推进开发」（2026-12-20）
> **编号惯例**：遗留沿用 T 编号；新增从 T-41 起（T-40 已用）
> **密级**：仅社内

---

## 0. Sprint 5 目标

1. **主开发项**：game-localization-service Phase 2a —— extract/inject REST API + project_db 持久化（T-38 骨架 → 可用服务）。
2. **CDC 收尾（代码部分）**：task_db 补标准 outbox_event + 第二 connector（T-22 实施缺口的代码侧）。
3. **门禁补盲**：12 个运行时镜像 0 healthcheck（R34-15）——binary `--healthcheck` 自检旗标方案（lint 规则 19 禁 curl/wget，镜像无此二程序）。
4. **文档收口**：R34-02「28 条」活文本残留、A-9 矩阵对齐、R34-08/09/10 过时发现关闭。
5. **release**：dev → main，v0.2.0。

## 1. 范围来源（实证盘点 2026-12-20）

| 来源 | 发现 | Sprint 5 处置 |
|------|------|--------------|
| DDD Review R34-02（P1，仍开放） | 活文本「28 条」错误码语境残留 9 处 / 4 文档（模块设计书 519/1084/1229、MVP 产品概述 215、管理员手册 259/452、告警规则 278/365/367）；权威数 = 错误码表 v1.1 §3.1.1 三方对齐 **27 条** | T-44 清理（历史修订行不动） |
| DDD Review R34-15（P2） | 12 自建镜像 0 healthcheck；规则 19 守「不得依赖镜像没有的程序」 | T-43 `--healthcheck` 旗标 |
| DDD Review R34-08（P2） | 「T-30 引用 e2e-mvp-full-flow.ps1」——实测全树 grep 该脚本名**仅出现在 DDD 记录自身**；S3/S4 WBS 的 T-30 均为 lint-selfcheck 工单，无 ps1 引用 | T-46 关闭（复审误归属，证据附记） |
| DDD Review R34-09（P2） | 「T-29/T-33 preview 前提漂移」——实际 T-29=lint 规则 5、T-33=dev 推送 CI，均与 vercelserver 无关且已收口 | T-46 关闭（同上） |
| DDD Review R34-10（P2） | 「packages/tokens 未抽取」——T-36 已交付三件套（复审快照 9b97d6b..43fc995 早于 T-36 落码 23ddf20）；实测 packages/tokens/{css,ts,json} 在库 | T-46 关闭（已过时） |
| Sprint 4 复盘 A-9 | WBS S4 §2.2 状态矩阵 6 行仍 ⚪/🟡，与修订履历不同步 | T-45 对齐 |
| T-22 实施缺口 | task_db 权威 init（20260920）**无 outbox 表**；旧 task_events_outbox 随停用 init 失效；project_db 标准 outbox_event 在库（20260919:102） | T-42 补标准表 + connector |
| T-38 骨架声明 | main.rs 明示「extract/inject HTTP 端点与 project_db 持久化在 Phase 2 接线」；game_locale_units 迁移已在 project_db（20261219_0001） | T-41 Phase 2a |
| T-22 运行时 | StatefulSet 部署 + 注册冒烟需 k3s/Kafka，本机与 CI 均无 | T-47 ⏸ 顺延（manifest 就绪） |

## 2. L4 任务级（Sprint 5 共 8 条）

| ID | 任务名 | 主责任 Lead | 优先级 | 完成判据（可复跑实证） |
|----|--------|------------|--------|------------------------|
| **T-41** | gameloc Phase 2a：extract/inject/units/snapshot/diff REST + project_db 持久化 | Rust Lead | P0 | 5 端点接线（JWT + RBAC 沿用 task-service 模式）；请求级测试（401/400 路径）+ real-PG ignored e2e 接 CI run_suite；cargo test 全绿 |
| **T-42** | task_db 标准 outbox_event + task_db Debezium connector | Rust Lead + DBA | P1 | 新迁移与 project_db outbox_event 同形；connector JSON + 注册脚本参数化；集成文档订正；YAML/JSON 校验过 |
| **T-43** | 12 运行时 binary `--healthcheck` 自检旗标 + compose healthcheck | SRE 平台 Lead | P1 | cats-common 提供 std-only 探针（TcpStream GET /healthz）；12 main 接线；compose 12 healthcheck 用 CMD exec 形；lint-compose 规则 19 零提醒 + selfcheck 绿 |
| **T-44** | R34-02「28 条」活文本清理（9 处 / 4 文档） | 架构师 Lead | P1 | 活文本改 27 条（引用 v1.1）；历史修订行零改动；各文档修订履历 +1 行；grep 实证活文本零残留 |
| **T-45** | A-9：WBS S4 §2.2 矩阵与履历对齐 | PMO Lead | P2 | 6 行完成项状态回填 ✅；修订履历 +1 行 |
| **T-46** | R34-08/09/10 过时发现关闭（证据附记） | PMO Lead | P2 | DDD 记录 append-only 附记：逐条证据（grep/文件清单/落码 commit）；原文零改动 |
| **T-47** | T-22 运行时部署 + 注册冒烟 | SRE 平台 Lead | ⏸ | 需 k3s 集群/Kafka；顺延登记（第三次），manifest 就绪可直接 apply |
| **T-48** | Sprint 5 复盘 + dev→main release v0.2.0 | PMO + SRE | P1 | 复盘纪要落盘；PR 合入 main；tag v0.2.0；CI 全绿实证 |

## 3. 执行顺序

1. **批 1（文档）**：T-44 / T-45 / T-46 + 本 WBS —— 纯文档，先行入库。
2. **批 2（SRE）**：T-43 healthcheck —— crates/common + 12 main + compose + lint。
3. **批 3（DB/CDC）**：T-42 outbox + connector。
4. **批 4（主开发）**：T-41 gameloc Phase 2a。
5. **收口**：本地验证 → PR → CI 全绿 → 合 dev → T-48 release v0.2.0。

## 4. 风险与约束

- T-41 持久化挂 project_db（设计书 §10.1 不新建库）；gameloc 服务 DATABASE_URL 指 project_db，CI run_suite 用 project_db 库。
- T-43 探针必须 std-only（distroless 无 shell；规则 19 禁 curl/wget）；旗标在 tracing/DB 初始化**之前**处理，避免 healthcheck 进程连 DB。
- T-44 历史修订行（模块设计书 27、接口设计书 1314 等）按 append-only 惯例**不改写**；只改活文本。
- 本机无 PG/Docker/k3s：T-41 成功路径走 CI real-PG；T-47 顺延。
- dev 保护分支：PR 合入（review 临时降 0 → 合 → 恢复 1，沿用 D-6 授权模式）。

## 5. 修订履历

| 版本 | 日期 | 作者 | 内容 |
|------|------|------|------|
| v1.0 | 2026-12-20 | PMO Lead（Hermes 代签 per DEC-008） | 创建：Sponsor「继续推进开发」→ 8 条工单（T-41~T-48）；范围来源逐条实证盘点 |
| v1.0+1 | 2026-12-20 | PMO Lead（Hermes 代签 per DEC-008） | 追加 §6 执行实录：批 1-4 代码侧收口 + T-41 三项裁决登记 + 门禁实证 |
| v1.0+2 | 2026-12-20 | PMO Lead（Hermes 代签 per DEC-008） | §6.1 补第三轮修复；§6.2 PR #32 全绿合入 dev（7bb3e9b）+ T-48 release 启动 |

## 6. 执行实录（append-only，2026-12-20）

- **批 1（T-44/45/46）✅**：commit `88cb9d0`（含本 WBS 创建）。
- **批 2（T-43）✅ 代码侧**：`crates/common/src/healthcheck.rs`（std-only TcpStream GET /healthz，3s 超时）+ 12 main 首行 `maybe_run` 旗标 + compose 12 healthcheck（CMD exec 形）。实证：cats-common healthcheck 单测 4/4 绿；lint-compose 19 规则 rc=0（规则 19：12/12 healthcheck）；lint-selfcheck **18 条变异自检全过**。
- **批 3（T-42）✅ 代码侧**：`crates/task-service/migrations/20261220_0001_outbox_event.sql`（与 project_db 20260919:102 同形）+ `deploy/k3s/kafka/debezium-outbox-task-connector.json`（独立 slot/publication，topic.prefix=cats.outbox，路由 cats.outbox.<aggregate_type>）+ 集成文档 §8 append（旧 task_events_outbox 停用不迁移）。注册脚本已参数化 CONNECTOR_FILE，无需改。运行时注册仍属 T-47（需 k3s/Kafka）。
- **批 4（T-41）✅ 代码侧**：gameloc 新增 db/models/rbac/handlers 四模块 + main 接线（DATABASE_URL fail-fast，lazy pool）；5 端点 extract/inject/units/snapshot/diff；IncrementalDiff 加 Serialize。裁决登记：① RBAC 映射 Resource::Project（GET→Read / POST→Update；Sponsor 全权、User 只读）——权限矩阵无独立 GameLoc 资源，不动矩阵；② 部署接线（compose/k8s/envoy 第 13 服务 + Dockerfile.runtime 第 13 binary）为 **Phase 2b 后续项**，本 Sprint 不含；③ task-service 写侧 outbox 事件发布为后续项（本 Sprint 只补表 + connector，与 project_db 现状对齐）。
- **T-41 测试**：tests/routes.rs 10 条请求级（401/403/400/healthz/readyz-503，无需 PG）+ tests/e2e_real_pg.rs 3 条 ignored 真 PG 全链路（extract→units→snapshot→幂等/diff-orphan/inject 字节保持）；CI ci-rust-test.yaml run_suite 接 project_db；ignored-count 基线 61==61 PASS。
- **门禁实证（批 2-4 后）**：lint-compose rc=0 / lint-error-codes rc=0（27==27，枚举外 0）/ lint-ignored-count rc=0（61==61）/ lint-selfcheck 18 条全过。

### 6.1 PR #32 CI 修复实录（2026-12-20，追加）

| 轮次 | 红 | 根因 | 修复 commit |
|---|---|---|---|
| 1 | clippy ×3 平台 `doc list item without indentation` | rbac.rs 模块注释列表后紧跟无缩进段落行（clippy::doc_lazy_continuation） | `e2579b4` 补 `//!` 空行 |
| 2 | e2e-real-pg：gameloc 2/3 fail | **测试期望错，非服务缺陷**：①units 顺序断言假设字节序，实际 ORDER BY 走 PG collation；②diff 期望 changed=1，但设计书 §3 Godot unit_id=`{ctx}/{msgid_hash}`——msgid 即身份（gettext 语义），源编辑=added+orphaned，PO 路径 changed≡0 | `9e328a8` 集合断言 + godot 期望 added=2/orphaned=1/changed=0 + **Unity 稳定 ID（guid#m_Id）路径补 changed=1 覆盖**（§10.2 真正用例） |
| 2b | ignored-count 行号漂移 | e2e 编辑位移 `#[ignore]` 行 | `61c9c6a` 官方 --update-baseline 重生成 + reason 填充（61==61） |
| 3 | e2e orphaned 计数 | V1 两条 msgid 均消失 → orphaned=2（少数了一条） | `3f32608` orphaned=2、units 总数 4 |

**教训登记**：e2e 期望必须以设计书契约为准（§3 unit_id 编码规则），不得以直觉假设「源编辑=changed」；Godot PO 的 changed 分支结构性恒 0，changed 语义由 Unity/Unreal 稳定 ID 引擎承载。


### 6.2 收口实录（2026-12-20，追加）

- **PR #32 全绿**：head `3f32608`，34 checks PASS / 0 FAIL（fmt / clippy×3 / deny / helm / build×3 / test×3 / e2e real-PG 9 库含 gameloc / docker×19）。
- **合入 dev**：merge commit `7bb3e9b`（2026-12-20T10:29:41Z）；review 临时降 0 → 合 → 恢复 1（D-6 授权模式）；远端 `sync/sprint5-impl` 已删。
- **T-48 启动**：`sync/sprint5-release` 自 dev `7bb3e9b`；复盘 CATs-PMO-024 + ReleaseNotes v0.2.0 落盘；PR → main → tag v0.2.0。
- **T-47 顺延登记（第三次）**：需 k3s/Kafka；manifest/connector/注册脚本就绪。
