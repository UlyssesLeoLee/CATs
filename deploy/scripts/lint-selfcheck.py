#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lint-selfcheck.py — lint-compose.py 的规则自证审计器 (WBS T-18)

为什么需要它
------------
门禁自己也会假绿。deploy/BACKEND_STATUS_v0.4.md §4.1r 记的那一次
「规则 10 检查了 17/18 个**别人的**代码」就是这种形状：规则**看起来**在管，
实际上要么扫描器恒返回空集（于是"没发现问题"与"没看任何东西"输出完全一样），
要么只检查了它应该检查的那一小部分（于是"全绿"只是覆盖不全的另一个说法）。

这个脚本对 lint-compose.py 的**规则 2–19** 逐条做故障注入：

  * 反例：造一个最小违规 → 断言该规则报错，且报错里带着**该规则自己的特征**
    （该 crate 名 / 该文件名 / 该路径 / 该条规则的错误文案），
    **不是**"出现了新错误"——那样会与别的规则串味。
  * 正例：造一个最小合规变体 → 断言该规则**不**报错（正例要求整棵沙箱零报错）。
  * 覆盖验证：对多站点型规则（会遍历多个 crate / 多份清单的），
    **同时破坏两个不同站点**，断言**两个站点的名字都出现在报错里**——
    这是 §4.1r 那个"只检查了 17/18 个别人的代码"的直接反证。

隔离
----
每个用例都在**独立的临时沙箱**里跑：仓库被复制到临时目录（排除 .git /
target / .worktrees 等），改动只发生在副本里，lint 通过 `__file__` 推导出的
ROOT 也就落在副本上。**真实仓库一个字节都不动。**
lint 自己被 `import` 进当前进程（`importlib`），因此断言读的是它模块级的
`errors` 列表，而不是解析 stdout。

用法
----
    python deploy/scripts/lint-selfcheck.py             # 全量，人读表格
    python deploy/scripts/lint-selfcheck.py --json      # 结构化输出
    python deploy/scripts/lint-selfcheck.py --markdown   # 报告用表格片段
    python deploy/scripts/lint-selfcheck.py --rule 10   # 只跑某条规则
    python deploy/scripts/lint-selfcheck.py --selftest   # 只跑脚本自身的自检

只依赖 Python 标准库（外加 PyYAML——lint-compose.py 本身就需要它；
缺 PyYAML 时本脚本会报"无法自证（缺 PyYAML）"而不是崩）。
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import importlib.util
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback

SELF_PATH = os.path.abspath(__file__)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(SELF_PATH)))
LINT_REL = "deploy/scripts/lint-compose.py"

COMPOSE = "deploy/docker-compose-mvp.yml"
ENVOY = "deploy/envoy-mvp.yaml"
K3S_ENVOY = "deploy/k3s/cats-edge/envoy-deployment.yaml"
OPENAPI = "api/openapi/cats-openapi-v1.0.1.yaml"
RUNTIME_DOCKERFILE = "deploy/Dockerfile.runtime"
CI_WORKFLOW = ".github/workflows/ci-docker-build.yaml"

# 沙箱复制时排除的目录。规则本身也排除 crates/**/target 与 .git，
# 所以排除它们不改变 lint 的判定，只省时间。
IGNORE_DIRS = shutil.ignore_patterns(
    ".git", "target", ".worktrees", ".target-verify",
    ".bak-pre-cherrypick", "node_modules", "__pycache__", ".pytest_cache",
)

STATUS_PASS = "自证通过"
STATUS_PARTIAL = "部分自证"
STATUS_FAIL = "未能自证"

# 本审计覆盖的规则号下界。规则 1（MUST_DECLARE_COMMAND）不在本次范围内。
AUDIT_RULE_MIN = 2


class HarnessError(Exception):
    """用例构造失败（锚点对不上 / 文件不存在）——这是**审计结论**，不是脚本崩溃。"""


# ----------------------------------------------------------------------
# 沙箱
# ----------------------------------------------------------------------
class Sandbox:
    """仓库副本。所有改动只发生在这里。"""

    def __init__(self, base_dir: str, tag: str, repo_root: str = ROOT):
        self.tag = tag
        self.root = os.path.join(base_dir, tag)
        shutil.copytree(repo_root, self.root, ignore=IGNORE_DIRS)

    def path(self, rel: str) -> str:
        return os.path.join(self.root, rel.replace("/", os.sep))

    def exists(self, rel: str) -> bool:
        return os.path.isfile(self.path(rel))

    def read(self, rel: str) -> str:
        with io.open(self.path(rel), encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def write(self, rel: str, content: str) -> None:
        p = self.path(rel)
        d = os.path.dirname(p)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with io.open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)

    def sub(self, rel: str, old: str, new: str, count: int = 1) -> None:
        src = self.read(rel)
        n = src.count(old)
        if n != count:
            raise HarnessError("%s: 期望 %d 处 %r，实际命中 %d 处" %
                               (rel, count, old[:70], n))
        self.write(rel, src.replace(old, new))

    def append(self, rel: str, text: str) -> None:
        src = self.read(rel)
        self.write(rel, src.rstrip("\n") + "\n" + text.rstrip("\n") + "\n")

    def lines(self, rel: str):
        return self.read(rel).splitlines(True)

    def set_lines(self, rel: str, lines) -> None:
        self.write(rel, "".join(lines))

    def remove(self, rel: str) -> None:
        p = self.path(rel)
        if os.path.isfile(p):
            os.remove(p)


# ----------------------------------------------------------------------
# 跑 lint
# ----------------------------------------------------------------------
_MOD_SEQ = itertools.count()


def run_lint(sandbox: Sandbox) -> dict:
    """在沙箱里 import lint-compose.py 并取回它的 errors / notes。

    不走子进程：模块级的 `errors` 列表是**结构化**的断言对象，
    比解析 stdout 的 "  FAIL  " 前缀可靠得多。
    """
    script = sandbox.path(LINT_REL)
    name = "lint_sandbox_%d" % next(_MOD_SEQ)
    spec = importlib.util.spec_from_file_location(name, script)
    if spec is None or spec.loader is None:
        return {"ran": False, "reason": "无法为 %s 建立 import spec" % script}
    mod = importlib.util.module_from_spec(spec)

    old_argv = sys.argv[:]
    old_count_only = os.environ.pop("LINT_HEALTHZ_COUNT_ONLY", None)
    sys.argv = [script]          # 不传位置参数：规则 16 会因此只检查一份 envoy
    buf = io.StringIO()
    exit_code = 0
    try:
        with contextlib.redirect_stdout(buf):
            spec.loader.exec_module(mod)
    except SystemExit as exc:
        code = exc.code
        exit_code = code if isinstance(code, int) else (0 if code is None else 1)
    except ModuleNotFoundError as exc:
        return {"ran": False, "reason": "缺依赖 %s —— 无法自证" % exc,
                "stdout": buf.getvalue()}
    except Exception:                                   # noqa: BLE001
        return {"ran": False,
                "reason": "lint 抛出未预期异常：\n" + traceback.format_exc(),
                "stdout": buf.getvalue()}
    finally:
        sys.argv = old_argv
        if old_count_only is not None:
            os.environ["LINT_HEALTHZ_COUNT_ONLY"] = old_count_only
        sys.modules.pop(name, None)

    return {
        "ran": True,
        "exit_code": exit_code,
        "errors": list(getattr(mod, "errors", [])),
        "notes": list(getattr(mod, "notes", [])),
        "stdout": buf.getvalue(),
    }


# ----------------------------------------------------------------------
# 共用的小工具（构造用例用）
# ----------------------------------------------------------------------
def compose_service_span(sb: Sandbox, service: str):
    """返回 (lines, start, end)：compose 文件里某个 service 块的行区间。"""
    lines = sb.lines(COMPOSE)
    start = None
    for i, ln in enumerate(lines):
        if re.match(r"^  %s:\s*$" % re.escape(service), ln):
            start = i
            break
    if start is None:
        raise HarnessError("compose 里找不到 service '%s'" % service)
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if re.match(r"^  [A-Za-z][\w.-]*:\s*$", lines[j]):
            end = j
            break
    return lines, start, end


def insert_into_compose_service(sb: Sandbox, service: str, anchor: str,
                                payload: str) -> None:
    """在 compose 里某个 service 块中，anchor 行之后插入 payload（多行）。"""
    lines, start, end = compose_service_span(sb, service)
    for j in range(start, end):
        if anchor in lines[j]:
            new = lines[:j + 1] + [payload] + lines[j + 1:]
            sb.set_lines(COMPOSE, new)
            return
    raise HarnessError("compose 的 service '%s' 里找不到锚点 %r" % (service, anchor))


def route_header_line(sb: Sandbox, rel: str, prefix: str) -> int:
    """返回某份 envoy 配置里，prefix 指定路由的 request_headers_to_remove 行号。"""
    lines = sb.lines(rel)
    for i, ln in enumerate(lines):
        if ('prefix: "%s"' % prefix) in ln:
            for j in range(i + 1, min(i + 8, len(lines))):
                if "request_headers_to_remove" in lines[j]:
                    return j
            raise HarnessError("%s: 路由 %s 下没有 request_headers_to_remove" % (rel, prefix))
    raise HarnessError("%s: 找不到路由 %s" % (rel, prefix))


def drop_route_headers(sb: Sandbox, rel: str, prefix: str) -> None:
    lines = sb.lines(rel)
    j = route_header_line(sb, rel, prefix)
    del lines[j]
    sb.set_lines(rel, lines)


