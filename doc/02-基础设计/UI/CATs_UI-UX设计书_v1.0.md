# CATs UI / UX 设计书 v1.4

> **文档编号**：CATs-UI-001
> **版本**：v1.3（§2.5 美漫 3 渲 2 由「3D 视口限定」扩为「客户端全域」+ §7.4 增界面参数 token）
> **基线**：v1.0（2026-08-26）
> **创建日**：2026-08-26
> **更新**：v1.0 → v1.1（2026-08-26 增 §10 折叠屏适配 / §11 动态主题 / §12 WCAG AAA / §13 极简速度）→ v1.2（2026-12-03 增 §2.5 美漫 3 渲 2 / §7.4 三渲2 token）→ v1.3（2026-12-10 客户端全域换肤：改写 §2.5.1 边界声明 + 增 §2.5.2.1 界面六要素 + §7.4 增 9 条界面参数 token）
> **作者**：架构师 + 前端 Lead + QA（worker 代签 per DEC-008）
> **任务编号**：150 任务 #26（P2 索引 #23）
> **上游**：[CATs_ADR-004 前端栈 v1.0](../决策/CATs_ADR-004_前端栈_v1.0.md) §3
> **下游**：[CATs_模块设计书 v2.0](../../03-详细设计/模块设计/) §前端、[CATs_接口设计书 v2.0](../../03-详细设计/接口设计/)、[CATs_P1假设层决议 v1.1](../../05-其他/管理/CATs_P1假设层决议_v1.1.md) §5 admin UI

---

## 文档管理信息

### 审批栏

| 角色 | 姓名 | 审批 | 日期 | 备注 |
|------|------|------|------|------|
| 起草 | 架构师 + 前端 Lead + QA | ☑ | 2026-08-26 | worker 代签 per DEC-008 |
| 评审 | — | ☐ | — | 待评审会 |
| 批准 | — | ☐ | — | 待评审会 |
| 起草（v1.2 增补：§2.5 / §7.4） | — | ☐ | — | 待 Mavis 代签 |
| 评审（v1.2 增补：§2.5 / §7.4） | — | ☐ | — | 待 Mavis 代签 |
| 批准（v1.2 增补：§2.5 / §7.4） | — | ☐ | — | 待 Mavis 代签 |
| 起草（v1.3 增补：§2.5.1 / §2.5.2.1 / §7.4） | — | ☑ | 2026-12-10 | Mavis 代签（per 守门 #14 v3 代签政策）|
| 评审（v1.3 增补：§2.5.1 / §2.5.2.1 / §7.4） | — | ☑ | 2026-12-10 | Mavis 代签 |
| 批准（v1.3 增补：§2.5.1 / §2.5.2.1 / §7.4） | — | ☑ | 2026-12-10 | Mavis 代签（用户 2026-12-10 指令：软件本身 UI 风格改为美漫 3 渲 2，推进开发到完成）|

### 修订履历

| 版本 | 日期 | 修订人 | 修订内容 |
|------|------|--------|----------|
| v1.0 | 2026-08-26 | 架构师 + 前端 Lead + QA | P2 索引 #23 落地：设计原则 + 风格指南 + 组件库 + 关键流程 + i18n + a11y + token |
| **v1.1** | **2026-08-26** | **架构师 + 前端 Lead + QA** | **吸收有道设计语言 4 原则：增 §10 折叠屏适配 / §11 动态主题 / §12 WCAG AAA 升级 / §13 极简速度预算** |
| **v1.2** | **2026-12-03** | **PMO Lead（定稿）+ worker（代写）** | **新增 §2.5 美漫 3 渲 2 视觉规范 + §7 三渲2 token** |
| **v1.3** | **2026-12-10** | **PMO Lead（定稿）+ worker（代写）** | **美漫 3 渲 2 由「3D 视口限定」扩为「客户端全域」：改写 §2.5.1 边界声明（原"页面维持既有技术风格"作废）+ 增 §2.5.2.1 界面六要素与对比度纪律 + §7.4 增 9 条界面参数 token 并订正 v1.2 的 token 条数笔误（8/18 → 10/20）** |
| **v1.4** | **2026-12-19** | **PMO Lead（Hermes 代签 per DEC-008，Sponsor 指令批准）** | **OI-1 关闭：主题色板 Toon v1.3 Sponsor 签字（WBS Sprint 4 §5.1 D-4 拍板 A，T-37）；§9 OI-1 状态 🟡→✅** |

---

## 1. 设计原则

| # | 原则 | 含义 | 度量 |
|---|------|------|------|
| P-01 | **可访问性优先** | 全部组件按 WCAG 2.1 AA 设计，色对比 ≥ 4.5:1 | a11y 自动化测试 100% 通过 |
| P-02 | **键盘可达** | 任意操作可纯键盘完成（含协同） | 关键路径 0 鼠标 |
| P-03 | **响应式 + 多端** | 同一设计语言覆盖 Tauri / Web / Chrome 扩展 | Design Token 100% 复用 |
| P-04 | **任务优先** | 信息架构按"翻译任务"组织，非按"系统模块" | 译员从进入到提交 ≤ 3 步 |
| P-05 | **可逆 / 安全** | 删除 / 覆盖前必确认，undo 至少 30s | undo 覆盖率 100% |
| P-06 | **可见即可信任** | TM 命中、术语引用、模型来源全部可视化 | 命中标签强制显示 |
| P-07 | **离线友好** | 网络断/弱网下基本可操作，恢复自动同步 | 离线状态可视化 |
| P-08 | **国际化内建** | 文案 100% 走 i18n key | 字符串硬编码 0 容忍 |
| P-09 | **性能预算** | LCP ≤ 1.2s，首屏 JS ≤ 200KB gzip | Lighthouse ≥ 90 |
| P-10 | **设计-研发同源** | 组件库即代码，Token 即变量 | 设计走查差异 ≤ 5% |

---

## 2. 风格指南

### 2.1 色彩（Color Tokens）

| Token | Light | Dark | 用途 | 对比度（AA） |
|-------|-------|------|------|---------------|
| `--color-bg` | `#FFFFFF` | `#0F1115` | 背景 | — |
| `--color-surface` | `#F7F8FA` | `#1A1D23` | 卡片/面板 | — |
| `--color-text` | `#1F2328` | `#E6E8EB` | 主文本 | 13.6 : 1 |
| `--color-text-muted` | `#5B6370` | `#9AA3B2` | 次文本 | 6.2 : 1 |
| `--color-primary` | `#2D6CDF` | `#4F8CFF` | 主色 / 行动 | 5.4 : 1 |
| `--color-success` | `#1F9D55` | `#3FBF7A` | 成功 / 100% 命中 | 4.7 : 1 |
| `--color-warning` | `#C97A1F` | `#E0A055` | 模糊命中 / QA 警告 | 4.6 : 1 |
| `--color-danger` | `#D04A3A` | `#E96A5A` | QA 错误 / 删除 | 5.1 : 1 |
| `--color-fuzzy` | `#A8651B` | `#D8A24E` | 模糊匹配 | 4.5 : 1 |
| `--color-nomatch` | `#5B6370` | `#9AA3B2` | 无匹配 | — |
| `--color-term` | `#5B4BD8` | `#8E80FF` | 术语高亮 | 5.3 : 1 |

