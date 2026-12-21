//! POST /api/v1/auth/refresh — T-01 轮换：旧 jti 撤销(reason=rotated) + 新 jti 签发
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
    let old_jti = match Uuid::parse_str(&claims.jti) {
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
    match cs::jti_is_revoked(pool, old_jti).await {
        Ok(true) => {
            return Ok(cs::err_resp(
                StatusCode::UNAUTHORIZED,
                "token_revoked",
                "refresh token has been revoked",
            ))
        }
        Ok(false) => {}
        Err(e) => return Ok(cs::server_error(&format!("jti_is_revoked query failed: {e}"))),
    }
    let user = match cs::find_by_id(pool, user_id).await {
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
    if !user.is_active {
        return Ok(cs::err_resp(
            StatusCode::UNAUTHORIZED,
            "invalid_credentials",
            "invalid username or password",
        ));
    }
    if let Err(e) = cs::revoke_jti(pool, old_jti, user.id, "rotated").await {
        return Ok(cs::server_error(&format!("revoke_jti failed: {e}")));
    }
    // 从现有 claims.roles 复刻（ULYS-149 第二层缺口）
    let (access_token, expires_in) =
        cs::issue_jwt(user.id, &user.username, "access", claims.roles.clone())?;
    let (refresh_token, _) = cs::issue_jwt(user.id, &user.username, "refresh", claims.roles)?;
    Ok(cs::json_resp(
        StatusCode::OK,
        json!({
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": expires_in,
            "token_type": "Bearer",
        }),
    ))
}