//! CATs serverless 共享逻辑（Vercel Functions + Neon Postgres）
//!
//! 契约对齐（改这里前先读原服务）：
//! - JWT / 登录 / refresh 轮换 / logout: crates/auth-service/src/{auth.rs,models.rs,handlers.rs,db.rs}
//! - project CRUD + 分页: crates/project-service/src/{handlers.rs,db.rs,models.rs}
//! - task dispatch/list + outbox: crates/task-service/src/{handlers.rs,db.rs,models.rs}
//! - RBAC 矩阵: crates/cats-rbac/src/lib.rs default_permissions()
//!
//! 与本地栈的差异（有意为之，MVP 范围）：
//! - 无 envoy：JWT 验签与 CORS 在函数内完成（原由边缘 jwt_authn + cors filter 承担）
//! - 审计写入（audit_log / AuditSink）不在 serverless MVP 内，本地栈保留完整审计
//! - task 创建写 outbox_event（20261220_0001 权威形状）；worker/Kafka 消费属后续阶段

use argon2::{Argon2, PasswordHash, PasswordVerifier};
use chrono::{DateTime, Utc};
use http::StatusCode;
use http_body_util::BodyExt;
use jsonwebtoken::{decode, encode, DecodingKey, EncodingKey, Header, Validation};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sqlx::postgres::PgPoolOptions;
use sqlx::{PgPool, Row};
use std::collections::HashMap;
use std::time::Duration;
use tokio::sync::OnceCell;
use uuid::Uuid;
use vercel_runtime::{Error, Request, Response, ResponseBody};

// =====================================================================
// JWT（与 auth-service models.rs / auth.rs 同形）
// =====================================================================

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct Claims {
    pub sub: String,
    pub username: String,
    pub exp: i64,
    pub iat: i64,
    pub jti: String,
    pub token_type: String,
    // 与 auth-service 同形：未配置时**不序列化**（envoy jwt_authn 见到
    // `"iss": null` 会报 "Jwt payload [iss] field is not a string" 拒签）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub iss: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub aud: Option<String>,
    pub roles: Vec<String>,
    pub roles_csv: String,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct ErrorBody {
    pub error: String,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub detail: Option<String>,
}

fn jwt_secret() -> Result<String, Error> {
    std::env::var("JWT_SECRET").map_err(|_| "JWT_SECRET env var required".into())
}

fn jwt_expiry_secs() -> i64 {
    std::env::var("JWT_EXPIRY_SECS")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(900)
}

fn jwt_refresh_expiry_secs() -> i64 {
    std::env::var("JWT_REFRESH_EXPIRY_SECS")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(604800)
}

/// M1 默认角色（与 auth-service handlers.rs default_roles_for 一致）
pub fn default_roles_for(username: &str) -> Vec<String> {
    if username == "admin" {
        vec!["User".to_string(), "Sponsor".to_string()]
    } else {
        vec!["User".to_string()]
    }
}

pub fn issue_jwt(
    user_id: Uuid,
    username: &str,
    token_type: &str,
    roles: Vec<String>,
) -> Result<(String, i64), Error> {
    let secret = jwt_secret()?;
    let now = Utc::now().timestamp();
    let expiry_secs = match token_type {
        "refresh" => jwt_refresh_expiry_secs(),
        _ => jwt_expiry_secs(),
    };
    let exp = now + expiry_secs;
    let roles_csv = roles.join(",");
    let claims = Claims {
        sub: user_id.to_string(),
        username: username.to_string(),
        exp,
        iat: now,
        jti: Uuid::new_v4().to_string(),
        token_type: token_type.to_string(),
        iss: std::env::var("JWT_ISSUER").ok(),
        aud: std::env::var("JWT_AUDIENCE").ok(),
        roles,
        roles_csv,
    };
    let token = encode(
        &Header::default(),
        &claims,
        &EncodingKey::from_secret(secret.as_bytes()),
    )
    .map_err(|e| format!("jwt encode failed: {e}").to_string())?;
    Ok((token, expiry_secs))
}

pub fn verify_jwt(token: &str) -> Result<Claims, ErrorBody> {
    let secret = jwt_secret().map_err(|e| ErrorBody {
        error: "server_error".to_string(),
        message: "internal server error".to_string(),
        detail: Some(e.to_string()),
    })?;
    let mut validation = Validation::default();
    if let Ok(issuer) = std::env::var("JWT_ISSUER") {
        validation.set_issuer(&[issuer]);
    }
    if let Ok(aud) = std::env::var("JWT_AUDIENCE") {
        validation.set_audience(&[aud]);
    }
    let data = decode::<Claims>(
        token,
        &DecodingKey::from_secret(secret.as_bytes()),
        &validation,
    )
    .map_err(|e| ErrorBody {
        error: "invalid_token".to_string(),
        message: format!("token validation failed: {e}"),
        detail: None,
    })?;
    Ok(data.claims)
}

pub fn verify_password(password: &str, hash: &str) -> bool {
    match PasswordHash::new(hash) {
        Ok(parsed) => Argon2::default()
            .verify_password(password.as_bytes(), &parsed)
            .is_ok(),
        Err(_) => false,
    }
}

// =====================================================================
// DB 池（Neon pooled URL；每函数实例懒建一次，Fluid 暖实例复用）
// =====================================================================

fn pool_opts() -> PgPoolOptions {
    PgPoolOptions::new()
        .max_connections(2)
        .acquire_timeout(Duration::from_secs(15))
        .idle_timeout(Some(Duration::from_secs(10)))
        .max_lifetime(Some(Duration::from_secs(60)))
}

static AUTH_POOL: OnceCell<PgPool> = OnceCell::const_new();
static PROJECT_POOL: OnceCell<PgPool> = OnceCell::const_new();
static TASK_POOL: OnceCell<PgPool> = OnceCell::const_new();

pub async fn auth_pool() -> Result<&'static PgPool, Error> {
    AUTH_POOL
        .get_or_try_init(|| async {
            let url = std::env::var("AUTH_DATABASE_URL")
                .map_err(|_| -> Error { "AUTH_DATABASE_URL env var required".into() })?;
            pool_opts().connect(&url).await.map_err(|e| -> Error { Box::new(e) })
        })
        .await
}

