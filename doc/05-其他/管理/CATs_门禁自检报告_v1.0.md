# CATs 门禁自检报告 v1.0

> **审计对象**：`deploy/scripts/lint-compose.py` 的**规则 2–19**（共 18 条）
> **审计目的**：证明每条规则**至少真的能挡住一类东西**，而不是"看着在管"。
> **判据来源**：`deploy/BACKEND_STATUS_v0.4.md` §4.1r —— 门禁自己也会假绿，那一次
> 「规则 10 检查了 17/18 个**别人的**代码」。

| 项 | 值 |
| --- | --- |
| 审计对象 | `deploy/scripts/lint-compose.py`（规则 2–19，共 18 条） |
| git commit | 被审计文件的 blob = `e3a29edb02a22bd281b480c02095611d7c9e7ac3`（`lint-compose.py` 自 `fe932c0` 起未被本次审计改动）；审计所在树 `dev` = `d422a66` |
| 文件 sha256 | `809b7055bc2687126256d02c3cf187ed775b78e8335b9fcf18caa58e8686d02f`（**当前值**；初版审计时点为 `a2af44d4…`，因 T-19 改动 `HEALTHZ_SKIP` 段与期望数量而变化）|
| 审计时间 | 初版 2026-10-25T03:02:26；复验 2026-10-25（dev 已并入 T-11/T-12/T-13/T-15/T-16/T-19 后）；**第三次复验 2026-10-25（`dev` = `d422a66`，新增「规则清单漂移守卫」，见 §2.5）** |
| 审计者 | Mavis 接手 agent |
| 审计方法 | **故障注入**（36 用例：每条规则 1 个反例 + 1 个正例）× **多站点覆盖验证**（9 项）× **扫描器失效注入**（18 项，假绿反证）× **规则清单漂移守卫**（1 项，审计器自身的防假绿） |
| 自检脚本 | `deploy/scripts/lint-selfcheck.py`（本次新增，可独立运行） |
| author | Mavis 接手 agent |
| 审批 | （待 Mavis 代签） |
| 修订人 | — |

---

## 1. 结论摘要

| 维度 | 结果 |
| --- | --- |
| 规则自证（规则 2–19） | **18 / 18 自证通过**。每条规则都构造了 1 个最小反例（必须被**该规则自己的错误特征**抓到）与 1 个最小正例（必须零报错） |
| 未能自证的规则 | **0 条**。没有任何一条规则因"构造不出反例"而被含糊放过（见 §3.1） |
| 多站点覆盖验证 | **8 / 9 通过**（同时破坏两个站点，两个站点的名字都出现在报错里）；**1 项证实了覆盖缺口**（规则 5，见 §4.2） |
| 扫描器失效注入（假绿反证） | **11 条有守卫**（规则 9–19：扫描器被打坏 → 门禁报出「规则 N 失效」）；**7 条无守卫**（规则 2–8：扫描器被打坏 → 门禁**仍然全绿**，见 §5） |
| 规则清单漂移守卫（审计器自身） | **有效**。审计脚本现场解析 `lint-compose.py` 声明的规则清单并与自己的用例表对拍；当前 `discovered=[1..19]` × `audited=[2..19]`，无未审规则、无过期用例（见 §2.5） |

**一句话结论**：这 18 条规则**每一��都真的有牙齿** —— 违规逃不掉，合法的改动也不会被误伤。
但门禁**自身的防假绿能力**分两档：规则 9–19 装了"扫描器有效性阈值断言"，
扫描器坏掉会自己喊；规则 2–8 没有这个断言，扫描器坏掉就是一片绿灯。

---

## 2. 审计方法与判定口径

### 2.1 为什么需要这次审计

`lint-compose.py` 里反复出现同一个形状：**"扫了 0 个所以没问题"**和
"扫了 12 个、其中 0 个有问题"输出完全一样。于是：

* 扫描器正则恒返回空集 ⇒ 零违规 ⇒ 门禁全绿（§4.1h）；
* 规则只覆盖了它应该覆盖的一小部分 ⇒ 门禁全绿（§4.1r）。

只跑一次 `python deploy/scripts/lint-compose.py` 看到 exit 0，**证明不了上面任何一条**。
所以本次审计不跑门禁，而是**反过来打门禁**。

### 2.2 三类判定

| 判定 | 构造 | 断言 | 为什么这么判 |
| --- | --- | --- | --- |
| **反例** | 造一个最小违规 | 该规则报错，**且报错文本里带该规则自己的特征**（该 crate 名 / 该文件名 / 该路径 / 该条规则的错误文案） | 只断言"出现了新错误"会与别的规则串味 —— 别的规则报错也算数，判据就废了 |
| **正例** | 造一个最小合规变体 | **整棵沙箱零报错** | 门禁在正确代码上误报，比门禁不响更糟（规则 11 第一版就栽在这儿） |
| **覆盖验证** | 同时破坏**两个**不同站点 | **两个站点的名字都出现在报错里** | §4.1r 那个"只检查了 17/18 个别人的代码"的直接反证 |