### 2.2 排版（Typography）

| Token | 用途 | Font | Size / Line-height |
|-------|------|------|--------------------|
| `--font-sans` | UI 文本 | Inter | — |
| `--font-mono` | 代码 / 标签 | JetBrains Mono | — |
| `--font-editor` | 翻译编辑器 | Noto Serif / Source Han Serif | 15/24, 16/26 |
| `--fs-h1` | 页面标题 | Inter | 24/32, 600 |
| `--fs-h2` | 区块标题 | Inter | 18/26, 600 |
| `--fs-body` | 正文 | Inter | 14/22, 400 |
| `--fs-caption` | 辅助说明 | Inter | 12/18, 400 |
| `--fs-editor` | 编辑器句段 | Noto Serif | 15/24, 400 |

### 2.3 间距 / 圆角 / 阴影

| Token | 值 | 用途 |
|-------|----:|------|
| `--space-1` ~ `--space-8` | 4, 8, 12, 16, 24, 32, 48, 64 | 间距阶梯 |
| `--radius-sm/md/lg` | 4, 8, 12 | 圆角 |
| `--shadow-sm/md/lg` | 0 1 2 / 0 4 12 / 0 8 24 | 阴影 |

### 2.4 动效

| 场景 | 时长 | 缓动 | 备注 |
|------|-----:|------|------|
| Hover / Focus | 120 ms | `ease-out` | 颜色 / 阴影 |
| Panel 展开 | 200 ms | `cubic-bezier(.2,.8,.2,1)` | 高度 + 透明度 |
| Toast 出现 | 160 ms | `ease-out` | 3s 自动关闭 |
| 协同光标移动 | 即时 | — | 不缓动，保持实感 |
| 模态出现 | 240 ms | `cubic-bezier(.2,.8,.2,1)` | 背景遮罩 120ms |

> 遵循 `prefers-reduced-motion`：用户系统级开关开启时全部动效降级为 0ms。

### 2.5 美漫 3 渲 2（3D 视口）

> CATs 客户端 `apps/cats-client` 的 3D 视口采用**美漫 3 渲 2**（漫画风格 + 3D 渲染成 2D 观感）。视觉规范由 PMO Lead 定稿，**代码实现严格照此执行**；本节量化值均为规范值，非实测值。

#### 2.5.1 适用范围（v1.3 改写）

- **本风格作用于 CATs 客户端 `apps/cats-client` 的全部界面**：
  - 3D 视口：视口内的建筑体块、楼层方块、宝石、连线、网点背景与视口容器边框；
  - 应用外壳：顶栏 / 品牌块 / 导航 / 徽标 / 画布（纸底 + 网点）；
  - 全部页面：登录 / 项目 / 翻译 / TM / 术语 / 任务 —— 含 HUD、列表、表单、状态条；
  - 后续新增的弹窗 / Toast 一并沿用本风格。
- **v1.2 的"只作用于 3D 视口、页面维持既有技术风格"边界声明已作废**
  （2026-12-10 用户指令：软件本身 UI 风格改为美漫 3 渲 2）。
- 换肤**只改视觉层，不改信息架构与交互语义**：页面结构、字段、状态机、数据口径、
  诚实标注（如"示例数据 · 非真实项目"）一律不动。
- 全部界面颜色**只允许**来自 `--toon-*` token（§7.4）；组件内禁止写字面色值
  （门禁 `apps/cats-client/tools/check-toon-usage.mjs` 强制，含探测器自检）。
- 主题层（组合样式）落位 `apps/cats-client/src/lib/toon-theme.css`，
  token 落位 `apps/cats-client/src/lib/toon-tokens.css`，
  两者与本节 §7.4 的 token 名与取值逐条一致
  （门禁 `apps/cats-client/tools/check-token-parity.mjs` 强制）。

#### 2.5.2 渲染三要素

| # | 要素 | 实现 | 量化值 |
|---|------|------|--------|
| 1 | **三段色阶（cel shading）** | 3 档明暗阶梯，**色阶硬边、无渐变过渡** | 暗部 **35%** / 中间调 **68%** / 亮部 **100%** |
| 2 | **粗黑描边（inverted hull / 反向外壳）** | 所有可见体块带一圈黑色外描边，线宽随物体尺度按比例 | 基准线宽 = 物体尺度的 **2.5%**；描边色 `--toon-ink` |
| 3 | **半调网点 + 漫画分格** | 视口背景 = 纸底 + 网点阵；视口容器 = 墨线分格边框 + 四角切角 | 网点：点径 **3px** / 间距 **6px** / 透明度 **0.12**；分格边框 **4px**；四角切角 **22px** |

> **切角尺寸口径**：四角切角 **22px** 为客户端当前实现值（`apps/cats-client/src/lib/ToonViewport.svelte` 的 `.cut`）；v1.3 起该值同时用于 2D 主面板切角（`.toon-panel--cut`），**已定稿**（Mavis 代签，per 守门 #14 v3 代签政策）。

#### 2.5.2.1 界面六要素（2D UI，v1.3 增）

3D 视口的三要素（色阶 / 描边 / 网点分格）在 2D 界面里**没有对应物** —— 二维界面没有光照与深度，
它的漫画感来自另外六件事。两者共用同一套 `--toon-*` token（§7.4），但**执行手段不同**。

| # | 要素 | 实现 | 量化值 |
|---|------|------|--------|
| 1 | **墨线** | 所有面都是硬边墨线（`--toon-ink`）：无渐变边框、无模糊描边、无 `box-shadow` 光晕 | 主面 **4px**（`--toon-panel-border`）/ 次级面 **2px**（`--toon-line-width`）|
| 2 | **硬投影** | 实心偏移投影、**无模糊** —— 贴纸浮起感；hover 位移 −1px 且投影放大，按下位移 +2px 且投影归零 | 基准偏移 **4px**（`--toon-shadow-offset`），次级面取其 1/2 |
| 3 | **平涂** | 色块直接落，**不出现渐变**（渐变会让画面立刻"技术风"） | 唯一允许的渐变是纸底网点（radial-gradient 网点阵，见要素 4）|
| 4 | **网点纸底** | 画布 = 纸底 + 半调网点阵 | 点径 **3px** / 间距 **6px** / 不透明度 **0.12**（与 §2.5.2 要素 3 同值）|
| 5 | **直角** | 圆角归零 | `--toon-radius: 0px` |
| 6 | **粗标题** | 标题重字重 **800** + 字距；小标签全大写、字距 **0.16em** | 页面标题 `1.45rem` / 区块标题 `1rem` / 小标签 `0.68rem` |