pub async fn project_pool() -> Result<&'static PgPool, Error> {
    PROJECT_POOL
        .get_or_try_init(|| async {
            let url = std::env::var("PROJECT_DATABASE_URL")
                .map_err(|_| -> Error { "PROJECT_DATABASE_URL env var required".into() })?;
            pool_opts().connect(&url).await.map_err(|e| -> Error { Box::new(e) })
        })
        .await
}

pub async fn task_pool() -> Result<&'static PgPool, Error> {
    TASK_POOL
        .get_or_try_init(|| async {
            let url = std::env::var("TASK_DATABASE_URL")
                .map_err(|_| -> Error { "TASK_DATABASE_URL env var required".into() })?;
            pool_opts().connect(&url).await.map_err(|e| -> Error { Box::new(e) })
        })
        .await
}

// =====================================================================
// auth_db 查询（与 auth-service db.rs 同 SQL）
// =====================================================================

#[derive(Debug, Clone, sqlx::FromRow)]
pub struct UserCredential {
    pub id: Uuid,
    pub username: String,
    pub password_hash: String,
    pub email: Option<String>,
    pub is_active: bool,
    pub created_at: DateTime<Utc>,
    pub updated_at: DateTime<Utc>,
}

pub async fn find_by_username(
    pool: &PgPool,
    username: &str,
) -> Result<Option<UserCredential>, sqlx::Error> {
    sqlx::query_as::<_, UserCredential>(
        r#"SELECT id, username, password_hash, email, is_active, created_at, updated_at
           FROM users_credential WHERE username = $1"#,
    )
    .bind(username)
    .fetch_optional(pool)
    .await
}

pub async fn find_by_id(pool: &PgPool, id: Uuid) -> Result<Option<UserCredential>, sqlx::Error> {
    sqlx::query_as::<_, UserCredential>(
        r#"SELECT id, username, password_hash, email, is_active, created_at, updated_at
           FROM users_credential WHERE id = $1"#,
    )
    .bind(id)
    .fetch_optional(pool)
    .await
}

pub async fn jti_is_revoked(pool: &PgPool, jti: Uuid) -> Result<bool, sqlx::Error> {
    let row = sqlx::query("SELECT 1 AS one FROM refresh_token_revoke WHERE jti = $1")
        .bind(jti)
        .fetch_optional(pool)
        .await?;
    Ok(row.is_some())
}

