//! CATs 游戏本地化域（game-localization-service，Sprint 4 T-38）。
//!
//! per CATs-DD-MOD-003《游戏本地化模块设计书 v1.0》：把 Unity / Unreal /
//! Godot 的本地化产物收敛为统一的 `GameLocaleUnit` 中间表示，复用
//! translation-core 的 TM/术语/AI/QA 管线。
//!
//! 骨架阶段（本 crate 当前状态）:
//! - domain: 统一模型 + `EngineAdapter` 端口（§2/§3）
//! - adapters: Godot PO/CSV 全闭环、Unity YAML StringTable 定向回写、
//!   Unreal manifest/archive JSON（§11 Phase 1 文本路径）
//! - hash/incremental: content_hash + 增量比对 + orphan 宽限（§10.2）
//! - config: cats-gameloc.yaml 子集（§7）
//! - HTTP: healthz/readyz（服务壳；extract/inject 端点与 project_db
//!   持久化在 Phase 2 接线）
//!
//! 未实现（设计书已排期）: Unity Editor 插件 / Prefab 硬编码扫描（Phase 3）、
//! Unreal .locmeta INI 对齐（Phase 2）、CLI（Phase 4）、复数/标签保护的
//! tag_protector 方言执行（复用既有框架，接线在 Phase 2）。

pub mod adapters;
pub mod config;
pub mod domain;
pub mod hash;
pub mod incremental;

pub use config::GameLocConfig;
pub use domain::{
    EngineAdapter, GameLocError, GameLocaleUnit, Placeholder, PluralSpec, ProtectRules,
    UiConstraint,
};
pub use incremental::{build_snapshot, diff_snapshots, IncrementalDiff};
