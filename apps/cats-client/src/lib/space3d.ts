/**
 * apps/cats-client/src/lib/space3d.ts
 * 3D 空间场景构建 —— 把客户端的业务数据映射成美漫 3 渲 2 的空间模型
 *
 * 空间模型 (per 设计书 §2.5):
 *   项目 (Project)      → 一栋楼 (Building)，楼高 ∝ 该项目的任务数
 *   任务状态 (Status)   → 楼层 (Floor)，5 档自下而上
 *   任务 (LocalTask)    → 楼层上的方块 (Block)
 *   术语 (Glossary)     → 浮空的宝石 (Gem)
 *   关联                → 连线 (Link)
 *
 * 数据来源: 客户端**真实 API**（Tauri 下真数据；Web 预览下后端未连接 ⇒ 空态）。
 * 本文件不自己造业务数据；示例数据在 SAMPLE_SPACE，且界面上必须明确标注。
 */

import * as THREE from "three";
import {
  TOON,
  TOON_SPEC,
  attachOutline,
  createToonMaterial,
  outlinePxFor,
} from "./toon3d";

/** 任务状态 → 楼层（自下而上）。blocked 固定最上方：异常需优先处置。 */
export const STATUS_LEVELS = [
  { key: "pending", label: "待处理", color: TOON.idle },
  { key: "in_progress", label: "进行中", color: TOON.info },
  { key: "qa_blocked", label: "待 QA", color: TOON.warning },
  { key: "completed", label: "已完成", color: TOON.success },
  { key: "blocked", label: "阻塞", color: TOON.danger },
] as const;

export type StatusKey = (typeof STATUS_LEVELS)[number]["key"];

const STATUS_ORDER: Record<string, number> = Object.fromEntries(
  STATUS_LEVELS.map((s, i) => [s.key, i]),
);

/**
 * 归一化任务状态到 5 档楼层。
 *
 * `failed` 是 task-service 状态机里的**失败**态（不在 5 档之内）——
 * 它必须归到 `blocked`（异常档），**不能**落到 `pending`：
 * pending 的语义是"还没开始"，把失败当成没开始会让楼层显示失真。
 */
export function normalizeStatus(raw: string | null | undefined): StatusKey {
  const key = (raw ?? "").trim().toLowerCase();
  if (key in STATUS_ORDER) return key as StatusKey;
  if (key === "failed" || key === "error" || key === "cancelled" || key === "canceled") {
    return "blocked";
  }
  return "pending";
}

export interface SpaceProject {
  id: string;
  name: string;
  source_lang?: string;
  target_lang?: string;
  status?: string;
}

export interface SpaceTask {
  task_id: string;
  project_id: string;
  status: string;
  source_text: string;
  target_text?: string | null;
  media_type?: string | null;
  updated_at: string;
}

export interface SpaceTerm {
  entry_id: string;
  source_term: string;
  target_term: string;
  domain?: string | null;
  notes?: string | null;
  project_id?: string | null;
  created_at: string;
}

export interface SpaceData {
  projects: SpaceProject[];
  tasks: SpaceTask[];
  terms: SpaceTerm[];
}

/** 场景里可被点中的业务对象 */
export interface SpacePickable {
  object: THREE.Object3D;
  kind: "project" | "task" | "term";
  id: string;
  label: string;
  detail: string;
}

export interface SpaceScene {
  group: THREE.Group;
  pickables: SpacePickable[];
  /** 场景是否为空（无任何可展示对象） */
  empty: boolean;
  /**
   * **内容**包围盒（不含地面与网格）。
   * 相机取景必须用这个: 地面平面很大, 用整体包围盒会把相机推得极远, 楼会缩成一小团。
   */
  contentBounds: THREE.Box3;
  dispose(): void;
}

const TOWER_SPACING = 6.2;
const SLAB_FOOTPRINT = 2.8;
const SLAB_BASE = 0.34;
const SLAB_PER_TASK = 0.3;
const BLOCK_SIZE = 0.52;
const GEM_RADIUS = 0.34;

/** 术语宝石的配色：按 domain 稳定散列到色板，保证同一 domain 每次同色 */
const GEM_COLORS = [
  TOON.term,
  TOON.primary,
  TOON.warning,
  TOON.success,
  TOON.info,
  TOON.danger,
  TOON.idle,
];

