# CATs BRANCH-AUDIT-003 v1.0

> **触发**: 2026-12-19 Ulysses「此分支改为dev，汇总所有分支领先内容，然后制定wbs继续开发」
>
> **范围**: 26 个本地/远端 ref 与 dev 的领先关系审计 + 5 个真实领先分支合流 + Sprint 4 WBS（CATs-PMO-019）
>
> **方法**: per ref (1) `git rev-list --left-right --count dev...<ref>` (2) `git cherry dev <ref>` 判补丁等价（避免重复合并已 PR 内容）(3) `--no-ff` 合并 (4) 冲突解决记录 (5) 合流后验证
>
> **关联**: BRANCH-AUDIT-001/002、`doc/05-其他/管理/CATs_WBS_Sprint4_跟踪_v1.0.md`、PR #26

---

## 1. 全局概览

**审计时点**: dev 顶端 `6516afa`（美漫 3 渲 2 全域换肤），merge-base(dev, dev-2) = `9b97d6b`（PR #18）。26 ref 中 7 个 ahead>0，`git cherry` 判定后 **5 个有真实新内容**。

| Branch | behind | ahead | 处置 | 合并 commit |
|---|---|---|---|---|
| agent/mavis/chore-db-pool-timeout-20261021 | 31 | 1 | ✅ 合入（9 服务 PgPool acquire/connect timeout，9 files +37/-10） | `90ec6fa` |
| agent/mavis/wbs-selfcheck-drift-20261025 | 13 | 1 | ✅ 合入（T-18 漂移守卫，lint-selfcheck +166 行 / 18 条规则注入清单） | `07bb379` |
| origin/agent/minimaxm3/ulys-135 | 248 | 1 | ✅ 合入（cats-mock UT/IT/ST 回归 +1526 行）+ 测试适配（见 §3） | `7488715` |
| origin/agent/minimaxm3/ulys-154 | 224 | 2 | ✅ 合入（`2de2467` 新；`5b6ed74` 已在 dev）；5 处冲突取 dev 侧 | `2de2467` 等 |
| origin/claude/translation-automation-gaps-m10c85 | 321 | 2 | ✅ 合入（需求规格 v2.0 + 游戏本地化契约/表设计）；2 份 v2.0 设计书头部并集 | `e75ac5a`/`6866f8e` |
| origin/agent/minimaxm3/ulys-190 | 238 | 1 | ❌ 不合（`97c7a17` 补丁等价 PR #17） | — |
| origin/agent/minimaxm3/ulys-190-s4-4-s2 | 237 | 1 | ❌ 不合（`f0c1247` 补丁等价 PR #18） | — |

**ahead=0（19 ref，无需合并）**: agent/mavis/reg-ai-pipeline-20261021、reg-platform-20261021、reg-svc-a-20261021、reg-svc-b-20261021（各 behind 31）；feature/ui-toon3d(8)、sync/dev-archive-merge(8)、origin/dev(87→合流后更多)、origin/sync/dev-archive-merge(31)；main/origin/main/dev-2(236)；origin/archive/mvp-final-aigw(238)、-backend(234)、-data(239)、-docs(236)、-review(234)、-sre(237)。

## 2. 分支/worktree 处置

- 本 worktree（D:\orcaWork\CATs\dev-2）`git checkout dev` 接管主线；占用 dev 的 D:/orcaWork/CATs/dev worktree 先 `checkout --detach`（零数据损失）。
- `dev-2` 分支已删（ahead=0，merge-base 即其顶端）。
- 失效 remote `local -> ../wt-mvp-backend` 已移除（fetch 报错根因）。
- main 与 dev 无分叉内容（main ahead=0），不动。

## 3. 冲突解决与适配记录

1. **ULYS-154**（5 文件）：`.gitignore` + GlossaryPage/TasksPage/TmPage/TranslatePage.svelte 全取 dev 侧（dev 为美漫换肤新版 + pnpm 守卫）；分支真新增（icon/import 清理）已自动合入。
2. **两份 v2.0 设计书**（接口/数据库）：仅头部元数据冲突（上游链接 + 履历行），python 并集脚本合并，正文无冲突。
3. **ULYS-135 测试适配**（`69b1989`）：分支基于旧 dev，引用的 `weak_passwords()` / `translation_unit_schema()` 已被主线清理（`data/mod.rs:113`、`db/schema.rs:8-10` 清理注记）。移除 3 个对应测试 + import；其余符号/方法/枚举变体经脚本静态交叉校验与当前 cats-mock API 全一致，dev-deps 覆盖。
4. **fmt 门禁**（`8c56666`/`f8adb4a`）：本地 rustfmt 受宿主阻塞不可用，按 PR #26 CI fmt 日志 24 hunk 程序化应用（逐 hunk 校验旧行）+ 第二轮 EOF 空行 3 处。CI fmt ✅。
5. **clippy 门禁**（`206a5b5`）：6 服务 healthz_route.rs `decode_chunked` 的 `loop + let-else-break` 改 `while let`（clippy::while_let_loop，-D warnings；语义等价，内部 break 保留）。

## 4. 合流后验证状态

| 项 | 状态 |
|---|---|
| lint-compose | ✅ 本地 exit 0 |
| lint-selfcheck 漂移守卫清单 | ✅ 18 条规则全有故障注入用例；全量跑批受宿主阻塞（规则 3 内部调 cargo） |
| 本地 cargo build/test | 🔴 宿主环境阻塞：其他会话周期清扫 cargo.exe（3 次 SIGKILL/EXIT=137）+ E 盘 I/O 饱和（队列 7）+ rustup proxy 锁。非代码问题 |
| CI（PR #26） | 🟡 权威验证进行中：fmt ✅；build/clippy/test/docker/e2e 跑批中 |

## 5. 后续建议

- PR #26 合入后：5 个已合分支可删（先确认无其他 worktree 占用）；ulys-190 两分支补丁等价亦可删。
- 19 个 ahead=0 的 archive/reg 分支按 BRANCH-AUDIT-002 惯例批量清理（另开任务，需用户确认）。
- 宿主空闲后补跑本地全量 build/test + lint-selfcheck（WBS Phase 0 / T-23）。
- Sprint 4 WBS 22 条任务待 6 角色 DDD Review + 3 项拍板（见 CATs-PMO-019 §4）。