**对比度纪律**（P-01 的底线，**不得为"更像漫画"而破**）：

- 正文 / 次要文字一律落在 `--toon-surface` 上，用 `--toon-text`（**15.9:1**）/ `--toon-text-muted`（**5.1:1**）；
- 饱和色只做**浅色底纹 / 边框 / 强调**，文字仍用墨色 —— 浅底 + 墨字 ≥ **5:1**；
- 饱和色**作文字**时必须用压暗变体（当前仅 `--toon-danger-text` 提供，**5.8:1**）；
  原始饱和色作文字只有 4.37:1（danger）～4.90:1（primary），达不到正文线；
- 白色文字（`--toon-on-fill`）**只允许**压在 `--toon-primary`（**4.9:1**）与 `--toon-danger`（**4.85:1**）上；
- `--toon-success` / `--toon-info` / `--toon-warning` / `--toon-term` / `--toon-idle` 作底色时
  **必须**先与 `--toon-surface` 混出浅色底纹：
  `color-mix(in srgb, var(--toon-<语义色>) 22%, var(--toon-surface))`；
- 深色底（`--toon-ink`）上的文字用 `--toon-on-ink`（**16.4:1**）。

> 徽标 / 状态片的统一形态：**浅色底纹 + 2px 墨线 + 墨字 + 直角**（主题层 `.toon-badge`）。

#### 2.5.3 色板

| 语义 | Token | 值 | 用途 | 与 §2.1 语义色的对应 |
|------|-------|----|------|-------------------|
| 主色 | `--toon-primary` | `#2D6CDF` | 项目主体 | = `--color-primary` Light 值（Dark 为 `#4F8CFF`） |
| 完成 | `--toon-success` | `#1F9D55` | 任务状态 `completed` | = `--color-success` Light 值 |
| 进行中 | `--toon-info` | `#3FA9F5` | 任务状态 `in_progress` | §2.1 未设"进行中"语义色，本 token 为新增 |
| 待 QA | `--toon-warning` | `#E0A055` | 任务状态 `qa_blocked` | = `--color-warning` Dark 值（Light 为 `#C97A1F`） |
| 阻塞 | `--toon-danger` | `#D04A3A` | 任务状态 `blocked` | = `--color-danger` Light 值（Dark 为 `#E96A5A`） |
| 术语高亮 | `--toon-term` | `#8E80FF` | 术语条目 | = `--color-term` Dark 值（Light 为 `#5B4BD8`） |
| 墨线 | `--toon-ink` | `#101014` | 描边 / 分格边框 / 强调文字 | §2.1 未设墨线色，本 token 为新增（描边专用） |
| 纸底 | `--toon-paper` | `#F4EFE4` | 网点背景底色 | §2.1 未设纸底色，本 token 为新增 |
| 高光 | `--toon-highlight` | `#FFF3D6` | 三渲2 材质的**默认基色**（色阶亮部呈现为该色）；楼层上的任务方块也用它 —— 与地板同色会"沉"进地板，只剩一圈描边 | §2.1 未设高光色，本 token 为新增 |
| 待处理 | `--toon-idle` | `#9AA3B2` | 任务状态 `pending` | = `--color-text-muted` Dark 值（Light 为 `#5B6370`） |

- 色板共 **10 条**，CSS 变量定义见 §7.4；
- v1.3 起，三渲 2 色板**在客户端全域生效**（3D 视口 + 全部 2D 界面），
  不再区分"视口色板"与"界面色板" —— 同一组 token 服务两侧，避免两套色板各自漂移；
- §2.1 的全局语义色仍是 §11 动态主题（light / dark / sepia）与原型实现
  （`docs/cats-ui-prototype/assets/tokens.css`）的口径；
  **客户端换肤只作用于 `apps/cats-client`**，不改变 §2.1 的取值定义。

#### 2.5.4 3D 空间信息模型

3D 视口不是装饰性插画，**每个可视元素都承载真实数据**：

| 元素 | 对应的真实数据 | 编码规则 |
|------|---------------|---------|
| **楼（Building）** | 项目（`Project`） | 楼高 = 该项目的任务数 |
| **楼层（Floor）** | 任务状态阶段 | 共 5 层，自下而上按状态阶段排列（见下表） |
| **楼层上的方块** | 该状态下的任务（`LocalTask`） | 每块 = 1 条任务，方块色 = `--toon-highlight`（纸白高光色，**不用楼层色** —— 同色会沉进地板只剩描边） |
| **宝石** | 术语条目（`LocalGlossaryEntry`） | 按 `domain` 着色：`domain` 字符串稳定散列到色池，同一 `domain` 每次同色；`domain` 为空取 `--toon-term`。色池 = `--toon-term` / `--toon-primary` / `--toon-warning` / `--toon-success` / `--toon-info` / `--toon-danger` / `--toon-idle`（7 色，客户端实现规则 `colorForDomain`） |
| **连线** | 任务 ↔ 项目 / 任务 ↔ 术语 的关联 | 连线两端锚定对应体块 |

**5 档任务状态 → 楼层映射（自下而上）**

| 楼层（自下而上） | 任务状态 | Token | 值 |
|---|---|---|---|
| 1 | `pending`（待处理） | `--toon-idle` | `#9AA3B2` |
| 2 | `in_progress`（进行中） | `--toon-info` | `#3FA9F5` |
| 3 | `qa_blocked`（待 QA） | `--toon-warning` | `#E0A055` |
| 4 | `completed`（已完成） | `--toon-success` | `#1F9D55` |
| 5 | `blocked`（阻塞） | `--toon-danger` | `#D04A3A` |

- 楼层只在**该状态确有任务**时才出现，空状态不占层；
- `blocked` 层固定在最上方，表示异常需要优先处置。