### 2.3 扫描器失效注入（假绿反证）

前两类证明"规则能挡住违规"。第三类证明**反过来**：**规则自己的扫描器坏掉时，门禁会不会响**。

* **期望门禁响**（规则 9–19）：把扫描器打成"恒返回空集"，门禁应当报出
  「规则 N 失效：…」。守住了 = 这条规则不会假绿。
* **期望门禁仍然全绿**（规则 2–8）：打坏扫描器后门禁若仍全绿，
  **这就是一条审计发现** —— 这条规则一旦扫描器坏掉就静默放行。

破坏动作全部发生在**沙箱副本**里，`lint-compose.py` 本身一行未改。

### 2.4 隔离与复现

每个用例都在**独立的仓库副本**里跑：仓库被复制到临时目录（排除 `.git` / `target` /
`.worktrees` / `.bak-pre-cherrypick`），改动只发生在副本里；`lint-compose.py` 通过
`__file__` 推导出的 `ROOT` 因此落在副本上。**真实仓库一个字节都不动**
（`--selftest` 会用整棵树的 sha256 前后对比来证明这一点）。

`lint-compose.py` 被 `importlib` **import 进当前进程**（不是子进程），
因此断言读的是它模块级的 `errors` 列表 —— 结构化对象，比解析 stdout 的 `FAIL` 前缀可靠。

```bash
# 全量审计（人读表格）
python deploy/scripts/lint-selfcheck.py
# 结构化输出 / 报告表格片段
python deploy/scripts/lint-selfcheck.py --json
python deploy/scripts/lint-selfcheck.py --markdown
# 只跑某条规则
python deploy/scripts/lint-selfcheck.py --rule 10
# 脚本自身的自检
python deploy/scripts/lint-selfcheck.py --selftest
```

依赖：Python 3 标准库 + PyYAML（`lint-compose.py` 本身就需要它）。
**缺 PyYAML 时脚本报"无法自证（缺 PyYAML）"而不是崩。**

### 2.5 规则清单漂移守卫（审计器自身的防假绿）

前三类判定证明的是"**被审计的门禁**有没有牙齿"。但审计脚本自己也是一段代码，
它同样可能**只检查了它应该检查的一部分** —— 那正是 §4.1r 的形状：
规则 10 曾经拿收集循环的残留变量去检查全部 18 个 site，真实覆盖是 1/18。

具体到本审计脚本，风险点是**规则清单写死**：

* 若 `lint-compose.py` 新增了规则 20，而审计脚本的用例表里只有 2–19，
  审计脚本会**照旧全绿** —— 而它报告的"18/18 自证通过"此时只覆盖了 19 条里的 18 条。
* 这不是假想：`lint-compose.py` 在本次审计期间已被 T-19 改动过
  （`HEALTHZ_SKIP` 段与期望数量），集成方因此需要手工"刷新本报告里的文件指纹"。

**守卫的做法**：审计脚本**不写死**规则清单，改为运行时从 `lint-compose.py` 现场解析，
取四个来源的并集（任一来源漏掉都不至于让新规则隐身）：

| 来源 | 例子 | 作用 |
| --- | --- | --- |
| 结尾 OK 块 | `print("  OK    规则 19  …")` | 规则对外报告的名字 |
| 源码注释标记 | `# 规则 19: …` | 规则的标题 |
| 失效断言文案 | `规则 19 失效：…` | 有守卫的规则才有 |
| 报错文案 | `err("规则 19：…")` | 规则的错误分支 |

解析结果与审计脚本自己的用例表对拍：

| 情况 | 判定 | 行为 |
| --- | --- | --- |
| 被审计对象声明了规则 N，审计脚本**没有**用例 | **未能自证**（清单漂移） | **退出码非 0**，并列出"N 未被审计" |
| 审计脚本有用例，被审计对象**已没有**该规则 | 用例表腐烂 | **退出码非 0** |
| 两边一致 | 通过 | 正常退出 |
| 两边一致但规则名对不上 | 只提醒 | 不判失败（审计表里的名字是**摘写**，不是逐字复制） |

**当前状态**：`discovered = [1..19]`、`audited = [2..19]`（规则 1 不在本次审计范围）、
`unaudited = []`、`stale = []` —— 清单一致。

