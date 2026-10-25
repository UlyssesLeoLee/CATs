//! office-converter-service 的 `/healthz` 请求级覆盖
//!
//! ## 这个缺口是什么
//!
//! 本 crate 的 `/healthz` 只在 `src/main.rs` 里注册
//! （`HttpServer::new(|| App::new().route("/healthz", web::get().to(healthz)))`），
//! lib target 只有 `version()` / `name()`。在此之前本 crate 的**唯一**测试是
//! `tests/smoke.rs` 里一行 `name_matches_crate!` 宏 —— 它验证的是 crate 名与
//! 版本号，**从来没有一个 HTTP 请求真的打过 `/healthz`**。
//!
//! 这是 `deploy/BACKEND_STATUS_v0.4.md` §4.1t 第 3 条记的"反向缺口：
//! 生产注册了但零测试覆盖"。
//!
//! ## 为什么用"起真实进程 + 真 HTTP 请求"而不是进程内 `init_service`
//!
//! 仓里的正确范式是"测试与生产共用同一张路由表"：audit-service 的
//! `handlers::configure`、另外 6 个 crate 的 `handlers::configure_routes`。
//! 但那 6 个 crate 的路由表在 **lib target** 里，而本 crate 的路由表在
//! **bin target**（`src/main.rs`）里 —— 集成测试编译时链接的是 lib target，
//! 拿不到 bin 里的 `App::new().route(...)`。
//!
//! 于是只剩两条路：
//!
//! 1. 把 `healthz` + 路由注册搬进 `src/lib.rs`（改生产代码；本切片的
//!    owner 边界只给了 `tests/` 下的新文件，所以**不在本切片范围内**）；
//! 2. **起真实的生产二进制，用真的 HTTP 请求打它**（本文件采用）。
//!
//! 第 2 条有一个第 1 条没有的优点：**它测的就是生产那个二进制实际在监听的
//! 路由表**。若哪天 `src/main.rs` 少注册一条路由、或改了 `/healthz` 的响应
//! 形状，这里立刻红 —— 而"在测试里重抄一份路由表"做不到这一点，那正是
//! §4.1t-2 记的"测试抄了路由表 → 与生产漂移"的坑（task-service 咬过一次）。
//!
//! 另有一条：本文件顺带证明了**生产二进制能真的起来并应答**，这比静态
//! 扫描多验了一层（静态扫描只看得见源码里的注册，看不见进程起不起来）。
//!
//! ## 不需要真实数据库
//!
//! 本服务启动时只读 `BIND_ADDR`，不读 `DATABASE_URL`、不连任何外部依赖，
//! 探针是纯内存应答。所以本文件**不标 `#[ignore]`**，本地 `cargo test` 直接跑。
//!
//! 依据: deploy/BACKEND_STATUS_v0.4.md §4.1t 第 3 条；
//! `crates/common/src/lib.rs` 的 `AppMeta`（`/healthz` 响应体的 `app` 字段）

