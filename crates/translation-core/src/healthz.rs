//! `/healthz` — 存活探针（Sprint 4 T-26 从 main.rs 移入 lib，可请求级测试）
//!
//! 响应形状 = 全仓统一后的唯一形状（per BACKEND_STATUS §4.1m，lint 规则 10/12）：
//! `{"status":"ok","app":{"name":...,"version":...}}`
//!
//! 用 `env!("CARGO_PKG_NAME")` 而不是 `AppMeta::current()` —— 后者返回的是
//! **cats-common 自己**的包名，会让每个服务都自报 "cats-common"。

use actix_web::{HttpResponse, Responder};
use cats_common::AppMeta;
use serde::Serialize;

/// 健康检查响应（各服务本地定义，形状全仓统一 —— cats_common 不导出此类型）
#[derive(Serialize)]
struct HealthResponse {
    status: &'static str,
    app: AppMeta,
}

/// `GET /healthz` — 存活探针 + 启动探针复用
pub async fn healthz() -> impl Responder {
    HttpResponse::Ok().json(HealthResponse {
        status: "ok",
        app: AppMeta {
            name: env!("CARGO_PKG_NAME").to_string(),
            version: env!("CARGO_PKG_VERSION").to_string(),
        },
    })
}
