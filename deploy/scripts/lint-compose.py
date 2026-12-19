#!/usr/bin/env python3
"""
lint-compose.py — docker-compose-mvp.yml 的静态不变量检查

为什么需要它：2026-10-04 修的 12 处缺陷里，有几处**读代码看不出来**，
只能真正跑起来才暴露。手工修完没有闸门的话，它们会再退化。

本脚本在**不需要构建镜像、不需要起容器**的前提下，检查这些曾经出过事的
不变量。每条都注明它挡住的是哪一次真实事故。

用法:
    python deploy/scripts/lint-compose.py
    # 或在 CI 里
    python deploy/scripts/lint-compose.py && echo "compose 静态检查通过"
"""

import io
import os
import re
import sys
from collections import defaultdict

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 可选位置参数: [compose_path] [envoy_path]
# 加这个是为了能对**历史版本**的编排做双向验证——把旧 compose 喂进来，
# 必须报出当年那些违规。只看当前版本"全绿"证明不了检查还有牙齿。
COMPOSE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "deploy", "docker-compose-mvp.yml")
ENVOY = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    ROOT, "deploy", "envoy-mvp.yaml")

errors = []
notes = []


def err(msg):
    errors.append(msg)


def note(msg):
    notes.append(msg)


with io.open(COMPOSE, encoding="utf-8") as f:
    doc = yaml.safe_load(f)

services = doc.get("services") or {}

# 启动时会执行某个特定 binary 的 service。
# 这些必须显式写 command:——否则会继承 Dockerfile.runtime 的
# `CMD ["/usr/local/bin/cats-bff"]`，容器里跑的就不是它自己了。
#
# 真实事故: ai-gateway 没有 command，容器里跑的是 cats-bff，
# 于是同一份编排里出现两个 cats-bff 而 ai-gateway 根本没启动。
# 它的 REST_BIND_ADDR / GRPC_BIND_ADDR 无人读取，实际监听 8097。
MUST_DECLARE_COMMAND = [
    "ai-gateway", "translation-core", "auth-service", "user-service",
    "project-service", "task-service", "file-service", "notification-service",
    "report-service", "audit-service", "worker-service", "cats-bff",
]

for name in MUST_DECLARE_COMMAND:
    s = services.get(name)
    if s is None:
        err("service '%s' 不存在（ MUST_DECLARE_COMMAND 里列了它）" % name)
        continue
    if not s.get("command"):
        err("service '%s' 没有显式 command —— 会继承镜像 CMD"
            "（即跑成 cats-bff）。这是 ai-gateway 踩过的坑。" % name)

# 宿主端口不能重复
# 真实事故: ai-gateway 与 cats-bff 都映射 127.0.0.1:8090，
# docker compose up 直接报 "port is already allocated"。
host_ports = defaultdict(list)
for name, s in services.items():
    for p in s.get("ports") or []:
        if not isinstance(p, str):
            continue
        parts = p.split(":")
        if len(parts) < 2:
            err("service '%s' 的端口声明 '%s' 解析不了" % (name, p))
            continue
        # 形如 "127.0.0.1:8090:8090" 或 "8090:8090"
        # 宿主端口是**倒数第二段**——从左边数会被 IP 前缀带偏
        hport = parts[-2]
        if not hport.isdigit():
            err("service '%s' 的端口声明 '%s' 里宿主端口不是数字" % (name, p))
            continue
        host_ports[int(hport)].append(name)
for port, owners in sorted(host_ports.items()):
    if len(owners) > 1:
        err("宿主端口 %d 被多个 service 声明: %s —— up 会失败"
            % (port, ", ".join(sorted(owners))))

# 有 DATABASE_URL 的 service，其库必须被 db-init 建出来
# 真实事故: compose 只建了默认库 postgres，而 8 个 service 的 DATABASE_URL
# 指向 auth_db / user_db / ... 没有人创建 —— 服务能起、healthz 能过，
# 第一个业务请求就是 relation does not exist。
init_script = os.path.join(ROOT, "deploy", "scripts", "init-databases.sh")
with io.open(init_script, encoding="utf-8") as f:
    init_src = f.read()

db_users = {}
for name, s in services.items():
    url = ((s.get("environment") or {}) or {}).get("DATABASE_URL")
    if not url:
        continue
    db = url.rsplit("/", 1)[-1].split("?")[0]
    db_users.setdefault(db, []).append(name)

for db, users in sorted(db_users.items()):
    if db == "postgres":
        continue          # 服务直连默认库是允许的
    # 在 init-databases.sh 里查这个名字是否被建过
    if ("[%s]" % db) not in init_src and ('"%s"' % db) not in init_src:
        err("库 '%s' 被 %s 使用，但 init-databases.sh 不会创建它"
            % (db, ", ".join(sorted(users))))
    else:
        note("库 %-20s <- %s" % (db, ", ".join(sorted(users))))

# 每个依赖数据库的 service 都必须等 db-init 完成
# 少了这个，compose 会并行起服务和建库，出现竞态。
for db, users in sorted(db_users.items()):
    if db == "postgres":
        continue
    for name in users:
        dep = (services.get(name) or {}).get("depends_on") or {}
        cond = dep.get("db-init") if isinstance(dep, dict) else None
        if isinstance(dep, dict) and "db-init" not in dep:
            err("service '%s' 用了库 '%s' 但 depends_on 里没有 db-init"
                % (name, db))

# 声明了 *_TOPIC 的 service 必须等 kafka-init（topic 是显式建的）
# 真实事故: KAFKA_AUTO_CREATE_TOPICS_ENABLE=false，topic 不显式建就收不到消息。
#
# 更正（2026-10-04）：本规则原先的注释写的是"两个 consumer 各自等一个 topic"，
# 那是错的。全仓只有 audit-service 读 *_TOPIC，而且它的 consumer 走的是
# REST proxy（KAFKA_REST_URL），不是 broker；notification-service 当时
# 声明的 KAFKA_NOTIFICATIONS_TOPIC 根本没有任何源码读过。注释比代码更自信，
# 会让下一个人以为 Kafka 已经接通。
for name, s in services.items():
    env = (s.get("environment") or {}) or {}
    topics = [v for k, v in env.items() if k.endswith("_TOPIC")]
    if not topics:
        continue
    dep = s.get("depends_on") or {}
    if isinstance(dep, dict) and "kafka-init" not in dep:
        err("service '%s' 监听 topic %s，但 depends_on 里没有 kafka-init"
            % (name, topics))

# envoy 配置里每个 http_filter 都必须有 typed_config
# 真实事故: envoy.filters.http.router 只写了 name 没写 @type，
# envoy 启动即崩: "Didn't find a registered implementation for
# 'envoy.filters.http.router' with type URL: ''"
#
# 2026-12-19（Sprint 4 T-29）：原来只扫 deploy/envoy-mvp.yaml 一份，
# k3s 生产 ConfigMap 里的 envoy 不在范围内 —— 与规则 16 修过的
# 「一个只看一个文件的检查证明不了边缘是安全的」同形缺口。
# 现在复用规则 16 的 _discover_envoy_configs() 全仓发现（独立 bootstrap +
# ConfigMap 内嵌两类形态），逐份检查。函数体在此定义，执行调用放在
# _discover_envoy_configs 定义之后（Python 自上而下， helper 在后文）。
_rule5_configs = 0


def _check_envoy_typed_config(envoy, label):
    for lst in (envoy.get("static_resources") or {}).get("listeners") or []:
        for fc in lst.get("filter_chains") or []:
            for filt in fc.get("filters") or []:
                tcfg = ((filt.get("typed_config") or {})
                        .get("@type")
                        if isinstance(filt.get("typed_config"), dict)
                        else None)
                if not tcfg:
                    err("规则 5 [%s] envoy filter '%s' 缺 typed_config.@type —— envoy 会启动即崩"
                        % (label, filt.get("name")))
                http_filters = ((filt.get("typed_config") or {})
                                .get("http_filters")
                                if isinstance(filt.get("typed_config"), dict)
                                else None) or []
                for hf in http_filters:
                    if not isinstance(hf.get("typed_config"), dict):
                        err("规则 5 [%s] envoy http_filter '%s' 缺 typed_config —— envoy 会启动即崩"
                            % (label, hf.get("name")))

# compose 注入的每个 env 变量，必须真的被该 service 的源码读过
#
# 真实事故（2 处，都在这一条上）:
#   1. cats-bff: compose 写 BIND_ADDR，而 config.rs 读的是 SERVICE_BIND_ADDR
#      —— 于是 bff 默默用了默认 8097，端口映射指向无人监听的 8080。
#   2. compose 给 cats-bff 设的 TASK_SERVICE_URL / USER_SERVICE_URL 根本没生效，
#      因为变量名在源码里根本不存在（对应缺失该变量的默认值指向 localhost）。
#
# 反过来也要查: 源码里 `env::var("X")` **没有默认值**（没跟 unwrap_or_else）
# 而 compose 又没提供 X —— 那种情况运行期会直接报错。
#
# 这一条把"人肉比对变量名"变成机械检查。变量名写错是拼写级错误，
# 但后果是整个 service 静默走默认值——最难自查的一类。
#
# 2026-10-04 扩展后又抓到 8 处，其中 1 处是真 P0:
#   translation-core: compose 与架构书给 GRPC_BIND_ADDR=0.0.0.0:50051，
#   而 main.rs 只读 BIND_ADDR（默认 8090）—— 容器实际监听 8090，宿主 50051
#   映射到的端口上什么都没有，而 worker-service 与 cats-bff 的
#   TRANSLATION_CORE_URL 都指向 translation-core:50051。整条链路静默不通。
import glob
import re

ENV_RE = re.compile(r'env::var\(\s*"([A-Z0-9_]+)"\s*\)')
HAS_DEFAULT_RE = re.compile(r'env::var\(\s*"([A-Z0-9_]+)"\s*\)\s*\.')
# 这些是标准库/运行时变量，不是业务配置，不参与比对
IGNORED_ENV = {"CARGO_HOME", "RUST_LOG", "PATH", "HOME", "HOSTNAME", "PWD",
               "PROTOC", "CARGO_TARGET_DIR"}

# service 目录名 -> compose 里的 service 名（默认同名）
SERVICE_DIR = {
    "ai-gateway": "cats-ai-gateway",
    "translation-core": "translation-core",
    "cats-bff": "cats-bff",
}

# crate 内的 path 依赖写法有两种:
#   foo = { path = "../common" }
#   foo.path = "../common"
PATH_DEP_INLINE = re.compile(r'^\s*([A-Za-z0-9_-]+)\s*=\s*\{[^}]*?path\s*=\s*"([^"]+)"',
                             re.M)
PATH_DEP_DOTTED = re.compile(r'^\s*([A-Za-z0-9_-]+)\.path\s*=\s*"([^"]+)"', re.M)


def in_repo_src_dirs(crate_dir):
    """本 crate 的 src，加上它在仓内 path 依赖的 src。

    只扫自己的 src 会误报：service 把配置读取委托给共享 crate 时，
    变量在依赖里而不在自己这里。宁可多扫，不可错杀。
    """
    dirs = [os.path.join(crate_dir, "src")]
    cargo_toml = os.path.join(crate_dir, "Cargo.toml")
    if not os.path.isfile(cargo_toml):
        return dirs
    with io.open(cargo_toml, encoding="utf-8") as f:
        raw = f.read()
    paths = [m.group(2) for m in PATH_DEP_INLINE.finditer(raw)]
    paths += [m.group(2) for m in PATH_DEP_DOTTED.finditer(raw)]
    for rel in paths:
        dep_dir = os.path.normpath(os.path.join(crate_dir, rel))
        dep_src = os.path.join(dep_dir, "src")
        if os.path.isdir(dep_src):
            dirs.append(dep_src)
    return dirs


for name, s in sorted(services.items()):
    env_block = (s.get("environment") or {}) or {}
    if not env_block:
        continue
    dirname = SERVICE_DIR.get(name, name)
    crate_dir = os.path.join(ROOT, "crates", dirname)
    if not os.path.isdir(os.path.join(crate_dir, "src")):
        continue

    # 收集该 service（含仓内 path 依赖）源码里出现过的 env::var("X")
    read_vars = set()
    no_default = set()
    for src_dir in in_repo_src_dirs(crate_dir):
        for rs in glob.glob(os.path.join(src_dir, "**", "*.rs"), recursive=True):
            with io.open(rs, encoding="utf-8") as f:
                src = f.read()
            read_vars.update(ENV_RE.findall(src))
            for m in re.finditer(r'env::var\(\s*"([A-Z0-9_]+)"\s*\)(.*)', src, re.S):
                # env::var("X").map(...) / .unwrap_or_else(...) 都算有默认值；
                # 只跟到本行/分号为止的粗略判断，宁可少报也不误报
                tail = m.group(2)[:120]
                if ".unwrap_or" in tail or ".map(" in tail or ".ok()" in tail:
                    continue
                no_default.add(m.group(1))

    for var in sorted(env_block):
        if var in IGNORED_ENV:
            continue
        if var not in read_vars:
            err("service '%s' 设了环境变量 %s，但 %s 的源码里**没有任何 env::var(\"%s\")**"
                " —— 变量名对不上，配置会被静默忽略" % (name, var, dirname, var))

    for var in sorted(no_default - IGNORED_ENV):
        if var not in env_block:
            note("注意: %s 读 %s 且无默认值，compose 未提供" % (dirname, var))