pub async fn revoke_jti(
    pool: &PgPool,
    jti: Uuid,
    user_id: Uuid,
    reason: &str,
) -> Result<(), sqlx::Error> {
    sqlx::query(
        r#"INSERT INTO refresh_token_revoke (jti, user_id, reason)
           VALUES ($1, $2, $3)
           ON CONFLICT (jti) DO NOTHING"#,
    )
    .bind(jti)
    .bind(user_id)
    .bind(reason)
    .execute(pool)
    .await?;
    Ok(())
}

// =====================================================================
// project_db（与 project-service db.rs 同 SQL / 同响应形状）
// =====================================================================

#[derive(Debug, Clone, sqlx::FromRow)]
pub struct ProjectRow {
    pub id: Uuid,
    pub workspace_id: Uuid,
    pub name: String,
    pub source_lang: String,
    pub target_lang: String,
    pub status: String,
    pub owner_user_id: Uuid,
    pub created_at: DateTime<Utc>,
    pub updated_at: DateTime<Utc>,
}

/// GetProjectResponse / ListProjectsItem 形状（status 非法值回落 active，同 status_enum）
pub fn project_json(p: &ProjectRow) -> Value {
    let status = match p.status.as_str() {
        "archived" => "archived",
        "completed" => "completed",
        _ => "active",
    };
    json!({
        "id": p.id.to_string(),
        "workspace_id": p.workspace_id.to_string(),
        "name": p.name,
        "source_lang": p.source_lang,
        "target_lang": p.target_lang,
        "status": status,
        "owner_user_id": p.owner_user_id.to_string(),
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    })
}

const PROJECT_COLS: &str = "id, workspace_id, name, source_lang, target_lang, status, owner_user_id, created_at, updated_at";

pub async fn project_count(pool: &PgPool, workspace_id: Option<Uuid>) -> Result<i64, sqlx::Error> {
    let total: i64 = if let Some(ws) = workspace_id {
        sqlx::query_scalar::<_, i64>("SELECT COUNT(*)::BIGINT FROM projects WHERE workspace_id = $1")
            .bind(ws)
            .fetch_one(pool)
            .await?
    } else {
        sqlx::query_scalar::<_, i64>("SELECT COUNT(*)::BIGINT FROM projects")
            .fetch_one(pool)
            .await?
    };
    Ok(total)
}

pub async fn project_list(
    pool: &PgPool,
    workspace_id: Option<Uuid>,
    page_size: i64,
    offset: i64,
) -> Result<Vec<ProjectRow>, sqlx::Error> {
    if let Some(ws) = workspace_id {
        sqlx::query_as::<_, ProjectRow>(&format!(
            "SELECT {PROJECT_COLS} FROM projects WHERE workspace_id = $1 ORDER BY created_at DESC LIMIT $2 OFFSET $3"
        ))
        .bind(ws)
        .bind(page_size)
        .bind(offset)
        .fetch_all(pool)
        .await
    } else {
        sqlx::query_as::<_, ProjectRow>(&format!(
            "SELECT {PROJECT_COLS} FROM projects ORDER BY created_at DESC LIMIT $1 OFFSET $2"
        ))
        .bind(page_size)
        .bind(offset)
        .fetch_all(pool)
        .await
    }
}

pub async fn project_find(pool: &PgPool, id: Uuid) -> Result<Option<ProjectRow>, sqlx::Error> {
    sqlx::query_as::<_, ProjectRow>(&format!(
        "SELECT {PROJECT_COLS} FROM projects WHERE id = $1"
    ))
    .bind(id)
    .fetch_optional(pool)
    .await
}

pub async fn project_create(
    pool: &PgPool,
    workspace_id: Uuid,
    name: &str,
    source_lang: &str,
    target_lang: &str,
    owner_user_id: Uuid,
) -> Result<ProjectRow, sqlx::Error> {
    sqlx::query_as::<_, ProjectRow>(&format!(
        r#"INSERT INTO projects (workspace_id, name, source_lang, target_lang, owner_user_id)
           VALUES ($1, $2, $3, $4, $5)
           RETURNING {PROJECT_COLS}"#
    ))
    .bind(workspace_id)
    .bind(name)
    .bind(source_lang)
    .bind(target_lang)
    .bind(owner_user_id)
    .fetch_one(pool)
    .await
}

