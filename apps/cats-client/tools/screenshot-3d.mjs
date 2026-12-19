#!/usr/bin/env node
/**
 * apps/cats-client/tools/screenshot-3d.mjs — 客户端截图工具
 *
 * 用途: 风格类改动**必须眼见为实** —— 探针能证明"墨线像素存在 / 色阶离散"，
 * 但"好不好看"要看图。本工具起一个静态服务、打开客户端、截图。
 *
 * 用法:
 *   node apps/cats-client/tools/screenshot-3d.mjs [输出路径] [路由]
 *   默认输出: <TEMP>/cats-toon3d.png
 *   默认路由: #/projects（唯一带 3D 视口的页面，会自动切到示例空间）
 *   例: node apps/cats-client/tools/screenshot-3d.mjs out.png "#/translate"
 */

import { chromium } from "playwright";
import { createServer } from "node:http";
import { readFileSync, existsSync, statSync } from "node:fs";
import { join, extname, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "..");
const DIST = join(ROOT, "dist");
const OUT = process.argv[2] || join(process.env.TEMP, "cats-toon3d.png");
const ROUTE = process.argv[3] || "#/projects";

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".json": "application/json; charset=utf-8",
};

if (!existsSync(join(DIST, "index.html"))) {
  console.error("✗ dist/index.html 不存在 —— 先跑 npm run build");
  process.exit(1);
}

const server = createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, "http://localhost").pathname);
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

await new Promise((r) => server.listen(39119, "127.0.0.1", r));

const browser = await chromium.launch({
  channel: "chrome",
  args: ["--enable-unsafe-swiftshader"],
});
try {
  const page = await browser.newPage({ viewport: { width: 1500, height: 1050 } });
  await page.goto(`http://127.0.0.1:39119/${ROUTE}`, { waitUntil: "load" });
  // 只有项目页带 3D 视口，要等它 ready 才切示例空间
  const viewport = page.locator(".toon-viewport[data-ready='1']");
  if (await viewport.count()) {
    await page.waitForSelector('.toon-viewport[data-ready="1"]', { timeout: 20000 });
    const toggle = page.locator('[data-testid="toon-sample-toggle"]');
    if (await toggle.count()) {
      await toggle.first().click();
      await page.waitForTimeout(1500);
    }
  } else {
    await page.waitForTimeout(900);
  }
  await page.waitForTimeout(1200);
  await page.screenshot({ path: OUT });
  console.log(`screenshot -> ${OUT}`);
} finally {
  await browser.close();
  server.close();
}