# ---------------------------------------------------------------------
# 规则 7: src/ 下每个 .rs 文件都必须真的被编译
#
# 真实事故（2026-10-04 实证）: 12 个 crate 里有 5731 行 .rs 从未被编译。
# Rust 2018 起必须显式 `mod` 声明，而这一批 crate 的 lib.rs 只声明了
# version()/name()，磁盘上却躺着一整套业务实现:
#
#   translation-core  service.rs(174 行真实编排逻辑) / qa.rs / db.rs /
#                     tm.rs / glossary.rs / ai_gateway.rs —— 共 550 行
#   worker-service    scheduler.rs(84 行 run_scheduler_loop) / state.rs /
#                     handlers.rs —— 共 170 行
#   common            error.rs(550 行) —— lib.rs 里另有一份 inline 的 CatsError
#   cats-mock         2899 行, lib.rs 文档宣称提供 http/db/infra/data 四个模块
#   其余 8 个 crate   各自的 state.rs / models.rs 等
#
# 【更正 · 2026-10-05】上面这两行是**假账**，不要当作现状：
#   - cats-mock 那 2899 行**从来不是孤儿**。`cats-mock/src/lib.rs` 一直声明着
#     `pub mod data; pub mod db; pub mod http; pub mod infra; pub mod smoke;`，
#     而 `cargo check -p cats-mock` 一直通过。它会被误报，是因为
#     reachable_rs 的可达性一行 bug（把 `mod` 声明恒定相对 src_dir
#     解析，从不进入子目录），已修。详见下方 ORPHAN_BASELINE
#     内的撤回记录。
#   - "其余 8 个 crate 各自的 state.rs / models.rs"也不成立：
#     逐项查过后，5 个 state.rs 已于 2026-10-05 删除（见下方
#     ORPHAN_BASELINE 的逐项调查结论），models.rs 则从未被证实为孤儿。
#
# 为什么难发现: 文件在、代码完整、注释和文档都像那么回事，
# 但 binary 启动后只注册 /healthz。487 个测试和 12 路 healthz 全绿，
# 都不能证明这些代码存在——因为它们根本没进编译。
#
# 实证方式: 往 error.rs 里注入一行语法错误后 `cargo check -p cats-common`
# 仍然 15.55s 成功退出 0。若它真被编译，rustc 必然报错。
#
# 已知存量列入基线（gate new violations），清债方式见 v0.4 §未接项。
ORPHAN_BASELINE = {
    # 2026-10-05: upstream_passthrough.rs 已接线（第 1 步）。
    # 剩余 4 项仍未接入 —— routes.rs / grpc_clients.rs 是另两步，
    # upstream/{auth,projects,tasks}.rs 一直被 upstream/mod.rs 声明着，
    # 它们留在基线里是 lint 自身的历史遗留（见 BACKEND_STATUS_v0.4 §4.1c）。
    # 2026-10-05: cats-bff 三步全部接完，孤儿清零。
    #   1) upstream_passthrough.rs  2) grpc_clients.rs  3) routes.rs

    # 2026-10-05 移除 cats-mock 整项（原 12 个文件 / 2899 行）。
    #
    # 那一条**全是 reachable_rs 的 bug 造出来的假账**，不是真孤儿：
    # `cats-mock/src/lib.rs` 一直声明着
    #     pub mod data; pub mod db; pub mod http; pub mod infra; pub mod smoke;
    # 而旧实现恒把 `mod` 声明相对 `src_dir` 解析，于是 `mod data;` 去找
    # `src/data.rs`（不存在），**从不进入 `src/data/` 目录**。
    # 证据：`cargo check -p cats-mock` 一直通过 —— 真孤儿编不过。
    #
    # 也就是说 BACKEND_STATUS_v0.4 §4.1 里「cats-mock 2899 行孤儿
    # （lib.rs 宣称四模块却一个都没声明）」这句**是错的**，在此显式撤回。
    # 真正的孤儿存量因此从「7 crate / 3963 行」降到「6 crate / 558 行」。
    # 2026-10-05 移除 6 项（file-service/storage.rs + 5 个 state.rs，合计 155 行）。
    #
    # 逐项调查结论 —— 这 6 个文件**不是"等着被接线"的半成品，而是已经被
    # 取代的旧稿或零引用的第二份定义**。接线只会让门禁变绿，不会让代码变活。
    #
    # 1) file-service/src/storage.rs（63 行）
    #    被 src/handlers.rs 内联重写取代。两套实现的语义直接冲突：
    #      - 分区键：storage.rs 按 org_id，handlers.rs 按 workspace_id
    #      - 根目录：storage.rs 硬编码相对路径 var/files/（相对 cwd），
    #        handlers.rs 读 FILE_STORAGE_ROOT，缺省落到 temp_dir()/file-storage
    #      - 文件名：storage.rs 把用户传入的 name 拼进路径并过滤 `/ \ . \0`，
    #        handlers.rs 用纯 uuid + .bin
    #    权威是 workspace_id：migrations/20260920_0001_init.sql 建表用
    #    workspace_id + storage_path，索引建在 (workspace_id, sha256) 上；
    #    两份更早的迁移（0001_init_file_db.sql / 20260919_0001_init.sql）
    #    注释里明确写了 org_id 是"旧版约定，已被 workspace_id 取代"。
    #    附带删掉 2 个假测试：ensure_base_dir_succeeds 算了路径、删了目录、
    #    设了环境变量，但从未调用被测函数；path_traversal_protection_strips_dots
    #    把过滤逻辑抄了一遍而非调用 write_file，改生产代码它照样绿。
    #
    # 2) file-service / notification-service / project-service / report-service
    #    各自的 state.rs（17~24 行）
    #    AppState 只在文件内部出现，crate 内无任何其它引用；4 个 crate 的
    #    main.rs 都是**分别**注册 web::Data::new(pool) 和
    #    web::Data::new(rbac_checker) 两个独立参数 —— 活设计本来就不是
    #    "一个合并的 AppState"。
    #    关键：给 lib crate 加 `pub mod state;` **不会**产生 dead_code 警告
    #    （pub 且从 crate root 可达的项不被标记），所以"加 mod"的效果是
    #    把"零调用方、门禁看得见"变成"零调用方、门禁看不见"。
    #
    # 3) task-service/src/state.rs（17 行）
    #    与上面 4 个不同：权威已经定了。task-service 的 src/handlers.rs 自己
    #    定义了一个 AppState 且它是活的 —— web::Data<AppState> 出现 6 次，
    #    main.rs 确实注册了 web::Data::new(state)。这个孤儿文件是给一个
    #    "已经存在且正在使用"的类型又写了一份定义。
    #
    "notification-service": ["consumer.rs"],
    # 2026-10-05 保留 consumer.rs（69 行）：它**不是**旧稿。
    #   process_event 是真代码（反序列化 KafkaEvent → db::insert_from_event 真落库），
    #   kafka_event_round_trip 是真测试。但 run_consumer_loop 依赖的 poll_once
    #   恒返回 Ok(0)，接上去等于多 spawn 一个永远 5 秒一轮空转的任务；
    #   main.rs 目前完全没 spawn 任何 consumer。文件自己的文档注释写明
    #   "真实 Kafka 集成留 Sprint 2" —— 它自己声明是占位符。
    #   保留在基线里，正是为了避免"占位符被当成已完成"。
    # 已于 2026-10-04 接线、因此从基线移除的有 4 个 crate:
    #   common            error.rs（550 行共享错误体系）
    #   cats-rbac         service_helpers.rs（178 行）
    #   translation-core  6 个模块（550 行，含 4 个 RPC 的 gRPC 实现）
    #   worker-service    3 个模块（170 行，含抢占→派发→回写调度器）
    # 合计约 1450 行从"写在磁盘上"变成"真的在编译"。
    # 它们若再次掉出编译，规则 7 会重新 FAIL —— 这正是基线的用法。
}

MOD_RE = re.compile(r'^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+(\w+)\s*;', re.M)


def _mod_search_dirs(path, src_dir):
    """一个文件里的 `mod x;` 可能落在哪些目录（Rust 2018 规则）。

    - `src/lib.rs` / `src/main.rs` / `src/foo/mod.rs` → 同目录
    - `src/foo.rs`                        → 先 `src/foo/`，再退回 `src/`（旧式）
    """
    base = os.path.dirname(path)
    stem = os.path.basename(path)
    if stem in ("lib.rs", "main.rs", "mod.rs"):
        return [base]
    return [os.path.join(base, stem[:-3]), base]


def reachable_rs(src_dir):
    """从 lib.rs / main.rs 出发做传递闭包，返回真正会编译的相对路径集合。

    2026-10-05 修：**`mod` 声明必须相对「当前文件所在目录」解析，不能恒定
    相对 `src_dir`。**

    原实现恒用 `os.path.join(src_dir, ...)`，于是走到 `src/upstream/mod.rs`
    时，它的 `pub mod auth;` 被解析成 `src/auth.rs` —— 不存在，于是**不往下
    走**。结果 `upstream/{auth,projects,tasks}.rs` 明明被 `upstream/mod.rs`
    声明着（crate 能构建就是证明），却被规则 7 报成孤儿。

    这个 bug 的危害不是"多报了 3 个文件"，而是**它会掩盖真正的孤儿**：只要一个
    crate 用子目录组织模块，那整个子目录的可达性就是瞎的 —— 里面真躺着一个
    没被声明的文件，规则 7 也看不见。

    顺带按 Rust 2018 规则补上 `src/foo.rs` 声明 `mod bar;` 解析到
    `src/foo/bar.rs` 的情形（旧式 `src/bar.rs` 仍作回退）。
    """
    found = set()
    frontier = [os.path.join(src_dir, n) for n in ("lib.rs", "main.rs")
                if os.path.isfile(os.path.join(src_dir, n))]
    while frontier:
        path = frontier.pop()
        rel = os.path.relpath(path, src_dir).replace("\\", "/")
        if rel in found:
            continue
        found.add(rel)
        with io.open(path, encoding="utf-8") as f:
            mods = MOD_RE.findall(f.read())
        for m in mods:
            placed = False
            for d in _mod_search_dirs(path, src_dir):
                for cand in (m + ".rs", m + "/mod.rs"):
                    cp = os.path.join(d, *cand.split("/"))
                    if os.path.isfile(cp):
                        frontier.append(cp)
                        placed = True
                        break
                if placed:
                    break
    return found


crates_root = os.path.join(ROOT, "crates")
orphan_total = 0
orphan_crates = 0
for crate_name in sorted(os.listdir(crates_root)):
    src_dir = os.path.join(crates_root, crate_name, "src")
    if not os.path.isdir(src_dir):
        continue
    on_disk = set()
    for dp, _, fns in os.walk(src_dir):
        for fn in fns:
            if fn.endswith(".rs"):
                on_disk.add(os.path.relpath(os.path.join(dp, fn), src_dir)
                            .replace("\\", "/"))
    if not on_disk:
        continue
    orphans = sorted(on_disk - reachable_rs(src_dir))
    if not orphans:
        continue
    baseline = set(ORPHAN_BASELINE.get(crate_name, []))
    new_ones = [o for o in orphans if o not in baseline]
    stale = sorted(baseline - set(orphans))
    orphan_crates += 1
    orphan_total += sum(
        len(io.open(os.path.join(src_dir, *o.split("/")), encoding="utf-8")
            .read().splitlines())
        for o in orphans
    )
    for o in new_ones:
        err("crate '%s' 的 src/%s 没被任何 mod 声明引用 —— 写了但永远不会编译"
            % (crate_name, o))
    for o in stale:
        err("基线里列了 crate '%s' 的 src/%s，但它现在已被编译，"
            "请把它从 ORPHAN_BASELINE 里删掉（否则基线会腐烂）"
            % (crate_name, o))

if orphan_crates:
    note("存量死代码: %d 个 crate 共 %d 行 .rs 从未编译（已列入 ORPHAN_BASELINE，"
         "新增会 FAIL）" % (orphan_crates, orphan_total))

# ---------------------------------------------------------------------
# 规则 8: 每个产出二进制的 crate 都必须在 ci-docker-build 的
# matrix 里——否则部署侧拿不到镜像
#
# 2026-10-05 新增。发现过的真实缺陷：cats-ai-gateway 一直有
# src/main.rs（产出二进制），也被 compose 声明为一个服务，但**不在**
# ci-docker-build 的 matrix 里。它因此永远没有对应的 Harbor 镜像。
#
# 为什么一直没人发现：本地 compose 走的是**另一条路径**——
# `deploy/Dockerfile.runtime` 产出单一个含**全部二进制**的
# `cats-runtime:latest`，所以本地 `docker compose up` 一切都能跑。
# 只有 CI 输出的 per-service 镜像才会显出缺口。
#
# 所以这条规则的价值不在于“查出一个有问题的服务”，
# 而在于**把一类静默漂移变成可发现的**：以后新增任何服务
# crate，未加入 matrix 就会 FAIL。
NOT_A_SERVICE = {
    # m1-s0-smoke 产出二进制，但它是烟雾测试工具，不是一个需要
    # 镜像的服务。需要新增时在这里加一行并写下理由——
    # 本意是强制一次有意识的决定，而不是默认忽略。
    "m1-s0-smoke",
}


def _service_crates():
    """ci-docker-build matrix 里列出的 crate 名。"""
    p = os.path.join(ROOT, ".github", "workflows", "ci-docker-build.yaml")
    if not os.path.isfile(p):
        return None
    txt = io.open(p, encoding="utf-8").read()
    # matrix 里的写法是 `- service: X` 换行后 `crate: Y`，
    # 不是同一行的 `- crate: X`——之前的正则只能匹配
    # 它们之间的 `-` 和 `service:`，所以始终返回空集，
    # 规则 8 会把全部 18 个 crate 都报成缺失。
    return set(re.findall(r"(?m)^\s*crate:\s*(\S+)\s*$", txt))


def _binary_crates():
    """workspace 里所有有 src/main.rs 的 crate（即会产出可执行文件的）。"""
    p = os.path.join(ROOT, "Cargo.toml")
    if not os.path.isfile(p):
        return set()
    txt = io.open(p, encoding="utf-8").read()
    i = txt.find("members")
    j = txt.find("]", i)
    if i < 0 or j < 0:
        return set()
    out = set()
    for name in re.findall(r'"crates/([^"]+)"', txt[i:j]):
        if os.path.isfile(os.path.join(ROOT, "crates", name, "src", "main.rs")):
            out.add(name)
    return out


_matrix = _service_crates()
if _matrix is None:
    note("规则 8 跳过：找不到 .github/workflows/ci-docker-build.yaml")
else:
    _bins = _binary_crates() - NOT_A_SERVICE
    for _missing in sorted(_bins - _matrix):
        err("crate '%s' 会产出二进制，但不在 ci-docker-build 的 matrix 里"
            " —— 部署侧拿不到它的镜像" % _missing)
    for _stale in sorted(_matrix - _bins):
        err("ci-docker-build matrix 里的 crate '%s' 不再产出二进制"
            "（src/main.rs 没了）—— 请从 matrix 里删掉" % _stale)