> **状态字面量归一规则**：5 档楼层只认上表的 5 个状态键；其余状态字面量（task-service 状态机另有 `failed`，见 `crates/task-service/migrations/0001_init_task_db.sql` 的 `tasks.status` 列）按**语义**归入：
> `failed` / `error` / `cancelled` → **第 5 层 `blocked`**（异常态，必须优先处置）；其余未知字面量 → 第 1 层 `pending`。
> **不得把失败当成"还没开始"** —— `pending` 的语义是"还没开始"，混进去会让楼层显示失真；也不得静默丢弃任务（客户端归一函数 `normalizeStatus`，`apps/cats-client/src/lib/space3d.ts`）。

#### 2.5.5 数据来源与诚实口径

- 3D 视口消费**客户端真实 API**：`listProjects` / `listLocalTasks` / `listLocalGlossaryEntries`（`apps/cats-client/src/lib/api.ts`）；
- **Tauri 桌面模式**：连真实后端，为真数据；
- **Web 预览模式**：后端未连接 —— `api.ts` 的 web-mode 分支对 `list_projects` / `list_local_tasks` / `list_local_glossary_entries` 返回空集合，视口呈**明确的空态**（客户端空态文案："未连接后端 · 无可展示的空间"）；
- 空态必须提供"示例空间"入口（客户端当前按钮文案："看示例空间"，切回为"看真实数据"）；
- 示例数据在界面上**必须明确标注"示例数据 · 非真实项目"**（客户端当前为视口内的标注徽标）；
- **禁止**把示例数据伪装成真实数据 —— 真实数据恢复后视口必须自动切回真实数据，不保留示例内容。

#### 2.5.6 引用

- PMO Lead 视觉规范定稿（2026-12-03 指令拍板：CATs 客户端 UI 风格 = 美漫 3 渲 2）
- 客户端 API：`apps/cats-client/src/lib/api.ts`
- 任务状态机：`crates/task-service/migrations/0001_init_task_db.sql`

---

## 3. 组件库

### 3.1 基础层（基于 Radix UI 无样式 + 自研样式）

| 组件 | Radix 原语 | 自研要点 |
|------|------------|----------|
| Button | `Slot` | variant: primary/secondary/ghost/danger |
| Input / Textarea | — | a11y label 强校验，错误态红 + 文案 |
| Select | `Select` | 单/多选、虚拟滚动 |
| Dialog | `Dialog` | 焦点陷阱 + ESC + 点击遮罩 |
| DropdownMenu | `DropdownMenu` | 键盘导航 |
| Tabs | `Tabs` | 路由同步 |
| Toast | `Toast` | 全局 store |
| Tooltip | `Tooltip` | 200ms 延迟 |
| Switch / Checkbox | `Switch` / `Checkbox` | 键盘可达 |
| Slider | `Slider` | 用于 QA 阈值 / 模糊阈值 |
| Popover | `Popover` | 用于 TM 命中详情 |
| Accordion | `Accordion` | 用于术语折叠 |
| Avatar | — | 用于协作者头像 |

### 3.2 业务组件（自研）

| 组件 | 描述 | 关键交互 |
|------|------|----------|
| `<SegmentRow>` | 翻译编辑器单句段行 | 显示源/译/TM 命中/术语/QA 状态；高亮可点击 |
| `<TMMatchPopover>` | TM 命中详情浮层 | 显示源差异、匹配度、历史译者 |
| `<TermHighlight>` | 术语高亮（在编辑器内） | 鼠标悬停看定义；右键替换/锁定 |
| `<QAIssueBadge>` | QA 错误徽标 | 点击跳转错误位置 |
| `<CollabCursor>` | 协同光标 | 远端用户颜色 + 名字气泡 |
| `<CollabPresence>` | 协同在线列表 | 头像 + 当前段落位置 |
| `<ProjectSidebar>` | 项目导航侧栏 | 树形：项目 / 任务 / 句段 |
| `<LanguagePicker>` | 语言对选择 | 200+ 语言，支持拼音首字母搜索 |
| `<ExportDialog>` | 导出对话框 | 格式 / 范围 / 过滤；实时预览 |
| `<DiffViewer>` | 译校 diff 视图 | 左右对照 + 颜色 |
| `<SegmentLock>` | 句段锁（审校锁/PM 解锁） | 锁状态徽标 |
| `<OfflineIndicator>` | 离线状态条 | 队列数 / 同步进度 |

### 3.3 组件库使用约束

- **禁止**直接 import Radix UI 业务组件，**必须**通过 `packages/ui` 包装层；
- 所有组件**必须**提供 `data-testid`；
- 颜色 / 间距 / 字号**必须**走 token，不允许硬编码；
- 组件 a11y：**每个**组件必须带 Storybook a11y 插件通过证明。

---

## 4. 关键流程

### 4.1 翻译编辑器（核心）

```mermaid
flowchart LR
    A[项目树<br/>ProjectSidebar] --> B[句段列表<br/>SegmentTable]
    B --> C[当前句段<br/>SegmentRow]
    C --> D[TM 召回<br/>TMMatchPopover]
    D --> E{接受/忽略}
    E -- 接受 --> F[填入译文]
    E -- 忽略 --> G[手动翻译]
    C --> H[术语高亮<br/>TermHighlight]
    H --> I[强制引用/锁定]
    F --> J[QA 实时检查]
    G --> J
    I --> J
    J --> K{QA 通过?}
    K -- 否 --> L[错误浮窗<br/>QAIssueBadge]
    L --> C
    K -- 是 --> M[下一句段]
    M --> B
```

> **要点**：源/译左右对照；TM 命中以**绿/橙/灰**三色编码（100%/模糊/无）；术语强制高亮 + 锁；QA 实时反馈无阻断但高亮。

### 4.2 TM 面板

- 默认折叠在右侧抽屉；
- 召回列表按相似度降序；
- 每条命中显示：源 / 译 / 匹配度 / 领域 / 历史译者 / 时间；
- 快捷键：`Ctrl+1~9` 直接采用第 N 条；
- 过滤：领域 / 客户 / 时间窗 / 译者。

### 4.3 协同（Yjs CRDT）

```mermaid
sequenceDiagram
    participant A as 译员 A
    participant B as 译员 B
    participant WS as collab-ws (Yjs WS)
    participant DB as collab-persistence

    A->>WS: 订阅 doc(roomId)
    B->>WS: 订阅 doc(roomId)
    A->>WS: 编辑句段 1（local update）
    WS->>DB: 写 snapshot（节流 1s）
    WS->>B: broadcast awareness + ops
    B-->>B: 渲染远端 cursor + 文本
    WS->>A: ack
    A->>WS: 离线 → 队列 ops
    Note over A,WS: 联网后批量 flush
```

> **要点**：远端光标用对方颜色；句段锁机制避免同段抢占；冲突由 CRDT 自动收敛；离线 ops 队列上限 5MB / 用户。

### 4.4 设置

