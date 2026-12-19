#!/usr/bin/env node
/**
 * apps/cats-client/tools/sync-tokens.mjs — packages/tokens 三件套生成器（Sprint 4 T-36）
 *
 * 单一事实源 = apps/cats-client/src/lib/toon-tokens.css（客户端实现侧）。
 * 本脚本把它确定性地投影成设计书 §7.3 的三件套：
 *   packages/tokens/tokens.css   —— CSS Variables（跨端复用）
 *   packages/tokens/tokens.ts    —— TS 类型常量（组件消费；TOON/TOON_SPEC 与 toon3d.ts 同形）
 *   packages/tokens/tokens.json  —— Design Tools 同步（Figma）
 *
 * 一致性由 check-token-parity.mjs 强制（三件套 ↔ 客户端 CSS ↔ 设计书 ↔ toon3d.ts）。
 * 用法: node apps/cats-client/tools/sync-tokens.mjs
 */
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const CLIENT = resolve(HERE, "..");
const REPO = resolve(CLIENT, "../..");
const CSS = join(CLIENT, "src", "lib", "toon-tokens.css");
const OUT = join(REPO, "packages", "tokens");

const css = readFileSync(CSS, "utf8");
const tokens = [...css.matchAll(/(--toon-[a-z0-9-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]);
if (tokens.length === 0) { console.error("✗ 客户端 CSS 没有解析到任何 --toon-* 令牌"); process.exit(1); }

mkdirSync(OUT, { recursive: true });
const banner = "/* 自动生成 —— 勿手改。源: apps/cats-client/src/lib/toon-tokens.css；再生成: npm run sync:tokens */\n";

// tokens.css
writeFileSync(join(OUT, "tokens.css"),
  banner + ":root {\n" + tokens.map(([n, v]) => `  ${n}: ${v};`).join("\n") + "\n}\n", "utf8");

// tokens.json
const json = { $description: "CATs toon 设计令牌（§7.4）。自动生成，源: toon-tokens.css", toon: Object.fromEntries(tokens) };
writeFileSync(join(OUT, "tokens.json"), JSON.stringify(json, null, 2) + "\n", "utf8");

// tokens.ts
const palette = tokens.filter(([n]) => /^#/.test(tokens.find(([m]) => m === n)[1]) && !n.startsWith("--toon-surface") && !["--toon-text","--toon-text-muted","--toon-on-ink","--toon-on-fill","--toon-danger-text"].includes(n));
const camel = (n) => n.replace("--toon-", "").replace(/-([a-z0-9])/g, (_, c) => c.toUpperCase());
const specMap = { celSteps: "--toon-cel-steps", celShadow: "--toon-cel-shadow", celMid: "--toon-cel-mid", outlinePx: "--toon-outline-px", outlineRatio: "--toon-outline-ratio", halftoneDot: "--toon-halftone-dot", halftoneGap: "--toon-halftone-gap", halftoneAlpha: "--toon-halftone-alpha", panelBorder: "--toon-panel-border" };
const val = (n) => tokens.find(([m]) => m === n)[1];
const num = (n) => val(n).replace(/px$/, "");
let ts = banner.replace("/*", "/**").replace("*/", "*/") ;
ts = "/** 自动生成 —— 勿手改。源: apps/cats-client/src/lib/toon-tokens.css；再生成: npm run sync:tokens */\n\n";
ts += "/** 全量令牌（CSS 变量名 → 值，与 tokens.css / tokens.json 逐值一致） */\n";
ts += "export const TOON_TOKENS = {\n" + tokens.map(([n, v]) => `  "${n}": "${v}",`).join("\n") + "\n} as const;\n\n";
ts += "/** 三渲2 色板（10 条）—— 与 toon3d.ts 的 TOON 同形同值 */\n";
ts += "export const TOON = {\n" + palette.map(([n, v]) => `  ${camel(n)}: "${v.toUpperCase()}",`).join("\n") + "\n} as const;\n\n";
ts += "/** 渲染量化参数 —— 与 toon3d.ts 的 TOON_SPEC 同形同值（px 后缀剥掉） */\n";
ts += "export const TOON_SPEC = {\n" + Object.entries(specMap).map(([k, n]) => `  ${k}: ${num(n)},`).join("\n") + "\n} as const;\n";
writeFileSync(join(OUT, "tokens.ts"), ts, "utf8");

console.log(`✓ packages/tokens 三件套已生成（${tokens.length} 条令牌）`);
