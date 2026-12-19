#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lint-error-codes.py — 错误码双向门禁 (WBS Sprint 3 / T-11)

为什么需要它
------------
`api/openapi/cats-openapi-v1.0.1.yaml` 的 `components.schemas.ErrorCode` 枚举
是错误码的对外契约 (snake_case), `doc/05-其他/管理/CATs_错误码表_v1.0.1.md`
§6.3 明文写着「不允许新增未在本表定义的错误枚举」。但契约文件不会自己拦人:
服务里写一个新的 `error: "xxx"`, openapi 不会报错, 按枚举生成的客户端解析器
会落空, 而没有任何东西会提醒这件事。

**扫描器太窄 = 门禁形同虚设**: 只认 `CatsError::X` / `ErrorCode::x` 两种构造,
扫出 **0** 个 —— 那不是"没有漂移", 是扫描器只认了 Rust 类型路径, 而真实代码
写的是 `ErrorBody { error: "..." }` 字符串字面量。**「扫出 0」不等于「不存在」**,
这是本脚本存在的主要理由, 也是本脚本刻意**宁多勿漏**的原因。

例外表规则 (deploy/error-code-exceptions.yaml)
----------------------------------------------
1. 例外表是**双向**的:
   - 正向: 服务实际发出的码 ⊆ (openapi ErrorCode 枚举 ∪ 例外表)。
     差集非空 → FAIL, 并逐条打印 码 + 文件:行 + 所在服务。
   - 反向: 例外表里的每个码都必须在源码里**找得到**。表里出现已不再存在的码
     → FAIL (例外不能腐烂; 与 `HEALTHZ_SKIP` 的处理方式同族)。
2. 每条例外**必须** 5 个字段齐全, 缺一即 FAIL:
   - `code`     : 例外错误码 (与扫描到的字面量逐字一致, **大小写敏感**)
   - `service`  : 发出该码的服务 (crate 名; 多个服务发同一个码时逗号分隔)
   - `reason`   : 只能取以下 5 个值之一
                 · 对外                              —— 会进客户端可见的错误信封
                 · 未对外                            —— 只在共享库里定义, 服务不直接发
                 · mock                              —— 只在 cats-mock 预制响应里出现
                 · 定义在 common 但未被 handler 使用
                 · 待拍板                            —— 对外性未判定, 需一次真实请求确认
   - `evidence` : 可核的 `文件:行` (仓内相对路径)
   - `since`    : 登记日期 (YYYY-MM-DD)
3. 想要新增一个错误码, 正确做法只有两个: 先把码加进 openapi 枚举 / 错误码表,
   或者在本表登记一条例外。两者都不做 → CI FAIL。
4. **三方集合一致性 (T-25, Sprint 4)**: `proto/cats/v1/common.proto` 的
   `enum ErrorCode` 必须与 openapi 枚举逐值一致 (UPPER_SNAKE → snake_case,
   `*_UNSPECIFIED` 零值占位除外)。Rust ↔ openapi 由规则 1 正向检查覆盖
   (枚举变体是扫描形态 A, 差异须登记例外表); proto ↔ openapi 由本规则覆盖。

扫描范围与形态 (宁多勿漏)
------------------------
扫 `crates/*/src/**/*.rs` (**排除 `tests/`**), 覆盖 4 类形态:
  A. Rust `ErrorCode` 枚举变体 → 解析 serde rename / rename_all 得到线上码值
  B. 错误码**字段**上的字符串字面量 (`error: "..."` / `"error": "..."` /
     `error_body("...")` / `ErrorBody::new("...")`)
  C. **码值映射函数**里的字面量 (`fn code()` / `fn as_str()` 等 match 分支)
  D. 裸字符串常量里形如 snake_case 且语义像错误码的串

有意**不**算错误码的东西 (写清楚是为了不让下一个人以为漏了):
  - `detail.reason` / `json!({"reason": "..."})` 的值 —— 按 openapi ErrorBody
    schema, 只有 `error` 字段是码字段, `detail` 是自由负载
  - **audit 事件名** (`event_type`) —— 审计事件类型是另一套命名空间。
    e.g. auth-service `build_audit(state, uid, "login_failed", ...)`: 第三个
    实参是审计事件名, 真正回给客户端的码是 `unauthorized()` 里那个
  - SQL 里的状态字面量 (如 tasks.status = 'qa_blocked') —— 那是任务状态
  - `#[error("...")]` 这类 thiserror 的人类可读消息

