// CATs 桌面客户端 — Svelte 5 入口
//
// 引用: doc/02-基础设计/技术选型/CATs_技术基线_v1.0.md §1
//
// MVP 阶段使用自写轻量 hash router (避免引入 SvelteKit 的复杂度)。
// 路由表:
//   #/login        — 登录
//   #/translate    — 翻译工作台
//   #/projects     — 项目列表 + 新建

import { mount } from "svelte";
import App from "./App.svelte";
// 美漫 3 渲 2 的设计 Token（全局唯一出处；规格见 UI/UX 设计书 §2.5 / §7）
import "./lib/toon-tokens.css";
// 美漫 3 渲 2 的界面主题层（只放组合样式，颜色一律来自 --toon-*）
import "./lib/toon-theme.css";

const target = document.getElementById("app");
if (!target) {
  throw new Error("mount target #app not found");
}

// Svelte 5 的 mount() 要求 props 字段（缺它 svelte-check 报错）——App 无必填 props, 故传空对象。
const app = mount(App, { target, props: {} });
export default app;