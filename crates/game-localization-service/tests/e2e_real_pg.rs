//! Sprint 5 T-41: 真 PG 端到端（ignored — CI e2e-real-pg job 用真 PG 跑）。
//!
//! 前置: DATABASE_URL 指向已应用 project_db 迁移的库
//! （init-databases.sh 已含 20261219_0001_game_locale_units.sql）。
//! 本地: `cargo test -p game-localization-service --test e2e_real_pg -- --ignored`
//!
//! 覆盖: extract→upsert→units→snapshot→diff（增量）→inject（回写）全链路。
//! 每个测试用独立 project_id（FK → projects，先种子一行）避免串扰。

use actix_web::{test, web, App};
use game_localization_service::db;
use game_localization_service::handlers::{configure_app, AppState};
use serde_json::{json, Value};
use sqlx::PgPool;
use uuid::Uuid;

const PO_V1: &str = r#"# Godot translation file.
msgid ""
msgstr "Content-Type: text/plain; charset=UTF-8\n"

msgctxt "MainMenu"
msgid "Start Game"
msgstr ""

msgid "Hello {PlayerName}"
msgstr ""
"#;

const PO_V2: &str = r#"# Godot translation file.
msgid ""
msgstr "Content-Type: text/plain; charset=UTF-8\n"

msgctxt "MainMenu"
msgid "Start Game!"
msgstr ""

msgid "Brand New Entry"
msgstr ""
"#;

/// Unity YAML 样例（与 contract.rs 同形）：m_Id 稳定 → unit_id 稳定，
/// 源文本编辑走 changed 分支（设计书 §10.2 的真正用例）。
const UNITY_YAML: &str = r#"%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!114 &11400000
MonoBehaviour:
  m_ObjectHideFlags: 0
  m_Name: UITextTable
  m_Entries:
  - m_Id: 1001
    m_Localized: Hello World
    m_Metadata:
      m_Items: []
  - m_Id: 1002
    m_Localized: Press {0} to continue
"#;

fn database_url() -> String {
    std::env::var("DATABASE_URL")
        .expect("DATABASE_URL required for e2e_real_pg (real PG, project_db migrations applied)")
}

async fn seed_project(pool: &PgPool) -> Uuid {
    let pid = Uuid::new_v4();
    sqlx::query(
        "INSERT INTO projects (id, workspace_id, name, source_lang, target_lang, owner_user_id) \
         VALUES ($1, $2, $3, 'en', 'zh-Hans', $4)",
    )
    .bind(pid)
    .bind(Uuid::new_v4())
    .bind(format!("gameloc-e2e-{pid}"))
    .bind(Uuid::new_v4())
    .execute(pool)
    .await
    .expect("seed project");
    pid
}

fn sponsor() -> Vec<(String, String)> {
    vec![
        ("X-Cats-User-Id".into(), Uuid::new_v4().to_string()),
        ("X-Cats-Roles".into(), "Sponsor".into()),
    ]
}

macro_rules! call_post {
    ($app:expr, $path:expr, $body:expr $(,)?) => {{
        let mut req = test::TestRequest::post().uri($path).set_json(&$body);
        for (k, v) in sponsor() {
            req = req.insert_header((k, v));
        }
        let resp = test::call_service(&$app, req.to_request()).await;
        let status = resp.status().as_u16();
        let bytes = test::read_body(resp).await;
        (
            status,
            serde_json::from_slice::<Value>(&bytes).unwrap_or(Value::Null),
        )
    }};
}

macro_rules! call_get {
    ($app:expr, $uri:expr $(,)?) => {{
        let mut req = test::TestRequest::get().uri($uri);
        for (k, v) in sponsor() {
            req = req.insert_header((k, v));
        }
        let resp = test::call_service(&$app, req.to_request()).await;
        let status = resp.status().as_u16();
        let bytes = test::read_body(resp).await;
        (
            status,
            serde_json::from_slice::<Value>(&bytes).unwrap_or(Value::Null),
        )
    }};
}

