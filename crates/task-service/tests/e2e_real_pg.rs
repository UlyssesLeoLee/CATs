//! task-service real-PostgreSQL e2e（WBS Sprint4 T-27 / T-28）
//!
//! 引用: doc/03-详细设计/接口设计/CATs_接口设计书_v2.0.md §3.4（task-service）
//! 引用: doc/05-其他/MVP商业版/_slice_b2_task.md（切片 B-2 状态机）
//! 参考模式: crates/notification-service/tests/integration.rs（ULYS-152 切片 B-4）
//!
//! 覆盖（T-27 判据：4 条请求级路由用例，全部真打生产 handler）:
//! - POST  /v1/tasks              → 201 + pending 任务视图
//! - GET   /v1/tasks              → 200 + project_id/status 过滤 + 分页元信息
//! - GET   /v1/tasks/{id}         → 200 详情 / 404 task_not_found
//! - PATCH /v1/tasks/{id}/status  → 200 状态机推进 / 409 终态不可再变更
//! - GET   /healthz               → 200（统一形状，自报 task-service）
//!
//! 装配与生产同源：路由表取自 `handlers::configure_app`（main.rs 用的同一个
//! 函数，内部自注册 `web::Data<AppState>`），不在测试里重抄路由 ——
//! 见 handlers.rs「唯一生成表」一节对路由漂移陷阱的说明。
//!
//! 鉴权：边缘注入头 `X-Cats-User-Id` + `X-Cats-Roles`（task-service/src/rbac.rs
//! 的 enforce 只读这两个头，不验 Bearer）。角色取 Sponsor —— 权限矩阵里
//! 唯一对 Task 有 Create/Update 的角色（cats-rbac default_permissions）。
//!
//! 隔离与清理：每个用例用全新 `Uuid::new_v4()` 作 project_id（tasks.project_id
//! 无 FK，不需要先建 project），测后 `DELETE FROM tasks WHERE project_id = $1`。
//!
//! 运行：本文件全部用例带 `#[ignore = "e2e-needs-real-pg: ..."]`，本地
//! `cargo test` 跳过；CI 的 `e2e (real PostgreSQL)` job 以
//! `run_suite task-service task_db`（DATABASE_URL 指向真 PG + --ignored）真跑。
//! 本机无 PG 时只做编译验证（cargo test -p task-service --no-run）。

use actix_web::{test as actix_test, web, App};
use serde_json::json;
use sqlx::PgPool;
use std::env;
use std::sync::Once;
use task_service::{handlers, AppState};
use uuid::Uuid;

fn setup_env() {
    static INIT: Once = Once::new();
    INIT.call_once(|| {
        if env::var("DATABASE_URL").is_err() {
            panic!("DATABASE_URL must be set for e2e tests");
        }
    });
}

async fn make_pool() -> PgPool {
    task_service::db::build_pool()
        .await
        .expect("build_pool failed (check DATABASE_URL)")
}

/// 与 main.rs 同一装配：`configure_app` 内部注册 `web::Data<AppState>`。
fn make_app(
    pool: PgPool,
) -> App<
    impl actix_web::dev::ServiceFactory<
        actix_web::dev::ServiceRequest,
        Config = (),
        Response = actix_web::dev::ServiceResponse<actix_web::body::BoxBody>,
        Error = actix_web::Error,
        InitError = (),
    >,
> {
    let state = web::Data::new(AppState::new(pool));
    App::new().configure(move |c| handlers::configure_app(c, state.clone()))
}

/// Sponsor：矩阵里唯一对 Task 有 Create/Update 的角色。
fn sponsor_headers() -> (String, String) {
    (Uuid::new_v4().to_string(), "Sponsor".to_string())
}

fn with_auth(req: actix_test::TestRequest, headers: &(String, String)) -> actix_test::TestRequest {
    req.insert_header(("X-Cats-User-Id", headers.0.as_str()))
        .insert_header(("X-Cats-Roles", headers.1.as_str()))
}