def add_extra_route_header(sb: Sandbox, rel: str, prefix: str,
                           extra: str) -> None:
    lines = sb.lines(rel)
    j = route_header_line(sb, rel, prefix)
    lines[j] = lines[j].replace("]", ', "%s"]' % extra)
    sb.set_lines(rel, lines)


def drop_router_typed_config(sb: Sandbox, rel: str) -> None:
    """删掉某份 envoy 配置里 router filter 的 typed_config（模拟真实事故形态）。"""
    lines = sb.lines(rel)
    for i, ln in enumerate(lines):
        if "name: envoy.filters.http.router" in ln:
            j = i + 1
            while j < len(lines) and "typed_config" not in lines[j]:
                j += 1
            k = j + 1
            while k < len(lines) and '"@type"' not in lines[k]:
                k += 1
            if j >= len(lines) or k >= len(lines):
                raise HarnessError("%s: router filter 的 typed_config 结构不完整" % rel)
            del lines[j:k + 1]
            sb.set_lines(rel, lines)
            return
    raise HarnessError("%s: 找不到 envoy.filters.http.router" % rel)


def add_healthcheck(sb: Sandbox, service: str, prog: str) -> None:
    """给某个 compose service 加一个调用 prog 的 healthcheck。"""
    lines, start, end = compose_service_span(sb, service)
    block = [
        "    healthcheck:\n",
        '      test: ["CMD-SHELL", "%s -fsS http://localhost:8080/healthz || exit 1"]\n' % prog,
        "      interval: 10s\n",
        "      timeout: 3s\n",
        "      retries: 5\n",
    ]
    ins = end
    for j in range(start, end):
        if re.match(r"^    depends_on:\s*$", lines[j]):
            ins = j
            break
    sb.set_lines(COMPOSE, lines[:ins] + block + lines[ins:])


# 反例/正例用的代码片段 --------------------------------------------------
LEGACY_TEST_TMPL = """// selfcheck %s: 断言统一前的 /healthz 形状
#[test]
fn selfcheck_legacy_healthz_shape_%s() {
    let body: serde_json::Value =
        serde_json::json!({ "status": "ok", "service": "auth-service" });
    assert!(body["service"].is_string());
}
"""

NEW_TEST = """// selfcheck 正例: 断言统一后的 /healthz 形状
#[test]
fn selfcheck_new_healthz_shape() {
    let body: serde_json::Value = serde_json::json!({ "status": "ok" });
    assert!(body["app"]["name"].is_string());
}
"""

LEGACY_DOC = """# selfcheck 旧形状反例

统一前的 /healthz 响应体：

```json
{ "status": "ok", "service": "auth-service" }
```
"""

LEGACY_DOC_COMMENTED = """# selfcheck 旧形状正例（整段放进 HTML 注释）

规则 14 会先剥掉 HTML 注释再扫，所以下面这段不算违规：

<!--
{ "status": "ok", "service": "auth-service" }
-->
"""

ROLES_LITERAL_SNIPPET = """
// ── selfcheck: 把「允许的角色」当「调用者的角色」传给 require_roles ──
fn selfcheck_require_roles_literal_probe() {
    let checker = cats_rbac::RbacChecker::new();
    let _ = cats_rbac::service_helpers::require_roles(
        &checker,
        &[cats_rbac::Role::Sponsor, cats_rbac::Role::RustLead],
        cats_rbac::Resource::Task,
        cats_rbac::Action::Update,
    );
}
"""

ROLES_VARIABLE_SNIPPET = """
// ── selfcheck: 从请求头解出角色、以变量传给 require_roles ──
fn selfcheck_require_roles_variable_probe() {
    let checker = cats_rbac::RbacChecker::new();
    let roles: Vec<cats_rbac::Role> = Vec::new();
    let _ = cats_rbac::service_helpers::require_roles(
        &checker,
        &roles,
        cats_rbac::Resource::Task,
        cats_rbac::Action::Update,
    );
}
"""


def _mut_r6_positive(sb: Sandbox) -> None:
    """给 auth-service 注入一个**源码确实读过**的环境变量。"""
    sb.sub(
        COMPOSE,
        '      DATABASE_URL: "postgres://postgres:dev_only_local@postgres:5432/auth_db"\n',
        '      DATABASE_URL: "postgres://postgres:dev_only_local@postgres:5432/auth_db"\n'
        '      SEED_EMAIL: "selfcheck@example.invalid"\n',
    )


def _mut_r8_negative(sb: Sandbox) -> None:
    sb.write("crates/selfcheck-svc/src/main.rs", "fn main() {}\n")
    sb.sub(CARGO_TOML, '    "crates/common",\n',
           '    "crates/common",\n    "crates/selfcheck-svc",\n')


def _mut_r8_positive(sb: Sandbox) -> None:
    _mut_r8_negative(sb)
    sb.sub(
        CI_WORKFLOW,
        "          - service: auth-service\n            crate: auth-service\n",
        "          - service: selfcheck-svc\n"
        "            crate: selfcheck-svc\n"
        "            port: 8099\n"
        "          - service: auth-service\n            crate: auth-service\n",
    )


CARGO_TOML = "Cargo.toml"


# ----------------------------------------------------------------------
# 规则定义
# ----------------------------------------------------------------------
def _c(kind, desc, mutate, must=(), must_not=(), clean=False):
    return {
        "kind": kind, "desc": desc, "mutate": mutate,
        "must": list(must), "must_not": list(must_not), "clean": clean,
    }


# ----------------------------------------------------------------------
# 规则发现 —— 清单必须来自被审计对象本身，不能写死在这里
# ----------------------------------------------------------------------
# 为什么要现场解析：本脚本审计的是**另一个文件**。如果规则清单写死在本脚本里，
# 那边新增一条规则时，本脚本会**照旧全绿** —— 那正是 §4.1r 的形状
# （"规则 10 检查了 17/18 个别人的代码"）。审计器自己不能犯同一个错。
#
# 四个来源取并集，任意一个漏掉都不至于让新规则"隐身"：
#   1. 结尾 OK 块里的 `规则 N  <名字>`（规则对外报告的名字）
#   2. 源码注释里的 `# 规则 N:` 标记（规则的标题）
#   3. 失效断言里的 `规则 N 失效`（有守卫的规则才有）
#   4. 报错文案里的 `规则 N`（err("规则 N：…")）
_RULE_OK_RE = re.compile(r'"\s*OK\s+规则\s+(\d+)\s+([^"]*)"')
_RULE_MARKER_RE = re.compile(r"^#\s*规则\s+(\d+)\b", re.M)
_RULE_FAIL_RE = re.compile(r"规则\s+(\d+)\s+失效")
_RULE_ERR_RE = re.compile(r'err\(\s*"规则\s+(\d+)')