守卫自身的有效性由 `--selftest` 实证：它把一份带"规则 99"的 `lint-compose.py` 副本
喂给守卫，守卫必须把 99 报成 `unaudited`（自检项「规则清单漂移守卫：能抓到新增规则」）。
退出码行为也实测过：漂移时返回 1，加 `--allow-undiscovered` 返回 0
（该开关只用于"新规则刚落地、审计用例还没跟上"的在途场景，默认必须失败）。

---

## 3. 逐规则审计结果

> "实际结果"三档：**自证通过** / **部分自证** / **未能自证**。

| 规则号 | 规则名 | 规则扫的路径范围 | 反例构造方式 | 正例构造方式 | 实际结果 | 建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 宿主端口无重复 | `deploy/docker-compose-mvp.yml` → `services[].ports`（宿主端口 = 端口串倒数第 2 段） | 把 user-service 的宿主端口 8082 改成 8081（与 auth-service 撞车） | 把 user-service 的宿主端口改成没人用的 8099 | 自证通过 | 补扫描器有效性断言（见 §5） |
| 3 | 所有 DATABASE_URL 指向的库都由 db-init 创建，且相关 service 等它 | `deploy/docker-compose-mvp.yml` → `services[].environment.DATABASE_URL`；`deploy/scripts/init-databases.sh` | 把 auth-service 的 DATABASE_URL 指到一个 init-databases.sh 不创建的库 | 把 auth-service 的 DATABASE_URL 指向已由 init-databases.sh 创建的 task_db（auth-service 已 depends_on db-init） | 自证通过 | 补扫描器有效性断言；`init-databases.sh` 的库名清单改为机器可读 |
| 4 | 声明了 `*_TOPIC` 的 service 都等 kafka-init | `deploy/docker-compose-mvp.yml` → `services[].environment`（键名以 `_TOPIC` 结尾） | 删掉 audit-service 的 depends_on 里的 kafka-init | 把 audit-service 的 KAFKA_AUDIT_TOPIC 改成另一个 topic 名（依赖关系不变） | 自证通过 | 补扫描器有效性断言；当前全仓只有 1 个 `*_TOPIC`，覆盖价值有限 |
| 5 | envoy 每个 filter 都有 typed_config | `deploy/envoy-mvp.yaml`（**仅此一份**；k3s ConfigMap 里的 envoy 不在本条范围内） | 删掉 envoy bootstrap 里 router filter 的 typed_config | 给 envoy bootstrap 加一条**带** typed_config 的 http_filter | 自证通过 | **扩大扫描范围到全仓边缘配置**（见 §4.2 / §6.1） |
| 6 | compose 注入的每个 env 变量都被源码读过 | `deploy/docker-compose-mvp.yml` → `services[].environment` × `crates/<svc>/src/**/*.rs`（含仓内 path 依赖） | 给 user-service 注入一个源码从没读过的环境变量 | 给 auth-service 注入一个源码**确实读过**的变量（`SEED_EMAIL`） | 自证通过 | 补扫描器有效性断言；扩展到 k3s/helm 注入的 env（见 §6.2） |
| 7 | src/ 下没有新增的未编译 .rs 文件 | `crates/*/src/**/*.rs` 对比 `lib.rs` / `main.rs` 的 mod 传递闭包 | 往 `crates/common/src/` 放一个没有任何 mod 声明引用的 .rs | 同样的文件，但在 `crates/common/src/lib.rs` 里补上 mod 声明 | 自证通过 | 补扫描器有效性断言（当前无守卫） |
| 8 | 每个产出二进制的 crate 都在 ci-docker-build 的 matrix 里 | `Cargo.toml`（workspace members）× `crates/*/src/main.rs` 对比 `.github/workflows/ci-docker-build.yaml` | 新增一个产出二进制的 crate `selfcheck-svc`，但没加进 matrix | 同一个新 crate，同时加进 matrix | 自证通过 | **矩阵文件缺失时应当报错而不是只提醒**（见 §5 / §6.4） |
| 9 | 没有零调用的 pub fn | `crates/**/*.rs`（含 `tests/` 与内联 `#[cfg(test)]`） | 在 `crates/common` 里加一个全仓零调用的 pub fn | 同样加一个 pub fn，但在内联 `#[cfg(test)]` 里调用它（测试引用也算引用） | 自证通过 | 无需改动；守卫有效 |
| 10 | /healthz 全部返回统一形状 | `crates/*/src/**/*.rs`（排除 `tests/`）里的 /healthz 注册点 | 把 user-service 的 healthz 里 `env!("CARGO_PKG_NAME")` 换成字面量 | 把 user-service 的 healthz 里的 version 换成字面量（name 仍是 env!，顶层形状仍合法） | 自证通过 | 无需改动；建议顺带校验 version 来自 `CARGO_PKG_VERSION`（见 §6.5） |
| 11 | 断言 /healthz 的测试都不再用统一前的键 | `crates/**/*.rs` 里带 `#[test]` / `#[tokio::test]` / `#[actix_web::test]` 的用例 | 加一个仍断言 `body["service"]` 的 healthz 测试 | 加一个断言新形状 `body["app"]["name"]` 的 healthz 测试 | 自证通过 | 无需改动；守卫有效 |
| 12 | openapi 的 HealthResponse 与 Rust 实测形状逐项一致 | `crates/*/src/**/*.rs`（Rust 侧实测形状）× `api/openapi/cats-openapi-v1.0.1.yaml`（spec 侧） | 给 openapi 的 HealthResponse 多加一个属性 `selfcheck_extra` | 只给 openapi 的 status 属性补一段 description（键集合不变） | 自证通过 | 无需改动；守卫有效。注意 spec 路径是硬编码的（见 §6.6） |
| 13 | k8s/helm 探针的路径都在对应服务的源码里注册过 | `deploy/helm/*/values.yaml` + `deploy/k3s/**/*.yaml` 对比 `crates/*/src/**/*.rs` | 把 auth-service 的 readinessProbe 指向一个源码里没注册的路径 | 把 auth-service 的 livenessProbe 改成 /readyz（该路径确实注册过） | 自证通过 | 无需改动；守卫有效。注意本条**不区分探针类型**（见 §6.3） |
| 14 | doc/ 下没有统一前的 /healthz 形状 | `doc/**/*.md`（逐行剥 HTML 注释后再匹配） | 在 doc/ 下放一份写着统一前形状的 md | 同一份内容，但整段放进 HTML 注释里 | 自证通过 | 无需改动；守卫有效 |
| 15 | require_roles 没有把角色字面量当调用者角色传 | `crates/*/src/**/*.rs`（排除 cats-rbac 自身） | 把角色字面量数组当「调用者的角色」传给 require_roles | 同样的调用，但第二个参数传的是从请求头解出来的变量 | 自证通过 | 无需改动；守卫有效 |
| 16 | 边缘配置剥离客户端身份头 + jwt_authn 在位 + JWT 密钥仍是占位符 | `deploy/envoy-mvp.yaml` + `deploy/k3s/**` 里 ConfigMap.envoy.yaml（**全仓发现**） | 删掉 envoy bootstrap 里 /v1/users 路由的 request_headers_to_remove | 给同一条路由再加一个无关的剥离头（身份头仍在） | 自证通过 | 无需改动；本条已做到全仓发现，是规则 5 该学的样板 |
| 17 | envoy 路由的 cluster 落点与 crates/ 的路由归属一致 | 全仓边缘配置 × `crates/*/src/{handlers.rs,main.rs,lib.rs,app.rs}` | 把 envoy 里 /v1/users 的 cluster 改成 auth_service（该前缀其实是 user-service 的） | 给 envoy 加一条落点与归属一致的路由（/v1/auth/login → auth_service） | 自证通过 | 无需改动；守卫有效 |
| 18 | Deployment 的 readinessProbe 不指向不查依赖的 /healthz | `deploy/k3s/**/*.yaml` 里的 Deployment（只认 httpGet 探针） | 把 audit-service 的 readinessProbe 改回 /healthz | 把 auth-service 的 readinessProbe 从 httpGet 改成 tcpSocket（本条只管 httpGet，tcpSocket 是明写的边界） | 自证通过 | 无需改动；守卫有效。helm chart 的就绪语义不在本条范围（见 §6.7） |
| 19 | 自建镜像 service 的 healthcheck 不依赖运行时镜像里没有的程序 | `deploy/docker-compose-mvp.yml`（`<<: *cargo-base` 的 service 的 healthcheck）× `deploy/Dockerfile.runtime` | 给 user-service 加一个用 curl 的 healthcheck（运行时镜像没装 curl） | 同一个 healthcheck，但同时在 `deploy/Dockerfile.runtime` 里装上 curl | 自证通过 | 无需改动；守卫有效 |