# ---------------------------------------------------------------------
# 规则 9: 全仓库零引用的 pub 函数
#
# 规则 7 管的是"文件级"孤儿（.rs 从未被编译）；这一条管**函数级**：
# 文件在编译、pub 函数也在编译，但没有任何调用方——既无生产调用，也无
# 任何测试引用（内联 #[cfg(test)] mod tests 与 tests/ 目录同样算引用）。
#
# 2026-10-06 新增。一次性清掉 22 个（20 删 + 2 接线），基线因此为空。
# 详见 BACKEND_STATUS_v0.4 §4.1j。
#
# 扫描算法：不用正则找调用点，而是**一次遍历收集每个候选名在全仓库的出现位置**，
# 再把命中按"是否落在 #[cfg(test)] 块内"分成 DEF / PROD-USE / TEST-USE，
# 只有 DEF>=1 且 PROD-USE=0 且 TEST-USE=0 的才算零引用。
#
#   （早前两版扫描器分别漏掉裸调用 `foo(x)`、以及只统计 tests/ 目录而漏掉
#     内联 #[cfg(test)] mod tests。两次都把"已被调用"误报成"零引用"。）

_DEADCODE_MIN_PUB_FNS = 120

# 名称本身由 derive / trait / 框架消费，不存在文本调用点
_DEADCODE_SKIP = {
    "new", "default", "from", "into", "from_str", "from_slice", "clone", "fmt",
    "get", "set", "iter", "next", "build", "run", "start", "main", "as_ref",
    "as_str", "as_bytes", "as_mut", "drop", "eq", "ne", "hash", "deref",
    "deref_mut", "to_string", "to_vec", "to_path_buf", "clone_from",
    "serialize", "deserialize", "source", "cause", "add", "sub", "not",
    "serialize_struct", "serialize_field", "end", "visit_str", "visit_map",
}

# 已知存量。新增即 FAIL；本表里已不成立的条目同样 FAIL（要顺手删掉）。
# 新增例外必须在这里加一行并写下理由，强制一次有意识的决定。
DEADCODE_BASELINE = {
    # 2026-10-06 一次性清零：22 个（20 删 + 2 接线），故基线为空。
}


def _cfg_test_lines(lines):
    """{行号: 是否在 #[cfg(test)] 块内}，按大括号配平计算。"""
    flags = {}
    in_test = False
    depth = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        if not in_test:
            if re.search(r"#\s*\[\s*cfg\s*\(\s*test\s*\)\s*\]", line):
                j = i
                while j < len(lines) and "{" not in lines[j]:
                    j += 1
                if j < len(lines):
                    depth = lines[j].count("{") - lines[j].count("}")
                    in_test = True
                    for k in range(i, j + 1):
                        flags[k + 1] = True
                    i = j + 1
                    continue
        else:
            depth += line.count("{") - line.count("}")
            flags[i + 1] = True
            if depth <= 0:
                in_test = False
        i += 1
    for k in range(1, len(lines) + 1):
        flags.setdefault(k, False)
    return flags


_FN_DEF_RE = re.compile(r"^\s*pub(?:\([^)]*\))?\s+(?:default\s+)?(?:const\s+)?"
                        r"(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _deadcode_scan():
    """返回 (零引用清单, 收集到的 pub fn 总数, 扫描文件数)"""
    # 未编译文件由规则 7 的 ORPHAN_BASELINE 记账，不参与本规则（否则重复报）
    orphan = set()
    for crate, names in ORPHAN_BASELINE.items():
        sub = SERVICE_DIR.get(crate, crate)
        for n in names:
            orphan.add("crates/%s/src/%s" % (sub, n))

    files = []
    for dp, dn, fns in os.walk(os.path.join(ROOT, "crates")):
        dn[:] = [d for d in dn if d not in ("target", ".git")]
        for fn in fns:
            if not fn.endswith(".rs"):
                continue
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, ROOT).replace("\\", "/")
            if rel in orphan:
                continue
            lines = io.open(full, encoding="utf-8", errors="replace").read().splitlines()
            files.append((rel, lines, _cfg_test_lines(lines)))

    # 第一遍：所有 pub fn 定义
    defs = defaultdict(list)
    for rel, lines, _flags in files:
        for i, line in enumerate(lines, 1):
            m = _FN_DEF_RE.match(line)
            if m:
                defs[m.group(1)].append((rel, i))

    candidates = set(n for n in defs
                     if n not in _DEADCODE_SKIP and not n.startswith("test_"))

    # 第二遍：一次遍历收集每个候选名的出现位置
    occ = defaultdict(list)
    for fi, (_rel, lines, _flags) in enumerate(files):
        for i, line in enumerate(lines, 1):
            for m in _IDENT_RE.finditer(line):
                nm = m.group(0)
                if nm in candidates:
                    occ[nm].append((fi, i))

    zero = []
    for nm, ds in defs.items():
        if nm not in candidates:
            continue
        n_def = n_prod = n_test = 0
        for fi, i in occ.get(nm, []):
            rel, lines, flags = files[fi]
            line = lines[i - 1]
            if (re.search(r"\bfn\s+%s\b" % re.escape(nm), line)
                    and not re.search(r"::\s*fn\s+%s\b" % re.escape(nm), line)):
                n_def += 1
            elif flags.get(i) or "/tests/" in rel:
                n_test += 1
            else:
                n_prod += 1
        if n_def >= 1 and n_prod == 0 and n_test == 0:
            for rel, i in ds:
                zero.append((rel, i, nm))
    zero.sort()
    return zero, len(defs), len(files)


_dead, _n_defs, _n_files = _deadcode_scan()

# 扫描器有效性断言。若 FN_DEF 正则失效 / crates/ 路径写错，一个 pub 函数都
# 收集不到，零引用清单自然是空，下面两条比较都会得到空集 => **门禁恒绿**。
# 这与规则 8 第一版的失效方式同型（正则恒返回空集），见 §4.1h。
if _n_defs < _DEADCODE_MIN_PUB_FNS:
    err("规则 9 失效：只收集到 %d 个 pub fn（阈值 %d）——扫描器大概率没在查任何东西。"
        "请检查 FN_DEF 正则与 crates/ 路径；**空结果不等于没有问题**"
        % (_n_defs, _DEADCODE_MIN_PUB_FNS))
else:
    _found = set(n for _r, _l, n in _dead)
    for _nm in sorted(_found - set(DEADCODE_BASELINE)):
        _where = ["%s:%d" % (r, l) for r, l, n in _dead if n == _nm]
        err("pub fn `%s()` 全仓库零调用方（%d 个定义，prod=0 test=0）: %s"
            " —— 请删掉或接线；**不要用 #[allow(dead_code)] 把门禁刷绿**"
            % (_nm, len(_where), ", ".join(_where[:3])))
    for _nm in sorted(set(DEADCODE_BASELINE) - _found):
        err("DEADCODE_BASELINE 里列了 `%s()`，但它现在已有调用方了，"
            "请把它从基线里删掉（否则基线会腐烂）" % _nm)
_deadcode_n = len(_dead)

# ---------------------------------------------------------------------
# 规则 10: `GET /healthz` 的响应形状全仓统一
#
# 真实事故（2026-10-07 之前，18 个注册了 `/healthz` 的服务对"自己叫什么"
# 有 4 种不同答案）:
#   8 个  {"status":"ok","app":{"name":...,"version":...}}   —— 正确
#   5 个  {"status":"ok","name":...,"version":...}           —— key 是 name 不是 service
#   3 个  {"status":"ok","service":...}                      —— 连 version 都没有
#   1 个  {"status":"ok","service":...,"version":...,"bind_addr":...,"upstreams":{5 个上游}}
#
# 运行期后果不是报错，是**静默的 null**: 任何读 `.service` 的监控脚本在那 5 个
# 服务上拿到 null —— 没有异常、没有告警，只是少了数据。更糟的是那 3 个连
# version 都没有，于是"这个响应是哪一版程序吐的"根本无法回答。
#
# 唯一形状（2026-10-07 起全仓统一）:
#   {"status":"ok","app":{"name":"<CARGO_PKG_NAME>","version":"<CARGO_PKG_VERSION>"}}
#
# `env!("CARGO_PKG_NAME")` 是这条规则的关键: 它按**本 crate** 在编译期展开，
# 所以服务自报的一定是自己，而不是共享库 cats-common 的名字。2026-10-05 修过
# 10 处"自报 cats-common"的同类问题（见 crates/audit-service/tests/
# rbac_audit_read.rs 的回归钉子），本条是它的静态版本。
#
# `upstreams` / `bind_addr` 一律不许回来 —— 它们是内部拓扑，全仓没有任何
# 消费者，而且换个部署形态就过期。
#
# 【静态检查的边界】本条证明的是"源码里写的是这个形状"，**不等于运行时真的
# 返回了它**。要证明端点确实这么回，仍然必须 up 一次、curl 一次。
#
# 不在本条范围内: 形状之外的 healthz 语义（是否真的探活 DB 等）由 /readyz 负责。
HEALTHZ_SKIP = {
    # cats-mock 是给集成测试用的 mock server，不是部署单元（规则 8 的 matrix
    # 里也没有它）。它的 /healthz 故意只有 {"status":"ok"}，而且 handler 是
    # 一个闭包而不是具名函数 —— 被它 mock 的正是"服务自己"，测试替身不该长得
    # 比被替身复杂。
    "cats-mock": "集成测试的 mock server，不是部署单元；healthz 只有 status",
}

# 扫描器有效性断言。2026-10-07 实证: crates/*/src/ 下受本规则检查的
# `/healthz` 注册共 **18 处**，跨 18 个 crate（每个 service crate 恰好一处）；
# 加上 1 个被跳过的非服务 crate（cats-mock）共 19 处。
#
# 阈值取 16 = 18 往下留 2 处余量给合法删除（某个 service 整体下线）。
# 掉到 16 以下几乎不可能是"服务真的少了"，更可能是 route 正则或 crates/ 路径
# 写坏了 —— 而那会让本条恒绿，是最危险的失效方式（同规则 8/9 的失效方式）。
# 空结果不等于没有问题。
#
# 计数口径是**注册处**而不是 crate 数: 某个 crate 若在同一路径注册两次，两处
# 都会被检查（重复注册本身另有提醒），那时站点数会 > crate 数，这是有意的。
_HEALTHZ_MIN_SITES = 16

# `.route("/healthz", ...)`：ANY 版只认"这里注册了 healthz"（handler 可以是
# 闭包，见 cats-mock），FN 版才去取具名 handler。允许跨行 —— notification-service
# 与 project-service 的 main.rs 把参数拆成了 3 行。
_HEALTHZ_ROUTE_ANY_RE = re.compile(r'\.route\(\s*"/healthz"')
_HEALTHZ_ROUTE_FN_RE = re.compile(
    r'\.route\(\s*"/healthz"\s*,\s*web::get\(\s*\)\s*\.\s*to\(\s*'
    r'(?P<h>[A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*)\s*\)')
# 属性宏形式: `#[get("/healthz")]`
# （m1-s0-smoke 曾用此形态，但其 /healthz 装配只存在于 #[cfg(test)] 内、生产侧不存在，
#   已在 T-19 移除；正则保留 —— 扫描能力不应因为当前无人使用而丢失。）
_HEALTHZ_ATTR_RE = re.compile(r'#\s*\[\s*get\(\s*"/healthz"\s*\)\s*\]')
# 函数**定义**: 必须在语句开头，不能是 `handlers::healthz` / `self.healthz`
# 这种调用点或路径末段（`(?:^|(?<=[{};]))` + re.M 排除 `::` / `.` 前缀）。
_HEALTHZ_FN_DEF_RE = re.compile(
    r'(?:^|(?<=[{};]))\s*'
    r'(?:#\s*\[[^\]\n]*\]\s*)*'
    r'(?:pub(?:\([^)\n]*\))?\s+)?'
    r'(?:default\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?'
    r'fn\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)', re.M)
_HEALTHZ_RAWSTR_RE = re.compile(r'r(#+)?"')

_HEALTHZ_PKG_RE = re.compile(r'env!\(\s*"CARGO_PKG_NAME"\s*\)')
# struct 字段 `app:` 或 json 键 `"app":`。`\b` 挡住 `my_app:`（`_` 是词字符，
# app 前面没有边界）；`"app":` 里 app 与 `:` 之间隔着引号，故要单列一条。
_HEALTHZ_APP_RE = re.compile(r'\bapp\s*:|"app"\s*:')
_HEALTHZ_LEAK_KEYS = ("upstreams", "bind_addr")

# 整个函数体就是一次无参调用 —— `fn healthz() -> impl Responder { healthz_response() }`。
# report-service 用的就是这种委托：handler 自己不含任何响应字段，形状在被委托的
# 工厂里。不跟随就会把合法代码判成"不合统一形状"，也会把形状检查落到空白上。
_HEALTHZ_PURE_CALL_RE = re.compile(
    r'^\s*(?:return\s+)?(?P<f>[A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*;?\s*$', re.S)
_HEALTHZ_MAX_DELEGATE_HOPS = 3


def _healthz_payload(crate, def_rel, body):
    """返回真正承载 `/healthz` 响应体的 body，外加跟随过的委托链说明。

    抽不出来时返回 `(None, trail)`。**不要**把"抽不出来"当成"形状正确"——
    那正是本规则最初漏掉 report-service 的方式。
    """
    trail = []
    seen = set()
    cur, rel = body, def_rel
    for _ in range(_HEALTHZ_MAX_DELEGATE_HOPS):
        if cur is None:
            return None, trail
        if _HEALTHZ_APP_RE.search(cur) or _HEALTHZ_PKG_RE.search(cur):
            return cur, trail
        m = _HEALTHZ_PURE_CALL_RE.match(cur)
        if not m:
            return None, trail
        fname = m.group("f")
        if fname in seen:
            return None, trail          # 委托成环
        seen.add(fname)
        defs = _healthz_defs.get(crate, {})
        cands = sorted((c for c in defs.get(fname, []) if c[1] is not None),
                       key=lambda t: (0 if t[0] == rel else 1, t[0]))
        if not cands:
            return None, trail
        trail.append("%s()" % fname)
        rel, cur = cands[0][0], cands[0][1]
    return None, trail


