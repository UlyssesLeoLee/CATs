# CATs DDD Review Sprint 3+4 记录 v1.0

> **文档编号**：CATs-PMO-022
> **版本**：v1.0
> **日期**：2026-12-19
> **状态**：代签生效（真人到位率 0%，全部 Hermes 代签 per DEC-008；Ulysses 可推翻任何一条）
> **评审对象**：`dev` 分支 `9b97d6b..43fc995`（HEAD = PR #26 合流 merge）全部 **261 commit**（209 非 merge + 52 merge）
> **上游**：[WBS Sprint 3 v1.0（CATs-PMO-018）](CATs_WBS_Sprint3_跟踪_v1.0.md) / [WBS Sprint 4 v1.0（CATs-PMO-019）](CATs_WBS_Sprint4_跟踪_v1.0.md) / [BRANCH-AUDIT-003](../../../docs/reports/BRANCH-AUDIT-003.md) / [Sprint 4 合流复盘（CATs-PMO-020）](CATs_Sprint4_合流复盘_v1.0.md) / [Sprint 2 DDD Review（df6eed2）](../CATs_DDD_Review_M1_Sprint2_100_Final_v0.1.md)
> **授权链**：DEC-008（永久代签）+ Sponsor 指令「推进到所有设计实施完毕后release」（2026-12-19，见 WBS Sprint 4 §0.1 / 合流复盘 §1）
> **密级**：仅社内

---

## 0. 评审范围与方法

### 0.1 范围

- 区间：`git log 9b97d6b..43fc995`，共 **261 commit**（`git rev-list --count` 核验一致；209 非 merge + 52 merge）。
- `9b97d6b` = PR #18（ULYS-190 module_switch Stage 1）合流点；区间内涵盖 Sprint 3 全部车道工作、Sprint 4 全域合流（含 5 个 `--no-ff` 车道 merge：`e17eb91` db / `13d9c10` gate / `2d82bd8` mock / `c2c8572` client / `c129dee` docs），以及经 `archive/mvp-*` 系列 merge 进入 dev 的 MVP/Sprint 2 历史提交。
- **逐 commit 域归类见附录 A**（261 行全量，含主审角色标签）；6 角色主审分布：PMO Lead 83 / Rust Lead 51 / SRE 平台 Lead 43 / QA Lead 37 / 架构师 Lead 32 / DBA Lead 15。

### 0.2 时间相位

| 相位 | commit 数 | 内容 |
|------|-----------|------|
| 2026-08 | 2 | 需求规格 v2.0 + 游戏本地化契约/表设计（`e75ac5a` / `6866f8e`，2026-12-19 经 `c129dee` 合入） |
| 2026-09 | 87 | MVP W3-W4 基座（aigw/bff/Tauri 客户端/k3s/MVP 文档）+ Sprint 2 收尾 + ULYS-110/125 + CI 复活起点 |
| 2026-10 | 141 | CI 复活链 + 部署 P0 修复 + 后端接线 + Sprint 3 六车道门禁（T-11/12/13/15/16/18/19）+ archive 合流 |
| 2026-12 | 31 | 客户端美漫 3 渲 2 全域换肤 + 3D 视口 + 客户端 CI + Sprint 4 五车道合流 + CI 修复链 + 治理文档 |

### 0.3 作者分布（Sprint 2 评审规则 #3 延续核验）

| 作者 | commit 数 | 性质 |
|------|-----------|------|
| Ulysses | 172 | 真人（Sponsor） |
| 架构师（Mavis 接手 agent per DEC-008） | 76 | agent 代签身份 |
| Ulysses Leo Lee | 5 | 真人（Sponsor 的另一 git 身份，PR #26 来源 `UlyssesLeoLee/*`） |
| MinimaxM3 | 4 | agent |
| Claude | 2 | agent |
| Mavis | 1 | agent |
| multica-agent | 1 | agent |

真人（Sponsor 两个身份合计）177 / agent 84；**无冒用其他真人姓名**，与 Sprint 2 评审结论一致。

### 0.4 方法

1. **逐 commit 归类**：按变更路径 + subject 前缀归入 6 角色主审域（附录 A）；merge 按被合分支域归类。
2. **实证门禁复跑**：本评审在 **HEAD 43fc995 的干净抽取**（`git archive HEAD` → 临时目录）上复跑 3 个 Python 门禁，不依赖提交信息的自述。
3. **契约抽查**：错误码三方集合、POST /tasks 状态码 openapi↔实现、readyz 依赖检查深度、客户端 CI 步骤↔package.json 脚本。
4. **文档同步核对**：WBS 状态 ↔ HEAD 实际、设计书版本字段、错误码计数口径。
5. **问题只记录不修码**（§3）；已知开放任务在 §3 中一并复核确认。

### 0.5 工作树 WIP 披露（重要）

评审时 `dev-2` 工作树含**另一车道未提交的 WIP**（T-14 RBAC 自助写：`cats-rbac` / `user-service` / ADR-011 草稿；T-38 game-localization crate + `game_locale_units` migration；WBS v1.2 修订）。这些**不属于本次评审范围**（评审对象是已提交的 261 commit）。为避免污染结论，门禁复跑一律在 HEAD 干净抽取上进行；脏树复跑结果仅作为对 T-14/T-38 车道的预警记录（R34-03 / R34-18）。

### 0.6 与 Sprint 2 评审的关系

Sprint 2 DDD Review（`df6eed2`，50 commit 全过）本身在本区间内，其覆盖的 9 月 MVP 提交经 `archive/mvp-*` merge 进入 dev。本评审在 **merge 集成层**复核这批提交（合入无冲突、门禁在合流后仍绿），不重复逐条签字；Sprint 2 评审结论继续有效。

---

## 1. 实证门禁复跑结果（HEAD 43fc995 干净抽取）

| 门禁 | 结果 | 关键输出 |
|------|------|----------|
| `deploy/scripts/lint-error-codes.py`（T-11/T-25） | **PASS** | openapi 枚举 27 == proto 枚举 27；例外表 31 条；源码扫出 58 码；枚举外漂移 0；过期例外 0 |
| `deploy/scripts/lint-ignored-count.py`（T-16） | **PASS** | 51 处 `#[ignore]` 与基线逐条一致（新增 0 / 删除 0 / 挪位 0 / 原因改写 0 / 未签豁免 0）；基线头部「审批」栏为空（R34-13） |
| `deploy/scripts/lint-compose.py`（T-18，19 规则，PyYAML via uv） | **EXIT=0** | 规则 17 对拍 16 条 envoy 路由；规则 18 检查 10/12 个 Deployment readinessProbe；规则 19 提醒 12 个自建镜像 0 healthcheck（R34-15） |
| 客户端 CI（`ci-client.yaml`，结构核对） | 6 步齐备 | svelte-check / vite build / probe:3d / probe:toon / check:tokens / check:toon，脚本均在 `package.json` 注册（未本地重跑 npm，见 R34-17） |

**契约抽查**：

- POST /tasks：openapi `201`（`90ba2c2` 订正，附 RFC 9110 §15.3.3 理由）== 实现 `crates/task-service/src/handlers.rs:195` `HttpResponse::Created()` ✓（T-12 闭环）。
- 错误码表 v1.1（CATs-DEV-012）正本在库，口径「28 行 / 27 条唯一」与门禁输出一致 ✓（T-21/T-13）。
- `/readyz` 真查依赖：`user-service/src/handlers.rs:242` 对 PgPool 执行 `SELECT 1`，按结果返回 200/503；k3s 10 个服务 readiness 指向 `/readyz` ✓（T-17 实质达标，WBS 未回填，R34-11）。
- T-15 请求级用例在库：audit `readyz.rs` + 6 边缘服务 `healthz_route.rs`（asr/ingestion/ocr/office-converter/render-writer/subtitle）+ aigw `healthz_single_registration.rs` ✓。
- cats-mock 5 个测试 target（ut/it/st/aci/module_switch）+ `run_regression.ps1` 在库 ✓；合流后回归报告缺失（R34-05）。

---

## 2. 逐角色评审意见

### 2.1 架构师 Lead（主审 32 commit）

**范围**：api/ 契约（openapi/proto）、错误码门禁 T-11/T-25、T-12 状态码订正 + T-13 计数订正、客户端全域换肤 + 3D 视口 + hash 路由修复 + UI/UX 设计书 v1.2→v1.4、需求规格 v2.0 与游戏本地化契约（`e75ac5a`/`6866f8e`）、Tauri 客户端基座、`c129dee`/`6516afa`/`c2c8572`/`8672d23` 等 client/docs merge。

**契约一致性**：三方集合对齐（Rust 枚举 ↔ openapi ↔ proto = 27）是本 sprint 最强的契约成就，门禁复跑 PASS，例外表 31 条无过期。POST /tasks 201 实现↔契约一致。错误码表 v1.1 正本落地。**但** T-31 标 ✅ 而全树仍有 10 处活文本「28 条」残留（R34-02），验收口径「全树 grep 零残留」未达。

**测试覆盖**：客户端 4 道门禁 + 2 道探针接入 ci-client，换肤门禁探测器误报（grayscale/gray 词边界）已修（`5299b5d`）；hash 路由前缀与 query 丢失修复（`f200963`）属严重功能缺陷修复——此前客户端导航从未生效，探针覆盖到位。

**文档同步**：设计书 v1.4 OI-1 关闭（D-4 Sponsor 签字，T-37）；但标题 v1.4 ↔ 头部版本字段 v1.3 不一致（R34-12）。游戏本地化契约（`6866f8e`）在 HEAD 实现为零，T-38 WIP 进行中（D-5 已拍板），契约先行符合流程。

**意见**：**有条件通过**。条件：R34-02 残留清零；R34-12 版本字段对齐；T-38 合入前确认契约↔实现一致（含 R34-03 扫描器修复）。