function colorForDomain(domain: string | null | undefined): string {
  const s = (domain ?? "").trim();
  if (!s) return TOON.term;
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return GEM_COLORS[h % GEM_COLORS.length];
}

/** 给体块套上「纸底 + 描边」的双件套 */
function addInkMesh(
  group: THREE.Group,
  geometry: THREE.BufferGeometry,
  color: string,
  position: THREE.Vector3,
  name: string,
): THREE.Mesh {
  const mat = createToonMaterial(color);
  const mesh = new THREE.Mesh(geometry, mat);
  mesh.position.copy(position);
  mesh.name = name;
  mesh.castShadow = false;
  mesh.receiveShadow = false;
  group.add(mesh);
  const size = {
    x: (geometry.boundingBox?.max.x ?? 1) - (geometry.boundingBox?.min.x ?? 0),
    y: (geometry.boundingBox?.max.y ?? 1) - (geometry.boundingBox?.min.y ?? 0),
    z: (geometry.boundingBox?.max.z ?? 1) - (geometry.boundingBox?.min.z ?? 0),
  };
  attachOutline(mesh, outlinePxFor(size), TOON.ink);
  return mesh;
}

/**
 * buildSpaceScene — 由业务数据构建 3D 空间
 */
export function buildSpaceScene(data: SpaceData): SpaceScene {
  const group = new THREE.Group();
  group.name = "cats-space";
  const pickables: SpacePickable[] = [];
  const linkPoints: number[] = [];

  const tasksByProject = new Map<string, SpaceTask[]>();
  for (const t of data.tasks) {
    const list = tasksByProject.get(t.project_id) ?? [];
    list.push(t);
    tasksByProject.set(t.project_id, list);
  }
  const termsByProject = new Map<string, SpaceTerm[]>();
  const orphanTerms: SpaceTerm[] = [];
  for (const term of data.terms) {
    if (term.project_id && tasksByProject.has(term.project_id)) {
      const list = termsByProject.get(term.project_id) ?? [];
      list.push(term);
      termsByProject.set(term.project_id, list);
    } else {
      orphanTerms.push(term);
    }
  }

  const projects = data.projects;
  let towerIndex = 0;

  for (const project of projects) {
    const tasks = tasksByProject.get(project.id) ?? [];
    const x = towerIndex * TOWER_SPACING;
    towerIndex += 1;

    // —— 楼体：每个有任务的状态一层，层厚 ∝ 该状态任务数（楼高 ∝ 任务总数）
    let y = 0;
    const markerY = { v: 0 };
    for (const level of STATUS_LEVELS) {
      const onLevel = tasks.filter((t) => normalizeStatus(t.status) === level.key);
      if (onLevel.length === 0) continue;
      const thickness = SLAB_BASE + SLAB_PER_TASK * onLevel.length;

      const slab = addInkMesh(
        group,
        new THREE.BoxGeometry(SLAB_FOOTPRINT, thickness, SLAB_FOOTPRINT),
        level.color,
        new THREE.Vector3(x, y + thickness / 2, 0),
        `slab:${project.id}:${level.key}`,
      );
      slab.userData.pick = {
        kind: "project",
        id: project.id,
        label: project.name,
        detail: `${level.label} · ${onLevel.length} 个任务`,
      };
      pickables.push({
        object: slab,
        kind: "project",
        id: project.id,
        label: project.name,
        detail: `${level.label} · ${onLevel.length} 个任务`,
      });

      // —— 层上的方块 = 该状态下的任务
      const perRow = 3;
      onLevel.forEach((task, i) => {
        const col = i % perRow;
        const row = Math.floor(i / perRow);
        const bx = x + (col - (perRow - 1) / 2) * (BLOCK_SIZE + 0.12);
        const by = y + thickness + BLOCK_SIZE / 2 + 0.02;
        const bz = (row - 0.5) * (BLOCK_SIZE + 0.12);
        const block = addInkMesh(
          group,
          new THREE.BoxGeometry(BLOCK_SIZE, BLOCK_SIZE, BLOCK_SIZE),
          // 方块用**纸白高光色**而不是楼层同色: 同色的话方块会"沉"进地板,
          // 只剩一圈描边, 看起来像几根刺而不是任务块。
          TOON.highlight,
          new THREE.Vector3(bx, by, bz),
          `task:${task.task_id}`,
        );
        const detail = `${level.label} · ${(task.source_text || "").slice(0, 28)}`;
        block.userData.pick = { kind: "task", id: task.task_id, label: task.task_id, detail };
        pickables.push({ object: block, kind: "task", id: task.task_id, label: task.task_id, detail });
        // 任务 → 该层中心的连线
        linkPoints.push(bx, by, bz, x, y + thickness / 2, 0);
      });

      y += thickness;
      markerY.v = y;
    }

    // —— 楼顶宝石 = 项目标记
    const marker = addInkMesh(
      group,
      new THREE.OctahedronGeometry(0.42, 0),
      TOON.primary,
      new THREE.Vector3(x, markerY.v + 0.55, 0),
      `project:${project.id}`,
    );
    const pDetail = `${project.source_lang ?? "?"} → ${project.target_lang ?? "?"} · ${tasks.length} 个任务`;
    marker.userData.pick = { kind: "project", id: project.id, label: project.name, detail: pDetail };
    pickables.push({ object: marker, kind: "project", id: project.id, label: project.name, detail: pDetail });

    // —— 术语宝石：浮在该项目楼旁
    const terms = termsByProject.get(project.id) ?? [];
    terms.forEach((term, i) => {
      const angle = (i / Math.max(1, terms.length)) * Math.PI * 2;
      const radius = 2.4 + (i % 2) * 0.7;
      const gx = x + Math.cos(angle) * radius;
      const gy = 1.1 + (i % 4) * 0.62;
      const gz = Math.sin(angle) * radius;
      const gem = addInkMesh(
        group,
        new THREE.OctahedronGeometry(GEM_RADIUS, 0),
        colorForDomain(term.domain),
        new THREE.Vector3(gx, gy, gz),
        `term:${term.entry_id}`,
      );
      const tDetail = `${term.source_term} → ${term.target_term}${term.domain ? ` · ${term.domain}` : ""}`;
      gem.userData.pick = { kind: "term", id: term.entry_id, label: term.source_term, detail: tDetail };
      pickables.push({ object: gem, kind: "term", id: term.entry_id, label: term.source_term, detail: tDetail });
      linkPoints.push(gx, gy, gz, x, markerY.v, 0);
    });
  }

  // —— 无归属项目的术语：单独一堆排在右侧
  if (orphanTerms.length > 0) {
    const ox = towerIndex * TOWER_SPACING;
    orphanTerms.forEach((term, i) => {
      const gx = ox + (i % 4) * 0.75;
      const gy = 0.8 + Math.floor(i / 4) * 0.75;
      const gem = addInkMesh(
        group,
        new THREE.OctahedronGeometry(GEM_RADIUS, 0),
        colorForDomain(term.domain),
        new THREE.Vector3(gx, gy, 0),
        `term:${term.entry_id}`,
      );
      const tDetail = `${term.source_term} → ${term.target_term} · 未归属项目`;
      gem.userData.pick = { kind: "term", id: term.entry_id, label: term.source_term, detail: tDetail };
      pickables.push({ object: gem, kind: "term", id: term.entry_id, label: term.source_term, detail: tDetail });
    });
  }

  // —— 连线（墨色，透明）
  if (linkPoints.length > 0) {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(linkPoints, 3));
    const lines = new THREE.LineSegments(
      geo,
      new THREE.LineBasicMaterial({ color: new THREE.Color(TOON.ink), transparent: true, opacity: 0.28 }),
    );
    lines.name = "space-links";
    group.add(lines);
  }

  // —— 内容包围盒（在加地面/网格**之前**算，地面很大，会主导包围盒）
  const contentBounds = new THREE.Box3().setFromObject(group);

  // —— 地面：纸底方格（漫画"舞台"）
  const groundSpan = Math.max(10, towerIndex * TOWER_SPACING + 4);
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(groundSpan, 8),
    new THREE.MeshBasicMaterial({ color: new THREE.Color(TOON.paper) }),
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.set((towerIndex * TOWER_SPACING) / 2, -0.02, 0);
  ground.name = "space-ground";
  group.add(ground);

  const grid = new THREE.GridHelper(groundSpan, Math.max(6, Math.round(groundSpan / 2)), TOON.ink, TOON.ink);
  (grid.material as THREE.Material).transparent = true;
  (grid.material as THREE.Material).opacity = 0.16;
  grid.position.set((towerIndex * TOWER_SPACING) / 2, 0.005, 0);
  grid.name = "space-grid";
  group.add(grid);

  return {
    group,
    pickables,
    empty: pickables.length === 0,
    contentBounds,
    dispose() {
      group.traverse((o) => {
        const m = o as THREE.Mesh & { geometry?: THREE.BufferGeometry; material?: THREE.Material | THREE.Material[] };
        if (m.geometry) m.geometry.dispose();
        const mat = m.material;
        if (!mat) return;
        for (const mm of Array.isArray(mat) ? mat : [mat]) mm.dispose();
      });
      group.clear();
    },
  };
}