def _strip_line_comments(src):
    """丢掉每行 `//` 之后的全部内容，**保留换行**以便行号不变。

    只做行注释，不做 `/* */` 解析（本仓库在这件事上不用块注释）。这一步是
    必需的: 源码里大量注释直接写着 `/healthz`（例如
    crates/cats-ai-gateway/src/main.rs 关于该路径归属的说明），
    不剥掉就会被当成注册点 —— 这正是
    crates/cats-ai-gateway/tests/healthz_single_registration.rs 踩过的坑。

    但**不能**用 `ln.split("//")[0]` 一刀切: 字符串字面量里出现 `//`（典型是
    URL）不是注释。误剪会把该行后半截连同右大括号一起吃掉，于是括号配平失败、
    函数体解析不出来 —— 而"重新长出 upstreams"恰恰就是本规则要抓的改动，
    那 5 个上游 URL 一旦回来，这条规则就会瞎。逐字符跳过字符串/字符字面量
    才能既剥注释又不伤字符串。
    """
    out = []
    for ln in src.splitlines():
        i = 0
        n = len(ln)
        cut = None
        while i < n:
            c = ln[i]
            if c == '"' or (c == "r" and i + 1 < n and ln[i + 1] in '"#'):
                i = _skip_rust_string(ln, i)
                continue
            if c == "'":
                i = _skip_rust_char(ln, i)
                continue
            if c == "/" and ln[i + 1:i + 2] == "/":
                cut = i
                break
            i += 1
        out.append(ln if cut is None else ln[:cut])
    return "\n".join(out)


def _skip_rust_string(code, i):
    """i 指向 `"` 或 raw 串前缀 `r`/`r#`；返回闭引号之后的位置。"""
    if code[i] == "r":
        m = _HEALTHZ_RAWSTR_RE.match(code, i)
        if m:
            # group(1) 对普通 r"..."（无 # 前缀）是 None —— 2026-12-19 修：
            # game-localization-service 引入 r"..." 原始串后此处 TypeError 崩溃。
            close = '"' + (m.group(1) or "")
            j = code.find(close, m.end())
            return len(code) if j < 0 else j + len(close)
        return i + 1
    j = i + 1
    while j < len(code):
        if code[j] == "\\":
            j += 2
            continue
        if code[j] == '"':
            return j + 1
        j += 1
    return len(code)


def _skip_rust_char(code, i):
    """i 指向 `'`。字符字面量则整体跳过；生命周期（'static/'a）只前进一格。"""
    if i + 1 < len(code) and code[i + 1] == "\\":
        j = code.find("'", i + 2)
        return len(code) if j < 0 else j + 1
    if i + 2 < len(code) and code[i + 2] == "'":
        return i + 3
    return i + 1


def _fn_body(code, start):
    """从 `fn` 定义处按大括号配平取函数体，跳过字符串 / raw 串 / 字符字面量。

    不配平就会把下一个函数的尾巴也算进来，于是"本函数没有 upstreams"会被
    下一个函数里的 upstreams 误判为违规（或反之）。
    返回 (body, body 起始行号)；找不到大括号返回 (None, None)。
    """
    i = code.find("{", start)
    if i < 0:
        return None, None
    n = len(code)
    depth = 0
    open_i = i
    while i < n:
        c = code[i]
        if c == '"' or (c == "r" and i + 1 < n and code[i + 1] in '"#'):
            i = _skip_rust_string(code, i)
            continue
        if c == "'":
            i = _skip_rust_char(code, i)
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return (code[open_i + 1:i],
                        code.count("\n", 0, open_i) + 1)
        i += 1
    return None, None


_healthz_sites = []          # 受本规则检查的注册点（已剔除 HEALTHZ_SKIP）
                             # 元组：(crate, 注册处rel, 注册行, 定义rel, 定义体首行,
                             #        handler名, handler函数体文本)
                             # 函数体一并存下：检查发生在 crate 循环之外，不存下来
                             # 就只能去读那个循环的残留变量（= 最后一个 crate 的）。
_healthz_defs = {}           # crate -> {fn 名: [(rel, body, bline)]}
_healthz_crates = set()       # 上面这些注册点跨了多少个 crate
_healthz_all_sites = defaultdict(int)   # 每个 crate 的注册点总数（含被跳过的）
_healthz_skip_sites = defaultdict(int)  # 每个被跳过 crate 实际找到的注册点数

for _crate in sorted(os.listdir(crates_root)):
    _src_dir = os.path.join(crates_root, _crate, "src")
    if not os.path.isdir(_src_dir):
        continue
    _code = {}
    for _dp, _dn, _fns in os.walk(_src_dir):
        # 只看生产代码。tests/ 不在 src/ 之下，但仍显式剪掉 src/tests/，
        # 免得将来某个 crate 在那里放测试专用路由把计数抬高。
        _dn[:] = [d for d in _dn if d != "tests"]
        for _fn in sorted(_fns):
            if not _fn.endswith(".rs"):
                continue
            _full = os.path.join(_dp, _fn)
            _rel = os.path.relpath(_full, ROOT).replace("\\", "/")
            with io.open(_full, encoding="utf-8", errors="replace") as _f:
                _code[_rel] = _strip_line_comments(_f.read())

    # 具名函数体索引: fn 名 -> [(相对路径, body, body 行号)]
    _defs = defaultdict(list)
    for _rel in sorted(_code):
        for _m in _HEALTHZ_FN_DEF_RE.finditer(_code[_rel]):
            _body, _bline = _fn_body(_code[_rel], _m.start())
            _defs[_m.group("name")].append((_rel, _body, _bline))

    # 逐 crate 留存函数索引: 规则 10/12 要跟随 `healthz_response()` 这类委托,
    # 而检查发生在 crate 循环**之外** —— 只留一个 `_defs` 会让它变成"最后一个
    # crate 的函数表", 于是每个 crate 的 handler 都被解析成别的 crate 的函数。
    _healthz_defs[_crate] = _defs

    for _rel in sorted(_code):
        _src = _code[_rel]
        _hits = []          # (注册行号, 解析用的 handler 名或 None)
        for _m in _HEALTHZ_ROUTE_ANY_RE.finditer(_src):
            _fnm = _HEALTHZ_ROUTE_FN_RE.match(_src, _m.start())
            _hits.append((_src.count("\n", 0, _m.start()) + 1,
                          _fnm.group("h") if _fnm else None))
        for _m in _HEALTHZ_ATTR_RE.finditer(_src):
            _fnm = _HEALTHZ_FN_DEF_RE.search(_src, _m.end())
            _hits.append((_src.count("\n", 0, _m.start()) + 1,
                          _fnm.group("name") if _fnm else None))

        for _reg_line, _handler in _hits:
            _healthz_all_sites[_crate] += 1
            if _crate in HEALTHZ_SKIP:
                _healthz_skip_sites[_crate] += 1
                continue
            _healthz_crates.add(_crate)
            _name = _handler.split("::")[-1] if _handler else None
            _hint = _handler.split("::")[-2] if _handler and "::" in _handler else None
            _drel = _body = _bline = None
            if _name:
                # 同文件优先；其次文件里带最后一级模块名（`handlers::healthz` →
                # handlers.rs）；再否则取第一个候选。两处都会检查，取最可能的那个。
                # body 为 None 的候选直接排除 —— 括号没配平（而不是真的没函数体）
                # 不该悄悄当成"通过"，否则解析失败会变成假绿。
                _cands = sorted((c for c in _defs.get(_name, []) if c[1] is not None),
                                key=lambda t: (0 if t[0] == _rel else 1,
                                               0 if _hint and _hint in os.path.basename(t[0]) else 1,
                                               t[0]))
                if _cands:
                    _drel, _body, _bline = _cands[0]
            _healthz_sites.append((_crate, _rel, _reg_line, _drel, _bline, _name,
                                   _body))

_healthz_n_sites = len(_healthz_sites)
_healthz_n_crates = len(_healthz_crates)

# 扫描器有效性断言: 正则失效 / crates/ 路径写错 ⇒ 一处都收集不到，下面两条
# 校验都拿到空集 ⇒ **门禁恒绿**。这与规则 8/9 的失效方式同型（§4.1h）。
if _healthz_n_sites < _HEALTHZ_MIN_SITES:
    err("规则 10 失效：crates/*/src/ 下只收集到 %d 处 /healthz 注册"
        "（阈值 %d）—— 扫描器大概率没在查任何东西。"
        "请检查 _HEALTHZ_ROUTE_ANY_RE / crates_root 路径；"
        "**空结果不等于没有问题**" % (_healthz_n_sites, _HEALTHZ_MIN_SITES))
else:
    for _site in _healthz_sites:
        _crate, _reg_rel, _reg_line, _drel, _bline, _name, _body = _site
        if _drel is None:
            err("crate '%s' 的 %s:%d 注册了 /healthz，但解析不到 handler 的函数体"
                "（handler=%s；可能是闭包/method 值，也可能大括号没配平）—— "
                "无法确认它返回统一形状。"
                "若这是有意为之的闭包 handler，请把该 crate 加进 HEALTHZ_SKIP "
                "并写下理由" % (_crate, _reg_rel, _reg_line, _name))
            continue
        # 真正的响应体可能在被委托的工厂里（report-service 的
        # `healthz()` → `healthz_response()`）。抽不出来**必须报错**：把
        # "抽不出"当成"形状正确"会让这一处悄悄脱离检查范围。
        _payload, _trail = _healthz_payload(_crate, _drel, _body)
        if _payload is None:
            err("crate '%s' 的 /healthz handler `%s()`（注册于 %s:%d，定义于 %s:%d）"
                "既不含响应字段，又不是可跟随的纯委托（已跟随：%s）—— 无法确认它返回统一形状。"
                "**解析失败不等于形状正确**，不能当成通过"
                % (_crate, _name, _reg_rel, _reg_line, _drel, _bline,
                   " -> ".join(_trail) if _trail else "无"))
            continue
        _bad = []
        if not _HEALTHZ_PKG_RE.search(_payload):
            _bad.append('没有 env!("CARGO_PKG_NAME") —— 会自报共享库的名字而不是本服务')
        if not _HEALTHZ_APP_RE.search(_payload):
            _bad.append('没有 app 键（struct 字段 app: 或 json 键 "app":）')
        for _k in _HEALTHZ_LEAK_KEYS:
            if re.search(r"\b%s\b" % _k, _payload):
                _bad.append("泄漏内部拓扑字段 %s" % _k)
        if _bad:
            err("crate '%s' 的 /healthz handler `%s()`（注册于 %s:%d，定义于 %s:%d%s）"
                "不合统一形状：%s —— 统一形状是 "
                '{"status":"ok","app":{"name":..,"version":..}}；'
                "形状不一致会让读 .service 的监控脚本拿到**静默的 null**"
                % (_crate, _name, _reg_rel, _reg_line, _drel, _bline,
                   ("，委托链 " + " -> ".join(_trail)) if _trail else "",
                   "；".join(_bad)))

# 例外不能腐烂: 跳过清单里的 crate 一旦不再注册 /healthz，说明例外已失效，
# 必须删掉 —— 否则下一个真的不合规的 healthz 会被这条豁免静默放过。
for _skip_crate, _reason in sorted(HEALTHZ_SKIP.items()):
    if _healthz_skip_sites.get(_skip_crate, 0) == 0:
        err("HEALTHZ_SKIP 里列了 crate '%s'（%s），但它的 src/ 下已经找不到 "
            "/healthz 注册了 —— 请把它从 HEALTHZ_SKIP 删掉（否则例外会腐烂，"
            "下一个真的不合规的 healthz 会被静默放过）" % (_skip_crate, _reason))

# 同一 crate 多于一处注册不是本条的错误（两处都被检查了），但重复注册本身
# 值得看一眼：同一路径注册两次，至少有一处收不到请求。
#
# 哪一处收不到，本仓库**实测过**：actix-web 4.15.0 下**先注册的赢**。证据是
# crates/cats-ai-gateway/tests/healthz_single_registration.rs 的
# `first_registration_wins`（注册两个 body 不同的 handler，返回的是先注册那个），
# 该用例在 CI 上通过。cats-ai-gateway 正是因为把 `/healthz` 注册了两次
# （main.rs 一次、api/mod.rs 一次）而让其中一个 handler 运行时永远收不到请求，
# 而它自己的测试因为只 mount 其中一张表所以一直是绿的 —— 见
# BACKEND_STATUS §4.1n。
#
# 所以这里只陈述"重复了"，不替 actix 下结论：语义可能随版本变，而
# `first_registration_wins` 一旦变红就说明本段结论要重新核。
_healthz_dupe = sorted(c for c in _healthz_all_sites
                       if c not in HEALTHZ_SKIP and _healthz_all_sites[c] > 1)
if _healthz_dupe:
    note("规则 10 附带发现：%s 在 src/ 下各有 %s 处 /healthz 注册 —— "
         "两处都已被本规则检查，但重复注册意味着其中一处收不到请求"
         "（本仓库实测：先注册的赢，见 healthz_single_registration.rs）"
         % (", ".join(_healthz_dupe),
            "/".join(str(_healthz_all_sites[c]) for c in _healthz_dupe)))

# B: 可被外部 diff 的计数出口（LINT_HEALTHZ_COUNT_ONLY=1 时只打印数字，
# 退出 0，不跑其它规则 —— 便于与"18"直接对拍）。
if os.environ.get("LINT_HEALTHZ_COUNT_ONLY"):
    print("healthz_crates=%d healthz_sites=%d healthz_sites_all=%d"
          % (_healthz_n_crates, _healthz_n_sites, sum(_healthz_all_sites.values())))
    sys.exit(0)


# ---------------------------------------------------------------------
# 规则 11: 测试不得再断言统一前的 `/healthz` 形状
#
# 真实事故 (2026-10-07 实证): 把 18 个服务的 healthz 统一到形状 A 之后，
# **本地 `cargo test` 全绿**，CI 的 `e2e (real PostgreSQL)` 却红了
# (`body["service"]` 变成 null)。原因有两层叠加：
#
#  1. 那 5 个断言旧形状的用例全部带 `#[ignore = "e2e-needs-real-pg"]`，
#     本地没有真 PostgreSQL，`cargo test` 直接跳过 —— 本地验证对它们
#     **完全没有覆盖**，而"本地全绿"被当成了证据。
#  2. CI 的 e2e 步骤是 `set -e` + 顺序调用，所以 auth-service 一红，
#     后面的 user / project / file / notification 四个 suite 根本不会跑。
#     一次变更打中 5 个 suite，CI 只报了 1 个，其余 4 个每个都要再等一个
#     CI 周期才暴露。（第 2 点已在 ci-rust-test.yaml 里改成失败累积。）
#
# 规则 11 把第 1 点变成静态检查：无论用例是不是 `#[ignore]`，只要它对
# `/healthz` 的响应体做断言，就不许用统一前的键。
#
# 【一个必须写在这里的坑】判断"用没用旧键"**只能看顶层访问**。
# `body["name"]` 是旧扁平形状，`body["app"]["name"]` 是统一后的形状；
# 朴素的子串搜索分不开这两者 —— 本规则的第一版就因为分不开，在**已经改对**
# 的 5 个用例上报了 5 个假阳性（"门禁在正确代码上失败"，比门禁不响更糟）。
# 所以正则是 `(?<!\])\["key"\]`。
#
# 负向断言（`.is_none()`）不违规：那是"这个键必须不出现"，正是规则 10
# 在服务侧钉的那件事，在测试侧钉住是合理的。