### 2.2 SRE 平台 Lead（主审 43 commit）

**范围**：CI 复活链（9 月 16 连修）、`ci-client.yaml` 新增（`d3e0636`，前端零覆盖→6 步）、k3s 部署 P0 修复（envoy/translation-core 端口 `5a9a74a` 等）、T-18 自证审计 + 规则清单漂移守卫（`f630f5c`/`07bb379`/`13d9c10`）、kafka StatefulSet/topics、vercelserver 静态预览套件、archive 合流集成、PgPool 变更协同。

**门禁**：lint-compose 19 规则 HEAD 复跑 EXIT=0；规则 17（16 envoy 路由）/18（10 Deployment readiness）实证通过。**新发现 P1**：`_HEALTHZ_RAWSTR_RE = r'r(#+)?"'` 可选捕获组 → 遇_plain_ `r"..."` 原始字符串（无 `#`）时 `m.group(1)` 为 None → TypeError 崩溃。HEAD 已提交代码无触发文件，但 T-38 WIP 的 game-localization adapters（godot/unity/unreal.rs）已在脏树复现崩溃（R34-03）——**T-38 合入前必须修扫描器，否则 CI Lint compose 步直接崩**。

**部署**：T-17 实质达标（10 服务 readiness→/readyz + 真依赖检查）；T-22 Kafka 二期不完整（StatefulSet/topics/outbox 表在库，Debezium connector 与 outbox→topic e2e 缺，R34-07）；规则 19 提醒 12 镜像 0 healthcheck（R34-15）。T-29/T-33 的 preview 前提与 HEAD 不符（vercelserver 为纯静态 HTML mock，R34-09）。

**意见**：**有条件通过**。条件：R34-03 扫描器修复先于 T-38 合入；R34-07/R34-15 列入 Sprint 5  backlog；R34-09 前提复核后再执行 T-29/T-33。

### 2.3 Rust Lead（主审 51 commit）

**范围**：MVP 后端基座（cats-ai-gateway：provider trait + 4 mock impl + fallback router/quota/retry/compliance；cats-bff：6 端点 + gRPC translation-core client；translation-core）、ULYS-125 RBAC + §4.1x 鉴权接线（9 月）、Sprint 3 T-19 死装配移除（`ea0e588`，与 QA 协同）、clippy 1.98 / fmt 适配链（与 QA 协同）、`err_with_msg` 已清理 API 的 E0599 修复（`f260c21`）。

**契约一致性**：错误信封统一走 cats-error；源码 58 码全部落在枚举+例外表内（门禁 PASS）；gRPC↔HTTP 映射经 T-25 扩展检查覆盖。

**测试覆盖**：6 边缘服务 healthz + audit readyz 请求级用例在库；readyz 真查 DB。**缺口**：T-28 `run_suite` 仍只覆盖 auth/user/project/file/notification 5 服务，audit/task 在 UT/IT 门禁外（R34-01，HEAD 实证 `ci-rust-test.yaml` L64-78）。

**意见**：**有条件通过**。条件：R34-01 补齐 audit/task 进 run_suite；T-14 RBAC 自助写（WIP）合入时同步基线登记（R34-18）。

### 2.4 DBA Lead（主审 15 commit）

**范围**：postgres + pgvector（CloudNativePG，`b6548cd`）、namespaces/quotas/limitranges（`db173ab`）、PgPool 采集超时放宽 + idle/lifetime 上限 9 服务（`90ec6fa`/`e17eb91`，变更文件数核验 = 9）、outbox 表 migrations（file/notification/project）、EXPLAIN 复核 v1.1、`archive/mvp-final-data` merge（`c8db04b`）、游戏本地化表设计（`6866f8e`，与架构师协同）。

**评审**：PgPool 参数调整方向正确（采集超时放宽避免误杀 + idle/lifetime 上限防泄漏），9 服务一致 apply。outbox 表结构在库但 CDC 链路未通（R34-07 协同）。EXPLAIN 复核停留 v1.1（2026-09-19，Sprint 2 期），Sprint 3 后 schema 有变（outbox 等），T-23 要求的 v1.2 未产出（R34-06）。`game_locale_units` migration 仅在 WIP，HEAD 无。

**意见**：**有条件通过**。条件：R34-06 v1.2 复跑（53 SQL 对新 schema）；T-38 migration 合入时复核索引与 EXPLAIN。

### 2.5 QA Lead（主审 37 commit）

**范围**：T-16 `#[ignore]` 计数门禁（`096f18b`，新增/删除/挪位三向判定 + 基线 51）、T-15 零覆盖路由请求级用例（`a67d6ec`）、cats-mock ULYS-135 整体回归（`2d82bd8`：5 target + 回归脚本 + clippy/fmt/E0599 适配链 `ca67b56`/`658b8b6`/`f260c21`/`69b1989`/`206a5b5`/`8c56666`/`f8adb4a`）、m1-s0-smoke T-19、客户端探针（`6b15144`/`5299b5d`）、Sprint 2 评审 50 commit（`df6eed2`）。

**门禁**：ignored 门禁 HEAD 复跑 PASS（51==51 逐条一致）；基线「审批」栏空（R34-13）。**脏树预警**：未提交 T-14 变更致 `e2e_t02.rs` 5 处行号漂移 → 门禁 FAIL 15 项判定（5 新增+5 删除+5 挪位），T-14 车道提交前必须 `--update-baseline` + 人工填 reason（R34-18）。

**缺口**：T-28 run_suite 缺 audit/task（R34-01）；T-34 合流后回归报告缺失（docs/ 仅 2026-09 报告，R34-05）；T-30 引用的 `scripts/e2e-mvp-full-flow.ps1`/`e2e-test.ps1` 在 HEAD 不存在且无提交历史——WBS 引用漂移，需重新锚定到 `crates/*/tests` + m1-s0-smoke（R34-08）；T-32 cats-mock 无 openapi 契约文件（R34-19）；T-35 svelte-check 状态未回填（PR #26 CI 全绿含 svelte-check 步，推定已解决，未本地重跑，R34-17）。

**意见**：**有条件通过**。条件：R34-01/05/08/19 闭环；R34-18 在 T-14 合入前处置；R34-13 补代签。

### 2.6 PMO Lead（主审 83 commit）

**范围**：WBS Sprint 3 v1.0 + 执行回填（`c66f960`/`d422a66`）、WBS Sprint 4 v1.0 22 任务（`9c38bd8`）、BRANCH-AUDIT-003（`4f3a168`，26 ref / 5 合入）、Sprint 4 合流复盘 PMO-020（`a82951b`，T-37 OI-1 关闭 + D-4/D-5/D-6 拍板）、错误码表 v1.1 正本（`9f9a3e0`/`a82951b`）、MVP 文档套件（产品/管理员/客户端/开发手册/部署架构）、PR #26 合流 merge（`43fc995`）、DEC-008 代签治理链。

**评审**：治理文档链完整，拍板记录（D-4 主题色板 Sponsor 签字 / D-5 游戏本地化 / D-6）可追溯。**但**：T-24 Sprint 3 复盘纪要缺失——`a82951b` 提交信息把合流复盘（PMO-020）标为 T-24，交付物错位（R34-04）；T-17 实质达标而 WBS 仍 ⬜（R34-11）；T-26 token 实际消耗未回收（R34-16）；历史含 5 对 patch-id 相同的重复 commit（10 条，R34-14），审计统计应按 patch-id 去重；文档头部版本/状态字段漂移（R34-12）。

**真人到位率**：**0%（0/6）**，如实登记。目标 ≥60% 未达 → 按任务条款沿用永久代签（DEC-008），Sponsor 指令「推进到所有设计实施完毕后release」授权在案。Ulysses 推翻通道见 §5。

**意见**：**有条件通过**。条件：R34-04/11/12/14/16 处置；代签链持续如实登记。

---

## 3. 问题清单（只记录，不修代码）

共 **19 条**：P1×4 / P2×10 / P3×5。「性质」列：新发现 = 本评审首次记录；开放确认 = WBS 已立项、HEAD 实证仍未闭环；状态漂移 = 实际与 WBS/文档状态不符。

