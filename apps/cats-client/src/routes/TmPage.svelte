<script lang="ts">
  import { onMount } from "svelte";
  import {
    fetchTranslationLookup,
    runtimeMode,
    type TmMatch,
  } from "../lib/api";

  // 表单
  let projectId = $state("demo-project-001");
  let sourceText = $state("");
  let sourceLang = $state("zh");
  let targetLang = $state("en");
  let threshold = $state(0.7);

  // 命中
  let matches = $state<TmMatch[]>([]);
  let busy = $state(false);
  let errorMsg = $state<string | null>(null);
  let fromCache = $state(false);
  let lastLookupAt = $state<string | null>(null);

  // 分桶: 100% (exact) / 模糊 / 无命中
  let exactMatches = $derived(matches.filter((m) => m.is_exact));
  let fuzzyMatches = $derived(
    matches.filter((m) => !m.is_exact && m.similarity >= threshold),
  );
  let belowThreshold = $derived(
    matches.filter((m) => !m.is_exact && m.similarity < threshold),
  );

  onMount(async () => {
    // 启动时如已有 sourceText 自动查
  });

  async function doLookup() {
    if (!sourceText.trim()) return;
    busy = true;
    errorMsg = null;
    try {
      const r = await fetchTranslationLookup({
        source: sourceText,
        project_id: projectId,
        source_lang: sourceLang,
        target_lang: targetLang,
        threshold,
      });
      matches = r.matches;
      fromCache = r.from_cache;
      lastLookupAt = new Date().toISOString().slice(11, 19);
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }

  /**
   * 相似度 → 徽标状态修饰类。
   * 组件内不写字面色值（门禁 tools/check-toon-usage.mjs 强制），
   * 因此这里返回**状态类名**而不是色值 —— 着色交给主题层 `.toon-badge` +
   * 修饰类统一处理（浅色底纹 + 2px 墨线 + 墨字）。
   *
   * 档位口径与设计书 §2.5.4 的状态语义一致:
   *   ≥ 0.95 → 完成（success） / ≥ 0.8 → 进行中（info）
   *   ≥ 0.6  → 待 QA（warning） / 其余 → 待处理（idle）
   */
  function simClass(sim: number): string {
    if (sim >= 0.95) return "toon-badge--completed";
    if (sim >= 0.8) return "toon-badge--in-progress";
    if (sim >= 0.6) return "toon-badge--qa";
    return "toon-badge--pending";
  }

  function applyToEditor(t: TmMatch) {
    // MVP: 把命中目标文本写回 sourceText 下方预览栏 (用户复制走)
    // 真接 TranslatePage 留 M2
    selectedTarget = t.target_text;
  }
  let selectedTarget = $state<string | null>(null);
</script>

<section class="toon-page">
  <header class="toon-bar">
    <h1 class="toon-title">TM 浏览 (切片 D)</h1>
    <div class="nav-links">
      <a class="toon-a" href="#/translate">翻译</a>
      <a class="toon-a" href="#/tasks">任务</a>
      <a class="toon-a" href="#/glossary">术语</a>
      <a class="toon-a" href="#/projects">项目</a>
    </div>
  </header>

  <p class="toon-notice tm-notice">
    ⓘ 当前实现: TM 匹配通过 <code class="toon-code">fetchTranslationLookup</code> → BFF
    <code class="toon-code">/v1/translate/lookup</code> (POST /v1/tasks dispatch 已可用, BFF
    未暴露 TM browse endpoint, 后端 M2 升级). 此页面复用 lookup 渲染 100% /
    模糊可视化, 选定条目暂存到 <strong>{runtimeMode.isTauri() ? "本地 SQLite 镜像" : "会话状态"}</strong>.
  </p>

  <div class="lookup-bar">
    <input class="toon-input grow" bind:value={projectId} placeholder="项目 ID" />
    <input class="toon-input lang" bind:value={sourceLang} maxlength="8" placeholder="源" />
    <input class="toon-input lang" bind:value={targetLang} maxlength="8" placeholder="目标" />
    <label class="thr">
      阈值
      <input
        class="toon-input thr-num"
        type="number"
        bind:value={threshold}
        min="0"
        max="1"
        step="0.05"
      />
    </label>
  </div>

  <textarea
    class="toon-textarea tm-source"
    bind:value={sourceText}
    placeholder="输入待查 TM 的源文本…"
    rows="3"
  ></textarea>
  <div class="action-row">
    <button
      class="toon-btn toon-btn--primary"
      onclick={doLookup}
      disabled={busy || !sourceText.trim()}
    >
      {busy ? "查询中…" : "查 TM"}
    </button>
    {#if lastLookupAt}
      <span class="toon-meta">最近查询 {lastLookupAt} · 命中 {matches.length} 条</span>
    {/if}
    {#if fromCache}
      <span class="toon-badge toon-badge--qa">⚠ 命中本地缓存</span>
    {/if}
  </div>

  {#if errorMsg}
    <p class="toon-error">{errorMsg}</p>
  {/if}

  <!-- 100% 命中 -->
  <section class="bucket">
    <h2 class="toon-heading">100% 命中 (exact) — {exactMatches.length}</h2>
    {#if exactMatches.length === 0}
      <p class="toon-empty">无</p>
    {:else}
      <ul class="toon-list">
        {#each exactMatches as m (m.tm_id)}
          <li class="toon-card card exact">
            <div class="src">{m.source_text}</div>
            <div class="tgt">{m.target_text}</div>
            <div class="meta-line">
              <span class="toon-badge {simClass(m.similarity)}">
                相似度 {(m.similarity * 100).toFixed(1)}%
              </span>
              <button
                class="toon-btn toon-btn--sm toon-btn--primary"
                onclick={() => applyToEditor(m)}
              >
                选用
              </button>
            </div>
          </li>
        {/each}
      </ul>
    {/if}
  </section>

  <!-- 模糊命中 -->
  <section class="bucket">
    <h2 class="toon-heading">模糊命中 (≥ {(threshold * 100).toFixed(0)}%) — {fuzzyMatches.length}</h2>
    {#if fuzzyMatches.length === 0}
      <p class="toon-empty">无</p>
    {:else}
      <ul class="toon-list">
        {#each fuzzyMatches as m (m.tm_id)}
          <li class="toon-card card fuzzy">
            <div class="src">{m.source_text}</div>
            <div class="tgt">{m.target_text}</div>
            <div class="meta-line">
              <span class="toon-badge {simClass(m.similarity)}">
                {(m.similarity * 100).toFixed(1)}%
              </span>
              <button
                class="toon-btn toon-btn--sm toon-btn--primary"
                onclick={() => applyToEditor(m)}
              >
                选用
              </button>
            </div>
          </li>
        {/each}
      </ul>
    {/if}
  </section>

  <!-- 低于阈值 -->
  {#if belowThreshold.length > 0}
    <section class="bucket dim">
      <h2 class="toon-heading">低于阈值 (低于 {(threshold * 100).toFixed(0)}%) — {belowThreshold.length}</h2>
      <ul class="toon-list cards compact">
        {#each belowThreshold.slice(0, 5) as m (m.tm_id)}
          <li class="toon-card card">
            <div class="src">{m.source_text}</div>
            <div class="tgt">{m.target_text}</div>
            <span class="toon-badge {simClass(m.similarity)}">
              {(m.similarity * 100).toFixed(1)}%
            </span>
          </li>
        {/each}
      </ul>
      {#if belowThreshold.length > 5}
        <p class="toon-empty">… 还有 {belowThreshold.length - 5} 条</p>
      {/if}
    </section>
  {/if}

  {#if selectedTarget}
    <aside class="toon-notice toon-notice--good selected">
      <h3 class="toon-sub">已选用译文</h3>
      <p>{selectedTarget}</p>
      <button class="toon-btn toon-btn--sm" onclick={() => (selectedTarget = null)}>
        清空
      </button>
    </aside>
  {/if}
</section>

<style>
  /* 美漫 3 渲 2 —— 颜色一律来自 --toon-* token（规格见 UI/UX 设计书 §2.5 / §7.4）。
     本文件不出现任何字面色值 —— 门禁 tools/check-toon-usage.mjs 强制。
     私有样式只做布局（间距 / 网格 / 尺寸）；墨线、硬投影、直角一律由主题层提供。 */

  .nav-links {
    display: flex;
    gap: 1rem;
    font-size: 0.85rem;
  }

  .tm-notice {
    margin: 0 0 1rem 0;
  }

  .lookup-bar {
    display: grid;
    grid-template-columns: 2fr 1fr 1fr auto;
    gap: 0.5rem;
    margin-bottom: 0.75rem;
  }

  .grow,
  .lang,
  .thr-num {
    box-sizing: border-box;
    min-width: 0;
  }

  /* 阈值 = 横排 label（不是竖排），故不用主题层的 .toon-label */
  .thr {
    display: flex;
    align-items: center;
    gap: 0.3rem;
    font-size: 0.8rem;
    font-weight: 700;
    color: var(--toon-text-muted);
  }

  .thr-num {
    width: 4.5rem;
  }

  .tm-source {
    display: block;
    width: 100%;
    box-sizing: border-box;
  }

  .action-row {
    display: flex;
    align-items: center;
    gap: 1rem;
    flex-wrap: wrap;
    margin: 0.75rem 0;
  }

  .bucket {
    margin-top: 1.5rem;
  }

  /* 低于阈值区块 = 次要信息，标题走 muted 墨色（仍落在 surface 上 ≥ 5:1） */
  .bucket.dim .toon-heading {
    color: var(--toon-text-muted);
  }

  .cards.compact {
    gap: 0.25rem;
  }

  .cards.compact .card {
    padding: 0.4rem 0.6rem;
    display: grid;
    grid-template-columns: 1fr 1fr auto;
    gap: 0.5rem;
    align-items: center;
  }

  /* 命中底纹：饱和色必须先与 surface 混出浅色底，文字仍用墨色（≥ 5:1） */
  .card.exact {
    background: color-mix(in srgb, var(--toon-success) 16%, var(--toon-surface));
  }

  .card.fuzzy {
    background: color-mix(in srgb, var(--toon-warning) 16%, var(--toon-surface));
  }

  .src {
    font-size: 0.8rem;
    color: var(--toon-text-muted);
  }

  .tgt {
    font-size: 0.95rem;
    color: var(--toon-text);
    margin: 0.25rem 0;
  }

  .cards.compact .tgt {
    margin: 0;
  }

  .meta-line {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 0.4rem;
  }

  .selected {
    margin-top: 1.5rem;
  }

  .selected .toon-sub {
    margin: 0 0 0.5rem 0;
  }

  .selected p {
    margin: 0 0 0.6rem 0;
    font-size: 1rem;
  }
</style>