async fn cleanup(pool: &PgPool, project_id: Uuid) {
    sqlx::query("DELETE FROM tasks WHERE project_id = $1")
        .bind(project_id)
        .execute(pool)
        .await
        .ok();
}

/// 构造「经生产 POST 端点建一条 pending 任务」的请求。
/// （不在此处 call_service：那需要给 app 写 `Service<actix_http::Request>`
///  约束，而 actix-http 不是本 crate 的直接依赖 —— 由各用例自己打进 app。）
fn create_task_request(headers: &(String, String), project_id: Uuid) -> actix_test::TestRequest {
    with_auth(actix_test::TestRequest::post().uri("/v1/tasks"), headers).set_json(json!({
        "project_id": project_id,
        "task_type": "translate",
        "input_payload": {"source_lang": "en", "target_lang": "zh"},
    }))
}

// =====================================================================
// 1. POST /v1/tasks → 201 + pending
// =====================================================================
#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL + JWT_SECRET (real PG); run with -- --ignored"]
async fn e2e_post_v1_tasks_returns_201_pending() {
    setup_env();
    let pool = make_pool().await;
    let project_id = Uuid::new_v4();
    let headers = sponsor_headers();
    let app = actix_test::init_service(make_app(pool.clone())).await;

    let resp =
        actix_test::call_service(&app, create_task_request(&headers, project_id).to_request())
            .await;
    assert_eq!(resp.status().as_u16(), 201, "POST /v1/tasks 应 201");
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert!(body["id"].as_str().is_some(), "响应必须带 task id");
    assert_eq!(body["project_id"], json!(project_id.to_string()));
    assert_eq!(body["task_type"], json!("translate"));
    assert_eq!(body["status"], json!("pending"), "新建任务默认 pending");
    assert_eq!(body["progress"], json!(0));
    assert_eq!(
        body["input_payload"],
        json!({"source_lang": "en", "target_lang": "zh"}),
        "input_payload 必须原样落库并回显"
    );

    cleanup(&pool, project_id).await;
}

// =====================================================================
// 2. GET /v1/tasks → 200 + 过滤 + 分页元信息
// =====================================================================
#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL + JWT_SECRET (real PG); run with -- --ignored"]
async fn e2e_get_v1_tasks_lists_created_task_with_filters() {
    setup_env();
    let pool = make_pool().await;
    let project_id = Uuid::new_v4();
    let headers = sponsor_headers();
    let app = actix_test::init_service(make_app(pool.clone())).await;

    let resp =
        actix_test::call_service(&app, create_task_request(&headers, project_id).to_request())
            .await;
    assert_eq!(resp.status().as_u16(), 201, "POST /v1/tasks 应 201");
    let created: serde_json::Value = actix_test::read_body_json(resp).await;
    let task_id = created["id"].as_str().unwrap().to_string();

    // project_id 过滤：只应看到本用例建的那条
    let req = with_auth(
        actix_test::TestRequest::get().uri(&format!(
            "/v1/tasks?project_id={}&limit=10&offset=0",
            project_id
        )),
        &headers,
    )
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["total"], json!(1));
    assert_eq!(body["limit"], json!(10));
    assert_eq!(body["offset"], json!(0));
    let items = body["items"].as_array().unwrap();
    assert_eq!(items.len(), 1);
    assert_eq!(items[0]["id"], json!(task_id));

    // status 过滤：pending 命中 1，completed 命中 0
    let req = with_auth(
        actix_test::TestRequest::get().uri(&format!(
            "/v1/tasks?project_id={}&status=pending",
            project_id
        )),
        &headers,
    )
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["total"], json!(1));

    let req = with_auth(
        actix_test::TestRequest::get().uri(&format!(
            "/v1/tasks?project_id={}&status=completed",
            project_id
        )),
        &headers,
    )
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["total"], json!(0));

    cleanup(&pool, project_id).await;
}

