#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lint-ignored-count.py — CATs `#[ignore]` 计数门禁（T-16 / TST.S3.T16）

为什么需要它
------------
`cargo test` 本地全绿，可能只是因为**真正能跑的用例被 `#[ignore]` 跳过了**。
`deploy/BACKEND_STATUS_v0.4.md` §4.1q 记过一次「本地全绿、只有 CI 红」的回归：
断言旧形状的用例全部带 `#[ignore]`，本地一条都不跑，"全绿"被当成了证据。
§4.1t 记过 43 → 59 的 ignored 计数在涨，没人管。

本脚本不跑 cargo、不连数据库，只做**静态扫描 + 与基线逐条比对**，
把「ignored 面在缩」这件事变成一条会 FAIL 的门禁。

判定规则（守门 #1 v15 docs 同步：规则写在本文件头部注释里）
--------------------------------------------------------------
本门禁以 **(仓库相对路径, 行号)** 作为一条 `#[ignore]` 的唯一身份，
与 `deploy/ignored-count-baseline.yaml` 逐条比对。**五类判定全部 FAIL**：

1. 新增 (ADDED) —— 基线里没有、现在有。覆盖在缩，必须**显式登记**。
2. 删除 (REMOVED) —— 基线里有、现在没了。基线过期，必须更新
   （防止有人靠删 ignore 绕过门禁）。
3. 挪位 (RELOCATED) —— 总数与 crate 分布不变、但具体 文件:行 变了。
   说明有人绕着门禁改。细分为：
     - 行号漂移 (drift)：同一个文件、同一条原因，只是行号平移
       （例如文件上方插了一行）。仍 FAIL，但可用 `--update-baseline` 重新登记。
     - 改写挪位 (rewritten)：文件或原因变了。更可疑，需人工说明。
4. 原因改写 (REASON_CHANGED) —— 同一 文件:行 的 ignore 原因文本被改写。
5. 未签豁免 (EXEMPT_UNSIGNED) —— 基线里 `exempt: true` 的豁免条目缺
   `signed_by`（**留空 = 未签字 → FAIL**）。目的：豁免必须有人签字，
   防止无声扩大豁免面。

另有基线自洽性检查（BASELINE_INVALID），同样 FAIL：
条目缺 file / line / reason、重复条目、`count` 与条目数不符、
crate 分组与文件路径里的 crate 不符。

豁免 (exempt) 语义
------------------
豁免条目 = 基线里显式标记为「例外」的 ignore 登记项。它**仍计入**该 crate 的
ignore 总数；`exempt: true` 只是把它标成「已签字的例外」。豁免必须有人签字：
`signed_by` 为空 → 门禁 FAIL。

计数口径
--------
只统计 **Rust 属性** `#[ignore]` / `#[ignore = "..."]`；
注释里提到 `#[ignore]` 的行（文档说明、变更说明）**不计入**门禁，
但会在报告里单独列出条数，避免两个口径的数对不上时无从追溯。

当前树实测：属性 50 处 + 注释提及 9 处 = naive grep（`#[ignore`）命中 59 行。
naive 口径比属性口径多 9 —— 那 9 行是注释，不是属性。

基线文件格式（deploy/ignored-count-baseline.yaml）
--------------------------------------------------
    crates:
      <crate 名>:
        count: <该 crate 登记条数>       # 与 entries 条数必须一致，否则 FAIL
        entries:
          - file: crates/<crate>/tests/x.rs   # 仓库相对路径
            line: 128                          # 行号
            reason: "<登记理由，人写的，必填非空>"
            attr_reason: "<源码里 #[ignore = \"...\"] 的字面量，可选>"
            exempt: true                       # 可选；豁免条目必须带 signed_by
            signed_by: "<签字人>"              # 豁免条目必填且非空

`reason` 是人写的登记理由；`attr_reason` 是源码里的字面量。两者不是一回事：
裸写 `#[ignore]` 的字面量是空串，而登记理由仍必须写。基线登记了 `attr_reason`
才会逐字比对它 —— 有人把源码里 ignore 的理由改写了，门禁会报「原因改写」。

用法
----
    python deploy/scripts/lint-ignored-count.py                # 判定（CI 用）
    python deploy/scripts/lint-ignored-count.py --selftest     # 自测
    python deploy/scripts/lint-ignored-count.py --print-baseline   # 打印当前清单
    python deploy/scripts/lint-ignored-count.py --update-baseline  # 重新登记基线

退出码：0 = PASS，1 = FAIL。