- 个人：界面语言 / 主题 / 字体 / 快捷键 / TM 阈值；
- 项目：术语引用规则 / 模糊阈值 / QA 规则开关；
- 租户：成员 / 角色 / 计费配额 / 模型路由（fail-closed 开关）；
- 系统（管理员）：审计 / 备份 / 灰度发布。

---

## 5. 国际化（i18n）策略

### 5.1 技术栈

- 库：**i18next + react-i18next**（与 Tiptap / Tauri 生态兼容）；
- 格式：JSON + ICU MessageFormat（支持复数 / 性别 / 数字格式）；
- 加载：lazy chunk + namespace 拆分。

### 5.2 翻译工作台的双向 i18n

CATs 自身 UI 走 i18n；同时平台是"翻译"工具 → **必须**支持自定义语言资源（CATs_命名空间 + 客户项目命名空间）。

| 命名空间 | 内容 | 维护方 |
|----------|------|--------|
| `cats.common` | 通用 UI（按钮、菜单） | 前端 Lead |
| `cats.editor` | 编辑器专业术语 | 前端 Lead + 术语专家 |
| `cats.errors` | 错误码文案 | 前端 + QA |
| `project.{projectId}` | 项目自定义术语 | 客户 / 术语专家 |

### 5.3 关键约束

1. **零硬编码**：CI 跑 i18n lint，违例 PR 直接拒；
2. **占位 key 上线**：未翻译 key 走 fallback 显示 `__key__` 高亮，便于发现遗漏；
3. **RTL 支持**：阿拉伯语 / 希伯来语走 `dir="rtl"`，编辑器表格方向自适应；
4. **字体回退**：中日韩走 Noto Sans CJK SC/JP/KR，回退 Latin Inter；
5. **日期 / 数字 / 货币**：走 `Intl.*` API，按 locale 渲染。

---

## 6. 无障碍（a11y）

### 6.1 目标合规

- **WCAG 2.1 AA** 全量达成；
- 区域：**中日韩 + 英 + 阿拉伯**，全部支持屏幕阅读器（NVDA / JAWS / VoiceOver）；
- 协同场景的"远端光标"必须有**文本等价**（aria-live polite 播报 "用户 X 移到句段 12"）。

### 6.2 关键 a11y 要求

| 项 | 要求 | 验收方式 |
|----|------|----------|
| 键盘可达 | 全部交互纯键盘可达，焦点环可见 | a11y 自动化 + 人工 5 用户测试 |
| 颜色对比 | 文本 ≥ 4.5:1，大文本 ≥ 3:1 | axe-core 扫描 |
| 替代文本 | 图标按钮均带 aria-label | ESLint jsx-a11y |
| 表单 | label 关联、错误描述绑定 | Storybook a11y addon |
| 时间 | 协同自动保存可暂停（长任务 30s+） | 用户设置 |
| 闪烁 | 0 次/秒（无前庭诱发风险） | 人工 + 工具 |
| 焦点管理 | 模态打开自动聚焦，关闭归还 | 自动化测试 |

### 6.3 自动化 a11y 测试

- Storybook a11y addon：每个组件必须通过；
- Playwright + axe-core：关键流程 e2e；
- CI 必跑，违例阻断 merge。

---

## 7. 设计 Token

### 7.1 Token 三层

```
Primitive（原子）     Semantic（语义）      Component（组件）
color.blue.500  →   color.primary     →   button.bg.primary
spacing.4       →   space.md         →   card.padding
font.size.14    →   fs.body          →   segment.fontSize
```

- **Primitive**：`packages/tokens/primitives.ts`（仅变量定义）；
- **Semantic**：`packages/tokens/semantic.ts`（按用途命名）；
- **Component**：`packages/ui/*/tokens.ts`（组件内引用语义层）。

### 7.2 主题切换

- Light / Dark 通过 `:root[data-theme]` 切换；
- 用户偏好持久化到 localStorage + 服务端 `user.preferences`；
- 跟随系统：`prefers-color-scheme` 自动切换。

### 7.3 交付物

- `tokens.css`（CSS Variables）；
- `tokens.ts`（TS 类型，组件消费）；
- `tokens.json`（Design Tools 同步给 Figma）；
- Storybook 主题切换器。

### 7.4 三渲 2 专用 Token（`--toon-*`）

**层级归属**：**语义层（Semantic）内的视口限定子命名空间**，**不新增第 4 层**。理由：§7.1 的三层描述的是"派生方向"（Primitive → Semantic → Component），`--toon-*` 全部按用途命名（`--toon-success` / `--toon-idle`），符合语义层定义；另起第 4 层会破坏 §7.1 既有架构与 `packages/tokens/` 目录结构。

| 层 | `--toon-*` 落位 | 说明 |
|---|---|---|
| Primitive | 不新增 | 色板原始值与语义 token 同处语义层，避免 primitives 出现仅供 3D 视口使用的原子值 |
| Semantic | **色板 10 条 + 渲染参数 10 条 + 界面参数 10 条 = CSS 变量 30 条**（本节） | v1.3 起作用域为**客户端全域**（3D 视口 + 全部 2D 界面）；规划落位 `packages/tokens/semantic.ts`（§7.1），客户端当前落位 `apps/cats-client/src/lib/toon-tokens.css` + `toon3d.ts` 的 `TOON` / `TOON_SPEC`，两处必须逐值一致 |
| Component | 引用语义层 | 客户端组件直接消费 `--toon-*`，不新增组件级常量 |

**色板（10 条，与 §2.5.3 一一对应）**

| Token | 值 | 用途 |
|-------|----|------|
| `--toon-primary` | `#2D6CDF` | 项目主体 |
| `--toon-success` | `#1F9D55` | 任务状态 `completed` |
| `--toon-info` | `#3FA9F5` | 任务状态 `in_progress` |
| `--toon-warning` | `#E0A055` | 任务状态 `qa_blocked` |
| `--toon-danger` | `#D04A3A` | 任务状态 `blocked` |
| `--toon-term` | `#8E80FF` | 术语条目 |
| `--toon-ink` | `#101014` | 描边 / 分格边框 / 强调文字 |
| `--toon-paper` | `#F4EFE4` | 网点背景底色 |
| `--toon-highlight` | `#FFF3D6` | 三渲2 材质默认基色（色阶亮部呈现为该色）；楼层上的任务方块也用它 |
| `--toon-idle` | `#9AA3B2` | 任务状态 `pending` |

**渲染参数（色阶 / 描边 / 网点 / 分格，10 条 CSS 变量）**

