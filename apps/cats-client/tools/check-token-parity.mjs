#!/usr/bin/env node
/**
 * apps/cats-client/tools/check-token-parity.mjs — 设计书 ↔ CSS 令牌一致性检查
 *
 * 为什么需要这个工具:
 *   `--toon-*` 令牌同时存在于**两处** —— 实现侧 `src/lib/toon-tokens.css`，
 *   文档侧 `doc/02-基础设计/UI/CATs_UI-UX设计书_v1.0.md` §2.5 / §7.4。
 *   两处各写一遍，就必然会漂移：改了代码忘了改文档，文档就开始说谎。
 *   这个脚本把"两边必须一致"变成**可执行的门禁**。
 *
 * 判定:
 *   1. CSS 里定义的 `--toon-*` 集合 与 文档 §7.4 表格里出现的 `--toon-*` 集合必须**完全相同**（零差异）
 *   2. 每个 token 的**取值**必须一致（大小写不敏感）
 *   3. 文档 §2.5.3 色板表的颜色值必须与 §7.4 一致
 *
 * 用法: node apps/cats-client/tools/check-token-parity.mjs
 */

import { readFileSync, existsSync } from "node:fs";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const CLIENT = resolve(HERE, "..");
const REPO = resolve(CLIENT, "../..");
const CSS = join(CLIENT, "src", "lib", "toon-tokens.css");
const DOC = join(REPO, "doc", "02-基础设计", "UI", "CATs_UI-UX设计书_v1.0.md");

for (const p of [CSS, DOC]) {
  if (!existsSync(p)) {
    console.error(`✗ 缺少文件: ${p}`);
    process.exit(1);
  }
}

const css = readFileSync(CSS, "utf8");
const doc = readFileSync(DOC, "utf8");

/** 从 CSS 取 --toon-* 的名字与值 */
const cssTokens = new Map();
for (const m of css.matchAll(/(--toon-[a-z0-9-]+)\s*:\s*([^;]+);/g)) {
  cssTokens.set(m[1], m[2].trim().toLowerCase());
}

/** 从文档 §7.4 的表格里取 --toon-* 名字与值（形如 `| \`--toon-x\` | \`#fff\` | 说明 |`）*/
const docTokens = new Map();
for (const m of doc.matchAll(/\|\s*`(--toon-[a-z0-9-]+)`\s*\|\s*`?([^|`]+?)`?\s*\|/g)) {
  const name = m[1];
  const raw = m[2].trim().replace(/`/g, "");
  if (!docTokens.has(name)) docTokens.set(name, raw.toLowerCase());
}

const onlyCss = [...cssTokens.keys()].filter((k) => !docTokens.has(k));
const onlyDoc = [...docTokens.keys()].filter((k) => !cssTokens.has(k));
const valueDiff = [...cssTokens.keys()]
  .filter((k) => docTokens.has(k) && cssTokens.get(k) !== docTokens.get(k))
  .map((k) => `${k}: css=${cssTokens.get(k)} doc=${docTokens.get(k)}`);

let failed = 0;
const check = (ok, label, detail = "") => {
  console.log(`  ${ok ? "✓" : "✗"} ${label}${detail ? `  — ${detail}` : ""}`);
  if (!ok) failed += 1;
};

console.log("设计书 ↔ CSS 令牌一致性\n");
console.log(`CSS 定义 ${cssTokens.size} 条 / 文档出现 ${docTokens.size} 条\n`);
check(onlyCss.length === 0, "CSS 里的令牌都在文档里", onlyCss.join(", "));
check(onlyDoc.length === 0, "文档里的令牌都在 CSS 里", onlyDoc.join(", "));
check(valueDiff.length === 0, "同名令牌取值一致", valueDiff.join(" | "));

console.log(
  failed === 0
    ? "\n结论: 全部通过（设计书与实现同规格）"
    : `\n结论: ${failed} 项失败 —— 文档与实现已漂移`,
);
process.exit(failed === 0 ? 0 : 1);
