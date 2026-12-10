#!/usr/bin/env node
/**
 * apps/cats-client/tools/probe-toon-ui.mjs — 美漫 3 渲 2 · 2D 界面验收探针
 *
 * 为什么要有第二个探针（probe-3d 验的是 3D 视口）:
 *   v1.3 起风格从"3D 视口"扩到"整个客户端"，但换肤门禁（check-toon-usage）
 *   只能证明"**没有**硬编码色值"，证明不了"**看起来**是美漫风"。
 *   样式很容易悄悄退化：border 还在但变成 1px 灰、投影还在但加上了模糊、
 *   圆角又长回来了 —— 这些全都不会触发任何门禁。
 *
 *   这个探针把 §2.5.2.1 的界面六要素翻译成**可判定的断言**（读计算样式，不看类名）:
 *     · 画布 = 纸底 + 半调网点（radial-gradient）
 *     · 顶栏 = 墨底 + 纸色字
 *     · 品牌块 = 主色贴纸 + 实心偏移投影（**无模糊**）
 *     · 每个页面都存在**墨线**元素（2px / 4px 墨色边框）
 *     · 墨线元素圆角归零（漫画直角）
 *     · 硬投影是实心偏移、blur = 0（贴纸浮起感，不是柔和阴影）
 *     · 每个页面都有**粗标题**（font-weight ≥ 700）
 *     · 6 条路由全部渲染出内容、0 控制台错误
 *
 * 用法: node apps/cats-client/tools/probe-toon-ui.mjs
 * 前置: 先跑过 npm run build（探针验的是 dist 产物）
 */

import { createServer } from "node:http";
import { readFileSync, existsSync, statSync } from "node:fs";
import { join, extname, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "..");
const DIST = join(ROOT, "dist");

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
};

const INK = "rgb(16, 16, 20)";
const PAPER = "rgb(244, 239, 228)";
const PRIMARY = "rgb(45, 108, 223)";

/** 要巡检的路由 —— 与 App.svelte 的路由表一致 */
const ROUTES = [
  { hash: "#/login", name: "登录" },
  { hash: "#/projects", name: "项目" },
  { hash: "#/translate", name: "翻译" },
  { hash: "#/tasks", name: "任务" },
  { hash: "#/tm", name: "TM" },
  { hash: "#/glossary", name: "术语" },
];

function serveDist(port) {
  const server = createServer((req, res) => {
    const url = new URL(req.url, "http://localhost");
    let p = decodeURIComponent(url.pathname);
    if (p === "/") p = "/index.html";
    const file = join(DIST, p);
    if (!file.startsWith(DIST) || !existsSync(file) || !statSync(file).isFile()) {
      res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("404");
      return;
    }
    res.writeHead(200, { "Content-Type": TYPES[extname(file)] || "application/octet-stream" });
    res.end(readFileSync(file));
  });
  return new Promise((res) => server.listen(port, "127.0.0.1", () => res(server)));
}

const results = [];
let failed = 0;
function check(ok, label, detail = "") {
  results.push({ ok, label, detail });
  if (!ok) failed += 1;
}

