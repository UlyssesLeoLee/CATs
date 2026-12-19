<script lang="ts">
  import {
    dispatchTranslationTask,
    fetchTranslationLookup,
    runtimeMode,
    type TmMatch,
  } from "../lib/api";

  // MVP 默认项目 ID（前端只读 lookup；真实值由项目页路由参数传入）
  let projectId = $state("demo-project-001");
  let sourceText = $state("");
  let sourceLang = $state("zh");
  let targetLang = $state("en");

  let matches = $state<TmMatch[]>([]);
  let busy = $state(false);
  let errorMsg = $state<string | null>(null);
  let fromCache = $state(false);

  // 切片 D: 派发任务状态
  let dispatchBusy = $state(false);
  let dispatchInfo = $state<string | null>(null);

  // 切片 D: 标签保护 (placeholder / inline tag 静态检测)
  // 检测规则 (per OFCAT F5 + i18next ICU MessageFormat):
  //   {var}                  - simple placeholder
  //   {var, plural, ...}     - ICU plural
  //   {var, select, ...}     - ICU select
  //   <tag>...</tag>         - HTML-like
  //   [[var]]                - custom bracket
  //   %var% / $var           - sprintf / shell
  let detectedTags = $derived(detectInlineTags(sourceText));
  let hasProtectedTags = $derived(detectedTags.length > 0);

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
      });
      matches = r.matches;
      fromCache = r.from_cache;
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }

  async function doDispatch() {
    if (!sourceText.trim()) return;
    if (!confirm(`派发 ${sourceText.length} 字符为翻译任务?`)) return;
    dispatchBusy = true;
    dispatchInfo = null;
    errorMsg = null;
    try {
      // file_id 用 sourceText 的 SHA-like 短 hash (前端轻量)
      const fileId = simpleHash(sourceText).toString(16).padStart(8, "0");
      const r = await dispatchTranslationTask({
        project_id: projectId,
        file_id: fileId,
        media_type: "TEXT",
        source_text: sourceText,
      });
      dispatchInfo = `已派发 task_id=${r.task_id}, status=${r.status} — 去任务页追踪`;
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      dispatchBusy = false;
    }
  }

  function goTasks() {
    location.hash = "#/tasks";
  }

  function detectInlineTags(s: string): string[] {
    const out: string[] = [];
    // ICU / i18next placeholder
    const reIcu = /\{[a-zA-Z0-9_]+(?:,\s*(?:plural|select|number|date|time)\b[^}]*)?\}/g;
    for (const m of s.matchAll(reIcu)) out.push(m[0]);
    // HTML-like
    const reHtml = /<\/?[a-zA-Z][a-zA-Z0-9-]*>/g;
    for (const m of s.matchAll(reHtml)) out.push(m[0]);
    // Bracket placeholders
    const reBracket = /\[\[[a-zA-Z0-9_]+\]\]/g;
    for (const m of s.matchAll(reBracket)) out.push(m[0]);
    // sprintf
    const reSprintf = /%[sdif]/g;
    for (const m of s.matchAll(reSprintf)) out.push(m[0]);
    // shell
    const reShell = /\$\{[a-zA-Z_][a-zA-Z0-9_]*\}/g;
    for (const m of s.matchAll(reShell)) out.push(m[0]);
    return Array.from(new Set(out));
  }

  // 32-bit FNV-1a hash (前端轻量替代 crypto.subtle.digest)
  function simpleHash(s: string): number {
    let h = 0x811c9dc5;
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = (h * 0x01000193) >>> 0;
    }
    return h;
  }

  /**
   * 候选译文徽标 → 主题层状态修饰类。
   * 口径: EXACT(精确命中) 归 completed 语义, FUZZY(模糊命中) 归 qa(待复核) 语义。
   * 颜色不再由本页写死, 一律走 --toon-* 状态类 (toon-theme.css)。
   */
  function matchBadgeClass(isExact: boolean): string {
    return isExact ? "toon-badge--completed" : "toon-badge--qa";
  }
</script>