| 编号 | 级别 | 责任角色 | 性质 | 问题 | 证据 | 关联任务 |
|------|------|----------|------|------|------|----------|
| R34-01 | P1 | QA+SRE | 开放确认 | `run_suite` 仅覆盖 auth/user/project/file/notification，audit/task 在 UT/IT 门禁外 | `.github/workflows/ci-rust-test.yaml` L64-78（HEAD 实证） | T-28 |
| R34-02 | P1 | 架构师+PMO | 状态漂移 | T-31 标 ✅ 但活文本「28 条」残留 10 处：模块设计书 4 / 告警规则 3 / MVP 产品概述 1 / MVP 管理员手册 2；「全树零残留」验收未达 | HEAD grep 计数（修订履历中的历史条目不计） | T-31 |
| R34-03 | P1 | SRE | 新发现 | lint-compose 潜在崩溃：`_HEALTHZ_RAWSTR_RE = r'r(#+)?"'` 可选组 → plain `r"..."` 触发 `TypeError: str + NoneType`；HEAD 无触发文件，T-38 WIP adapters（godot/unity/unreal.rs）已复现；T-38 合入前必须修 | HEAD `lint-compose.py` L776；脏树复现 traceback L873 | T-38 前置 |
| R34-04 | P2 | PMO | 新发现 | T-24 Sprint 3 复盘纪要缺失；`a82951b` 把合流复盘（PMO-020）标为 T-24，交付物错位 | `doc/05-其他/管理/` 无 Sprint 3 复盘文件；a82951b 文件清单 | T-24 |
| R34-05 | P2 | QA | 开放确认 | cats-mock 合流后回归报告缺失（docs/ 仅 2026-09 两份报告）；5 target + 脚本在库但无合流后执行记录 | `crates/cats-mock/docs/` 清单 | T-34 |
| R34-06 | P2 | DBA | 开放确认 | EXPLAIN 复核停留 v1.1（2026-09-19），T-23 要求 v1.2（53 SQL 对新 schema）未产出 | `CATs_T-04_SQL_EXPLAIN复核报告_v1.1.md` 头部日期 | T-23 |
| R34-07 | P2 | SRE | 开放确认 | Kafka 二期不完整：StatefulSet/topics/outbox 表在库，Debezium connector 部署与 outbox→topic e2e 缺 | `deploy/k3s/cats-kafka-statefulset.yaml` 在库；全树无 debezium 部署 | T-22 |
| R34-08 | P2 | QA+PMO | 新发现 | T-30 引用的 `scripts/e2e-mvp-full-flow.ps1`/`e2e-test.ps1` 在 HEAD 不存在且区间内无提交/删除历史——WBS 引用漂移；实际 e2e 覆盖在 `crates/*/tests` + m1-s0-smoke，需重新锚定 | HEAD find + git log 核验 | T-30 |
| R34-09 | P2 | SRE+架构师 | 新发现 | T-29/T-33 前提漂移：HEAD vercelserver 为纯静态 HTML mock（src/ 仅 html/css），未发现签发假 JWT 的 API mock，亦无 401 处理代码；WBS 描述与 HEAD 不符，执行前需复核前提 | `vercelserver/src/` 文件清单 + grep | T-29/T-33 |
| R34-10 | P2 | 架构师 | 开放确认 | `packages/tokens` 未抽取；token 唯一出处仍是 `apps/cats-client/src/lib/toon-tokens.css` | HEAD 无 packages/ 目录 | T-36 |
| R34-11 | P3 | PMO | 状态漂移 | T-17 实质达标（10 服务 readiness→/readyz + `SELECT 1` 真依赖检查 + 规则 18 通过）但 WBS 仍 ⬜ | `user-service/src/handlers.rs:242`；lint-compose 规则 18 输出 | T-17 |
| R34-12 | P3 | PMO | 新发现 | 文档头部漂移：UI/UX 设计书标题 v1.4 + 履历 v1.4 但头部「版本」字段 v1.3；错误码表 v1.1 头部「状态」仍为「评审前草稿（Sprint 1 末 9/27 前）」过期文本 | 两文件头部（HEAD） | 文档卫生 |
| R34-13 | P3 | QA | 新发现 | ignored 基线头部「审批」栏为空（待 Mavis 代签）；门禁不阻塞但治理签字不完整 | `deploy/ignored-count-baseline.yaml` 头部 + 门禁输出注 | T-16 |
| R34-14 | P3 | PMO | 新发现 | 5 对 patch-id 相同的重复 commit（10 条）：`a3dcdc0`=`4c3be8b` / `0889ec5`=`6d12d39` / `63fc789`=`456e82f` / `5b6ed74`=`ee1323c` / `668c615`=`56d7c32`；无功能影响，审计统计应按 patch-id 去重 | `git patch-id --stable` 逐对比对 | 审计口径 |
| R34-15 | P2 | SRE | 新发现 | 规则 19 提醒：12 个自建镜像 0 healthcheck，Dockerfile.runtime 无可用 HTTP 客户端——compose 层健康探测缺失（advisory，不阻塞） | lint-compose HEAD 复跑输出 | 后续加固 |
| R34-16 | P2 | PMO | 开放确认 | T-26 token 实际消耗未回收（WBS 仅估时） | WBS Sprint 3/4 无实际消耗记录 | T-26 |
| R34-17 | P3 | QA+PMO | 状态漂移 | T-35 svelte-check 状态未回填：PR #26 CI 全绿（含 ci-client svelte-check 步）推定已解决；本评审未本地重跑 npm，需 QA 复核确认 | `ci-client.yaml` L51-53；合流复盘 CI 记录 | T-35 |
| R34-18 | P1 | QA | 新发现 | **T-14 车道预警（非 HEAD 问题）**：工作树未提交 T-14 变更致 `e2e_t02.rs` 5 处行号漂移 → lint-ignored FAIL 15 项（5 新增+5 删除+5 挪位）；提交前必须 `--update-baseline` + 人工填 reason，否则 CI 红 | 脏树门禁复跑输出（HEAD 干净抽取 PASS） | T-14 前置 |
| R34-19 | P2 | QA | 开放确认 | cats-mock 无 openapi 契约文件，三方对齐未覆盖 mock 面 | `crates/cats-mock/` find 无 yaml/openapi | T-32 |

> 处置原则：本评审**不修代码**。P1 四条中 R34-01/02 为合流后遗留闭环项，R34-03/18 为 T-38/T-14 合入前置项——两条 WIP 车道合入前必须先处置，否则 CI 红。

---

## 4. 签字表（6 角色）

**真人到位率：0%（0/6）** —— 如实登记。目标 ≥60% 未达，按任务条款沿用**永久代签**（DEC-008）。授权：Sponsor 指令「推进到所有设计实施完毕后release」（2026-12-19，WBS Sprint 4 §0.1 / 合流复盘 §1 在案）。代签不豁免问题清单：§3 全部 19 条随签字生效，闭环责任落到对应角色。

| 角色 | 主审 commit 数 | 真人到位 | 签字人 | 日期 | 意见 |
|------|----------------|----------|--------|------|------|
| 架构师 Lead | 32 | 否（0%） | Hermes 代签 per DEC-008 | 2026-12-19 | 有条件通过（§2.1；R34-02/12 闭环 + T-38 契约核对） |
| SRE 平台 Lead | 43 | 否（0%） | Hermes 代签 per DEC-008 | 2026-12-19 | 有条件通过（§2.2；R34-03 先于 T-38 合入修复） |
| Rust Lead | 51 | 否（0%） | Hermes 代签 per DEC-008 | 2026-12-19 | 有条件通过（§2.3；R34-01 补齐 run_suite） |
| DBA Lead | 15 | 否（0%） | Hermes 代签 per DEC-008 | 2026-12-19 | 有条件通过（§2.4；R34-06 EXPLAIN v1.2） |
| QA Lead | 37 | 否（0%） | Hermes 代签 per DEC-008 | 2026-12-19 | 有条件通过（§2.5；R34-18 先于 T-14 合入处置） |
| PMO Lead | 83 | 否（0%） | Hermes 代签 per DEC-008 | 2026-12-19 | 有条件通过（§2.6；治理漂移项回填） |

**汇总**：261 commit 全量过审（附录 A 逐条归类）；6/6 角色代签生效；19 条问题在案（P1×4 / P2×10 / P3×5）；无冒用真人签字。

---

## 5. Ulysses 推翻通道

- Ulysses（Sponsor）可推翻本记录**任何一条**评审意见、问题定级或签字结论。
- 推翻即修订：在 §6 修订履历 **+1 行**（版本号递增，注明推翻条目与理由），并按需回溯修订受影响文档（守门 #1：不回溯改写历史叙事，只追加修订记录）。
- 真人到位后补签：真人评审到位率 ≥60% 时，可对本记录逐角色补签/改签，同样走修订履历 +1 行。

---

## 6. 修订履历

| 版本 | 日期 | 修订人 | 内容 |
|------|------|--------|------|
| v1.0 | 2026-12-19 | PMO Lead（Hermes 代签 per DEC-008，Sponsor 指令授权） | 首版：261 commit（9b97d6b..43fc995）6 角色评审 + 门禁实证复跑 + 19 条问题清单 + 代签如实登记（真人到位率 0%） |

---

## 附录 A：261 commit 逐条归类总表

> 顺序 = `git log` 逆时序；「主审角色」为域归类结果（多域 commit 取主域，协同角色见 §2）；merge 按被合分支域归类。全表 261 行，与 `git rev-list --count` 核验一致。