| Token | 值 | 用途 |
|-------|----|------|
| `--toon-cel-steps` | 3 | 三段色阶 档数 |
| `--toon-cel-shadow` | 0.35 | 三段色阶 暗部（对基色的亮度比例 35%） |
| `--toon-cel-mid` | 0.68 | 三段色阶 中间调（对基色的亮度比例 68%） |
| `--toon-outline-px` | 3 | **描边宽度（屏幕像素）** —— 实现按视深度缩放，屏幕宽度恒定（远近线宽一致）|
| `--toon-outline-ratio` | 0.025 | 描边外扩量 / 物体尺度（**旧口径**，仅保留供对照；实现已改为屏幕像素制）|
| `--toon-halftone-dot` | 3px | 网点点径 |
| `--toon-halftone-gap` | 6px | 网点间距 |
| `--toon-halftone-alpha` | 0.12 | 网点不透明度 |
| `--toon-panel-border` | 4px | 视口容器墨线分格边框 |
| `--toon-panel-cut` | 22px | 漫画分格四角切角尺寸 |

**界面参数（2D 界面，v1.3 增 —— 10 条 CSS 变量；v1.4 订正计数，表内实为 10 行）**

| Token | 值 | 用途 |
|-------|----|------|
| `--toon-surface` | `#FFFDF6` | 面底色（纸白）—— 卡片 / 面板 / 输入框的底 |
| `--toon-surface-2` | `#EFE7D6` | 次级面（表头 / 代码块 / 分组底）|
| `--toon-text` | `#1A1A22` | 正文墨色（落在 surface 上 15.9:1）|
| `--toon-text-muted` | `#6A6A78` | 次要文字（落在 surface 上 5.1:1）|
| `--toon-on-ink` | `#F4EFE4` | 墨底上的文字（纸色，16.4:1）|
| `--toon-on-fill` | `#FFFFFF` | 饱和填充色上的文字 —— 仅 primary / danger 允许 |
| `--toon-danger-text` | `#B03C2E` | 危险色作**文字**时的压暗变体（落在 surface 上 **5.8:1**；原始 `--toon-danger` 只有 4.37:1，达不到正文线）|
| `--toon-line-width` | 2px | 次级面的墨线宽 |
| `--toon-shadow-offset` | 4px | 硬投影偏移（实心、无模糊）|
| `--toon-radius` | 0px | 圆角归零（漫画直角）|

- **亮部恒为 100%**（色阶 ramp 末档），不单独设 CSS 变量；
- **描边线色取 `--toon-ink`**，不单独设线色变量；
- 色阶 3 档硬边切换、**无渐变过渡**；材质基色默认取 `--toon-highlight`；
- **描边采用"屏幕像素制"**：顶点沿视空间法线外扩，外扩量与视深度成正比 ⇒ 屏幕上线宽恒定。
  若按物体尺寸给固定外扩量，大面会粗得发黑、小体会细得看不见 —— 两者都不可接受；
- `--toon-*` 目前实现在 `apps/cats-client/src/lib/toon-tokens.css`（客户端本地令牌文件）；
  §7.3 的 `packages/tokens/` 三件套（tokens.css / tokens.ts / tokens.json）**已落地**（Sprint 4 T-36，2026-12-19）：由 `apps/cats-client/tools/sync-tokens.mjs` 从客户端 CSS 确定性生成，`check-token-parity.mjs` 门禁扩展为五方逐值一致（设计书 ↔ 客户端 CSS ↔ 三件套 ↔ toon3d.ts）；
- v1.3 起 `--toon-*` 在客户端**全域生效**（3D 视口 + 全部 2D 界面，边界声明见 §2.5.1）；
  组合样式落位 `apps/cats-client/src/lib/toon-theme.css`（只引用 token，自身不写字面色值）；
- **同步点只有一处**：CSS 变量 ↔ 本节表格逐值一致，由
  `apps/cats-client/tools/check-token-parity.mjs` 强制；
  组件不得引入未在本节登记的 `--toon-*`，且组件内不得写字面色值，由
  `apps/cats-client/tools/check-toon-usage.mjs` 强制（含探测器自检）。

---

## 8. 引用与关联

| 文档 | 引用点 |
|------|--------|
| CATs_ADR-004 前端栈 v1.0 | §3 React + Tiptap + Yjs + WXT + Radix |
| CATs_ADR-001 微服务架构 v1.0 | §3 collab-ws / collab-persistence 服务 |
| CATs_ADR-005 认证与多租户 v1.0 | §3 Keycloak 决定 i18n 登录流程 |
| CATs_需求规格说明书 v2.0 | §3 F02 客户端 / F11 运维管理 |
| CATs_模块设计书 v2.0 | §前端章节（占位 / 待 M1-S2 落地） |
| CATs_AsIs 业务流程图 v1.0 | 痛点 P-04（邮件）→ i18n + 协同推送 |
| CATs_AsIs 系统构成图 v1.0 | 旧 Trados/MemoQ → Tauri + WXT 替代路径 |

---

## 9. 待办 / Open Items

| # | 项 | 责任 | 期望关闭 |
|---|----|------|----------|
| **OI-1** | **主题色板客户最终签字** ✅ **已关闭（2026-12-19）** —— 方向"美漫 3 渲 2"（2026-12-03 拍板，§2.5）+ 具体色板 Toon v1.3 经 Sponsor 指令「推进到所有设计实施完毕后release」批准（WBS Sprint 4 §5.1 D-4 拍板 A；29 条 `--toon-*` 变量，全域换肤 + 两道门禁 + 2D 验收探针实证） | 产品 + 前端 | 已关闭 |
| OI-2 | Figma ↔ Token 同步管道建立 | 前端 Lead | M1-S1 末 |
| OI-3 | a11y 自动化在 CI 跑通（升级为 AAA 卡点） | QA + 前端 | M1-S2 末 |
| OI-4 | RTL 阿拉伯语版编辑器实测 | 前端 + 翻译团队 | M2 末 |
| OI-5 | 高对比度（High Contrast）模式 | 前端 | M3 上线前 |
| **OI-6** | **折叠屏适配 PoC（华为 Mate X）** | **前端 Lead** | **M1-S1 末** |
| **OI-7** | **任务感知主题策略落地** | **前端 + SRE** | **M1-S2 末** |
| **OI-8** | **包体预算 CI 卡点（≤ 80MB Tauri / ≤ 200KB Web JS）** | **前端 Lead + SRE** | **M1-S0 末** |
| **OI-9** | **Web Vitals 实时上报到 telemetry** | **SRE + 前端** | **M1-S2 末** |
| **OI-10** | **护眼暖色滤镜 3 档实测** | **前端 + 翻译团队** | **M1-S1 末** |

---

---

## 10. 折叠屏适配（v1.1 增 / 借鉴有道词典 V9）