_HEALTHZ_TEST_MIN = 5        # 实测 9 个 healthz 断言用例；阈值留一半余量
_LEGACY_HEALTHZ_KEYS = ("service", "name", "version", "upstreams", "bind_addr")
_TEST_ATTR_RE = re.compile(r"#\[(?:actix_web::test|test|tokio::test)")
_IGNORE_ATTR_RE = re.compile(r"#\[ignore")
_TEST_FN_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z0-9_]+)")

_healthz_test_hits = []      # (rel, line, fn, [旧键])
_healthz_test_n = 0
_healthz_test_ignored = 0

for _dp, _dn, _fns in os.walk(os.path.join(ROOT, "crates")):
    _dn[:] = [d for d in _dn if d not in ("target", ".target-verify", ".git")]
    for _fn in _fns:
        if not _fn.endswith(".rs"):
            continue
        _full = os.path.join(_dp, _fn)
        _rel = os.path.relpath(_full, ROOT).replace("\\", "/")
        _lines = io.open(_full, encoding="utf-8", errors="replace").read().splitlines()
        _i = 0
        while _i < len(_lines):
            _m = _TEST_FN_RE.match(_lines[_i])
            if not _m:
                _i += 1
                continue
            # 上方连续的 #[...] 属性块
            _j = _i - 1
            _attrs, _ign = [], False
            while _j >= 0 and _lines[_j].strip().startswith("#["):
                _attrs.append(_lines[_j])
                if _IGNORE_ATTR_RE.match(_lines[_j].strip()):
                    _ign = True
                _j -= 1
            if not any(_TEST_ATTR_RE.search(a) for a in _attrs):
                _i += 1
                continue
            _name = _m.group(1)
            # 函数体：到下一个"带属性块的 fn"为止
            _body, _k = [], _i
            while _k < len(_lines) and _k < _i + 80:
                if _k > _i and _TEST_FN_RE.match(_lines[_k]):
                    _b = _k - 1
                    _is_attr = False
                    while _b >= 0 and _lines[_b].strip().startswith("#["):
                        _is_attr = True
                        _b -= 1
                    if _is_attr:
                        break
                _body.append(_lines[_k])
                _k += 1
            _blob = "\n".join(_body)
            if "healthz" in _blob:
                # 只把"真的对响应体键做了断言"的用例算进被检查集合。
                # 只提到 healthz（比如 make_app 里注册了路由）但没断言键的用例与
                # 本规则无关，算进去会把阈值虚高、并放大函数体窗口串到隔壁代码
                # 造成的误报面。
                _all_keys = [k for k in ("status", "app") + _LEGACY_HEALTHZ_KEYS
                             if re.search(r'(?<!\])\[\s*"%s"\s*\]' % k, _blob)
                             or re.search(r'get\(\s*"%s"\s*\)' % k, _blob)
                             or re.search(r'pointer\(\s*"/app/%s"' % k, _blob)]
                if not _all_keys:
                    _i += 1
                    continue
                _healthz_test_n += 1
                if _ign:
                    _healthz_test_ignored += 1
                _bad = []
                for _key in _LEGACY_HEALTHZ_KEYS:
                    _top = re.search(r'(?<!\])\[\s*"%s"\s*\]' % _key, _blob)
                    _get = re.search(r'get\(\s*"%s"\s*\)' % _key, _blob)
                    if not (_top or _get):
                        continue
                    # 负向断言豁免
                    if re.search(r'(?<!\])\[\s*"%s"\s*\]\s*\.is_none\(\)' % _key, _blob) \
                       or re.search(r'get\(\s*"%s"\s*\)\s*\.is_none\(\)' % _key, _blob):
                        continue
                    _bad.append(_key)
                if _bad:
                    _healthz_test_hits.append((_rel, _i + 1, _name, _bad, _ign))
            _i += 1

if _healthz_test_n < _HEALTHZ_TEST_MIN:
    err("规则 11 失效：只找到 %d 个断言 /healthz 的测试（阈值 %d）—— 扫描器大概率没在查"
        "任何东西（属性回溯或 fn 正则坏了）。**空结果不等于没有问题**"
        % (_healthz_test_n, _HEALTHZ_TEST_MIN))
else:
    for _rel, _line, _name, _bad, _ign in _healthz_test_hits:
        _ign_note = "（该用例 #[ignore]，本地跑不到）" if _ign else ""
        err("测试 %s:%d 的 `%s()` 仍断言统一前的 /healthz 形状的键 %s%s —— "
            "统一后的形状是 {\"status\",\"app\":{\"name\",\"version\"}}，"
            "请改成 body[\"app\"][\"name\"]"
            % (_rel, _line, _name, _bad, _ign_note))

note("healthz 断言用例 %d 个，其中 %d 个带 #[ignore]（本地无真 PostgreSQL 跑不到，"
     "只有 CI 的 e2e job 会执行 —— 改 healthz 形状时它们是盲区）"
     % (_healthz_test_n, _healthz_test_ignored))


# ---------------------------------------------------------------------
# 规则 12: openapi 的 `HealthResponse` 必须与 Rust 实测形状逐项对拍
#
# 真实事故 (2026-10-07 实证): 规格与实现之间**没有任何东西**在互相校验。
# `/healthz` 在实现侧统一到 `{"status","app"}` 之后，openapi 里仍然写着
# 统一前的 `service: string`；反过来，把 spec 改坏也没有任何检查会响。
# 规格是给代码生成器和外部消费者用的 —— 两者对不上时，它对谁都是错的。
#
# 规则 10 只看 Rust 侧（"有没有 app 键"、"有没有泄漏 upstreams"），它不看 spec；
# 所以这条规则填的是**两侧对不上**这个洞：两侧各自自洽 ≠ 两侧一致。
#
# 【必须写在这里的两个坑】
#
# 1. **不要把 Rust 侧的形状写成常量再和 spec 比**。那等于拿 spec 自己和自己比：
#    写死 `["status","app"]` 的检查永远绿，改 Rust 也不响。形状必须**从源码抽**，
#    抽完再和 spec 比。下面 `_healthz_top_keys` 就是干这个的。
#
# 2. 形状抽取失败必须报错，不能当成"一致"。规则 10 就是在这里栽过：
#    它的检查循环读的是 crate 收集循环的残留 `_body`，于是 18 个 site 里有 17 个
#    实际检查的是最后一个 crate 的代码，report-service 那个纯委托的 handler
#    从没被看过，而门禁一直是绿的。所以这里有独立的 `_HEALTHZ_SHAPE_MIN` 阈值，
#    抽不出形状的 site 一律 FAIL。

_HEALTHZ_SHAPE_MIN = 16        # 实测 18；抽不出的 site 直接 FAIL，阈值只防整体失效
_OPENAPI = os.path.join(ROOT, "api", "openapi", "cats-openapi-v1.0.1.yaml")
_HEALTHZ_OBJ_ANCHORS = (
    r'serde_json::json!\s*\(\s*\{',
    r'json!\s*\(\s*\{',
    r'(?P<t>[A-Z][A-Za-z0-9_]*)\s*\{',
)


def _split_top_level(inner):
    """按顶层逗号切分，跳过嵌套 {}[]() 与字符串/char 字面量。"""
    parts, buf, depth = [], [], 0
    i, n = 0, len(inner)
    while i < n:
        ch = inner[i]
        if ch == '"' or (ch == "r" and i + 1 < n and inner[i + 1] in '"#'):
            j = _skip_rust_string(inner, i)
            buf.append(inner[i:j])
            i = j
            continue
        if ch in "{[(":
            depth += 1
        elif ch in "}])":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf:
        parts.append("".join(buf))
    return parts


def _healthz_top_keys(body):
    """抽 `/healthz` 响应体**顶层**的键。两种写法都要认：

        `json!({ "status": .., "app": .. })`      （cats-ai-gateway / cats-bff）
        `HealthResponse { status: .., app: .. }`  （其余 16 个）

    抽不到返回 None —— 调用方必须把 None 当失败，不能当"一致"。
    """
    if not body:
        return None
    for pat in _HEALTHZ_OBJ_ANCHORS:
        m = re.search(pat, body)
        if not m:
            continue
        brace = body.index("{", m.start())
        inner, _ = _fn_body(body, brace)
        if inner is None:
            continue
        keys = []
        for part in _split_top_level(inner):
            km = re.match(r'\s*(?:"(?P<q>[A-Za-z0-9_]+)"|'
                          r'(?P<b>[A-Za-z_][A-Za-z0-9_]*))\s*:', part)
            if km:
                keys.append(km.group("q") or km.group("b"))
        if keys:
            return keys
    return None


# --- Rust 侧：逐 site 抽形状 ---
_healthz_shapes = {}            # 排序后的键元组 -> [site 描述]
_healthz_shape_sites = 0
for _site in _healthz_sites:
    _crate, _reg_rel, _reg_line, _drel, _bline, _name, _body = _site
    _payload, _trail = _healthz_payload(_crate, _drel, _body)
    _keys = _healthz_top_keys(_payload)
    if _keys is None:
        err("规则 12：crate '%s' 的 /healthz handler `%s()`（%s:%d%s）抽不出顶层键集合"
            " —— 无法与 openapi 的 HealthResponse 对拍。**抽不出不等于一致**"
            % (_crate, _name, _reg_rel, _reg_line,
               ("，委托链 " + " -> ".join(_trail)) if _trail else ""))
        continue
    _healthz_shape_sites += 1
    _healthz_shapes.setdefault(
        tuple(sorted(set(_keys))),
        []).append("%s(%s)" % (_crate, _name))

if _healthz_shape_sites < _HEALTHZ_SHAPE_MIN:
    err("规则 12 失效：只从 %d 处 /healthz 抽到形状（阈值 %d）—— "
        "形状抽取器大概率没在查任何东西。**空结果不等于形状一致**"
        % (_healthz_shape_sites, _HEALTHZ_SHAPE_MIN))
else:
    if len(_healthz_shapes) > 1:
        for _k in sorted(_healthz_shapes):
            err("规则 12：/healthz 顶层形状不唯一：%s —— %d 处"
                % (list(_k), len(_healthz_shapes[_k])))

    # --- spec 侧：读 openapi 的 HealthResponse ---
    _spec_top = _spec_req = None
    if not os.path.exists(_OPENAPI):
        err("规则 12：找不到 %s —— 无法核对 /healthz 的规格形状" % _OPENAPI)
    else:
        try:
            with io.open(_OPENAPI, encoding="utf-8") as _f:
                _spec = yaml.safe_load(_f)
        except Exception as _e:                      # noqa: BLE001
            _spec = None
            err("规则 12：%s 解析失败：%s" % (_OPENAPI, _e))
        if _spec is not None:
            _hr = ((_spec.get("components") or {}).get("schemas") or {}).get("HealthResponse")
            if not _hr:
                err("规则 12：openapi 里没有 components.schemas.HealthResponse —— "
                    "规则 10 钉住的实现形状没有对应的规格定义，"
                    "代码生成器/外部消费者无从知道 /healthz 返回什么")
            else:
                _spec_top = sorted((_hr.get("properties") or {}).keys())
                _spec_req = sorted(_hr.get("required") or [])

    if _spec_top is not None and len(_healthz_shapes) == 1:
        _rust_top = list(next(iter(_healthz_shapes)))
        if _spec_top != _rust_top:
            err("规则 12：openapi 的 HealthResponse 形状与 Rust 实测不一致 —— "
                "spec properties=%s，Rust 实测=%s%s。"
                "两侧各自自洽但彼此对不上时，规格对代码生成器和外部消费者都是错的"
                % (_spec_top, _rust_top,
                   ("（Rust 侧：%d 处）" % _healthz_shape_sites) if _rust_top else ""))
        if _spec_req != _rust_top:
            err("规则 12：openapi 的 HealthResponse.required=%s 与实测顶层键 %s 不符"
                " —— 少 required 会让生成出的客户端把可选字段当必填，"
                "多 required 则可能指向一个根本不返回的键"
                % (_spec_req, _rust_top))


# ---------------------------------------------------------------------
# 规则 13: 每条探针（liveness / readiness / healthcheck）打的路径，
#          必须在**那个服务的源码里真的注册过**
#
# 真实事故 (2026-10-07 实证): k3s 的 10 个 Deployment 有 8 个
# （auth / user / project / file / notification / report / task / cats-ai-gateway）
# readinessProbe 打的是 `/readyz`，而全仓只有 audit-service 和 worker-service
# 注册了 `/readyz`。那 8 个 Pod 会永远 NotReady，Service 拿不到 endpoint，
# 等于在 k3s 上完全不可访问 —— 而它一直没人发现，因为 **k3s 清单完全不在 CI
# 里**（ci-helm-lint 只 lint helm/，deploy/k3s/ 一个字节都没被检查过）。
#
# 这条规则要堵的是那一整类：部署清单与源码之间没有任何交叉校验。探针打错
# 路径的失败模式最恶劣的地方在于它**看起来像部署成功** —— Pod 起来了、
# Deployment 有了，就是永远不 Ready。
#
# 【范围】只检查自有服务。判定"自有服务"的标准是 `crates/<name>/src/main.rs`
# 存在：这自动排除了 cats-common（库，没有 bin 目标）、cats-mock / m1-s0-smoke
# （测试用），也不需要为外部镜像（postgres / kafka）维护名单。
# envoy 的 `/healthz` 是 `direct_response` 的纯文本、根本不代理，因此不在
# 扫描范围内。
#
# 【只收 httpGet，且这不是遗漏 —— 但要知道边界在哪】
# 本规则只认 `httpGet.path`。`tcpSocket` / `exec` 探针**不在范围内**：它们不
# 指向任何 HTTP 路径，"路径有没有被注册"这个问题对它们不成立。
# 现实里这两个类型都在用：translation-core 的 liveness/readiness 是
# `tcpSocket: 50051`（gRPC 端口），envoy 是 `tcpSocket: 8080`。
#
# 写下这段是因为本轮我犯过一次相反的错误：脚本读 `probe.httpGet.path`，对上面
# 两个 Deployment 都返回 `None`，我据此写下"k3s 里没有探针"并写进了文档 ——
# 而真实情况是**探针存在，只是类型不同**。凡是 `x.get("a", {}).get("b")` 返回
# `None`，它同时意味着三件不同后果的事（a 不存在 / a 里没有 b / b 的值真是
# None）。判"不存在"之前必须先把**类型**打出来，不能只看路径字段。