### 3.1 关于"未能自证"

**本次没有规则落到"未能自证"或"部分自证"。** 判定口径是明确的，不是"跑出来绿就算过"：

* 反例必须被**该规则自己的错误特征**抓到（错误文本里带该 crate 名 / 文件名 / 路径 / 该条规则的文案），
  否则判失败 —— 所以"18 条全过"不是因为断言宽松，而是每条的反例都真的落进了它自己的那条错误分支；
* 正例必须**整棵沙箱零报错** —— 所以"18 条全过"也不代表误报风险被忽略了；
* **清单本身也要对得上** —— `lint-compose.py` 声明了而审计脚本没有用例的规则，
  会被 §2.5 的漂移守卫判成"未能自证"并让脚本非 0 退出。
  也就是说"18/18"这个数字**不是写死的**，是当场对拍出来的。

审计脚本把判据固化在代码里（`deploy/scripts/lint-selfcheck.py` 的 `must` / `must_not` / `clean`），
任何人改动 `lint-compose.py` 后重跑一次就能知道哪条规则失去了牙齿。

---

## 4. 覆盖验证：哪些规则只检查了"别人的代码"

### 4.1 每条规则的实际扫描根路径

| 规则 | 实际扫描根路径 | 覆盖到的站点数（当前） | 是否只查一处 |
| --- | --- | --- | --- |
| 2 | `deploy/docker-compose-mvp.yml` | 12 个 service 的全部 ports | 单文件，但 service 全覆盖 |
| 3 | `deploy/docker-compose-mvp.yml` + `deploy/scripts/init-databases.sh` | 7 个逻辑库 | 单文件 + 单脚本 |
| 4 | `deploy/docker-compose-mvp.yml` | 1 个 `*_TOPIC` service | 单文件 |
| 5 | `deploy/envoy-mvp.yaml` | **1 份边缘配置** | **是 —— 生产那份 k3s ConfigMap 不在范围** |
| 6 | `deploy/docker-compose-mvp.yml` × `crates/<svc>/src/**` | 12 个 service | 单文件（compose）+ 全量源码 |
| 7 | `crates/*/src/**` | 23 个 crate | 全量 |
| 8 | `Cargo.toml` + `.github/workflows/ci-docker-build.yaml` | 19 个 binary crate | **是 —— 只认这一个 workflow 文件** |
| 9 | `crates/**` | 272 个 pub fn / 173 个文件 | 全量 |
| 10 | `crates/*/src/**` | 18 处注册 / 18 个 crate（另跳过 2 个非服务 crate） | 全量 |
| 11 | `crates/**` | 9 个断言 /healthz 的用例 | 全量 |
| 12 | `crates/*/src/**` + `api/openapi/cats-openapi-v1.0.1.yaml` | 18 处实测形状 | **是 —— spec 路径硬编码为一份** |
| 13 | `deploy/helm/*/values.yaml` + `deploy/k3s/**` ←→ `crates/*/src/**` | 48 条探针（helm 18 chart × 2 + k3s 12） | 全量（helm + k3s 两边） |
| 14 | `doc/**` | 数十个 .md | 全量 |
| 15 | `crates/*/src/**`（排除 cats-rbac） | 全量 | 全量 |
| 16 | `deploy/envoy-mvp.yaml` + `deploy/k3s/**/ConfigMap.envoy.yaml` | 2 份边缘配置 | 全量发现 |
| 17 | 全仓边缘配置 × `crates/*/src/{handlers,main,lib,app}.rs` | 9 条 envoy 路由 × 全部有路由的 crate | 全量 |
| 18 | `deploy/k3s/**/*.yaml` | 13 个 Deployment | **是 —— helm chart 的探针不在范围** |
| 19 | `deploy/docker-compose-mvp.yml` + `deploy/Dockerfile.runtime` | 12 个自建镜像 service | 单文件 |

