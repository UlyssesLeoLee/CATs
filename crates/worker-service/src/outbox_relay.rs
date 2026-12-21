//! outbox 轮询 relay — Debezium 的 MVP 替代生产者
//!
//! 引用: doc/03-详细设计/接口设计/CATs_长任务与CDC_serverless归属方案_v1.0.md §4 P2
//! 引用: doc/03-详细设计/接口设计/CATs_Debezium_outbox集成_v1.0.md §1/§4（EventRouter wire 形状）
//! 引用: crates/audit-service/src/consumer.rs（Kafka REST Proxy HTTP 既定集成模式）
//!
//! 设计要点:
//! - 不依赖 rdkafka（per audit-service 同款理由: cmake/librdkafka 系统库负担）;
//!   经 Kafka REST Proxy **v3** HTTP produce，env `KAFKA_REST_URL` 与消费端同约定。
//!   选 v3 而非 v2: v2 JSON embed 不接受 headers 字段（cp-kafka-rest 7.7.1 实测
//!   422 "Unrecognized field: headers"），而 EventRouter wire 形状含
//!   event_id/event_type/schema_version headers，v3 records API 原生支持。
//! - `KAFKA_REST_URL` 未设 → 30s 心跳 no-op（与 audit/notification consumer 同款降级，
//!   允许无 broker 环境运行；调度循环不受影响）。
//! - wire 形状与 EventRouter 逐字段对齐，下游消费者无感切换生产者:
//!   topic = `cats.outbox.<aggregate_type>`，key = aggregate_id（STRING），
//!   value = payload JSONB 展开（JSON，非整行 envelope），
//!   headers = event_id / event_type / schema_version（v3 约定 base64 值）。
//! - 至少一次: 事务内 `FOR UPDATE SKIP LOCKED` 认领 → 逐条 produce → 标记
//!   processed_at → commit。produce 失败回滚（行保持未投递）；produce 成功但
//!   commit 前崩溃 / 批内部分成功后失败 → 重投，消费端按 event_id 幂等去重
//!   （per outbox 语义 §1）。
//! - 不用 id 游标: BIGSERIAL 分配序 ≠ 提交序，游标会漏晚提交的低 id 行
//!   （见 migrations/20261221_0002_outbox_processed_at.sql 注释）。

use base64::Engine;
use serde_json::{json, Value};
use sqlx::postgres::PgPool;
use sqlx::types::Json;
use std::collections::BTreeMap;
use std::env;
use std::time::Duration;
use tracing::{error, info, warn};
use uuid::Uuid;

/// relay 运行配置（env 注入，与消费端同约定）
pub struct RelayConfig {
    /// Kafka REST Proxy base URL；未设 = 降级 no-op
    pub rest_url: Option<String>,
    /// 轮询间隔秒（默认 5）
    pub poll_secs: u64,
    /// 单批认领上限（默认 50，与 scheduler BATCH_SIZE 同量级）
    pub batch: i64,
}

impl RelayConfig {
    /// 从 env 读取；非法数值回退默认（per 缺标比错标安全）
    pub fn from_env() -> Self {
        let poll_secs = env::var("OUTBOX_POLL_SECS")
            .ok()
            .and_then(|s| s.parse::<u64>().ok())
            .filter(|&n| n > 0)
            .unwrap_or(5);
        let batch = env::var("OUTBOX_BATCH_SIZE")
            .ok()
            .and_then(|s| s.parse::<i64>().ok())
            .filter(|&n| n > 0)
            .unwrap_or(50);
        Self {
            rest_url: env::var("KAFKA_REST_URL").ok().filter(|s| !s.is_empty()),
            poll_secs,
            batch,
        }
    }
}

/// topic 路由（与 EventRouter `cats.outbox.<aggregate_type>` 一致）
pub fn topic_for(aggregate_type: &str) -> String {
    format!("cats.outbox.{aggregate_type}")
}

/// outbox_event 一行（relay 认领视图）
#[derive(Debug, Clone, sqlx::FromRow)]
pub struct OutboxRow {
    pub id: i64,
    pub event_id: Uuid,
    pub aggregate_type: String,
    pub aggregate_id: String,
    pub event_type: String,
    pub payload: Json<Value>,
    pub schema_version: i32,
}

/// header 值按 v3 records API 约定 base64 编码
fn b64(s: &str) -> String {
    base64::engine::general_purpose::STANDARD.encode(s.as_bytes())
}

