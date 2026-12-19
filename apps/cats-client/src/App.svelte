<script lang="ts">
  import { onMount } from "svelte";
  import { route } from "./lib/router.svelte";
  import { runtimeMode } from "./lib/api";
  import LoginPage from "./routes/LoginPage.svelte";
  import TranslatePage from "./routes/TranslatePage.svelte";
  import ProjectsPage from "./routes/ProjectsPage.svelte";
  // 切片 D (ULYS-154) 新增页面
  import GlossaryPage from "./routes/GlossaryPage.svelte";
  import TmPage from "./routes/TmPage.svelte";
  import TasksPage from "./routes/TasksPage.svelte";

  // children 可选: App 内部按路由自行渲染页面, children 并不被使用。
  // 给它默认值 → $$ComponentProps 里它是可选的, mount(App, {target, props:{}}) 才成立
  // (Svelte 5 的 mount() 要求 props 字段, 且必填 prop 不能传空对象)。
  let { children = undefined }: { children?: unknown } = $props();

  // 本地 $state + $effect: hashchange → 写入 routeName, 模板读 routeName.
  // 备用保险: navVersion 计数, 每次 hashchange ++ 用于 {#key} 强制重渲,
  // 兜底 Svelte 5 production build 下 $state→{#if} reactive 漂移的极端情况.
  let routeName = $state<string>("login");
  let navVersion = $state(0);

  onMount(() => {
    const update = () => {
      const cleaned = location.hash.startsWith("#")
        ? location.hash.slice(1)
        : location.hash;
      const [path] = cleaned.split("?");
      // 归一化: hash 路由是 "#/projects" → 去掉 # 得 "/projects" → 必须再去掉前导 "/"
      // 才等于路由名 "projects"。
      // 漏掉这一步的后果: routeName 恒为 "/projects", 模板里的 `routeName === "projects"`
      // 永远不成立 → 点任何菜单都落回 LoginPage（客户端导航整体失效）。
      const name = path.replace(/^\/+/, "") || "login";
      // query 在 hash 之后（"#/translate?project_id=xxx"）—— 必须从 hash 里取,
      // 页面（TranslatePage 等）靠 route.current.params 读它。
      const qIdx = path.indexOf("?");
      const query = qIdx >= 0 ? path.slice(qIdx + 1) : "";
      routeName = name;
      navVersion += 1;
      route.current = {
        name,
        params: new URLSearchParams(query),
      };
    };
    window.addEventListener("hashchange", update);
    update(); // 初始化
    return () => window.removeEventListener("hashchange", update);
  });
</script>

<div class="cats-shell">
  <header class="toon-header">
    <span class="toon-brand">CATs</span>
    <nav class="toon-nav">
      <a href="#/projects">项目</a>
      <a href="#/translate">翻译</a>
      <a href="#/tasks">任务</a>
      <a href="#/tm">TM</a>
      <a href="#/glossary">术语</a>
      <a href="#/login">登录</a>
    </nav>
    {#if !runtimeMode.isTauri()}
      <span class="toon-sticker" title="静态预览 — 无 Tauri runtime, 命令走 mock">
        web preview
      </span>
    {/if}
  </header>

  <main class="toon-main toon-paper">
    {#key navVersion}
      {#if routeName === "translate"}
        <TranslatePage />
      {:else if routeName === "projects"}
        <ProjectsPage />
      {:else if routeName === "tasks"}
        <TasksPage />
      {:else if routeName === "tm"}
        <TmPage />
      {:else if routeName === "glossary"}
        <GlossaryPage />
      {:else}
        <LoginPage />
      {/if}
    {/key}
  </main>
</div>

<style>
  /* 美漫 3 渲 2 的应用外壳。
     颜色一律来自 --toon-* token（规格见 UI/UX 设计书 §2.5 / §7.4），
     本文件不出现任何字面色值 —— 门禁 tools/check-toon-usage.mjs 强制。 */
  .cats-shell {
    display: flex;
    flex-direction: column;
    height: 100vh;
  }

  /* 顶栏 = 漫画页眉的黑色标题带 */
  .toon-header {
    display: flex;
    align-items: center;
    gap: 1.25rem;
    height: 56px;
    padding: 0 1rem;
    background: var(--toon-ink);
    color: var(--toon-on-ink);
    border-bottom: var(--toon-panel-border) solid var(--toon-ink);
  }

  /* 品牌块 = 贴在黑底上的主色贴纸，带硬投影 */
  .toon-brand {
    font-size: 1.05rem;
    font-weight: 800;
    letter-spacing: 0.18em;
    color: var(--toon-on-fill);
    background: var(--toon-primary);
    padding: 0.15rem 0.55rem;
    border: var(--toon-line-width) solid var(--toon-on-ink);
    box-shadow:
      calc(var(--toon-shadow-offset) * 0.75) calc(var(--toon-shadow-offset) * 0.75) 0
        var(--toon-warning);
  }

  .toon-nav {
    display: flex;
    gap: 0.35rem;
  }

  .toon-nav a {
    color: var(--toon-on-ink);
    text-decoration: none;
    font-size: 0.85rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    padding: 0.2rem 0.5rem;
    border: var(--toon-line-width) solid transparent;
  }

  .toon-nav a:hover {
    border-color: var(--toon-on-ink);
    background: color-mix(in srgb, var(--toon-on-ink) 12%, transparent);
  }

  /* web preview 徽标 = 斜贴的警示色贴纸 */
  .toon-sticker {
    margin-left: auto;
    background: var(--toon-warning);
    color: var(--toon-text);
    border: var(--toon-line-width) solid var(--toon-ink);
    padding: 0.15rem 0.5rem;
    font-size: 0.7rem;
    font-weight: 800;
    letter-spacing: 0.08em;
    transform: rotate(-2deg);
    box-shadow:
      calc(var(--toon-shadow-offset) * 0.5) calc(var(--toon-shadow-offset) * 0.5) 0
        var(--toon-ink);
  }

  /* 画布 = 纸底 + 半调网点（随内容滚动） */
  .toon-main {
    flex: 1;
    overflow: auto;
  }
</style>
