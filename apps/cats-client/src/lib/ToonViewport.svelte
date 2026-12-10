<script lang="ts">
  /**
   * apps/cats-client/src/lib/ToonViewport.svelte
   * 美漫 3 渲 2 的 3D 空间视口
   *
   * 职责边界（v1.3 起）:
   *   本组件**只**负责 3D 视口本身 —— 画面、轨道控制、拾取、漫画分格与网点背景。
   *   页面外壳 / 头部 / 列表 / 表单已统一换肤为美漫风，共享 --toon-* token
   *   （主题层见 src/lib/toon-theme.css，规格见 UI/UX 设计书 §2.5 / §7.4）。
   *
   * 规格: doc/02-基础设计/UI/CATs_UI-UX设计书 §2.5 / §7
   */
  import { onMount, onDestroy } from "svelte";
  import * as THREE from "three";
  import { TOON, TOON_SPEC, setOutlinePixelScale } from "./toon3d";
  import {
    buildSpaceScene,
    type SpaceData,
    type SpacePickable,
    type SpaceScene,
  } from "./space3d";

  interface Props {
    projects: SpaceData["projects"];
    tasks: SpaceData["tasks"];
    terms: SpaceData["terms"];
    /** live = 真实数据；sample = 示例数据（界面必须标注） */
    mode?: "live" | "sample";
    onpick?: (p: SpacePickable | null) => void;
  }

  let { projects = [], tasks = [], terms = [], mode = "live", onpick }: Props = $props();

  let host: HTMLDivElement | undefined = $state();
  let canvas: HTMLCanvasElement | undefined = $state();
  let ready = $state(false);
  let objectCount = $state(0);
  let empty = $state(true);
  let picked: SpacePickable | null = $state(null);

  let renderer: THREE.WebGLRenderer | null = null;
  let scene: THREE.Scene | null = null;
  let camera: THREE.PerspectiveCamera | null = null;
  let spaceScene: SpaceScene | null = null;
  let rafId = 0;
  let resizeObs: ResizeObserver | null = null;

  // 轨道状态
  let azimuth = 0.72;
  let elevation = 0.62;
  let distance = 16;
  let target = new THREE.Vector3(0, 2.2, 0);
  let dragging = false;
  let dragged = false;
  let lastX = 0;
  let lastY = 0;

  function applyCamera() {
    if (!camera) return;
    const cosE = Math.cos(elevation);
    camera.position.set(
      target.x + distance * cosE * Math.sin(azimuth),
      target.y + distance * Math.sin(elevation),
      target.z + distance * cosE * Math.cos(azimuth),
    );
    camera.lookAt(target);
  }

  function rebuild() {
    if (!scene) return;
    if (spaceScene) {
      scene.remove(spaceScene.group);
      spaceScene.dispose();
      spaceScene = null;
    }
    spaceScene = buildSpaceScene({ projects, tasks, terms });
    scene.add(spaceScene.group);
    objectCount = spaceScene.pickables.length;
    empty = spaceScene.empty;
    // 相机按**内容**包围盒自动取景 —— 用 contentBounds 而不是整个 group:
    // 地面平面很大, 用整体包围盒会把相机推得极远, 楼会缩成一小团。
    const box = spaceScene.contentBounds.clone();
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    if (sphere.radius > 0.001) {
      target = sphere.center.clone();
      const fov = (camera?.fov ?? 45) * (Math.PI / 180);
      distance = Math.max(5, (sphere.radius / Math.sin(fov / 2)) * 0.72);
    }
    applyCamera();
    ready = true;
  }

  function onPointerDown(e: PointerEvent) {
    dragging = true;
    dragged = false;
    lastX = e.clientX;
    lastY = e.clientY;
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  }

  function onPointerMove(e: PointerEvent) {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    if (Math.abs(dx) + Math.abs(dy) > 3) dragged = true;
    lastX = e.clientX;
    lastY = e.clientY;
    azimuth -= dx * 0.008;
    elevation = Math.max(-0.35, Math.min(1.2, elevation + dy * 0.006));
    applyCamera();
  }

  function onPointerUp(e: PointerEvent) {
    dragging = false;
    (e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId);
    if (dragged) {
      dragged = false;
      return;
    }
    // 视作点击 → 拾取
    if (!renderer || !camera || !spaceScene) return;
    const rect = canvas!.getBoundingClientRect();
    const ndc = new THREE.Vector2(
      ((e.clientX - rect.left) / rect.width) * 2 - 1,
      -((e.clientY - rect.top) / rect.height) * 2 + 1,
    );
    const ray = new THREE.Raycaster();
    ray.setFromCamera(ndc, camera);
    const hits = ray.intersectObjects(
      spaceScene.pickables.map((p) => p.object),
      true,
    );
    // 描边外壳不参与拾取
    const hit = hits.find((h) => !(h.object as THREE.Object3D).userData?.isOutline);
    let found: SpacePickable | null = null;
    if (hit) {
      let node: THREE.Object3D | null = hit.object;
      while (node && !found) {
        found = spaceScene.pickables.find((p) => p.object === node) ?? null;
        node = node.parent;
      }
    }
    picked = found;
    onpick?.(found);
  }

  function onWheel(e: WheelEvent) {
    e.preventDefault();
    distance = Math.max(5, Math.min(60, distance + e.deltaY * 0.02));
    applyCamera();
  }

  onMount(() => {
    if (!canvas || !host) return;

    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true, // 探针要像素实读
    });
    renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 2));
    renderer.setClearColor(0x000000, 0);

    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(45, 1, 0.1, 1000);

    // toon 需要灯光才有色阶
    scene.add(new THREE.AmbientLight(0xffffff, 0.55));
    const key = new THREE.DirectionalLight(0xffffff, 1.15);
    key.position.set(6, 12, 8);
    scene.add(key);
    const fill = new THREE.DirectionalLight(0xffffff, 0.35);
    fill.position.set(-8, 5, -6);
    scene.add(fill);

    const resize = () => {
      if (!renderer || !camera || !host) return;
      const w = Math.max(1, host.clientWidth);
      const h = Math.max(1, host.clientHeight);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      // 描边宽度以屏幕像素计 ⇒ 需要把"1 像素"换算成视空间比例，尺寸变了就得同步
      const fovRad = (camera.fov * Math.PI) / 180;
      setOutlinePixelScale((2 * Math.tan(fovRad / 2)) / h);
      applyCamera();
    };
    resizeObs = new ResizeObserver(resize);
    resizeObs.observe(host);
    resize();

    rebuild();

    const loop = () => {
      rafId = requestAnimationFrame(loop);
      renderer?.render(scene!, camera!);
    };
    loop();
  });

  // 数据变化 → 重建场景
  $effect(() => {
    // 依赖显式读取，确保 projects/tasks/terms 变化时触发
    void projects;
    void tasks;
    void terms;
    if (ready) rebuild();
  });

  onDestroy(() => {
    if (rafId) cancelAnimationFrame(rafId);
    rafId = 0;
    resizeObs?.disconnect();
    resizeObs = null;
    spaceScene?.dispose();
    spaceScene = null;
    renderer?.dispose();
    renderer = null;
    scene = null;
    camera = null;
  });
