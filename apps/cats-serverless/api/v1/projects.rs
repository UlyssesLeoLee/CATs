//! GET/POST /api/v1/projects — 契约同 crates/project-service handlers.rs
//! GET: ?workspace_id=&page=&page_size= → {total,page,page_size,items}
//! POST: {workspace_id,name,source_lang,target_lang,owner_user_id} 全必填 → 201
use cats_serverless as cs;
use http::StatusCode;
use serde_json::{json, Value};
use uuid::Uuid;
use vercel_runtime::{run, service_fn, Error, Request, Response, ResponseBody};

#[tokio::main]
async fn main() -> Result<(), Error> {
    run(service_fn(handler)).await
}

fn req_uuid(v: &Value, key: &str) -> Result<Uuid, Response<ResponseBody>> {
    v[key]
        .as_str()
        .and_then(|s| Uuid::parse_str(s).ok())
        .ok_or_else(|| {
            cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                &format!("{key} is required (uuid)"),
            )
        })
}

async fn handler(req: Request) -> Result<Response<ResponseBody>, Error> {
    if req.method() == http::Method::OPTIONS {
        return Ok(cs::preflight());
    }
    let claims = match cs::bearer_claims(&req) {
        Ok(c) => c,
        Err(_) => return Ok(cs::missing_auth()),
    };
    if !cs::can_read(&claims) {
        return Ok(cs::op_not_permitted("Project", "Read"));
    }
    let method = req.method().clone();
    let pool = cs::project_pool().await?;

    if method == http::Method::GET {
        let q = cs::query_map(&req);
        let page: i64 = match q.get("page") {
            Some(s) => match s.parse() {
                Ok(p) => p,
                Err(_) => {
                    return Ok(cs::err_resp(
                        StatusCode::BAD_REQUEST,
                        "invalid_request",
                        "page must be an integer",
                    ))
                }
            },
            None => 1,
        };
        if page < 1 {
            return Ok(cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "page must be >= 1",
            ));
        }
        let page_size: i64 = match q.get("page_size") {
            Some(s) => match s.parse() {
                Ok(p) => p,
                Err(_) => {
                    return Ok(cs::err_resp(
                        StatusCode::BAD_REQUEST,
                        "invalid_request",
                        "page_size must be an integer",
                    ))
                }
            },
            None => 20,
        };
        if !(1..=100).contains(&page_size) {
            return Ok(cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "page_size must be in 1..=100",
            ));
        }
        let workspace_id = match q.get("workspace_id") {
            Some(s) => match Uuid::parse_str(s) {
                Ok(u) => Some(u),
                Err(_) => {
                    return Ok(cs::err_resp(
                        StatusCode::BAD_REQUEST,
                        "invalid_request",
                        "workspace_id must be a valid UUID",
                    ))
                }
            },
            None => None,
        };
        let total = match cs::project_count(pool, workspace_id).await {
            Ok(t) => t,
            Err(e) => return Ok(cs::server_error(&format!("count failed: {e}"))),
        };
        let items = match cs::project_list(pool, workspace_id, page_size, (page - 1) * page_size)
            .await
        {
            Ok(i) => i,
            Err(e) => return Ok(cs::server_error(&format!("list failed: {e}"))),
        };
        let items_json: Vec<Value> = items.iter().map(cs::project_json).collect();
        return Ok(cs::json_resp(
            StatusCode::OK,
            json!({"total": total, "page": page, "page_size": page_size, "items": items_json}),
        ));
    }

    if method == http::Method::POST {
        if !cs::is_sponsor(&claims) {
            return Ok(cs::op_not_permitted("Project", "Create"));
        }
        let v = match cs::body_json(req).await {
            Ok(v) => v,
            Err(r) => return Ok(r),
        };
        let workspace_id = match req_uuid(&v, "workspace_id") {
            Ok(u) => u,
            Err(r) => return Ok(r),
        };
        let owner_user_id = match req_uuid(&v, "owner_user_id") {
            Ok(u) => u,
            Err(r) => return Ok(r),
        };
        let name = match v["name"].as_str() {
            Some(n) => n,
            None => {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "name is required (string)",
                ))
            }
        };
        if name.trim().is_empty() {
            return Ok(cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "name must not be empty",
            ));
        }
        if name.len() > 128 {
            return Ok(cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "name must be ≤ 128 chars",
            ));
        }
        let source_lang = match v["source_lang"].as_str() {
            Some(s) => s,
            None => {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "source_lang is required (string)",
                ))
            }
        };
        let target_lang = match v["target_lang"].as_str() {
            Some(s) => s,
            None => {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "target_lang is required (string)",
                ))
            }
        };
        if source_lang.is_empty() || target_lang.is_empty() {
            return Ok(cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "source_lang and target_lang must not be empty",
            ));
        }
        if source_lang.len() > 16 || target_lang.len() > 16 {
            return Ok(cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "lang codes must be ≤ 16 chars",
            ));
        }
        let p = match cs::project_create(
            pool,
            workspace_id,
            name,
            source_lang,
            target_lang,
            owner_user_id,
        )
        .await
        {
            Ok(p) => p,
            Err(e) => return Ok(cs::server_error(&format!("create failed: {e}"))),
        };
        return Ok(cs::json_resp(StatusCode::CREATED, cs::project_json(&p)));
    }

    Ok(cs::method_not_allowed())
}