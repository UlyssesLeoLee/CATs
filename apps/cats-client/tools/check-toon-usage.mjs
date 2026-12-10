#!/usr/bin/env node
/**
 * apps/cats-client/tools/check-toon-usage.mjs — 美漫 3 渲 2 换肤门禁
 *
 * 为什么需要这个工具:
 *   "把 UI 改成美漫风"这种改造最容易烂尾的方式，是**改一处、漏一处**——
 *   新页面随手写一个 `#1d4ed8`，整页又退回技术风格，而没有任何机制会报错。
 *   这个脚本把"颜色只允许来自 --toon-* token"变成**可执行的规则**。
 *
 * 判定:
 *   1. **字面色值**：组件 / 主题层里不许出现 hex、rgb()/hsl()/color() 或 CSS 具名色。
 *      唯一允许出现字面色值的文件是 token 出处本身（toon-tokens.css）与 3D 常量（toon3d.ts）。
 *   2. **token 引用完整性**：源码里用到的每个 var(--toon-*) 都必须在 toon-tokens.css 里定义过
 *      —— 拼错 token 名（--toon-sucess）在 CSS 里是静默失效的，只有门禁能抓住。
 *   3. **自检（正向对照）**：`--self-test` 用内置的"脏样本 / 干净样本"验证探测器本身没坏 ——
 *      探测器失灵时绿比红更危险。
 *
 * 用法:
 *   node apps/cats-client/tools/check-toon-usage.mjs            # 跑门禁
 *   node apps/cats-client/tools/check-toon-usage.mjs --self-test # 只跑探测器自检
 */

import { readFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { join, resolve, dirname, relative, extname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const CLIENT = resolve(HERE, "..");
const SRC = join(CLIENT, "src");
const TOKENS_CSS = join(SRC, "lib", "toon-tokens.css");

/** 允许出现字面色值的文件（token 的合法出处）—— 相对 SRC 的路径 */
const LITERAL_ALLOWLIST = new Set([
  join("lib", "toon-tokens.css"),
  join("lib", "toon3d.ts"),
]);

/** CSS 具名色 —— 只在"属性: 值"位置才算违规 */
const NAMED_COLORS = [
  "aqua", "azure", "beige", "black", "blue", "brown", "coral", "crimson", "cyan",
  "fuchsia", "gold", "gray", "green", "grey", "indigo", "ivory", "khaki", "lime",
  "magenta", "maroon", "navy", "olive", "orange", "orchid", "pink", "plum",
  "purple", "red", "salmon", "silver", "tan", "teal", "tomato", "turquoise",
  "violet", "wheat", "white", "yellow",
];
/** 合法关键字 —— 不是颜色 */
const COLOR_KEYWORDS = new Set([
  "transparent", "currentcolor", "inherit", "initial", "unset", "revert", "none",
]);

/* ------------------------------------------------------------------ *
 * 探测器
 * ------------------------------------------------------------------ */

/** 去掉注释，避免注释里的 #101014 之类被当成色值 */
function stripComments(text) {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, " ")
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/(^|[^:"'`\\])\/\/[^\n]*/g, "$1 ");
}

/** 找出文本里的字面色值，返回 [{line, text}] */
function findLiteralColors(text) {
  const src = stripComments(text);
  const hits = [];

  const hex = /(?<![\w-])#[0-9a-fA-F]{3,8}\b/g;
  const func = /(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\s*\(/g;
  const colorFn = /(?<![\w-])color\s*\(/g;

  const lines = src.split("\n");
  const push = (re, kind) => {
    lines.forEach((line, i) => {
      re.lastIndex = 0;
      let m;
      while ((m = re.exec(line)) !== null) {
        hits.push({ line: i + 1, kind, text: m[0].trim() });
      }
    });
  };

  push(hex, "hex");
  push(func, "color-fn");
  push(colorFn, "color-fn");

  // 具名色：只在 "prop: value" 位置
  const decl = /([\w-]+)\s*:\s*([^;{}\n]+)/g;
  lines.forEach((line, i) => {
    decl.lastIndex = 0;
    let m;
    while ((m = decl.exec(line)) !== null) {
      const value = m[2];
      for (const name of NAMED_COLORS) {
        // 注意：反斜杠必须写成 \\w —— 模板字符串里 "\w" 会被 JS 吞成 "w"，
        // 于是 "grayscale" 内含的 "gray" 会被误判成具名色（真 bug，已被子车道抓出）。
        const re = new RegExp(`(?<![\\w-])${name}(?![\\w-])`, "i");
        if (re.test(value)) {
          const kw = value.trim().toLowerCase();
          if (!COLOR_KEYWORDS.has(kw)) {
            hits.push({ line: i + 1, kind: "named", text: `${m[1].trim()}: ${name}` });
          }
        }
      }
    }
  });

  return hits.sort((a, b) => a.line - b.line);
}

/** 找出源码里引用到的 --toon-* token 名 */
function findUsedTokens(text) {
  const src = stripComments(text);
  const used = new Set();
  const re = /var\(\s*(--toon-[a-z0-9-]+)/g;
  let m;
  while ((m = re.exec(src)) !== null) used.add(m[1]);
  return used;
}

/* ------------------------------------------------------------------ *
 * 文件收集
 * ------------------------------------------------------------------ */

function walk(dir, acc = []) {
  for (const entry of readdirSync(dir)) {
    const p = join(dir, entry);
    const st = statSync(p);
    if (st.isDirectory()) walk(p, acc);
    else if ([".svelte", ".ts", ".css"].includes(extname(p))) acc.push(p);
  }
  return acc;
}

/* ------------------------------------------------------------------ *
 * 探测器自检（正向对照）
 * ------------------------------------------------------------------ */

const DIRTY_SAMPLE = `
  .thing {
    color: #1d4ed8;
    background: rgba(0, 0, 0, 0.06);
    border-color: white;
  }
`;

const CLEAN_SAMPLE = `
  .thing {
    color: var(--toon-text);
    background: color-mix(in srgb, var(--toon-primary) 12%, var(--toon-surface));
    border-color: transparent;
    -moz-osx-font-smoothing: grayscale;
  }
`;

function selfTest() {
  const problems = [];

  const dirty = findLiteralColors(DIRTY_SAMPLE);
  if (dirty.length < 3) {
    problems.push(`探测器漏检：脏样本应至少报 3 处，实际 ${dirty.length} 处`);
  }
  const kinds = new Set(dirty.map((d) => d.kind));
  for (const need of ["hex", "color-fn", "named"]) {
    if (!kinds.has(need)) problems.push(`探测器漏检类型：${need}`);
  }

  const clean = findLiteralColors(CLEAN_SAMPLE);
  if (clean.length !== 0) {
    problems.push(
      `探测器误报：干净样本不该有命中，实际 ${clean.length} 处 → ` +
        clean.map((c) => `L${c.line} ${c.text}`).join(", "),
    );
  }

  // 回归锁: "grayscale" 内含 "gray" —— 词边界必须正确，否则误报具名色
  const grayHit = findLiteralColors("  a { font-smoothing: grayscale; }");
  if (grayHit.length !== 0) {
    problems.push(
      `探测器误报：grayscale 被当成具名色 gray（模板字符串里 "\\w" 被吞成 "w" 的老 bug）→ ${grayHit.length} 处`,
    );
  }

  const tokens = findUsedTokens(CLEAN_SAMPLE);
  if (!tokens.has("--toon-text") || !tokens.has("--toon-primary")) {
    problems.push(`token 提取失灵：拿到 ${[...tokens].join(", ")}`);
  }

  console.log("探测器自检\n");
  if (problems.length === 0) {
    console.log("  ✓ 脏样本被正确检出（hex / color-fn / named 三类）");
    console.log("  ✓ 干净样本零误报（含 grayscale 词边界回归锁）");
    console.log("  ✓ token 提取正常");
    console.log("\n结论: 探测器可用");
    return 0;
  }
  for (const p of problems) console.log(`  ✗ ${p}`);
  console.log(`\n结论: 探测器自检失败 ${problems.length} 项 —— 门禁本身不可信`);
  return 1;
}

/* ------------------------------------------------------------------ *
 * 主流程
 * ------------------------------------------------------------------ */

function main() {
  const selfTestOnly = process.argv.includes("--self-test");
  const selfTestCode = selfTest();
  if (selfTestCode !== 0) return selfTestCode;
  if (selfTestOnly) return 0;

  if (!existsSync(TOKENS_CSS)) {
    console.error(`✗ 缺少 token 文件: ${TOKENS_CSS}`);
    return 1;
  }

  const tokenText = readFileSync(TOKENS_CSS, "utf8");
  const defined = new Set();
  for (const m of tokenText.matchAll(/(--toon-[a-z0-9-]+)\s*:/g)) defined.add(m[1]);

  const files = walk(SRC);
  const violations = [];
  const undefinedTokens = new Map();

  for (const file of files) {
    const rel = relative(SRC, file);
    if (LITERAL_ALLOWLIST.has(rel)) continue;
    const text = readFileSync(file, "utf8");

    for (const hit of findLiteralColors(text)) {
      violations.push({ file: rel, ...hit });
    }

    for (const tok of findUsedTokens(text)) {
      if (!defined.has(tok)) {
        if (!undefinedTokens.has(tok)) undefinedTokens.set(tok, []);
        undefinedTokens.get(tok).push(rel);
      }
    }
  }

  console.log("美漫 3 渲 2 · 换肤门禁（组件禁用字面色值 / token 引用完整性）\n");
  console.log(`扫描 ${files.length} 个源文件，字面色值允许出处 ${LITERAL_ALLOWLIST.size} 个\n`);

  let failed = 0;

  // —— 判定 1：字面色值 ——
  if (violations.length === 0) {
    console.log("  ✓ 组件与主题层无字面色值（颜色全部来自 --toon-* token）");
  } else {
    failed += 1;
    console.log(`  ✗ 发现 ${violations.length} 处字面色值：`);
    for (const v of violations.slice(0, 40)) {
      console.log(`      ${v.file}:${v.line}  ${v.kind}  ${v.text}`);
    }
    if (violations.length > 40) console.log(`      … 还有 ${violations.length - 40} 处`);
  }

  // —— 判定 2：token 引用完整性 ——
  if (undefinedTokens.size === 0) {
    console.log("  ✓ 所有 var(--toon-*) 引用都在 toon-tokens.css 中有定义");
  } else {
    failed += 1;
    console.log(`  ✗ 发现 ${undefinedTokens.size} 个未定义的 token 引用：`);
    for (const [tok, where] of undefinedTokens) {
      console.log(`      ${tok}  ← ${[...new Set(where)].join(", ")}`);
    }
  }

  console.log(
    failed === 0
      ? "\n结论: 全部通过（组件颜色与 token 定义一致）"
      : `\n结论: ${failed} 项失败 —— 换肤有漏网之鱼`,
  );
  return failed === 0 ? 0 : 1;
}

process.exit(main());
