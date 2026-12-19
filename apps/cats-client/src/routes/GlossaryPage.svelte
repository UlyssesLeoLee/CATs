<script lang="ts">
  import { onMount } from "svelte";
  import {
    addLocalGlossaryEntry,
    listLocalGlossaryEntries,
    runtimeMode,
    type LocalGlossaryEntry,
  } from "../lib/api";
  import { navigate } from "../lib/router.svelte";

  // 表单状态
  let sourceTerm = $state("");
  let targetTerm = $state("");
  let domain = $state("");
  let notes = $state("");
  let projectId = $state(""); // 可空 = 全局

  // 列表状态
  let entries = $state<LocalGlossaryEntry[]>([]);
  let busy = $state(false);
  let errorMsg = $state<string | null>(null);
  let infoMsg = $state<string | null>(null);

  // 后端未暴露状态: 客户端先把术语落到本地 SQLite, BFF / translation-core 升级后
  //   再批量同步 (per ULYS-154 §honest scope)
  const BACKEND_NOT_READY = !runtimeMode.isTauri() ? "web preview" : "本地 SQLite";

  onMount(async () => {
    await refresh();
  });

  async function refresh() {
    busy = true;
    errorMsg = null;
    try {
      const r = await listLocalGlossaryEntries({ limit: 100 });
      entries = r.entries;
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }

  async function submitAdd(e: SubmitEvent) {
    e.preventDefault();
    if (!sourceTerm.trim() || !targetTerm.trim()) return;
    busy = true;
    errorMsg = null;
    infoMsg = null;
    try {
      const r = await addLocalGlossaryEntry({
        source_term: sourceTerm.trim(),
        target_term: targetTerm.trim(),
        domain: domain.trim() || null,
        notes: notes.trim() || null,
        project_id: projectId.trim() || null,
      });
      infoMsg = `已添加: ${r.entry.source_term} → ${r.entry.target_term}`;
      // 清空表单 (保留 domain/notes 方便连续录入)
      sourceTerm = "";
      targetTerm = "";
      await refresh();
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }

  function sourceProjectLabel(e: LocalGlossaryEntry): string {
    return e.project_id ? `项目 ${e.project_id}` : "全局";
  }

  /**
   * 作用域 → 徽标状态类（主题层 .toon-badge 的修饰类）。
   * 徽标只返回**类名**，颜色一律由 .toon-badge--primary / --qa 决定，
   * 组件内不出现任何字面色值。
   */
  function scopeClass(e: LocalGlossaryEntry): string {
    return e.project_id ? "toon-badge--qa" : "toon-badge--primary";
  }
</script>

<section class="toon-page">
  <header class="toon-bar">
    <h1 class="toon-title">术语库</h1>
    <div class="nav-links">
      <a class="toon-a" href="#/translate">翻译</a>
      <a class="toon-a" href="#/tasks">任务</a>
      <a class="toon-a" href="#/tm">TM</a>
      <a class="toon-a" href="#/projects">项目</a>
    </div>
  </header>

  <p class="toon-notice notice">
    ⓘ 当前实现: 术语条目写入 <strong>{BACKEND_NOT_READY}</strong>。
    后端 BFF / translation-core 升级暴露 glossary browse 后,
    自动批量同步 (per 切片 D §honest scope)。
  </p>

  <div class="grid">
    <!-- 左: 新增表单 -->
    <form class="toon-panel add-form" onsubmit={submitAdd}>
      <h2 class="toon-heading">新增术语</h2>
      <label class="toon-label">
        <span>源术语 <em>*</em></span>
        <input class="toon-input" bind:value={sourceTerm} required disabled={busy} />
      </label>
      <label class="toon-label">
        <span>目标术语 <em>*</em></span>
        <input class="toon-input" bind:value={targetTerm} required disabled={busy} />
      </label>
      <label class="toon-label">
        <span>领域 (可选)</span>
        <input
          class="toon-input"
          bind:value={domain}
          placeholder="产品名 / 品牌 / 法律 / ..."
          disabled={busy}
        />
      </label>
      <label class="toon-label">
        <span>备注 (可选)</span>
        <textarea
          class="toon-textarea"
          bind:value={notes}
          rows="2"
          disabled={busy}
        ></textarea>
      </label>
      <label class="toon-label">
        <span>项目 ID (留空 = 全局)</span>
        <input class="toon-input" bind:value={projectId} disabled={busy} />
      </label>
      <button
        class="toon-btn toon-btn--primary"
        type="submit"
        disabled={busy || !sourceTerm.trim() || !targetTerm.trim()}
      >
        {busy ? "保存中…" : "保存"}
      </button>
    </form>

    <!-- 右: 列表 -->
    <div class="toon-panel">
      <div class="list-header">
        <h2 class="toon-heading">已有术语 ({entries.length})</h2>
        <button class="toon-btn toon-btn--sm" onclick={refresh} disabled={busy}>刷新</button>
      </div>

      {#if errorMsg}
        <p class="toon-error">{errorMsg}</p>
      {/if}
      {#if infoMsg}
        <p class="toon-notice toon-notice--good">{infoMsg}</p>
      {/if}

      {#if entries.length === 0}
        <p class="toon-empty">尚未录入任何术语</p>
      {:else}
        <table class="toon-table">
          <thead>
            <tr>
              <th>源</th>
              <th>目标</th>
              <th>领域</th>
              <th>作用域</th>
              <th>录入时间</th>
            </tr>
          </thead>
          <tbody>
            {#each entries as e (e.entry_id)}
              <tr>
                <td>{e.source_term}</td>
                <td>{e.target_term}</td>
                <td class="toon-meta">{e.domain ?? "—"}</td>
                <td>
                  <span class="toon-badge {scopeClass(e)}">
                    {sourceProjectLabel(e)}
                  </span>
                </td>
                <td class="toon-meta">{e.created_at}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/if}
    </div>
  </div>
</section>

<style>
  /* 美漫 3 渲 2 —— 颜色一律来自 --toon-* token（规格见 UI/UX 设计书 §2.5 / §7.4）。
     本文件不出现任何字面色值 —— 门禁 tools/check-toon-usage.mjs 强制。
     私有样式只做布局（间距 / 网格 / 尺寸），配色与墨线全走主题层类。 */

  .nav-links {
    display: flex;
    gap: 1rem;
    font-size: 0.85rem;
  }

  .notice {
    margin: 0 0 1rem;
  }

  .grid {
    display: grid;
    grid-template-columns: 1fr 1.6fr;
    gap: 1.5rem;
    align-items: start;
  }

  .add-form {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  .add-form .toon-heading {
    margin: 0;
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

  /* 必填星号 = 阻塞语义标记。
     用 --toon-danger-text（压暗变体，落在 surface 上 5.8:1）——
     原始 --toon-danger 作文字只有 4.37:1，达不到正文线（§2.5.2.1 对比度纪律）。 */
  label em {
    color: var(--toon-danger-text);
    font-style: normal;
  }
</style>