/// 部分更新：None = 不变（COALESCE，与 db::update 同 SQL）
pub async fn project_update(
    pool: &PgPool,
    id: Uuid,
    name: Option<&str>,
    source_lang: Option<&str>,
    target_lang: Option<&str>,
    status: Option<&str>,
) -> Result<Option<ProjectRow>, sqlx::Error> {
    sqlx::query_as::<_, ProjectRow>(&format!(
        r#"UPDATE projects
           SET name        = COALESCE($2, name),
               source_lang = COALESCE($3, source_lang),
               target_lang = COALESCE($4, target_lang),
               status      = COALESCE($5, status)
           WHERE id = $1
           RETURNING {PROJECT_COLS}"#
    ))
    .bind(id)
    .bind(name)
    .bind(source_lang)
    .bind(target_lang)
    .bind(status)
    .fetch_optional(pool)
    .await
}

/// 软删除：status='archived'，返回更新后的行（DELETE 响应 200 + body，非 204）
pub async fn project_soft_delete(pool: &PgPool, id: Uuid) -> Result<Option<ProjectRow>, sqlx::Error> {
    sqlx::query_as::<_, ProjectRow>(&format!(
        r#"UPDATE projects SET status = 'archived' WHERE id = $1 RETURNING {PROJECT_COLS}"#
    ))
    .bind(id)
    .fetch_optional(pool)
    .await
}

// =====================================================================
// task_db（与 task-service db.rs 同 SQL；outbox 用权威 outbox_event 形状）
// =====================================================================

#[derive(Debug, Clone, sqlx::FromRow)]
pub struct TaskRow {
    pub id: Uuid,
    pub project_id: Uuid,
    pub task_type: String,
    pub status: String,
    pub input_payload: sqlx::types::Json<Value>,
    pub output_payload: sqlx::types::Json<Value>,
    pub progress: i32,
    pub error_message: Option<String>,
    pub created_at: DateTime<Utc>,
    pub updated_at: DateTime<Utc>,
    pub started_at: Option<DateTime<Utc>>,
    pub completed_at: Option<DateTime<Utc>>,
}

/// TaskView 形状（可选字段缺省不输出）
pub fn task_view(t: &TaskRow) -> Value {
    let mut v = json!({
        "id": t.id,
        "project_id": t.project_id,
        "task_type": t.task_type,
        "status": t.status,
        "input_payload": t.input_payload.0,
        "output_payload": t.output_payload.0,
        "progress": t.progress,
        "created_at": t.created_at,
        "updated_at": t.updated_at,
    });
    if let Some(e) = &t.error_message {
        v["error_message"] = json!(e);
    }
    if let Some(s) = t.started_at {
        v["started_at"] = json!(s);
    }
    if let Some(c) = t.completed_at {
        v["completed_at"] = json!(c);
    }
    v
}

pub async fn task_create(
    pool: &PgPool,
    project_id: Uuid,
    task_type: &str,
    input_payload: &Value,
) -> Result<TaskRow, sqlx::Error> {
    let mut tx = pool.begin().await?;
    let task = sqlx::query_as::<_, TaskRow>(
        r#"INSERT INTO tasks (project_id, task_type, status, input_payload)
           VALUES ($1, $2, 'pending', $3)
           RETURNING id, project_id, task_type, status, input_payload, output_payload,
                     progress, error_message, created_at, updated_at, started_at, completed_at"#,
    )
    .bind(project_id)
    .bind(task_type)
    .bind(sqlx::types::Json(input_payload))
    .fetch_one(&mut *tx)
    .await?;
    // 同事务写 outbox_event（20261220_0001 权威形状；消费侧属后续阶段）
    sqlx::query(
        r#"INSERT INTO outbox_event (aggregate_type, aggregate_id, event_type, payload, schema_version)
           VALUES ('task', $1, 'task.created', $2, 1)"#,
    )
    .bind(task.id.to_string())
    .bind(sqlx::types::Json(json!({
        "task_id": task.id.to_string(),
        "project_id": project_id.to_string(),
        "task_type": task_type,
        "status": "pending",
    })))
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    Ok(task)
}

pub async fn task_find(pool: &PgPool, id: Uuid) -> Result<Option<TaskRow>, sqlx::Error> {
    sqlx::query_as::<_, TaskRow>(
        r#"SELECT id, project_id, task_type, status, input_payload, output_payload,
                  progress, error_message, created_at, updated_at, started_at, completed_at
           FROM tasks WHERE id = $1"#,
    )
    .bind(id)
    .fetch_optional(pool)
    .await
}

