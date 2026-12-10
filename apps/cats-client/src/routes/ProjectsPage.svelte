<script lang="ts">
  import { onMount } from "svelte";
  import {
    createProject,
    getOfflineStatus,
    listLocalGlossaryEntries,
    listLocalTasks,
    listProjects,
    syncOfflineQueue,
    type LocalGlossaryEntry,
    type LocalTask,
    type OfflineStatus,
    type Project,
  } from "../lib/api";
  import { navigate } from "../lib/router.svelte";
  import ToonViewport from "../lib/ToonViewport.svelte";
  import { SAMPLE_SPACE } from "../lib/space3d";

  let projects = $state<Project[]>([]);
  let tasks = $state<LocalTask[]>([]);
  let terms = $state<LocalGlossaryEntry[]>([]);
  let status = $state<OfflineStatus | null>(null);
  let busy = $state(false);
  let errorMsg = $state<string | null>(null);

  // 3D 空间视口的数据源: live = 真实 API；sample = 示例数据（界面必须标注）
  let spaceMode = $state<"live" | "sample">("live");
  let liveHasData = $state(false);

  // 创建项目表单
  let newName = $state("");
  let newSource = $state("zh");
  let newTarget = $state("en");

  onMount(async () => {
    await refresh();
  });

  async function refresh() {
    busy = true;
    errorMsg = null;
    try {
      const [list, st, t, g] = await Promise.all([
        listProjects(),
        getOfflineStatus(),
        listLocalTasks({ limit: 200 }),
        listLocalGlossaryEntries({ limit: 200 }),
      ]);
      projects = list.projects;
      tasks = t.tasks ?? [];
      terms = g.entries ?? [];
      liveHasData = projects.length > 0 || tasks.length > 0 || terms.length > 0;
      if (liveHasData && spaceMode === "sample") spaceMode = "live";
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }

  async function submitCreate(e: SubmitEvent) {
    e.preventDefault();
    if (!newName.trim()) return;
    busy = true;
    errorMsg = null;
    try {
      if (status && !status.online) {
        // 离线 → 走队列
        const { enqueueOfflineAction } = await import("../lib/api");
        await enqueueOfflineAction({
          action_type: "create_project",
          payload: {
            name: newName,
            source_lang: newSource,
            target_lang: newTarget,
          },
        });
      } else {
        await createProject({
          name: newName,
          source_lang: newSource,
          target_lang: newTarget,
        });
      }
      newName = "";
      await refresh();
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }

  async function doSync() {
    busy = true;
    try {
      const r = await syncOfflineQueue();
      errorMsg = `同步完成: ${r.succeeded}/${r.total} 成功, ${r.failed} 失败`;
      await refresh();
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }

  function openTranslate(project: Project) {
    // MVP: 跳到翻译页 + 把项目名带到 URL query
    // 只调 navigate（它自己写 hash 并触发 hashchange）—— 不要再先写 location.hash
    // 再调 navigate，那会把 query 覆盖掉。
    navigate("translate", `project_id=${encodeURIComponent(project.id)}`);
  }
</script>

<section class="toon-page">
  <div class="toon-bar">
    <h1 class="toon-title">项目</h1>
    <button class="toon-btn" onclick={refresh} disabled={busy}>刷新</button>
  </div>

  {#if status}
    <div class="toon-notice" class:notice-warn={!status.online}>
      <span class="toon-badge" class:toon-badge--completed={status.online} class:toon-badge--qa={!status.online}>
        {status.online ? "在线" : "离线"}
      </span>
      <span>队列: {status.queue_length} 条</span>
      {#if status.queue_length > 0}
        <button class="toon-btn toon-btn--sm" onclick={doSync} disabled={busy}>同步队列</button>
      {/if}
      {#if status.last_sync_at}
        <span class="toon-meta">上次同步: {status.last_sync_at}</span>
      {/if}
    </div>
  {/if}

  {#if errorMsg}
    <p class="toon-error">{errorMsg}</p>
  {/if}

  <div class="space">
    <ToonViewport
      projects={spaceMode === "sample" ? SAMPLE_SPACE.projects : projects}
      tasks={spaceMode === "sample" ? SAMPLE_SPACE.tasks : tasks}
      terms={spaceMode === "sample" ? SAMPLE_SPACE.terms : terms}
      mode={spaceMode}
    />
    {#if !liveHasData}
      <button
        class="toon-btn toon-btn--accent sample-toggle"
        data-testid="toon-sample-toggle"
        onclick={() => (spaceMode = spaceMode === "sample" ? "live" : "sample")}
      >
        {spaceMode === "sample" ? "看真实数据" : "看示例空间"}
      </button>
    {/if}
  </div>

  <div class="grid">
    <div class="toon-panel">
      <h2 class="toon-heading">项目列表（{projects.length}）</h2>
      {#if projects.length === 0}
        <p class="toon-empty">尚未创建项目</p>
      {:else}
        <ul class="toon-list">
          {#each projects as p (p.id)}
            <li>
              <button class="toon-row" onclick={() => openTranslate(p)}>
                <strong>{p.name}</strong>
                <span class="toon-meta">
                  {p.source_lang ?? "?"} → {p.target_lang ?? "?"}
                  {#if p.status}· <span class="toon-badge">{p.status}</span>{/if}
                </span>
              </button>
            </li>
          {/each}
        </ul>
      {/if}
    </div>

    <form class="toon-panel create" onsubmit={submitCreate}>
      <h2 class="toon-heading">新建项目</h2>
      <label class="toon-label">
        <span>名称</span>
        <input class="toon-input" bind:value={newName} required disabled={busy} />
      </label>
      <label class="toon-label">
        <span>源语 (BCP-47)</span>
        <input class="toon-input" bind:value={newSource} maxlength="8" disabled={busy} />
      </label>
      <label class="toon-label">
        <span>目标 (BCP-47)</span>
        <input class="toon-input" bind:value={newTarget} maxlength="8" disabled={busy} />
      </label>
      <button class="toon-btn toon-btn--primary" type="submit" disabled={busy || !newName.trim()}>
        {status && !status.online ? "入队" : "创建"}
      </button>
    </form>
  </div>
</section>

<style>
  /* 美漫 3 渲 2 —— 颜色一律来自 --toon-* token（规格见 UI/UX 设计书 §2.5 / §7.4）。
     本文件不出现任何字面色值 —— 门禁 tools/check-toon-usage.mjs 强制。 */
  .space {
    margin-bottom: 1.25rem;
  }

  .sample-toggle {
    margin-top: 0.6rem;
  }

  .notice-warn {
    background: color-mix(in srgb, var(--toon-warning) 20%, var(--toon-surface));
  }

  .grid {
    display: grid;
    grid-template-columns: 2fr 1fr;
    gap: 1.5rem;
    align-items: start;
  }

  .create {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }
</style>
