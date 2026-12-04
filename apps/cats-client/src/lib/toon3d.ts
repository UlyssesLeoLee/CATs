/**
 * apps/cats-client/src/lib/toon3d.ts
 * 美漫 3 渲 2 渲染核心 —— 三段色阶 / 粗黑描边 / 网点分格
 *
 * 为什么不用后处理 (EffectComposer / OutlinePass / Bloom):
 *   1. Tauri WebView 里后处理的显存与带宽开销明显, 而本项目客户端是常驻桌面应用;
 *   2. 反向外壳 (inverted hull) 是漫画描边的经典做法, **零后处理依赖**;
 *   3. 本仓已有的 3D 纪律明确禁用 Bloom/Transmission (per GemArc dim3d 的做法),
 *      3渲2 的观感靠"色阶 + 描边"两件事就够, 不需要额外的辉光。
 *
 * 规格同源: doc/02-基础设计/UI/CATs_UI-UX设计书 §2.5 / §7
 * **改这里的任何量化值, 必须同步改那份设计书** —— 否则文档会开始说谎。
 */

import * as THREE from "three";

/** 三渲2 色板（10 条）—— 与设计书 §2.5 色板表逐条对应 */
export const TOON = {
  /** 主色 —— 项目主体 */
  primary: "#2D6CDF",
  /** 完成 —— 任务状态 completed */
  success: "#1F9D55",
  /** 进行中 —— 任务状态 in_progress */
  info: "#3FA9F5",
  /** 待 QA —— 任务状态 qa_blocked */
  warning: "#E0A055",
  /** 阻塞 —— 任务状态 blocked */
  danger: "#D04A3A",
  /** 术语高亮 */
  term: "#8E80FF",
  /** 墨线 —— 描边 / 分格边框 / 强调文字 */
  ink: "#101014",
  /** 纸底 —— 网点背景底色 */
  paper: "#F4EFE4",
  /** 高光 —— 色阶亮部偏色 */
  highlight: "#FFF3D6",
  /** 待处理 —— 任务状态 pending */
  idle: "#9AA3B2",
} as const;

/** 渲染量化参数 —— 与设计书 §2.5 的"可核量化值"表逐条对应 */
export const TOON_SPEC = {
  /** 色阶档数（暗 / 中 / 亮） */
  celSteps: 3,
  /** 暗部与中间调的亮度比例（亮部恒为 1.0） */
  celShadow: 0.35,
  celMid: 0.68,
  /** 描边宽度（屏幕像素）—— 与物体大小无关，靠视空间按深度缩放保持恒定 */
  outlinePx: 3,
  /** 描边外扩量占物体尺度的比例（旧口径，仅保留供文档对照；实现已改为屏幕像素制）*/
  outlineRatio: 0.025,
  /** 半调网点：点径 px / 间距 px / 透明度 */
  halftoneDot: 3,
  halftoneGap: 6,
  halftoneAlpha: 0.12,
  /** 漫画分格边框宽度 px */
  panelBorder: 4,
} as const;

/**
 * createCelGradient — 生成三段色阶贴图
 *
 * MeshToonMaterial 用这张 1D 贴图把 N·L（法线与光向的点积）**量化**成 3 档,
 * 于是光照结果是硬边色块而不是连续渐变 —— 这就是"3 渲 2"里最关键的一步。
 *
 * 必须 NearestFilter + 关闭 mipmap: 一旦插值, 硬边色阶会被抹成渐变, 观感立刻垮掉。
 */
