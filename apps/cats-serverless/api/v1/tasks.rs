//! GET/POST /api/v1/tasks — 契约同 crates/task-service handlers.rs
//! GET: ?project_id=&status=&limit=&offset= → {items,total,limit,offset}
//!      limit 归一化同 ListFilter::normalized（≤0→50，>200→200；offset<0→0）
//! POST: {project_id,task_type,input_payload?} → 201 TaskView
//!       input_payload 缺省/null → {}；非 object 非 null → 400
use cats_serverless as cs;
use http::StatusCode;
use serde_json::{json, Value};
use uuid::Uuid;
use vercel_runtime::{run, service_fn, Error, Request, Response, ResponseBody};

#[tokio::main]
async fn main() -> Result<(), Error> {
    run(service_fn(handler)).await
}

const TASK_TYPES: [&str; 3] = ["translate", "review", "export"];
const TASK_STATUSES: [&str; 5] = ["pending", "running", "completed", "failed", "cancelled"];

async fn handler(req: Request) -> Result<Response<ResponseBody>, Error> {
    if req.method() == http::Method::OPTIONS {
        return Ok(cs::preflight());
    }
    let claims = match cs::bearer_claims(&req) {
        Ok(c) => c,
        Err(_) => return Ok(cs::missing_auth()),
    };
    if !cs::can_read(&claims) {
        return Ok(cs::op_not_permitted("Task", "Read"));
    }
    let method = req.method().clone();
    let pool = cs::task_pool().await?;

    if method == http::Method::GET {
        let q = cs::query_map(&req);
        let mut limit: i64 = match q.get("limit") {
            Some(s) => match s.parse() {
                Ok(l) => l,
                Err(_) => {
                    return Ok(cs::err_resp(
                        StatusCode::BAD_REQUEST,
                        "invalid_request",
                        "limit must be an integer",
                    ))
                }
            },
            None => 50,
        };
        if limit <= 0 {
            limit = 50;
        } else if limit > 200 {
            limit = 200;
        }
        let mut offset: i64 = match q.get("offset") {
            Some(s) => match s.parse() {
                Ok(o) => o,
                Err(_) => {
                    return Ok(cs::err_resp(
                        StatusCode::BAD_REQUEST,
                        "invalid_request",
                        "offset must be an integer",
                    ))
                }
            },
            None => 0,
        };
        if offset < 0 {
            offset = 0;
        }
        let project_id = match q.get("project_id") {
            Some(s) => match Uuid::parse_str(s) {
                Ok(u) => Some(u),
                Err(_) => {
                    return Ok(cs::err_resp(
                        StatusCode::BAD_REQUEST,
                        "invalid_request",
                        "project_id must be a valid UUID",
                    ))
                }
            },
            None => None,
        };
        let status = match q.get("status") {
            Some(s) if TASK_STATUSES.contains(&s.as_str()) => Some(s.clone()),
            Some(s) => {
                return Ok(cs::json_resp(
                    StatusCode::BAD_REQUEST,
                    json!({
                        "error": "invalid_request",
                        "message": "status must be one of pending/running/completed/failed/cancelled",
                        "detail": s,
                    }),
                ))
            }
            None => None,
        };
        let filter = cs::TaskFilter {
            project_id,
            task_type: None,
            status,
            limit,
            offset,
        };
        return match cs::task_list(pool, &filter).await {
            Ok((items, total)) => {
                let views: Vec<Value> = items.iter().map(cs::task_view).collect();
                Ok(cs::json_resp(
                    StatusCode::OK,
                    json!({"items": views, "total": total, "limit": limit, "offset": offset}),
                ))
            }
            Err(e) => Ok(cs::server_error(&format!("list failed: {e}"))),
        };
    }

    if method == http::Method::POST {
        if !cs::is_sponsor(&claims) {
            return Ok(cs::op_not_permitted("Task", "Create"));
        }
        let v = match cs::body_json(req).await {
            Ok(v) => v,
            Err(r) => return Ok(r),
        };
        let project_id = match v["project_id"].as_str().and_then(|s| Uuid::parse_str(s).ok()) {
            Some(u) => u,
            None => {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "project_id is required (uuid)",
                ))
            }
        };
        let task_type = match v["task_type"].as_str() {
            Some(t) if TASK_TYPES.contains(&t) => t,
            _ => {
                return Ok(cs::err_resp(
                    StatusCode::BAD_REQUEST,
                    "invalid_request",
                    "task_type must be translate|review|export",
                ))
            }
        };
        // input_payload: 缺省/null → {}；非 object 非 null → 400（同 create_task）
        let raw_payload = v.get("input_payload").unwrap_or(&Value::Null);
        if !raw_payload.is_object() && !raw_payload.is_null() {
            return Ok(cs::err_resp(
                StatusCode::BAD_REQUEST,
                "invalid_request",
                "input_payload must be a JSON object",
            ));
        }
        let payload = if raw_payload.is_null() {
            json!({})
        } else {
            raw_payload.clone()
        };
        return match cs::task_create(pool, project_id, task_type, &payload).await {
            Ok(t) => Ok(cs::json_resp(StatusCode::CREATED, cs::task_view(&t))),
            Err(e) => Ok(cs::server_error(&format!("create failed: {e}"))),
        };
    }

    Ok(cs::method_not_allowed())
}