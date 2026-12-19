/** 自动生成 —— 勿手改。源: apps/cats-client/src/lib/toon-tokens.css；再生成: npm run sync:tokens */

/** 全量令牌（CSS 变量名 → 值，与 tokens.css / tokens.json 逐值一致） */
export const TOON_TOKENS = {
  "--toon-primary": "#2d6cdf",
  "--toon-success": "#1f9d55",
  "--toon-info": "#3fa9f5",
  "--toon-warning": "#e0a055",
  "--toon-danger": "#d04a3a",
  "--toon-term": "#8e80ff",
  "--toon-ink": "#101014",
  "--toon-paper": "#f4efe4",
  "--toon-highlight": "#fff3d6",
  "--toon-idle": "#9aa3b2",
  "--toon-cel-steps": "3",
  "--toon-cel-shadow": "0.35",
  "--toon-cel-mid": "0.68",
  "--toon-outline-ratio": "0.025",
  "--toon-outline-px": "3",
  "--toon-panel-cut": "22px",
  "--toon-halftone-dot": "3px",
  "--toon-halftone-gap": "6px",
  "--toon-halftone-alpha": "0.12",
  "--toon-panel-border": "4px",
  "--toon-surface": "#fffdf6",
  "--toon-surface-2": "#efe7d6",
  "--toon-text": "#1a1a22",
  "--toon-text-muted": "#6a6a78",
  "--toon-on-ink": "#f4efe4",
  "--toon-on-fill": "#ffffff",
  "--toon-danger-text": "#b03c2e",
  "--toon-line-width": "2px",
  "--toon-shadow-offset": "4px",
  "--toon-radius": "0px",
} as const;

/** 三渲2 色板（10 条）—— 与 toon3d.ts 的 TOON 同形同值 */
export const TOON = {
  primary: "#2D6CDF",
  success: "#1F9D55",
  info: "#3FA9F5",
  warning: "#E0A055",
  danger: "#D04A3A",
  term: "#8E80FF",
  ink: "#101014",
  paper: "#F4EFE4",
  highlight: "#FFF3D6",
  idle: "#9AA3B2",
} as const;

/** 渲染量化参数 —— 与 toon3d.ts 的 TOON_SPEC 同形同值（px 后缀剥掉） */
export const TOON_SPEC = {
  celSteps: 3,
  celShadow: 0.35,
  celMid: 0.68,
  outlinePx: 3,
  outlineRatio: 0.025,
  halftoneDot: 3,
  halftoneGap: 6,
  halftoneAlpha: 0.12,
  panelBorder: 4,
} as const;