依赖：只用 Python 标准库。若环境里有 PyYAML 就用它读基线；没有就退回本文件
自带的极简 YAML 读取器（只支持本基线文件用到的子集），**不 pip install**。
"""

import argparse
import io
import os
import re
import sys
import tempfile

for _stream in ("stdout", "stderr"):
    try:
        getattr(sys, _stream).reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):  # pragma: no cover - 老解释器/特殊流
        pass

try:  # 可选：有就用，没有就走自带解析器
    import yaml as _pyyaml
except ImportError:  # pragma: no cover - 取决于运行环境
    _pyyaml = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_BASELINE = os.path.join(ROOT, "deploy", "ignored-count-baseline.yaml")

# 属性本体。reason 组只吃双引号字符串，裸写 #[ignore] 时 reason 为 None。
IGNORE_ATTR_RE = re.compile(
    r'#\[\s*ignore\s*(?:=\s*"(?P<reason>(?:\\.|[^"\\])*)")?\s*\]')
# 另一种写法：#[cfg_attr(..., ignore)] —— 同样是"这条用例不跑"，但语法不同。
CFG_ATTR_IGNORE_RE = re.compile(r'cfg_attr\s*\([^)]*\bignore\b')
# 注释里提到 #[ignore]（naive grep 会命中，本门禁不计入）。
NAIVE_MENTION_RE = re.compile(r'#\[\s*ignore')

SCAN_SUBDIRS = ("tests", "src")

DEFAULT_HEADER = (
    ("author", "agent/mavis (T-16)"),
    ("审批", ""),
    ("修订人", "agent/mavis (T-16)"),
    ("version", 1),
)

FINDING_KINDS = (
    "ADDED",
    "REMOVED",
    "RELOCATED",
    "REASON_CHANGED",
    "EXEMPT_UNSIGNED",
    "BASELINE_INVALID",
)

KIND_LABEL = {
    "ADDED": "新增 ignore",
    "REMOVED": "删除 ignore",
    "RELOCATED": "挪位 ignore",
    "REASON_CHANGED": "原因改写",
    "EXEMPT_UNSIGNED": "未签豁免",
    "BASELINE_INVALID": "基线不自洽",
}


# --------------------------------------------------------------------------
# 极简 YAML 读取器（无 PyYAML 时的回退）
# --------------------------------------------------------------------------

def _unescape_double(text):
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append({"n": "\n", "t": "\t", "r": "\r", "\\": "\\",
                        '"': '"', "/": "/"}.get(nxt, nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _parse_scalar(token):
    token = token.strip()
    if token == "":
        return None
    if len(token) >= 2 and token[0] == '"' and token[-1] == '"':
        return _unescape_double(token[1:-1])
    if len(token) >= 2 and token[0] == "'" and token[-1] == "'":
        return token[1:-1].replace("''", "'")
    low = token.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~"):
        return None
    try:
        return int(token)
    except ValueError:
        pass
    try:
        return float(token)
    except ValueError:
        pass
    return token


def mini_yaml_load(text):
    """只支持本基线文件用到的 YAML 子集：嵌套 map、map 列表、标量、# 注释。

    子集边界（超出即报错，不猜）：
      key: value
      key:
        sub: value
        list:
          - k: value
            k2: value
    """
    rows = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        stripped = raw.strip()
        if stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        rows.append((indent, stripped))

    state = {"pos": 0}

    def parse_block(indent):
        if state["pos"] >= len(rows):
            return None
        if rows[state["pos"]][1].startswith("- "):
            return parse_list(indent)
        return parse_map(indent)

    def parse_map(indent):
        result = {}
        while state["pos"] < len(rows):
            ind, content = rows[state["pos"]]
            if ind < indent:
                break
            if ind > indent:
                raise ValueError("mini_yaml: 意外缩进 -> %r" % content)
            if ":" not in content:
                raise ValueError("mini_yaml: 不是 key: value -> %r" % content)
            key, _, rest = content.partition(":")
            key = key.strip()
            rest = rest.strip()
            state["pos"] += 1
            if rest != "":
                result[key] = _parse_scalar(rest)
                continue
            if state["pos"] < len(rows) and rows[state["pos"]][0] > indent:
                result[key] = parse_block(rows[state["pos"]][0])
            elif (state["pos"] < len(rows)
                  and rows[state["pos"]][0] == indent
                  and rows[state["pos"]][1].startswith("- ")):
                result[key] = parse_list(indent)
            else:
                result[key] = None
        return result

    def parse_list(indent):
        items = []
        while state["pos"] < len(rows):
            ind, content = rows[state["pos"]]
            if ind < indent:
                break
            if ind > indent:
                raise ValueError("mini_yaml: 列表项缩进异常 -> %r" % content)
            if not content.startswith("- "):
                break
            rest = content[2:].strip()
            state["pos"] += 1
            if ":" in rest and not (len(rest) >= 2 and rest[0] in "\"'"):
                key, _, raw_val = rest.partition(":")
                item = {key.strip(): _parse_scalar(raw_val.strip())}
                while state["pos"] < len(rows) and rows[state["pos"]][0] > indent:
                    _, sub = rows[state["pos"]]
                    if ":" not in sub:
                        raise ValueError("mini_yaml: 列表项字段异常 -> %r" % sub)
                    sub_key, _, sub_val = sub.partition(":")
                    state["pos"] += 1
                    if sub_val.strip() != "":
                        item[sub_key.strip()] = _parse_scalar(sub_val)
                    elif (state["pos"] < len(rows)
                          and rows[state["pos"]][0] > indent + 2):
                        item[sub_key.strip()] = parse_block(rows[state["pos"]][0])
                    else:
                        item[sub_key.strip()] = None
                items.append(item)
            else:
                items.append(_parse_scalar(rest))
        return items

    if not rows:
        return {}
    return parse_block(rows[0][0])


def load_yaml_text(path):
    with io.open(path, encoding="utf-8") as handle:
        text = handle.read()
    if _pyyaml is not None:
        return _pyyaml.safe_load(text)
    return mini_yaml_load(text)


# --------------------------------------------------------------------------
# 扫描
# --------------------------------------------------------------------------

class IgnoreEntry(object):
    """一条 `#[ignore]` 登记项。"""

    __slots__ = ("path", "line", "reason", "crate")

    def __init__(self, path, line, reason, crate):
        self.path = path
        self.line = int(line)
        self.reason = reason
        self.crate = crate

    @property
    def key(self):
        return (self.path, self.line)

    def label(self):
        return "%s:%d" % (self.path, self.line)


def crate_of(path):
    """从仓库相对路径里取 crate 名：crates/<crate>/..."""
    parts = path.split("/")
    if len(parts) >= 3 and parts[0] == "crates":
        return parts[1]
    return ""


def strip_noncode(line, in_block):
    """把一行里的注释与字符串字面量挖掉，只留可执行代码片段。

    返回 (代码片段, 是否仍在块注释里)。
    """
    out = []
    i = 0
    n = len(line)
    while i < n:
        if in_block:
            end = line.find("*/", i)
            if end == -1:
                return "".join(out), True
            i = end + 2
            in_block = False
            continue
        ch = line[i]
        if ch == "/" and i + 1 < n and line[i + 1] == "/":
            break
        if ch == "/" and i + 1 < n and line[i + 1] == "*":
            in_block = True
            i += 2
            continue
        if ch == '"':
            # 字符串字面量：**逐字保留**（ignore 的原因就在字符串里，抹掉就抓不到了），
            # 但字符串里若提到 #[ignore 要抹掉，避免把字符串内容当成属性。
            end = i + 1
            while end < n:
                if line[end] == "\\":
                    end += 2
                    continue
                if line[end] == '"':
                    end += 1
                    break
                end += 1
            raw_string = line[i:end]
            if NAIVE_MENTION_RE.search(raw_string):
                out.append('""')
            else:
                out.append(raw_string)
            i = end
            continue
        if ch == "'":
            # 字符字面量 'x' / '\n' 才当成字面量；'a 这种生命周期照常放过。
            match = re.match(r"'(?:\\.|[^\\'])'", line[i:])
            if match:
                out.append("'c'")
                i += match.end()
                continue
            out.append(ch)
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), in_block


def scan_file(abs_path, rel_path):
    """返回 (属性条目列表, 注释提及列表, cfg_attr 提及列表)。"""
    entries = []
    mentions = []
    cfg_attrs = []
    in_block = False
    with io.open(abs_path, encoding="utf-8") as handle:
        for lineno, raw in enumerate(handle, 1):
            code, in_block = strip_noncode(raw, in_block)
            match = IGNORE_ATTR_RE.search(code)
            if match:
                reason = match.group("reason")
                entries.append(IgnoreEntry(
                    rel_path, lineno,
                    reason if reason is not None else "",
                    crate_of(rel_path)))
                continue
            if CFG_ATTR_IGNORE_RE.search(code):
                cfg_attrs.append((rel_path, lineno))
            if NAIVE_MENTION_RE.search(raw) and not NAIVE_MENTION_RE.search(code):
                mentions.append((rel_path, lineno))
    return entries, mentions, cfg_attrs


def scan_tree(root):
    """扫描 crates/*/tests/** 与 crates/*/src/** 下的所有 .rs。"""
    entries = []
    mentions = []
    cfg_attrs = []
    crates_root = os.path.join(root, "crates")
    if not os.path.isdir(crates_root):
        return entries, mentions, cfg_attrs
    for crate_name in sorted(os.listdir(crates_root)):
        crate_path = os.path.join(crates_root, crate_name)
        if not os.path.isdir(crate_path):
            continue
        for sub in SCAN_SUBDIRS:
            sub_path = os.path.join(crate_path, sub)
            if not os.path.isdir(sub_path):
                continue
            for dirpath, dirnames, filenames in os.walk(sub_path):
                dirnames[:] = sorted(
                    d for d in dirnames if d not in ("target", ".git"))
                for filename in sorted(filenames):
                    if not filename.endswith(".rs"):
                        continue
                    abs_path = os.path.join(dirpath, filename)
                    rel_path = os.path.relpath(abs_path, root).replace("\\", "/")
                    got_entries, got_mentions, got_cfg = scan_file(abs_path, rel_path)
                    entries.extend(got_entries)
                    mentions.extend(got_mentions)
                    cfg_attrs.extend(got_cfg)
    entries.sort(key=lambda e: (e.crate, e.path, e.line))
    return entries, mentions, cfg_attrs


# --------------------------------------------------------------------------
# 基线
# --------------------------------------------------------------------------

class BaselineError(Exception):
    pass


def load_baseline(path):
    """读取基线，返回 (header, crates)。

    crates 结构： {crate_name: {"count": int, "entries": [entry, ...]}}
    entry 结构： {"file": str, "line": int, "reason": str,
                  "exempt": bool, "signed_by": str}
    """
    if not os.path.isfile(path):
        raise BaselineError("基线文件不存在: %s" % path)
    doc = load_yaml_text(path)
    if doc is None:
        raise BaselineError("基线文件为空: %s" % path)
    if not isinstance(doc, dict):
        raise BaselineError("基线文件顶层不是 map: %s" % path)
    header = dict((k, v) for k, v in doc.items() if k != "crates")
    raw_crates = doc.get("crates") or {}
    if not isinstance(raw_crates, dict):
        raise BaselineError("基线的 crates 段不是 map: %s" % path)
    crates = {}
    for crate_name, block in raw_crates.items():
        if not isinstance(block, dict):
            raise BaselineError("crate '%s' 段不是 map" % crate_name)
        raw_entries = block.get("entries")
        if raw_entries is None:
            raw_entries = []
        if not isinstance(raw_entries, list):
            raise BaselineError("crate '%s' 的 entries 不是列表" % crate_name)
        entries = []
        for item in raw_entries:
            if not isinstance(item, dict):
                raise BaselineError("crate '%s' 的 entries 里有非 map 项" % crate_name)
            entries.append({
                "file": item.get("file"),
                "line": item.get("line"),
                "reason": item.get("reason"),
                "exempt": bool(item.get("exempt")),
                "signed_by": item.get("signed_by") or "",
                # attr_reason = 源码里 #[ignore = "..."] 的字面量。
                # 键不存在 → None → 不做字面量比对（只登记人写的 reason）。
                "attr_reason": (item["attr_reason"]
                                if "attr_reason" in item else None),
            })
        crates[crate_name] = {
            "count": block.get("count"),
            "entries": entries,
        }
    return header, crates


def fmt_scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, int):
        return str(value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return '"%s"' % text


def extract_leading_comments(text):
    """取出文件开头的注释块 —— 重写基线时要保留，不能被 YAML 解析吃掉。"""
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("#") or stripped == "":
            lines.append(raw)
            continue
        break
    while lines and lines[-1].strip() == "":
        lines.pop()
    return lines


def emit_baseline(header, crates, leading_comments=None):
    """把基线写成 YAML（只用本文件自带的极简解析器能读的子集）。"""
    lines = []
    if leading_comments:
        lines.extend(leading_comments)
        lines.append("")
    for key, value in header.items():
        lines.append("%s: %s" % (key, fmt_scalar(value)))
    lines.append("crates:")
    for crate_name in sorted(crates):
        entries = crates[crate_name]["entries"]
        lines.append("  %s:" % crate_name)
        lines.append("    count: %d" % len(entries))
        lines.append("    entries:")
        for entry in entries:
            lines.append("      - file: %s" % fmt_scalar(entry["file"]))
            lines.append("        line: %d" % int(entry["line"]))
            lines.append("        reason: %s" % fmt_scalar(entry.get("reason") or ""))
            if entry.get("attr_reason") is not None:
                lines.append("        attr_reason: %s"
                             % fmt_scalar(entry.get("attr_reason") or ""))
            if entry.get("exempt"):
                lines.append("        exempt: true")
            if entry.get("signed_by"):
                lines.append("        signed_by: %s" % fmt_scalar(entry["signed_by"]))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# 判定
# --------------------------------------------------------------------------

def _crate_counts(entries, key_of):
    counts = {}
    for entry in entries:
        counts[key_of(entry)] = counts.get(key_of(entry), 0) + 1
    return counts


def evaluate(entries, baseline_crates):
    """比对当前扫描结果与基线，返回 (findings, stats)。

    findings: {kind: [消息, ...]}
    stats:    给报告用的汇总数字
    """
    findings = dict((kind, []) for kind in FINDING_KINDS)

    # --- 基线自洽性 ---
    base_entries = []
    seen_keys = {}
    for crate_name in sorted(baseline_crates):
        block = baseline_crates[crate_name]
        items = block["entries"]
        declared = block.get("count")
        if declared is not None:
            try:
                declared_int = int(declared)
            except (TypeError, ValueError):
                findings["BASELINE_INVALID"].append(
                    "crate '%s' 的 count 不是整数: %r" % (crate_name, declared))
                declared_int = None
            if declared_int is not None and declared_int != len(items):
                findings["BASELINE_INVALID"].append(
                    "crate '%s' 的 count=%s 与实际条目数 %d 不符"
                    % (crate_name, declared, len(items)))
        for entry in items:
            path = entry.get("file")
            line = entry.get("line")
            reason = entry.get("reason")
            if isinstance(line, str) and line.strip().isdigit():
                line = int(line.strip())
                entry["line"] = line
            if not path:
                findings["BASELINE_INVALID"].append(
                    "crate '%s' 里有条目缺 file" % crate_name)
                continue
            if not isinstance(line, int) or line <= 0:
                findings["BASELINE_INVALID"].append(
                    "条目 %s 的 line 非法: %r" % (path, line))
                continue
            if not reason or not str(reason).strip():
                findings["BASELINE_INVALID"].append(
                    "条目 %s:%d 缺 reason" % (path, line))
                continue
            if str(reason).startswith("UNREGISTERED:"):
                findings["BASELINE_INVALID"].append(
                    "条目 %s:%d 的 reason 仍是 UNREGISTERED 占位，需人工填写原因"
                    % (path, line))
            path_crate = crate_of(path)
            if path_crate and path_crate != crate_name:
                findings["BASELINE_INVALID"].append(
                    "条目 %s:%d 归在 crate '%s' 下，但路径属于 '%s'"
                    % (path, line, crate_name, path_crate))
            key = (path, line)
            if key in seen_keys:
                findings["BASELINE_INVALID"].append(
                    "条目 %s:%d 在基线里重复登记" % (path, line))
            seen_keys[key] = entry
            base_entries.append(entry)

    # --- 豁免必须有人签字 ---
    for entry in base_entries:
        if entry.get("exempt") and not str(entry.get("signed_by") or "").strip():
            findings["EXEMPT_UNSIGNED"].append(
                "豁免条目 %s:%d 缺 signed_by（留空 = 未签字）"
                % (entry["file"], entry["line"]))

    # --- 三向判定 ---
    cur_map = dict((e.key, e) for e in entries)
    base_map = dict(((e["file"], int(e["line"])), e) for e in base_entries)
    added_keys = sorted(set(cur_map) - set(base_map))
    removed_keys = sorted(set(base_map) - set(cur_map))

    for key in added_keys:
        findings["ADDED"].append(
            "%s（crate %s，基线里没有）"
            % (cur_map[key].label(), cur_map[key].crate))
    for key in removed_keys:
        findings["REMOVED"].append(
            "%s（crate %s，基线里有、现在没了）"
            % (base_map[key]["file"] + ":" + str(base_map[key]["line"]),
               crate_of(base_map[key]["file"])))

    # 挪位：总数与 crate 分布都不变、但 文件:行 变了。
    cur_counts = _crate_counts(entries, lambda e: e.crate)
    base_counts = _crate_counts(base_entries, lambda e: crate_of(e["file"]))
    all_crates = set(cur_counts) | set(base_counts)
    deltas = dict((c, cur_counts.get(c, 0) - base_counts.get(c, 0))
                  for c in all_crates)
    if added_keys and removed_keys and all(v == 0 for v in deltas.values()):
        drift = []
        rewritten = []
        for rkey in removed_keys:
            rem = base_map[rkey]
            rem_crate = crate_of(rem["file"])
            rem_label = "%s:%d" % (rem["file"], rem["line"])
            same_file = [cur_map[a] for a in added_keys
                         if cur_map[a].path == rem["file"]
                         and (cur_map[a].reason or "")
                         == (rem.get("attr_reason") or rem.get("reason") or "")]
            same_crate = [cur_map[a] for a in added_keys
                          if cur_map[a].crate == rem_crate]
            if same_file:
                drift.append("%s -> %s（同一文件、同一原因，仅行号平移）"
                             % (rem_label, same_file[0].label()))
            elif same_crate:
                rewritten.append(
                    "crate %s：基线 %s → 当前 %s（文件或原因变了）"
                    % (rem_crate, rem_label,
                       ", ".join(c.label() for c in same_crate)))
            else:
                rewritten.append("crate %s：基线 %s 的位置在当前树里被换掉了"
                                 % (rem_crate, rem_label))
        for item in drift:
            findings["RELOCATED"].append("[行号漂移] " + item)
        for item in rewritten:
            findings["RELOCATED"].append("[改写挪位] " + item)

    # --- 同一 文件:行 的 ignore 字面量被改写 ---
    # 只在基线登记了 attr_reason 时比对；裸写 #[ignore] 的字面量是空串，
    # 与人写的 reason 不是一回事，不能混着比。
    for key in sorted(set(cur_map) & set(base_map)):
        base_entry = base_map[key]
        if base_entry.get("attr_reason") is None:
            continue
        cur_literal = cur_map[key].reason or ""
        if cur_literal != base_entry["attr_reason"]:
            findings["REASON_CHANGED"].append(
                "%s：ignore 字面量由 '%s' 改为 '%s'"
                % (cur_map[key].label(), base_entry["attr_reason"],
                   cur_literal))

    stats = {
        "current_total": len(entries),
        "baseline_total": len(base_entries),
        "current_counts": cur_counts,
        "baseline_counts": base_counts,
        "deltas": deltas,
    }
    return findings, stats


def render_report(root, baseline_path, entries, mentions, cfg_attrs,
                  findings, stats, baseline_error=None):
    lines = []
    lines.append("== #[ignore] 计数门禁（T-16 / TST.S3.T16）==")
    lines.append("扫描根: %s" % root)
    lines.append("基线:   %s" % baseline_path)
    lines.append("")

    lines.append("--- 各 crate 当前计数（属性口径）---")
    by_crate = {}
    for entry in entries:
        by_crate.setdefault(entry.crate, []).append(entry)
    for crate_name in sorted(by_crate):
        crate_entries = by_crate[crate_name]
        lines.append("%-22s %3d" % (crate_name, len(crate_entries)))
        for entry in crate_entries:
            reason = (entry.reason or "").strip()
            suffix = ("  # %s" % reason) if reason else ""
            lines.append("    %s%s" % (entry.label(), suffix))
    if not entries:
        lines.append("(无)")
    lines.append("--- 合计: %d 处属性（基线登记 %d 处）---"
                 % (stats["current_total"], stats["baseline_total"]))
    if mentions:
        lines.append("（另有 %d 行在注释里提到 #[ignore]，按属性口径不计入）"
                     % len(mentions))
    if cfg_attrs:
        lines.append("（另有 %d 处 cfg_attr(..., ignore)，语法不同，未计入计数）"
                     % len(cfg_attrs))
    lines.append("")

    lines.append("--- 判定 ---")
    if baseline_error:
        lines.append("  基线读取失败: %s" % baseline_error)
    total_findings = 0
    for kind in FINDING_KINDS:
        items = findings.get(kind, [])
        total_findings += len(items)
        lines.append("  %-14s %d" % (KIND_LABEL[kind], len(items)))
        for item in items:
            lines.append("      - %s" % item)
    lines.append("")

    if total_findings == 0 and baseline_error is None:
        lines.append("结论: PASS —— %d 处 #[ignore] 与基线逐条一致"
                     "（无新增 / 无删除 / 无挪位 / 无原因改写 / 无未签豁免）。"
                     % stats["current_total"])
    else:
        lines.append("结论: FAIL —— 共 %d 项判定不通过。" % total_findings)
        lines.append("处置: 新增/挪位必须显式登记（--update-baseline 后人工填 reason）；")
        lines.append("      删除必须同步删基线条目；豁免必须填 signed_by。")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 自测
# --------------------------------------------------------------------------

SELFTEST_SOURCE = """#[test]
fn demo_one() {
    // 注释里提到 #[ignore] 不该被计入
}

#[ignore = "e2e-needs-real-pg: fake reason"]
#[test]
fn demo_two() {
}
"""

SELFTEST_SOURCE_BARE = """#[ignore]
#[test]
fn demo_three() {
}
"""


def _selftest_tree(tmp_root):
    os.makedirs(os.path.join(tmp_root, "crates", "demo-service", "tests"))
    os.makedirs(os.path.join(tmp_root, "crates", "demo-service", "src"))
    os.makedirs(os.path.join(tmp_root, "crates", "other-service", "tests"))
    with io.open(os.path.join(tmp_root, "crates", "demo-service", "tests",
                              "a.rs"), "w", encoding="utf-8") as handle:
        handle.write(SELFTEST_SOURCE)
    with io.open(os.path.join(tmp_root, "crates", "demo-service", "src",
                              "lib.rs"), "w", encoding="utf-8") as handle:
        handle.write(SELFTEST_SOURCE_BARE)
    with io.open(os.path.join(tmp_root, "crates", "other-service", "tests",
                              "b.rs"), "w", encoding="utf-8") as handle:
        handle.write("#[test]\nfn plain() {}\n")


def _selftest_baseline(path):
    header = dict(DEFAULT_HEADER)
    crates = {
        "demo-service": {
            "count": 2,
            "entries": [
                {"file": "crates/demo-service/tests/a.rs", "line": 6,
                 "reason": "e2e-needs-real-pg: fake reason",
                 "attr_reason": "e2e-needs-real-pg: fake reason",
                 "exempt": False, "signed_by": ""},
                {"file": "crates/demo-service/src/lib.rs", "line": 1,
                 "reason": "裸写 #[ignore]，自测用",
                 "attr_reason": "",
                 "exempt": False, "signed_by": ""},
            ],
        },
    }
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(emit_baseline(header, crates))


def run_selftest():
    """在临时目录造假 crate 树，断言三种漂移都能被抓到 + 正常情况通过。"""
    failures = []
    tmp_root = tempfile.mkdtemp(prefix="lint-ignored-selftest-")
    try:
        _selftest_tree(tmp_root)
        baseline_path = os.path.join(tmp_root, "baseline.yaml")
        _selftest_baseline(baseline_path)

        def scan():
            return scan_tree(tmp_root)

        def judge():
            entries, mentions, cfg_attrs = scan()
            header, crates = load_baseline(baseline_path)
            findings, stats = evaluate(entries, crates)
            return entries, mentions, cfg_attrs, findings, stats

        # --- 1. 正常情况必须 PASS ---
        entries, mentions, cfg_attrs, findings, stats = judge()
        total = sum(len(v) for v in findings.values())
        if total != 0:
            failures.append("正常情况应无判定，实际有: %r" % findings)
        if stats["current_total"] != 2:
            failures.append("正常情况应数到 2 处属性，实际 %d"
                            % stats["current_total"])
        if len(mentions) != 1:
            failures.append("注释里的 #[ignore] 不该被计入属性，实际提到 %d 次"
                            % len(mentions))
        if stats["baseline_total"] != 2:
            failures.append("基线应登记 2 条，实际 %d" % stats["baseline_total"])

        # --- 2. 新增 ignore 必须 FAIL ---
        target = os.path.join(tmp_root, "crates", "other-service", "tests", "b.rs")
        with io.open(target, "a", encoding="utf-8") as handle:
            handle.write("\n#[ignore = \"brand new\"]\n#[test]\nfn added() {}\n")
        entries, mentions, cfg_attrs, findings, stats = judge()
        if not findings["ADDED"]:
            failures.append("新增 ignore 未被抓到")
        if stats["current_total"] != 3:
            failures.append("新增后应数到 3 处属性，实际 %d"
                            % stats["current_total"])
        # 撤掉
        with io.open(target, "w", encoding="utf-8") as handle:
            handle.write("#[test]\nfn plain() {}\n")

        # --- 3. 删除 ignore 必须 FAIL ---
        target = os.path.join(tmp_root, "crates", "demo-service", "tests", "a.rs")
        original = SELFTEST_SOURCE
        with io.open(target, "w", encoding="utf-8") as handle:
            handle.write(original.replace(
                '#[ignore = "e2e-needs-real-pg: fake reason"]\n', ""))
        entries, mentions, cfg_attrs, findings, stats = judge()
        if not findings["REMOVED"]:
            failures.append("删除 ignore 未被抓到")
        with io.open(target, "w", encoding="utf-8") as handle:
            handle.write(original)

        # --- 4. 挪位（总数与 crate 分布不变、行号变了）必须 FAIL ---
        with io.open(target, "w", encoding="utf-8") as handle:
            handle.write("// 上面插一行\n" + original)
        entries, mentions, cfg_attrs, findings, stats = judge()
        if not findings["RELOCATED"]:
            failures.append("挪位 ignore 未被抓到")
        if stats["current_total"] != 2:
            failures.append("挪位后属性总数应仍为 2，实际 %d"
                            % stats["current_total"])
        with io.open(target, "w", encoding="utf-8") as handle:
            handle.write(original)

        # --- 5. 豁免缺 signed_by 必须 FAIL；有签字则放行 ---
        header, crates = load_baseline(baseline_path)
        crates["demo-service"]["entries"][0]["exempt"] = True
        with io.open(baseline_path, "w", encoding="utf-8") as handle:
            handle.write(emit_baseline(header, crates))
        entries, mentions, cfg_attrs, findings, stats = judge()
        if not findings["EXEMPT_UNSIGNED"]:
            failures.append("未签豁免未被抓到")
        header, crates = load_baseline(baseline_path)
        crates["demo-service"]["entries"][0]["signed_by"] = "tester"
        with io.open(baseline_path, "w", encoding="utf-8") as handle:
            handle.write(emit_baseline(header, crates))
        entries, mentions, cfg_attrs, findings, stats = judge()
        if findings["EXEMPT_UNSIGNED"]:
            failures.append("已签豁免不该再报")

        # --- 6. 原因改写必须 FAIL ---
        header, crates = load_baseline(baseline_path)
        crates["demo-service"]["entries"][0]["attr_reason"] = "old literal"
        with io.open(baseline_path, "w", encoding="utf-8") as handle:
            handle.write(emit_baseline(header, crates))
        entries, mentions, cfg_attrs, findings, stats = judge()
        if not findings["REASON_CHANGED"]:
            failures.append("原因改写未被抓到")

        # --- 7. 自带解析器与 PyYAML 必须读出同一个基线 ---
        header, crates = load_baseline(baseline_path)
        with io.open(baseline_path, encoding="utf-8") as handle:
            text = handle.read()
        if _pyyaml is not None:
            if mini_yaml_load(text) != _pyyaml.safe_load(text):
                failures.append("自带 YAML 解析器与 PyYAML 读出的基线不一致")
        else:
            print("[注] 环境无 PyYAML，自测只覆盖自带解析器路径。")
    finally:
        import shutil
        shutil.rmtree(tmp_root, ignore_errors=True)

    if failures:
        print("SELFTEST FAIL (%d 项):" % len(failures))
        for item in failures:
            print("  - %s" % item)
        return 1
    print("SELFTEST PASS —— 新增 / 删除 / 挪位 / 原因改写 / 未签豁免 "
          "五种判定均被断言抓到，正常情况放行。")
    return 0


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------

def build_baseline_from_scan(entries, existing_crates):
    """按当前扫描结果重建基线：保留已登记条目的 reason / 豁免 / 签字。

    首次登记（existing_crates is None）：reason 取源码里 ignore 自带的字面量 ——
    这是**现存状态**的登记，不是新增。

    后续更新：新增条目的 reason 用 UNREGISTERED: 前缀占位 —— 门禁会把它当
    "未填原因"判 FAIL，逼人显式写理由，而不是让一条新 ignore 悄悄进基线。
    """
    fresh = existing_crates is None
    old_map = {}
    for crate_name, block in (existing_crates or {}).items():
        for entry in block["entries"]:
            if entry.get("file") and entry.get("line"):
                old_map[(entry["file"], int(entry["line"]))] = entry
    crates = {}
    for entry in entries:
        old = old_map.get(entry.key)
        reason = (old.get("reason") if old else None) or ""
        if not old:
            if fresh:
                reason = ((entry.reason or "").strip()
                          or "裸写 #[ignore]，需人工补充理由")
            else:
                reason = "UNREGISTERED: %s" % (entry.reason or "需人工填写原因")
        attr_reason = old.get("attr_reason") if old else None
        if attr_reason is None:
            attr_reason = entry.reason or ""
        crates.setdefault(entry.crate, {"count": 0, "entries": []})
        crates[entry.crate]["entries"].append({
            "file": entry.path,
            "line": entry.line,
            "reason": reason,
            "attr_reason": attr_reason,
            "exempt": bool(old.get("exempt")) if old else False,
            "signed_by": (old.get("signed_by") if old else "") or "",
        })
    for crate_name in crates:
        crates[crate_name]["count"] = len(crates[crate_name]["entries"])
    return crates


def main(argv):
    parser = argparse.ArgumentParser(
        description="CATs #[ignore] 计数门禁（T-16）")
    parser.add_argument("--root", default=ROOT,
                        help="仓库根目录（默认取本脚本所在仓库）")
    parser.add_argument("--baseline", default=None,
                        help="基线文件路径（默认 deploy/ignored-count-baseline.yaml）")
    parser.add_argument("--selftest", action="store_true",
                        help="在临时目录造假 crate 树，跑自测后退出")
    parser.add_argument("--print-baseline", action="store_true",
                        help="打印按当前扫描结果生成的基线 YAML 到 stdout")
    parser.add_argument("--update-baseline", action="store_true",
                        help="按当前扫描结果重写基线（新条目的 reason 留 "
                             "UNREGISTERED 占位，仍需人工填写）")
    args = parser.parse_args(argv)

    if args.selftest:
        return run_selftest()

    root = os.path.abspath(args.root)
    baseline_path = os.path.abspath(
        args.baseline or os.path.join(root, "deploy", "ignored-count-baseline.yaml"))

    entries, mentions, cfg_attrs = scan_tree(root)

    if args.print_baseline:
        header = dict(DEFAULT_HEADER)
        crates = build_baseline_from_scan(entries, None)
        sys.stdout.write(emit_baseline(header, crates))
        return 0

    if args.update_baseline:
        try:
            header, existing = load_baseline(baseline_path)
        except BaselineError as exc:
            print("FAIL: %s" % exc)
            return 1
        with io.open(baseline_path, encoding="utf-8") as handle:
            original_text = handle.read()
        comments = extract_leading_comments(original_text)
        crates = build_baseline_from_scan(entries, existing)
        with io.open(baseline_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(emit_baseline(header, crates, comments))
        print("已重写基线: %s（%d 处 #[ignore]）" % (baseline_path, len(entries)))
        unregistered = sum(
            1 for block in crates.values() for entry in block["entries"]
            if str(entry.get("reason") or "").startswith("UNREGISTERED:"))
        if unregistered:
            print("注意: %d 条新条目仍是 UNREGISTERED 占位，"
                  "必须人工填写 reason 后门禁才会放行。" % unregistered)
        return 0

    try:
        header, baseline_crates = load_baseline(baseline_path)
        baseline_error = None
    except BaselineError as exc:
        header, baseline_crates = {}, {}
        baseline_error = str(exc)

    if baseline_error is None:
        findings, stats = evaluate(entries, baseline_crates)
    else:
        findings = dict((kind, []) for kind in FINDING_KINDS)
        findings["BASELINE_INVALID"].append(baseline_error)
        stats = {
            "current_total": len(entries),
            "baseline_total": 0,
            "current_counts": {},
            "baseline_counts": {},
            "deltas": {},
        }

    report = render_report(root, baseline_path, entries, mentions, cfg_attrs,
                           findings, stats, baseline_error)
    print(report)

    if baseline_error is None:
        approval = str(header.get("审批") or "").strip()
        if not approval:
            print()
            print("[注] 基线头部「审批」栏为空 —— 待 Mavis 代签（不阻塞门禁）。")

    total_findings = sum(len(v) for v in findings.values())
    return 1 if total_findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
