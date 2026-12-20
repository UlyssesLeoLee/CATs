//! Game Localization Service —— CATs 游戏本地化域（模块设计书 §10 / Sprint 4 T-38）。
//!
//! Sprint 4 T-38 落「核心契约 + 三引擎 Adapter + 增量 + 契约测试」；
//! **Sprint 5 T-41 (Phase 2a)** 落「extract/inject REST + project_db 持久化」：
//! - `POST /v1/gameloc/extract` 抽取 → 同事务 upsert `game_locale_units`
//!   （挂载既有 project_db，migration 20261219_0001）+ 增量 diff
//! - `POST /v1/gameloc/inject` 译文定向回写（字节级保持）
//! - `GET  /v1/gameloc/units` / `GET /v1/gameloc/snapshot` / `POST /v1/gameloc/diff`
//! - RBAC inline enforce（映射 Resource::Project，见 `rbac` 模块注释）
//!
//! 三引擎 Adapter（Unity / Unreal / Godot）实现 `EngineAdapter` trait，
//! 产出统一 `GameLocaleUnit` 中间表示；`incremental` 做内容 hash + 快照 diff。
//!
//! 端口: 8098（8095 已被 office-converter 占用，per 设计书 §6.1）。
//! 部署接线（compose/k8s/envoy 第 13 服务）为 Phase 2b 后续项，见 Sprint 5 WBS。

pub mod adapters;
pub mod config;
pub mod db;
pub mod domain;
pub mod handlers;
pub mod hash;
pub mod incremental;
pub mod models;
pub mod rbac;

pub use config::{ExtractConfig, GameLocConfig};
pub use domain::{
    EngineAdapter, GameLocError, GameLocaleUnit, Placeholder, PluralSpec, ProtectRules,
    UiConstraint,
};
pub use hash::content_hash;
pub use incremental::{build_snapshot, diff_snapshots, IncrementalDiff};
