//! POST /api/v1/auth/login — 契约同 crates/auth-service handlers.rs login
use cats_serverless as cs;
use http::StatusCode;
use serde_json::json;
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
    let username = v["username"].as_str().unwrap_or("");
    let password = v["password"].as_str().unwrap_or("");
    if username.is_empty() || password.is_empty() {
        return Ok(cs::err_resp(
            StatusCode::BAD_REQUEST,
            "invalid_request",
            "username and password required",
        ));
    }
    let pool = cs::auth_pool().await?;
    let user = match cs::find_by_username(pool, username).await {
        Ok(Some(u)) => u,
        Ok(None) => {
            return Ok(cs::err_resp(
                StatusCode::UNAUTHORIZED,
                "invalid_credentials",
                "invalid username or password",
            ))
        }
        Err(e) => return Ok(cs::server_error(&format!("db query failed: {e}"))),
    };
    if !user.is_active || !cs::verify_password(password, &user.password_hash) {
        return Ok(cs::err_resp(
            StatusCode::UNAUTHORIZED,
            "invalid_credentials",
            "invalid username or password",
        ));
    }
    let roles = cs::default_roles_for(&user.username);
    let (access_token, expires_in) =
        cs::issue_jwt(user.id, &user.username, "access", roles.clone())?;
    let (refresh_token, _) = cs::issue_jwt(user.id, &user.username, "refresh", roles)?;
    Ok(cs::json_resp(
        StatusCode::OK,
        json!({
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": expires_in,
            "token_type": "Bearer",
            "user_id": user.id.to_string(),
            "username": user.username,
        }),
    ))
}