pub struct TaskFilter {
    pub project_id: Option<Uuid>,
    pub status: Option<String>,
    pub task_type: Option<String>,
    pub limit: i64,
    pub offset: i64,
}

pub async fn task_list(pool: &PgPool, f: &TaskFilter) -> Result<(Vec<TaskRow>, i64), sqlx::Error> {
    let mut where_clauses: Vec<String> = Vec::new();
    if f.project_id.is_some() {
        where_clauses.push(format!("project_id = ${}", where_clauses.len() + 1));
    }
    if f.status.is_some() {
        where_clauses.push(format!("status = ${}", where_clauses.len() + 1));
    }
    if f.task_type.is_some() {
        where_clauses.push(format!("task_type = ${}", where_clauses.len() + 1));
    }
    let where_sql = if where_clauses.is_empty() {
        String::new()
    } else {
        format!("WHERE {}", where_clauses.join(" AND "))
    };
    let limit_idx = where_clauses.len() + 1;
    let offset_idx = where_clauses.len() + 2;

    let count_sql = format!("SELECT COUNT(*) AS cnt FROM tasks {where_sql}");
    let mut count_q = sqlx::query(&count_sql);
    if let Some(p) = f.project_id {
        count_q = count_q.bind(p);
    }
    if let Some(s) = &f.status {
        count_q = count_q.bind(s);
    }
    if let Some(t) = &f.task_type {
        count_q = count_q.bind(t);
    }
    let total: i64 = count_q.fetch_one(pool).await?.get("cnt");

    let list_sql = format!(
        r#"SELECT id, project_id, task_type, status, input_payload, output_payload,
                  progress, error_message, created_at, updated_at, started_at, completed_at
           FROM tasks {where_sql}
           ORDER BY created_at DESC LIMIT ${limit_idx} OFFSET ${offset_idx}"#
    );
    let mut list_q = sqlx::query_as::<_, TaskRow>(&list_sql);
    if let Some(p) = f.project_id {
        list_q = list_q.bind(p);
    }
    if let Some(s) = &f.status {
        list_q = list_q.bind(s);
    }
    if let Some(t) = &f.task_type {
        list_q = list_q.bind(t);
    }
    let items = list_q.bind(f.limit).bind(f.offset).fetch_all(pool).await?;
    Ok((items, total))
}

// =====================================================================
// HTTP 辅助（CORS / 错误体 / body 解析 / query / Bearer / RBAC）
// =====================================================================

fn with_cors(b: http::response::Builder) -> http::response::Builder {
    b.header("Access-Control-Allow-Origin", "*")
        .header("Access-Control-Allow-Methods", "GET,POST,PATCH,DELETE,OPTIONS")
        .header("Access-Control-Allow-Headers", "Authorization,Content-Type")
        .header("Access-Control-Max-Age", "86400")
}

pub fn json_resp(status: StatusCode, v: Value) -> Response<ResponseBody> {
    with_cors(
        Response::builder()
            .status(status)
            .header("Content-Type", "application/json"),
    )
    .body(v.to_string().into())
    .expect("static response build")
}

pub fn err_resp(status: StatusCode, error: &str, message: &str) -> Response<ResponseBody> {
    json_resp(status, json!({"error": error, "message": message}))
}

pub fn preflight() -> Response<ResponseBody> {
    with_cors(Response::builder().status(StatusCode::NO_CONTENT))
        .body("".to_string().into())
        .expect("static response build")
}

/// 204 No Content（DELETE 成功；无 body）
pub fn no_content() -> Response<ResponseBody> {
    with_cors(Response::builder().status(StatusCode::NO_CONTENT))
        .body("".to_string().into())
        .expect("static response build")
}

pub fn method_not_allowed() -> Response<ResponseBody> {
    err_resp(
        StatusCode::METHOD_NOT_ALLOWED,
        "method_not_allowed",
        "method not allowed for this route",
    )
}

pub fn server_error(detail: &str) -> Response<ResponseBody> {
    json_resp(
        StatusCode::INTERNAL_SERVER_ERROR,
        json!({"error": "server_error", "message": "internal server error", "detail": detail}),
    )
}