### 4.2 多站点覆盖验证结果

对会遍历多个 crate / 多份清单的规则，**同时破坏两个不同站点**，断言**两个站点的名字都出现在报错里**。

| 规则 | 覆盖验证构造方式 | 实际结果 | 结论 |
| --- | --- | --- | --- |
| 5 | 把**生产那份**（k3s ConfigMap）envoy 的 router filter typed_config 删掉 —— 期望规则 5 报出来 | **coverage_gap_confirmed** | **该站点不在规则 5 的扫描范围内**：破坏后门禁**仍然全绿**。规则 5 只读 `deploy/envoy-mvp.yaml`，生产边缘那份完全没人管 —— 与 §4.1r 同型的覆盖不全 |
| 7 | 同时在 `crates/common` 与 `crates/auth-service` 各放一个未被 mod 声明引用的 .rs | pass | 两个 crate 名都出现在报错里 → 不存在"只检查 17/18 个" |
| 9 | 同时在 `crates/common` 与 `crates/auth-service` 各放一个零调用 pub fn | pass | 两个函数名都出现在报错里 |
| 10 | 同时破坏 `user-service` 与 `auth-service` 的 healthz 形状 | pass | 两个 crate 名都出现在报错里 → §4.1r 那个形态已消除 |
| 11 | 同时在 `user-service` 与 `auth-service` 各放一个断言旧形状的测试 | pass | 两个测试文件都出现在报错里 |
| 13 | 同时把 `auth-service.yaml` 与 `user-service.yaml` 的探针路径指到未注册的路径 | pass | 两个清单文件都出现在报错里 |
| 15 | 同时在 `worker-service` 与 `task-service` 把角色字面量传给 require_roles | pass | 两个源文件都出现在报错里 |
| 16 | 同时在**两份边缘配置**（独立 bootstrap + k3s ConfigMap）里删掉身份头剥离 | pass | **两个配置名都出现在报错里** → 规则 16 已做到全仓发现 |
| 18 | 同时把 `audit-service` 与 `user-service` 的 readinessProbe 指向 /healthz | pass | 两个 Deployment 名都出现在报错里 |

