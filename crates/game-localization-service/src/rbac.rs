//! RBAC inline enforce（Sprint 5 T-41，沿用 task-service T-03 模式）。
//!
//! 凭据契约: X-Cats-User-Id + X-Cats-Roles（边缘 envoy 注入，per ULYS-45 阶段二）。
//!
//! 资源映射（MVP 裁决，登记于 Sprint 5 WBS T-41）:
//! game_locale_units 是**项目资产**（表 FK → projects.id），权限矩阵 v1.0
//! 无独立 GameLoc 资源，故 `/v1/gameloc/*` 映射到 `Resource::Project`：
//! - GET（units/snapshot）→ Read：User 可读（行级归属由项目域 enforce）
//! - POST（extract/inject/diff）→ Update：Sponsor 全权；普通 User 只读，
//!   写操作 403（与「User: 自己的资源 Read」矩阵一致）
//!
//! 不新增 Resource 变体——避免动权限矩阵三方对齐。

use actix_web::http::StatusCode;
use actix_web::HttpRequest;
use cats_rbac::service_helpers::extract_user_id_and_roles;
use cats_rbac::{Action, RbacChecker, RbacError, Resource};

use crate::models::ErrorBody;

/// 路由 → (Resource, Action)。gameloc 全部映射 Project（见模块注释）。
fn route_permission(path: &str, method: &str) -> Option<(Resource, Action)> {
    if !path.starts_with("/v1/gameloc/") {
        return None;
    }
    let action = match method {
        "GET" => Action::Read,
        "POST" => Action::Update,
        _ => return None,
    };
    Some((Resource::Project, action))
}

/// RbacError → (status, ErrorBody)，5 个错误码字符串与 task-service 一致。
fn rbac_error_to_response(err: &RbacError) -> (StatusCode, ErrorBody) {
    let status =
        StatusCode::from_u16(err.http_status()).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
    let body = match err {
        RbacError::Unauthenticated => ErrorBody::new(
            "missing_authorization",
            "Authorization header missing or invalid",
        ),
        RbacError::InvalidCredentials => ErrorBody::new("invalid_credentials", "invalid token"),
        RbacError::UserInactive => ErrorBody::new("user_inactive", "user is inactive"),
        RbacError::Forbidden {
            required_role,
            actual_role,
        } => ErrorBody::new(
            "operation_not_permitted",
            format!("operation requires {required_role:?}, actual {actual_role:?}"),
        ),
        RbacError::NotFound(p) => ErrorBody::new("resource_not_found", p.clone()),
    };
    (status, body)
}

/// inline enforce：提取凭据 → 路由映射 → RbacChecker 检查。
/// 失败返回 (StatusCode, ErrorBody)，handler 直接转响应。
pub async fn enforce(
    checker: &RbacChecker,
    req: &HttpRequest,
    path: &str,
    method: &str,
) -> Result<(), (StatusCode, ErrorBody)> {
    let (_user_id, roles) = extract_user_id_and_roles(req).map_err(|e| {
        let code = e.code().as_str();
        (
            StatusCode::UNAUTHORIZED,
            ErrorBody::new(code, e.to_string()),
        )
    })?;
    let (resource, action) = route_permission(path, method)
        .ok_or_else(|| rbac_error_to_response(&RbacError::NotFound(path.to_string())))?;
    checker
        .check_roles(&roles, resource, action)
        .await
        .map_err(|e| rbac_error_to_response(&e))
}
