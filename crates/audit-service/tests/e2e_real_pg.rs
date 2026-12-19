//! audit-service real-PostgreSQL e2e（WBS Sprint4 T-28）
//!
//! 引用: doc/03-详细设计/接口设计/CATs_接口设计书_v2.0.md（audit-service）
//! 参考模式: crates/notification-service/tests/integration.rs（ULYS-152 切片 B-4）
//! 装配参考: crates/audit-service/tests/rbac_audit_read.rs（同一 app_data 组合）
//!
//! 覆盖（T-28 判据：audit-service 至少 1 条 ignored real-PG 用例在 CI 真跑）:
//! - POST /v1/audit-logs/test 真写入 → GET /v1/audit-logs 真读回（写读闭环）
//! - GET  /v1/audit-logs 种子数据：occurred_at DESC 排序 + total + limit/offset
//!
//! 装配与生产同源：路由表取自 `handlers::configure`（main.rs 用的同一个函数）；
//! app_data 注册 `web::Data<AppState>` + `web::Data<PgPool>` 两样（与 main.rs /
//! rbac_audit_read.rs 的 fixtures 完全一致 —— readyz 吃 Data<PgPool>）。
//!
//! 鉴权：边缘注入头 `X-Cats-User-Id` + `X-Cats-Roles`（handlers 的
//! extract_user_id_and_roles 只读这两个头，不验 Bearer）。角色取 DatabaseLead ——
//! 权限矩阵里对 Audit 有 Read/Audit/Approve 的角色（cats-rbac default_permissions）。
//!
//! 隔离与清理：每个用例用全新 `Uuid::new_v4()` 作 org_id / event_id，
//! 测后按 id / org_id DELETE，不碰其它用例或生产数据。
//!
//! 运行：全部用例带 `#[ignore = "e2e-needs-real-pg: ..."]`，本地 `cargo test`
//! 跳过；CI 的 `e2e (real PostgreSQL)` job 以 `run_suite audit-service audit_db`
//! （DATABASE_URL 指向真 PG + --ignored）真跑。本机无 PG 时只做编译验证。

use actix_web::{test as actix_test, web, App};
use audit_service::models::KafkaAuditEvent;
use audit_service::{db, handlers, state::AppState};
use chrono::{Duration, Utc};
use serde_json::json;
use sqlx::PgPool;
use std::env;
use std::sync::Once;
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
    audit_service::db::build_pool()
        .await
        .expect("build_pool failed (check DATABASE_URL)")
}

/// 与 main.rs 同一装配：AppState（内含 pool + RbacChecker）+ 裸 PgPool。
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
    let state = web::Data::new(AppState::new(pool.clone()));
    let pool_data = web::Data::new(pool);
    App::new()
        .app_data(state)
        .app_data(pool_data)
        .configure(handlers::configure)
}

/// DatabaseLead：矩阵里对 Audit 有 Read/Audit/Approve 的角色。
fn lead_headers() -> (String, String) {
    (Uuid::new_v4().to_string(), "DatabaseLead".to_string())
}

fn with_auth(req: actix_test::TestRequest, headers: &(String, String)) -> actix_test::TestRequest {
    req.insert_header(("X-Cats-User-Id", headers.0.as_str()))
        .insert_header(("X-Cats-Roles", headers.1.as_str()))
}

fn seed_event(org_id: Uuid, action: &str, occurred_at: chrono::DateTime<Utc>) -> KafkaAuditEvent {
    KafkaAuditEvent {
        event_id: Uuid::new_v4(),
        org_id,
        actor_user_id: Some(Uuid::new_v4()),
        action: action.to_string(),
        resource_type: "task".to_string(),
        resource_id: Uuid::new_v4().to_string(),
        before_state: None,
        after_state: Some(json!({"seeded_by": "t28-e2e"})),
        ip: Some("127.0.0.1".to_string()),
        occurred_at,
        schema_version: 1,
    }
}

