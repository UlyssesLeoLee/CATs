//! GET /api/healthz — 存活探针（不查 DB）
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
    Ok(cs::json_resp(StatusCode::OK, json!({"status": "ok"})))
}