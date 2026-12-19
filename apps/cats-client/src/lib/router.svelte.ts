// 自写 hash router（Svelte 5 runes）
//
// 提供一个全局响应式路由状态, 各页面通过 $derived 拿到当前 route。

export const route = $state({
  current: { name: "login", params: new URLSearchParams() } as {
    name: string;
    params: URLSearchParams;
  },
});

export function navigate(name: string, query?: string) {
  // query 必须挂在 name 后面一起进 hash —— 否则下一次 navigate 会把上一个页面的
  // query 覆盖掉（"#" 后面的 query 不属于 URL 的 search 部分, 不会被浏览器保留）。
  location.hash = query ? `#/${name}?${query}` : `#/${name}`;
  // hashchange 监听会更新 route.current
}