_PROBE_MIN = 30                # 实测 36（helm 18 chart × 2）+ k3s 12；阈值防整体失效
_SCOPE_RE = re.compile(r'web::scope\(\s*"(?P<p>[^"]*)"')
_ROUTE_ANY_PATH_RE = re.compile(r'\.route\(\s*"(?P<p>[^"]*)"')
_ATTR_ROUTE_RE = re.compile(
    r'#\s*\[\s*(?:get|post|put|delete|patch|head|options|route)\s*\('
    r'\s*"(?P<p>[^"]*)"')


def _registered_paths(code):
    """该 crate 注册的所有路径，含 `scope` 前缀拼接。

    scope 必须拼上，否则 `.service(web::scope("/v1/auth").route("/login", ...))`
    会被当成只注册了 `/login`。这里拼一层前缀（够覆盖探针这类根级路径，
    也够覆盖单层 scope），而不是做完整的括号栈解析 —— 后者会为了一个
    探针检查引入另一种会静默失配的实现。
    """
    direct = set()
    prefixes = set()
    for m in _ROUTE_ANY_PATH_RE.finditer(code):
        direct.add(m.group("p"))
    for m in _ATTR_ROUTE_RE.finditer(code):
        direct.add(m.group("p"))
    for m in _SCOPE_RE.finditer(code):
        prefixes.add(m.group("p"))
    out = set(direct)
    for pfx in prefixes:
        for r in direct:
            if r.startswith("/"):
                out.add(pfx.rstrip("/") + r)
    return out


# --- 源码侧：每个自有服务注册了哪些路径 ---
_service_paths = {}          # service 名 -> set(路径)
for _dir in sorted(os.listdir(crates_root)):
    _main = os.path.join(crates_root, _dir, "src", "main.rs")
    if not os.path.isfile(_main):
        continue                      # 库 / 测试 crate：没有对外 HTTP 面
    _paths = set()
    for _dp, _dn, _fns in os.walk(os.path.join(crates_root, _dir, "src")):
        _dn[:] = [d for d in _dn if d != "tests"]
        for _fn in _fns:
            if _fn.endswith(".rs"):
                with io.open(os.path.join(_dp, _fn), encoding="utf-8",
                             errors="replace") as _f:
                    _paths |= _registered_paths(_strip_line_comments(_f.read()))
    _service_paths[_dir] = _paths

# --- 清单侧：收集每条探针 ---
_probe_sites = []            # (来源, service, 探针类型, path)
_HELM = os.path.join(ROOT, "deploy", "helm")
if os.path.isdir(_HELM):
    for _chart in sorted(os.listdir(_HELM)):
        _vp = os.path.join(_HELM, _chart, "values.yaml")
        if not os.path.isfile(_vp):
            continue
        with io.open(_vp, encoding="utf-8", errors="replace") as _f:
            _vs = _f.read()
        for _m in re.finditer(r'(?P<kind>[A-Za-z]*[Pp]robe[A-Za-z]*):\s*\n'
                              r'(?:[^\n]*\n){0,8}?[ \t]+path:\s*(?P<path>\S+)',
                              _vs):
            _probe_sites.append(("helm/%s/values.yaml" % _chart, _chart,
                                 _m.group("kind"), _m.group("path").rstrip(",")))

_K3S = os.path.join(ROOT, "deploy", "k3s")
if os.path.isdir(_K3S):
    for _dp, _dn, _fns in os.walk(_K3S):
        for _fn in sorted(_fns):
            if not _fn.endswith((".yaml", ".yml")):
                continue
            _p = os.path.join(_dp, _fn)
            _rel = "k3s/" + os.path.relpath(_p, _K3S).replace("\\", "/")
            try:
                with io.open(_p, encoding="utf-8", errors="replace") as _f:
                    _docs = list(yaml.safe_load_all(_f))
            except Exception as _e:                      # noqa: BLE001
                err("规则 13：%s 解析失败：%s" % (_rel, _e))
                continue
            for _d in _docs:
                if not isinstance(_d, dict) or _d.get("kind") != "Deployment":
                    continue
                _meta = _d.get("metadata") or {}
                _svc = (_meta.get("labels") or {}).get(
                    "app.kubernetes.io/name") or _fn.rsplit(".", 1)[0]
                _containers = ((_d.get("spec") or {}).get("template") or {}
                               ).get("spec", {}).get("containers") or []
                for _c in _containers:
                    for _kind in ("livenessProbe", "readinessProbe", "startupProbe"):
                        _pr = _c.get(_kind)
                        if isinstance(_pr, dict):
                            _pg = (_pr.get("httpGet") or {}).get("path")
                            if _pg:
                                _probe_sites.append((_rel, _svc, _kind, _pg))

if len(_probe_sites) < _PROBE_MIN:
    err("规则 13 失效：只在部署清单里收集到 %d 条探针（阈值 %d）—— "
        "扫描器大概率没在查任何东西。**空结果不等于没有问题**"
        % (len(_probe_sites), _PROBE_MIN))

for _src, _svc, _kind, _path in _probe_sites:
    if _svc not in _service_paths:
        # 外部镜像 / 库 / 非本仓服务：无从核对，不是本规则的范围
        continue
    if _path not in _service_paths[_svc]:
        err("规则 13：%s 里 %s 的 %s 打的是 `%s`，但 crates/%s/src 下没有注册过"
            "这个路径（该服务注册的路径：%s）—— 探针会永远失败。"
            "**NotReady 的 Pod 看起来像部署成功**，Service 也拿不到 endpoint，"
            "这个失败模式极难在部署时被察觉"
            % (_src, _svc, _kind, _path, _svc,
               ", ".join(sorted(_service_paths[_svc])) or "（一个都没有）"))


# ---------------------------------------------------------------------
# 规则 14: doc/ 里不得再出现统一前的 `/healthz` 形状
#
# §4.1o 把 18 个服务的 healthz 统一成 `{"status","app"}` 之后，openapi 改了
# （规则 12 会守住它），但 doc/ 下**三处**还写着统一前的
# `{ "status": "ok", "service": "auth-service" }`：
#   CATs_模块设计书_v2.0.md:574 / CATs_错误码表_v1.0.1.md:295 /
#   CATs_错误码表_v1.0.md:251
# 它们一直是绿的 —— 规则 10/11/12 分别只扫 Rust 的实现、Rust 的测试、Rust 与
# openapi，**没有一条规则读 doc/**。这就是"改了一处、漏了三处"能悄悄发生的原因。
#
# 【必须写在这里的坑】**要剥掉 HTML 注释再扫**。本规则落地时给那三处各加了一句
# `<!-- ... 原文写的是统一前的 `{ "status": "ok", "service": ... }` ... -->` 的
# 更正说明；不剥注释的话，规则会把自己刚写的更正当成违规 —— 与规则 11 第一版
# 在**已经改对**的 5 个用例上报假阳性是同一类错误。
# 推论：任何"禁止出现某个旧形状"的规则，都必须能看见注释里的旧形状并放过它。

_DOC_HEALTHZ_LEGACY_RE = re.compile(r'"status"\s*:\s*"ok"[^\n]*?"service"\s*:')
_HTML_COMMENT_RE = re.compile(r'<!--.*?-->', re.S)
_DOC_MIN_FILES = 10            # doc/ 下实测数十个 md；阈值只防扫描路径写错
_DOC = os.path.join(ROOT, "doc")

_doc_files = 0
if os.path.isdir(_DOC):
    for _dp, _dn, _fns in os.walk(_DOC):
        for _fn in sorted(_fns):
            if not _fn.endswith(".md"):
                continue
            _p = os.path.join(_dp, _fn)
            _rel = os.path.relpath(_p, ROOT).replace("\\", "/")
            with io.open(_p, encoding="utf-8", errors="replace") as _f:
                _text = _f.read()
            _doc_files += 1
            # 逐行剥注释再匹配：多行注释会跨行，剥完再按行找才能给出准确行号
            _lines = _text.split("\n")
            _in_comment = False
            for _i, _ln in enumerate(_lines, 1):
                _probe = _ln
                if _in_comment:
                    if "-->" in _probe:
                        _probe = _probe.split("-->", 1)[1]
                        _in_comment = False
                    else:
                        continue
                _probe = _HTML_COMMENT_RE.sub("", _probe)
                if _DOC_HEALTHZ_LEGACY_RE.search(_probe):
                    err("规则 14：%s:%d 仍写着统一前的 /healthz 形状 "
                        '（`"status": "ok"` 与 `"service":` 同现）—— 全仓已于 '
                        "2026-10-07 统一为 "
                        '`{"status","app":{"name","version"}}`（per '
                        "BACKEND_STATUS §4.1o，门禁规则 10/11/12）。"
                        "文档里的旧形状会让读规格的人按已删除的字段写客户端。"
                        "若确需引用旧形状做对比，请把该示例放进 <!-- --> 注释里"
                        % (_rel, _i))
                if "<!--" in _probe and "-->" not in _probe.split("<!--", 1)[1]:
                    _in_comment = True

if _doc_files < _DOC_MIN_FILES:
    err("规则 14 失效：doc/ 下只读到 %d 个 .md（阈值 %d）—— "
        "扫描路径大概率写错了。**空结果不等于没有问题**"
        % (_doc_files, _DOC_MIN_FILES))
else:
    note("规则 14 扫了 doc/ 下 %d 个 .md（已剥 HTML 注释）" % _doc_files)

# ---------------------------------------------------------------------
# 规则 15: `require_roles` 的第二个参数不得是角色字面量数组
#
# 2026-10-07 实证的授权绕过。`cats_rbac::service_helpers::require_roles` 的签名是
#     require_roles(checker, roles, resource, action)
# 第二个参数的语义是「**调用者**的角色」，而它的循环写的是
#     for role in allowed_roles { checker.check_roles(&[*role], resource, action) }
# 也就是在问「**这个角色**有没有权限」，而不是「调用者是不是这个角色」。
#
# worker-service 的 `POST /v1/worker/tick` 传的是
#     &[Role::Sponsor, Role::RustLead, Role::SRELead]   // 我想"允许的角色"
# 于是第一个迭代就查「Sponsor 有没有 Task:Update」——有（Sponsor 全权）——
# 直接 Ok。调用者是谁**完全不影响结果**。实测：`X-Cats-Roles: User` 与 `Guest`
# 都能穿过鉴权进入 `tick()`（返回 500，即"库连不上"而不是 403）。
#
# 其余 6 个服务（file/project/report/task/notification/cats-bff）传的都是
# `check_roles(&auth.roles, ...)`，audit-service 传的是 `require_roles(&state.checker,
# &roles, ...)` —— 都是**从请求头解出来的调用者角色**，用法正确。全仓只有这一处错。
#
# 【必须写在这里的坑】**排除 cats-rbac 自己**。该 crate 的单元测试大量用字面量
# 传「调用者角色」（`require_roles(&checker, &[Role::User], ...)`）—— 那是合法的，
# 因为字面量确实就是被模拟的调用者。按"字面量即违规"一刀切，会把这些正确的测试
# 全判成违规。判据是"字面量出现在 helper 自身之外"，不是"字面量本身有问题"。

# 只匹配真正的函数调用：`require_roles(`。`require_roles_user_allowed_for_project_read`
# 这类用例名后面跟的是 `_` 而不是 `(`，不会命中。
_REQUIRE_ROLES_LITERAL_RE = re.compile(
    r"\brequire_roles\(\s*[^,()]+\s*,\s*&\[\s*(?:cats_rbac\s*::\s*)?Role\s*::",
    re.S)
_REQUIRE_ROLES_ANY_RE = re.compile(r"\brequire_roles\b")
_RBAC_SKIP_CRATES = ("cats-rbac",)      # helper 自身：单元测试里的字面量是合法用法
_RBAC_MIN_FILES = 10                    # crates/*/src 实测数十个；防扫描路径写错
_RBAC_MIN_CALLS = 5                     # 定义 + 文档示例 + 5 个自测用例

_rbac_files = 0
_rbac_violations = 0
_rbac_any_calls = 0
_CRATES = os.path.join(ROOT, "crates")
for _crate in sorted(os.listdir(_CRATES)):
    _cdir = os.path.join(_CRATES, _crate)
    _sdir = os.path.join(_cdir, "src")
    if not os.path.isdir(_sdir):
        continue
    for _dp, _dn, _fns in os.walk(_sdir):
        for _fn in sorted(_fns):
            if not _fn.endswith(".rs"):
                continue
            _p = os.path.join(_dp, _fn)
            with io.open(_p, encoding="utf-8", errors="replace") as _f:
                _text = _f.read()
            _rbac_files += 1
            _rbac_any_calls += len(_REQUIRE_ROLES_ANY_RE.findall(_text))
            if _crate in _RBAC_SKIP_CRATES:
                continue
            for _m in _REQUIRE_ROLES_LITERAL_RE.finditer(_text):
                _line = _text.count("\n", 0, _m.start()) + 1
                _rbac_violations += 1
                err("规则 15：%s:%d 传给 `require_roles` 的第二个参数是角色**字面量数组** "
                    "—— 该参数的语义是「调用者的角色」，不是「允许的角色」。"
                    "传字面量等于在问「这个角色有没有权限」而不是「调用者是不是这个角色」，"
                    "于是任何非空 `X-Cats-Roles` 都能通过鉴权（2026-10-07 在 "
                    "worker-service 实测：User / Guest 均能进入 `tick()`）。"
                    "正确写法：从请求头解出角色并传变量，如 "
                    "`require_roles(&state.checker, &roles, Resource::X, Action::Y)`；"
                    "若确实要一份「允许的角色」白名单，请单独比对变量，不要传给本函数。"
                    % (os.path.relpath(_p, ROOT).replace("\\", "/"), _line))

