//! T-27: task-service 4 条核心路由的请求级覆盖（本地可跑，不连真实 PG）
//!
//! 引用: CATs_WBS_Sprint4_跟踪_v1.0.md T-27（POST/GET /v1/tasks、GET/PATCH /v1/tasks/{id}）
//! 引用: tests/integration.rs `build_state_no_pool` 先例（connect_lazy，不真连 PG）
//!
//! 形态设计:
//! - RBAC inline enforce 在 DB 访问之前（handlers.rs），故 401/403/400 路径
//!   可用 lazy pool 完整走真实路由 + 真实 extractor，无需 PG。
//! - 201/200 成功路径需真实 DB —— 由 tests/e2e_real_pg.rs（CI real-PG job）覆盖。
//!
//! 凭据契约: X-Cats-User-Id + X-Cats-Roles（边缘注入，per ULYS-45 阶段二）。

use actix_web::{test as actix_test, web, App};
use serde_json::{json, Value};
use task_service::handlers::{configure_app, AppState};
use uuid::Uuid;

fn build_state() -> AppState {
    let pool = sqlx::postgres::PgPoolOptions::new()
        .max_connections(1)
        .connect_lazy("postgres://invalid:***@127.0.0.1:1/invalid")
        .expect("lazy connect");
    AppState::new_with_buffer(pool, 16)
}

macro_rules! init_app {
    () => {{
        let data = web::Data::new(build_state());
        actix_test::init_service(App::new().configure(move |cfg| configure_app(cfg, data.clone())))
            .await
    }};
}

fn valid_create_body() -> Value {
    json!({
        "project_id": Uuid::new_v4(),
        "task_type": "translate",
        "input_payload": {}
    })
}

/// ① POST /v1/tasks 未认证 → 401
#[actix_web::test]
async fn t27_post_tasks_unauthenticated_401() {
    let app = init_app!();
    let req = actix_test::TestRequest::post()
        .uri("/v1/tasks")
        .set_json(valid_create_body())
        .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status(), 401);
}

/// ② GET /v1/tasks 未认证 → 401
#[actix_web::test]
async fn t27_list_tasks_unauthenticated_401() {
    let app = init_app!();
    let req = actix_test::TestRequest::get().uri("/v1/tasks").to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status(), 401);
}

/// ③ GET /v1/tasks/{id} 未认证 → 401
#[actix_web::test]
async fn t27_get_task_unauthenticated_401() {
    let app = init_app!();
    let req = actix_test::TestRequest::get()
        .uri(&format!("/v1/tasks/{}", Uuid::new_v4()))
        .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status(), 401);
}

/// ④ PATCH /v1/tasks/{id}/status 未认证 → 401
#[actix_web::test]
async fn t27_patch_status_unauthenticated_401() {
    let app = init_app!();
    let req = actix_test::TestRequest::patch()
        .uri(&format!("/v1/tasks/{}/status", Uuid::new_v4()))
        .set_json(json!({"status": "running"}))
        .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status(), 401);
}

/// ⑤ POST /v1/tasks 已认证但 input_payload 非 object → 400（校验先于 DB）
#[actix_web::test]
async fn t27_create_task_invalid_payload_400() {
    let app = init_app!();
    let mut body = valid_create_body();
    body["input_payload"] = json!(["not", "an", "object"]);
    let req = actix_test::TestRequest::post()
        .uri("/v1/tasks")
        .insert_header(("X-Cats-User-Id", Uuid::new_v4().to_string()))
        .insert_header(("X-Cats-Roles", "sponsor"))
        .set_json(body)
        .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status(), 400);
    let v: Value = actix_test::read_body_json(resp).await;
    assert_eq!(v["error"], "invalid_request");
}

/// ⑥ GET /v1/tasks/{id} Guest 角色 → 401（Guest 不算已认证，per AuthContext::is_authenticated）
#[actix_web::test]
async fn t27_get_task_guest_unauthenticated_401() {
    let app = init_app!();
    let req = actix_test::TestRequest::get()
        .uri(&format!("/v1/tasks/{}", Uuid::new_v4()))
        .insert_header(("X-Cats-User-Id", Uuid::new_v4().to_string()))
        .insert_header(("X-Cats-Roles", "guest"))
        .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status(), 401);
}
