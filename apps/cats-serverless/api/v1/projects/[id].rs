//! GET/PATCH/DELETE /api/v1/projects/{id} — 契约同 project-service handlers.rs
//! DELETE 是软删除（status='archived'），成功返 200 + 项目 body（非 204）
use cats_serverless as cs;
use http::StatusCode;
use vercel_runtime::{run, service_fn, Error, Request, Response, ResponseBody};

#[tokio::main]
async fn main() -> Result<(), Error> {
    run(service_fn(handler)).await
}

const PROJECT_STATUSES: [&str; 3] = ["active", "archived", "completed"];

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
    let id = match cs::path_id(&req) {
        Some(id) => id,
        None => {
            return Ok(cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "id must be a valid UUID",
            ))
        }
    };
    let method = req.method().clone();
    let pool = cs::project_pool().await?;

    if method == http::Method::GET {
        return match cs::project_find(pool, id).await {
            Ok(Some(p)) => Ok(cs::json_resp(StatusCode::OK, cs::project_json(&p))),
            Ok(None) => Ok(cs::not_found("project_not_found", "project not found", id)),
            Err(e) => Ok(cs::server_error(&format!("find failed: {e}"))),
        };
    }

    if method == http::Method::PATCH {
        if !cs::is_sponsor(&claims) {
            return Ok(cs::op_not_permitted("Project", "Update"));
        }
        let v = match cs::body_json(req).await {
            Ok(v) => v,
            Err(r) => return Ok(r),
        };
        let name = v["name"].as_str();
        if let Some(n) = name {
            if n.trim().is_empty() {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "name must not be empty if provided",
                ));
            }
            if n.len() > 128 {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "name must be ≤ 128 chars",
                ));
            }
        }
        let source_lang = v["source_lang"].as_str();
        if let Some(s) = source_lang {
            if s.is_empty() || s.len() > 16 {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "source_lang must be 1..=16 chars",
                ));
            }
        }
        let target_lang = v["target_lang"].as_str();
        if let Some(t) = target_lang {
            if t.is_empty() || t.len() > 16 {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "target_lang must be 1..=16 chars",
                ));
            }
        }
        let status = match v.get("status") {
            None | Some(serde_json::Value::Null) => None,
            Some(serde_json::Value::String(s)) if PROJECT_STATUSES.contains(&s.as_str()) => {
                Some(s.as_str())
            }
            Some(_) => {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "status must be active|archived|completed",
                ))
            }
        };
        return match cs::project_update(pool, id, name, source_lang, target_lang, status).await {
            Ok(Some(p)) => Ok(cs::json_resp(StatusCode::OK, cs::project_json(&p))),
            Ok(None) => Ok(cs::not_found("project_not_found", "project not found", id)),
            Err(e) => Ok(cs::server_error(&format!("update failed: {e}"))),
        };
    }

    if method == http::Method::DELETE {
        if !cs::is_sponsor(&claims) {
            return Ok(cs::op_not_permitted("Project", "Delete"));
        }
        return match cs::project_soft_delete(pool, id).await {
            Ok(Some(p)) => Ok(cs::json_resp(StatusCode::OK, cs::project_json(&p))),
            Ok(None) => Ok(cs::not_found("project_not_found", "project not found", id)),
            Err(e) => Ok(cs::server_error(&format!("delete failed: {e}"))),
        };
    }

    Ok(cs::method_not_allowed())
}