> 参考有道词典 V9.2+ 折叠屏适配方案：智能分栏 / 平行视窗 / 响应式 UI / 跨应用拖拽。CATs Tauri 客户端定位（移动 + 桌面）+ Web Console（桌面）天然覆盖折叠屏场景，必须显式规划。

### 10.1 设计目标

- 折叠屏展开时（屏幕 ≥ 7.6 英寸，比例 4:3 或更宽）自动进入 **分栏布局**；
- 折叠 / 展开切换**无重启、无闪烁**（响应式 UI 实时过渡）；
- 跨应用拖拽取词能力（与有道"拖到有道窗口即查"对齐）。

### 10.2 断点与分栏策略

| 屏幕状态 | 宽度区间 | 布局 | 适用场景 |
|----------|----------|------|----------|
| **手机合屏** | < 600 px | 单栏（紧凑） | 通勤、轻量查词 |
| **手机展开 / 小平板** | 600 ~ 900 px | 单栏（舒适） | 桌面 CAT 工具 |
| **折叠屏展开 / 平板** | 900 ~ 1400 px | **左：列表 / 右：详情** | 译员长时间任务 |
| **桌面 Web / 大屏** | > 1400 px | **三栏：项目 / 文档 / 协同面板** | 项目经理 / 审校 |

CSS 实现：`@container` + `grid-template-columns: clamp(...)`；React 侧用 `useContainerQuery` hook。

### 10.3 核心折叠屏交互模式

| 模式 | 描述 | 实现 |
|------|------|------|
| **智能分栏** | 列表 + 详情左右分屏 | CSS Grid `grid-template-columns: 30% 70%` |
| **平行视窗** | 同应用内两个独立窗口（如对比两个句段翻译） | Tauri 多 `WebviewWindow` 路由 |
| **响应式切换** | 折叠 / 展开监听，0.2s 内完成布局过渡 | `matchMedia('(horizontal-viewport-segments)')` + 状态机 |
| **跨应用拖拽** | 从浏览器/电子书拖文本到 CATs 窗口即查 | HTML5 Drag-and-Drop API + Tauri `onDragDropEvent` |
| **手写笔批注** | 折叠屏手写笔圈点原文，触发查词 | `Pointer Events` + `pressure` 阈值判断 |

### 10.4 验收标准

- 华为 Mate X 系列、三星 Galaxy Fold 系列、小米 MIX Fold 系列：**基础响应式 + 智能分栏**自动生效（CI 用 Playwright + device emulation 覆盖）；
- 平行视窗：在 HarmonyOS / One UI 上必须支持（深度合作平台），其他平台 M1 可降级；
- 跨应用拖拽：M1 支持浏览器→CATs 单向；M2 扩展为双向。

### 10.5 引用

- 有道词典 V9.2+ 折叠屏适配白皮书（2024）
- W3C CSS Container Queries 规范
- Tauri Multi-Window 文档

---

## 11. 语境感知的动态主题（v1.1 增 / 借鉴有道"随光而变"）

> 参考有道翻译"环境光自动调节"功能：感知光线 + 操作系统主题联动。CATs 桌面客户端在长时间翻译任务（4h+）中，**护眼**与**专注力**是核心 UX 痛点。

### 11.1 三层主题策略

```
┌──────────────────────────────────────────────────┐
│ L1 操作系统层 (OS)                                │
│   prefers-color-scheme: light / dark / no-pref   │
│   environment light sensor data (Tauri API)      │
└──────────────┬───────────────────────────────────┘
               ▼
┌──────────────────────────────────────────────────┐
│ L2 用户偏好层 (User Preferences)                  │
│   - 跟随系统（默认）                              │
│   - 始终浅色 / 始终深色                          │
│   - 自动（按时间 / 按环境光）                     │
│   - 自定义：浅色 + 3 档护眼（暖色滤镜）           │
└──────────────┬───────────────────────────────────┘
               ▼
┌──────────────────────────────────────────────────┐
│ L3 任务层 (Task-Aware)                            │
│   - 长任务（≥ 30min）自动启用护眼                │
│   - 审校场景强制深色（专注度）                    │
│   - 演示场景强制浅色（截图友好）                  │
└──────────────────────────────────────────────────┘
```

### 11.2 深色模式不是纯黑

> 关键设计点：纯黑（#000000）背景与亮色文字对比度过高，产生"光晕"效应反而增加阅读疲劳。

| Token | Light | **Dark（推荐）** | 误用（不采用） |
|-------|-------|------------------|----------------|
| `--color-bg` | `#FFFFFF` | `#0F1115` ✅ | ~~`#000000`~~ ❌ |
| `--color-surface` | `#F7F8FA` | `#1A1D23` ✅ | ~~`#0A0A0A`~~ ⚠️ |
| `--color-text` | `#1F2328` | `#E6E8EB` ✅ | ~~`#FFFFFF`~~ ❌ |

### 11.3 护眼暖色滤镜

- 用户在"长任务模式"可启用暖色滤镜（reduces blue light）；
- 实现：CSS `filter: sepia(0.2) saturate(0.9)` 叠加；强度分 3 档；
- 不影响翻译内容可读性（实测对比度仍 ≥ AAA）。

### 11.4 操作系统联动

- iOS / Android / macOS / Windows：**完全跟随**系统主题；
- Linux（K3s 部署 + 远程访问场景）：用户手动切换；
- Tauri 端用 `appWindow.theme()` API 监听。

### 11.5 验收标准

- 3 套主题（light / dark / sepia）切换 < 200ms 完成；
- 持久化到 `user.preferences.theme`（DB），跨设备同步；
- 主题切换不触发网络请求（纯本地 CSS 变量）；
- 任务层主题策略可在 admin UI "偏好" 页面手动覆盖。

### 11.6 引用

- Apple Human Interface Guidelines: Dark Mode
- Material Design 3: Color System
- W3C `prefers-color-scheme` Media Query

---

## 12. WCAG 2.1 AAA 升级（v1.1 升级 / v1.0 仅 AA）

> v1.0 目标为 AA（4.5:1），v1.1 升级为 **AAA（7:1 大文本 / 4.5:1 增强对比）**。理由：有道词典 9.0 灰度色管理按 AAA 设计作为"学习者友好"差异化卖点；CATs 长时间翻译任务对视觉疲劳的容忍度低于一般工具。

### 12.1 颜色对比度升级

