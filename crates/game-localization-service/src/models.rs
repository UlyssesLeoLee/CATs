//! HTTP 请求/响应 DTO（Sprint 5 T-41，设计书 §8 API）。
//!
//! 错误体形状与 task-service 一致: `{error, message, detail?}`，
//! `error` 取值限错误码表 v1.1 的 27 条 snake_case 枚举。

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::db::StoredUnit;
use crate::domain::GameLocaleUnit;
use crate::incremental::IncrementalDiff;

/// 引擎可选参数（godot csv 需 target_locale；unity 需 unity_guid）。
#[derive(Debug, Clone, Default, Deserialize)]
pub struct EngineOpts {
    /// godot: `po`（默认）| `csv`；unity/unreal 忽略。
    #[serde(default)]
    pub format: Option<String>,
    /// godot csv 的目标 locale 列（如 `zh-Hans`）。
    #[serde(default)]
    pub target_locale: Option<String>,
    /// unity .resx 伴随 .meta 的 guid。
    #[serde(default)]
    pub unity_guid: Option<String>,
}

/// POST /v1/gameloc/extract 请求。
#[derive(Debug, Deserialize)]
pub struct ExtractRequest {
    pub project_id: Uuid,
    /// `unity` | `unreal` | `godot`（与表 CHECK 约束一致）。
    pub engine: String,
    /// 引擎文本产物内容（PO/CSV/YAML/JSON）。
    pub content: String,
    #[serde(flatten)]
    pub opts: EngineOpts,
}

/// extract 响应：统一单元 + 持久化条数 + 相对上次快照的增量。
#[derive(Debug, Serialize)]
pub struct ExtractResponse {
    pub units: Vec<GameLocaleUnit>,
    pub persisted: u64,
    pub diff: IncrementalDiff,
}

/// 译文对（inject 用）。
#[derive(Debug, Clone, Deserialize)]
pub struct TranslationPair {
    pub unit_id: String,
    pub text: String,
}

/// POST /v1/gameloc/inject 请求。
#[derive(Debug, Deserialize)]
pub struct InjectRequest {
    pub project_id: Uuid,
    pub engine: String,
    pub content: String,
    pub translations: Vec<TranslationPair>,
    #[serde(flatten)]
    pub opts: EngineOpts,
}

/// inject 响应：定向回写后的完整文本（其余字节级不变，设计书 §4.4）。
#[derive(Debug, Serialize)]
pub struct InjectResponse {
    pub content: String,
}

/// GET /v1/gameloc/units 查询参数。
#[derive(Debug, Deserialize)]
pub struct UnitsQuery {
    pub project_id: Uuid,
    pub engine: String,
    #[serde(default = "default_limit")]
    pub limit: i64,
    #[serde(default)]
    pub offset: i64,
}

fn default_limit() -> i64 {
    100
}

/// units 列表响应。
#[derive(Debug, Serialize)]
pub struct UnitsResponse {
    pub units: Vec<StoredUnit>,
    pub count: usize,
}

/// GET /v1/gameloc/snapshot 查询参数。
#[derive(Debug, Deserialize)]
pub struct SnapshotQuery {
    pub project_id: Uuid,
    pub engine: String,
}

/// snapshot 响应：unit_id → content_hash。
#[derive(Debug, Serialize)]
pub struct SnapshotResponse {
    pub project_id: Uuid,
    pub engine: String,
    pub snapshot: BTreeMap<String, String>,
}

/// 统一错误体（形状同 task-service models::ErrorBody）。
#[derive(Debug, Serialize)]
pub struct ErrorBody {
    pub error: String,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub detail: Option<String>,
}

impl ErrorBody {
    pub fn new(error: &str, message: impl Into<String>) -> Self {
        Self {
            error: error.to_string(),
            message: message.into(),
            detail: None,
        }
    }
}
