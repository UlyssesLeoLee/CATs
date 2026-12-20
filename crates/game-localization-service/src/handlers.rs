//! HTTP handlers（Sprint 5 T-41，设计书 §8 API）。
//!
//! 5 条业务路由 + healthz/readyz：
//! - POST /v1/gameloc/extract  抽取 → 同事务 upsert project_db.game_locale_units
//!   → 返回统一单元 + 持久化条数 + 相对上次快照的增量 diff
//! - POST /v1/gameloc/inject   译文定向回写（字节级保持，设计书 §4.4）
//! - GET  /v1/gameloc/units    分页列表（unit_id 升序）
//! - GET  /v1/gameloc/snapshot unit_id → content_hash 快照
//! - POST /v1/gameloc/diff     只比对不落库（dry-run 增量预览）
//!
//! RBAC inline enforce 在 DB 访问之前（同 task-service T-27 形态）：
//! 401/403/400 路径可用 lazy pool 完整走真实路由，无需 PG。

use std::sync::Arc;

use actix_web::{web, HttpRequest, HttpResponse};
use cats_common::ReadyResponse;
use cats_rbac::RbacChecker;
use serde::Serialize;
use sqlx::PgPool;

use crate::adapters::godot::GodotAdapter;
use crate::adapters::unity::UnityAdapter;
use crate::adapters::unreal::UnrealAdapter;
use crate::db;
use crate::domain::{EngineAdapter, GameLocError};
use crate::incremental::diff_snapshots;
use crate::models::{
    EngineOpts, ErrorBody, ExtractRequest, ExtractResponse, InjectRequest, InjectResponse,
    SnapshotQuery, SnapshotResponse, UnitsQuery, UnitsResponse,
};
use crate::rbac;

/// 应用状态：DB 池 + RBAC 检查器。
pub struct AppState {
    pub pool: PgPool,
    pub rbac: Arc<RbacChecker>,
}

impl AppState {
    pub fn new(pool: PgPool) -> Self {
        Self {
            pool,
            rbac: Arc::new(RbacChecker::new()),
        }
    }
}

/// 健康检查响应（形状全仓统一，per BACKEND_STATUS §4.1m / lint 规则 10/12）。
#[derive(Serialize)]
struct HealthResponse {
    status: &'static str,
    app: cats_common::AppMeta,
}

async fn healthz() -> HttpResponse {
    HttpResponse::Ok().json(HealthResponse {
        status: "ok",
        app: cats_common::AppMeta {
            name: env!("CARGO_PKG_NAME").to_string(),
            version: env!("CARGO_PKG_VERSION").to_string(),
        },
    })
}

async fn readyz(state: web::Data<AppState>) -> HttpResponse {
    let db_ok = db::ping(&state.pool).await;
    let resp = ReadyResponse::new(env!("CARGO_PKG_NAME"), db_ok);
    if db_ok {
        HttpResponse::Ok().json(resp)
    } else {
        HttpResponse::ServiceUnavailable().json(resp)
    }
}

/// 引擎 + 可选参数 → Adapter。未知引擎/缺必需参数 → Config 错误（400）。
fn adapter_for(engine: &str, opts: &EngineOpts) -> Result<Box<dyn EngineAdapter>, GameLocError> {
    match engine {
        "godot" => match opts.format.as_deref() {
            Some("csv") => {
                let loc = opts
                    .target_locale
                    .as_deref()
                    .filter(|s| !s.is_empty())
                    .ok_or_else(|| {
                        GameLocError::Config("godot csv requires target_locale".into())
                    })?;
                Ok(Box::new(GodotAdapter::csv(loc)))
            }
            Some("po") | None => Ok(Box::new(GodotAdapter::po())),
            Some(other) => Err(GameLocError::Config(format!(
                "unknown godot format: {other} (expect po|csv)"
            ))),
        },
        "unity" => {
            let guid = opts
                .unity_guid
                .as_deref()
                .filter(|s| !s.is_empty())
                .ok_or_else(|| GameLocError::Config("unity requires unity_guid".into()))?;
            Ok(Box::new(UnityAdapter::new(guid)))
        }
        "unreal" => Ok(Box::new(UnrealAdapter::new())),
        other => Err(GameLocError::Config(format!(
            "unknown engine: {other} (expect unity|unreal|godot)"
        ))),
    }
}

/// 领域错误 → 400（错误码限错误码表 v1.1 的 27 条）。
fn gameloc_err(e: GameLocError) -> HttpResponse {
    let code = match &e {
        GameLocError::ProtectionViolated(_) => "invalid_payload",
        _ => "invalid_request",
    };
    HttpResponse::BadRequest().json(ErrorBody::new(code, e.to_string()))
}

/// DB 错误 → 500（不泄露连接串/SQL 细节）。
fn db_err(e: sqlx::Error) -> HttpResponse {
    tracing::error!("gameloc db error: {e}");
    HttpResponse::InternalServerError()
        .json(ErrorBody::new("server_error", "internal server error"))
}