用法
----
    python deploy/scripts/lint-error-codes.py
    python deploy/scripts/lint-error-codes.py --selftest
    python deploy/scripts/lint-error-codes.py --report     # 打印全量清单(建表用)
    # 可选位置参数: [repo_root] [openapi_yaml] [exceptions_yaml]

退出码: 0 = 通过; 1 = FAIL (有枚举外漂移 / 例外表有过期项 / 例外表字段不合规);
        2 = 用法或环境错误
"""

import glob
import io
import os
import re
import sys
import tempfile

# Windows 控制台默认 codepage (cp936 / cp437) 会把中文输出糊成乱码, CI 日志
# 同样不可控。显式把 stdout/stderr 钉成 UTF-8, 保证输出字节确定。
for _stream in ("stdout", "stderr"):
    try:
        getattr(sys, _stream).reconfigure(encoding="utf-8", errors="replace")
    except Exception:                               # pragma: no cover
        pass

try:
    import yaml
    HAVE_PYYAML = True
except Exception:                                   # pragma: no cover
    yaml = None
    HAVE_PYYAML = False


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

#: 允许出现在例外表 reason 字段里的取值 (与文档 §"例外表规则" 一一对应)
ALLOWED_REASONS = (
    "对外",
    "未对外",
    "mock",
    "定义在 common 但未被 handler 使用",
    "待拍板",
)

#: 例外表必填字段
REQUIRED_FIELDS = ("code", "service", "reason", "evidence", "since")

#: 形如错误码的裸串 (小写 snake_case, 至少两段)
CODE_SHAPE_RE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$")

#: 裸串的"语义像错误码"判据 —— 必须以这些语义后缀之一结尾
ERROR_SUFFIXES = (
    "_not_found", "_not_permitted", "_not_allowed", "_not_mapped",
    "_invalid", "_unauthorized", "_forbidden", "_denied", "_missing",
    "_expired", "_revoked", "_inactive", "_conflict", "_exceeded",
    "_limited", "_too_large", "_unavailable", "_timeout", "_failed",
    "_error", "_blocked", "_unsupported", "_required", "_mismatch",
    "_duplicate", "_malformed", "_rejected", "_unmapped", "_refused",
    "_over_limit",
)

#: 码值映射函数名 —— 这些函数里的字符串字面量就是线上码值
MAPPER_FN_RE = re.compile(
    r"\bfn\s+(code|as_str|error_code|to_code|code_str|as_error_code)\b")

#: Rust 枚举声明
ENUM_RE = re.compile(r"\benum\s+ErrorCode\b[^{;]*\{")
IMPL_RE = re.compile(r"\bimpl\s+ErrorCode\b[^{;]*\{")
CFG_TEST_RE = re.compile(r"#\[cfg\(test\)\]")
MOD_RE = re.compile(r"\bmod\s+\w+\s*\{")

#: serde rename / rename_all
SERDE_RENAME_RE = re.compile(r'#\[serde\(\s*rename\s*=\s*"([^"]+)"\s*\)\]')
SERDE_RENAME_ALL_RE = re.compile(
    r'#\[serde\(\s*rename_all\s*=\s*"([^"]+)"\s*\)\]')
VARIANT_LINE_RE = re.compile(r"^\s*([A-Z][A-Za-z0-9]*)\s*,\s*$", re.M)

#: `ErrorCode::X` 构造点
CODE_USE_RE = re.compile(r"\bErrorCode\s*::\s*([A-Z][A-Za-z0-9]*)\b")

#: 错误码字段上下文 (字段名 / 构造函数第一个实参)
FIELD_CONTEXT_RES = (
    re.compile(r"\berror\s*:\s*$"),
    re.compile(r"[\"']error[\"']\s*:\s*$"),
    re.compile(r"\berror_body\s*\(\s*$"),
    re.compile(r"\bErrorBody\s*::\s*\w+\s*\(\s*$"),
    re.compile(r"\berr_with_msg\s*\(\s*$"),
    re.compile(r"\berr_with_code\s*\(\s*$"),
)

#: detail.reason —— 明确**不是**码字段
REASON_FIELD_RE = re.compile(r"[\"']?reason[\"']?\s*:\s*$")

#: audit 事件名 (event_type) —— 审计事件类型是**另一套命名空间**, 不是错误码。
#: e.g. auth-service 的 build_audit(state, uid, "login_failed", ...) 第三个实参
#: 是 event_type, 真正回给客户端的码是 unauthorized() 里那个 invalid_credentials。
AUDIT_CALL_RES = re.compile(r"(?i)\w*audit[\w:]*\s*\(")
AUDIT_METHOD_RES = re.compile(
    r"(?i)\.\s*(?:of_type|event_type|with_type|with_event_type)\s*\(")
AUDIT_TAIL_RES = (
    re.compile(r"(?i)\.\s*event_type\s*,\s*$"),
    re.compile(r"(?i)\bevent_type\s*:\s*$"),
)

#: 上下文回看窗口 (字符)。audit 实参可能隔了好行, 窗口要够宽。
CONTEXT_WINDOW = 200

#: SQL 行 —— 其中的 snake_case 字面量是业务状态, 不是错误码
SQL_LINE_RE = re.compile(
    r"(?i)\b(select|insert\s+into|update|delete\s+from|where|values|set)\b")

#: 简单字符串字面量 (不含空格 —— 错误码本来就没有空格)
STRING_LIT_RE = re.compile(r'"([A-Za-z0-9_]+)"')

KIND_ENUM = "enum"        # Rust ErrorCode 枚举变体
KIND_FIELD = "field"      # 错误码字段上的字面量
KIND_MAPPER = "mapper"    # 码值映射函数里的字面量
KIND_CONST = "const"      # 裸字符串常量
KIND_USE = "use"          # ErrorCode::X 构造点

KIND_LABEL = {
    KIND_ENUM: "enum",
    KIND_FIELD: "field",
    KIND_MAPPER: "mapper",
    KIND_CONST: "const",
    KIND_USE: "use",
}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def to_snake(name):
    """CamelCase → snake_case (支持连续大写缩写)。"""
    s = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    return s.lower()


def derive_code_name(variant, rename_all):
    """按 serde rename_all 规则推导出线上码值。"""
    if rename_all == "SCREAMING_SNAKE_CASE":
        return to_snake(variant).upper()
    # 默认按 serde 的默认行为 (snake_case)
    return to_snake(variant)


def line_of(text, pos):
    """字符偏移 → 1 基行号。"""
    return text.count("\n", 0, pos) + 1


def line_text_at(text, pos):
    """字符偏移所在行的内容。"""
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    if end < 0:
        end = len(text)
    return text[start:end]


def match_brace(text, open_pos):
    """从 '{' 处做花括号配对, 返回闭合位置; 配不上返回 -1。"""
    depth = 0
    i = open_pos
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            # 跳过字符串 (含简单的 \" 转义)
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    break
                i += 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def service_of(rel_path):
    """crates/<crate>/src/... → crate 名 (即服务名)。"""
    parts = rel_path.replace("\\", "/").split("/")
    if "crates" in parts:
        idx = parts.index("crates")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return "<unknown>"


def in_call_args(prefix, call_re):
    """prefix 的末尾是否落在 call_re 某个调用的**实参列表内**。

    不能用 "call 之后没有 ')'" 这种写法判断 —— 实参里嵌套调用
    (state.get_ref()) 自带右括号, 会把判断带偏。这里做真正的括号配平:
    从调用的 '(' 开始数, 到 prefix 末尾还没配平 → 仍在调用内部。
    """
    for m in call_re.finditer(prefix):
        # 注释里的 "build_audit(" 不算数
        line_start = prefix.rfind("\n", 0, m.start()) + 1
        if "//" in prefix[line_start:m.start()]:
            continue
        depth = 0
        closed = False
        for i in range(m.end() - 1, len(prefix)):
            ch = prefix[i]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    closed = True
                    break
        if not closed:
            return True
    return False


def rel_to(root, path):
    return os.path.relpath(path, root).replace("\\", "/")


# ---------------------------------------------------------------------------
# openapi 枚举解析 (行级解析, 不依赖第三方包)
# ---------------------------------------------------------------------------

def parse_openapi_error_codes(path):
    """取 `components.schemas.ErrorCode.enum` 的全部值。

    刻意**不**走 yaml 库: 这段结构只有一个 key + 一个列表, 行级解析不依赖
    第三方包, 在没装 PyYAML 的机器上照样能跑 (CI 容器不保证装了)。
    """
    codes = []
    with io.open(path, encoding="utf-8") as f:
        lines = f.readlines()

    in_block = False
    in_enum = False
    enum_indent = 0
    for raw in lines:
        line = raw.rstrip("\n")
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if not in_block:
            # components.schemas 下的 schema 名 (4 空格缩进)
            if stripped == "ErrorCode:" and indent == 4:
                in_block = True
            continue
        if stripped == "enum:":
            in_enum = True
            enum_indent = indent
            continue
        if in_enum:
            if stripped.startswith("- "):
                val = stripped[2:].strip().strip('"').strip("'")
                if val:
                    codes.append(val)
                continue
            if indent <= enum_indent:
                in_enum = False
                in_block = False
    return codes


# ---------------------------------------------------------------------------
# 例外表读取 (PyYAML 优先, 没有就退化到极简行级解析)
# ---------------------------------------------------------------------------

# proto 枚举解析 (T-25: 三方集合一致性, proto ↔ openapi)
# ---------------------------------------------------------------------------

def parse_proto_error_codes(path):
    """取 `proto/cats/v1/common.proto` 的 `enum ErrorCode` 全部值, 归一 snake_case。

    proto 命名是 UPPER_SNAKE (INVALID_REQUEST), 线上码是 snake_case
    (invalid_request); `*_UNSPECIFIED` 是 proto3 零值占位, 不算业务码。
    """
    with io.open(path, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"\benum\s+ErrorCode\s*\{(.*?)\}", text, re.S)
    if not m:
        raise ValueError("proto 里找不到 enum ErrorCode: %s" % path)
    codes = []
    for name in re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*\d+\s*;",
                           m.group(1), re.M):
        if name.endswith("UNSPECIFIED"):
            continue
        codes.append(name.lower())
    return codes


def _scalar(text):
    """极简标量解析: 去引号 / 去行尾注释。"""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    idx = text.find(" #")
    if idx >= 0:
        text = text[:idx].strip()
    return text


def parse_exceptions_fallback(path):
    """没装 PyYAML 时的极简 YAML 读取 (只支持本仓例外表的形状)。

    形状: 顶层 `exceptions:` 列表, 每项 `- key: value` + 若干 `  key: value`。
    """
    items = []
    cur = None
    in_list = False
    with io.open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if not line.strip() or line.strip().startswith("#"):
                continue
            indent = len(line) - len(line.lstrip(" "))
            stripped = line.strip()
            if indent == 0:
                in_list = (stripped == "exceptions:")
                cur = None
                continue
            if not in_list:
                continue
            if stripped.startswith("- "):
                cur = {}
                items.append(cur)
                stripped = stripped[2:].strip()
            if cur is None or ":" not in stripped:
                continue
            key, _, value = stripped.partition(":")
            cur[key.strip()] = _scalar(value)
    return items


def load_exceptions(path):
    """读例外表 → list[dict] (字段值统一成 str)。"""
    if not os.path.isfile(path):
        raise IOError("例外表不存在: %s" % path)
    if HAVE_PYYAML:
        with io.open(path, encoding="utf-8") as f:
            doc = yaml.safe_load(f) or {}
        raw_items = doc.get("exceptions") or []
        items = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            items.append(
                dict((k, "" if v is None else str(v)) for k, v in item.items()))
        return items
    return parse_exceptions_fallback(path)


# ---------------------------------------------------------------------------
# 源码扫描
# ---------------------------------------------------------------------------

class Evidence(object):
    """一条"某个码在某处出现"的证据。"""

    __slots__ = ("code", "file", "line", "kind", "service")

    def __init__(self, code, file, line, kind, service):
        self.code = code
        self.file = file
        self.line = line
        self.kind = kind
        self.service = service

    def sort_key(self):
        return (self.file, self.line, self.kind)

    def __repr__(self):                              # pragma: no cover
        return "<Evidence %s %s:%d %s>" % (
            self.code, self.file, self.line, self.kind)


def scan_file(abs_path, root, variant_map):
    """扫一个 .rs 文件, 返回该文件里的 (code, kind, line) 列表。"""
    with io.open(abs_path, encoding="utf-8") as f:
        text = f.read()
    rel = rel_to(root, abs_path)
    svc = service_of(rel)
    out = []

    enum_blocks = []
    for m in ENUM_RE.finditer(text):
        brace = text.find("{", m.end() - 1)
        if brace < 0:
            continue
        end = match_brace(text, brace)
        if end < 0:
            continue
        enum_blocks.append((brace, end + 1, m))
        block = text[brace:end + 1]
        rename_all = None
        ra = SERDE_RENAME_ALL_RE.search(text[max(0, m.start() - 200):m.end()])
        if ra:
            rename_all = ra.group(1)
        explicit = {}
        for rm in SERDE_RENAME_RE.finditer(block):
            tail = block[rm.end():rm.end() + 200]
            vm = re.match(r"\s*([A-Z][A-Za-z0-9]*)\s*,", tail)
            if vm:
                explicit[vm.group(1)] = rm.group(1)
        for vm in VARIANT_LINE_RE.finditer(block):
            variant = vm.group(1)
            code = explicit.get(variant)
            if code is None:
                code = derive_code_name(variant, rename_all)
            if not code:
                continue
            out.append((code, KIND_ENUM, line_of(text, brace + vm.start())))

    # ---- 构造点 (ErrorCode::X) ---------------------------------------
    # 排除: 枚举声明块本身 / impl ErrorCode 的映射表 / #[cfg(test)] 模块 ——
    # 这三处提到变体不代表"真的会发出去"。
    excluded = [(s, e) for (s, e, _m) in enum_blocks]
    for m in IMPL_RE.finditer(text):
        brace = text.find("{", m.end() - 1)
        if brace < 0:
            continue
        end = match_brace(text, brace)
        if end < 0:
            continue
        excluded.append((brace, end + 1))
    for m in CFG_TEST_RE.finditer(text):
        mm = MOD_RE.search(text, m.end())
        if not mm:
            continue
        brace = text.find("{", mm.end() - 1)
        if brace < 0:
            continue
        end = match_brace(text, brace)
        if end < 0:
            continue
        excluded.append((brace, end + 1))
    for um in CODE_USE_RE.finditer(text):
        if any(s <= um.start() < e for (s, e) in excluded):
            continue
        variant = um.group(1)
        code = variant_map.get(variant)
        if not code:
            continue
        out.append((code, KIND_USE, line_of(text, um.start())))

    # ---- C. 码值映射函数里的字面量 ------------------------------------
    for fm in MAPPER_FN_RE.finditer(text):
        brace = text.find("{", fm.end())
        if brace < 0:
            continue
        end = match_brace(text, brace)
        if end < 0:
            continue
        span = text[brace:end + 1]
        for am in re.finditer(r"=>\s*\"([a-z0-9_]+)\"", span):
            code = am.group(1)
            if not CODE_SHAPE_RE.match(code):
                continue
            out.append((code, KIND_MAPPER,
                        line_of(text, brace + am.start())))

    # ---- B / D. 字符串字面量 ------------------------------------------
    for lm in STRING_LIT_RE.finditer(text):
        code = lm.group(1)
        if not CODE_SHAPE_RE.match(code):
            continue
        prefix = text[max(0, lm.start() - CONTEXT_WINDOW):lm.start()]
        # detail.reason 的值不是码字段 (openapi ErrorBody 只有 error 是码字段)
        if REASON_FIELD_RE.search(prefix):
            continue
        cur_line = line_text_at(text, lm.start())
        # SQL 里的 snake_case 是业务状态, 不是错误码
        if SQL_LINE_RE.search(cur_line):
            continue
        kind = None
        if any(rx.search(prefix) for rx in FIELD_CONTEXT_RES):
            kind = KIND_FIELD
        elif code.endswith(ERROR_SUFFIXES):
            # audit 事件名 (event_type) 不算错误码
            in_audit = (in_call_args(prefix, AUDIT_CALL_RES)
                        or in_call_args(prefix, AUDIT_METHOD_RES)
                        or any(rx.search(prefix) for rx in AUDIT_TAIL_RES))
            if not in_audit:
                kind = KIND_CONST
        if kind is None:
            continue
        out.append((code, kind, line_of(text, lm.start())))

    return [(code, kind, line, svc, rel) for (code, kind, line) in out]


def extract_variant_map(text):
    """文件里 `enum ErrorCode` 的 变体 → 线上码值 映射。"""
    for m in ENUM_RE.finditer(text):
        brace = text.find("{", m.end() - 1)
        if brace < 0:
            continue
        end = match_brace(text, brace)
        if end < 0:
            continue
        block = text[brace:end + 1]
        rename_all = None
        ra = SERDE_RENAME_ALL_RE.search(text[max(0, m.start() - 200):m.end()])
        if ra:
            rename_all = ra.group(1)
        explicit = {}
        for rm in SERDE_RENAME_RE.finditer(block):
            tail = block[rm.end():rm.end() + 200]
            vm = re.match(r"\s*([A-Z][A-Za-z0-9]*)\s*,", tail)
            if vm:
                explicit[vm.group(1)] = rm.group(1)
        mapping = {}
        for vm in VARIANT_LINE_RE.finditer(block):
            variant = vm.group(1)
            mapping[variant] = explicit.get(
                variant) or derive_code_name(variant, rename_all)
        if mapping:
            return mapping
    return {}


def scan_crates(root):
    """扫 crates/*/src/**/*.rs (排除 tests/), 返回 {code: [Evidence]}。"""
    pattern = os.path.join(root, "crates", "*", "src", "**", "*.rs")
    paths = []
    for abs_path in sorted(glob.glob(pattern, recursive=True)):
        rel = rel_to(root, abs_path)
        norm = "/" + rel.replace("\\", "/")
        if "/tests/" in norm or norm.endswith("/tests"):
            continue
        if "/target/" in norm:
            continue
        paths.append(abs_path)

    # 先把每个 crate 自己的 ErrorCode 枚举读出来 —— 同一个变体名在不同 crate
    # 里可能是不同的线上码值 (common 的 ValidationError = "validation_error",
    # cats-ai-gateway 的 = "VALIDATION_ERROR")。
    texts = {}
    crate_maps = {}
    for abs_path in paths:
        try:
            with io.open(abs_path, encoding="utf-8") as f:
                text = f.read()
        except (IOError, UnicodeDecodeError) as exc:
            print("WARN 跳过读不了的文件 %s: %s" % (rel_to(root, abs_path), exc))
            continue
        texts[abs_path] = text
        crate = service_of(rel_to(root, abs_path))
        if crate in crate_maps:
            continue
        vmap = extract_variant_map(text)
        if vmap:
            crate_maps[crate] = vmap
    # 没自己枚举的 crate 用 common 的 (全仓共享错误码体系的实际约定)
    default_map = crate_maps.get("common") or (
        list(crate_maps.values())[0] if crate_maps else {})

    found = {}
    for abs_path, text in texts.items():
        crate = service_of(rel_to(root, abs_path))
        variant_map = crate_maps.get(crate, default_map)
        for (code, kind, line, svc, rel) in scan_file(abs_path, root,
                                                     variant_map):
            found.setdefault(code, []).append(
                Evidence(code, rel, line, kind, svc))
    for code in found:
        found[code].sort(key=Evidence.sort_key)
    return found



# ---------------------------------------------------------------------------
# 门禁
# ---------------------------------------------------------------------------

def gate(root, openapi_path, exceptions_path):
    """跑一次门禁。返回 (passed, output_lines)。"""
    out = []
    failed = False

    try:
        openapi_codes = parse_openapi_error_codes(openapi_path)
    except IOError as exc:
        return False, ["FATAL openapi 读不了: %s" % exc]
    if not openapi_codes:
        return False, ["FATAL openapi ErrorCode 枚举解析出 0 个值: %s"
                      % openapi_path]
    openapi_set = set(openapi_codes)

    # ---- T-25: proto ↔ openapi 集合一致性 (三方对齐的第二方) ---------
    # Rust ↔ openapi 由下方「枚举外漂移」检查覆盖 (枚举变体是扫描形态 A);
    # 这里补 proto ↔ openapi: 两份对外契约必须逐值一致, 差一个都 FAIL。
    proto_path = os.path.join(root, "proto", "cats", "v1", "common.proto")
    try:
        proto_set = set(parse_proto_error_codes(proto_path))
    except (IOError, ValueError) as exc:
        return False, ["FATAL proto ErrorCode 读不了: %s" % exc]
    only_oa = sorted(openapi_set - proto_set)
    only_proto = sorted(proto_set - openapi_set)
    if only_oa or only_proto:
        failed = True
        out.append("FAIL proto ↔ openapi ErrorCode 集合不一致 "
                   "(对外契约必须逐值一致, T-25):")
        for code in only_oa:
            out.append("  %s  只在 openapi, proto 缺" % code)
        for code in only_proto:
            out.append("  %s  只在 proto, openapi 缺" % code)
    else:
        out.append("OK   proto ↔ openapi ErrorCode 集合一致 (%d 条)"
                   % len(openapi_set))

    try:
        exceptions = load_exceptions(exceptions_path)
    except (IOError, ValueError) as exc:
        return False, ["FATAL 例外表读不了: %s" % exc]

    # ---- 例外表自身合规 -------------------------------------------
    exception_codes = {}
    bad_rows = []
    for item in exceptions:
        missing = [f for f in REQUIRED_FIELDS if not item.get(f, "").strip()]
        if missing:
            bad_rows.append((item.get("code", "<无 code>"), missing))
            continue
        code = item["code"].strip()
        reason = item["reason"].strip()
        if reason not in ALLOWED_REASONS:
            bad_rows.append((code, ["reason 取值非法: %r" % reason]))
            continue
        exception_codes[code] = item

    if bad_rows:
        failed = True
        out.append("FAIL 例外表字段不合规 (%d 条):" % len(bad_rows))
        for code, why in bad_rows:
            out.append("  %s" % code)
            for w in why:
                out.append("      - 缺/错: %s" % w)

    # ---- 扫描源码 ---------------------------------------------------
    found = scan_crates(root)

    # ---- 正向: 枚举外漂移 -------------------------------------------
    drift = sorted(c for c in found
                   if c not in openapi_set and c not in exception_codes)
    if drift:
        failed = True
        out.append("FAIL 枚举外错误码 %d 个 (既不在 openapi ErrorCode 枚举, "
                   "也没登记在例外表):" % len(drift))
        for code in drift:
            out.append("")
            out.append("  %s" % code)
            for ev in found[code]:
                out.append("      %s:%d  [%s]  服务=%s"
                           % (ev.file, ev.line, KIND_LABEL[ev.kind],
                              ev.service))
    else:
        out.append("OK   枚举外错误码 0 个")

    # ---- 反向: 例外表过期项 -----------------------------------------
    stale = sorted(c for c in exception_codes if c not in found)
    if stale:
        failed = True
        out.append("FAIL 例外表过期项 %d 个 (表里登记了, 源码里已经找不到 —— "
                   "例外不能腐烂):" % len(stale))
        for code in stale:
            item = exception_codes[code]
            out.append("")
            out.append("  %s" % code)
            out.append("      登记于 %s (since %s, 服务 %s)"
                       % (item.get("evidence", "?"), item.get("since", "?"),
                          item.get("service", "?")))
            out.append("      源码里已找不到该码 —— 请删掉这条例外, 或把码补回"
                       "源码")
    else:
        out.append("OK   例外表过期项 0 个")

    out.append("")
    out.append("汇总: openapi 枚举 %d 条 | proto 枚举 %d 条 | 例外表 %d 条 | "
               "源码扫出 %d 个码"
               % (len(openapi_set), len(proto_set), len(exception_codes),
                  len(found)))
    return (not failed), out


# ---------------------------------------------------------------------------
# 自测
# ---------------------------------------------------------------------------

SELFTEST_CRATE = '''//! 自测用假 crate (不是真实现, 只测扫描器本身)
use crate::models::ErrorBody;

pub fn ok_handler() -> ErrorBody {
    ErrorBody {
        error: "legal_code".to_string(),
        message: "ok".to_string(),
        detail: None,
    }
}
'''

SELFTEST_CRATE_DRIFT = SELFTEST_CRATE + '''
pub fn drift_handler() -> ErrorBody {
    ErrorBody {
        error: "unregistered_code".to_string(),
        message: "drift".to_string(),
        detail: None,
    }
}
'''

SELFTEST_OPENAPI = """openapi: 3.0.3
components:
  schemas:
    ErrorCode:
      type: string
      enum:
        - legal_code