/** 页面内取样：找墨线元素 / 粗标题 / 圆角 / 投影 —— 全部按计算样式判定，不依赖类名 */
const SAMPLE = () => {
  const main = document.querySelector("main");
  if (!main) return { found: false, inkCount: 0, radiusViolations: [], boldCount: 0 };

  let inkCount = 0;
  let radiusViolations = 0;
  let boldCount = 0;
  const shadowSamples = [];

  for (const el of main.querySelectorAll("*")) {
    const cs = getComputedStyle(el);
    const w = parseFloat(cs.borderTopWidth) || 0;
    if ((w === 2 || w === 4) && cs.borderTopColor === "rgb(16, 16, 20)") {
      inkCount += 1;
      const radius = parseFloat(cs.borderTopLeftRadius) || 0;
      if (radius > 0) radiusViolations += 1;
      const m = cs.boxShadow.match(/(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px/);
      if (m) shadowSamples.push({ offsetX: m[1], offsetY: m[2], blur: m[3], color: cs.boxShadow });
    }
    if ((parseInt(cs.fontWeight, 10) || 0) >= 700 && el.children.length === 0) {
      boldCount += 1;
    }
  }

  return { found: true, inkCount, radiusViolations, boldCount, shadowSamples };
};

async function main() {
  if (!existsSync(join(DIST, "index.html"))) {
    console.error("✗ dist/index.html 不存在 —— 先跑 npm run build");
    process.exit(1);
  }

  const port = 39118;
  const server = await serveDist(port);
  const browser = await chromium.launch({
    channel: "chrome",
    args: ["--allow-file-access-from-files", "--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errs = [];
  page.on("pageerror", (e) => errs.push(`[pageerror] ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") errs.push(`[console] ${m.text()}`);
  });

  try {
    await page.goto(`http://127.0.0.1:${port}/#/login`, { waitUntil: "load" });
    await page.waitForSelector("main", { timeout: 20000 });

    // —— 外壳断言（每次导航都在，换肤跑偏会立刻暴露）——
    const shell = await page.evaluate(() => {
      const header = document.querySelector(".toon-header");
      const brand = document.querySelector(".toon-brand");
      const main = document.querySelector(".toon-main");
      const g = (el) => (el ? getComputedStyle(el) : null);
      const hs = g(header);
      const bs = g(brand);
      const ms = g(main);
      return {
        headerBg: hs ? hs.backgroundColor : null,
        headerColor: hs ? hs.color : null,
        brandBg: bs ? bs.backgroundColor : null,
        brandShadow: bs ? bs.boxShadow : null,
        mainBg: ms ? ms.backgroundColor : null,
        mainImage: ms ? ms.backgroundImage : null,
        bodyBg: getComputedStyle(document.body).backgroundColor,
      };
    });

    check(
      shell.headerBg === INK,
      "顶栏 = 墨底（漫画页眉黑标题带）",
      `header bg=${shell.headerBg}`,
    );
    check(
      shell.headerColor === PAPER,
      "顶栏文字 = 纸色（--toon-on-ink）",
      `header color=${shell.headerColor}`,
    );
    check(
      shell.brandBg === PRIMARY,
      "品牌块 = 主色贴纸（--toon-primary）",
      `brand bg=${shell.brandBg}`,
    );

    const brandShadow = (shell.brandShadow || "").match(
      /(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px/,
    );
    check(
      !!brandShadow && parseFloat(brandShadow[1]) !== 0 && parseFloat(brandShadow[3]) === 0,
      "品牌块硬投影 = 实心偏移、blur = 0（贴纸感，非柔和阴影）",
      `shadow=${shell.brandShadow}`,
    );

    check(
      shell.mainBg === PAPER && (shell.mainImage || "").includes("radial-gradient"),
      "画布 = 纸底 + 半调网点（radial-gradient）",
      `main bg=${shell.mainBg} image=${(shell.mainImage || "").slice(0, 40)}`,
    );

    // —— 逐路由巡检 ——
    const perRoute = [];
    for (const route of ROUTES) {
      const before = errs.length;
      await page.evaluate((h) => {
        location.hash = h;
      }, route.hash);
      await page.waitForFunction(
        () => {
          const main = document.querySelector("main");
          return main && main.children.length > 0;
        },
        null,
        { timeout: 15000 },
      );
      await page.waitForTimeout(450);
      const sample = await page.evaluate(SAMPLE);
      perRoute.push({ route: route.name, sample, newErrors: errs.length - before });

      check(sample.found && sample.inkCount > 0, `${route.name}页存在墨线元素（2px/4px 墨色边框）`, `墨线元素=${sample.inkCount}`);
      check(sample.radiusViolations === 0, `${route.name}页墨线元素圆角归零（漫画直角）`, `带圆角=${sample.radiusViolations}`);
      check(sample.boldCount > 0, `${route.name}页有粗标题（font-weight ≥ 700）`, `粗体元素=${sample.boldCount}`);
      check(errs.length === before, `${route.name}页 0 控制台错误`, errs.slice(before).slice(0, 2).join(" | "));
    }

    // —— 硬投影抽查：至少一处墨线元素的投影必须是实心偏移、无模糊 ——
    const shadows = perRoute.flatMap((r) => r.sample.shadowSamples || []);
    const solid = shadows.filter((s) => parseFloat(s.offsetX) !== 0 && parseFloat(s.blur) === 0);
    check(
      shadows.length > 0 && solid.length === shadows.length,
      "全部墨线元素的硬投影 = 实心偏移、blur = 0",
      `投影样本=${shadows.length} 实心=${solid.length}`,
    );

    check(errs.length === 0, "全程 0 控制台错误", errs.slice(0, 3).join(" | "));

    console.log("美漫 3 渲 2 · 2D 界面验收探针\n");
    for (const r of perRoute) {
      console.log(
        `  ${r.route}页: 墨线元素=${r.sample.inkCount}  粗体=${r.sample.boldCount}  带圆角=${r.sample.radiusViolations}`,
      );
    }
    console.log("");
    for (const r of results) {
      console.log(`  ${r.ok ? "✓" : "✗"} ${r.label}${r.detail ? `  — ${r.detail}` : ""}`);
    }
    if (errs.length) {
      console.log("\n控制台错误:");
      for (const e of [...new Set(errs)].slice(0, 8)) console.log(`  ${e}`);
    }
    console.log(failed === 0 ? "\n探针结论: 全部通过" : `\n探针结论: ${failed} 项失败`);
  } finally {
    await browser.close();
    server.close();
  }

  process.exit(failed === 0 ? 0 : 1);
}

main().catch((e) => {
  console.error(`探针异常: ${e && e.message ? e.message : e}`);
  process.exit(1);
});
