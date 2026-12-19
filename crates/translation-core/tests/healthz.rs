//! translation-core `/healthz` 请求级覆盖（Sprint 4 T-26）
//!
//! 此前本服务的 healthz 是 main.rs 里的私有 fn，集成测试够不着 ——
//! 「形状统一」只有 lint 的静态解析在守，没有一条真发请求的用例。
//! T-26 把 handler 移入 `translation_core::healthz`，这里钉三件事：
//! 1. 200 + 顶层键恰好 {status, app}（不许多也不许少）；
//! 2. app.name 自报 translation-core（不是 cats-common —— 2026-10-05 的坑）；
//! 3. app.version 与本 crate 版本一致。
//!
//! 不依赖 DB/gRPC，本地可跑。

use actix_web::{test as actix_test, web, App};
use serde_json::Value;

#[actix_web::test]
async fn healthz_returns_unified_shape() {
    let app = actix_test::init_service(App::new().route(
        "/healthz",
        web::get().to(translation_core::healthz::healthz),
    ))
    .await;
    let req = actix_test::TestRequest::get().uri("/healthz").to_request();
    let resp = actix_test::call_service(&app, req).await;
    assert_eq!(resp.status(), 200, "/healthz 必须 200");
    let body: Value = actix_test::read_body_json(resp).await;
    let obj = body.as_object().expect("body 必须是 JSON object");
    let mut keys: Vec<&str> = obj.keys().map(|s| s.as_str()).collect();
    keys.sort();
    assert_eq!(
        keys,
        vec!["app", "status"],
        "顶层键必须恰好是 status+app（全仓统一形状）"
    );
    assert_eq!(body["status"], "ok");
    assert_eq!(
        body["app"]["name"], "translation-core",
        "app.name 必须自报本服务，不能是 cats-common（AppMeta::current() 的坑）"
    );
    assert_eq!(body["app"]["version"], translation_core::VERSION);
    let app_obj = body["app"].as_object().expect("app 必须是 object");
    let mut app_keys: Vec<&str> = app_obj.keys().map(|s| s.as_str()).collect();
    app_keys.sort();
    assert_eq!(app_keys, vec!["name", "version"]);
}