def discover_lint_rules(path=None):
    """现场解析 lint-compose.py，返回 (规则号 → 规则名, 规则号集合)。

    解析不出来时返回空字典 —— 调用方必须把它当成"无法自证"，
    不能当成"没有新规则"。
    """
    p = path or os.path.join(ROOT, LINT_REL.replace("/", os.sep))
    try:
        with io.open(p, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
    except OSError:
        return {}, set()
    names = {}
    for num, name in _RULE_OK_RE.findall(src):
        names.setdefault(int(num), name.strip())
    nums = set(names)
    nums |= {int(m) for m in _RULE_MARKER_RE.findall(src)}
    nums |= {int(m) for m in _RULE_FAIL_RE.findall(src)}
    nums |= {int(m) for m in _RULE_ERR_RE.findall(src)}
    return names, nums


def _name_looks_same(a, b):
    """两个规则名是否指同一条规则（宽松判定，只用来提醒，不用来判失败）。

    审计表里的名字是**摘写**的（"没有零调用的 pub fn"），lint 自己的 OK 块里是
    完整句（"没有零调用的 pub fn（扫了 %d 个定义 / %d 个文件）"）。所以不能直接
    比字符串。判据：审计表名字里任何一个**有实义的词**出现在 lint 的名字里，
    就认为没改过名；只有全部都不出现才提醒。
    """
    toks = [t for t in re.split(r"[\s/、，,：:（）()\[\]「」\"'`*+]+", a) if len(t) >= 3]
    if not toks:
        return True
    return any(t in b for t in toks)


def check_rule_coverage(lint_path=None):
    """比对"被审计对象声明的规则"与"本脚本确实审了的规则"。

    返回 dict：
      discovered   被审计对象声明的规则号（全部）
      in_scope     落在本次审计范围内的规则号（>= AUDIT_RULE_MIN）
      audited      本脚本有故障注入用例的规则号
      unaudited    声明了但**没有**用例的规则 → 未能自证（不许含糊放过）
      stale        有用例但被审计对象里已经没有的规则 → 用例表腐烂
      renamed      规则名与被审计对象对不上的（只提醒，不判失败）
      ok           是否覆盖完整
    """
    lint_p = lint_path or os.path.join(ROOT, LINT_REL.replace("/", os.sep))
    names, discovered = discover_lint_rules(lint_p)
    readable = os.path.isfile(lint_p)
    audited = {r["num"] for r in RULES}
    in_scope = {n for n in discovered if n >= AUDIT_RULE_MIN}
    unaudited = sorted(in_scope - audited)
    stale = sorted(audited - discovered) if readable else []
    renamed = []
    for r in RULES:
        live = names.get(r["num"])
        if live and not _name_looks_same(r["name"], live):
            renamed.append({"num": r["num"], "audited_name": r["name"],
                            "live_name": live})
    return {
        "readable": readable,
        "discovered": sorted(discovered),
        "in_scope": sorted(in_scope),
        "audited": sorted(audited),
        "unaudited": unaudited,
        "stale": stale,
        "renamed": renamed,
        "ok": readable and not unaudited and not stale,
    }


# ----------------------------------------------------------------------
# 规则定义
# ----------------------------------------------------------------------
RULES = [
    {
        "num": 2,
        "name": "宿主端口无重复",
        "scope": "deploy/docker-compose-mvp.yml → services[].ports（宿主端口 = 端口串倒数第 2 段）",
        "cases": [
            _c("negative",
               "把 user-service 的宿主端口 8082 改成 8081（与 auth-service 撞车）",
               lambda sb: sb.sub(COMPOSE, '"127.0.0.1:8082:8080"', '"127.0.0.1:8081:8080"'),
               must=[r"宿主端口 8081 被多个 service 声明", r"auth-service", r"user-service"]),
            _c("positive",
               "把 user-service 的宿主端口改成没人用的 8099",
               lambda sb: sb.sub(COMPOSE, '"127.0.0.1:8082:8080"', '"127.0.0.1:8099:8080"'),
               must_not=[r"宿主端口 \d+ 被多个 service 声明"], clean=True),
        ],
    },
    {
        "num": 3,
        "name": "所有 DATABASE_URL 指向的库都由 db-init 创建，且相关 service 等它",
        "scope": "deploy/docker-compose-mvp.yml → services[].environment.DATABASE_URL；deploy/scripts/init-databases.sh",
        "cases": [
            _c("negative",
               "把 auth-service 的 DATABASE_URL 指到一个 init-databases.sh 不创建的库",
               lambda sb: sb.sub(COMPOSE, "@postgres:5432/auth_db", "@postgres:5432/selfcheck_missing_db"),
               must=[r"库 'selfcheck_missing_db' 被 auth-service 使用",
                     r"init-databases\.sh 不会创建它"]),
            _c("positive",
               "把 auth-service 的 DATABASE_URL 指向已由 init-databases.sh 创建的 task_db"
               "（auth-service 已 depends_on db-init）",
               lambda sb: sb.sub(COMPOSE, "@postgres:5432/auth_db", "@postgres:5432/task_db"),
               must_not=[r"库 'task_db' 被", r"depends_on 里没有 db-init"], clean=True),
        ],
    },
    {
        "num": 4,
        "name": "声明了 *_TOPIC 的 service 都等 kafka-init",
        "scope": "deploy/docker-compose-mvp.yml → services[].environment（键名以 _TOPIC 结尾）",
        "cases": [
            _c("negative",
               "删掉 audit-service 的 depends_on 里的 kafka-init",
               lambda sb: sb.sub(COMPOSE,
                                 "      kafka-init: { condition: service_completed_successfully }\n", ""),
               must=[r"service 'audit-service' 监听 topic", r"depends_on 里没有 kafka-init"]),
            _c("positive",
               "把 audit-service 的 KAFKA_AUDIT_TOPIC 改成另一个 topic 名（依赖关系不变）",
               lambda sb: sb.sub(COMPOSE, 'KAFKA_AUDIT_TOPIC: "cats.audit.v1"',
                                 'KAFKA_AUDIT_TOPIC: "cats.audit.v2"'),
               must_not=[r"监听 topic"], clean=True),
        ],
    },
    {
        "num": 5,
        "name": "envoy 每个 filter 都有 typed_config",
        "scope": "全仓发现的每份 envoy 配置（deploy/envoy-mvp.yaml + k3s ConfigMap 内嵌；T-29 扩展）",
        "cases": [
            _c("negative",
               "删掉 envoy bootstrap 里 router filter 的 typed_config",
               lambda sb: sb.sub(
                   ENVOY,
                   '                  - name: envoy.filters.http.router\n'
                   '                    typed_config:\n'
                   '                      "@type": type.googleapis.com/envoy.extensions.filters.http.router.v3.Router\n',
                   '                  - name: envoy.filters.http.router\n'),
               must=[r"envoy http_filter 'envoy\.filters\.http\.router' 缺 typed_config"]),
            _c("positive",
               "给 envoy bootstrap 加一条**带** typed_config 的 http_filter",
               lambda sb: sb.sub(
                   ENVOY,
                   '                  - name: envoy.filters.http.router\n',
                   '                  - name: envoy.filters.http.selfcheck\n'
                   '                    typed_config:\n'
                   '                      "@type": type.googleapis.com/envoy.extensions.filters.http.router.v3.Router\n'
                   '                  - name: envoy.filters.http.router\n'),
               must_not=[r"缺 typed_config"], clean=True),
        ],
    },
    {
        "num": 6,
        "name": "compose 注入的每个 env 变量都被源码读过",
        "scope": "deploy/docker-compose-mvp.yml → services[].environment × crates/<svc>/src/**/*.rs（含仓内 path 依赖）",
        "cases": [
            _c("negative",
               "给 user-service 注入一个源码从没读过的环境变量",
               lambda sb: sb.sub(
                   COMPOSE,
                   '      DATABASE_URL: "postgres://postgres:dev_only_local@postgres:5432/user_db"\n',
                   '      DATABASE_URL: "postgres://postgres:dev_only_local@postgres:5432/user_db"\n'
                   '      SELFCHECK_UNREAD_ENV: "1"\n'),
               must=[r"service 'user-service' 设了环境变量 SELFCHECK_UNREAD_ENV",
                     r'没有任何 env::var\("SELFCHECK_UNREAD_ENV"\)']),
            _c("positive",
               "给 auth-service 注入一个源码**确实读过**的变量（SEED_EMAIL）",
               _mut_r6_positive,
               must_not=[r"设了环境变量"], clean=True),
        ],
    },
    {
        "num": 7,
        "name": "src/ 下没有新增的未编译 .rs 文件",
        "scope": "crates/*/src/**/*.rs 对比 lib.rs / main.rs 的 mod 传递闭包",
        "cases": [
            _c("negative",
               "往 crates/common/src/ 放一个没有任何 mod 声明引用的 .rs",
               lambda sb: sb.write("crates/common/src/selfcheck_orphan.rs",
                                    "// selfcheck: 写了但从未被编译\n"),
               must=[r"crate 'common' 的 src/selfcheck_orphan\.rs 没被任何 mod 声明引用"]),
            _c("positive",
               "同样的文件，但在 crates/common/src/lib.rs 里补上 mod 声明",
               lambda sb: (sb.write("crates/common/src/selfcheck_orphan.rs",
                                    "// selfcheck: 已被 mod 声明\n"),
                           sb.append("crates/common/src/lib.rs", "mod selfcheck_orphan;")),
               must_not=[r"selfcheck_orphan\.rs 没被任何 mod 声明引用"], clean=True),
        ],
    },
    {
        "num": 8,
        "name": "每个产出二进制的 crate 都在 ci-docker-build 的 matrix 里",
        "scope": "Cargo.toml（workspace members）× crates/*/src/main.rs 对比 .github/workflows/ci-docker-build.yaml",
        "cases": [
            _c("negative",
               "新增一个产出二进制的 crate selfcheck-svc，但没加进 ci-docker-build 的 matrix",
               _mut_r8_negative,
               must=[r"crate 'selfcheck-svc' 会产出二进制，但不在 ci-docker-build 的 matrix 里"]),
            _c("positive",
               "同一个新 crate，同时加进 ci-docker-build 的 matrix",
               _mut_r8_positive,
               must_not=[r"selfcheck-svc"], clean=True),
        ],
    },
    {
        "num": 9,
        "name": "没有零调用的 pub fn",
        "scope": "crates/**/*.rs（含 tests/ 与内联 #[cfg(test)]）",
        "cases": [
            _c("negative",
               "在 crates/common 里加一个全仓零调用的 pub fn",
               lambda sb: (sb.write("crates/common/src/selfcheck_dead.rs",
                                    "pub fn selfcheck_unused_fn() -> u32 { 0 }\n"),
                           sb.append("crates/common/src/lib.rs", "pub mod selfcheck_dead;")),
               must=[r"pub fn `selfcheck_unused_fn\(\)` 全仓库零调用方"]),
            _c("positive",
               "同样加一个 pub fn，但在内联 #[cfg(test)] 里调用它（测试引用也算引用）",
               lambda sb: (sb.write(
                   "crates/common/src/selfcheck_live.rs",
                   "pub fn selfcheck_live_fn() -> u32 { 7 }\n\n"
                   "#[cfg(test)]\nmod tests {\n    #[test]\n    fn selfcheck_live_is_called() {\n"
                   "        let _ = selfcheck_live_fn();\n    }\n}\n"),
                   sb.append("crates/common/src/lib.rs", "pub mod selfcheck_live;")),
               must_not=[r"selfcheck_live_fn"], clean=True),
        ],
    },
    {
        "num": 10,
        "name": "/healthz 全部返回统一形状",
        "scope": "crates/*/src/**/*.rs（排除 tests/）里的 /healthz 注册点",
        "cases": [
            _c("negative",
               "把 user-service 的 healthz 里 env!(\"CARGO_PKG_NAME\") 换成字面量",
               lambda sb: sb.sub("crates/user-service/src/handlers.rs",
                                 'name: env!("CARGO_PKG_NAME").to_string(),',
                                 'name: "user-service".to_string(),'),
               must=[r"crate 'user-service' 的 /healthz handler", r"不合统一形状",
                     r'没有 env!\("CARGO_PKG_NAME"\)']),
            _c("positive",
               "把 user-service 的 healthz 里的 version 换成字面量"
               "（name 仍是 env!，顶层形状仍合法）",
               lambda sb: sb.sub("crates/user-service/src/handlers.rs",
                                 'version: env!("CARGO_PKG_VERSION").to_string(),',
                                 'version: "0.0.0-selfcheck".to_string(),'),
               must_not=[r"crate 'user-service' 的 /healthz handler"], clean=True),
        ],
    },
    {
        "num": 11,
        "name": "断言 /healthz 的测试都不再用统一前的键",
        "scope": "crates/**/*.rs 里带 #[test]/#[tokio::test]/#[actix_web::test] 的用例",
        "cases": [
            _c("negative",
               "加一个仍断言 body[\"service\"] 的 healthz 测试",
               lambda sb: sb.write("crates/user-service/tests/selfcheck_legacy_healthz.rs",
                                    LEGACY_TEST_TMPL % ("反例", "a")),
               must=[r"测试 crates/user-service/tests/selfcheck_legacy_healthz\.rs:\d+ 的 "
                     r"`selfcheck_legacy_healthz_shape_a\(\)` 仍断言统一前的 /healthz 形状的键"]),
            _c("positive",
               "加一个断言新形状 body[\"app\"][\"name\"] 的 healthz 测试",
               lambda sb: sb.write("crates/user-service/tests/selfcheck_new_healthz.rs",
                                    NEW_TEST),
               must_not=[r"仍断言统一前的 /healthz 形状"], clean=True),
        ],
    },
    {
        "num": 12,
        "name": "openapi 的 HealthResponse 与 Rust 实测形状逐项一致",
        "scope": "crates/*/src/**/*.rs（Rust 侧实测形状）× api/openapi/cats-openapi-v1.0.1.yaml（spec 侧）",
        "cases": [
            _c("negative",
               "给 openapi 的 HealthResponse 多加一个属性 selfcheck_extra",
               lambda sb: sb.sub(
                   OPENAPI,
                   '        status: { type: string, example: "ok" }\n',
                   '        status: { type: string, example: "ok" }\n'
                   '        selfcheck_extra: { type: string }\n'),
               must=[r"规则 12：openapi 的 HealthResponse 形状与 Rust 实测不一致",
                     r"selfcheck_extra"]),
            _c("positive",
               "只给 openapi 的 status 属性补一段 description（键集合不变）",
               lambda sb: sb.sub(
                   OPENAPI,
                   '        status: { type: string, example: "ok" }\n',
                   '        status: { type: string, example: "ok", '
                   'description: "selfcheck legal variant" }\n'),
               must_not=[r"规则 12"], clean=True),
        ],
    },
    {
        "num": 13,
        "name": "k8s/helm 探针的路径都在对应服务的源码里注册过",
        "scope": "deploy/helm/*/values.yaml + deploy/k3s/**/*.yaml 对比 crates/*/src/**/*.rs",
        "cases": [
            _c("negative",
               "把 auth-service 的 readinessProbe 指向一个源码里没注册的路径",
               lambda sb: sb.sub("deploy/k3s/cats-core/auth-service.yaml",
                                 "              path: /readyz\n",
                                 "              path: /selfcheck-not-registered\n"),
               must=[r"规则 13：k3s/cats-core/auth-service\.yaml 里 auth-service 的 "
                     r"readinessProbe 打的是 `/selfcheck-not-registered`",
                     r"crates/auth-service/src 下没有注册过这个路径"]),
            _c("positive",
               "把 auth-service 的 livenessProbe 改成 /readyz（该路径确实注册过）",
               lambda sb: sb.sub("deploy/k3s/cats-core/auth-service.yaml",
                                 "              path: /healthz\n",
                                 "              path: /readyz\n"),
               must_not=[r"规则 13"], clean=True),
        ],
    },
    {
        "num": 14,
        "name": "doc/ 下没有统一前的 /healthz 形状",
        "scope": "doc/**/*.md（逐行剥 HTML 注释后再匹配）",
        "cases": [
            _c("negative",
               "在 doc/ 下放一份写着统一前形状的 md",
               lambda sb: sb.write("doc/05-其他/管理/selfcheck_legacy_shape.md", LEGACY_DOC),
               must=[r"规则 14：doc/05-其他/管理/selfcheck_legacy_shape\.md:\d+ "
                     r"仍写着统一前的 /healthz 形状"]),
            _c("positive",
               "同一份内容，但整段放进 HTML 注释里",
               lambda sb: sb.write("doc/05-其他/管理/selfcheck_legacy_shape.md",
                                    LEGACY_DOC_COMMENTED),
               must_not=[r"规则 14"], clean=True),
        ],
    },
    {
        "num": 15,
        "name": "require_roles 没有把角色字面量当调用者角色传",
        "scope": "crates/*/src/**/*.rs（排除 cats-rbac 自身）",
        "cases": [
            _c("negative",
               "把角色字面量数组当「调用者的角色」传给 require_roles",
               lambda sb: sb.append("crates/worker-service/src/handlers.rs",
                                    ROLES_LITERAL_SNIPPET),
               must=[r"规则 15：crates/worker-service/src/handlers\.rs:\d+ 传给 "
                     r"`require_roles` 的第二个参数是角色\*\*字面量数组\*\*"]),
            _c("positive",
               "同样的调用，但第二个参数传的是从请求头解出来的变量",
               lambda sb: sb.append("crates/worker-service/src/handlers.rs",
                                    ROLES_VARIABLE_SNIPPET),
               must_not=[r"规则 15"], clean=True),
        ],
    },
    {
        "num": 16,
        "name": "边缘配置剥离客户端身份头 + jwt_authn 在位 + JWT 密钥仍是占位符",
        "scope": "deploy/envoy-mvp.yaml + deploy/k3s/** 里 ConfigMap.envoy.yaml（**全仓发现**）",
        "cases": [
            _c("negative",
               "删掉 envoy bootstrap 里 /v1/users 路由的 request_headers_to_remove",
               lambda sb: drop_route_headers(sb, ENVOY, "/v1/users"),
               must=[r"规则 16：deploy/envoy-mvp\.yaml 的路由 `/v1/users` "
                     r"没有剥离客户端自带的头", r"x-cats-roles"]),
            _c("positive",
               "给同一条路由再加一个无关的剥离头（身份头仍在）",
               lambda sb: add_extra_route_header(sb, ENVOY, "/v1/users", "x-cats-selfcheck"),
               must_not=[r"规则 16"], clean=True),
        ],
    },
    {
        "num": 17,
        "name": "envoy 路由的 cluster 落点与 crates/ 的路由归属一致",
        "scope": "全仓边缘配置 × crates/*/src/{handlers.rs,main.rs,lib.rs,app.rs}",
        "cases": [
            _c("negative",
               "把 envoy 里 /v1/users 的 cluster 改成 auth_service（该前缀其实是 user-service 的）",
               lambda sb: sb.sub(ENVOY,
                                 "                          route: { cluster: user_service }\n",
                                 "                          route: { cluster: auth_service }\n"),
               must=[r"规则 17：deploy/envoy-mvp\.yaml 的路由 `/v1/users` 指向 "
                     r"cluster `auth_service`", r"但该前缀是由 user-service 注册的"]),
            _c("positive",
               "给 envoy 加一条落点与归属一致的路由（/v1/auth/login → auth_service）",
               lambda sb: sb.sub(
                   ENVOY,
                   '                        - match: { prefix: "/v1/audit-logs" }\n',
                   '                        - match: { prefix: "/v1/auth/login" }\n'
                   '                          route: { cluster: auth_service }\n'
                   '                          request_headers_to_remove: '
                   '["x-cats-user-id", "x-cats-roles"]\n'
                   '                        - match: { prefix: "/v1/audit-logs" }\n'),
               must_not=[r"规则 17"], clean=True),
        ],
    },
    {
        "num": 18,
        "name": "Deployment 的 readinessProbe 不指向不查依赖的 /healthz",
        "scope": "deploy/k3s/**/*.yaml 里的 Deployment（只认 httpGet 探针）",
        "cases": [
            _c("negative",
               "把 audit-service 的 readinessProbe 改回 /healthz",
               lambda sb: sb.sub("deploy/k3s/cats-core/audit-service.yaml",
                                 "readinessProbe: { httpGet: { path: /readyz, port: 8080 } }",
                                 "readinessProbe: { httpGet: { path: /healthz, port: 8080 } }"),
               must=[r"规则 18：Deployment `audit-service`（audit-service\.yaml）的 "
                     r"readinessProbe 指向 `/healthz`"]),
            _c("positive",
               "把 auth-service 的 readinessProbe 从 httpGet 改成 tcpSocket"
               "（本条只管 httpGet，tcpSocket 是明写的边界）",
               lambda sb: sb.sub(
                   "deploy/k3s/cats-core/auth-service.yaml",
                   "          readinessProbe:\n            httpGet:\n"
                   "              path: /readyz\n              port: 8080\n",
                   "          readinessProbe:\n            tcpSocket:\n"
                   "              port: 8080\n"),
               must_not=[r"规则 18"], clean=True),
        ],
    },
    {
        "num": 19,
        "name": "自建镜像 service 的 healthcheck 不依赖运行时镜像里没有的程序",
        "scope": "deploy/docker-compose-mvp.yml（<<: *cargo-base 的 service 的 healthcheck）× deploy/Dockerfile.runtime",
        "cases": [
            _c("negative",
               "给 user-service 加一个用 curl 的 healthcheck（运行时镜像没装 curl）",
               lambda sb: add_healthcheck(sb, "user-service", "curl"),
               must=[r"规则 19：compose service `user-service` 的 healthcheck 调用了 `curl`",
                     r"镜像里没有 curl"]),
            _c("positive",
               "同一个 healthcheck，但同时在 deploy/Dockerfile.runtime 里装上 curl",
               lambda sb: (add_healthcheck(sb, "user-service", "curl"),
                           sb.sub(RUNTIME_DOCKERFILE,
                                  "ca-certificates libssl3 libpq5",
                                  "ca-certificates libssl3 libpq5 curl")),
               must_not=[r"规则 19"], clean=True),
        ],
    },
]


# ----------------------------------------------------------------------
# 覆盖验证（多站点型规则：同时破坏两个站点，两个名字都要出现在报错里）
# ----------------------------------------------------------------------
COVERAGE = [
    {
        "num": 5,
        "desc": "把**生产那份**（k3s ConfigMap）envoy 的 router filter typed_config 删掉 —— "
                "期望规则 5 报出来（T-29 已扩展扫描范围，缺口关闭）",
        "mutate": lambda sb: drop_router_typed_config(sb, K3S_ENVOY),
        "must": [r"规则 5"],
    },
    {
        "num": 7,
        "desc": "同时在两个 crate 里放未被 mod 声明引用的 .rs",
        "mutate": lambda sb: (sb.write("crates/common/src/selfcheck_orphan_a.rs", "// a\n"),
                              sb.write("crates/auth-service/src/selfcheck_orphan_b.rs", "// b\n")),
        "must": [r"crate 'common' 的 src/selfcheck_orphan_a\.rs",
                 r"crate 'auth-service' 的 src/selfcheck_orphan_b\.rs"],
    },
    {
        "num": 9,
        "desc": "同时在两个 crate 里放零调用的 pub fn",
        "mutate": lambda sb: (
            sb.write("crates/common/src/selfcheck_dead_a.rs",
                     "pub fn selfcheck_dead_a_fn() -> u32 { 1 }\n"),
            sb.append("crates/common/src/lib.rs", "pub mod selfcheck_dead_a;"),
            sb.write("crates/auth-service/src/selfcheck_dead_b.rs",
                     "pub fn selfcheck_dead_b_fn() -> u32 { 2 }\n"),
            sb.append("crates/auth-service/src/lib.rs", "pub mod selfcheck_dead_b;")),
        "must": [r"pub fn `selfcheck_dead_a_fn\(\)`", r"pub fn `selfcheck_dead_b_fn\(\)`"],
    },
    {
        "num": 10,
        "desc": "同时破坏两个 crate 的 healthz 形状",
        "mutate": lambda sb: (
            sb.sub("crates/user-service/src/handlers.rs",
                   'name: env!("CARGO_PKG_NAME").to_string(),',
                   'name: "user-service".to_string(),'),
            sb.sub("crates/auth-service/src/handlers.rs",
                   'name: env!("CARGO_PKG_NAME").to_string(),',
                   'name: "auth-service".to_string(),')),
        "must": [r"crate 'user-service' 的 /healthz handler",
                 r"crate 'auth-service' 的 /healthz handler"],
    },
    {
        "num": 11,
        "desc": "同时在两个 crate 里放断言旧形状的 healthz 测试",
        "mutate": lambda sb: (
            sb.write("crates/user-service/tests/selfcheck_legacy_a.rs",
                     LEGACY_TEST_TMPL % ("覆盖反例 A", "a")),
            sb.write("crates/auth-service/tests/selfcheck_legacy_b.rs",
                     LEGACY_TEST_TMPL % ("覆盖反例 B", "b"))),
        "must": [r"crates/user-service/tests/selfcheck_legacy_a\.rs",
                 r"crates/auth-service/tests/selfcheck_legacy_b\.rs"],
    },
    {
        "num": 13,
        "desc": "同时把两个 Deployment 的探针路径指到未注册的路径",
        "mutate": lambda sb: (
            sb.sub("deploy/k3s/cats-core/auth-service.yaml",
                   "              path: /readyz\n",
                   "              path: /selfcheck-bad-a\n"),
            sb.sub("deploy/k3s/cats-core/user-service.yaml",
                   "httpGet: { path: /readyz, port: 8080 }",
                   "httpGet: { path: /selfcheck-bad-b, port: 8080 }")),
        "must": [r"k3s/cats-core/auth-service\.yaml.*`/selfcheck-bad-a`",
                 r"k3s/cats-core/user-service\.yaml.*`/selfcheck-bad-b`"],
    },
    {
        "num": 15,
        "desc": "同时在两个 crate 里把角色字面量传给 require_roles",
        "mutate": lambda sb: (
            sb.append("crates/worker-service/src/handlers.rs", ROLES_LITERAL_SNIPPET),
            sb.append("crates/task-service/src/handlers.rs", ROLES_LITERAL_SNIPPET)),
        "must": [r"crates/worker-service/src/handlers\.rs", r"crates/task-service/src/handlers\.rs"],
    },
    {
        "num": 16,
        "desc": "同时在两份边缘配置（独立 bootstrap + k3s ConfigMap）里删掉身份头剥离",
        "mutate": lambda sb: (drop_route_headers(sb, ENVOY, "/v1/users"),
                              drop_route_headers(sb, K3S_ENVOY, "/v1/users")),
        "must": [r"规则 16：deploy/envoy-mvp\.yaml 的路由 `/v1/users`",
                 r"规则 16：deploy/k3s/cats-edge/envoy-deployment\.yaml "
                 r"\(ConfigMap/envoy\.yaml\) 的路由 `/v1/users`"],
    },
    {
        "num": 18,
        "desc": "同时把两个 Deployment 的 readinessProbe 指向 /healthz",
        "mutate": lambda sb: (
            sb.sub("deploy/k3s/cats-core/audit-service.yaml",
                   "readinessProbe: { httpGet: { path: /readyz, port: 8080 } }",
                   "readinessProbe: { httpGet: { path: /healthz, port: 8080 } }"),
            sb.sub("deploy/k3s/cats-core/user-service.yaml",
                   "httpGet: { path: /readyz, port: 8080 }",
                   "httpGet: { path: /healthz, port: 8080 }")),
        "must": [r"Deployment `audit-service`", r"Deployment `user-service`"],
    },
]


# ----------------------------------------------------------------------
# 扫描器失效注入（假绿反证）
# ----------------------------------------------------------------------
# 上面那组用例证明的是「规则能挡住违规」。这一组证明的是**反过来**：
# 「规则自己的扫描器坏掉时，门禁会不会响」。
#
# 这正是 BACKEND_STATUS_v0.4 §4.1h / §4.1r 记的那类形状：
# 扫描器恒返回空集 ⇒ 零违规 ⇒ 门禁全绿 ⇒ 而"全绿"与"根本没看"输出完全一样。
#
# 两种结局：
#   guard  —— 期望门禁报出「规则 N 失效：…」（脚本里有扫描器有效性阈值断言）。
#             守住了，说明这条规则不会假绿。
#   silent —— 期望门禁**仍然全绿**（该规则没有有效性断言）。
#             若成立，这就是一条**审计发现**：这条规则一旦扫描器坏掉就静默放行。
#
# 破坏动作全部发生在**沙箱副本**里，lint-compose.py 本身一行都不改。
SABOTAGE = [
    {
        "num": 2, "expect": "silent",
        "desc": "把规则 2 的「宿主端口被多个 service 声明」判定短路",
        "mutate": lambda sb: sb.sub(LINT_REL,
                                   "    if len(owners) > 1:",
                                   "    if False:"),
        "silent_patterns": [r"宿主端口 \d+ 被多个 service 声明"],
    },
    {
        "num": 3, "expect": "silent",
        "desc": "把规则 3 的「库未被 init-databases.sh 创建」判定短路",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            "    if (\"[%s]\" % db) not in init_src and ('\"%s\"' % db) not in init_src:",
            "    if False:"),
        "silent_patterns": [r"init-databases\.sh 不会创建它"],
    },
    {
        "num": 4, "expect": "silent",
        "desc": "把规则 4 的「depends_on 里没有 kafka-init」判定短路",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            '    if isinstance(dep, dict) and "kafka-init" not in dep:',
            "    if False:"),
        "silent_patterns": [r"depends_on 里没有 kafka-init"],
    },
    {
        "num": 5, "expect": "silent",
        "desc": "把规则 5 的 envoy filter 遍历清空（等于没查任何 filter）",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            '            for filt in fc.get("filters") or []:',
            "            for filt in []:"),
        "silent_patterns": [r"缺 typed_config"],
    },
    {
        "num": 6, "expect": "silent",
        "desc": "把规则 6 的「compose 注入的每个 env」遍历清空",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            "    for var in sorted(env_block):",
            "    for var in []:"),
        "silent_patterns": [r"没有任何 env::var"],
    },
    {
        "num": 7, "expect": "silent",
        "desc": "把规则 7 的「新增孤儿文件」上报循环清空（扫描照跑，结论照旧绿）",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            "    for o in new_ones:",
            "    for o in []:"),
        "silent_patterns": [r"没被任何 mod 声明引用"],
    },
    {
        "num": 8, "expect": "silent",
        "desc": "删掉 .github/workflows/ci-docker-build.yaml（矩阵文件不见了）",
        "mutate": lambda sb: sb.remove(CI_WORKFLOW),
        "silent_patterns": [r"会产出二进制，但不在 ci-docker-build 的 matrix 里"],
    },
    {
        "num": 9, "expect": "guard",
        "desc": "把规则 9 的 pub fn 定义正则改成永不匹配",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            'r"(?:async\\s+)?fn\\s+([A-Za-z_][A-Za-z0-9_]*)")',
            'r"(?:async\\s+)?fn_never\\s+([A-Za-z_][A-Za-z0-9_]*)")'),
        "guard_patterns": [r"规则 9 失效：只收集到 \d+ 个 pub fn"],
    },
    {
        "num": 10, "expect": "guard",
        "desc": "把规则 10 的两处 /healthz 注册正则改成永不匹配",
        "mutate": lambda sb: (
            sb.sub(LINT_REL,
                   "re.compile(r'\\.route\\(\\s*\"/healthz\"')",
                   "re.compile(r'\\.route\\(\\s*\"/healthz_never\"')"),
            sb.sub(LINT_REL,
                   "re.compile(r'#\\s*\\[\\s*get\\(\\s*\"/healthz\"\\s*\\)\\s*\\]')",
                   "re.compile(r'#\\s*\\[\\s*get\\(\\s*\"/healthz_never\"\\s*\\)\\s*\\]')")),
        "guard_patterns": [r"规则 10 失效：crates/\*/src/ 下只收集到 \d+ 处 /healthz 注册"],
    },
    {
        "num": 11, "expect": "guard",
        "desc": "把规则 11 的测试函数正则改成永不匹配",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            "_TEST_FN_RE = re.compile(r\"^\\s*(?:pub(?:\\([^)]*\\))?\\s+)?"
            "(?:async\\s+)?fn\\s+([A-Za-z0-9_]+)\")",
            "_TEST_FN_RE = re.compile(r\"^\\s*(?:pub(?:\\([^)]*\\))?\\s+)?"
            "(?:async\\s+)?fn_never\\s+([A-Za-z0-9_]+)\")"),
        "guard_patterns": [r"规则 11 失效：只找到 \d+ 个断言 /healthz 的测试"],
    },
    {
        "num": 12, "expect": "guard",
        "desc": "把规则 12 的三个形状抽取锚点全部改成永不匹配",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            "    r'serde_json::json!\\s*\\(\\s*\\{',\n"
            "    r'json!\\s*\\(\\s*\\{',\n"
            "    r'(?P<t>[A-Z][A-Za-z0-9_]*)\\s*\\{',",
            "    r'serde_json::json_never!\\s*\\(\\s*\\{',\n"
            "    r'json_never!\\s*\\(\\s*\\{',\n"
            "    r'(?P<t>ZZZNEVER[A-Za-z0-9_]*)\\s*\\{',"),
        "guard_patterns": [r"规则 12 失效：只从 \d+ 处 /healthz 抽到形状"],
    },
    {
        "num": 13, "expect": "guard",
        "desc": "把规则 13 的清单根路径指向不存在的目录（一条探针都收不到）",
        "mutate": lambda sb: (
            sb.sub(LINT_REL,
                   '_HELM = os.path.join(ROOT, "deploy", "helm")',
                   '_HELM = os.path.join(ROOT, "deploy", "helm_never")'),
            sb.sub(LINT_REL,
                   '_K3S = os.path.join(ROOT, "deploy", "k3s")',
                   '_K3S = os.path.join(ROOT, "deploy", "k3s_never")')),
        "guard_patterns": [r"规则 13 失效：只在部署清单里收集到 \d+ 条探针"],
    },
    {
        "num": 14, "expect": "guard",
        "desc": "把规则 14 的 doc 根路径指向不存在的目录",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            '_DOC = os.path.join(ROOT, "doc")',
            '_DOC = os.path.join(ROOT, "doc_never")'),
        "guard_patterns": [r"规则 14 失效：doc/ 下只读到 \d+ 个 \.md"],
    },
    {
        "num": 15, "expect": "guard",
        "desc": "把规则 15 的 crates 根路径指向一个不含任何 crate 的目录"
                "（用现存空目录，避免 lint 直接崩掉）",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            '_CRATES = os.path.join(ROOT, "crates")',
            '_CRATES = os.path.join(ROOT, "deploy")'),
        "guard_patterns": [r"规则 15 失效：crates/\*/src 下只读到 \d+ 个 \.rs"],
    },
    {
        "num": 16, "expect": "guard",
        "desc": "让规则 16 找不到任何一份边缘配置",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            "    _envoy_targets = _discover_envoy_configs()",
            "    _envoy_targets = []"),
        "guard_patterns": [r"规则 16 失效：全仓只发现 \d+ 份边缘配置"],
    },
    {
        "num": 17, "expect": "guard",
        "desc": "让规则 17 读不到任何有路由的 crate",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            "_owners = _crate_route_owners()",
            "_owners = {}"),
        "guard_patterns": [r"规则 17 失效：只从 crates/ 读到 \d+ 个有路由的 crate"],
    },
    {
        "num": 18, "expect": "guard",
        "desc": "把规则 18 的 k3s 根路径指向不存在的目录",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            'os.walk(os.path.join(ROOT, "deploy", "k3s"))',
            'os.walk(os.path.join(ROOT, "deploy", "k3s_never"))'),
        "guard_patterns": [r"规则 18 失效：只读到 \d+ 个 k8s Deployment"],
    },
    {
        "num": 19, "expect": "guard",
        "desc": "让规则 19 认不出任何自建镜像 service",
        "mutate": lambda sb: sb.sub(
            LINT_REL,
            "_our_images = _cargo_base_services(_compose_raw)",
            "_our_images = set()"),
        "guard_patterns": [r"规则 19 失效：只认出 \d+ 个使用 `<<: \*cargo-base` 的 service"],
    },
]