### 4.3 本节结论

* **多站点型规则（7 / 9 / 10 / 11 / 13 / 15 / 16 / 18）均已实证"两个站点都抓到"** ——
  §4.1r 那个"规则 10 检查了 17/18 个别人的代码"的形态，在当前实现里**不复现**。
* **规则 16 是"全仓发现"的样板**：它把"只扫一个硬编码路径"改成了"扫不到预期数量就 FAIL"，
  并且本次覆盖验证实证了它同时覆盖独立 bootstrap 与 k3s ConfigMap 两处。
* **规则 5 仍是"只扫一个硬编码路径"**：见 §4.2 第一行与 §6.1。这是本次审计唯一的覆盖缺口。

---

## 5. 扫描器失效注入（假绿反证）

把每条规则的扫描器**打坏**（改成恒返回空集 / 把根路径指向空目录 / 短路判定循环），
看门禁会不会响。

| 规则 | 扫描器失效注入方式 | 期望 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 2 | 把「宿主端口被多个 service 声明」判定短路 | 门禁仍然全绿（假绿） | fake_green_confirmed | **无守卫**：扫描器坏掉即静默放行 |
| 3 | 把「库未被 init-databases.sh 创建」判定短路 | 门禁仍然全绿（假绿） | fake_green_confirmed | **无守卫** |
| 4 | 把「depends_on 里没有 kafka-init」判定短路 | 门禁仍然全绿（假绿） | fake_green_confirmed | **无守卫** |
| 5 | 把 envoy filter 遍历清空 | 门禁仍然全绿（假绿） | fake_green_confirmed | **无守卫** |
| 6 | 把「compose 注入的每个 env」遍历清空 | 门禁仍然全绿（假绿） | fake_green_confirmed | **无守卫** |
| 7 | 把「新增孤儿文件」上报循环清空（扫描照跑，结论照旧绿） | 门禁仍然全绿（假绿） | fake_green_confirmed | **无守卫** |
| 8 | 删掉 `.github/workflows/ci-docker-build.yaml`（矩阵文件不见了） | 门禁仍然全绿（假绿） | fake_green_confirmed | **无守卫**：文件缺失时规则 8 只 `note`「跳过」，不报错 |
| 9 | 把 pub fn 定义正则改成永不匹配 | 门禁报出「规则 9 失效」 | guard_effective | 有守卫 |
| 10 | 把两处 /healthz 注册正则改成永不匹配 | 门禁报出「规则 10 失效」 | guard_effective | 有守卫 |
| 11 | 把测试函数正则改成永不匹配 | 门禁报出「规则 11 失效」 | guard_effective | 有守卫 |
| 12 | 把三个形状抽取锚点全部改成永不匹配 | 门禁报出「规则 12 失效」 | guard_effective | 有守卫 |
| 13 | 把清单根路径指向不存在的目录 | 门禁报出「规则 13 失效」 | guard_effective | 有守卫 |
| 14 | 把 doc 根路径指向不存在的目录 | 门禁报出「规则 14 失效」 | guard_effective | 有守卫 |
| 15 | 把 crates 根路径指向一个不含任何 crate 的目录 | 门禁报出「规则 15 失效」 | guard_effective | 有守卫 |
| 16 | 让它找不到任何一份边缘配置 | 门禁报出「规则 16 失效」 | guard_effective | 有守卫 |
| 17 | 让它读不到任何有路由的 crate | 门禁报出「规则 17 失效」 | guard_effective | 有守卫 |
| 18 | 把 k3s 根路径指向不存在的目录 | 门禁报出「规则 18 失效」 | guard_effective | 有守卫 |
| 19 | 让它认不出任何自建镜像 service | 门禁报出「规则 19 失效」 | guard_effective | 有守卫 |

### 5.1 本节结论

* **规则 9–19（11 条）装了扫描器有效性阈值断言**：扫描器恒返回空集时，门禁自己喊
  「规则 N 失效：…（阈值 N）—— 空结果不等于没有问题」。这一档**不会假绿**。
