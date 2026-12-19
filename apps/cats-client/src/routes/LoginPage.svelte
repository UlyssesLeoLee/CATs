<script lang="ts">
  import { authLogin } from "../lib/api";
  import { navigate } from "../lib/router.svelte";

  let username = $state("");
  let password = $state("");
  let busy = $state(false);
  let errorMsg = $state<string | null>(null);

  async function submit(e: SubmitEvent) {
    e.preventDefault();
    busy = true;
    errorMsg = null;
    try {
      await authLogin(username, password);
      navigate("projects");
    } catch (e: unknown) {
      errorMsg = String(e);
    } finally {
      busy = false;
    }
  }
</script>

<section class="login">
  <div class="toon-panel login-card toon-panel--cut">
    <p class="toon-kicker">CATs · 桌面客户端</p>
    <h1 class="toon-title">登录 CATs</h1>
    <p class="toon-meta login-hint">全媒体 AI 辅助翻译 SaaS 平台</p>

    <form onsubmit={submit}>
      <label class="toon-label">
        <span>用户名</span>
        <input class="toon-input" type="text" bind:value={username} required disabled={busy} />
      </label>
      <label class="toon-label">
        <span>密码</span>
        <input class="toon-input" type="password" bind:value={password} required disabled={busy} />
      </label>

      {#if errorMsg}
        <p class="toon-error">{errorMsg}</p>
      {/if}

      <button class="toon-btn toon-btn--primary" type="submit" disabled={busy}>
        {busy ? "登录中…" : "登录"}
      </button>
    </form>

    <p class="toon-meta login-footnote">
      MVP 客户端: 仅 JWT + refresh（OAuth/SSO 待 M1 阶段集成, per apps/cats-client/TODO.md）
    </p>
  </div>
</section>

<style>
  /* 美漫 3 渲 2 —— 颜色一律来自 --toon-* token（规格见 UI/UX 设计书 §2.5 / §7.4）。
     本文件不出现任何字面色值 —— 门禁 tools/check-toon-usage.mjs 强制。 */
  .login {
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 100%;
    padding: 2rem;
  }

  .login-card {
    width: 380px;
    padding: 1.75rem;
  }

  .login-hint {
    margin: 0.2rem 0 1.25rem;
  }

  form {
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .login-footnote {
    margin: 1.5rem 0 0;
  }
</style>