<section class="toon-page workbench">
  <!-- 左侧：源文编辑 -->
  <div class="toon-panel pane source">
    <h2 class="toon-heading">源文（{sourceLang}）</h2>
    <textarea class="toon-textarea" bind:value={sourceText} placeholder="输入待翻译文本…"></textarea>

    <!-- 切片 D: 标签保护提示 -->
    {#if hasProtectedTags}
      <div class="toon-notice tag-protection">
        <h3 class="toon-sub">🛡 标签保护 (F5)</h3>
        <p>检测到 {detectedTags.length} 处内联标签, 翻译时应保留原样:</p>
        <div class="tags">
          {#each detectedTags as t (t)}
            <code class="toon-code">{t}</code>
          {/each}
        </div>
      </div>
    {/if}

    <div class="meta">
      <label class="toon-label">项目 ID <input class="toon-input" bind:value={projectId} /></label>
      <label class="toon-label">源语 <input class="toon-input" bind:value={sourceLang} maxlength="8" /></label>
      <label class="toon-label">目标 <input class="toon-input" bind:value={targetLang} maxlength="8" /></label>
      <button class="toon-btn toon-btn--primary" onclick={doLookup} disabled={busy || !sourceText.trim()}>
        {busy ? "查询中…" : "查 TM"}
      </button>
    </div>

    <!-- 切片 D: 派发任务按钮 -->
    <div class="dispatch-row">
      <button
        class="toon-btn toon-btn--primary dispatch"
        onclick={doDispatch}
        disabled={dispatchBusy || !sourceText.trim()}
      >
        {dispatchBusy ? "派发中…" : "派发为翻译任务"}
      </button>
      {#if dispatchInfo}
        <p class="toon-notice toon-notice--good dispatch-info">
          ✅ {dispatchInfo}
          <button class="toon-link" onclick={goTasks}>→ 任务页</button>
        </p>
      {/if}
    </div>
  </div>

  <!-- 中间：候选译文 -->
  <div class="toon-panel toon-panel--cut pane candidates">
    <h2 class="toon-heading">候选译文（{targetLang}）</h2>
    {#if errorMsg}
      <p class="toon-error">{errorMsg}</p>
    {:else if matches.length === 0}
      <p class="toon-empty">尚未查询或无候选。</p>
    {:else}
      <ul class="toon-list">
        {#each matches as m, i (m.tm_id + i)}
          <li class="toon-card" class:exact={m.is_exact}>
            <div class="toon-meta src">{m.source_text}</div>
            <div class="tgt">{m.target_text}</div>
            <div class="toon-meta meta-line">
              <span>相似度 {(m.similarity * 100).toFixed(1)}%</span>
              <span class="toon-badge {matchBadgeClass(m.is_exact)}">
                {m.is_exact ? "EXACT" : "FUZZY"}
              </span>
            </div>
          </li>
        {/each}
      </ul>
      {#if fromCache}
        <p class="toon-notice toon-notice--warn cache-note">⚠ 命中本地缓存（离线模式）</p>
      {/if}
    {/if}
  </div>

  <!-- 右侧：术语 / 标签 -->
  <div class="toon-panel pane hints">
    <h2 class="toon-heading">术语 / 标签</h2>
    <div class="toon-card hint-block">
      <h3 class="toon-sub">TM 命中</h3>
      <p class="toon-meta">{matches.length} 条候选 · <a class="toon-a" href="#/tm">→ 浏览 TM 页</a></p>
    </div>
    <div class="toon-card hint-block">
      <h3 class="toon-sub">标签保护</h3>
      <p class="toon-meta">
        {#if hasProtectedTags}
          🛡 已检测 {detectedTags.length} 处 (见左下方)
        {:else}
          当前源文无内联标签 (F5 MVP 静态检测)
        {/if}
      </p>
    </div>
    <div class="toon-card hint-block">
      <h3 class="toon-sub">术语库</h3>
      <p class="toon-meta"><a class="toon-a" href="#/glossary">→ 打开术语页</a></p>
    </div>
    <div class="toon-card hint-block">
      <h3 class="toon-sub">任务追踪</h3>
      <p class="toon-meta"><a class="toon-a" href="#/tasks">→ 任务列表</a></p>
    </div>
    {#if !runtimeMode.isTauri()}
      <div class="toon-card hint-block">
        <h3 class="toon-sub">运行时</h3>
        <p class="toon-meta">web preview · 派发功能不可用</p>
      </div>
    {/if}
  </div>
</section>

<style>
  /* 美漫 3 渲 2 —— 颜色一律来自 --toon-* token（规格见 UI/UX 设计书 §2.5 / §7.4）。
     本文件不出现任何字面色值 —— 门禁 tools/check-toon-usage.mjs 强制。
     本 <style> 只写布局（间距 / 网格 / 尺寸）；墨线、硬投影、底纹一律由主题层类提供。 */

  /* 三栏工作台：三块独立分格（各带墨线 + 硬投影），栏间留正常 gap */
  .workbench {
    display: grid;
    grid-template-columns: 1fr 1.4fr 1fr;
    gap: 1rem;
    height: 100%;
    box-sizing: border-box;
  }

  .pane {
    display: flex;
    flex-direction: column;
    min-height: 0;
    overflow: auto;
  }

  /* 源文输入区：撑满左栏（resize 保持原行为: 不可拖拽） */
  textarea {
    flex: 1;
    min-height: 6rem;
    resize: none;
  }

  /* 标签保护提示 */
  .tag-protection {
    margin-top: 0.75rem;
  }

  .tag-protection .toon-sub {
    margin: 0 0 0.3rem;
  }

  .tag-protection p {
    margin: 0 0 0.4rem;
  }

  .tags {
    display: flex;
    flex-wrap: wrap;
    gap: 0.3rem;
  }

  /* 元信息行：项目 / 源语 / 目标 / 查 TM */
  .meta {
    display: grid;
    grid-template-columns: 1fr 1fr 1fr auto;
    gap: 0.5rem;
    align-items: end;
    margin-top: 0.75rem;
  }

  /* 派发区：按钮通栏 + 墨线分隔 */
  .dispatch-row {
    margin-top: 0.5rem;
    padding-top: 0.5rem;
    border-top: var(--toon-line-width) solid var(--toon-ink);
  }

  .dispatch {
    width: 100%;
    justify-content: center;
  }

  .dispatch-info {
    margin: 0.4rem 0 0;
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }

  /* 候选译文条目：EXACT 用 success 语义色作底纹 + 边框（唯一的状态色特例） */
  li.exact {
    background: color-mix(in srgb, var(--toon-success) 16%, var(--toon-surface));
    border-color: var(--toon-success);
  }

  .src {
    margin-bottom: 0.25rem;
  }

  .tgt {
    font-size: 0.95rem;
    margin-bottom: 0.5rem;
  }

  .meta-line {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }

  .cache-note {
    margin-top: 0.5rem;
  }

  /* 术语 / 标签栏 */
  .hint-block {
    margin-bottom: 1rem;
  }

  .hint-block .toon-sub {
    margin: 0 0 0.4rem;
  }

  .hint-block p {
    margin: 0;
  }
</style>
