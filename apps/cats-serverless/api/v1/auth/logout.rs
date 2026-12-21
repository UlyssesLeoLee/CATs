//! POST /api/v1/auth/logout — 撤销 refresh jti (reason=logout)
use cats_serverless as cs;
use chrono::Utc;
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
    if req.method() != http::Method::POST {
        return Ok(cs::method_not_allowed());
    }
    let v = match cs::body_json(req).await {
        Ok(v) => v,
        Err(r) => return Ok(r),
    };
    let rt = v["refresh_token"].as_str().unwrap_or("");
    let claims = match cs::verify_jwt(rt) {
        Ok(c) => c,
        Err(e) => {
            return Ok(cs::json_resp(
                StatusCode::UNAUTHORIZED,
                serde_json::to_value(e).unwrap_or_default(),
            ))
        }
    };
    if claims.token_type != "refresh" {
        return Ok(cs::err_resp(
            StatusCode::UNAUTHORIZED,
            "invalid_token_type",
            "expected refresh token",
        ));
    }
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
    let jti = match Uuid::parse_str(&claims.jti) {
        Ok(j) => j,
        Err(_) => {
            return Ok(cs::err_resp(
                StatusCode::UNAUTHORIZED,
                "invalid_token",
                "token validation failed: invalid_jti",
            ))
        }
    };
    let pool = cs::auth_pool().await?;
    if let Err(e) = cs::revoke_jti(pool, jti, user_id, "logout").await {
        return Ok(cs::server_error(&format!("revoke_jti failed: {e}")));
    }
    Ok(cs::json_resp(
        StatusCode::OK,
        json!({"revoked": true, "revoked_at": Utc::now()}),
    ))
}