| 元素 | AA 阈值 | **AAA 阈值（v1.1）** | 当前设计值 |
|------|---------|---------------------|------------|
| 正文文本 | 4.5 : 1 | **7 : 1** | 13.6 : 1 ✅ |
| 大文本（≥ 18pt / 14pt bold） | 3 : 1 | **4.5 : 1** | 6.2 : 1 ✅ |
| UI 组件 / 图标 | 3 : 1 | **4.5 : 1（推荐）** | 4.7 ~ 5.4 : 1 ✅ |
| 焦点指示器 | 3 : 1 | **3 : 1（强化对比 2px 描边）** | 实现中 |

**v1.0 已满足 AAA 数值**，v1.1 主要是**显式承诺** + 自动化测试卡点（见 §12.3）。

### 12.2 非颜色可访问性强化

- **不仅靠颜色传达信息**：TM 命中状态、QA 警告、错误码必须**图标 + 文字 + 颜色**三冗余；
- **键盘焦点环**：2px 实线 + 4px offset，**绝不**用 `outline: none` 替代；
- **动态内容**：协同自动保存提示、远端光标移动、LLM 流式输出，全部 `aria-live="polite"` 播报；
- **时间限制**：长任务（≥ 30s）必须可暂停，**不强制**等待；
- **闪烁**：0 次/秒（无前庭诱发风险，已在 v1.0 满足）。

### 12.3 自动化卡点（CI 必跑）

| 工具 | 覆盖 | 卡点 |
|------|------|------|
| `axe-core` | 单元 / Storybook | AAA 违例阻断 |
| `pa11y-ci` | 关键流程 e2e | 任一 a11y 违例阻断 merge |
| `Lighthouse a11y` | 整站 / 桌面客户端 | 分数 < 95 阻断 |
| 人工 5 用户测试 | 每 Sprint 末 | 译员 / 审校 / 视障辅助测试 1 次 |

### 12.4 特殊群体支持

- **视障**：屏幕阅读器（NVDA / JAWS / VoiceOver）覆盖中日韩英阿 5 区域；
- **听障**：协同语音 → 文字实时转写（已纳入 L-4 QA 规则扩展点）；
- **运动障碍**：全键盘可达 + 语音输入（Ctrl+Shift+V 唤起语音翻译）；
- **认知障碍**：复杂功能分步骤引导（首次使用 Tour），可一键关闭。

### 12.5 引用

- WCAG 2.1 AAA 规范（W3C Recommendation）
- 有道词典 9.0 灰度色管理白皮书
- ARIA Authoring Practices Guide (APG)

---

## 13. 极简速度预算（v1.1 增 / 借鉴有道"单次查词 0.5s 提速到 0.5s"）

> 有道词典 9.0 关键 UX 优化：将首页查词流程从"跳转新页面"改为"首页直接输入"，**均时从 1.5s 提速到 0.5s（节省 60%）**。CATs 翻译编辑器开屏 / TM 召回 / 协同加入 必须对齐这个量级。

### 13.1 关键路径速度预算

| 路径 | 目标 P99 | 度量方式 |
|------|---------:|----------|
| **应用冷启动 → 编辑器可输入** | **≤ 1.0s** | Tauri 启动埋点 + 首屏 LCP |
| **首页查词（点击 → 释义显示）** | **≤ 0.5s** | Web Vitals INP |
| **TM 召回（输入 → 建议返回）** | **≤ 200ms**（打字停顿时已返回） | debounce 200ms + 预取 |
| **协同加入（点击会话 → 可编辑）** | **≤ 1.5s** | WS 连接 + Yjs 同步 + 文档加载 |
| **LLM 流式翻译（首 token）** | **≤ 800ms** | SSE 首字节 |
| **语言切换（中日 → 中英）** | **≤ 100ms** | 客户端本地切换 |

### 13.2 极简策略

#### 13.2.1 减少页面跳转

- **首页即查词**（借鉴有道）：不强制进入"项目"才能翻译，Tauri 客户端打开默认进"快速翻译"模式；
- **翻译即保存**（局部 undo 即可）：不强制"提交"才能进入下一句；
- **协同即看见**（Yjs lazy load）：不强制"加入会话"才能预览。

#### 13.2.2 减少视觉噪音（精简元素）

- **核心功能区 / 拓展功能区** 严格分层（与有道"桌面端仅 3 个高频功能置顶"对齐）：
  - 桌面 Web：仅【项目 / 翻译 / 协同】3 个 Tab 置顶，其他收纳到"更多"；
  - Tauri 客户端：仅【快速翻译 / 项目 / 协同 / 我的】4 个底部 Tab；
  - Chrome 扩展：仅 1 个 Popup（划词翻译），复杂功能跳转 Web。
- **非核心 UI 元素**默认隐藏，可在"偏好"页打开：
  - 工具栏图标文字
  - 状态栏次要信息
  - 通知中心
- **开屏 / 营销**：0 开屏广告，0 强制弹窗（与有道纯净模式对齐）。

#### 13.2.3 预取与缓存

- **TM 预取**：用户进入项目时，后台预取最近 50 个高频句段（debounce 5s）；
- **翻译模型预热**：空闲时（≥ 30s 无操作）后台 warm up 一次 LLM 推理；
- **协同状态预同步**：登录后立即同步用户最近 3 个项目的最新 Yjs snapshot。

### 13.3 包体积预算

| 项 | 预算 | 实测监控 |
|----|------|----------|
| **Tauri 主包** | ≤ 80 MB | CI 强制 |
| **Web Console 首屏 JS（gzip）** | ≤ 200 KB | Lighthouse 阻断 |
| **LLM 客户端 wasm** | ≤ 30 MB | CI 监控 |
| **Yjs / Tiptap 共享** | ≤ 150 KB | bundle analyzer |

### 13.4 度量与告警

- 实时上报：P99 LCP / INP / CLS 到 telemetry 服务；
- 告警阈值：P99 劣化 > 20% 持续 5min 触发 P2 告警；
- 周报：性能预算达成率纳入 Sprint Review。

### 13.5 引用

- Web Vitals（Google）
- 有道词典 9.0 查词流程优化白皮书
- Tauri 性能调优指南

---

## 14. 4 原则总览（v1.1 增 / 速查表）

| # | 原则 | 章节 | 核心指标 |
|---|------|------|---------|
| 1 | **折叠屏适配** | §10 | 智能分栏 + 平行视窗 + 跨应用拖拽 |
| 2 | **动态主题** | §11 | 3 套主题 + 任务感知 + 护眼滤镜 |
| 3 | **WCAG AAA** | §12 | 文本 7:1 + 三冗余 + CI 卡点 |
| 4 | **极简速度** | §13 | 查词 0.5s + 包体预算 + 实时告警 |

> 这 4 原则是**有道设计语言**在 CATs 项目的具体落地。后续 v1.2+ 增量均以这 4 维度为评审基线。

---