* **规则 2–8（7 条）没有这个断言**：把它们的扫描器打坏，门禁**一片绿灯**。
  这不是"这些规则没用"——它们的违规照样抓得住（§3 已实证）——而是"**它们一旦坏掉，
  没人会发现**"。
* 补法是现成的：照规则 9–19 的写法给每条加一个"我到底扫到了多少东西"的计数与阈值断言。
  规则 16 的注释里已经把这个模式写清楚了（"扫不到不等于没有问题"）。

---

## 6. 边界与已知缺口

以下是**范围边界**（不是"未能自证"，但必须写明，否则下一个人会误以为门禁管到了那里）。

### 6.1 规则 5 只读一份 envoy 配置

规则 5 的 `ENVOY` 指向 `deploy/envoy-mvp.yaml` 这一个硬编码路径。仓库里的边缘配置有两份
（独立 bootstrap + `deploy/k3s/cats-edge/envoy-deployment.yaml` 的 ConfigMap）。
**§4.2 已实证**：把生产那份的 router filter typed_config 删掉，门禁仍然全绿。
规则 16 面对同样的对象已经是"全仓发现 + 扫不到就 FAIL"，规则 5 应当照抄。

### 6.2 规则 6 只覆盖 compose 注入的 env

规则 6 只比对 `deploy/docker-compose-mvp.yml` 的 `environment` 与源码里的 `env::var`。
k3s Deployment 与 helm chart 注入的 env（`DATABASE_URL` / `BIND_ADDR` / `JWT_SECRET` …）
**没有**对应的"源码是否读过"检查 —— 变量名写错在那两条路径上仍会静默走默认值。

### 6.3 规则 13 不区分探针类型

规则 13 只认 `httpGet.path`。`tcpSocket` / `exec` 探针不在范围内（这是**明写的边界**，
注释里写明了理由）。§3 的正例也印证了：把 liveness 探针改成 /readyz，规则 13 放行
（该路径确实注册过）—— 规则 13 只管"路径注册过没有"，不管"这个探针该不该打这个路径"。

### 6.4 规则 8 在矩阵文件缺失时只提醒不报错

`.github/workflows/ci-docker-build.yaml` 不存在时，规则 8 走 `note("规则 8 跳过：…")` 分支，
**不报错**。这意味着 CI 文件被改名 / 移走时，规则 8 静默失效（§5 已实证）。

### 6.5 规则 10 不校验 version 的来源

规则 10 只要求 handler 体里出现 `env!("CARGO_PKG_NAME")` 与 app 键，
**不要求 version 来自 `env!("CARGO_PKG_VERSION")`**。把 version 换成任意字面量，
规则 10 与规则 12 都放行（§3 的正例即是如此）。监控拿到的 version 可能不再是本服务的版本。

### 6.6 规则 12 的 spec 路径是硬编码的

`_OPENAPI` 指向 `api/openapi/cats-openapi-v1.0.1.yaml`。同目录下还有
`api/openapi/cats-openapi-v1.yaml`（v1.0.0 老 spec，本身没有 HealthResponse），
**不在本条范围内**。将来再加一份 spec 也不会被对拍。

### 6.7 规则 18 不覆盖 helm chart 的就绪语义

规则 18 只读 `deploy/k3s/**` 的 Deployment。`deploy/helm/**` 的 18 个 chart 的
readinessProbe 路径由规则 13 校验（路径注册过没有），但"readiness 是不是指到了
不查依赖的 /healthz"**不在规则 18 的范围**。

### 6.8 规则 15 排除 cats-rbac 自身

`cats-rbac` 的单元测试用字面量模拟"调用者角色"，是合法用法，整条跳过（注释里写明了理由）。
新增 crate 时若有同类需求，需要有意识地加进 `_RBAC_SKIP_CRATES`。

### 6.9 规则 10 / 12 的例外清单

`HEALTHZ_SKIP`（cats-mock、m1-s0-smoke）里的 crate，其 /healthz **完全不受形状检查**。
例外腐烂检查只验"该 crate 还在注册 /healthz"，不验"它的形状仍不合法"。

---

## 7. 建议

按优先级：

1. **规则 5 扩大扫描范围**（覆盖缺口，唯一一处）——
   改成与规则 16 同一套"全仓发现 + 扫不到预期数量就 FAIL"的写法，把
   `deploy/k3s/**` 里的 envoy ConfigMap 一并纳入。
2. **给规则 2–8 补扫描器有效性断言**（假绿风险）——
   每条加一个"我扫到了多少东西"的计数 + 阈值下限，照规则 9–19 的写法。
   规则 2–4 / 6 / 19 的对象是 compose 与源码，可断言"扫到了 N 个 service / M 个 .rs"；
   规则 5 断言"读到了 N 份 envoy 配置"；规则 7 断言"走过了 N 个 crate"。