"""

SELFTEST_PROTO = """syntax = "proto3";
package cats.v1;
enum ErrorCode {
  ERROR_CODE_UNSPECIFIED = 0;
  LEGAL_CODE = 1;
}
"""

SELFTEST_PROTO_DRIFT = """syntax = "proto3";
package cats.v1;
enum ErrorCode {
  ERROR_CODE_UNSPECIFIED = 0;
  LEGAL_CODE = 1;
  PROTO_ONLY_CODE = 2;
}
"""

SELFTEST_EXCEPTIONS = """author: "selftest"
审批: ""
修订人: "selftest"
exceptions: []
"""

SELFTEST_EXCEPTIONS_STALE = """author: "selftest"
审批: ""
修订人: "selftest"
exceptions:
  - code: ghost_code
    service: demo-service
    reason: 对外
    evidence: "crates/demo-service/src/handlers.rs:1"
    since: "2026-10-25"
"""


def write_text(path, content):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)


def selftest():
    """造一棵假 crate 树, 断言 4 件事: 合法通过 / 未登记 FAIL / 过期例外 FAIL / proto 漂移 FAIL。"""
    results = []
    tmp = tempfile.mkdtemp(prefix="lint-error-codes-selftest-")
    try:
        crate = os.path.join(tmp, "crates", "demo-service", "src",
                             "handlers.rs")
        openapi = os.path.join(tmp, "api", "openapi", "fake.yaml")
        exc = os.path.join(tmp, "deploy", "error-code-exceptions.yaml")
        proto = os.path.join(tmp, "proto", "cats", "v1", "common.proto")

        write_text(crate, SELFTEST_CRATE)
        write_text(openapi, SELFTEST_OPENAPI)
        write_text(exc, SELFTEST_EXCEPTIONS)
        write_text(proto, SELFTEST_PROTO)

        # 断言 1: 只有合法码 → 通过
        ok, lines = gate(tmp, openapi, exc)
        results.append(("合法码放行", ok, lines))

        # 断言 2: 加一个未登记的码 → FAIL
        write_text(crate, SELFTEST_CRATE_DRIFT)
        ok2, lines2 = gate(tmp, openapi, exc)
        hit = any("unregistered_code" in ln for ln in lines2)
        results.append(("未登记码 FAIL", (not ok2) and hit, lines2))

        # 断言 3: 码改回合法, 例外表留一条过期项 → FAIL
        write_text(crate, SELFTEST_CRATE)
        write_text(exc, SELFTEST_EXCEPTIONS_STALE)
        ok3, lines3 = gate(tmp, openapi, exc)
        hit3 = any("ghost_code" in ln for ln in lines3)
        results.append(("过期例外 FAIL", (not ok3) and hit3, lines3))

        # 断言 4: proto 加一个 openapi 没有的码 → FAIL (T-25 集合一致性)
        write_text(proto, SELFTEST_PROTO_DRIFT)
        ok4, lines4 = gate(tmp, openapi, exc)
        hit4 = any("proto_only_code" in ln for ln in lines4)
        results.append(("proto 漂移 FAIL", (not ok4) and hit4, lines4))
        write_text(proto, SELFTEST_PROTO)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    print("=== 自测 (--selftest) ===")
    passed = True
    for name, ok, lines in results:
        print("  [%s] %s" % ("PASS" if ok else "FAIL", name))
        if not ok:
            passed = False
            for ln in lines:
                print("      %s" % ln)
    print("自测结果: %s" % ("全部通过" if passed else "有断言没过"))
    return passed


# ---------------------------------------------------------------------------
# 报告模式 (建例外表用)
# ---------------------------------------------------------------------------

def report(root, openapi_path):
    openapi_codes = set(parse_openapi_error_codes(openapi_path))
    found = scan_crates(root)
    drift = sorted(c for c in found if c not in openapi_codes)
    print("openapi 枚举 %d 条 | 源码扫出 %d 个码 | 枚举外 %d 个"
          % (len(openapi_codes), len(found), len(drift)))
    print("")
    for code in drift:
        services = sorted(set(ev.service for ev in found[code]))
        kinds = sorted(set(ev.kind for ev in found[code]))
        print("%s" % code)
        print("    服务: %s" % ", ".join(services))
        print("    形态: %s" % ", ".join(KIND_LABEL[k] for k in kinds))
        for ev in found[code]:
            print("    %s:%d  [%s]" % (ev.file, ev.line,
                                       KIND_LABEL[ev.kind]))
    return 0


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = [a for a in argv[1:] if a.startswith("--")]

    if "--selftest" in flags:
        return 0 if selftest() else 1
    if "--help" in flags or "-h" in flags:
        print(__doc__)
        return 0

    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    openapi_path = os.path.join(root, "api", "openapi",
                                "cats-openapi-v1.0.1.yaml")
    exc_path = os.path.join(root, "deploy", "error-code-exceptions.yaml")
    if len(args) >= 1:
        root = os.path.abspath(args[0])
        openapi_path = os.path.join(root, "api", "openapi",
                                    "cats-openapi-v1.0.1.yaml")
        exc_path = os.path.join(root, "deploy", "error-code-exceptions.yaml")
    if len(args) >= 2:
        openapi_path = os.path.abspath(args[1])
    if len(args) >= 3:
        exc_path = os.path.abspath(args[2])

    if "--report" in flags:
        return report(root, openapi_path)

    if not os.path.isdir(os.path.join(root, "crates")):
        print("FATAL 找不到 crates 目录 (repo_root=%s)" % root)
        return 2

    passed, lines = gate(root, openapi_path, exc_path)
    for ln in lines:
        print(ln)
    print("")
    print("错误码门禁: %s" % ("通过" if passed else "FAIL"))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