if _rbac_files < _RBAC_MIN_FILES:
    err("规则 15 失效：crates/*/src 下只读到 %d 个 .rs（阈值 %d）—— "
        "扫描路径大概率写错了。**空结果不等于没有问题**"
        % (_rbac_files, _RBAC_MIN_FILES))
elif _rbac_any_calls < _RBAC_MIN_CALLS:
    err("规则 15 失效：全仓只找到 %d 处 `require_roles`（阈值 %d）—— "
        "helper 很可能被改名或删除，门禁已经失去锚点。"
        "**空结果不等于没有问题**"
        % (_rbac_any_calls, _RBAC_MIN_CALLS))
else:
    note("规则 15 扫了 crates/*/src 下 %d 个 .rs，见 %d 处 `require_roles`"
         "（已排除 %s：helper 自身的单元测试用字面量模拟调用者角色是合法用法）"
         % (_rbac_files, _rbac_any_calls, "/".join(_RBAC_SKIP_CRATES)))

# ---------------------------------------------------------------------
# 规则 16: 边缘代理必须剥离客户端自带的身份头
#
# 2026-10-07 的架构级缺口（per BACKEND_STATUS §4.1x）。七个服务认的身份头是
# `X-Cats-User-Id` / `X-Cats-Roles`。如果边缘**不剥离**来路不明的同名头，
# 任何能连到 8080 的调用方只要带上一对这样的头就会被当成 Sponsor。
# 这条规则守的就是"下游看到的身份值，只能来自 envoy 验签之后写进去的那一份"。
#
# 它刻意**不**只检查 jwt_authn 是否存在：jwt_authn 新版的 filter-wide sanitize
# 只清理它自己 claim_to_headers 里声明过的头，且由 runtime feature 控制，
# 旧版本没有这个行为。所以同时要求每条路由显式写 request_headers_to_remove。
#
# 另外要求 JWT 密钥仍是占位符 —— 把 base64url 密钥直接写进版本库是不可逆的
# 泄露，一次提交就进历史了。

_IDENTITY_HEADERS = ("x-cats-user-id", "x-cats-roles")
_JWT_KEY_PLACEHOLDER = "__CATS_JWT_KEY_B64URL__"
_PROTO_ROUTES_MIN = 8

# 2026-10-07 修正：规则 16 原来只扫 `deploy/envoy-mvp.yaml` 这**一个**硬编码路径。
# 后果很直接：k3s 生产配置（deploy/k3s/cats-edge/envoy-deployment.yaml）里
# 当时一个 http_filter 都没有 —— 生产边缘完全不做认证、也不剥离身份头 ——
# 而门禁一路绿灯。**一个只看一个文件的检查，证明不了"边缘是安全的"**，
# 只能证明那一个文件是安全的。现在改成全仓发现：扫不到预期数量就 FAIL。
#
# 两类形态都要认：
#   1) 独立的 envoy bootstrap（deploy/envoy-mvp.yaml）
#   2) 嵌在 k8s ConfigMap 字符串里的（k3s cats-edge）
# 只认第 1 种就等于看不见生产。
_ENVOY_CONFIGS_MIN = 2


def _load_yaml_safe(path):
    """k8s 的 YAML 是多文档（--- 分隔），必须用 safe_load_all。

    用 safe_load 会在第一个 `---` 处抛 "expected a single document"，
    于是**整个文件被判为读不到** —— 而"读不到"会被当成"没有问题"，
    正是这份门禁当初放过生产配置的原因之一。
    """
    try:
        with io.open(path, encoding="utf-8", errors="replace") as fh:
            return [d for d in yaml.safe_load_all(fh.read()) if d is not None]
    except Exception as exc:  # noqa: BLE001
        err("规则 16 失效：%s 解析失败（%s）" % (path, exc))
        return None


