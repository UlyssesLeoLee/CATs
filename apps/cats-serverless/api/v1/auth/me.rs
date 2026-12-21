//! GET /api/v1/auth/me — Bearer access token → 当前用户
use cats_serverless as cs;
use http::StatusCode;
use serde_json::json;
use uuid::Uuid;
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
        Err(r) => return Ok(r),
    };
    let user_id = match Uuid::parse_str(&claims.sub) {
        Ok(u) => u,
        Err(_) => {
            return Ok(cs::err_resp(
                StatusCode::UNAUTHORIZED,
                "invalid_token",
                "token validation failed: invalid_subject",
            ))
        }
    };
    let pool = cs::auth_pool().await?;
    let user = match cs::find_by_id(pool, user_id).await {
        Ok(Some(u)) => u,
        Ok(None) => {
            return Ok(cs::err_resp(
                StatusCode::UNAUTHORIZED,
                "invalid_token",
                "token validation failed: user_not_found",
            ))
        }
        Err(e) => return Ok(cs::server_error(&format!("db query failed: {e}"))),
    };
    if !user.is_active {
        return Ok(cs::err_resp(
            StatusCode::UNAUTHORIZED,
            "invalid_token",
            "token validation failed: user_inactive",
        ));
    }
    Ok(cs::json_resp(
        StatusCode::OK,
        json!({
            "user_id": user.id.to_string(),
            "username": user.username,
            "email": user.email.unwrap_or_default(),
        }),
    ))
}