# ----------------------------------------------------------------------
# 评估
# ----------------------------------------------------------------------
def evaluate(case: dict, run: dict) -> dict:
    """判定一个用例。返回 {status, detail}。"""
    if not run.get("ran"):
        return {"status": "harness-error", "detail": run.get("reason", "未知原因")}
    text = "\n".join(run["errors"])
    missing = [p for p in case["must"] if not re.search(p, text)]
    leaked = [p for p in case["must_not"] if re.search(p, text)]
    if missing:
        return {"status": "fail",
                "detail": "报错里缺少期望特征：%s；实际报错=%s" %
                          (" | ".join(missing), _short_errors(run))}
    if leaked:
        return {"status": "fail",
                "detail": "报错里出现了不该出现的特征：%s" % " | ".join(leaked)}
    if case["clean"] and run["errors"]:
        return {"status": "fail",
                "detail": "正例仍报错：%s" % _short_errors(run)}
    if case["kind"] == "negative" and not run["errors"]:
        return {"status": "fail", "detail": "反例没有触发任何报错"}
    return {"status": "pass",
            "detail": "触发 %d 条报错" % len(run["errors"]) if run["errors"] else "零报错"}


def _short_errors(run: dict) -> str:
    errs = run.get("errors") or []
    if not errs:
        return "（无）"
    return " ;; ".join(e[:160] for e in errs[:3])


