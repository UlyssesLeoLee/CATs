//! GET /api/v1/tasks/{id} — 契约同 task-service handlers.rs get_task
use cats_serverless as cs;
use http::StatusCode;
use vercel_runtime::{run, service_fn, Error, Request, Response, ResponseBody};

#[tokio::main]
async fn main() -> Result<(), Error> {
    run(service_fn(handler)).await
}

async fn handler(req: Request) -> Result<Response<ResponseBody>, Error> {
    if req.method() == http::Method::OPTIONS {
        return Ok(cs::preflight());
    }
    if req.method() != http::Method::GET {
        return Ok(cs::method_not_allowed());
    }
    let claims = match cs::bearer_claims(&req) {
        Ok(c) => c,
        Err(_) => return Ok(cs::missing_auth()),
    };
    if !cs::can_read(&claims) {
        return Ok(cs::op_not_permitted("Task", "Read"));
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
    let pool = cs::task_pool().await?;
    match cs::task_find(pool, id).await {
        Ok(Some(t)) => Ok(cs::json_resp(StatusCode::OK, cs::task_view(&t))),
        Ok(None) => Ok(cs::not_found("task_not_found", "task not found", id)),
        Err(e) => Ok(cs::server_error(&format!("find failed: {e}"))),
    }
}