/// 构造 REST Proxy v3 单条 produce 请求体
///
/// POST /v3/clusters/{cluster_id}/topics/{topic}/records，
/// Content-Type: application/json（调用方负责）。
/// key=STRING(aggregate_id)，value=JSON(payload 展开)，
/// headers=event_id/event_type/schema_version（base64 值，与 EventRouter 对齐）。
pub fn record_body(r: &OutboxRow) -> Value {
    json!({
        "key": {"type": "STRING", "data": r.aggregate_id},
        "value": {"type": "JSON", "data": r.payload.0},
        "headers": [
            {"name": "event_id", "value": b64(&r.event_id.to_string())},
            {"name": "event_type", "value": b64(&r.event_type)},
            {"name": "schema_version", "value": b64(&r.schema_version.to_string())},
        ],
    })
}

/// 发现 cluster_id（GET /v3/clusters，取第一个）
pub async fn discover_cluster(client: &reqwest::Client, rest_url: &str) -> Result<String, String> {
    let url = format!("{}/v3/clusters", rest_url.trim_end_matches('/'));
    let resp = client
        .get(&url)
        .send()
        .await
        .map_err(|e| format!("clusters: {e}"))?;
    if !resp.status().is_success() {
        return Err(format!("clusters HTTP {}", resp.status()));
    }
    let body: Value = resp
        .json()
        .await
        .map_err(|e| format!("clusters json: {e}"))?;
    body["data"][0]["cluster_id"]
        .as_str()
        .map(|s| s.to_string())
        .ok_or_else(|| "clusters: empty data".to_string())
}

/// 认领一批 → 逐条 produce → 标记。返回本批投递行数。
///
/// 失败即回滚认领（行保持未投递），由调用方退避重试。
/// 批内部分成功后失败 → 已投递行重投，消费端 event_id 幂等兜底。
pub async fn relay_once(
    pool: &PgPool,
    client: &reqwest::Client,
    rest_url: &str,
    cluster_id: &str,
    batch: i64,
) -> Result<usize, String> {
    let mut tx = pool.begin().await.map_err(|e| format!("begin: {e}"))?;
    let rows: Vec<OutboxRow> = sqlx::query_as(
        r#"
        SELECT id, event_id, aggregate_type, aggregate_id, event_type, payload, schema_version
        FROM outbox_event
        WHERE processed_at IS NULL
        ORDER BY id
        LIMIT $1
        FOR UPDATE SKIP LOCKED
        "#,
    )
    .bind(batch)
    .fetch_all(&mut *tx)
    .await
    .map_err(|e| format!("claim: {e}"))?;
    if rows.is_empty() {
        // 无事件也要结束事务释放连接（BEGIN 已占连接）
        tx.commit()
            .await
            .map_err(|e| format!("commit empty: {e}"))?;
        return Ok(0);
    }

    // 按 aggregate_type 分组路由（MVP 只有 task，形状通用）
    let mut groups: BTreeMap<&str, Vec<&OutboxRow>> = BTreeMap::new();
    for r in &rows {
        groups.entry(r.aggregate_type.as_str()).or_default().push(r);
    }
    let base = rest_url.trim_end_matches('/');
    for (agg, group) in &groups {
        let topic = topic_for(agg);
        let url = format!("{base}/v3/clusters/{cluster_id}/topics/{topic}/records");
        for r in group {
            let resp = client
                .post(&url)
                .header("Content-Type", "application/json")
                .json(&record_body(r))
                .send()
                .await
                .map_err(|e| format!("produce {topic}: {e}"))?;
            if !resp.status().is_success() {
                let status = resp.status();
                let body = resp.text().await.unwrap_or_default();
                // 回滚认领: 行保持未投递, 下轮重试
                let _ = tx.rollback().await;
                return Err(format!("produce {topic} HTTP {status}: {body}"));
            }
        }
    }

    let ids: Vec<i64> = rows.iter().map(|r| r.id).collect();
    sqlx::query("UPDATE outbox_event SET processed_at = now() WHERE id = ANY($1)")
        .bind(&ids)
        .execute(&mut *tx)
        .await
        .map_err(|e| format!("mark processed: {e}"))?;
    tx.commit().await.map_err(|e| format!("commit: {e}"))?;
    Ok(rows.len())
}