def tree_digest(root: str) -> str:
    """整棵树的 sha256（用于证明真实仓库未被改动）。"""
    h = hashlib.sha256()
    for dp, dn, fns in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in (".git", "target", ".worktrees"))
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace("\\", "/")
            h.update(rel.encode("utf-8"))
            try:
                with io.open(p, "rb") as fh:
                    h.update(hashlib.sha256(fh.read()).digest())
            except OSError:
                h.update(b"<unreadable>")
    return h.hexdigest()


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with io.open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head(repo: str) -> str:
    try:
        out = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"],
                                      stderr=subprocess.DEVNULL)
        return out.decode("utf-8").strip()
    except Exception:                                    # noqa: BLE001
        return "（取不到 git HEAD）"


# ----------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------
def run_rule(rule: dict, base_dir: str) -> dict:
    results = []
    for idx, case in enumerate(rule["cases"]):
        tag = "r%02d_%s_%d" % (rule["num"], case["kind"], idx)
        try:
            sb = Sandbox(base_dir, tag)
        except Exception as exc:                          # noqa: BLE001
            results.append({"case": case, "status": "harness-error",
                            "detail": "沙箱复制失败：%s" % exc})
            continue
        try:
            case["mutate"](sb)
        except HarnessError as exc:
            results.append({"case": case, "status": "harness-error",
                            "detail": "反例/正例构造失败：%s" % exc})
            continue
        except Exception as exc:                          # noqa: BLE001
            results.append({"case": case, "status": "harness-error",
                            "detail": "反例/正例构造异常：%s\n%s"
                                      % (exc, traceback.format_exc())})
            continue
        run = run_lint(sb)
        verdict = evaluate(case, run)
        results.append({
            "case": case, "status": verdict["status"], "detail": verdict["detail"],
            "errors": run.get("errors", []), "notes": run.get("notes", []),
            "exit_code": run.get("exit_code"),
        })
        shutil.rmtree(sb.root, ignore_errors=True)
    return {"rule": rule, "cases": results}


