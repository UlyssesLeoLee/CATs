// 客户端 API 封装 (通过 Tauri invoke 调 Rust command)
//
// 不在前端直接持有 reqwest, 所有 HTTP 经 Rust 端走 BFF。
//
// 运行时分支:
//   - Tauri 2.x desktop (window.__TAURI_INTERNALS__ 存在):
//       调 invoke() → Rust command → cats-bff → 微服务
//   - Web 浏览器 + 构建时注入 VITE_API_BASE (envoy 边缘公网 URL):
//       真 HTTP → envoy(jwt_authn) → 微服务 (per CATs_Web真后端链路_v1.0)
//   - Web 浏览器 (未注入 VITE_API_BASE 的静态预览):
//       返回 web-mode 模拟值, 让 LoginPage / ProjectsPage / TranslatePage
//       渲染出 "未连接后端" 的空状态, 不抛 ReferenceError.
//
// 引用: doc/02-基础设计/技术选型/CATs_技术基线_v1.0.md §1
//       doc/02-基础设计/技术选型/CATs_技术选型书_v2.0.md §ADR-15 (Web 控制台/BFF)

// 运行时检测 Tauri (避免静态 import 失败 — 该模块在 web 模式下根本不存在)
declare global {
  interface Window {
    __TAURI_INTERNALS__?: unknown;
  }
}

function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

// 模拟 invoke — 仅在 web 模式被调用, 不污染 Tauri 模式行为
async function webInvoke<T>(cmd: string, args?: unknown): Promise<T> {
  console.warn(
    `[cats-client] web-mode: Tauri runtime not detected, command "${cmd}" returns mock.`,
  );
  // 简单调度: 让每个命令返回类型安全的占位
  switch (cmd) {
    case "get_offline_status":
      return {
        online: false,
        queue_length: 0,
        last_sync_at: null,
        db_path: "(web preview, no local db)",
      } as unknown as T;
    case "list_projects":
      return { projects: [], total: 0 } as unknown as T;
    case "auth_login":
      throw new Error(
        "登录功能仅在 Tauri 桌面客户端可用 (per §ADR-15, 浏览器控制台请用 Next.js Web Console)",
      );
    case "fetch_translation_lookup":
      return { matches: [], from_cache: false } as unknown as T;
    // 切片 D (ULYS-154) web 模式占位
    case "dispatch_translation_task":
      throw new Error(
        "派发翻译任务仅在 Tauri 桌面客户端可用 (web preview 不连后端)",
      );
    case "list_local_tasks":
      return { tasks: [] } as unknown as T;
    case "update_local_task_status":
      return null as unknown as T;
    case "list_task_events":
      return { events: [] } as unknown as T;
    case "add_local_glossary_entry":
      throw new Error(
        "新增术语仅在 Tauri 桌面客户端可用 (本地 SQLite 不可用)",
      );
    case "list_local_glossary_entries":
      return { entries: [] } as unknown as T;
    case "create_project":
    case "enqueue_offline_action":
    case "sync_offline_queue":
      throw new Error(`web preview: command "${cmd}" requires Tauri runtime`);
    default:
      throw new Error(`unknown command: ${cmd}`);
  }
}

// 真实 invoke — 仅在 Tauri 模式被调用. 用 dynamic import 让 Rollup 在
// web 模式下完全不会尝试解析 @tauri-apps/api/core
let realInvokeCache: ((cmd: string, args?: unknown) => Promise<unknown>) | null =
  null;
async function realInvoke(cmd: string, args?: unknown): Promise<unknown> {
  if (!realInvokeCache) {
    const mod = await import("@tauri-apps/api/core");
    realInvokeCache = (c: string, a?: unknown) => mod.invoke(c, a as Record<string, unknown>);
  }
  return realInvokeCache(cmd, args);
}

// ── Web 真后端模式（per ADR-15 + CATs_Web真后端链路_v1.0）──────────────
// 构建时注入 VITE_API_BASE（envoy 边缘公网 URL）→ Web build 走真 HTTP；
// Tauri 壳与未注入 VITE_API_BASE 的 build 行为完全不变。
const API_BASE: string | undefined = (
  import.meta.env.VITE_API_BASE as string | undefined
)?.replace(/\/+$/, "");

function useHttp(): boolean {
  return !isTauri() && !!API_BASE;
}