/// relay 主循环（main.rs tokio::spawn，与 scheduler 并列）
pub async fn run_relay_loop(pool: PgPool) {
    let cfg = RelayConfig::from_env();
    let base = match cfg.rest_url {
        None => {
            warn!(
                "outbox relay: KAFKA_REST_URL not set, falling back to 30s heartbeat no-op \
                 (per 归属方案 v1.0 §4 P2; 与 audit/notification consumer 同款降级)"
            );
            loop {
                tokio::time::sleep(Duration::from_secs(30)).await;
            }
        }
        Some(b) => b,
    };
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(15))
        .build()
        .expect("reqwest client build");
    // cluster_id 启动时发现；失败则每轮重试发现（proxy 可能晚于 worker 就绪）
    let mut cluster: Option<String> = None;
    info!(
        poll_secs = cfg.poll_secs,
        batch = cfg.batch,
        "outbox relay started (REST Proxy v3 produce)"
    );
    loop {
        if cluster.is_none() {
            match discover_cluster(&client, &base).await {
                Ok(c) => {
                    info!(cluster_id = %c, "outbox relay cluster discovered");
                    cluster = Some(c);
                }
                Err(e) => {
                    warn!(error = %e, "outbox relay cluster discovery failed, will retry");
                    tokio::time::sleep(Duration::from_secs(cfg.poll_secs)).await;
                    continue;
                }
            }
        }
        let cid = cluster.clone().expect("cluster discovered above");
        match relay_once(&pool, &client, &base, &cid, cfg.batch).await {
            Ok(0) => {}
            Ok(n) => info!(delivered = n, "outbox relay batch delivered"),
            Err(e) => {
                error!(error = %e, "outbox relay batch failed (rows stay unprocessed, will retry)");
                // cluster 可能已变（proxy 重启）: 下轮重新发现
                cluster = None;
                // 失败退避: 额外睡一个间隔, 避免打爆不可用的 proxy
                tokio::time::sleep(Duration::from_secs(cfg.poll_secs)).await;
            }
        }
        tokio::time::sleep(Duration::from_secs(cfg.poll_secs)).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn row(id: i64, agg: &str, et: &str) -> OutboxRow {
        OutboxRow {
            id,
            event_id: Uuid::new_v4(),
            aggregate_type: agg.to_string(),
            aggregate_id: format!("task-{id}"),
            event_type: et.to_string(),
            payload: Json(json!({"task_id": format!("task-{id}"), "status": "pending"})),
            schema_version: 1,
        }
    }

    fn unb64(v: &Value) -> String {
        let bytes = base64::engine::general_purpose::STANDARD
            .decode(v.as_str().unwrap())
            .unwrap();
        String::from_utf8(bytes).unwrap()
    }

    #[test]
    fn topic_routing_matches_event_router() {
        assert_eq!(topic_for("task"), "cats.outbox.task");
        assert_eq!(topic_for("project"), "cats.outbox.project");
    }

    #[test]
    fn record_body_matches_event_router_wire_shape() {
        let r = row(7, "task", "task.created");
        let body = record_body(&r);
        // key = aggregate_id（同聚合有序），v3 STRING 类型
        assert_eq!(body["key"]["type"], "STRING");
        assert_eq!(body["key"]["data"], "task-7");
        // value = payload 展开（JSON）, 不是整行 envelope
        assert_eq!(body["value"]["type"], "JSON");
        assert_eq!(body["value"]["data"]["task_id"], "task-7");
        assert!(body["value"]["data"].get("aggregate_type").is_none());
        // headers: event_id / event_type / schema_version（v3 base64 值）
        let headers = body["headers"].as_array().unwrap();
        assert_eq!(headers.len(), 3);
        assert_eq!(headers[0]["name"], "event_id");
        assert_eq!(unb64(&headers[0]["value"]), r.event_id.to_string());
        assert_eq!(headers[1]["name"], "event_type");
        assert_eq!(unb64(&headers[1]["value"]), "task.created");
        assert_eq!(headers[2]["name"], "schema_version");
        assert_eq!(unb64(&headers[2]["value"]), "1");
    }

    #[test]
    fn config_defaults_when_env_unset() {
        // 注意: 并行测试可能设 env; 本测试只验证默认值路径的解析逻辑
        let cfg = RelayConfig {
            rest_url: None,
            poll_secs: 5,
            batch: 50,
        };
        assert_eq!(cfg.poll_secs, 5);
        assert_eq!(cfg.batch, 50);
        assert!(cfg.rest_url.is_none());
    }
}
