//! Sprint 5 T-41: 请求级路由测试（无需 PG）。
//!
//! 覆盖 RBAC inline enforce 在 DB 访问之前的 401/403/400 路径 + healthz 形状。
//! lazy pool 指向不可达地址——这些路径在触 DB 前就返回，故无需真 PG。
//! 真 PG 全链路见 tests/e2e_real_pg.rs（ignored，CI e2e-real-pg job 跑）。

use actix_web::{test, web, App};
use game_localization_service::db;
use game_localization_service::handlers::{configure_app, AppState};
use serde_json::{json, Value};

const PO: &str = "msgid \"\"\nmsgstr \"\"\n\"Content-Type: text/plain; charset=UTF-8\\n\"\n\n#: scenes/main.tscn:Button.text\nmsgid \"Start Game\"\nmsgstr \"\"\n";

fn state() -> web::Data<AppState> {
    // lazy：不真连；URL 合法即可。
    let pool = db::connect_lazy("postgres://nobody:***@127.0.0.1:1/none").unwrap();
    web::Data::new(AppState::new(pool))
}

fn sponsor_headers() -> Vec<(String, String)> {
    vec![
        ("X-Cats-User-Id".into(), uuid::Uuid::new_v4().to_string()),
        ("X-Cats-Roles".into(), "Sponsor".into()),
    ]
}

async fn post_json(path: &str, body: Value, headers: Vec<(String, String)>) -> (u16, Value) {
    let app = test::init_service(App::new().app_data(state()).configure(configure_app)).await;
    let mut req = test::TestRequest::post().uri(path).set_json(&body);
    for (k, v) in headers {
        req = req.insert_header((k, v));
    }
    let resp = test::call_service(&app, req.to_request()).await;
    let status = resp.status().as_u16();
    let bytes = test::read_body(resp).await;
    let v = serde_json::from_slice(&bytes).unwrap_or(Value::Null);
    (status, v)
}

#[actix_web::test]
async fn healthz_ok_shape() {
    let app = test::init_service(App::new().app_data(state()).configure(configure_app)).await;
    let resp =
        test::call_service(&app, test::TestRequest::get().uri("/healthz").to_request()).await;
    assert_eq!(resp.status().as_u16(), 200);
    let body: Value = test::read_body_json(resp).await;
    assert_eq!(body["status"], "ok");
    assert_eq!(body["app"]["name"], "game-localization-service");
    assert!(body["app"]["version"].is_string());
}

#[actix_web::test]
async fn extract_missing_auth_401() {
    let body = json!({
        "project_id": uuid::Uuid::new_v4(),
        "engine": "godot",
        "content": PO,
    });
    let (status, v) = post_json("/v1/gameloc/extract", body, vec![]).await;
    assert_eq!(status, 401);
    assert_eq!(v["error"], "missing_authorization");
}

#[actix_web::test]
async fn extract_user_role_403() {
    // User 对 Project 只有 Read；extract 是 Update → 403。
    let body = json!({
        "project_id": uuid::Uuid::new_v4(),
        "engine": "godot",
        "content": PO,
    });
    let headers = vec![
        ("X-Cats-User-Id".into(), uuid::Uuid::new_v4().to_string()),
        ("X-Cats-Roles".into(), "User".into()),
    ];
    let (status, v) = post_json("/v1/gameloc/extract", body, headers).await;
    assert_eq!(status, 403);
    assert_eq!(v["error"], "operation_not_permitted");
}

#[actix_web::test]
async fn extract_unknown_engine_400() {
    let body = json!({
        "project_id": uuid::Uuid::new_v4(),
        "engine": "atari",
        "content": PO,
    });
    let (status, v) = post_json("/v1/gameloc/extract", body, sponsor_headers()).await;
    assert_eq!(status, 400);
    assert_eq!(v["error"], "invalid_request");
}

#[actix_web::test]
async fn extract_godot_csv_missing_locale_400() {
    let body = json!({
        "project_id": uuid::Uuid::new_v4(),
        "engine": "godot",
        "format": "csv",
        "content": "id,en\nSTART,Start Game\n",
    });
    let (status, v) = post_json("/v1/gameloc/extract", body, sponsor_headers()).await;
    assert_eq!(status, 400);
    assert_eq!(v["error"], "invalid_request");
}

#[actix_web::test]
async fn extract_unity_missing_guid_400() {
    let body = json!({
        "project_id": uuid::Uuid::new_v4(),
        "engine": "unity",
        "content": "{}",
    });
    let (status, v) = post_json("/v1/gameloc/extract", body, sponsor_headers()).await;
    assert_eq!(status, 400);
    assert_eq!(v["error"], "invalid_request");
}

#[actix_web::test]
async fn inject_missing_auth_401() {
    let body = json!({
        "project_id": uuid::Uuid::new_v4(),
        "engine": "godot",
        "content": PO,
        "translations": [{"unit_id": "Start Game", "text": "开始游戏"}],
    });
    let (status, v) = post_json("/v1/gameloc/inject", body, vec![]).await;
    assert_eq!(status, 401);
    assert_eq!(v["error"], "missing_authorization");
}

#[actix_web::test]
async fn diff_missing_auth_401() {
    let body = json!({
        "project_id": uuid::Uuid::new_v4(),
        "engine": "godot",
        "content": PO,
    });
    let (status, v) = post_json("/v1/gameloc/diff", body, vec![]).await;
    assert_eq!(status, 401);
    assert_eq!(v["error"], "missing_authorization");
}

#[actix_web::test]
async fn units_missing_auth_401() {
    let app = test::init_service(App::new().app_data(state()).configure(configure_app)).await;
    let uri = format!(
        "/v1/gameloc/units?project_id={}&engine=godot",
        uuid::Uuid::new_v4()
    );
    let resp = test::call_service(&app, test::TestRequest::get().uri(&uri).to_request()).await;
    assert_eq!(resp.status().as_u16(), 401);
    let v: Value = test::read_body_json(resp).await;
    assert_eq!(v["error"], "missing_authorization");
}

#[actix_web::test]
async fn readyz_db_down_503() {
    // lazy pool 指向不可达地址 → ping 失败 → 503（readiness 语义）。
    let app = test::init_service(App::new().app_data(state()).configure(configure_app)).await;
    let resp = test::call_service(&app, test::TestRequest::get().uri("/readyz").to_request()).await;
    assert_eq!(resp.status().as_u16(), 503);
    let body: Value = test::read_body_json(resp).await;
    assert_eq!(body["status"], "not_ready");
    assert_eq!(body["db"], "fail");
    assert_eq!(body["service"], "game-localization-service");
}