const TOKEN_KEY = "cats_access_token";
const USER_KEY = "cats_user_id";
// MVP 演示工作区: 固定 UUID。projects.workspace_id 无 FK 约束
// (per project-service migrations/20260920_0001_init.sql)，M1 接真工作区管理。
const DEMO_WORKSPACE_ID = "00000000-0000-4000-8000-000000000001";

async function http<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const tok = localStorage.getItem(TOKEN_KEY);
  if (tok) headers["Authorization"] = "Bearer " + tok;
  const res = await fetch(API_BASE + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = "HTTP " + res.status;
    try {
      const j = await res.json();
      msg = j.message ?? j.error ?? msg;
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new Error(msg);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

// 上游真实 DTO（per project-service / task-service models.rs）
interface RealProjectItem {
  id: string;
  name: string;
  source_lang: string;
  target_lang: string;
  status: string;
}
interface RealTaskView {
  id: string;
  project_id: string;
  task_type: string;
  status: string;
  input_payload?: { source_text?: string } | null;
  updated_at: string;
}

function toUiProject(p: RealProjectItem): Project {
  return { id: p.id, name: p.name, source_lang: p.source_lang, target_lang: p.target_lang, status: p.status };
}
function toLocalTask(t: RealTaskView): LocalTask {
  return {
    task_id: t.id,
    project_id: t.project_id,
    status: t.status,
    source_text: t.input_payload?.source_text ?? "",
    updated_at: t.updated_at,
  };
}

async function httpInvoke<T>(cmd: string, args?: unknown): Promise<T> {
  // 切片 D 的命令把 payload 包在 { args } 里（见下方导出函数），这里解包
  const a: Record<string, unknown> =
    (args as Record<string, unknown>)?.args as Record<string, unknown> ??
    ((args as Record<string, unknown>) ?? {});
  switch (cmd) {
    case "auth_login": {
      const r = await http<{
        access_token: string;
        refresh_token: string;
        expires_in: number;
        user_id: string;
      }>("POST", "/v1/auth/login", { username: a.username, password: a.password });
      localStorage.setItem(TOKEN_KEY, r.access_token);
      localStorage.setItem(USER_KEY, r.user_id);
      return {
        user_id: r.user_id,
        roles: ["User"],
        access_token_expires_at: new Date(Date.now() + r.expires_in * 1000).toISOString(),
      } as T;
    }
    case "list_projects": {
      const r = await http<{ items: RealProjectItem[]; total: number }>(
        "GET", "/v1/projects?page=1&page_size=100",
      );
      return { projects: r.items.map(toUiProject), total: r.total } as T;
    }
    case "create_project": {
      const ownerId = localStorage.getItem(USER_KEY);
      if (!ownerId) throw new Error("未登录（无 user_id），请先登录");
      const r = await http<RealProjectItem>("POST", "/v1/projects", {
        workspace_id: DEMO_WORKSPACE_ID,
        name: a.name,
        source_lang: a.source_lang ?? "zh",
        target_lang: a.target_lang ?? "en",
        owner_user_id: ownerId,
      });
      return toUiProject(r) as T;
    }
    case "dispatch_translation_task": {
      const r = await http<RealTaskView>("POST", "/v1/tasks", {
        project_id: a.project_id,
        task_type: "translate",
        input_payload: {
          source_text: a.source_text ?? "",
          media_type: a.media_type ?? "text",
          file_id: a.file_id ?? null,
        },
      });
      return { task_id: r.id, project_id: r.project_id, status: r.status } as T;
    }
    case "list_local_tasks": {
      const q = a.project_id ? "&project_id=" + a.project_id : "";
      const r = await http<{ items: RealTaskView[] }>(
        "GET", "/v1/tasks?limit=" + (a.limit ?? 50) + q,
      );
      return { tasks: r.items.map(toLocalTask) } as T;
    }
    case "get_offline_status":
      // Web 模式无离线队列（离线同步是 Tauri 壳专属能力）
      return { online: true, queue_length: 0, last_sync_at: null, db_path: "(web http mode)" } as T;
    case "list_local_glossary_entries":
      // 术语库 MVP 仍是本地能力（glossary-service 待 M1）
      return { entries: [] } as T;
    default:
      // 其余命令（TM/导出/设备/OAuth 等）Web MVP 阶段保持原 web-mode 行为
      return webInvoke<T>(cmd, args);
  }
}

async function invoke<T>(cmd: string, args?: unknown): Promise<T> {
  if (isTauri()) {
    return realInvoke(cmd, args) as Promise<T>;
  }
  if (useHttp()) {
    return httpInvoke<T>(cmd, args);
  }
  return webInvoke<T>(cmd, args);
}

export interface TmMatch {
  tm_id: string;
  source_text: string;
  target_text: string;
  similarity: number;
  is_exact: boolean;
}

export interface Project {
  id: string;
  name: string;
  source_lang?: string;
  target_lang?: string;
  status?: string;
}

export interface OfflineStatus {
  online: boolean;
  queue_length: number;
  last_sync_at: string | null;
  db_path: string;
}

export interface AuthLoginResponse {
  user_id?: string;
  org_id?: string;
  roles: string[];
  access_token_expires_at: string;
}

// ---- 切片 D (ULYS-154) 新增类型 ----

export interface DispatchTaskResponse {
  task_id: string;
  project_id: string;
  status: string; // queued | running | succeeded | failed
}

export interface LocalTask {
  task_id: string;
  project_id: string;
  status: string;
  source_text: string;
  target_text?: string | null;
  media_type?: string | null;
  updated_at: string;
}

export interface LocalTaskEvent {
  event_id: number;
  task_id: string;
  event_type: string;
  payload_json?: string | null;
  recorded_at: string;
}

export interface LocalGlossaryEntry {
  entry_id: string;
  source_term: string;
  target_term: string;
  domain?: string | null;
  notes?: string | null;
  project_id?: string | null;
  created_at: string;
}

export const runtimeMode = {
  isTauri: () => isTauri(),
  mode: isTauri() ? "tauri" : "web",
} as const;

export async function getOfflineStatus(): Promise<OfflineStatus> {
  return invoke<OfflineStatus>("get_offline_status");
}

export async function authLogin(
  username: string,
  password: string,
): Promise<AuthLoginResponse> {
  return invoke<AuthLoginResponse>("auth_login", { username, password });
}

export async function fetchTranslationLookup(args: {
  source: string;
  project_id: string;
  source_lang: string;
  target_lang: string;
  threshold?: number;
}): Promise<{ matches: TmMatch[]; from_cache: boolean }> {
  return invoke("fetch_translation_lookup", { ...args });
}

export async function listProjects(): Promise<{ projects: Project[]; total?: number }> {
  return invoke("list_projects");
}

export async function createProject(args: {
  name: string;
  source_lang: string;
  target_lang: string;
}): Promise<Project> {
  return invoke("create_project", { ...args });
}

export async function enqueueOfflineAction(args: {
  action_type: string;
  payload: unknown;
}): Promise<{ seq: number }> {
  return invoke("enqueue_offline_action", { request: args });
}

export async function syncOfflineQueue(): Promise<{ total: number; succeeded: number; failed: number }> {
  return invoke("sync_offline_queue");
}

// ---- 切片 D (ULYS-154) 新增 API ----

export async function dispatchTranslationTask(args: {
  project_id: string;
  file_id: string;
  media_type: string;
  source_text: string;
}): Promise<DispatchTaskResponse> {
  return invoke<DispatchTaskResponse>("dispatch_translation_task", { args });
}

export async function listLocalTasks(args: {
  project_id?: string | null;
  limit?: number;
}): Promise<{ tasks: LocalTask[] }> {
  return invoke<{ tasks: LocalTask[] }>("list_local_tasks", { args });
}

export async function updateLocalTaskStatus(args: {
  task_id: string;
  new_status: string;
}): Promise<null> {
  return invoke<null>("update_local_task_status", { args });
}

export async function listTaskEvents(args: {
  task_id: string;
}): Promise<{ events: LocalTaskEvent[] }> {
  return invoke<{ events: LocalTaskEvent[] }>("list_task_events", { args });
}

export async function addLocalGlossaryEntry(args: {
  source_term: string;
  target_term: string;
  domain?: string | null;
  notes?: string | null;
  project_id?: string | null;
}): Promise<{ entry: LocalGlossaryEntry }> {
  return invoke<{ entry: LocalGlossaryEntry }>("add_local_glossary_entry", { args });
}

export async function listLocalGlossaryEntries(args: {
  project_id?: string | null;
  limit?: number;
}): Promise<{ entries: LocalGlossaryEntry[] }> {
  return invoke<{ entries: LocalGlossaryEntry[] }>("list_local_glossary_entries", { args });
}
