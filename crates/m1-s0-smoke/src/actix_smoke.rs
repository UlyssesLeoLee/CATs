//! actix-web 4.x 兼容性冒烟
//!
//! 验证目标: 4.x 在 Rust 1.98.0 下编译 + 核心类型可见
//!
//! 本 crate 不注册任何 HTTP 路由（无生产装配点），因此没有 `/healthz` 端点。

use actix_web::{web, HttpResponse};

/// 编译期类型 probe: 验证 actix_web::web::ServiceConfig / HttpResponse 类型可见
pub fn actix_types_compile() -> &'static str {
    // 只引用类型, 不注册路由
    let _: Option<web::ServiceConfig> = None;
    let _: Option<HttpResponse> = None;
    "actix-types-ok"
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn actix_types_probe_returns_marker() {
        assert_eq!(actix_types_compile(), "actix-types-ok");
    }
}