macro_rules! app_with_pool {
    ($pool:expr) => {
        test::init_service(
            App::new()
                .app_data(web::Data::new(AppState::new($pool.clone())))
                .configure(configure_app),
        )
        .await
    };
}

#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL (real PG, project_db migrations applied); run with -- --ignored"]
async fn extract_persist_units_snapshot_flow() {
    let pool = db::connect_lazy(&database_url()).unwrap();
    let pid = seed_project(&pool).await;
    let app = app_with_pool!(pool);

    // 首次 extract：2 单元，全部 added，落库 2 条。
    let (s, ev) = call_post!(
        app,
        "/v1/gameloc/extract",
        json!({"project_id": pid, "engine": "godot", "content": PO_V1}),
    );
    assert_eq!(s, 200, "extract: {ev}");
    assert_eq!(ev["persisted"], 2);
    assert_eq!(ev["units"].as_array().unwrap().len(), 2);
    assert_eq!(ev["diff"]["added"].as_array().unwrap().len(), 2);
    assert_eq!(ev["diff"]["changed"].as_array().unwrap().len(), 0);

    // units 列表：2 条，集合与 extract 一致（ORDER BY unit_id 走 PG collation，
    // 不必然是字节序，故断言集合相等而非硬编码顺序）；无 orphan。
    let (s, v) = call_get!(
        app,
        &format!("/v1/gameloc/units?project_id={pid}&engine=godot"),
    );
    assert_eq!(s, 200, "units: {v}");
    assert_eq!(v["count"], 2);
    let mut ids: Vec<String> = v["units"]
        .as_array()
        .unwrap()
        .iter()
        .map(|u| u["unit_id"].as_str().unwrap().to_string())
        .collect();
    let mut expected: Vec<String> = ev["units"]
        .as_array()
        .unwrap()
        .iter()
        .map(|u| u["unit_id"].as_str().unwrap().to_string())
        .collect();
    ids.sort();
    expected.sort();
    assert_eq!(ids, expected, "units 集合与 extract 一致");
    assert!(v["units"]
        .as_array()
        .unwrap()
        .iter()
        .all(|u| u["orphaned_at"].is_null()));

    // snapshot：2 条 hash。
    let (s, v) = call_get!(
        app,
        &format!("/v1/gameloc/snapshot?project_id={pid}&engine=godot"),
    );
    assert_eq!(s, 200, "snapshot: {v}");
    assert_eq!(v["snapshot"].as_object().unwrap().len(), 2);

    // 幂等重抽：unchanged=2，added/changed/orphaned=0。
    let (s, v) = call_post!(
        app,
        "/v1/gameloc/extract",
        json!({"project_id": pid, "engine": "godot", "content": PO_V1}),
    );
    assert_eq!(s, 200);
    assert_eq!(v["diff"]["unchanged"].as_array().unwrap().len(), 2);
    assert_eq!(v["diff"]["added"].as_array().unwrap().len(), 0);
}