// =====================================================================
// 3. GET /v1/tasks/{id} → 200 详情 / 404
// =====================================================================
#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL + JWT_SECRET (real PG); run with -- --ignored"]
async fn e2e_get_v1_tasks_id_returns_task_and_404_for_unknown() {
    setup_env();
    let pool = make_pool().await;
    let project_id = Uuid::new_v4();
    let headers = sponsor_headers();
    let app = actix_test::init_service(make_app(pool.clone())).await;

    let resp =
        actix_test::call_service(&app, create_task_request(&headers, project_id).to_request())
            .await;
    assert_eq!(resp.status().as_u16(), 201, "POST /v1/tasks 应 201");
    let created: serde_json::Value = actix_test::read_body_json(resp).await;
    let task_id = created["id"].as_str().unwrap().to_string();

    let req = with_auth(
        actix_test::TestRequest::get().uri(&format!("/v1/tasks/{}", task_id)),
        &headers,
    )
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["id"], json!(task_id));
    assert_eq!(body["project_id"], json!(project_id.to_string()));
    assert_eq!(body["status"], json!("pending"));
    assert_eq!(
        body["input_payload"],
        json!({"source_lang": "en", "target_lang": "zh"})
    );

    // 不存在的 id → 404 task_not_found（错误码表 v1.0 §3）
    let unknown = Uuid::new_v4();
    let req = with_auth(
        actix_test::TestRequest::get().uri(&format!("/v1/tasks/{}", unknown)),
        &headers,
    )
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 404);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["error"], json!("task_not_found"));

    cleanup(&pool, project_id).await;
}

// =====================================================================
// 4. PATCH /v1/tasks/{id}/status → 状态机 + 409 终态
// =====================================================================
#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL + JWT_SECRET (real PG); run with -- --ignored"]
async fn e2e_patch_v1_tasks_id_status_lifecycle_and_terminal_409() {
    setup_env();
    let pool = make_pool().await;
    let project_id = Uuid::new_v4();
    let headers = sponsor_headers();
    let app = actix_test::init_service(make_app(pool.clone())).await;

    let resp =
        actix_test::call_service(&app, create_task_request(&headers, project_id).to_request())
            .await;
    assert_eq!(resp.status().as_u16(), 201, "POST /v1/tasks 应 201");
    let created: serde_json::Value = actix_test::read_body_json(resp).await;
    let task_id = created["id"].as_str().unwrap().to_string();
    let uri = format!("/v1/tasks/{}/status", task_id);

    // pending → running（progress 42，started_at 由 db 层自动维护）
    let req = with_auth(actix_test::TestRequest::patch().uri(&uri), &headers)
        .set_json(json!({"status": "running", "progress": 42}))
        .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["status"], json!("running"));
    assert_eq!(body["progress"], json!(42));
    assert!(
        body["started_at"].as_str().is_some(),
        "running 必须落 started_at"
    );

    // running → completed（终态：progress 100 + output_payload + completed_at）
    let req = with_auth(actix_test::TestRequest::patch().uri(&uri), &headers)
        .set_json(json!({
            "status": "completed",
            "progress": 100,
            "output_payload": {"translated": true},
        }))
        .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["status"], json!("completed"));
    assert_eq!(body["progress"], json!(100));
    assert_eq!(body["output_payload"], json!({"translated": true}));
    assert!(
        body["completed_at"].as_str().is_some(),
        "终态必须落 completed_at"
    );

    // 终态后再变更 → 409 invalid_state_transition（切片 B-2 状态机）
    let req = with_auth(actix_test::TestRequest::patch().uri(&uri), &headers)
        .set_json(json!({"status": "running"}))
        .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 409);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["error"], json!("invalid_state_transition"));

    cleanup(&pool, project_id).await;
}

// =====================================================================
// 5. GET /healthz → 200（统一形状）
// =====================================================================
#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL + JWT_SECRET (real PG); run with -- --ignored"]
async fn e2e_healthz_reports_task_service() {
    setup_env();
    let pool = make_pool().await;
    let app = actix_test::init_service(make_app(pool)).await;

    let req = actix_test::TestRequest::get().uri("/healthz").to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["status"], json!("ok"));
    assert_eq!(body["app"]["name"], json!("task-service"));
    assert!(body["app"]["version"].as_str().is_some());
}