3. **规则 8 的矩阵文件缺失应当报错**——从 `note` 改成 `err`。
4. **规则 10 补 version 来源校验**——要求 handler 体里出现 `env!("CARGO_PKG_VERSION")`。
5. **把 `deploy/scripts/lint-selfcheck.py` 接进 CI**——每次改 `lint-compose.py` 后跑一次，
   哪条规则失去了牙齿会当场报出来，而不是等到下一次事故。
   **当前状态：已接入**（`.github/workflows/ci-rust-test.yaml` 的
   「Self-audit the compose linter (rule fault injection)」步骤，
   命令 `python deploy/scripts/lint-selfcheck.py`）。
6. **规则 6 扩展到 k3s / helm 注入的 env**；**规则 18 扩展到 helm chart 的就绪语义**；
   **规则 12 的 spec 路径改成目录级发现**——这三项是范围扩展，成本较高，优先级低于前 5 项。
7. **新规则落地时同步补审计用例**——`lint-compose.py` 新增规则会让审计脚本的
   清单漂移守卫失败（退出码 1，§2.5）。这是设计意图：门禁不能"加了规则但没人自证"。
   在途期间可用 `--allow-undiscovered` 临时放行。

---

## 8. 复现

```bash
# 1) 脚本自身自检（证明沙箱隔离有效、真实仓库未被改动、lint 能跑、漂移守卫有牙齿）
python deploy/scripts/lint-selfcheck.py --selftest

# 2) 全量审计
python deploy/scripts/lint-selfcheck.py

# 3) 生成报告表格片段（本文件 §3 / §4.2 / §5 的表格即由它产出）
python deploy/scripts/lint-selfcheck.py --markdown

# 4) 在途场景的临时放行（lint-compose.py 刚加了新规则、审计用例还没跟上）
python deploy/scripts/lint-selfcheck.py --allow-undiscovered
```

### 8.1 本次自检运行记录（`--selftest`）

在 `dev` = `d422a66` 的树上跑 `python deploy/scripts/lint-selfcheck.py --selftest`，**退出码 0**，
逐项结果：

| 自检项 | 结果 | 说明 |
| --- | --- | --- |
| lint-compose.py 存在 | OK | 被审计文件可读 |
| 沙箱复制 | OK | 仓库副本落在临时目录，真实仓库只读 |
| 沙箱里未改动的 lint 零报错 | OK | `exit=0`，无报错 —— 基线是绿的 |
| 注入的端口重复被抓到（规则 2 特征） | OK | 报错文本含「宿主端口 8081 被多个 service 声明: auth-service, user-service」 |
| 注入后 lint 以非 0 退出 | OK | `exit=1` |
| 真实仓库未被改动 | OK | 整树 digest 前后一致 |
| PyYAML 可用 | OK | 依赖齐备 |
| 规则清单漂移守卫：当前清单一致 | OK | `discovered=[1..19]` × `audited=[2..19]`，`unaudited=[]`、`stale=[]` |
| 规则清单漂移守卫：能抓到新增规则 | OK | 喂进一份带「规则 99」的副本，守卫报出 `unaudited=[99]` |

退出码行为另测：清单漂移时脚本返回 **1**；加 `--allow-undiscovered` 返回 **0**。

### 8.2 本次全量审计运行记录

在 `dev` = `d422a66` 的树上跑 `python deploy/scripts/lint-selfcheck.py`，**退出码 0**：

| 项 | 值 |
| --- | --- |
| 审计时间 | 2026-10-25T03:38:55 |
| 被审计文件 commit | `d422a66070ec4be2fedd8beceb0518bb74e14ad0` |
| 被审计文件 sha256 | `809b7055bc2687126256d02c3cf187ed775b78e8335b9fcf18caa58e8686d02f` |
| 规则清单漂移守卫 | 清单一致 —— 声明的 18 条规则（2–19）全部有故障注入用例 |
| 逐规则结果 | **自证通过 18 条**（规则 2–19，逐条反例 + 正例全过） |
| 多站点覆盖验证 | 8 项通过 / 1 项证实覆盖缺口（规则 5，见 §4.2） |
| 扫描器失效注入 | 规则 9–19 `guard_effective`；规则 2–8 `fake_green_confirmed`（无守卫，见 §5） |
| 退出码 | 0（覆盖缺口默认只提醒，`--strict` 可令其非 0） |

审计时间与被审计文件的指纹见文件头；被审计的 `deploy/scripts/lint-compose.py`
在本工作树内**未被本次审计改动**（本次只改了 `lint-selfcheck.py` 与本报告两个文件）。