def _discover_envoy_configs():
    """返回 [(显示名, envoy 文档或 None, 原始文本)]，覆盖仓库里**所有**边缘配置。"""
    out = []
    # 1) 独立 bootstrap（单文档）
    p = os.path.join(ROOT, "deploy", "envoy-mvp.yaml")
    if os.path.isfile(p):
        docs = _load_yaml_safe(p)
        with io.open(p, encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
        out.append(("deploy/envoy-mvp.yaml", (docs or [None])[0], raw))
    # 2) ConfigMap 内嵌
    k3s = os.path.join(ROOT, "deploy", "k3s")
    for dirpath, _dirs, files in os.walk(k3s):
        for fn in sorted(files):
            if not (fn.endswith(".yaml") or fn.endswith(".yml")):
                continue
            fp = os.path.join(dirpath, fn)
            docs = _load_yaml_safe(fp)
            if not docs:
                continue
            for item in docs:
                if not isinstance(item, dict) or item.get("kind") != "ConfigMap":
                    continue
                data = item.get("data") or {}
                if "envoy.yaml" not in data:
                    continue
                rel = os.path.relpath(fp, ROOT).replace("\\", "/")
                try:
                    inner = yaml.safe_load(data["envoy.yaml"])
                except Exception as exc:  # noqa: BLE001
                    err("规则 16 失效：%s 里 ConfigMap 的 envoy.yaml 解析失败（%s）"
                        % (rel, exc))
                    inner = None
                out.append(("%s (ConfigMap/envoy.yaml)" % rel, inner, data["envoy.yaml"]))
    return out


# 规则 5 执行（T-29）：对每份发现的边缘配置跑 typed_config 检查。
# 放在这里是因为 _discover_envoy_configs 刚定义完；err() 是累积的，
# 报错顺序不影响门禁判定。
for _label5, _doc5, _raw5 in _discover_envoy_configs():
    if isinstance(_doc5, dict):
        _rule5_configs += 1
        _check_envoy_typed_config(_doc5, _label5)


def _envoy_routes_and_http_filters(doc):
    """从 envoy bootstrap 里取 (http_filter 名列表, 路由列表)。

    两层都要看：网络层 filter（http_connection_manager）在 filters 列表里，
    它的 **HTTP** filter（jwt_authn / router）在 typed_config.http_filters 里。
    只扫一层就会得出「没有 jwt_authn」的错误结论。
    """
    http_filters, routes = [], []
    sr = doc.get("static_resources") or {}
    for lst in sr.get("listeners") or []:
        for fc in (lst.get("filter_chains") or []):
            for f in (fc.get("filters") or []):
                tc = f.get("typed_config") or {}
                http_filters.extend(
                    (h.get("name") or "") for h in (tc.get("http_filters") or []))
                rc = tc.get("route_config") or {}
                for vh in (rc.get("virtual_hosts") or []):
                    routes.extend(vh.get("routes") or [])
    return http_filters, routes


if sys.argv[2:]:  # 保留位置参数：变异验证需要单独喂一份配置进来
    _argv_docs = _load_yaml_safe(sys.argv[2])
    if os.path.isfile(sys.argv[2]):
        with io.open(sys.argv[2], encoding="utf-8", errors="replace") as fh:
            _envoy_targets = [("<argv[2]>", (_argv_docs or [None])[0], fh.read())]
    else:
        _envoy_targets = [("<argv[2]>", None, "")]
else:
    _envoy_targets = _discover_envoy_configs()

if len(_envoy_targets) < _ENVOY_CONFIGS_MIN:
    err("规则 16 失效：全仓只发现 %d 份边缘配置（阈值 %d）—— "
        "扫描路径写错了。**扫不到不等于没有问题**："
        "生产配置多半就在没被认出来的那份里。"
        % (len(_envoy_targets), _ENVOY_CONFIGS_MIN))

_envoy_checked = 0
for _name, _doc, _raw in _envoy_targets:
    if _doc is None:
        err("规则 16：%s 读不到 envoy bootstrap —— 该边缘的身份头将无人剥离" % _name)
        continue
    _http_filters, _routes = _envoy_routes_and_http_filters(_doc)
    _envoy_checked += 1

    if not any("jwt_authn" in n for n in _http_filters):
        err("规则 16：%s 没有 `jwt_authn` 过滤器 —— 它不验签 JWT，也就不会注入 "
            "`X-Cats-*`，于是 ① 七个服务的受保护端点经网关会全部 401；"
            "② 那个角色头变成客户端可自填的字段。per BACKEND_STATUS §4.1x" % _name)

    if len(_routes) < _PROTO_ROUTES_MIN:
        err("规则 16 失效：%s 只读到 %d 条 envoy 路由（阈值 %d）—— "
            "扫描路径大概率写错了。**空结果不等于没有问题**"
            % (_name, len(_routes), _PROTO_ROUTES_MIN))
    else:
        for _r in _routes:
            _m = _r.get("match") or {}
            _prefix = _m.get("prefix") or _m.get("path") or "?"
            _rm = [_h.lower() for _h in (_r.get("request_headers_to_remove") or [])]
            _missing = [h for h in _IDENTITY_HEADERS if h not in _rm]
            if _missing:
                err("规则 16：%s 的路由 `%s` 没有剥离客户端自带的头 %s —— "
                    "调用方自填 `X-Cats-Roles: Sponsor` 就能冒充 Sponsor。"
                    "在该路由上加 `request_headers_to_remove: [\"x-cats-user-id\", "
                    "\"x-cats-roles\"]`" % (_name, _prefix, ", ".join(_missing)))

    if "k:" in _raw and _JWT_KEY_PLACEHOLDER not in _raw:
        err("规则 16：%s 的 inline_jwks 里出现了具体密钥值且不是占位符 %s —— "
            "JWT 共享密钥不得进版本库（提交一次就永远留在 git 历史里）。"
            "改回占位符，由部署时注入" % (_name, _JWT_KEY_PLACEHOLDER))

if _envoy_checked:
    note("规则 16 检查了 %d 份边缘配置（共发现 %d 份）的身份头剥离 + jwt_authn "
         "存在性 + JWT 密钥仍是占位符"
         % (_envoy_checked, len(_envoy_targets)))

# 规则 17: 边缘路由的后端落点必须与真正拥有该路径的 crate 一致
#
# 2026-10-07 查实的实缺陷（per BACKEND_STATUS §4.1z）：envoy 里
# `- match: { prefix: "/v1/users" }` 指向 `auth_service`，k3s 那份还带着
# 注释 `# user nested in auth`。**该注释是假的** —— user-service 是
# cats-core / compose 里独立的 Deployment，只注册 /healthz 与 /v1/users*，
# 而 auth-service 只注册 /healthz 与 /v1/auth/*，根本不认识 /v1/users。
# 于是所有 /v1/users 流量打到 auth-service 后 404，user-service 从来没被
# 边缘真正路由到过（从 c699b73 引入边缘配置起就一直是这样）。
#
# 也就是说：user-service 里那套 RBAC 在 MVP 部署下**根本执行不到** ——
# 补丁是对的，但流量到不了。同理，任何"某服务有鉴权"的说法，
# 都要先确认边缘真能路由到它，否则等于没做。
#
# 这条规则把「前缀归谁」和「cluster 指向谁」摆在一起对拍，不一致就报。
# 它不需要业务语义，只看两件事：
#   1. 路由引用的 cluster 必须存在
#   2. 该前缀在 crates/ 里注册路由的 crate，必须与 cluster 的后端主机同名

# 刻意不暴露到公网边缘的内部端点。列在这里是因为"没有路由"是设计决定，
# 不该和"路由指错"混在一起报错 —— 混在一起会逼人把告警静音。
_INTENTIONAL_INTERNAL_ONLY = ("/v1/worker/tick", "/internal/")


def _crate_route_owners():
    """crate 名 → 它注册的路由字面量集合。"""
    owners = {}
    crates_dir = os.path.join(ROOT, "crates")
    for crate in sorted(os.listdir(crates_dir)):
        cdir = os.path.join(crates_dir, crate)
        if not os.path.isdir(cdir):
            continue
        rs = set()
        for fn in ("src/handlers.rs", "src/main.rs", "src/lib.rs", "src/app.rs"):
            fp = os.path.join(cdir, fn)
            if not os.path.isfile(fp):
                continue
            with io.open(fp, encoding="utf-8", errors="replace") as fh:
                rs.update(re.findall(r'\.route\(\s*"([^"]+)"', fh.read()))
            if rs:
                break
        if rs:
            owners[crate] = rs
    return owners


def _cluster_backends(doc):
    """cluster 名 → 后端主机名（去掉 k8s 的 .svc.cluster.local 后缀与端口）。"""
    out = {}
    for c in (doc.get("static_resources") or {}).get("clusters") or []:
        name = c.get("name")
        if not name:
            continue
        try:
            ep = (c["load_assignment"]["endpoints"][0]["lb_endpoints"][0]
                  ["endpoint"]["address"]["socket_address"])
            out[name] = ep["address"]
        except (KeyError, IndexError, TypeError):
            out[name] = None  # 存在但解不出后端，交给下面报错
    return out


_owners = _crate_route_owners()
if len(_owners) < 10:
    err("规则 17 失效：只从 crates/ 读到 %d 个有路由的 crate（阈值 10）—— "
        "扫描路径写错了。**空结果不等于没有问题**" % len(_owners))

_17_total = 0
for _name, _doc, _raw in _envoy_targets:
    if _doc is None:
        continue
    _http_filters, _routes = _envoy_routes_and_http_filters(_doc)
    _backends = _cluster_backends(_doc)
    for _r in _routes:
        _m = _r.get("match") or {}
        _prefix = _m.get("prefix") or _m.get("path")
        _cl = ((_r.get("route") or {}).get("cluster"))
        if not _prefix or not _cl:
            continue  # direct_response（如 /healthz），没有后端可对拍
        _17_total += 1
        if _cl not in _backends:
            err("规则 17：%s 的路由 `%s` 指向 cluster `%s`，但配置里没有这个 "
                "cluster —— envoy 启动即失败" % (_name, _prefix, _cl))
            continue
        _host = _backends[_cl] or ""
        _short = _host.split(".")[0]
        _cands = sorted(
            c for c, rs in _owners.items()
            if any(r.startswith(_prefix) for r in rs)
        )
        if not _cands:
            if not any(_prefix.startswith(p) for p in _INTENTIONAL_INTERNAL_ONLY):
                note("规则 17：%s 的路由 `%s` 指向 %s，但 crates/ 里没有任何 crate "
                     "注册了匹配该前缀的路由" % (_name, _prefix, _cl))
            continue
        if _short not in _cands:
            err("规则 17：%s 的路由 `%s` 指向 cluster `%s`（后端 %s），"
                "但该前缀是由 %s 注册的 —— 流量会送到不认识这个路径的容器上，"
                "结果是 404，而且 %s 上的鉴权永远不会被执行到"
                % (_name, _prefix, _cl, _short, "/".join(_cands), "/".join(_cands)))

if _17_total < 8:
    err("规则 17 失效：只对拍了 %d 条 envoy 路由（阈值 8）—— "
        "扫描路径写错了。**空结果不等于没有问题**" % _17_total)
else:
    note("规则 17 对拍了 %d 条 envoy 路由的 cluster 落点与 crates/ 的路由归属"
         % _17_total)

# 规则 18: readinessProbe 不许指向不查依赖的 `/healthz`
#
# 2026-10-07 查实（per BACKEND_STATUS §4.1aa）：k3s 的 12 个 Deployment 里，
# **8 个**的 readinessProbe 指向 `/healthz`。而 `/healthz` 恒返 200、不碰任何
# 依赖 —— 于是**数据库挂了 Pod 依然被判 Ready，流量继续被派发进来**，每个
# 请求 500。源码侧 17 个服务里 15 个压根没有 `/readyz`。
#
# 这不是"少个端点"，是就绪语义整个失效：Pod 在故障期间不会摘流量。
#
# 代价不对称，所以必须钉死：
# - readiness 查依赖、失败返 503  →  DB 故障时摘流量（正确）
# - liveness 不查依赖          →  DB 故障**不该**重启进程，重启解决不了 DB，
#                                 只会把一次降级放大成 CrashLoop
# 所以 liveness 留在 /healthz 是**对的**，这条规则只管 readiness。
#
# 用 YAML 解析器读结构，不用正则抠块 —— 正则切块在缩进宽度不同的文件上会
# 漏掉整个 Deployment，而漏掉的那些会被当成"没问题"。


def _k3s_deployments():
    """(Deployment 名, readiness 探针描述) 列表。"""
    out = []
    for dirpath, _d, files in os.walk(os.path.join(ROOT, "deploy", "k3s")):
        for fn in sorted(files):
            if not (fn.endswith(".yaml") or fn.endswith(".yml")):
                continue
            fp = os.path.join(dirpath, fn)
            docs = _load_yaml_safe(fp)
            if not docs:
                continue
            for d in docs:
                if not isinstance(d, dict) or d.get("kind") != "Deployment":
                    continue
                name = (d.get("metadata") or {}).get("name")
                for c in (((d.get("spec") or {}).get("template") or {}).get("spec")
                          or {}).get("containers") or []:
                    out.append((name, c.get("readinessProbe"), fn))
    return out


def _probe_desc(p):
    if not isinstance(p, dict):
        return "（无 readinessProbe）"
    if "httpGet" in p:
        return "httpGet " + str((p["httpGet"] or {}).get("path"))
    if "tcpSocket" in p:
        return "tcpSocket " + str((p["tcpSocket"] or {}).get("port"))
    for k in ("exec", "grpc"):
        if k in p:
            return k
    return "?"


_deploys = _k3s_deployments()
_18_checked = 0
if len(_deploys) < 8:
    err("规则 18 失效：只读到 %d 个 k8s Deployment（阈值 8）—— "
        "扫描路径写错了。**扫不到不等于没有问题**" % len(_deploys))
for _dname, _probe, _dfile in _deploys:
    _path = None
    if isinstance(_probe, dict) and "httpGet" in _probe:
        _path = (_probe.get("httpGet") or {}).get("path")
    if _path == "/healthz":
        err("规则 18：Deployment `%s`（%s）的 readinessProbe 指向 `/healthz` —— "
            "那个端点恒返 200 且不查任何依赖，**数据库挂了 Pod 依然 Ready**，"
            "流量继续被派发进来然后每个请求 500。就绪探针必须查依赖且失败返 503。"
            % (_dname, _dfile))
        continue
    if _path is None:
        continue  # tcpSocket / exec：不归这条规则管
    _18_checked += 1
    if _path == "/readyz" and _dname in _owners:
        if "/readyz" not in _owners[_dname]:
            err("规则 18：Deployment `%s` 的 readinessProbe 指向 `/readyz`，"
                "但 crate `crates/%s` 里没有注册这个路由 —— 探针会永远 404，"
                "Pod 永远进不了 Endpoints" % (_dname, _dname))

if _18_checked:
    note("规则 18 检查了 %d 个 Deployment 的 readinessProbe 指向（共读到 %d 个 "
         "Deployment）" % (_18_checked, len(_deploys)))

# 规则 19: compose 的 healthcheck 不得依赖运行时镜像里没有的程序
#
# 这条守的是一个**还没发生、但一发生就会全盘变红**的坑。
#
# 仓库里有**两套**运行时镜像，别混（per BACKEND_STATUS §4.1ac）：
#   deploy/Dockerfile.runtime  → compose 用，基础镜像 debian:bookworm-slim
#                                 装了 ca-certificates / libssl3 / libpq5，
#                                 **有 /bin/sh，但没有 curl / wget**
#   deploy/docker/Dockerfile.rust → ci-docker-build 用，distroless/cc-debian12
#                                 **连 shell 都没有**
#
# 所以照着网上最常见的写法给这些服务加 healthcheck：
#     test: ["CMD", "curl", "-f", "http://localhost:8080/readyz"]
#     test: ["CMD-SHELL", "wget -qO- ..."]
# 会让容器**永远 unhealthy** —— 不是"探针偶尔失败"，是二进制不存在，
# 于是 `depends_on: condition: service_healthy` 永远不满足、整套 compose 起不来。
# 而这类失败在 YAML 上完全合法，`docker compose config` 也不会拦。
#
# 顺带说明为什么 k8s 没这个问题：readinessProbe 是 **kubelet 在容器外**发起的
# HTTP 请求，不需要容器里装任何东西。所以 k8s 探针与 compose healthcheck
# 的可行性完全是两回事。

with io.open(COMPOSE, encoding="utf-8", errors="replace") as _f:
    _compose_raw = _f.read()


def _cargo_base_services(raw):
    """找出在 raw 里写了 `<<: *cargo-base` 的 service 名。

    逐行扫描，**不用正则跨行匹配**。第一版写成
        ^  (name):\\s*\\n(?:^[ \\t]+.*\\n)*?^[ \\t]+<<:\\s*\\*cargo-base\\s*$
    —— 外层 `(?:...)*?` 套着 `.*\\n`，作用在 40KB 的文件上会**灾难性回溯**：
    lint 直接卡死（我实测挂到 1370 秒 CPU 才被杀掉，输出文件 0 字节）。
    这和本文件里其他几次扫描器事故是同一个形状：**别用正则去扫结构**。
    """
    found, cur = set(), None
    for line in raw.splitlines():
        m = re.match(r"^  ([A-Za-z][\w.-]*):\s*$", line)
        if m:
            cur = m.group(1)
            continue
        if re.match(r"^[ \t]+<<:\s*\*cargo-base\s*$", line) and cur:
            found.add(cur)
    return found


# 只管**我们自己用 Dockerfile.runtime 构建**的那批镜像。
# postgres / kafka 用的是官方镜像，它们镜像里有什么工具不由本仓库决定 ——
# 对它们套用"运行时镜像里没有 curl"是误报。
_our_images = _cargo_base_services(_compose_raw)
if len(_our_images) < 10:
    err("规则 19 失效：只认出 %d 个使用 `<<: *cargo-base` 的 service（阈值 10）—— "
        "扫描路径写错了。**扫不到不等于没有问题**" % len(_our_images))

_http_clients = ("curl", "wget")
_runtime_dockerfile = os.path.join(ROOT, "deploy", "Dockerfile.runtime")
_runtime_src = ""
if os.path.isfile(_runtime_dockerfile):
    with io.open(_runtime_dockerfile, encoding="utf-8", errors="replace") as _f:
        _runtime_src = _f.read()
# apt-get 的包列表常写在反斜杠续行里：
#     RUN apt-get update && apt-get install -y --no-install-recommends \
#             ca-certificates libssl3 libpq5 && rm -rf ...
# `install` 与包名**不在同一行**，所以 `[^\n]*` 一律匹配不上，
# 第一版因此把"镜像里明明装了 curl"也判成没装（变异 M4 抓出来的）。
# 先把续行接成一行再搜。
_runtime_joined = re.sub(r"\\\s*\n\s*", " ", _runtime_src)
_installed_clients = [
    c for c in _http_clients
    if re.search(r"apt-get\b.*?\binstall\b.*?(?<![\w-])%s(?![\w-])" % c, _runtime_joined)
]

_checked_hc = []
for _sname in sorted(_our_images):
    _svc = (services or {}).get(_sname) or {}
    _hc = _svc.get("healthcheck")
    if not _hc:
        continue
    _test = _hc.get("test")
    if not _test:
        continue
    _joined = " ".join(_test) if isinstance(_test, list) else str(_test)
    _checked_hc.append(_sname)
    for _c in _http_clients:
        # 只在真正把该程序当作可执行文件时才报（避免误伤 URL 里的字符）
        if not re.search(r"(^|[\s\"'])%s([\s\"']|$)" % _c, _joined):
            continue
        # 镜像里**确实装了**它就别报 —— 否则这条规则会变成"不许用 curl"，
        # 而正确做法恰恰可以是"在 Dockerfile.runtime 里装 curl"。
        # 第一版算出了 `_installed_clients` 却在判断里没用它，
        # 是变异验证 M4（装了 curl 仍被拦）抓出来的。
        if _c in _installed_clients:
            continue
        err("规则 19：compose service `%s` 的 healthcheck 调用了 `%s`，"
            "但 deploy/Dockerfile.runtime 的运行时镜像只装了 "
            "ca-certificates / libssl3 / libpq5 —— **镜像里没有 %s**。"
            "该 healthcheck 会让容器永远 unhealthy，"
            "`depends_on: service_healthy` 随之永不满足。"
            "要么在 Dockerfile.runtime 里装它，要么改用镜像里已有的程序，"
            "要么改用 k8s 探针（kubelet 在容器外发起，不需要容器内有客户端）"
            % (_sname, _c, _c))

if not _runtime_src:
    err("规则 19 失效：读不到 deploy/Dockerfile.runtime —— "
        "无法判断运行时镜像里有哪些程序，**扫描不到不等于没有问题**")
else:
    # 刻意报告**扫了几个**而不是"有几个带 healthcheck"。
    # 今天后者是 0（自建镜像的服务一个 healthcheck 都没有），而
    # "扫了 0 个所以没问题"和"扫了 12 个、其中 0 个有问题"输出完全一样 ——
    # 这是本文件里反复出现的那个形状：空结果看起来像结论。
    note("规则 19 扫了 %d 个自建镜像 service（用 `<<: *cargo-base`），"
         "其中 %d 个带 healthcheck；Dockerfile.runtime 里可用的 HTTP 客户端: %s"
         % (len(_our_images), len(_checked_hc), _installed_clients or "无"))

print("=" * 66)
print("compose 静态不变量检查")
print("=" * 66)
print("")
if errors:
    for e in errors:
        print("  FAIL  " + e)
    print("")
    for n in notes:
        print("  提醒  " + n)
    if notes:
        print("")
    print("==> %d 项不变量被破坏" % len(errors))
    sys.exit(1)

print("  OK    规则 1  %d 个 service 全部显式声明 command" % len(MUST_DECLARE_COMMAND))
print("  OK    规则 2  宿主端口无重复")
print("  OK    规则 3  所有 DATABASE_URL 指向的库都由 db-init 创建，且相关 service 等它")
print("  OK    规则 4  声明了 *_TOPIC 的 service 都等 kafka-init")
print("  OK    规则 5  %d 份边缘配置（含 k3s ConfigMap）的每个 filter 都有 typed_config"
      % _rule5_configs)
print("  OK    规则 6  compose 注入的每个 env 变量都被源码读过")
print("  OK    规则 7  src/ 下没有新增的未编译 .rs 文件")
print("  OK    规则 8  每个产出二进制的 crate 都在 ci-docker-build 的 matrix 里")
print("  OK    规则 9  没有零调用的 pub fn（扫了 %d 个定义 / %d 个文件）"
      % (_n_defs, _n_files))
print("  OK    规则 10 %d 个 crate 的 %d 处 /healthz 全部返回统一形状"
      "（另跳过 %d 个非服务 crate：%s）"
      % (_healthz_n_crates, _healthz_n_sites, len(HEALTHZ_SKIP),
         ", ".join(sorted(HEALTHZ_SKIP))))
print("  OK    规则 11 %d 个断言 /healthz 的测试都不再用统一前的键"
      "（其中 %d 个 #[ignore]，本地跑不到）"
      % (_healthz_test_n, _healthz_test_ignored))
print("  OK    规则 12 %d 处 /healthz 的实测顶层形状与 openapi HealthResponse 逐项一致"
      "（顶层键 %s）"
      % (_healthz_shape_sites,
         list(next(iter(_healthz_shapes))) if len(_healthz_shapes) == 1 else "不唯一"))
print("  OK    规则 13 %d 条 k8s/helm 探针的路径都在对应服务的源码里注册过"
      % len(_probe_sites))
print("  OK    规则 14 doc/ 下 %d 个 .md 里没有统一前的 /healthz 形状" % _doc_files)
print("  OK    规则 15 全仓 %d 处 `require_roles` 里没有把角色字面量当调用者角色传"
      % _rbac_any_calls)
print("  OK    规则 16 %d 份边缘配置：剥离客户端身份头 + jwt_authn 在位 + JWT 密钥仍是占位符"
      % _envoy_checked)
print("  OK    规则 17 %d 条 envoy 路由的 cluster 落点与 crates/ 的路由归属一致"
      % _17_total)
print("  OK    规则 18 %d 个 Deployment 的 readinessProbe 不指向不查依赖的 /healthz"
      % _18_checked)
print("  OK    规则 19 %d 个自建镜像 service 的 healthcheck 不依赖运行时镜像里没有的程序"
      % len(_our_images))
print("")
for n in notes:
    print("  提醒  " + n)
print("==> 静态检查全部通过（注意：这不替代真正 up 一次）")
