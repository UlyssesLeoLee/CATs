//! `--healthcheck` 自检旗标（Sprint 5 T-43 / R34-15）。
//!
//! compose 的 healthcheck 用 `["CMD", "/usr/local/bin/<service>", "--healthcheck"]`：
//! 运行时镜像（`deploy/Dockerfile.runtime` debian-slim / `deploy/docker/Dockerfile.rust`
//! distroless）**没有 curl / wget**，lint-compose 规则 19 明确禁止 healthcheck
//! 依赖镜像里不存在的程序（否则容器永远 unhealthy，`depends_on: service_healthy`
//! 永不满足）。本模块只用 std：`TcpStream` 发 `GET /healthz HTTP/1.0`，
//! 200 → 退出码 0，否则 1 —— 无 shell、无第三方依赖，两套镜像都可用。
//!
//! **必须在 main 的第一行调用**（tracing / DB 初始化之前）：healthcheck 进程
//! 不连数据库、不初始化日志、不进 tokio runtime，探活失败不应产生副作用。
//!
//! 端口来源与服务监听**同一个 env**（compose 里统一注入 8080；本地默认各服务
//! 不同），因此探针永远打在自己真正监听的端口上，而不是写死的常量。

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::time::Duration;

const TIMEOUT: Duration = Duration::from_secs(3);

/// 探测 `127.0.0.1:<port>` 的 `/healthz`。返回进程退出码：0=健康，1=不健康。
pub fn probe_port(port: u16) -> i32 {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, TIMEOUT) else {
        return 1;
    };
    let _ = stream.set_read_timeout(Some(TIMEOUT));
    let _ = stream.set_write_timeout(Some(TIMEOUT));
    let req = b"GET /healthz HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n";
    if stream.write_all(req).is_err() {
        return 1;
    }
    let mut buf = [0u8; 128];
    let Ok(n) = stream.read(&mut buf) else {
        return 1;
    };
    let head = String::from_utf8_lossy(&buf[..n]);
    // 状态行形如 `HTTP/1.1 200 OK`；只认 200（3xx/4xx/5xx 都算不健康）。
    if head.starts_with("HTTP/1.1 200") || head.starts_with("HTTP/1.0 200") {
        0
    } else {
        1
    }
}

/// 从 env 读 bind 地址（与服务监听同源），提取端口后探测。
/// 地址形如 `0.0.0.0:8080` / `:8080`；解析失败返回 2（配置错误，区别于不健康）。
pub fn probe_from_env(env_key: &str, default_addr: &str) -> i32 {
    let addr = std::env::var(env_key).unwrap_or_else(|_| default_addr.to_string());
    match addr.rsplit(':').next().and_then(|p| p.parse::<u16>().ok()) {
        Some(port) => probe_port(port),
        None => {
            eprintln!("healthcheck: cannot parse port from {env_key}={addr}");
            2
        }
    }
}

/// 若进程参数含 `--healthcheck`，执行探测并**直接退出进程**；
/// 否则返回 `false`，main 继续正常启动。
pub fn maybe_run(env_key: &str, default_addr: &str) -> bool {
    if std::env::args().any(|a| a == "--healthcheck") {
        std::process::exit(probe_from_env(env_key, default_addr));
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    /// 起一个一次性 HTTP responder，返回它监听的端口。
    fn spawn_responder(status_line: &'static str) -> u16 {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind ephemeral");
        let port = listener.local_addr().unwrap().port();
        std::thread::spawn(move || {
            if let Ok((mut conn, _)) = listener.accept() {
                let mut buf = [0u8; 256];
                let _ = conn.read(&mut buf);
                let resp = format!("{status_line}\r\nContent-Length: 0\r\n\r\n");
                let _ = conn.write_all(resp.as_bytes());
            }
        });
        port
    }

    #[test]
    fn probe_200_is_healthy() {
        let port = spawn_responder("HTTP/1.1 200 OK");
        assert_eq!(probe_port(port), 0);
    }

    #[test]
    fn probe_503_is_unhealthy() {
        let port = spawn_responder("HTTP/1.1 503 Service Unavailable");
        assert_eq!(probe_port(port), 1);
    }

    #[test]
    fn probe_closed_port_is_unhealthy() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        drop(listener); // 端口现在没人监听
        assert_eq!(probe_port(port), 1);
    }

    #[test]
    fn port_parse_from_bind_addr() {
        // probe_from_env 的解析逻辑（不真正探测）：用不存在的 env + 默认地址
        // 验证解析路径不 panic；探测本身打闭端口返回 1。
        let code = probe_from_env("CATS_HEALTHCHECK_TEST_UNSET", "0.0.0.0:1");
        assert_eq!(code, 1); // 端口 1 几乎必然无人监听
    }
}
