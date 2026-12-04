#!/usr/bin/env node
/**
 * apps/cats-client/tools/probe-3d.mjs — 美漫 3 渲 2 的 3D 视口验收探针
 *
 * 为什么要探针而不是靠肉眼:
 *   「3D 视口看起来有东西」不等于「它按 3渲2 的规格渲染」。
 *   本探针把规格翻译成**可判定的断言**:
 *     · 场景真的有对象（不是空画布）
 *     · 画布真的画出了东西（非透明像素）
 *     · **描边真的存在** —— 高不透明度的墨线像素（网格线 alpha 只有 0.16，靠 alpha 区分）
 *     · 漫画分格边框真的是 4px 墨线
 *     · 网点背景真的是 radial-gradient
 *     · 色阶是**离散的**（量化色数有上限），不是连续渐变
 *     · 轨道交互真的改变画面
 *     · **示例数据有诚实标注**（界面上写着「示例数据 · 非真实项目」）
 *
 * 用法: node apps/cats-client/tools/probe-3d.mjs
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

/** 静态服务（只服务 dist） */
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

async function main() {
  if (!existsSync(join(DIST, "index.html"))) {
    console.error("✗ dist/index.html 不存在 —— 先跑 npm run build");
    process.exit(1);
  }

  const port = 39117;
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
    await page.goto(`http://127.0.0.1:${port}/#/projects`, { waitUntil: "load" });
    // 视口挂载完成
    await page.waitForSelector('.toon-viewport[data-ready="1"]', { timeout: 20000 });

    // Web 预览下后端未连接 ⇒ 数据为空 ⇒ 需要切到示例空间才能看到可渲染内容
    const toggle = page.locator('[data-testid="toon-sample-toggle"]');
    if (await toggle.count()) {
      await toggle.first().click();
      await page.waitForFunction(
        () => {
          const el = document.querySelector(".toon-viewport");
          return el && Number(el.getAttribute("data-objects") || "0") > 0;
        },
        null,
        { timeout: 10000 },
      );
    }
    await page.waitForTimeout(900); // 让若干帧渲染完成

    const state = await page.evaluate(() => {
      const host = document.querySelector(".toon-viewport");
      const canvas = document.querySelector('[data-testid="toon-canvas"]');
      const cs = getComputedStyle(host);
      const badge = document.querySelector(".sample-badge");
      const badgeVisible = badge
        ? getComputedStyle(badge).display !== "none" &&
          badge.getBoundingClientRect().width > 0 &&
          badge.getBoundingClientRect().height > 0
        : false;

      // 把 WebGL 画布画进 2D 画布读像素（preserveDrawingBuffer: true 才有内容）
      const off = document.createElement("canvas");
      off.width = canvas.width;
      off.height = canvas.height;
      const ctx = off.getContext("2d");
      ctx.drawImage(canvas, 0, 0);
      const px = ctx.getImageData(0, 0, off.width, off.height).data;

      let nonTransparent = 0;
      let opaqueInk = 0;
      const colors = new Set();
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i];
        const g = px[i + 1];
        const b = px[i + 2];
        const a = px[i + 3];
        if (a > 10) {
          nonTransparent += 1;
          colors.add((r << 16) | (g << 8) | b);
          // 墨线 #101014：高不透明度 + 接近墨色。
          // 网格线也是墨色但 alpha 只有 0.16（约 41），靠 alpha 阈值区分。
          if (a >= 200 && Math.abs(r - 16) < 26 && Math.abs(g - 16) < 26 && Math.abs(b - 20) < 30) {
            opaqueInk += 1;
          }
        }
      }
      return {
        objects: Number(host.getAttribute("data-objects") || "0"),
        mode: host.getAttribute("data-mode"),
        borderWidth: cs.borderTopWidth,
        borderColor: cs.borderTopColor,
        backgroundImage: cs.backgroundImage,
        backgroundSize: cs.backgroundSize,
        badgeText: badge ? badge.textContent.trim() : null,
        badgeVisible,
        canvasW: canvas.width,
        canvasH: canvas.height,
        nonTransparent,
        opaqueInk,
        uniqueColors: colors.size,
      };
    });

    // —— 断言 ——
    check(state.objects > 0, "场景有可展示对象", `data-objects=${state.objects}`);
    check(state.nonTransparent > 5000, "画布真的画出了内容", `非透明像素=${state.nonTransparent}`);
    check(state.opaqueInk > 200, "粗黑描边存在（高不透明度墨线像素）", `墨线像素=${state.opaqueInk}`);
    check(
      state.borderWidth === "4px" && state.borderColor === "rgb(16, 16, 20)",
      "漫画分格边框 = 4px 墨线",
      `${state.borderWidth} / ${state.borderColor}`,
    );
    check(
      state.backgroundImage.includes("radial-gradient"),
      "半调网点背景（radial-gradient）",
      state.backgroundImage.slice(0, 80),
    );
    check(
      state.uniqueColors > 0 && state.uniqueColors < 12000,
      "色阶离散（量化色数在上限内，非连续渐变）",
      `唯一色=${state.uniqueColors}`,
    );
    check(
      state.badgeVisible && (state.badgeText || "").includes("示例数据"),
      "示例数据有诚实标注",
      `badge="${state.badgeText}" visible=${state.badgeVisible}`,
    );
    check(state.mode === "sample", "视口处于示例模式", `mode=${state.mode}`);

    // —— 轨道交互：拖拽后画面必须改变 ——
    const before = await page.evaluate(() => {
      const c = document.querySelector('[data-testid="toon-canvas"]');
      return c.toDataURL().length;
    });
    const box = await page.locator('[data-testid="toon-canvas"]').boundingBox();
    if (box) {
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width / 2 + 120, box.y + box.height / 2 + 40, { steps: 8 });
      await page.mouse.up();
      await page.waitForTimeout(500);
    }
    const after = await page.evaluate(() => {
      const c = document.querySelector('[data-testid="toon-canvas"]');
      return c.toDataURL().length;
    });
    check(before !== after, "轨道交互改变了画面", `拖拽前后 dataURL 长度 ${before} → ${after}`);

    check(errs.length === 0, "控制台 0 错误", errs.slice(0, 3).join(" | "));

    console.log("美漫 3 渲 2 · 3D 视口验收探针\n");
    console.log(`视口模式=${state.mode}  画布=${state.canvasW}x${state.canvasH}  对象=${state.objects}`);
    console.log(`像素: 非透明=${state.nonTransparent}  墨线=${state.opaqueInk}  唯一色=${state.uniqueColors}\n`);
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
