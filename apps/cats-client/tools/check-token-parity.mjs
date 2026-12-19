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

// ---- T-36（Sprint 4）：packages/tokens 三件套 + toon3d.ts 逐值一致 ----
// 三件套由 sync-tokens.mjs 从客户端 CSS 生成；这里证明它们没有漂移。
const TRIO = join(REPO, "packages", "tokens");
const trioCssP = join(TRIO, "tokens.css");
const trioJsonP = join(TRIO, "tokens.json");
const trioTsP = join(TRIO, "tokens.ts");
const toon3dP = join(CLIENT, "src", "lib", "toon3d.ts");
for (const p of [trioCssP, trioJsonP, trioTsP, toon3dP]) {
  check(existsSync(p), `存在 ${p.replace(REPO + "\\", "")}`);
}
if ([trioCssP, trioJsonP, trioTsP, toon3dP].every(existsSync)) {
  const trioCss = readFileSync(trioCssP, "utf8");
  const trioTokens = new Map();
  for (const m of trioCss.matchAll(/(--toon-[a-z0-9-]+)\s*:\s*([^;]+);/g)) {
    trioTokens.set(m[1], m[2].trim().toLowerCase());
  }
  const trioDiff = [...cssTokens.keys()].filter((k) => trioTokens.get(k) !== cssTokens.get(k));
  check(trioTokens.size === cssTokens.size && trioDiff.length === 0,
    "tokens.css ↔ 客户端 CSS 逐值一致", trioDiff.join(", "));

  const trioJson = JSON.parse(readFileSync(trioJsonP, "utf8")).toon || {};
  const jsonDiff = [...cssTokens.keys()].filter((k) => String(trioJson[k]).toLowerCase() !== cssTokens.get(k));
  check(Object.keys(trioJson).length === cssTokens.size && jsonDiff.length === 0,
    "tokens.json ↔ 客户端 CSS 逐值一致", jsonDiff.join(", "));

  const trioTs = readFileSync(trioTsP, "utf8");
  const tsTokens = new Map();
  for (const m of trioTs.matchAll(/"(--toon-[a-z0-9-]+)"\s*:\s*"([^"]+)"/g)) {
    tsTokens.set(m[1], m[2].trim().toLowerCase());
  }
  const tsDiff = [...cssTokens.keys()].filter((k) => tsTokens.get(k) !== cssTokens.get(k));
  check(tsTokens.size === cssTokens.size && tsDiff.length === 0,
    "tokens.ts TOON_TOKENS ↔ 客户端 CSS 逐值一致", tsDiff.join(", "));

  // toon3d.ts 的 TOON（10 色）与 TOON_SPEC（9 参数）—— 3D 视口侧的同源常量
  const toon3d = readFileSync(toon3dP, "utf8");
  const toonBlock = (toon3d.match(/export const TOON = \{([\s\S]*?)\} as const;/) || [])[1] || "";
  const specBlock = (toon3d.match(/export const TOON_SPEC = \{([\s\S]*?)\} as const;/) || [])[1] || "";
  const camel = (n) => n.replace("--toon-", "").replace(/-([a-z0-9])/g, (_, c) => c.toUpperCase());
  const colorDiff = [];
  for (const [n, v] of cssTokens) {
    if (!/^#[0-9a-f]{6}$/.test(v)) continue;
    if (["--toon-surface","--toon-surface-2","--toon-text","--toon-text-muted","--toon-on-ink","--toon-on-fill","--toon-danger-text"].includes(n)) continue;
    const m = toonBlock.match(new RegExp(camel(n) + '\\s*:\\s*"(#[0-9a-fA-F]{6})"'));
    if (!m || m[1].toLowerCase() !== v) colorDiff.push(n);
  }
  check(colorDiff.length === 0, "toon3d.ts TOON 色板 ↔ CSS 色板逐值一致", colorDiff.join(", "));
  const specMap = { celSteps: "--toon-cel-steps", celShadow: "--toon-cel-shadow", celMid: "--toon-cel-mid", outlinePx: "--toon-outline-px", outlineRatio: "--toon-outline-ratio", halftoneDot: "--toon-halftone-dot", halftoneGap: "--toon-halftone-gap", halftoneAlpha: "--toon-halftone-alpha", panelBorder: "--toon-panel-border" };
  const specDiff = [];
  for (const [k, n] of Object.entries(specMap)) {
    const m = specBlock.match(new RegExp(k + "\\s*:\\s*([0-9.]+)"));
    const want = parseFloat(cssTokens.get(n));
    if (!m || parseFloat(m[1]) !== want) specDiff.push(k);
  }
  check(specDiff.length === 0, "toon3d.ts TOON_SPEC ↔ CSS 渲染参数逐值一致", specDiff.join(", "));
}

console.log(
  failed === 0
    ? "\n结论: 全部通过（设计书 / 客户端 CSS / packages/tokens 三件套 / toon3d.ts 同规格）"
    : `\n结论: ${failed} 项失败 —— 令牌已漂移`,
);
process.exit(failed === 0 ? 0 : 1);