use std::io::{ErrorKind, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

/// 生产二进制的绝对路径。
///
/// cargo 在编译集成测试时会给同名 bin target 设置 `CARGO_BIN_EXE_<name>`，
/// 于是这里拿到的就是**生产那个二进制**，而不是测试里另造的一个。
const BIN: &str = env!("CARGO_BIN_EXE_office-converter-service");

/// 本 crate 的包名 —— `/healthz` 的 `app.name` 必须自报它。
///
/// 2026-10-05 全仓修过一次"所有服务都自报 `cats-common`"的缺陷
/// （`AppMeta::current()` 返回的是共享库的名字），本文件是那件事的回归钉子。
const PKG: &str = env!("CARGO_PKG_NAME");

/// 起起来的服务进程 + 它的监听地址。
struct Service {
    child: Child,
    addr: SocketAddr,
}

impl Drop for Service {
    fn drop(&mut self) {
        // 兜底：无论用例正常结束还是 panic，都不许把子进程留在后台。
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// 借一个操作系统当前空闲的端口。
///
/// 先 bind 再 drop：端口在 drop 到 spawn 之间被别的进程抢走的概率极低；
/// 真抢到了（子进程因端口被占而提前退出）就换下一个（见 `start` 的重试）。
fn free_port() -> u16 {
    let listener = TcpListener::bind("127.0.0.1:0").expect("bind 127.0.0.1:0");
    listener.local_addr().expect("local_addr").port()
}

/// 等服务在 `addr` 上开始监听。`Err` 的内容是失败原因（用于最后的报错信息）。
fn wait_listening(child: &mut Child, addr: SocketAddr) -> Result<(), String> {
    let deadline = Instant::now() + Duration::from_secs(20);
    while Instant::now() < deadline {
        match child.try_wait() {
            Ok(Some(status)) => return Err(format!("二进制提前退出（{status}）")),
            Ok(None) => {}
            Err(e) => return Err(format!("try_wait 失败: {e}")),
        }
        if TcpStream::connect_timeout(&addr, Duration::from_millis(200)).is_ok() {
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    Err(format!("20 秒内没有在 {addr} 上监听起来"))
}

/// 起生产二进制，等到它真的在监听为止。
fn start() -> Service {
    for attempt in 1..=3 {
        let port = free_port();
        let addr = SocketAddr::from(([127, 0, 0, 1], port));
        let mut child = match Command::new(BIN)
            .env("BIND_ADDR", format!("127.0.0.1:{port}"))
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
        {
            Ok(c) => c,
            Err(e) => panic!("无法启动生产二进制 {BIN}: {e}"),
        };

        match wait_listening(&mut child, addr) {
            Ok(()) => return Service { child, addr },
            Err(reason) => {
                let _ = child.kill();
                let _ = child.wait();
                if attempt == 3 {
                    panic!("{BIN} 连续 3 次都没能监听起来: {reason}");
                }
            }
        }
    }
    panic!("{BIN} 连续 3 次都没能监听起来");
}

/// 发一个 HTTP/1.1 GET，返回 (状态码, 响应体)。
fn http_get(addr: SocketAddr, path: &str) -> (u16, String) {
    let mut stream =
        TcpStream::connect_timeout(&addr, Duration::from_secs(5)).expect("连不上被测服务");
    stream
        .set_read_timeout(Some(Duration::from_secs(10)))
        .expect("设置读超时");
    let request = format!("GET {path} HTTP/1.1\r\nHost: {addr}\r\nConnection: close\r\n\r\n");
    stream.write_all(request.as_bytes()).expect("写请求失败");

    let mut raw: Vec<u8> = Vec::new();
    let mut buf = [0u8; 4096];
    loop {
        match stream.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => raw.extend_from_slice(&buf[..n]),
            Err(e) if e.kind() == ErrorKind::WouldBlock || e.kind() == ErrorKind::TimedOut => break,
            Err(e) => panic!("读响应失败: {e}"),
        }
    }

    let text = String::from_utf8_lossy(&raw).into_owned();
    let (head, body) = text
        .split_once("\r\n\r\n")
        .expect("HTTP 响应里没有头/体分隔");
    let status_line = head.lines().next().expect("HTTP 响应没有状态行");
    let code = status_line
        .split_whitespace()
        .nth(1)
        .expect("状态行里没有状态码")
        .parse::<u16>()
        .expect("状态码不是数字");
    let body = if head
        .to_ascii_lowercase()
        .contains("transfer-encoding: chunked")
    {
        decode_chunked(body)
    } else {
        body.to_string()
    };
    (code, body)
}

/// 解 chunked 编码。
///
/// actix-web 对已知长度的 JSON 一般用 `Content-Length`，但服务端行为会变，
/// 两种都认，省得哪天改了编码方式这条用例就假红。
fn decode_chunked(raw: &str) -> String {
    let mut out = String::new();
    let mut rest: &str = raw;
    loop {
        let Some((size_line, tail)) = rest.split_once("\r\n") else {
            break;
        };
        let size =
            usize::from_str_radix(size_line.trim().split(';').next().unwrap_or("0").trim(), 16)
                .unwrap_or(0);
        if size == 0 {
            break;
        }
        if tail.len() < size {
            out.push_str(tail);
            break;
        }
        out.push_str(&tail[..size]);
        rest = tail[size..].strip_prefix("\r\n").unwrap_or(&tail[size..]);
    }
    out
}

/// `/healthz` 必须返回 200，且是统一形状 `{"status","app":{"name","version"}}`。
#[test]
fn healthz_answers_200_with_standard_shape() {
    let service = start();
    let (status, raw_body) = http_get(service.addr, "/healthz");
    assert_eq!(status, 200, "/healthz 应当返回 200");

    let body: serde_json::Value = serde_json::from_str(raw_body.as_str())
        .unwrap_or_else(|e| panic!("响应体不是合法 JSON: {e}; body={raw_body}"));
    assert_eq!(body["status"], "ok");
    assert_eq!(
        body["app"]["name"], PKG,
        "app.name 必须自报本 crate，而不是共享库的名字"
    );
    assert_eq!(body["app"]["version"], env!("CARGO_PKG_VERSION"));

    // 顶层**恰好**两个键：多一个键（例如把 bind_addr 泄漏进来）同样会让
    // 外部监控的解析器失配。
    let mut keys: Vec<&str> = body
        .as_object()
        .expect("顶层是对象")
        .keys()
        .map(|k| k.as_str())
        .collect();
    keys.sort_unstable();
    assert_eq!(
        keys,
        vec!["app", "status"],
        "顶层应恰好 app + status 两个键"
    );

    // `app` 里也应恰好是 name + version 两个键。
    let mut app_keys: Vec<&str> = body["app"]
        .as_object()
        .expect("app 是对象")
        .keys()
        .map(|k| k.as_str())
        .collect();
    app_keys.sort_unstable();
    assert_eq!(
        app_keys,
        vec!["name", "version"],
        "app 应恰好 name + version 两个键"
    );
}

/// 未注册的路径必须 404 —— 顺带证明生产二进制没有多注册路由。
#[test]
fn unregistered_path_answers_404() {
    let service = start();
    let (status, _raw_body) = http_get(service.addr, "/v1/definitely-not-registered");
    assert_eq!(status, 404, "未注册的路径应当 404");
}