/// POST /v1/gameloc/extract
async fn extract(
    state: web::Data<AppState>,
    req: HttpRequest,
    body: web::Json<ExtractRequest>,
) -> HttpResponse {
    if let Err((sc, eb)) = rbac::enforce(&state.rbac, &req, "/v1/gameloc/extract", "POST").await {
        return HttpResponse::build(sc).json(eb);
    }
    let adapter = match adapter_for(&body.engine, &body.opts) {
        Ok(a) => a,
        Err(e) => return gameloc_err(e),
    };
    let units = match adapter.extract(&body.content) {
        Ok(u) => u,
        Err(e) => return gameloc_err(e),
    };
    let prev = match db::fetch_snapshot(&state.pool, body.project_id, &body.engine).await {
        Ok(p) => p,
        Err(e) => return db_err(e),
    };
    let diff = diff_snapshots(&units, &prev);
    match db::upsert_units(&state.pool, body.project_id, &body.engine, &units).await {
        Ok(n) => {
            // orphan 标记 best-effort：失败不影响抽取结果（宽限期语义）。
            if let Err(e) =
                db::mark_orphaned(&state.pool, body.project_id, &body.engine, &diff.orphaned).await
            {
                tracing::warn!("gameloc mark_orphaned failed: {e}");
            }
            HttpResponse::Ok().json(ExtractResponse {
                units,
                persisted: n,
                diff,
            })
        }
        Err(e) => db_err(e),
    }
}

/// POST /v1/gameloc/inject
async fn inject(
    state: web::Data<AppState>,
    req: HttpRequest,
    body: web::Json<InjectRequest>,
) -> HttpResponse {
    if let Err((sc, eb)) = rbac::enforce(&state.rbac, &req, "/v1/gameloc/inject", "POST").await {
        return HttpResponse::build(sc).json(eb);
    }
    let adapter = match adapter_for(&body.engine, &body.opts) {
        Ok(a) => a,
        Err(e) => return gameloc_err(e),
    };
    let pairs: Vec<(String, String)> = body
        .translations
        .iter()
        .map(|t| (t.unit_id.clone(), t.text.clone()))
        .collect();
    match adapter.inject(&body.content, &pairs) {
        Ok(content) => HttpResponse::Ok().json(InjectResponse { content }),
        Err(e) => gameloc_err(e),
    }
}

/// GET /v1/gameloc/units
async fn units(
    state: web::Data<AppState>,
    req: HttpRequest,
    q: web::Query<UnitsQuery>,
) -> HttpResponse {
    if let Err((sc, eb)) = rbac::enforce(&state.rbac, &req, "/v1/gameloc/units", "GET").await {
        return HttpResponse::build(sc).json(eb);
    }
    let limit = q.limit.clamp(1, 1000);
    let offset = q.offset.max(0);
    match db::list_units(&state.pool, q.project_id, &q.engine, limit, offset).await {
        Ok(list) => {
            let count = list.len();
            HttpResponse::Ok().json(UnitsResponse { units: list, count })
        }
        Err(e) => db_err(e),
    }
}

/// GET /v1/gameloc/snapshot
async fn snapshot(
    state: web::Data<AppState>,
    req: HttpRequest,
    q: web::Query<SnapshotQuery>,
) -> HttpResponse {
    if let Err((sc, eb)) = rbac::enforce(&state.rbac, &req, "/v1/gameloc/snapshot", "GET").await {
        return HttpResponse::build(sc).json(eb);
    }
    match db::fetch_snapshot(&state.pool, q.project_id, &q.engine).await {
        Ok(snap) => HttpResponse::Ok().json(SnapshotResponse {
            project_id: q.project_id,
            engine: q.engine.clone(),
            snapshot: snap,
        }),
        Err(e) => db_err(e),
    }
}

/// POST /v1/gameloc/diff（dry-run：只比对不落库）
async fn diff(
    state: web::Data<AppState>,
    req: HttpRequest,
    body: web::Json<ExtractRequest>,
) -> HttpResponse {
    if let Err((sc, eb)) = rbac::enforce(&state.rbac, &req, "/v1/gameloc/diff", "POST").await {
        return HttpResponse::build(sc).json(eb);
    }
    let adapter = match adapter_for(&body.engine, &body.opts) {
        Ok(a) => a,
        Err(e) => return gameloc_err(e),
    };
    let units = match adapter.extract(&body.content) {
        Ok(u) => u,
        Err(e) => return gameloc_err(e),
    };
    let prev = match db::fetch_snapshot(&state.pool, body.project_id, &body.engine).await {
        Ok(p) => p,
        Err(e) => return db_err(e),
    };
    HttpResponse::Ok().json(diff_snapshots(&units, &prev))
}

/// 路由装配（main 与测试共用，保证测的是真实路由表）。
pub fn configure_app(cfg: &mut web::ServiceConfig) {
    cfg.route("/healthz", web::get().to(healthz))
        .route("/readyz", web::get().to(readyz))
        .route("/v1/gameloc/extract", web::post().to(extract))
        .route("/v1/gameloc/inject", web::post().to(inject))
        .route("/v1/gameloc/units", web::get().to(units))
        .route("/v1/gameloc/snapshot", web::get().to(snapshot))
        .route("/v1/gameloc/diff", web::post().to(diff));
}
