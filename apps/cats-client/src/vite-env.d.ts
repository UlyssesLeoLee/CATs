/// <reference types="svelte" />
/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** envoy 边缘公网 URL（构建时注入，如 https://xxx.trycloudflare.com）；
   *  未设置时 Web build 走 mock 预览（per CATs_Web真后端链路_v1.0）。 */
  readonly VITE_API_BASE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

declare module "@tauri-apps/api/core" {
  export function invoke<T = unknown>(
    cmd: string,
    args?: Record<string, unknown>,
  ): Promise<T>;
}