def run_coverage(cov: dict, base_dir: str) -> dict:
    tag = "cov%02d" % cov["num"]
    try:
        sb = Sandbox(base_dir, tag)
    except Exception as exc:                              # noqa: BLE001
        return {"cov": cov, "status": "harness-error", "detail": "沙箱复制失败：%s" % exc}
    try:
        cov["mutate"](sb)
    except Exception as exc:                              # noqa: BLE001
        return {"cov": cov, "status": "harness-error",
                "detail": "覆盖用例构造失败：%s" % exc}
    run = run_lint(sb)
    text = "\n".join(run.get("errors") or [])
    missing = [p for p in cov["must"] if not re.search(p, text)]
    if not run.get("ran"):
        status, detail = "harness-error", run.get("reason", "")
    elif cov.get("expect") == "miss":
        # 期望它报、实际没报 = 覆盖缺口（这本身是一条审计发现，不是脚本失败）
        if missing:
            status = "coverage_gap_confirmed"
            detail = ("该站点**不在本规则的扫描范围内**（破坏后门禁仍然全绿）"
                      "—— 覆盖缺口已证实")
        else:
            status = "covered"
            detail = "该站点在本规则的扫描范围内，破坏被抓到了"
    elif missing:
        status, detail = "fail", "两个站点没有同时出现在报错里，缺：%s" % " | ".join(missing)
    else:
        status, detail = "pass", "两个站点的名字都出现在报错里"
    shutil.rmtree(sb.root, ignore_errors=True)
    return {"cov": cov, "status": status, "detail": detail,
            "errors": run.get("errors", [])}


