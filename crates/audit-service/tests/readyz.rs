//! audit-service 的 `/readyz` 请求级覆盖
//!
//! ## 这个缺口是什么
//!
//! audit-service 的生产路由表在 `audit_service::handlers::configure` 里 ——
//! `src/main.rs:87` 挂的就是这个函数，本文件挂的也是它，所以"服务对外暴露什么"
//! 只有一个事实来源。它注册了 4 条路由：
//!
//! | 方法 | 路径 | 覆盖状况（写入本文件时） |
//! |---|---|---|
//! | GET | `/healthz` | 已有（`tests/rbac_audit_read.rs`） |
//! | GET | `/readyz` | **零请求级用例 ← 本文件补这条** |
//! | GET | `/v1/audit-logs` | 已有（`tests/rbac_audit_read.rs`） |
//! | POST | `/v1/audit-logs/test` | 已有（`tests/rbac_audit_read.rs`） |
//!
//! `tests/rbac_audit_read.rs` 真的把 HTTP 请求打进了 handler（不是只测矩阵），
//! 但它从头到尾没有碰过 `/readyz` —— 这就是 `deploy/BACKEND_STATUS_v0.4.md`
//! §4.1t 第 3 条记的"反向缺口：生产注册了但零测试覆盖"。
//!
//! ## 为什么 `/readyz` 值得单独钉一条
//!
//! 就绪探针的语义只有一个：**依赖不可用时必须返回非 200**。
//! k8s 的 `readinessProbe` 只看状态码、不看 body，所以"body 里写着 `db: "fail"`
//! 却仍返回 200"等于骗调度器 —— Pod 会继续被派发流量，而它根本处理不了。
//!
//! 这不是假设：worker-service 与 audit-service **自身**都真实发生过这个缺陷
//! （2026-10-07 修复，per BACKEND_STATUS §4.1t）。修完之后如果没有用例守着，
//! 下一次"顺手改成 200"不会让任何检查变红。
//!
//! ## 不需要真实数据库
//!
//! `connect_lazy` 到一个必然拒绝连接的地址（127.0.0.1:1 没有监听者），
//! 查询立刻失败 —— 这正是"DB 不可用"的最短路径。
//! 所以下面两个用例**不标 `#[ignore]`**，本地 `cargo test` 直接跑。
//!
//! "DB 可用 → 200"那一半需要真 PostgreSQL，标 `#[ignore]`，由 CI 的
//! `e2e (real PostgreSQL)` job 执行。
//!
//! ## 一个必须知道的坑：lint 规则 11
//!
//! `deploy/scripts/lint-compose.py` 的规则 11 规定：**任何提到 `/healthz`
//! 的测试函数都不许断言顶层 `["service"]` 键**（`/healthz` 的统一形状是
//! `{"status","app"}`，`service` 是统一前的旧键）。但 `/readyz` 的统一形状
//! （`cats_common::ReadyResponse`）**恰好**有一个顶层 `service` 键 ——
//! 同一个键名在两处语义不同。
//!
//! 所以下面断言 `["service"]` 的那个函数体内**刻意不出现 "healthz" 字样**
//! —— 否则规则 11 会把这个合法的 `/readyz` 断言误报成"用了旧形状"。
//! 本仓库既有的 `crates/user-service/tests/readyz.rs` 是同一写法。
//!
//! 依据: deploy/BACKEND_STATUS_v0.4.md §4.1t 第 3 条；
//! `crates/common/src/lib.rs` 的 `ReadyResponse`（统一形状与状态码判定的唯一出处）

use actix_web::{http::StatusCode, test as actix_test, web, App};
use serde_json::Value;
use sqlx::postgres::PgPoolOptions;
use std::time::Duration;

/// 指向一个必然连不上的地址（127.0.0.1:1 没有监听者）。
///
/// `connect_lazy` 不会立刻建连，所以构造本身是同步且不会挂起；
/// 真正查询时才会失败。`acquire_timeout` 给测试封一个上界，避免极端
/// 情况下把套件挂住。
async fn unreachable_pool() -> sqlx::PgPool {
    PgPoolOptions::new()
        .max_connections(1)
        .acquire_timeout(Duration::from_millis(500))
        .connect_lazy("postgres://nobody:nothing@127.0.0.1:1/nothing")
        .expect("connect_lazy 不建连，不应失败")
}

/// 打一次 `/readyz`，返回 (状态码, JSON 响应体)。
///
/// 装配与生产一致：`src/main.rs` 注册了 `AppState` 与 `PgPool` **两个**
/// app_data，这里照同一份挂载，再挂上 `handlers::configure` —— 本 crate
/// 唯一的路由表。
///
/// **不在测试里重抄一份路由表**：`main.rs` 哪天少注册一条路由，测试仍然全绿，
/// 而它验证的根本不是服务实际提供的东西（per BACKEND_STATUS §4.1t-2 的教训）。
async fn call_readyz(pool: sqlx::PgPool) -> (StatusCode, Value) {
    let state = web::Data::new(audit_service::state::AppState::new(pool.clone()));
    let pool_data = web::Data::new(pool);
    let app = actix_test::init_service(
        App::new()
            .app_data(state)
            .app_data(pool_data)
            .configure(audit_service::handlers::configure),
    )
    .await;
    let req = actix_test::TestRequest::get().uri("/readyz").to_request();
    let resp = actix_test::call_service(&app, req).await;
    let status = resp.status();
    let body: Value = actix_test::read_body_json(resp).await;
    (status, body)
}

/// DB 连不上 → **503** `not_ready`。
///
/// 本函数体内刻意不出现 "healthz" 字样 —— 见文件头关于 lint 规则 11 的说明。
#[actix_web::test]
async fn readyz_returns_503_when_db_is_unreachable() {
    let pool = unreachable_pool().await;
    let (status, body) = call_readyz(pool).await;

    assert_eq!(
        status,
        StatusCode::SERVICE_UNAVAILABLE,
        "DB 连不上时就绪探针必须失败。把 503 改回 200 会让 k8s 在数据库故障期间 \
         继续往这个 Pod 派流量 —— 这正是 2026-10-07 修掉的那个缺陷"
    );
    assert_eq!(body["status"], "not_ready", "body 也必须说 not_ready");
    assert_eq!(body["db"], "fail");
    assert_eq!(body["service"], "audit-service");
}

/// 顶层键必须与 `cats_common::ReadyResponse` 逐项一致。
///
/// 各服务自己写一遍这个结构体会立刻漂移（字段、状态词、状态码各不相同），
/// 于是"就绪探针"退化成"每个服务各写各的、其中几个在说谎"。
#[actix_web::test]
async fn readyz_shape_matches_shared_ready_response() {
    let pool = unreachable_pool().await;
    let (_status, body) = call_readyz(pool).await;

    let obj = body.as_object().expect("顶层必须是对象");
    let mut keys: Vec<&str> = obj.keys().map(|k| k.as_str()).collect();
    keys.sort_unstable();
    assert_eq!(
        keys,
        vec!["db", "service", "status"],
        "顶层键必须与 cats_common::ReadyResponse 一致，否则各服务形状会漂移，运维看板就废了"
    );
}

/// DB 可用 → **200** `ready`。需要真 PostgreSQL。
#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL + JWT_SECRET (real PG); run with -- --ignored"]
async fn readyz_returns_200_when_db_is_reachable() {
    let pool = audit_service::db::build_pool()
        .await
        .expect("build_pool failed（检查 DATABASE_URL）");
    let (status, body) = call_readyz(pool).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["status"], "ready");
    assert_eq!(body["db"], "ok");
}