#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL (real PG, project_db migrations applied); run with -- --ignored"]
async fn diff_detects_change_add_orphan() {
    let pool = db::connect_lazy(&database_url()).unwrap();
    let pid = seed_project(&pool).await;
    let app = app_with_pool!(pool);

    let (s, _) = call_post!(
        app,
        "/v1/gameloc/extract",
        json!({"project_id": pid, "engine": "godot", "content": PO_V1}),
    );
    assert_eq!(s, 200);

    // dry-run diff（不落库）。设计书 §3：Godot unit_id = {ctx}/{msgid_hash}，
    // msgid 即身份（gettext 语义）——源文本编辑 = 新 unit_id（added）+ 旧单元 orphaned，
    // 故 PO 路径 changed≡0；changed 分支由下方 Unity 稳定 ID 路径覆盖。
    // Start Game→Start Game!（added）、Brand New Entry（added）、Hello {PlayerName} 消失（orphaned）。
    let (s, v) = call_post!(
        app,
        "/v1/gameloc/diff",
        json!({"project_id": pid, "engine": "godot", "content": PO_V2}),
    );
    assert_eq!(s, 200, "diff: {v}");
    assert_eq!(v["changed"].as_array().unwrap().len(), 0);
    assert_eq!(v["added"].as_array().unwrap().len(), 2);
    assert_eq!(v["orphaned"].as_array().unwrap().len(), 1);

    // diff 不落库：snapshot 仍是 V1 的 2 条。
    let (s, v) = call_get!(
        app,
        &format!("/v1/gameloc/snapshot?project_id={pid}&engine=godot"),
    );
    assert_eq!(s, 200);
    assert_eq!(v["snapshot"].as_object().unwrap().len(), 2);

    // 真 extract V2：orphan 标记落库（宽限期，不物理删除）。
    let (s, v) = call_post!(
        app,
        "/v1/gameloc/extract",
        json!({"project_id": pid, "engine": "godot", "content": PO_V2}),
    );
    assert_eq!(s, 200);
    assert_eq!(v["persisted"], 2);
    let (s, v) = call_get!(
        app,
        &format!("/v1/gameloc/units?project_id={pid}&engine=godot&limit=100"),
    );
    assert_eq!(s, 200);
    assert_eq!(v["count"], 3, "orphan 保留在表内（2 活跃 + 1 orphan）");
    let orphan_count = v["units"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|u| !u["orphaned_at"].is_null())
        .count();
    assert_eq!(orphan_count, 1);

    // Unity 稳定 ID 路径（unity://{guid}#{m_Id}）：源文本编辑 unit_id 不变、
    // content_hash 变 → changed=1（设计书 §10.2 增量抽取的真正用例）。
    let (s, _) = call_post!(
        app,
        "/v1/gameloc/extract",
        json!({"project_id": pid, "engine": "unity", "content": UNITY_YAML, "unity_guid": "e2eguid001"}),
    );
    assert_eq!(s, 200);
    let edited = UNITY_YAML.replace("m_Localized: Hello World", "m_Localized: Hello World!");
    let (s, v) = call_post!(
        app,
        "/v1/gameloc/diff",
        json!({"project_id": pid, "engine": "unity", "content": edited, "unity_guid": "e2eguid001"}),
    );
    assert_eq!(s, 200, "unity diff: {v}");
    assert_eq!(v["changed"].as_array().unwrap().len(), 1);
    assert_eq!(v["added"].as_array().unwrap().len(), 0);
    assert_eq!(v["orphaned"].as_array().unwrap().len(), 0);
}

#[actix_web::test]
#[ignore = "e2e-needs-real-pg: requires DATABASE_URL (real PG, project_db migrations applied); run with -- --ignored"]
async fn inject_roundtrip_byte_preserving() {
    let pool = db::connect_lazy(&database_url()).unwrap();
    let pid = seed_project(&pool).await;
    let app = app_with_pool!(pool);

    let (s, v) = call_post!(
        app,
        "/v1/gameloc/extract",
        json!({"project_id": pid, "engine": "godot", "content": PO_V1}),
    );
    assert_eq!(s, 200);
    let units = v["units"].as_array().unwrap().clone();
    let start_unit = units
        .iter()
        .find(|u| u["source_text"] == "Start Game")
        .expect("Start Game unit");
    let uid = start_unit["unit_id"].as_str().unwrap();

    let (s, v) = call_post!(
        app,
        "/v1/gameloc/inject",
        json!({
            "project_id": pid,
            "engine": "godot",
            "content": PO_V1,
            "translations": [{"unit_id": uid, "text": "开始游戏"}],
        }),
    );
    assert_eq!(s, 200, "inject: {v}");
    let out = v["content"].as_str().unwrap();
    assert!(out.contains("msgstr \"开始游戏\""), "译文已回写: {out}");
    assert!(out.contains("msgid \"Start Game\""), "msgid 不变");
    assert!(
        out.contains("msgid \"Hello {PlayerName}\""),
        "未触及条目字节级保持"
    );
}