def run_sabotage(sab: dict, base_dir: str) -> dict:
    """在沙箱里把某条规则的扫描器打坏，看门禁会不会响。"""
    tag = "sab%02d" % sab["num"]
    try:
        sb = Sandbox(base_dir, tag)
    except Exception as exc:                              # noqa: BLE001
        return {"sab": sab, "status": "harness-error",
                "detail": "沙箱复制失败：%s" % exc}
    try:
        sab["mutate"](sb)
    except HarnessError as exc:
        shutil.rmtree(sb.root, ignore_errors=True)
        return {"sab": sab, "status": "harness-error",
                "detail": "破坏动作构造失败：%s" % exc}
    except Exception as exc:                              # noqa: BLE001
        shutil.rmtree(sb.root, ignore_errors=True)
        return {"sab": sab, "status": "harness-error",
                "detail": "破坏动作异常：%s" % exc}
    run = run_lint(sb)
    shutil.rmtree(sb.root, ignore_errors=True)
    if not run.get("ran"):
        return {"sab": sab, "status": "harness-error",
                "detail": run.get("reason", "")}
    text = "\n".join(run.get("errors") or [])
    if sab["expect"] == "guard":
        missing = [p for p in sab["guard_patterns"] if not re.search(p, text)]
        if missing:
            return {"sab": sab, "status": "guard_missing",
                    "detail": "扫描器被打坏后门禁**没有**报出失效：缺 %s（实际报错 %s）"
                              % (" | ".join(missing), _short_errors(run))}
        return {"sab": sab, "status": "guard_effective",
                "detail": "扫描器被打坏 → 门禁报出「规则 %d 失效」，不会假绿"
                          % sab["num"]}
    # expect == "silent"：破坏后门禁应当仍然全绿 —— 若成立即是一条审计发现
    leaked = [p for p in sab["silent_patterns"] if re.search(p, text)]
    green = run.get("exit_code") == 0 and not run.get("errors")
    if not green:
        return {"sab": sab, "status": "sabotage_failed",
                "detail": "破坏后门禁居然报错了（破坏动作可能没生效）：%s"
                          % _short_errors(run)}
    if leaked:
        return {"sab": sab, "status": "sabotage_failed",
                "detail": "破坏后仍报出了该规则的错误：%s" % " | ".join(leaked)}
    return {"sab": sab, "status": "fake_green_confirmed",
            "detail": "扫描器被打坏 → 门禁**仍然全绿**（该规则没有扫描器有效性断言）"}


def build_report(results, coverage_results, meta, sabotage_results=None) -> dict:
    rules = []
    for r in results:
        rule = r["rule"]
        cases = []
        for c in r["cases"]:
            cases.append({
                "kind": c["case"]["kind"],
                "desc": c["case"]["desc"],
                "status": c["status"],
                "detail": c["detail"],
                "errors": c.get("errors", [])[:4],
            })
        # 反例/正例的区分：约定 —— 第一个用例是反例（必须报错），
        # 第二个是用例（必须不报错）。脚本里用 clean 标记区分。
        neg_ok = r["cases"][0]["status"] == "pass" if r["cases"] else False
        pos_ok = r["cases"][1]["status"] == "pass" if len(r["cases"]) > 1 else False
        if neg_ok and pos_ok:
            verdict = STATUS_PASS
        elif neg_ok:
            verdict = STATUS_PARTIAL
        else:
            verdict = STATUS_FAIL
        rules.append({
            "num": rule["num"], "name": rule["name"], "scope": rule["scope"],
            "verdict": verdict, "cases": cases,
        })
    cov = [{"num": c["cov"]["num"], "desc": c["cov"]["desc"],
            "expect": c["cov"].get("expect", "both"),
            "status": c["status"], "detail": c["detail"]} for c in coverage_results]
    sab = []
    for s in (sabotage_results or []):
        sab.append({"num": s["sab"]["num"], "expect": s["sab"]["expect"],
                    "desc": s["sab"]["desc"], "status": s["status"],
                    "detail": s["detail"]})
    return {"meta": meta, "rules": rules, "coverage": cov, "sabotage": sab}


def print_human(report: dict) -> None:
    meta = report["meta"]
    print("=" * 78)
    print("lint-compose.py 规则自证审计")
    print("=" * 78)
    print("审计对象 : %s" % meta["lint_path"])
    print("commit   : %s" % meta["commit"])
    print("sha256   : %s" % meta["lint_sha256"])
    print("审计时间 : %s" % meta["time"])
    print("审计者   : Mavis 接手 agent")
    print("-" * 78)
    print("%-4s %-6s %-46s %s" % ("规则", "结论", "反例/正例", "备注"))
    for r in report["rules"]:
        neg = r["cases"][0] if r["cases"] else None
        pos = r["cases"][1] if len(r["cases"]) > 1 else None
        print("规则 %-2d %-6s %-46s %s" % (
            r["num"], r["verdict"],
            (neg["desc"][:44] if neg else "-"),
            (neg["detail"][:80] if neg else "")))
        if pos:
            print("      %-6s %-46s %s" % ("", pos["desc"][:44], pos["detail"][:80]))
    print("-" * 78)
    print("覆盖验证（多站点型规则：同时破坏两个站点，断言两个名字都出现在报错里）")
    for c in report["coverage"]:
        print("规则 %-2d %-6s %s" % (c["num"], c["status"], c["desc"]))
        print("      %s" % c["detail"][:100])
    print("-" * 78)
    print("扫描器失效注入（把规则的扫描器打坏，看门禁会不会响）")
    for s in report.get("sabotage", []):
        print("规则 %-2d %-22s %s" % (s["num"], s["status"], s["desc"]))
        print("      %s" % s["detail"][:110])
    print("-" * 78)
    tally = {}
    for r in report["rules"]:
        tally[r["verdict"]] = tally.get(r["verdict"], 0) + 1
    print("汇总: " + " / ".join("%s %d 条" % (k, v) for k, v in sorted(tally.items())))


