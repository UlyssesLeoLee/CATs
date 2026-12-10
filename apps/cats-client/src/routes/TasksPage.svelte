<script lang="ts">
  import { onMount, onDestroy } from "svelte";
  import {
    listLocalTasks,
    listTaskEvents,
    runtimeMode,
    updateLocalTaskStatus,
    type LocalTask,
    type LocalTaskEvent,
  } from "../lib/api";

  // 列表
  let tasks = $state<LocalTask[]>([]);
  let busy = $state(false);
  let errorMsg = $state<string | null>(null);

  // 选中任务详情
  let selectedTaskId = $state<string | null>(null);
  let selectedEvents = $state<LocalTaskEvent[]>([]);
  let loadingEvents = $state(false);

  // 自动刷新: 每 5 秒拉一次本地任务列表 (SSE 真推送待 BFF 升级, 见 notice)
  let pollTimer: number | null = null;

  // 状态机: pending → running → completed / failed / cancelled
  const STATUS_FLOW = ["pending", "running", "completed", "failed", "cancelled"] as const;
  type Status = (typeof STATUS_FLOW)[number];

  /**
   * 状态 → 徽标修饰类。
   * 归一规则与设计书 §2.5.4 一致: failed / error / cancelled 归入 blocked(异常态),
   * 其余未知字面量归入 pending —— 不得把失败当成"还没开始"。
   */
  function statusClass(s: string): string {
    switch (s) {
      case "running":
      case "in_progress":
        return "toon-badge--in-progress";
      case "completed":
      case "succeeded":
        return "toon-badge--completed";
      case "failed":
      case "error":
      case "cancelled":
        return "toon-badge--blocked";
      case "qa_blocked":
        return "toon-badge--qa";
      default:
        return "toon-badge--pending";
    }
  }

  onMount(async () => {
    await refresh();
    pollTimer = window.setInterval(refresh, 5000);
  });

  onDestroy(() => {
    if (pollTimer !== null) window.clearInterval(pollTimer);
  });

  async function refresh() {
    busy = true;
    errorMsg = null;
    try {
      const r = await listLocalTasks({ limit: 100 });
      tasks = r.tasks;
      // 重新选中的任务详情
      if (selectedTaskId) {
        await loadEvents(selectedTaskId);
      }
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }

  async function loadEvents(taskId: string) {
    loadingEvents = true;
    try {
      const r = await listTaskEvents({ task_id: taskId });
      selectedEvents = r.events;
    } catch (e: unknown) {
      // 不覆盖主列表错误
      console.warn("listTaskEvents failed:", e);
    } finally {
      loadingEvents = false;
    }
  }

  function selectTask(t: LocalTask) {
    selectedTaskId = t.task_id;
    void loadEvents(t.task_id);
  }

  async function markStatus(taskId: string, newStatus: Status) {
    try {
      await updateLocalTaskStatus({ task_id: taskId, new_status: newStatus });
      await refresh();
    } catch (e: unknown) {
      errorMsg = String(e);
    }
  }

  function truncate(s: string, n: number): string {
    return s.length > n ? s.slice(0, n) + "…" : s;
  }

  function parsePayload(json?: string | null): Record<string, unknown> | null {
    if (!json) return null;
    try {
      return JSON.parse(json);
    } catch {
      return null;
    }
  }
</script>

<section class="toon-page">
  <header class="toon-bar">
    <h1 class="toon-title">任务列表 (切片 D)</h1>
    <div class="nav-links">
      <a class="toon-a" href="#/translate">翻译</a>
      <a class="toon-a" href="#/tm">TM</a>
      <a class="toon-a" href="#/glossary">术语</a>
      <a class="toon-a" href="#/projects">项目</a>
    </div>
  </header>

  <p class="toon-notice">
    ⓘ 当前实现: <code class="toon-code">POST /v1/tasks</code> dispatch 成功后写入
    <strong>{runtimeMode.isTauri() ? "本地 SQLite" : "会话状态"}</strong>。
    真 SSE 推送由 task-service 提供, 但 BFF 未代理 (M2 范畴) — 进度靠本地
    5 秒轮询 + 手动 <code class="toon-code">markStatus</code> 模拟. 等 BFF 升级后自动接入.
  </p>

  {#if errorMsg}
    <p class="toon-error">{errorMsg}</p>
  {/if}

  <div class="grid">
    <!-- 左: 任务列表 -->
    <div class="toon-panel task-list">
      <div class="list-header">
        <h2 class="toon-heading">已派发 ({tasks.length})</h2>
        <button class="toon-btn toon-btn--sm" onclick={refresh} disabled={busy}>
          {busy ? "…" : "刷新"}
        </button>
      </div>
      {#if tasks.length === 0}
        <p class="toon-empty">尚未派发任何任务 — 去 <a class="toon-a" href="#/translate">翻译页</a> 发起</p>
      {:else}
        <ul class="toon-list">
          {#each tasks as t (t.task_id)}
            <li>
              <button
                class="toon-row"
                class:toon-row--active={selectedTaskId === t.task_id}
                onclick={() => selectTask(t)}
              >
                <div class="row-1">
                  <span class="toon-badge {statusClass(t.status)}">
                    {t.status}
                  </span>
                  <code class="toon-code tid">{truncate(t.task_id, 12)}</code>
                </div>
                <div class="row-2">{truncate(t.source_text, 60)}</div>
                <div class="row-3">
                  <span>{truncate(t.project_id, 16)}</span>
                  <span class="toon-meta">{t.updated_at}</span>
                </div>
              </button>
            </li>
          {/each}
        </ul>
      {/if}
    </div>

    <!-- 右: 详情 + 事件流 -->
    <div class="toon-panel task-detail">
      {#if !selectedTaskId}
        <p class="toon-empty">点击左侧任务查看详情与事件流</p>
      {:else}
        {@const selected = tasks.find((t) => t.task_id === selectedTaskId)}
        {#if selected}
          <div class="detail-header">
            <h2 class="toon-heading">任务详情</h2>
            <code class="toon-code">{selected.task_id}</code>
          </div>
          <dl>
            <dt>状态</dt>
            <dd>
              <span class="toon-badge {statusClass(selected.status)}">
                {selected.status}
              </span>
            </dd>
            <dt>项目</dt>
            <dd><code class="toon-code">{selected.project_id}</code></dd>
            <dt>源文</dt>
            <dd class="src">{selected.source_text}</dd>
            {#if selected.target_text}
              <dt>译文</dt>
              <dd class="src">{selected.target_text}</dd>
            {/if}
            <dt>更新时间</dt>
            <dd>{selected.updated_at}</dd>
          </dl>

          <div class="actions">
            <span class="toon-meta label">手动推进状态:</span>
            {#each STATUS_FLOW as s (s)}
              <button
                class="toon-btn toon-btn--sm"
                disabled={selected.status === s}
                onclick={() => markStatus(selected.task_id, s)}
              >
                → {s}
              </button>
            {/each}
          </div>

          <h3 class="toon-sub">事件流 ({selectedEvents.length})</h3>
          {#if loadingEvents}
            <p class="toon-empty">载入事件…</p>
          {:else if selectedEvents.length === 0}
            <p class="toon-empty">无事件</p>
          {:else}
            <ol class="toon-list events">
              {#each selectedEvents as e (e.event_id)}
                {@const p = parsePayload(e.payload_json)}
                <li class="toon-card">
                  <span class="toon-badge {statusClass(e.event_type)}">
                    {e.event_type}
                  </span>
                  <span class="toon-meta ev-time">{e.recorded_at}</span>
                  {#if p}
                    <pre class="toon-pre ev-payload">{JSON.stringify(p, null, 2)}</pre>
                  {/if}
                </li>
              {/each}
            </ol>
          {/if}
        {/if}
      {/if}
    </div>
  </div>
</section>

<style>
  /* 美漫 3 渲 2 —— 颜色一律来自 --toon-* token（规格见 UI/UX 设计书 §2.5 / §7.4）。
     本文件不出现任何字面色值 —— 门禁 tools/check-toon-usage.mjs 强制。 */
  .nav-links {
    display: flex;
    gap: 1rem;
    font-size: 0.85rem;
  }

  .grid {
    display: grid;
    grid-template-columns: 1fr 1.5fr;
    gap: 1.5rem;
    align-items: start;
  }

  .list-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 0.6rem;
  }

  .list-header .toon-heading {
    margin: 0;
  }

  .row-1 {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.25rem;
  }

  .row-2 {
    font-size: 0.85rem;
    color: var(--toon-text);
    margin-bottom: 0.25rem;
  }

  .row-3 {
    display: flex;
    justify-content: space-between;
    font-size: 0.75rem;
    color: var(--toon-text-muted);
  }

  .detail-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 0.6rem;
  }

  .detail-header .toon-heading {
    margin: 0;
  }

  dl {
    display: grid;
    grid-template-columns: 6rem 1fr;
    gap: 0.5rem 0.75rem;
    font-size: 0.85rem;
    margin: 0;
  }

  dt {
    color: var(--toon-text-muted);
    font-weight: 700;
  }

  dd {
    margin: 0;
    color: var(--toon-text);
  }

  .src {
    white-space: pre-wrap;
    background: var(--toon-surface-2);
    border: var(--toon-line-width) solid var(--toon-ink);
    border-radius: var(--toon-radius);
    padding: 0.5rem;
    font-family: ui-monospace, monospace;
    font-size: 0.82rem;
  }

  .actions {
    margin: 1rem 0;
    display: flex;
    align-items: center;
    gap: 0.4rem;
    flex-wrap: wrap;
  }

  .label {
    margin-right: 0.4rem;
  }

  .events {
    gap: 0.6rem;
  }

  .events li {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    align-items: flex-start;
  }

  .ev-payload {
    align-self: stretch;
  }
</style>