// =====================================================================
// 1. POST /v1/audit-logs/test → 真写入；GET /v1/audit-logs → 真读回
// =====================================================================
#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL + JWT_SECRET (real PG); run with -- --ignored"]
async fn e2e_post_test_ingest_then_list_roundtrip() {
    setup_env();
    let pool = make_pool().await;
    let headers = lead_headers();
    let app = actix_test::init_service(make_app(pool.clone())).await;

    let resource_id = Uuid::new_v4().to_string();
    let req = with_auth(
        actix_test::TestRequest::post().uri("/v1/audit-logs/test"),
        &headers,
    )
    .set_json(json!({
        "action": "e2e.t28.roundtrip",
        "resource_type": "task",
        "resource_id": resource_id,
        "after_state": {"marker": "t28"},
    }))
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200, "test ingest 应 200");
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    let audit_log_id = body["audit_log_id"]
        .as_i64()
        .expect("响应必须带 audit_log_id (i64)");

    // test ingest 内部随机生成 org_id —— 从库里读回它，再走生产 GET 端点
    let org_id: Uuid = sqlx::query_scalar("SELECT org_id FROM audit_logs WHERE id = $1")
        .bind(audit_log_id)
        .fetch_one(&pool)
        .await
        .expect("刚写入的 audit log 必须能按 id 读回");

    let req = with_auth(
        actix_test::TestRequest::get().uri(&format!("/v1/audit-logs?org_id={}&limit=50", org_id)),
        &headers,
    )
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert!(body["total"].as_i64().unwrap() >= 1);
    let items = body["items"].as_array().unwrap();
    let row = items
        .iter()
        .find(|it| it["id"].as_i64() == Some(audit_log_id))
        .expect("列表必须包含刚 ingest 的那条");
    // POST /v1/audit-logs/test 是固定形状的测试入口：action 恒为 "test.event"
    // （handlers.rs test_ingest），不随请求体变化。
    assert_eq!(row["action"], json!("test.event"));
    // resource_type / resource_id 同为固定值（test_ingest 不取请求体对应字段）
    assert_eq!(row["resource_type"], json!("test"));
    assert_eq!(row["resource_id"], json!("test-0"));
    // after_state = 整个请求体（body.into_inner()）——请求体里的 after_state
    // 字段因此嵌套一层：after_state.after_state.marker
    assert_eq!(row["after_state"]["after_state"]["marker"], json!("t28"));
    assert_eq!(row["org_id"], json!(org_id.to_string()));

    sqlx::query("DELETE FROM audit_logs WHERE id = $1")
        .bind(audit_log_id)
        .execute(&pool)
        .await
        .ok();
}

// =====================================================================
// 2. GET /v1/audit-logs → DESC 排序 + total + limit/offset
// =====================================================================
#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL + JWT_SECRET (real PG); run with -- --ignored"]
async fn e2e_get_audit_logs_seeded_desc_order_and_pagination() {
    setup_env();
    let pool = make_pool().await;
    let headers = lead_headers();
    let app = actix_test::init_service(make_app(pool.clone())).await;

    // 经生产写路径 db::insert_event 种子两条（同 org，occurred_at 相差 1h）
    let org_id = Uuid::new_v4();
    let now = Utc::now();
    let older = seed_event(org_id, "e2e.t28.older", now - Duration::hours(2));
    let newer = seed_event(org_id, "e2e.t28.newer", now - Duration::hours(1));
    db::insert_event(&pool, &older).await.expect("seed older");
    db::insert_event(&pool, &newer).await.expect("seed newer");

    // 全量：total=2，occurred_at DESC → newer 在前
    let req = with_auth(
        actix_test::TestRequest::get().uri(&format!("/v1/audit-logs?org_id={}", org_id)),
        &headers,
    )
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["total"], json!(2));
    assert_eq!(body["limit"], json!(50), "默认 limit=50");
    assert_eq!(body["offset"], json!(0));
    let items = body["items"].as_array().unwrap();
    assert_eq!(items.len(), 2);
    assert_eq!(
        items[0]["event_id"],
        json!(newer.event_id.to_string()),
        "必须按 occurred_at DESC：较新的在前"
    );
    assert_eq!(items[1]["event_id"], json!(older.event_id.to_string()));
    assert_eq!(items[0]["after_state"]["seeded_by"], json!("t28-e2e"));
    assert_eq!(
        items[0]["ip"],
        json!("127.0.0.1/32"),
        "INET 列经 ip::text 读回；PG 对主机地址渲染为 /32"
    );

    // 分页：limit=1&offset=1 → 只剩较旧那条，total 仍是全量 2
    let req = with_auth(
        actix_test::TestRequest::get().uri(&format!(
            "/v1/audit-logs?org_id={}&limit=1&offset=1",
            org_id
        )),
        &headers,
    )
    .to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: serde_json::Value = actix_test::read_body_json(resp).await;
    assert_eq!(body["total"], json!(2));
    assert_eq!(body["limit"], json!(1));
    assert_eq!(body["offset"], json!(1));
    let items = body["items"].as_array().unwrap();
    assert_eq!(items.len(), 1);
    assert_eq!(items[0]["event_id"], json!(older.event_id.to_string()));

    sqlx::query("DELETE FROM audit_logs WHERE org_id = $1")
        .bind(org_id)
        .execute(&pool)
        .await
        .ok();
}