</script>

<div class="toon-viewport" bind:this={host} data-mode={mode} data-ready={ready ? "1" : "0"} data-objects={objectCount}>
  <canvas
    bind:this={canvas}
    data-testid="toon-canvas"
    onpointerdown={onPointerDown}
    onpointermove={onPointerMove}
    onpointerup={onPointerUp}
    onpointercancel={onPointerUp}
    onwheel={onWheel}
  ></canvas>

  <!-- 漫画分格：四角切角 + 墨线边框 -->
  <div class="panel-frame" aria-hidden="true">
    <span class="cut tl"></span><span class="cut tr"></span>
    <span class="cut bl"></span><span class="cut br"></span>
  </div>

  <!-- 分格标题条 -->
  <div class="panel-title">
    <strong>项目空间</strong>
    <span class="sub">3 渲 2 · 美漫</span>
    {#if mode === "sample"}
      <span class="sample-badge" title="示例数据，不是真实项目">示例数据 · 非真实项目</span>
    {/if}
  </div>

  {#if empty}
    <div class="empty-state">
      <p class="t">未连接后端 · 无可展示的空间</p>
      <p class="d">桌面客户端（Tauri）下会自动显示真实项目 / 任务 / 术语</p>
    </div>
  {/if}

  {#if picked}
    <div class="pick-card" role="status">
      <span class="kind">{picked.kind === "task" ? "任务" : picked.kind === "term" ? "术语" : "项目"}</span>
      <strong>{picked.label}</strong>
      <span class="d">{picked.detail}</span>
    </div>
  {/if}
</div>

<style>
  .toon-viewport {
    position: relative;
    width: 100%;
    /* 纸底 + 半调网点（漫画印刷质感） */
    background-color: var(--toon-paper);
    background-image: radial-gradient(
      circle at center,
      color-mix(in srgb, var(--toon-ink) calc(var(--toon-halftone-alpha) * 100%), transparent) 0,
      color-mix(in srgb, var(--toon-ink) calc(var(--toon-halftone-alpha) * 100%), transparent)
        var(--toon-halftone-dot),
      transparent var(--toon-halftone-dot)
    );
    background-size: var(--toon-halftone-gap) var(--toon-halftone-gap);
    border: var(--toon-panel-border) solid var(--toon-ink);
    border-radius: 0;
    min-height: 420px;
    overflow: hidden;
  }

  canvas {
    display: block;
    width: 100%;
    height: 100%;
    min-height: 420px;
    touch-action: none;
    cursor: grab;
  }
  canvas:active {
    cursor: grabbing;
  }

  /* 四角切角 —— 漫画分格的印刷切口 */
  .cut {
    position: absolute;
    width: var(--toon-panel-cut);
    height: var(--toon-panel-cut);
    background: var(--toon-paper);
    border: var(--toon-panel-border) solid var(--toon-ink);
    pointer-events: none;
  }
  .tl { top: 0; left: 0; border-right: 0; border-bottom: 0; }
  .tr { top: 0; right: 0; border-left: 0; border-bottom: 0; }
  .bl { bottom: 0; left: 0; border-right: 0; border-top: 0; }
  .br { bottom: 0; right: 0; border-left: 0; border-top: 0; }

  .panel-frame {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }

  .panel-title {
    position: absolute;
    top: 10px;
    left: 14px;
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.3rem 0.7rem;
    background: var(--toon-paper);
    border: var(--toon-line-width) solid var(--toon-ink);
    font-size: 0.8rem;
    letter-spacing: 0.04em;
  }
  .panel-title .sub {
    color: var(--toon-text-muted);
    font-size: 0.7rem;
  }
  .sample-badge {
    background: var(--toon-warning);
    color: var(--toon-text);
    border: var(--toon-line-width) solid var(--toon-ink);
    padding: 0.1rem 0.4rem;
    font-size: 0.68rem;
    font-weight: 700;
  }

  .empty-state {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
    pointer-events: none;
    text-align: center;
  }
  .empty-state .t {
    font-weight: 700;
    color: var(--toon-text);
    margin: 0;
  }
  .empty-state .d {
    margin: 0;
    font-size: 0.75rem;
    color: var(--toon-text-muted);
  }

  .pick-card {
    position: absolute;
    left: 14px;
    bottom: 14px;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    padding: 0.45rem 0.7rem;
    background: var(--toon-paper);
    border: var(--toon-line-width) solid var(--toon-ink);
    font-size: 0.75rem;
    max-width: 70%;
  }
  .pick-card .kind {
    font-size: 0.65rem;
    letter-spacing: 0.08em;
    color: var(--toon-text-muted);
  }
  .pick-card .d {
    color: var(--toon-text-muted);
  }
</style>
