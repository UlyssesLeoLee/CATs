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
  <header>
    <span class="brand">CATs</span>
    <nav>
      <a href="#/projects">项目</a>
      <a href="#/translate">翻译</a>
      <a href="#/tasks">任务</a>
      <a href="#/tm">TM</a>
      <a href="#/glossary">术语</a>
      <a href="#/login">登录</a>
    </nav>
    {#if !runtimeMode.isTauri()}
      <span class="badge-web" title="静态预览 — 无 Tauri runtime, 命令走 mock">
        web preview
      </span>
    {/if}
  </header>

  <main>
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
  .cats-shell {
    display: flex;
    flex-direction: column;
    height: 100vh;
    font-family: -apple-system, "Segoe UI", "PingFang SC", sans-serif;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 1rem;
    height: 48px;
    background: #0f172a;
    color: #e2e8f0;
  }
  .brand {
    font-weight: 700;
    letter-spacing: 0.05em;
  }
  nav {
    display: flex;
    gap: 1rem;
  }
  nav a {
    color: #cbd5e1;
    text-decoration: none;
  }
  nav a:hover {
    color: #fff;
  }
  .badge-web {
    margin-left: auto;
    background: #f59e0b;
    color: #0f172a;
    font-size: 0.7rem;
    padding: 0.15rem 0.5rem;
    border-radius: 3px;
    font-weight: 600;
    letter-spacing: 0.05em;
  }
  main {
    flex: 1;
    overflow: auto;
    background: #f8fafc;
  }
</style>