def print_markdown(report: dict) -> None:
    print("| 规则号 | 规则名 | 规则扫的路径范围 | 反例构造方式 | 正例构造方式 | "
          "实际结果 | 建议 |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for r in report["rules"]:
        neg = r["cases"][0] if r["cases"] else {"desc": "-", "detail": ""}
        pos = r["cases"][1] if len(r["cases"]) > 1 else {"desc": "-", "detail": ""}
        print("| %d | %s | %s | %s | %s | %s | %s |" % (
            r["num"], r["name"], r["scope"], neg["desc"], pos["desc"],
            r["verdict"], _suggest(r)))
    print()
    print("| 规则号 | 覆盖验证构造方式 | 实际结果 | 结论 |")
    print("| --- | --- | --- | --- |")
    for c in report["coverage"]:
        print("| %d | %s | %s | %s |" % (c["num"], c["desc"], c["status"], c["detail"]))
    print()
    print("| 规则号 | 扫描器失效注入方式 | 期望 | 实际结果 | 结论 |")
    print("| --- | --- | --- | --- | --- |")
    for s in report.get("sabotage", []):
        expect = "门禁报出「规则 %d 失效」" % s["num"] if s["expect"] == "guard" \
            else "门禁仍然全绿（假绿）"
        print("| %d | %s | %s | %s | %s |" % (s["num"], s["desc"], expect,
                                             s["status"], s["detail"]))


def _suggest(r: dict) -> str:
    if r["verdict"] == STATUS_PASS:
        return "无需改动；该规则已证明有牙齿"
    if r["verdict"] == STATUS_PARTIAL:
        return "反例成立但正例构造未通过，需复查该规则的判据"
    return "该规则当前无法自证，需补构造或修规则"


# ----------------------------------------------------------------------
# --selftest：脚本自身的自检
# ----------------------------------------------------------------------
def selftest(base_dir: str) -> int:
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, ok, detail))

    lint_path = os.path.join(ROOT, LINT_REL.replace("/", os.sep))
    check("lint-compose.py 存在", os.path.isfile(lint_path), lint_path)
    if not os.path.isfile(lint_path):
        _print_checks(checks)
        return 1

    # 1) 真实仓库的指纹（改动前）
    before = tree_digest(ROOT)

    # 2) 沙箱里跑未改动的 lint —— 必须是干净的
    try:
        sb = Sandbox(base_dir, "selftest_pristine")
    except Exception as exc:                              # noqa: BLE001
        check("沙箱复制", False, str(exc))
        _print_checks(checks)
        return 1
    check("沙箱复制", True, sb.root)
    run = run_lint(sb)
    check("沙箱里未改动的 lint 零报错", run.get("ran") and not run.get("errors"),
          "exit=%s errors=%s" % (run.get("exit_code"), _short_errors(run)))

    # 3) 沙箱里注入一个已知违规 —— 必须被抓到，且报错带该规则自己的特征
    try:
        sb.sub(COMPOSE, '"127.0.0.1:8082:8080"', '"127.0.0.1:8081:8080"')
    except HarnessError as exc:
        check("注入锚点", False, str(exc))
        shutil.rmtree(sb.root, ignore_errors=True)
        _print_checks(checks)
        return 1
    run2 = run_lint(sb)
    text = "\n".join(run2.get("errors") or [])
    check("注入的端口重复被抓到（规则 2 特征）",
          bool(re.search(r"宿主端口 8081 被多个 service 声明", text)),
          _short_errors(run2))
    check("注入后 lint 以非 0 退出", run2.get("exit_code") not in (0, None),
          "exit=%s" % run2.get("exit_code"))
    shutil.rmtree(sb.root, ignore_errors=True)

    # 4) 真实仓库未被改动
    after = tree_digest(ROOT)
    check("真实仓库未被改动", before == after, "digest 前=%s 后=%s" % (before[:16], after[:16]))

    # 5) PyYAML 可用性
    try:
        import yaml  # noqa: F401
        check("PyYAML 可用", True, "")
    except ImportError as exc:
        check("PyYAML 可用", False, "缺 PyYAML（%s）：全部规则将标为无法自证" % exc)

    # 6) 规则清单漂移守卫：既要"当前一致"，也要"自己坏掉时能喊"
    cov = check_rule_coverage()
    check("规则清单漂移守卫：当前清单一致",
          cov["ok"],
          "discovered=%s audited=%s unaudited=%s stale=%s"
          % (cov["discovered"], cov["audited"], cov["unaudited"], cov["stale"]))
    fake = os.path.join(base_dir, "lint-compose-with-rule99.py")
    try:
        with io.open(lint_path, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
        src += ("\n# 规则 99: selftest 注入的假规则（只为验证漂移守卫有牙齿）\n"
                'print("  OK    规则 99  selftest 假规则")\n')
        with io.open(fake, "w", encoding="utf-8", newline="") as fh:
            fh.write(src)
        cov2 = check_rule_coverage(fake)
        check("规则清单漂移守卫：能抓到新增规则",
              99 in cov2["unaudited"],
              "unaudited=%s" % cov2["unaudited"])
    except OSError as exc:
        check("规则清单漂移守卫：能抓到新增规则", False, str(exc))

    _print_checks(checks)
    return 0 if all(ok for _, ok, _ in checks) else 1


def _print_checks(checks) -> None:
    print("=" * 78)
    print("lint-selfcheck.py 自检")
    print("=" * 78)
    for name, ok, detail in checks:
        print("  [%s] %s%s" % ("OK" if ok else "!!", name,
                               ("  —— " + detail) if detail else ""))
    failed = [n for n, ok, _ in checks if not ok]
    print("-" * 78)
    print("==> %s" % ("自检全部通过" if not failed else "自检失败：%s" % "、".join(failed)))


# ----------------------------------------------------------------------
# main
# ----------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="lint-compose.py 的规则自证审计器 (WBS T-18)")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--markdown", action="store_true", help="输出报告用表格片段")
    ap.add_argument("--rule", type=int, default=None, help="只跑某条规则")
    ap.add_argument("--selftest", action="store_true", help="只跑脚本自身的自检")
    ap.add_argument("--strict", action="store_true",
                    help="覆盖缺口也算失败（非零退出）")
    ap.add_argument("--allow-undiscovered", action="store_true",
                    help="lint-compose.py 新增规则且本脚本还没有用例时，"
                         "只提醒不失败（默认：判失败，因为那是一条没人自证过的规则）")
    ap.add_argument("--keep-sandbox", action="store_true", help="保留沙箱（调试用）")
    args = ap.parse_args(argv)

    if args.selftest:
        with tempfile.TemporaryDirectory(prefix="cats-selfcheck-") as td:
            return selftest(td)

    # 规则清单漂移守卫：必须在跑用例**之前**查 —— 清单烂了，跑得再绿也没意义。
    rule_cov = check_rule_coverage()
    print("== 规则清单漂移守卫 ==")
    if not rule_cov["readable"]:
        print("  [!!] 读不到 %s —— 无法自证（审计对象不存在）" % LINT_REL)
    else:
        print("  lint-compose.py 声明的规则 : %s"
              % ", ".join(str(n) for n in rule_cov["discovered"]))
        print("  本次审计覆盖的规则         : %s"
              % ", ".join(str(n) for n in rule_cov["audited"]))
        if rule_cov["unaudited"]:
            print("  [!!] 声明了但**没有故障注入用例**的规则: %s"
                  % ", ".join(str(n) for n in rule_cov["unaudited"]))
            print("       这几条规则当前**无法自证** —— 请为它们补反例 + 正例，")
            print("       或在 lint-compose.py 里给它们编号之外的处理说明。")
        if rule_cov["stale"]:
            print("  [!!] 本脚本有用例、但 lint-compose.py 里已没有的规则: %s"
                  % ", ".join(str(n) for n in rule_cov["stale"]))
            print("       用例表已腐烂（规则被删除或改号），请同步。")
        for rn in rule_cov["renamed"]:
            print("  [--] 规则 %d 的名字与 lint-compose.py 对不上：审计表写的是「%s」，"
                  "那边写的是「%s」" % (rn["num"], rn["audited_name"], rn["live_name"]))
        if rule_cov["ok"]:
            print("  [OK] 清单一致：被审计对象声明的 %d 条规则全部有故障注入用例"
                  % len(rule_cov["in_scope"]))
    print("")

    rules = RULES if args.rule is None else [r for r in RULES if r["num"] == args.rule]
    if not rules:
        print("没有编号为 %s 的规则" % args.rule, file=sys.stderr)
        return 2

    meta = {
        "lint_path": LINT_REL,
        "commit": git_head(ROOT),
        "lint_sha256": file_sha256(os.path.join(ROOT, LINT_REL.replace("/", os.sep))),
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "auditor": "Mavis 接手 agent",
        "method": "故障注入（反例必须报错 + 正例必须不报错）+ 多站点覆盖验证；"
                  "每个用例在独立的仓库副本沙箱里跑，真实仓库只读",
    }

    results, coverage_results, sabotage_results = [], [], []
    base_dir = tempfile.mkdtemp(prefix="cats-selfcheck-")
    try:
        for rule in rules:
            sys.stderr.write("规则 %d ... " % rule["num"])
            sys.stderr.flush()
            r = run_rule(rule, base_dir)
            results.append(r)
            bad = [c for c in r["cases"] if c["status"] != "pass"]
            sys.stderr.write("%s\n" % ("OK" if not bad else
                                       "%d 个用例未通过" % len(bad)))
        if args.rule is None:
            for cov in COVERAGE:
                sys.stderr.write("覆盖 %d ... " % cov["num"])
                sys.stderr.flush()
                c = run_coverage(cov, base_dir)
                coverage_results.append(c)
                sys.stderr.write("%s\n" % c["status"])
            for sab in SABOTAGE:
                sys.stderr.write("失效注入 %d ... " % sab["num"])
                sys.stderr.flush()
                s = run_sabotage(sab, base_dir)
                sabotage_results.append(s)
                sys.stderr.write("%s\n" % s["status"])
    finally:
        if not args.keep_sandbox:
            shutil.rmtree(base_dir, ignore_errors=True)
        else:
            print("沙箱保留在: %s" % base_dir, file=sys.stderr)

    report = build_report(results, coverage_results, meta, sabotage_results)
    report["rule_coverage"] = rule_cov

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if args.markdown:
        print_markdown(report)
        return 0
    print_human(report)
    failed = [r for r in report["rules"] if r["verdict"] != STATUS_PASS]
    failed_cov = [c for c in report["coverage"]
                  if c["status"] in ("fail", "harness-error")]
    failed_sab = [s for s in report.get("sabotage", [])
                  if s["status"] in ("harness-error", "guard_missing", "sabotage_failed")]
    gaps = [c for c in report["coverage"] if c["status"] == "coverage_gap_confirmed"]
    if gaps and args.strict:
        failed_cov = failed_cov + gaps
    if gaps and not args.strict:
        print("注意: 覆盖缺口 %d 处（规则 %s 扫不到该站点）。"
              "加 --strict 可让它们也变成非零退出。"
              % (len(gaps), "、".join(str(c["num"]) for c in gaps)))
    # 清单漂移：被审计对象新增/删除规则而本脚本的用例表没跟上 ⇒ 审计覆盖不全。
    # 默认判失败 —— 漏审一条规则与 §4.1r 的"只检查了 17/18 个"是同一个形状。
    drift = bool(rule_cov["unaudited"] or rule_cov["stale"]
                 or not rule_cov["readable"])
    if drift and not args.allow_undiscovered:
        if not rule_cov["readable"]:
            print("失败: 读不到被审计对象 %s —— 无法自证。" % LINT_REL)
        else:
            drift_items = ["规则 %d 未被审计" % n for n in rule_cov["unaudited"]]
            drift_items += ["规则 %d 已不存在" % n for n in rule_cov["stale"]]
            print("失败: 规则清单漂移 —— %s。"
                  "这些规则当前无法自证（没有故障注入用例）。"
                  % "、".join(drift_items))
        print("      请补用例后重跑；确实要临时放行请加 --allow-undiscovered。")
        return 1
    if drift:
        print("注意: 规则清单漂移，但已用 --allow-undiscovered 放行。")
    return 1 if (failed or failed_cov or failed_sab) else 0


if __name__ == "__main__":
    sys.exit(main())