/**
 * SAMPLE_SPACE — 确定性示例数据
 *
 * ⚠️ **示例数据 · 非真实项目**。界面上必须明确标注（per 设计书 §2.5 的诚实口径）。
 * 完全确定性: 不用 Math.random / Date.now —— 否则探针每次跑出来的像素会漂。
 */
export const SAMPLE_SPACE: SpaceData = (() => {
  const projects: SpaceProject[] = [
    { id: "P-001", name: "游戏本地化 · 主线剧情", source_lang: "zh", target_lang: "en", status: "active" },
    { id: "P-002", name: "客服话术 · 东南亚", source_lang: "zh", target_lang: "th", status: "active" },
    { id: "P-003", name: "合规文案 · 金融", source_lang: "zh", target_lang: "en", status: "active" },
    { id: "P-004", name: "硬件说明书 · 欧洲", source_lang: "zh", target_lang: "de", status: "active" },
  ];
  const statusCycle: SpaceTask["status"][] = [
    "completed",
    "completed",
    "in_progress",
    "qa_blocked",
    "pending",
    "completed",
    "in_progress",
    "blocked",
    "pending",
  ];
  const tasks: SpaceTask[] = [];
  let n = 0;
  for (const p of projects) {
    const count = p.id === "P-001" ? 11 : p.id === "P-002" ? 7 : p.id === "P-003" ? 9 : 5;
    for (let i = 0; i < count; i++) {
      n += 1;
      tasks.push({
        task_id: `T-${String(n).padStart(4, "0")}`,
        project_id: p.id,
        status: statusCycle[i % statusCycle.length],
        source_text: `示例片段 ${n} · 待翻译文本`,
        target_text: i % 3 === 0 ? `Sample translation ${n}` : null,
        media_type: i % 4 === 0 ? "TEXT" : null,
        updated_at: "2026-12-03T00:00:00Z",
      });
    }
  }
  const terms: SpaceTerm[] = [];
  const rawTerms: Array<[string, string, string | null, string | null]> = [
    ["技能", "skill", "战斗", "P-001"],
    ["暴击", "critical hit", "战斗", "P-001"],
    ["存档点", "save point", "系统", "P-001"],
    ["调查", "investigate", "玩法", "P-002"],
    ["退款", "refund", "交易", "P-002"],
    ["工单", "ticket", "服务", "P-002"],
    ["风险提示", "risk disclosure", "合规", "P-003"],
    ["收益披露", "yield disclosure", "合规", "P-003"],
    ["年化", "annualized", "合规", "P-003"],
    ["警告", "warning", "安全", "P-004"],
    ["接地", "grounding", "电气", "P-004"],
    ["扭矩", "torque", "机械", "P-004"],
    ["待补充", "TBD", null, null],
  ];
  rawTerms.forEach(([s, t, d, p], i) => {
    terms.push({
      entry_id: `G-${String(i + 1).padStart(3, "0")}`,
      source_term: s,
      target_term: t,
      domain: d,
      notes: null,
      project_id: p,
      created_at: "2026-12-03T00:00:00Z",
    });
  });
  return { projects, tasks, terms };
})();
