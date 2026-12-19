# CATs Sprint 4 合流复盘 v1.0

> **文档编号**：CATs-PMO-020
> **版本**：v1.0
> **日期**：2026-12-19
> **作者**：PMO Lead + Rust Lead（Hermes agent 代签 per DEC-008）
> **范围**：dev 全域合流（26 ref 审计 / 5 merge / 2 补丁等价确认）→ CI 门禁修复 → Sprint 4 Phase 0-1 实施
> **关联**：`docs/reports/BRANCH-AUDIT-003.md`（审计实证）、`CATs_WBS_Sprint4_跟踪_v1.0.md` §0.3 / §5.1

---

## 1. 因果链（为什么会积压 92 commit，为什么合流后 CI 三连红）

```
长期 agent 分支不推送（ulys-135 领先 248 / ulys-154 领先 224 / translation 领先 321）
  → 分支基线停留在旧 dev，主线 API 演进（err_with_msg / weak_passwords / translation_unit_schema 清理）不可见
  → 测试代码引用已清理 API（E0599）+ 宏用法违规（cannot test inner items）+ 新 clippy lint（1.98 while_let_loop / type_complexity / unnecessary clone）
  → 合流后 CI build / clippy / test 三连红（fmt 另因合并冲突解决引入 24 hunk 格式漂移）
本地验证被宿主阻塞（E 盘 I/O 饱和队列≈7 + rustup proxy 锁 + 外部 SIGKILL exit 137）
  → 无法本地 cargo build/fmt 复现 → 改以 CI 日志为权威事实源，逐 job 剥 ANSI 定位
  → fmt 按 CI diff 程序化应用（24 hunk + 3 EOF 空行）→ clippy 6 服务 while let 等价改写
  → build 删 2 个已清理 API 测试 → clippy 二轮修 10 处（宏顶层 / from_ref / 数组化 / unused import）
dev 保护分支 GH006 拒直推
  → MAGOS plan 登记 sync lane → PR #26 走保护流程（D-6 解决）
```

**根因归纳**：① 分支推送纪律缺失（CI 盲区随分支年龄线性放大）；② 测试分支合并前未 rebase 到主线 API；③ 宿主环境敌对时缺少「CI 即权威门禁」的预案。

## 2. 教训（可复用规则）

1. **agent 分支当日推送**：领先 commit 不过夜；CI 盲区 = 分支年龄 × 主线演进速度。T-33 把推送纪律列为 Sprint 4 第一优先。
2. **合并前静态交叉校验**：无编译器时，剥注释后扫描测试引用的符号是否存在于主线 src；MISS 须区分本 crate 与外部 crate（aci_emitter / serde_json / chrono），避免误删有效测试。本次首轮未剥注释产生假阴性（SUSPECT: none），二轮剥注释才报出 err_with_msg。
3. **宏用法注记是契约**：`name_matches_crate!` 文档明示「必须在 mod 顶层调用」，包在 #[test] fn 内触发 rustc 硬错。测试适配先读被调宏/函数的用法注记。
4. **CI 日志剥 ANSI 再 grep**：gh job 日志带 ANSI 色码 + 时间戳前缀，常规 grep 漏匹配（clippy exit 101 首轮无结果）；`gh api .../logs` 需 `--allow-escape-sequences` 才返回全文。
5. **宿主敌对时停止本地重试**：E 盘饱和 + 外部 SIGKILL 下，本地 build 零输出/137 不是代码问题；以 CI 为权威门禁，本地只做静态校验与脚本门禁（python 可用）。
6. **保护分支走 sync lane + PR**：MAGOS plan 登记最窄未占用路径，`git push origin dev:sync/<name>`  head-ref 推送，不强推、不改保护规则。
7. **契约漂移先量后修**：T-25 实测 openapi 27 == proto 27、Rust 16 个契约外码全部已登记例外 → 只需补 proto↔openapi 门禁，不动业务码。先跑集合比对再决定修法，避免无谓语义变更。
8. **文档版本正本识别**：错误码表 v1.0 / v1.0.1 并存，v1.0.1 才是正本（576 行 patch）；T-21 首轮误改 v1.0，发现后按仓库「每版独立文件」惯例新建 v1.1 正本并恢复 v1.0。改文档前先确认版本链。

## 3. 行动项

| # | 行动 | 责任 | 状态 |
|---|------|------|------|
| A-1 | 推送纪律：agent 分支当日推送，T-33 合入后清理 5 个已合流分支 | PMO + 各 agent | 🟡 PR #26 待合入 |
| A-2 | lint-error-codes.py 扩展 proto↔openapi 集合一致性门禁 | Rust Lead | ✅ 7a88bf8（自测 4/4，门禁 exit 0） |
| A-3 | 错误码表 v1.1 正本 + 三方对齐注记 + 例外表补签 | 架构师 Lead | ✅ 9f9a3e0 / v1.1 文件 |
| A-4 | Mock 设计书 3 处陈旧 API 引用清理（T-31） | Rust Lead | ✅ 9f9a3e0 |
| A-5 | OI-1 色板 Sponsor 签字关闭（T-37 / D-4） | Sponsor + 产品 | ✅ WBS §5.1 + UI 设计书 v1.4 |
| A-6 | D-5 拍板：game-localization 排入（T-38） | Sponsor | ✅ WBS §5.1，实现待启动 |
| A-7 | CI 全绿后合入 PR #26 → dev，随后 Phase 2-4 分批 PR | Rust Lead + PMO | 🟡 进行中 |
| A-8 | 6 角色 DDD Review 补做（WBS 🟡 项） | 架构师 Lead | ⏸ 待 Phase 4 |

## 附录 A：DEC-008 修订提案（仅提案，不改正文）

> 现状：DEC-008 允许 Mavis/Hermes 永久代签 6 角色（守门 #14 v3），Sponsor 本人签。本次合流暴露两个边界：

1. **代签范围显式化**：提案在 DEC-008 增补「代签仅限技术执行类决议（门禁修复 / 测试适配 / 文档对齐）；涉及契约语义变更（错误码增删 / API 破坏）与范围决策（D-4/D-5 类）必须 Sponsor 显式指令批准，代签记录须附指令原文」。本次 T-25 未动业务码、D-4/D-5 附 Sponsor 指令原文，符合该提案精神。
2. **推翻机制保留**：代签记录可回溯推翻（推翻即修订历史 +1 行，不回溯改写），与 WBS §5 现有约定一致，提案将其升格为 DEC-008 正文条款。
3. **真人到位追溯**：6 角色真人到位后追溯签字覆盖代签修订历史（per 守门 #14 v2 拍板 D），提案明确追溯签字不改变已执行动作的效力。

---

**文档结束（v1.0，2026-12-19）**