| # | commit | 日期 | 作者 | 主审角色 | 类型 | 主题 |
|---|--------|------|------|----------|------|------|
| 1 | `43fc995` | 2026-12-19 | Ulysses Leo Lee | PMO Lead | merge | Merge pull request #26 from UlyssesLeoLee/sync/dev-consolidation-20261219 |
| 2 | `658b8b6` | 2026-12-19 | Ulysses | QA Lead | commit | style(mock): 按 CI fmt diff 修 2 hunk — from_ref 长行折行 + import 重排 |
| 3 | `a82951b` | 2026-12-19 | Ulysses | PMO Lead | commit | docs(governance): T-24 合流复盘 + T-37 OI-1 关闭 + D-4/D-5/D-6 拍板记录 + 错误码表 v1.1 正本 |
| 4 | `9f9a3e0` | 2026-12-19 | Ulysses | 架构师 Lead | commit | docs(contract): T-21 错误码表 v1.1 + T-31 Mock 设计书清理 — 三方集合对齐落文档 |
| 5 | `ca67b56` | 2026-12-19 | Ulysses | QA Lead | commit | fix(mock): ULYS-135 测试适配 clippy 1.98 — 宏顶层调用 / from_ref / 数组化 / 清 unused import |
| 6 | `7a88bf8` | 2026-12-19 | Ulysses | 架构师 Lead | commit | feat(gate): T-25 错误码三方集合对齐 — lint-error-codes 扩展 proto↔openapi 一致性检查 |
| 7 | `f260c21` | 2026-12-19 | Ulysses | QA Lead | commit | fix(mock): 移除 err_with_msg 已清理 API 的 2 个测试 — 修 CI build 红（E0599） |
| 8 | `4f3a168` | 2026-12-19 | Ulysses | PMO Lead | commit | docs(reports): BRANCH-AUDIT-003 — dev 全域合流审计（26 ref / 5 合入 / 冲突与适配记录 / 验证状态） |
| 9 | `206a5b5` | 2026-12-19 | Ulysses | QA Lead | commit | fix(tests): 6 服务 healthz_route decode_chunked 改 while let — 修 clippy::while_let_loop (-D… |
| 10 | `f8adb4a` | 2026-12-19 | Ulysses | QA Lead | commit | style: 去除 3 测试文件 EOF 多余空行（CI fmt 第二轮剩余 diff） |
| 11 | `8c56666` | 2026-12-19 | Ulysses | QA Lead | commit | style: cargo fmt 1.98 全量格式化 4 文件（按 CI fmt 门禁 diff 精确应用） |
| 12 | `9c38bd8` | 2026-12-19 | Ulysses | PMO Lead | commit | docs(pmo): Sprint 4 WBS v1.0 (CATs-PMO-019) — dev 全域合流后 22 条任务 + Phase 0-4 |
| 13 | `69b1989` | 2026-12-19 | Ulysses | QA Lead | commit | fix(mock): ULYS-135 测试适配主线已清理 API — 移除 weak_passwords / translation_unit_schema 相关 3 测试 |
| 14 | `c129dee` | 2026-12-19 | Ulysses | 架构师 Lead | merge | merge(docs): translation-automation-gaps — 需求规格 v2.0 + 游戏本地化接口契约/表设计 |
| 15 | `c2c8572` | 2026-12-19 | Ulysses | 架构师 Lead | merge | merge(client): ULYS-154 复审修复 — icon 资源补全 + unused import 清理 |
| 16 | `2d82bd8` | 2026-12-19 | Ulysses | QA Lead | merge | merge(mock): ULYS-135 — cats-mock UT/IT/ST 整体回归测试脚本 |
| 17 | `13d9c10` | 2026-12-19 | Ulysses | SRE 平台 Lead | merge | merge(gate): wbs-selfcheck-drift — T-18 自检脚本规则清单漂移守卫 |
| 18 | `e17eb91` | 2026-12-19 | Ulysses | DBA Lead | merge | merge(db): chore-db-pool-timeout — PgPool 采集超时放宽 + idle/lifetime 上限 (9 服务) |
| 19 | `6516afa` | 2026-12-10 | Ulysses | 架构师 Lead | merge | merge(client): 美漫 3 渲 2 全域换肤 —— 主题层 + 应用外壳 + 全 6 页 + 两道新门禁 + 设计书 v1.3 |
| 20 | `9a5cd6f` | 2026-12-10 | Ulysses | 架构师 Lead | commit | fix(client): 必填星号对比度 —— 危险色文字改用压暗变体 |
| 21 | `b9b7b12` | 2026-12-10 | Ulysses | 架构师 Lead | commit | feat(client): 术语库页换肤 —— 全走 --toon-* 主题层 |
| 22 | `d53d039` | 2026-12-10 | Ulysses | 架构师 Lead | commit | feat(client): TM 浏览页换肤为美漫 3 渲 2 —— 相似度色改走 --toon-* 状态类 |
| 23 | `bd07c3e` | 2026-12-10 | Ulysses | 架构师 Lead | commit | feat(client): 翻译页换肤 —— 三栏工作台改美漫 3 渲 2, 状态色改走 --toon-* 状态类 |
| 24 | `5299b5d` | 2026-12-10 | Ulysses | QA Lead | commit | fix(client): 换肤门禁探测器误报 —— 具名色词边界（grayscale 被当成 gray） |
| 25 | `6b15144` | 2026-12-10 | Ulysses | QA Lead | commit | test(client): 美漫 3 渲 2 · 2D 界面验收探针（界面六要素 → 可判定断言） |
| 26 | `e4c7370` | 2026-12-10 | Ulysses | 架构师 Lead | commit | feat(client): 美漫 3 渲 2 全域换肤 —— 主题层 + 应用外壳 + 三页 + 换肤门禁 + 设计书 v1.3 |
| 27 | `8672d23` | 2026-12-03 | Ulysses | 架构师 Lead | merge | merge(client): 美漫 3 渲 2 的 3D 空间视口 + 客户端 CI + UI/UX 设计书 v1.2 |
| 28 | `52917ce` | 2026-12-03 | Ulysses | 架构师 Lead | commit | docs(ui): UI/UX 设计书升 v1.2 —— §2.5 美漫 3 渲 2 视觉规范 + §7.4 三渲2 token |
| 29 | `d3e0636` | 2026-12-03 | Ulysses | SRE 平台 Lead | commit | ci(client): 新增客户端 CI（此前 8 个 workflow 全是 Rust 后端，前端零覆盖） |
| 30 | `f200963` | 2026-12-03 | Ulysses | 架构师 Lead | commit | fix(client): 修 hash 路由前缀与 query 丢失 —— 客户端导航此前从未生效 |
| 31 | `c4ed089` | 2026-12-03 | Ulysses | 架构师 Lead | commit | feat(client): 美漫 3 渲 2 的 3D 空间视口（三段色阶 + 屏幕像素制描边 + 网点纸底 + 漫画分格）+ 验收探针 |
| 32 | `07bb379` | 2026-10-25 | Ulysses | SRE 平台 Lead | commit | feat(gate): T-18 自检脚本补规则清单漂移守卫 —— 新规则未被自证时不再假绿 |
| 33 | `d422a66` | 2026-10-25 | Ulysses | PMO Lead | commit | docs(pmo): WBS Sprint 3 回填执行结果 —— 6 车道 7 任务落地 + 8 条执行期新工单 (T-25..T-32) |
| 34 | `d1a5598` | 2026-10-25 | Ulysses | SRE 平台 Lead | commit | ci(gate): 接入 T-18 门禁自证审计；刷新自检报告的 lint-compose.py 指纹（dev 已并入 T-19 改动） |
| 35 | `fe932c0` | 2026-10-25 | Ulysses | SRE 平台 Lead | merge | merge(wbs): 车道 C — T-18 lint-compose 规则自证审计（18/18 自证通过 + 8/8 覆盖验证 + 扫描器失效注入） |
| 36 | `f630f5c` | 2026-10-25 | Ulysses | SRE 平台 Lead | commit | feat(gate): T-18 lint-compose 规则自证审计 + 自检脚本 |
| 37 | `c609463` | 2026-10-25 | Ulysses | QA Lead | commit | chore(gate): T-16 基线登记 audit-service /readyz 的 1 处 #[ignore]（车道 E 随 T-15 引入） |
| 38 | `ea81689` | 2026-10-25 | Ulysses | QA Lead | merge | merge(wbs): 车道 E — T-15 补齐 audit /readyz 与 6 边缘服务 /healthz 的请求级用例 |
| 39 | `a67d6ec` | 2026-10-25 | Ulysses | QA Lead | commit | test(e2e): T-15 补齐零覆盖路由的请求级用例 |
| 40 | `eb0189b` | 2026-10-25 | Ulysses | 架构师 Lead | merge | merge(wbs): 车道 F — T-12 POST /tasks 统一 201 + T-13 错误码计数订正（28 行 / 27 唯一） |
| 41 | `e049b0a` | 2026-10-25 | Ulysses | 架构师 Lead | commit | docs(api): 错误码计数订正 —— 28 行 / 27 条唯一 |
| 42 | `90ba2c2` | 2026-10-25 | Ulysses | 架构师 Lead | commit | fix(api): POST /tasks 状态码 202 -> 201 + /healthz path 级 servers |
| 43 | `4761edf` | 2026-10-25 | Ulysses | SRE 平台 Lead | commit | ci(gate): 接入 T-11 错误码漂移门禁 + T-16 #[ignore] 计数门禁；订正 lint-compose 属性宏示例的过期引用 |
| 44 | `c053422` | 2026-10-25 | Ulysses | QA Lead | merge | merge(wbs): 车道 B — T-16 #[ignore] 计数门禁（新增/删除/挪位三向判定） |
| 45 | `096f18b` | 2026-10-25 | Ulysses | QA Lead | commit | feat(gate): T-16 #[ignore] 计数门禁（新增/删除/挪位三向判定） |
| 46 | `5b25605` | 2026-10-25 | Ulysses | 架构师 Lead | merge | merge(wbs): 车道 A — T-11 错误码双向例外表 + 枚举外漂移门禁 |
| 47 | `35ac2cc` | 2026-10-25 | Ulysses | 架构师 Lead | commit | feat(gate): T-11 错误码双向例外表 + 枚举外漂移门禁 |
| 48 | `3fa88e9` | 2026-10-25 | Ulysses | Rust Lead | merge | merge(wbs): 车道 D — T-19 m1-s0-smoke 移除只存在于测试里的 /healthz 死装配 |
| 49 | `ea0e588` | 2026-10-25 | Ulysses | QA Lead | commit | chore(m1-s0-smoke): T-19 移除只存在于测试里的 /healthz 死装配 |
| 50 | `c66f960` | 2026-10-25 | Ulysses | PMO Lead | commit | docs(pmo): CATs WBS Sprint 3 任务级跟踪 v1.0 (CATs-PMO-018) — 14 任务 / Phase 0-4 / 5 域 Lead 估时… |
| 51 | `90ec6fa` | 2026-10-21 | Ulysses | DBA Lead | commit | chore(db): 放宽 PgPool 采集超时并补 idle/lifetime 上限（9 个服务） |
| 52 | `c8db04b` | 2026-10-16 | Ulysses | DBA Lead | merge | Merge branch 'archive/mvp-final-data' into dev |
| 53 | `a177588` | 2026-10-16 | Ulysses | Rust Lead | merge | Merge branch 'archive/mvp-final-aigw' into dev |
| 54 | `55f0bd8` | 2026-10-16 | Ulysses | SRE 平台 Lead | merge | Merge branch 'archive/mvp-final-sre' into dev |
| 55 | `c1853cd` | 2026-10-16 | Ulysses | QA Lead | merge | Merge branch 'archive/mvp-final-review' into dev |
| 56 | `529e7a2` | 2026-10-16 | Ulysses | Rust Lead | merge | Merge branch 'archive/mvp-final-backend' into dev |
| 57 | `6b0db7c` | 2026-10-16 | Ulysses | PMO Lead | merge | Merge branch 'archive/mvp-final-docs' into dev |
| 58 | `926e8f7` | 2026-10-16 | Ulysses | PMO Lead | merge | Merge branch 'archive/mvp-docs' into dev |
| 59 | `91bbdea` | 2026-10-16 | Ulysses | SRE 平台 Lead | merge | Merge branch 'archive/mvp-sre' into dev |
| 60 | `810cc6f` | 2026-10-15 | Ulysses | PMO Lead | merge | Merge branch 'dev' of https://github.com/UlyssesLeoLee/CATs into dev |
| 61 | `d15ee4f` | 2026-10-14 | Ulysses | PMO Lead | merge | Merge branch 'feat/e2e-real-pg' into dev |
| 62 | `1ffbd6d` | 2026-10-07 | Ulysses Leo Lee | PMO Lead | merge | integrate: 24 (#24) |
| 63 | `30d6eea` | 2026-10-07 | Ulysses | Rust Lead | commit | fix(e2e): §4.1y 的鉴权改造自己炸了 e2e —— 补身份头，不改生产代码 |
| 64 | `27542f7` | 2026-10-07 | Ulysses | PMO Lead | commit | feat(lint): 规则 19 —— compose healthcheck 不得依赖运行时镜像里没有的程序 |
| 65 | `92199db` | 2026-10-07 | Ulysses | SRE 平台 Lead | commit | ci(fix): push 事件的 docker build 因 Harbor 凭据不存在而恒红 |
| 66 | `87da354` | 2026-10-07 | Ulysses | Rust Lead | commit | feat(probe): 7 个服务补 /readyz + audit/worker 收敛到共享形状 + lint 规则 18 |
| 67 | `3b271e1` | 2026-10-07 | Ulysses | Rust Lead | commit | feat(probe): 就绪探针统一形状 + user-service 补 /readyz 并把 k3s 探针指向它 |
| 68 | `bcdea21` | 2026-10-07 | Ulysses | QA Lead | commit | test(authz): 补 JWT→header→RBAC 跨 crate 接缝的往返测试（变异 5/5） |
| 69 | `23f864f` | 2026-10-07 | Ulysses | PMO Lead | commit | fix(edge): k3s 生产边缘补鉴权 + /v1/users 路由错指 + 门禁改为全仓发现 |
| 70 | `5dd8010` | 2026-10-07 | Ulysses | Rust Lead | commit | feat(authz): 统一凭据契约到 X-Cats-* + envoy 边缘验签 + user-service 补鉴权 |
| 71 | `30bd012` | 2026-10-07 | Ulysses | QA Lead | commit | test(report): 4 条路由收敛到 configure_routes + 9 个请求级用例（不需真 PG） |
| 72 | `49acf2c` | 2026-10-07 | Ulysses Leo Lee | PMO Lead | merge | fix(worker,audit): 修 worker-service 授权绕过 + 就绪探针说谎 (#23) |
| 73 | `72776a1` | 2026-10-07 | Ulysses | Rust Lead | commit | fix(worker,audit): 修 worker-service 的授权绕过 + 就绪探针说谎，并加第 15 条门禁 |
| 74 | `377de66` | 2026-10-07 | Ulysses Leo Lee | PMO Lead | merge | integrate: 复活 CI + healthz 统一 + 门禁 10~14 (#19) |
| 75 | `6d42029` | 2026-10-07 | Ulysses | Rust Lead | commit | refactor(user,project,file,notification): 四个 crate 的路由表收敛到生产那一张 |
| 76 | `23fa6d6` | 2026-10-07 | Ulysses | Rust Lead | commit | refactor(auth-service): 5 条路由收敛到 handlers::configure_routes，17 个用例挂上生产表 |
| 77 | `5681ac3` | 2026-10-07 | Ulysses | Rust Lead | commit | refactor(task-service): 测试挂上生产那张路由表，结束"两份表"的潜伏假绿 |
| 78 | `0173585` | 2026-10-07 | Ulysses | 架构师 Lead | commit | fix(openapi): auth 三端点 schema 对不上实现 + 订正一条我自己写错的结论 |
| 79 | `3bf8340` | 2026-10-07 | Ulysses | PMO Lead | commit | fix(k3s,doc): 8 个 Deployment 的 readiness 打在根本不存在的 /readyz 上；加规则 13/14 |
| 80 | `7f18b98` | 2026-10-07 | Ulysses | SRE 平台 Lead | commit | fix(lint): 规则 10 一直在检查 17/18 个**别的** crate 的代码，另加规则 12 对拍 openapi |
| 81 | `d695578` | 2026-10-07 | Ulysses | PMO Lead | commit | docs(openapi,design): 把 healthz 形状统一同步到规格与模块设计书 |
| 82 | `d106a02` | 2026-10-07 | Ulysses | SRE 平台 Lead | commit | fix(e2e): 修 680cca8 打红的 healthz e2e 断言，并堵上两个让它藏了这么久的洞 |
| 83 | `680cca8` | 2026-10-07 | Ulysses | SRE 平台 Lead | commit | feat(healthz,bff): healthz 统一到唯一形状 + lint 规则 10 + cats-bff 删 447 行死链并让测试挂上真跑的那张表 |
| 84 | `4d5ba24` | 2026-10-06 | Ulysses | Rust Lead | commit | fix(bff,ai-gateway): 两条假绿 —— 重复注册的 /healthz 与只测非生产路由的 13 个用例 |
| 85 | `b8e1c93` | 2026-10-06 | Ulysses | QA Lead | commit | chore(cleanup): 收掉 §4.1j 留下的三处遗留 |
| 86 | `48cdcae` | 2026-10-06 | Ulysses | PMO Lead | merge | merge: 并入 integrate/ci-revival-dev-ff（含 PR #22 的合并点 848bf0f） |
| 87 | `289bb29` | 2026-10-06 | Ulysses | PMO Lead | commit | feat(lint): 新增规则 9 —— 把"零引用 pub 函数"变成常设门禁 |
| 88 | `848bf0f` | 2026-10-06 | Ulysses Leo Lee | PMO Lead | merge | merge: #22 死代码清零 + 2 个 bug 修复 + Dockerfile 编译层回退 (#22) |
| 89 | `3bfb3ba` | 2026-10-06 | Ulysses | PMO Lead | commit | docs(ci): 补上撤回的 CI 实测验证，并订正"缓存长期是冷的"这句过头表述 |
| 90 | `8fbc141` | 2026-10-05 | Ulysses | QA Lead | commit | chore(deadcode): 清掉 22 个零引用 pub 函数（20 删 + 2 接线），并修掉 2 个真 bug |
| 91 | `5650757` | 2026-10-05 | Ulysses | PMO Lead | commit | revert(ci): 回退 Dockerfile 的 --workspace 改写，理由是收益无法兑现 |
| 92 | `a63ddac` | 2026-10-05 | Ulysses | PMO Lead | commit | docs(ci): 撤回一个我自己下的错误结论，并订正 Dockerfile 里的失实论据 |
| 93 | `151c160` | 2026-10-05 | Ulysses | Rust Lead | commit | fix(task-service,audit-service): 消除重复路由表 + 删掉从未启用的第二条迁移路径 |
| 94 | `14ec1b5` | 2026-10-05 | Ulysses | SRE 平台 Lead | commit | ci: matrix 补 cats-ai-gateway + lint 规则 8 防「能跑但没镜像」漂移 |
| 95 | `9f745e5` | 2026-10-05 | Ulysses | SRE 平台 Lead | commit | ci: docker 构建层与 CRATE_NAME 解耦 + 修 artifact glob 只抓到 2/18 个二进制 |
| 96 | `4d988f5` | 2026-10-05 | Ulysses | QA Lead | commit | test(cats-bff): routes.rs 首次拿到运行时覆盖（13 用例，不需要 Docker） |
| 97 | `d7c5e54` | 2026-10-05 | Ulysses | Rust Lead | commit | chore(orphan): 删 6 个零引用/被取代的孤儿文件，5 crate/255 行 → 1 crate/75 行 |
| 98 | `2612e1a` | 2026-10-05 | Ulysses | PMO Lead | commit | docs(backend): cats-bff 全部接完，orphan 降到 5 crate / 255 行（§4.1e） |
| 99 | `0606ca2` | 2026-10-05 | Ulysses | Rust Lead | commit | feat(cats-bff): 接线第 2+3 步，orphan 清零（grpc_clients + routes） |
| 100 | `ab3524e` | 2026-10-05 | Ulysses | PMO Lead | commit | docs(backend): 撤回 lint 假账与被高估 7 倍的孤儿数字（§4.1c / §4.1d） |
| 101 | `5149a4a` | 2026-10-05 | Ulysses | Rust Lead | commit | feat(cats-bff): 接线第 1 步 —— upstream_passthrough 进入编译 |
| 102 | `fa21e89` | 2026-10-05 | Ulysses | SRE 平台 Lead | commit | fix(ci): 触发条件加 feat/**、去掉 pull_request 的 base 过滤 |
| 103 | `09c4ddf` | 2026-10-05 | Ulysses | Rust Lead | commit | fix(rbac): require_roles 让 Forbidden 优先于 Unauthenticated |
| 104 | `aff8f90` | 2026-10-05 | Ulysses | PMO Lead | commit | docs(backend): 补 §4.1b — audit-service 接线结果与两条被打脸的断言 |
| 105 | `f4e0462` | 2026-10-05 | Ulysses | Rust Lead | commit | fix(clippy): 清掉 CI 从未跑过而积累的 6 处 lint 债 |
| 106 | `8b7a675` | 2026-10-05 | Ulysses | Rust Lead | commit | style: cargo fmt --all 清掉 20 个文件的格式债（含此前几个 commit 的） |
| 107 | `18c577c` | 2026-10-05 | Ulysses | DBA Lead | commit | feat(audit): 接线孤儿代码，服务第一次有了业务端点 |
| 108 | `74efd09` | 2026-10-05 | Ulysses | PMO Lead | commit | docs(backend): 逐 crate 核对剩余 6 个 state.rs，指出 audit-service 是下一块合理阵地 |
| 109 | `193c3f3` | 2026-10-05 | Ulysses | PMO Lead | commit | docs(backend): v0.4 补 CI 5 次实证 + healthz 修复记录，修掉一个我自己写错的陈述 |
| 110 | `6eb069b` | 2026-10-05 | Ulysses | Rust Lead | commit | fix(services): 10 处 /healthz 不再自报 "cats-common" |
| 111 | `3d8f96b` | 2026-10-05 | Ulysses | SRE 平台 Lead | commit | ci: 覆盖率上传失败不该让整条流水线变红 |
| 112 | `4a2b319` | 2026-10-05 | Ulysses | QA Lead | commit | test(translation-core): 4 个 gRPC RPC 走真实线路的集成测试 |
| 113 | `481618c` | 2026-10-04 | Ulysses | PMO Lead | commit | chore: 移除误提交的临时 commit message 文件 |
| 114 | `86c5007` | 2026-10-04 | Ulysses | Rust Lead | commit | feat(services): 接线 4 个 crate，约 1450 行从「写在磁盘上」变成「真的在编译」 |
| 115 | `49a09da` | 2026-10-04 | Ulysses | PMO Lead | commit | docs(backend): 补 CI run 37157912198 实证（4/4 绿，含 lint 步骤） |
| 116 | `5a9a74a` | 2026-10-04 | Ulysses | SRE 平台 Lead | commit | fix(deploy): translation-core 实际监听 8090 而全链路指着 50051（🔴 P0） |
| 117 | `62271d2` | 2026-10-04 | Ulysses | SRE 平台 Lead | commit | ci(deploy): 加 compose/envoy 静态不变量检查，挡住已修的 12 处缺陷退化 |
| 118 | `cbccd2e` | 2026-10-04 | Ulysses | PMO Lead | commit | fix(deploy): 启动脚本预检陈旧 PG 卷，让失败自解释 |
| 119 | `ff9c138` | 2026-10-04 | Ulysses | PMO Lead | commit | docs: 关闭 docker compose P0，附 12 处缺陷与 43/0 实证 |
| 120 | `9cb6894` | 2026-10-04 | Ulysses | PMO Lead | commit | docs: 把 ai-gateway / cats-bff / envoy 三处缺陷与陈旧卷问题补进缺陷清单 |
| 121 | `06c3ebe` | 2026-10-04 | Ulysses | PMO Lead | commit | fix(deploy): ai-gateway 跑的是 cats-bff、cats-bff 变量名错、envoy 配置无效 |
| 122 | `be9c097` | 2026-10-04 | Ulysses | PMO Lead | commit | fix(deploy): Dockerfile.runtime 缺 protoc + `\| tail` 吃掉退出码 |
| 123 | `cb2689e` | 2026-10-04 | Ulysses | PMO Lead | commit | docs(runbook): 标注 MVP_BACKEND_RUNBOOK 的手工步骤已不可照做 |
| 124 | `045cee2` | 2026-10-04 | Ulysses | PMO Lead | commit | fix(deploy): Dockerfile.runtime 一行挤两条指令 + 重写 mvp-backend-up.sh |
| 125 | `9457878` | 2026-10-04 | Ulysses | SRE 平台 Lead | commit | fix(audit-service,deploy): audit migration 从未在空库跑过 + compose 6 处缺陷 |
| 126 | `18e8fa3` | 2026-10-03 | Ulysses | PMO Lead | commit | docs: 用最终 run 的实测数字坐实 43 / 487 / 54 |
| 127 | `29b3739` | 2026-10-03 | Ulysses | PMO Lead | commit | docs: 出 BACKEND_STATUS_v0.3，显式撤回 v0.2 的两处"从未执行" |
| 128 | `958397b` | 2026-10-03 | Ulysses | Rust Lead | commit | fix(task-service): smoke_timeout_helper 改用 tokio 虚拟时间，消除 flaky |
| 129 | `762537b` | 2026-10-03 | Ulysses | PMO Lead | commit | docs: 全仓 app_data 漂移审计——同类隐患已清零 |
| 130 | `ca64383` | 2026-10-03 | Ulysses | PMO Lead | commit | docs: 记录 PMO Lead 权限问题的拍板结论 |
| 131 | `5ebd9c1` | 2026-10-03 | Ulysses | PMO Lead | commit | docs: 订正 45 的口径为 43 + 2，并记下验证手段自身的失误 |
| 132 | `ca8cef2` | 2026-10-03 | Ulysses | QA Lead | commit | test(auth): 解除两个纯静态源码断言的 #[ignore] |
| 133 | `ca714fc` | 2026-10-03 | Ulysses | PMO Lead | commit | docs: _FINDINGS.md 移到 deploy/E2E_FINDINGS_v1.0.md |
| 134 | `62c294e` | 2026-10-03 | Ulysses | Rust Lead | commit | fix(e2e): file/notification 补 rbac_data + 认证头，45 个 e2e 全部首次转绿 |
| 135 | `55d5961` | 2026-10-03 | Ulysses | SRE 平台 Lead | commit | fix(e2e): 修 CI 缺 pgvector + 删死代码步骤 + project e2e 角色改 Sponsor |
| 136 | `f33c120` | 2026-10-03 | Ulysses | SRE 平台 Lead | commit | fix(ci): move the DB-backed e2e into a Linux-only job |
| 137 | `291a4ef` | 2026-10-03 | Ulysses | Rust Lead | commit | fix(project-service): move an auth header out of a multi-line .uri( call |
| 138 | `52409b8` | 2026-10-03 | Ulysses | SRE 平台 Lead | commit | fix(ci): drop the illegal if: under services.postgres |
| 139 | `136d4db` | 2026-10-03 | Ulysses | SRE 平台 Lead | commit | fix(migrations,e2e): make five services initialise on an empty database |
| 140 | `dc50db7` | 2026-10-03 | Ulysses | PMO Lead | commit | docs(honesty): v0.2.2 -- record the re-verification, fix a miscount |
| 141 | `53a87d0` | 2026-10-03 | Ulysses | PMO Lead | commit | docs(honesty): retract two overstatements in the v0.2 first draft |
| 142 | `682dd67` | 2026-10-03 | Ulysses | SRE 平台 Lead | commit | fix(task-service): un-gate the constructor main.rs actually calls |
| 143 | `55242e5` | 2026-10-03 | Ulysses | PMO Lead | commit | fix(docker): copy the proto tree into the build stage |
| 144 | `3bd41d0` | 2026-10-03 | Ulysses | PMO Lead | commit | docs(honesty): record that CI does not cover the Tauri client at all |
| 145 | `38281e5` | 2026-10-03 | Ulysses | PMO Lead | commit | docs(honesty): correct three documents that overstated build state |
| 146 | `5a3dc6b` | 2026-10-03 | Ulysses | SRE 平台 Lead | commit | fix(ci): parse protos from the workspace root in ci-proto-check |
| 147 | `6d009c0` | 2026-10-03 | Ulysses | SRE 平台 Lead | commit | fix(ci): make ci-proto-check parseable by GitHub |
| 148 | `151ddff` | 2026-10-03 | Ulysses | Rust Lead | commit | fix(cats-bff): resolve the module ambiguity that broke every CI job |
| 149 | `448559a` | 2026-10-03 | Ulysses | PMO Lead | merge | merge: integrate/mvp-additive — feat/mvp-final-* 独有的 81 个纯新增文件 |
| 150 | `e1e7dda` | 2026-10-03 | Ulysses | PMO Lead | merge | merge: integrate/app-prs — cats-ai-gateway 全修 + auth/notification/report/file/task/audit… |
| 151 | `d725ffa` | 2026-10-03 | Ulysses | PMO Lead | merge | merge: fix/aigw-test-sync 第五轮 — workspace 剩余 clippy lint 清理 + report-service RBAC 越权测试修正 |
| 152 | `7144cf6` | 2026-10-03 | Ulysses | Rust Lead | commit | fix(workspace): clear the remaining clippy lints and a second RBAC privilege-escalation … |
| 153 | `d15ca69` | 2026-10-03 | Ulysses | PMO Lead | merge | merge: fix/aigw-test-sync 第四轮 — RBAC 拒绝测试的错误码字符串修正 |
| 154 | `85fcf6a` | 2026-10-03 | Ulysses | Rust Lead | commit | fix(notification-service): assert the real error code in the RBAC denial test |
| 155 | `ae1f59e` | 2026-10-02 | Ulysses | PMO Lead | merge | merge: fix/aigw-test-sync 第三轮 — file-service unused import + notification RBAC 测试修正 |
| 156 | `5e66094` | 2026-10-02 | Ulysses | Rust Lead | commit | fix(notification-service): correct an RBAC test that demanded a privilege escalation |
| 157 | `b6d2be4` | 2026-10-02 | Ulysses | Rust Lead | commit | fix(file-service): drop unused ListFilesQuery import |
| 158 | `08fe9f9` | 2026-10-02 | Ulysses | PMO Lead | merge | merge: fix/aigw-test-sync 第二轮 — clippy 最后 2 个 lint + 26 个 DB 依赖 e2e 改 #[ignore] |
| 159 | `b951dc7` | 2026-10-02 | Ulysses | QA Lead | commit | fix(workspace): clear the last clippy lints and make every DB-backed e2e test skip in CI… |
| 160 | `01b6125` | 2026-10-02 | Ulysses | PMO Lead | merge | merge: fix/aigw-test-sync — cats-ai-gateway + auth-service 编译与测试修复 |
| 161 | `dc05f44` | 2026-10-02 | Ulysses | Rust Lead | commit | fix(auth-service): repair tests, and stop the DB-dependent e2e files from failing every … |
| 162 | `4e61e3b` | 2026-10-02 | Ulysses | QA Lead | commit | fix(cats-ai-gateway): make the crate compile, pass clippy and pass all tests |
| 163 | `5ba49d6` | 2026-10-02 | Ulysses | PMO Lead | commit | fix(lock): regenerate Cargo.lock so the --locked CI jobs can run |
| 164 | `90a5871` | 2026-10-02 | Ulysses | PMO Lead | commit | fix(lock): regenerate Cargo.lock for the merged dependency set |
| 165 | `68fe10b` | 2026-10-02 | Ulysses | QA Lead | commit | feat(mvp): restore 81 files that exist only on feat/mvp-final-* |
| 166 | `dd44bc2` | 2026-10-02 | Ulysses | SRE 平台 Lead | commit | fix(ci,helm): make ci-helm-lint actually able to pass, and cover all 18 charts |
| 167 | `498c444` | 2026-10-02 | Ulysses | QA Lead | commit | style: cargo fmt --all (49 files, makes ci-rust-fmt green) |
| 168 | `0c99bfb` | 2026-10-02 | Ulysses | PMO Lead | merge | integrate: merge origin/docs/claude-md-anomaly-report |
| 169 | `36859b5` | 2026-10-02 | Ulysses | PMO Lead | merge | integrate: merge origin/merge/ulys-125-rbac-fixes |
| 170 | `1c1e2bb` | 2026-10-02 | Ulysses | PMO Lead | merge | integrate: merge origin/agent/minimaxm3/ulys-149 |
| 171 | `0905ebb` | 2026-10-02 | Ulysses | SRE 平台 Lead | commit | fix(ci): trigger ci-docker-build on dev like the other 7 workflows |
| 172 | `7e765dd` | 2026-10-02 | Ulysses | PMO Lead | merge | integrate: revive CI (.github/workflows) + 5 CI fixes + cats-mock clippy |
| 173 | `05992df` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | merge | merge: ULYS-125 workspace cargo check 收尾修复 (per 9/25 '推进到完成') |
| 174 | `e30a257` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | QA Lead | commit | fix(workspace): 3 收尾修复 — owner_user_id 从 JWT + include_str 路径 + AI GW mock fixture |
| 175 | `3fbb22b` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | merge | merge: ULYS-125 全部 7 子任务修复集成 (per cf3de69f 9/21+9/23 复审 + Ulysses 9/25 拍板) |
| 176 | `5bfcb14` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | fix(security): ULYS-151 SSE 首帧 + ULYS-153 report + audit RBAC 集成 |
| 177 | `75b7893` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | fix(security): ULYS-152 file + notification 全部 handlers 挂 RBAC (5+4 endpoint) |
| 178 | `8a9980c` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | fix(security): ULYS-149 第二层缺口 — auth Claims 加 roles 字段 + login 注入 + ULYS-152 upload_file… |
| 179 | `a4fc167` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(slices): ULYS-125 4 切片 spec — 派 4 sub-agent 并行修复 RBAC 横切缺口 |
| 180 | `86b2f9a` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | fix(security): ULYS-150 RBAC 实际挂在 project-service endpoint + ULYS-149 PR #12 cherry-pick… |
| 181 | `2de2467` | 2026-09-25 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | commit | fix(cats-client): ULYS-154 复审优化 — 补全 icon 资源 + 消 unused import 警告 |
| 182 | `ee1323c` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | commit | feat(cats-client): ULYS-154 切片 D — 客户端 UI 深度功能落地 |
| 183 | `456e82f` | 2026-09-23 | 架构师(Mavis 接手 agent per DEC-008) | QA Lead | commit | test(cats-bff): add explicit coverage for token missing token_type field |
| 184 | `6d12d39` | 2026-09-23 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | fix(cats-bff): reject refresh tokens on protected endpoints (PR #12 review follow-up) |
| 185 | `4c3be8b` | 2026-09-23 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | fix(cats-bff): verify JWT signature instead of trusting decoded payload (ULYS-149) |
| 186 | `63fc789` | 2026-09-23 | 架构师(Mavis 接手 agent per DEC-008) | QA Lead | commit | test(cats-bff): add explicit coverage for token missing token_type field |
| 187 | `0889ec5` | 2026-09-23 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | fix(cats-bff): reject refresh tokens on protected endpoints (PR #12 review follow-up) |
| 188 | `a3dcdc0` | 2026-09-23 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | fix(cats-bff): verify JWT signature instead of trusting decoded payload (ULYS-149) |
| 189 | `73a27b7` | 2026-09-22 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(reports): add CLAUDE.md anomaly report for Multica platform support |
| 190 | `c9393a0` | 2026-09-22 | 架构师(Mavis 接手 agent per DEC-008) | QA Lead | commit | fix(cats-mock): resolve clippy -D warnings violations (workspace clean) |
| 191 | `48a22d9` | 2026-09-22 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | fix(ci): authenticate arduino/setup-protoc to avoid shared-runner-IP rate limit |
| 192 | `1f66bc2` | 2026-09-22 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | fix(ci): remove -fuse-ld=lld override for aarch64 cross-compile target |
| 193 | `12ad774` | 2026-09-22 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | fix(ci): switch Linux linker from raw rust-lld to cc + -fuse-ld=lld |
| 194 | `435301b` | 2026-09-22 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | fix(ci): install protoc before Rust build/test/clippy jobs |
| 195 | `ba7ce6a` | 2026-09-22 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | fix(ci): correct develop -> dev branch name in workflow triggers |
| 196 | `8c5356c` | 2026-09-22 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | fix(ci): move workflows to .github/workflows and correct dev branch trigger |
| 197 | `5b6ed74` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | commit | feat(cats-client): ULYS-154 切片 D — 客户端 UI 深度功能落地 |
| 198 | `9346087` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | merge | merge: 切片 C report + audit (ULYS-153) — 聚合查询 + 真实 Kafka consumer |
| 199 | `7028224` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | merge | merge: 切片 B-3+B-4 file + notification (ULYS-152) — 4+3 endpoint |
| 200 | `d907c23` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | merge | merge: 切片 B-2 task-service (ULYS-151) — 7 endpoint + SSE |
| 201 | `b50b9f3` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | merge | merge: 切片 A cats-bff (ULYS-149) — 8 endpoint 业务串通 |
| 202 | `a38d441` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(bff): ULYS-149 cats-bff 8 业务 endpoint 串通 |
| 203 | `bb3f957` | 2026-09-21 | multica-agent | DBA Lead | commit | feat(task-service): ULYS-151 切片 B-2 task-service 业务 + SSE 进度推送 |
| 204 | `1a6b79a` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(slice C): ULYS-153 report-service 聚合查询 + audit-service 真实 Kafka consumer |
| 205 | `002b428` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | DBA Lead | commit | feat(file,notification): ULYS-152 切片 B-3+B-4 业务落地 (4+3 endpoints) |
| 206 | `cb6fb61` | 2026-09-21 | 架构师(Mavis 接手 agent per DEC-008) | DBA Lead | commit | feat(project-service): ULYS-150 切片 B-1 — 5 endpoint 业务实现 + project_db 迁移 |
| 207 | `7488715` | 2026-09-20 | 架构师(Mavis 接手 agent per DEC-008) | QA Lead | commit | feat(mock): cats-mock 整体回归测试脚本落地 — 完善 UT/IT/ST 各流程测试脚本并进行整体回归测试 (per ULYS-135 任务要求) |
| 208 | `7fa9c7e` | 2026-09-20 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(slices): ULYS-125 切片 A-E 实施 spec (7 文件) |
| 209 | `0b60c61` | 2026-09-20 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(audit): ULYS-125 CATs 功能点现状审计 v1.0 |
| 210 | `28f0afb` | 2026-09-20 | MinimaxM3 | SRE 平台 Lead | commit | deploy(vercelserver): ULYS-110 第七轮 — Vercel 测试服务器独立可复用部署套件 (vercelserver/) |
| 211 | `b6d19db` | 2026-09-20 | MinimaxM3 | SRE 平台 Lead | commit | deploy(web-console-mock): ULYS-110 — 后台管理 mock preview (1 页静态 HTML, 满足本轮截图验收) |
| 212 | `07bb918` | 2026-09-20 | MinimaxM3 | 架构师 Lead | commit | fix(cats-client): ULYS-110 — App.svelte 用本地 $state + navVersion {#key} 绕开 Svelte 5 produ… |
| 213 | `c0e99b0` | 2026-09-20 | MinimaxM3 | SRE 平台 Lead | commit | deploy(vercel): ULYS-110 — cats-client Vercel 静态预览配置就绪 (诚实披露: 后端二进制 + Next.js 控制台仍待) |
| 214 | `df6eed2` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(review): DDD Review M1 Sprint2 100% Final - 50 commit 全过 + MVP 9/9 验收 |
| 215 | `5b0bb9a` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | QA Lead | commit | test(aigw): 集成 4 件套 (routing 4 provider + fallback 顺序 + quota 超限 + compliance Local 拒云端 … |
| 216 | `d79f494` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | QA Lead | commit | test(mock): 5 scripts + 7 fixtures + MVP_REGRESSION_REPORT_v1.0 + 测试矩阵 CSV (35 case pass) |
| 217 | `be7f0f2` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(data): T-04 EXPLAIN v1.1 patch (5 query < 1ms + HNSW) + 缺标清单 v0.1 (11 项已知缺口) + DB 账… |
| 218 | `7356435` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | deploy(sre): cats-edge envoy 独立 deployment + 4 secrets 占位 + monitoring (prometheus + 8 a… |
| 219 | `44bf6d5` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | deploy(k3s): cats-core 11 services (auth/user/project/task/file/notification/report/audi… |
| 220 | `66957b7` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(translation-core): gRPC server 4 RPCs (MatchTM/TranslateSegment/RunQA/BatchTranslat… |
| 221 | `e09736e` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(worker-service): 周期 scheduler (pending→in_progress→completed, MVP stub for translat… |
| 222 | `898751a` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | DBA Lead | commit | feat(audit-service): Kafka consumer stub + REST audit-logs 分页查询 (per 接口设计 v2.0+2 §6.7) |
| 223 | `1c63969` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | merge | merge: feat/mvp-app W3-W4 7 commits (BFF 4 + app 3 + offline) |
| 224 | `408d4ab` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | merge | merge: feat/mvp-docs W3-W4 6 commits (5 MVP doc + SCOPE) |
| 225 | `8ba31dc` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | merge | merge: feat/mvp-sre W3-W4 4 commits (namespaces + pg + kafka + SCOPE) |
| 226 | `a8ff044` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | DBA Lead | merge | merge: feat/mvp-data W3-W4 3 commits (6 services DDL + auth/user align + pg18 docker-com… |
| 227 | `72471d9` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | merge | merge: feat/mvp-aigw W3-W4 4 commits (aigw skeleton + provider + router/quota/retry + RE… |
| 228 | `3a34cf9` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | merge | merge: feat/mvp-backend W3-W4 5 commits (common + project + task + file + notification +… |
| 229 | `56d7c32` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(backend): MVP_BACKEND_SCOPE_v0.1 - 6 services shipped + 3 services deferred to Spri… |
| 230 | `668c615` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(backend): MVP_BACKEND_SCOPE_v0.1 - 6 services shipped + 3 services deferred to Spri… |
| 231 | `d1e52c1` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | DBA Lead | commit | feat(notification,report): notification Kafka consumer + report-service cross-db read us… |
| 232 | `e7b9dae` | 2026-09-19 | Ulysses | DBA Lead | commit | feat(task,file): MVP 任务编排 + 文件落盘 |
| 233 | `ecca464` | 2026-09-19 | Ulysses | DBA Lead | commit | feat(common,rbac,project): MVP 后端基础设施 + project-service CRUD 落地 |
| 234 | `f37ddb5` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(mvp): MVP_DOCS_SCOPE_v0.1 - explicit known gaps + Sprint end follow-up (no pretendi… |
| 235 | `b11e1b8` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(sre): MVP_SCOPE_v0.1 - explicit known gaps + Sprint end follow-up (no pretending) |
| 236 | `d61c1bb` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | deploy(k3s): kafka MVP 1-broker KRaft + 10 topics (per 8b11117 + task.assign.v1 design) |
| 237 | `f37d72a` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | QA Lead | commit | feat(data): docker-compose (pgvector:pg18) + migrate_all.sh - verifies v2.0 DDL applies … |
| 238 | `cdfe985` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | DBA Lead | commit | feat(data): auth_db/user_db v2.0 alignment migrations (preserve e2e tests + upgrade to v… |
| 239 | `4a4f313` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | DBA Lead | commit | feat(data): v2.0 DDL for 6 services (audit/file/notification/project/report/task) - fres… |
| 240 | `4b893b3` | 2026-09-19 | Ulysses | Rust Lead | commit | feat(common): 统一 CatsError + ErrorCode 30 条 + HTTP/gRPC 双向映射 |
| 241 | `79fd88c` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | commit | feat(app): offline mode (SQLite local cache + offline queue + schema.sql) |
| 242 | `02e4c66` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | commit | feat(app): src-tauri Rust core (api client + commands + state with JWT refresh) |
| 243 | `99a5d87` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | commit | feat(app): 3 main routes (Login + Translate workbench + Projects) + Svelte 5 hash router |
| 244 | `e1bbbdd` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | commit | feat(app): Tauri 2.x + Svelte 5 scaffold (Cargo.toml + vite + tauri.conf.json + entry po… |
| 245 | `a18a80d` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(bff): main bootstrap + AppState wiring (healthz + actix middleware) |
| 246 | `f8ab8a5` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(bff): routes (healthz + 6 endpoints: login/refresh/projects/translate-lookup/transl… |
| 247 | `86749e9` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(bff): config + error envelope + upstream reqwest client + gRPC translation-core cli… |
| 248 | `63f2041` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(aigw): REST + gRPC endpoints (healthz/chat/usage + LlmGateway service) |
| 249 | `e305b2b` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(aigw): router (fallback order) + quota (per-org memory) + retry (exponential) + com… |
| 250 | `3f2e988` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | 架构师 Lead | commit | feat(aigw): provider trait + 4 mock impl (openai/anthropic/gemini/deepseek) + error enve… |
| 251 | `3f0368d` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | Rust Lead | commit | feat(bff): add tonic/reqwest deps for upstream + gRPC client |
| 252 | `b294da5` | 2026-09-19 | Mavis | QA Lead | commit | feat(aigw): workspace integration + cats-ai-gateway crate skeleton + mock_data/ai_gw fix… |
| 253 | `dc807bc` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(mvp): 开发手册 v1.0 |
| 254 | `b6548cd` | 2026-09-19 | Ulysses | DBA Lead | commit | deploy(k3s): postgres + pgvector (CloudNativePG 1 instance MVP) |
| 255 | `38f38ea` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(mvp): 管理员手册 v1.0 |
| 256 | `c039c2d` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(mvp): 客户端使用手册 v1.0 |
| 257 | `db173ab` | 2026-09-19 | Ulysses | SRE 平台 Lead | commit | deploy(k3s): namespaces + quotas + limitranges |
| 258 | `b8450e1` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | SRE 平台 Lead | commit | docs(mvp): 部署架构 v1.0 |
| 259 | `ea89ca3` | 2026-09-19 | 架构师(Mavis 接手 agent per DEC-008) | PMO Lead | commit | docs(mvp): 产品概述 v1.0 |
| 260 | `e75ac5a` | 2026-08-19 | Claude | 架构师 Lead | commit | 新增 CATs 需求规格说明 v2.0，补齐 SaaS 化转型后的需求层缺口 |
| 261 | `6866f8e` | 2026-08-18 | Claude | 架构师 Lead | commit | 补齐游戏本地化服务的接口契约与数据库表设计 |


---

## 收口附记（2026-12-20，v0.1.0 release 后追加，append-only）

> 本记录为 2026-12-19 快照（评审范围至 43fc995）。P1 发现项的**最新状态**如下，原文不改写：
>
> - **R34-01 ✅ 已解决**：CI real-PG run_suite 已增 audit/task（8 库），e2e job 三轮全绿
>   （run 50536775493 / 50537895084 / 50539257967）。
> - **R34-03 ✅ 已消除**：合流后全树 `lint-compose.py` 复跑 **EXIT=0**（2026-12-20 父代理实测，
>   含 game-localization adapters 合入后的代码）；CI compose lint 亦绿。崩溃场景未在最终代码复现。
> - **R34-18 ✅ 已解决**：T-14 提交后 ignored 基线已 --update-baseline 重签（170 行登记），
>   CI lint-ignored PASS。
> - **R34-04 ✅ 已解决**：Sprint 3 复盘 PMO-020 在案，WBS T-24 已标 ✅。
> - **R34-02 ⏳ 仍开放**：活文本「28 条」残留实测仍在（模块设计书 4 / 告警规则 3 / MVP 产品概述 1 /
>   管理员手册 2，2026-12-20 git grep 复核）→ 转 Sprint 5 文档清理批处理。
> - **R34-14（patch-id 去重）**：审计方法建议，已在清理提案中采纳。
>
> Sprint 4 终态：**WBS 21/22 收口**（T-22 部署顺延 Sprint 5）；**v0.1.0 已发布**（main 4780da4）。
>
> —— 架构师 Lead / QA Lead（Hermes 代签 per DEC-008，Sponsor 指令「完成后续所有推进」）

---

## 收口附记二（2026-12-20，Sprint 5 T-46，append-only）

> 本节由 Sprint 5 T-46 追加：对 R34-08 / R34-09 / R34-10 三条 P2 发现逐条复核，**均予关闭**。原文零改动。

| 发现 | 复核证据（2026-12-20 实测，HEAD 096e041 起） | 结论 |
|------|----------------------------------------------|------|
| R34-08（T-30 引用不存在的 e2e-mvp-full-flow.ps1） | `git grep -l e2e-mvp-full-flow` 全树**仅命中本记录文档自身**；S3 WBS 行 144 / S4 WBS 的 T-30 均为 lint-selfcheck 工单（判据见 S4 §1.3），无 ps1 引用；`e2e-test.ps1` 同样仅见于本文档 | **关闭**：复审误归属（脚本名属其他项目语境），T-30 实际交付 19 规则正反例已验收 |
| R34-09（T-29/T-33 preview 前提与 HEAD 不符） | 实际 T-29 = lint-compose 规则 5 覆盖 k3s ConfigMap（✅ 2 份边缘配置）、T-33 = dev 推送 + CI 全绿（✅ PR #26 `43fc995`，35 pass/2 skip）；两工单均与 vercelserver/preview 无关 | **关闭**：发现所指工单号与 WBS 实际定义不符，前提不成立 |
| R34-10（packages/tokens 未抽取） | `packages/tokens/{tokens.css,tokens.json,tokens.ts}` 已在库（T-36 交付，落码 `23ddf20`，晚于复审快照 9b97d6b..43fc995）；check:tokens 30 parity 绿 | **关闭**：复审快照过时，交付已存在 |

> 仍开放项不变：R34-02（S5 T-44 本批清理）、R34-07/R34-15（S5 T-47/T-43）。R34-01/03/04/18 已解决（见附记一）。