pub async fn body_json(req: Request) -> Result<Value, Response<ResponseBody>> {
    let bytes = req
        .into_body()
        .collect()
        .await
        .map_err(|_| {
            err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "failed to read request body",
            )
        })?
        .to_bytes();
    if bytes.is_empty() {
        return Err(err_resp(
            StatusCode::BAD_REQUEST,
            "invalid_request",
            "request body required",
        ));
    }
    serde_json::from_slice(&bytes).map_err(|_| {
        err_resp(
            StatusCode::BAD_REQUEST,
            "invalid_request",
            "invalid JSON body",
        )
    })
}

fn pct_decode(s: &str) -> String {
    let b = s.as_bytes();
    let mut out: Vec<u8> = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        match b[i] {
            b'+' => {
                out.push(b' ');
                i += 1;
            }
            b'%' if i + 2 < b.len() => {
                let hex = std::str::from_utf8(&b[i + 1..i + 3]).unwrap_or("");
                match u8::from_str_radix(hex, 16) {
                    Ok(v) => {
                        out.push(v);
                        i += 3;
                    }
                    Err(_) => {
                        out.push(b[i]);
                        i += 1;
                    }
                }
            }
            c => {
                out.push(c);
                i += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

pub fn query_map(req: &Request) -> HashMap<String, String> {
    req.uri()
        .query()
        .unwrap_or("")
        .split('&')
        .filter_map(|kv| kv.split_once('='))
        .map(|(k, v)| (pct_decode(k), pct_decode(v)))
        .collect()
}

pub fn path_id(req: &Request) -> Option<Uuid> {
    req.uri()
        .path()
        .rsplit('/')
        .next()
        .and_then(|s| Uuid::parse_str(s).ok())
}

/// Bearer access token → Claims（替代 envoy jwt_authn + claim_to_headers）
pub fn bearer_claims(req: &Request) -> Result<Claims, Response<ResponseBody>> {
    let h = req
        .headers()
        .get("Authorization")
        .and_then(|h| h.to_str().ok())
        .ok_or_else(|| {
            err_resp(
                StatusCode::UNAUTHORIZED,
                "invalid_token",
                "missing Authorization header",
            )
        })?;
    let t = h
        .strip_prefix("Bearer ")
        .or_else(|| h.strip_prefix("bearer "))
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .ok_or_else(|| {
            err_resp(
                StatusCode::UNAUTHORIZED,
                "invalid_token",
                "invalid Authorization scheme",
            )
        })?;
    let c = verify_jwt(t).map_err(|e| {
        json_resp(
            StatusCode::UNAUTHORIZED,
            serde_json::to_value(e).unwrap_or_default(),
        )
    })?;
    if c.token_type != "access" {
        return Err(err_resp(
            StatusCode::UNAUTHORIZED,
            "invalid_token_type",
            "expected access token",
        ));
    }
    Ok(c)
}

/// Project/Task Read：Sponsor / ArchitectLead / DatabaseLead / QualityLead / User
pub fn can_read(claims: &Claims) -> bool {
    const READ: [&str; 5] = ["Sponsor", "ArchitectLead", "DatabaseLead", "QualityLead", "User"];
    claims.roles.iter().any(|r| READ.contains(&r.as_str()))
}

/// Project/Task Create/Update/Delete：Sponsor（cats-rbac 矩阵）
pub fn is_sponsor(claims: &Claims) -> bool {
    claims.roles.iter().any(|r| r == "Sponsor")
}

pub fn forbidden(required: &str) -> Response<ResponseBody> {
    json_resp(
        StatusCode::FORBIDDEN,
        json!({
            "error": "forbidden",
            "message": "insufficient permissions",
            "detail": {"required_permission": required},
        }),
    )
}

/// project/task 服务风格 401（rbac::enforce 未认证分支）
pub fn missing_auth() -> Response<ResponseBody> {
    err_resp(
        StatusCode::UNAUTHORIZED,
        "missing_authorization",
        "Bearer access token required",
    )
}

/// project/task 服务风格 403（rbac::enforce check_roles 失败分支）
pub fn op_not_permitted(resource: &str, action: &str) -> Response<ResponseBody> {
    json_resp(
        StatusCode::FORBIDDEN,
        json!({
            "error": "operation_not_permitted",
            "message": format!("{resource} {action} not permitted"),
        }),
    )
}

/// 404 + detail: "id: {id}"（project/task handler 同款）
pub fn not_found(error: &str, message: &str, id: Uuid) -> Response<ResponseBody> {
    json_resp(
        StatusCode::NOT_FOUND,
        json!({"error": error, "message": message, "detail": format!("id: {id}")}),
    )
}