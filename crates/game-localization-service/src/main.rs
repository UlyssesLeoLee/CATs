//! game-localization-service 服务壳（Sprint 4 T-38 骨架）。
//!
//! 当前仅 healthz/readyz；extract/inject HTTP 端点与 project_db 持久化
//! 在 Phase 2 接线（设计书 §8 API）。端口: GAMELOC_PORT（默认 8098；8095 已被 office-converter 占用）。

use actix_web::{web, App, HttpResponse, HttpServer};
use cats_common::ReadyResponse;
use serde::Serialize;

/// 健康检查响应（各服务本地定义，形状全仓统一 —— cats_common 不导出此类型）
#[derive(Serialize)]
struct HealthResponse {
    status: &'static str,
    app: cats_common::AppMeta,
}

/// 响应形状 = 全仓统一后的唯一形状（per BACKEND_STATUS §4.1m，规则 10/12）：
/// `{"status":"ok","app":{"name":...,"version":...}}`
/// 用 env!("CARGO_PKG_NAME") 而非 AppMeta::current()（后者自报 cats-common）。
async fn healthz() -> HttpResponse {
    HttpResponse::Ok().json(HealthResponse {
        status: "ok",
        app: cats_common::AppMeta {
            name: env!("CARGO_PKG_NAME").to_string(),
            version: env!("CARGO_PKG_VERSION").to_string(),
        },
    })
}

async fn readyz() -> HttpResponse {
    // 骨架阶段无外部依赖（DB/Kafka 接线在 Phase 2），启动即就绪。
    HttpResponse::Ok().json(ReadyResponse::new(env!("CARGO_PKG_NAME"), true))
}

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    let port: u16 = std::env::var("GAMELOC_PORT")
        .ok()
        .and_then(|p| p.parse().ok())
        .unwrap_or(8098);
    tracing::info!("game-localization-service listening on 0.0.0.0:{port}");
    HttpServer::new(|| {
        App::new()
            .route("/healthz", web::get().to(healthz))
            .route("/readyz", web::get().to(readyz))
    })
    .bind(("0.0.0.0", port))?
    .run()
    .await
}