export function createCelGradient(steps: number = TOON_SPEC.celSteps): THREE.DataTexture {
  const n = Math.max(1, steps);
  const data = new Uint8Array(n * 4);
  // 档位亮度: 暗 → 中 → 亮 (n=3 时正好是 0.35 / 0.68 / 1.0)
  const ramp = n === 1 ? [1] : n === 2 ? [TOON_SPEC.celShadow, 1] : [TOON_SPEC.celShadow, TOON_SPEC.celMid, 1];
  for (let i = 0; i < n; i++) {
    const v = Math.round(Math.min(1, Math.max(0, ramp[i] ?? ramp[ramp.length - 1])) * 255);
    data[i * 4 + 0] = v;
    data[i * 4 + 1] = v;
    data[i * 4 + 2] = v;
    data[i * 4 + 3] = 255;
  }
  const tex = new THREE.DataTexture(data, n, 1, THREE.RGBAFormat);
  tex.minFilter = THREE.NearestFilter;
  tex.magFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

let sharedGradient: THREE.DataTexture | null = null;

/** 共用一张色阶贴图 —— 全部材质共享, 省显存也省 draw call 之外的资源 */
export function getCelGradient(): THREE.DataTexture {
  if (!sharedGradient) sharedGradient = createCelGradient();
  return sharedGradient;
}

/**
 * createToonMaterial — 三渲2 主材质
 * @param color 基色（通常用高光色偏色, 让亮部不至于死白）
 */
export function createToonMaterial(
  color: string = TOON.highlight,
  opts: { opacity?: number; transparent?: boolean } = {},
): THREE.MeshToonMaterial {
  const m = new THREE.MeshToonMaterial({
    color: new THREE.Color(color),
    gradientMap: getCelGradient(),
  });
  if (opts.opacity !== undefined && opts.opacity < 1) {
    m.transparent = true;
    m.opacity = opts.opacity;
    m.depthWrite = false;
  }
  if (opts.transparent) {
    m.transparent = true;
    m.depthWrite = false;
  }
  return m;
}

/**
 * createOutlineMaterial — 描边材质（反向外壳用）
 *
 * 顶点沿**视空间法线**外扩, 背面渲染 (BackSide): 于是只有轮廓那一圈露出来,
 * 视觉上就是漫画的黑边。不需要任何后处理。
 *
 * 关键: 外扩量与**视深度成正比** —— 于是描边在屏幕上的宽度恒定,
 * 远处的楼和近处的方块线宽一致 (这正是漫画线条该有的样子)。
 * 若按物体尺寸给固定外扩量, 大面会粗得发黑、小体会细得看不见。
 */
export function createOutlineMaterial(
  thicknessPx: number,
  color: string = TOON.ink,
): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: {
      /** 期望描边宽度（屏幕像素） */
      uThickness: { value: thicknessPx },
      /** 1 像素对应的视空间比例 = 2*tan(fov/2)/viewportHeight，由相机与视口尺寸算出 */
      uPixelScale: { value: 0.001 },
      uColor: { value: new THREE.Color(color) },
    },
    vertexShader: /* glsl */ `
      uniform float uThickness;
      uniform float uPixelScale;
      void main() {
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        vec3 n = normalize(normalMatrix * normal);
        // 与深度成正比 ⇒ 屏幕宽度恒定
        mv.xyz += n * uThickness * max(-mv.z, 0.001) * uPixelScale;
        gl_Position = projectionMatrix * mv;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      void main() {
        gl_FragColor = vec4(uColor, 1.0);
      }
    `,
    side: THREE.BackSide,
    depthWrite: true,
  });
}

/** 已注册的描边材质 —— 视口尺寸变化时要同步更新像素比例 */
const outlineMaterials = new Set<THREE.ShaderMaterial>();

/**
 * setOutlinePixelScale — 相机 fov 或视口高度变化后调用
 * @param scale 1 像素对应的视空间比例 = 2*tan(fov/2) / viewportHeight
 */
export function setOutlinePixelScale(scale: number): void {
  for (const m of outlineMaterials) m.uniforms.uPixelScale.value = scale;
}

/**
 * attachOutline — 给一个 mesh 挂上描边外壳
 *
 * 做法: 复制一份**共享 geometry** 的 Mesh 作为子节点, 材质用 BackSide 的外扩 shader。
 * 共享 geometry ⇒ 不额外占显存。
 *
 * @param thicknessPx 描边宽度（屏幕像素），与物体大小无关
 */
export function attachOutline(
  mesh: THREE.Mesh,
  thicknessPx: number,
  color: string = TOON.ink,
): THREE.Mesh {
  const mat = createOutlineMaterial(thicknessPx, color);
  outlineMaterials.add(mat);
  const shell = new THREE.Mesh(mesh.geometry, mat);
  shell.name = `${mesh.name || "mesh"}__outline`;
  shell.renderOrder = -1; // 先画外壳, 再画本体, 避免 z-fighting 抖动
  shell.userData.isOutline = true;
  shell.raycast = () => {}; // 描边不参与拾取
  mesh.add(shell);
  return shell;
}

/**
 * outlinePxFor — 给定物体尺寸, 决定它的描边宽度（屏幕像素）
 *
 * 小物体用细一点、大物体用粗一点 —— 与漫画里"近处线粗、远处线细"的手感一致;
 * 但再小也不能细到 1 像素以下, 否则描边直接消失。
 */
export function outlinePxFor(size: { x: number; y: number; z: number }): number {
  const max = Math.max(size.x, size.y, size.z);
  if (max <= 0.0001) return TOON_SPEC.outlinePx;
  const px = TOON_SPEC.outlinePx * Math.min(1.6, Math.max(0.55, max / 2.8));
  return Math.max(1.2, px);
}

/**
 * disposeObject — 递归释放几何/材质/贴图
 *
 * 3D 视口会在路由切换时销毁重建; 不释放会让显存与 WebGL 资源单调增长。
 */
export function disposeObject(root: THREE.Object3D): void {
  root.traverse((obj) => {
    const anyObj = obj as THREE.Mesh & { geometry?: THREE.BufferGeometry };
    if (anyObj.geometry) anyObj.geometry.dispose();
    const mat = anyObj.material;
    if (!mat) return;
    const list = Array.isArray(mat) ? mat : [mat];
    for (const m of list) {
      const anyMat = m as THREE.Material & { map?: THREE.Texture; gradientMap?: THREE.Texture };
      if (anyMat.gradientMap && anyMat.gradientMap !== sharedGradient) anyMat.gradientMap.dispose();
      if (anyMat.map) anyMat.map.dispose();
      m.dispose();
    }
  });
}
