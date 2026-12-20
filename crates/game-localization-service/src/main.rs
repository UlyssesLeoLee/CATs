//! game-localization-service 启动入口（Sprint 4 T-38 骨架 → Sprint 5 T-41 Phase 2a）。
//!
//! 端口: GAMELOC_PORT (default 8098) / 绑定: GAMELOC_BIND_ADDR (default 0.0.0.0)。
//! DB: DATABASE_URL 必填（fail-fast，同 task/project-service 模式），挂载 project_db。
//! 健康检查: GET /healthz (liveness, 不查 DB) / GET /readyz (readiness, ping DB)。
//! 业务路由: /v1/gameloc/{extract,inject,units,snapshot,diff}（见 handlers）。

use actix_web::{web, App, HttpServer};
use game_localization_service::db;
use game_localization_service::handlers::{configure_app, AppState};

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    // R34-15: binary 自检旗标（compose healthcheck 用，纯 std，不连 DB）。
    let port = std::env::var("GAMELOC_PORT")
        .ok()
        .and_then(|s| s.parse::<u16>().ok())
        .unwrap_or(8098);
    cats_common::healthcheck::maybe_run("GAMELOC_PORT", &port.to_string());

    cats_common::init_tracing();
    let bind_addr = std::env::var("GAMELOC_BIND_ADDR").unwrap_or_else(|_| "0.0.0.0".to_string());
    let database_url = std::env::var("DATABASE_URL")
        .expect("DATABASE_URL required (project_db, game_locale_units 挂载; fail-fast per T-41)");
    let pool = db::connect_lazy(&database_url).expect("DATABASE_URL invalid");
    let state = web::Data::new(AppState::new(pool));

    let bind = format!("{bind_addr}:{port}");
    tracing::info!("game-localization-service listening on {bind}");
    HttpServer::new(move || App::new().app_data(state.clone()).configure(configure_app))
        .bind(&bind)?
        .run()
        .await
}
