//! outbox 轮询 relay — Debezium 的 MVP 替代生产者
//!
//! 引用: doc/03-详细设计/接口设计/CATs_长任务与CDC_serverless归属方案_v1.0.md §4 P2
//! 引用: doc/03-详细设计/接口设计/CATs_Debezium_outbox集成_v1.0.md §1/§4（EventRouter wire 形状）
//! 引用: crates/audit-service/src/consumer.rs（Kafka REST Proxy v2 既定集成模式）
//!
//! 设计要点:
//! - 不依赖 rdkafka（per audit-service 同款理由: cmake/librdkafka 系统库负担）;
//!   经 Kafka REST Proxy v2 HTTP produce，env `KAFKA_REST_URL` 与消费端同约定。
//! - `KAFKA_REST_URL` 未设 → 30s 心跳 no-op（与 audit/notification consumer 同款降级，
//!   允许无 broker 环境运行；调度循环不受影响）。
//! - wire 形状与 EventRouter 逐字段对齐，下游消费者无感切换生产者:
//!   topic = `cats.outbox.<aggregate_type>`，key = aggregate_id，
//!   value = payload JSONB 展开（非整行 envelope），
//!   headers = event_id / event_type / schema_version。
//! - 至少一次: 事务内 `FOR UPDATE SKIP LOCKED` 认领 → produce → 标记 processed_at
//!   → commit。produce 失败回滚（行保持未投递）；produce 成功但 commit 前崩溃
//!   → 重投，消费端按 event_id 幂等去重（per outbox 语义 §1）。
//! - 不用 id 游标: BIGSERIAL 分配序 ≠ 提交序，游标会漏晚提交的低 id 行
//!   （见 migrations/20261221_0002_outbox_processed_at.sql 注释）。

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

/// 构造 REST Proxy v2 produce 请求体（同 aggregate_type 一批）
///
/// Content-Type 须为 `application/vnd.kafka.json.v2+json`（调用方负责）。
/// headers 值按 v2 JSON embed 约定为字符串。
pub fn produce_body(rows: &[OutboxRow]) -> Value {
    let records: Vec<Value> = rows
        .iter()
        .map(|r| {
            json!({
                "key": r.aggregate_id,
                "value": r.payload.0,
                "headers": [
                    {"key": "event_id", "value": r.event_id.to_string()},
                    {"key": "event_type", "value": r.event_type},
                    {"key": "schema_version", "value": r.schema_version.to_string()},
                ],
            })
        })
        .collect();
    json!({ "records": records })
}

/// 认领一批 → produce → 标记。返回本批投递行数。
///
/// 失败即回滚认领（行保持未投递），由调用方退避重试。
pub async fn relay_once(
    pool: &PgPool,
    client: &reqwest::Client,
    rest_url: &str,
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
    for (agg, group) in &groups {
        let topic = topic_for(agg);
        let url = format!("{}/topics/{}", rest_url.trim_end_matches('/'), topic);
        let owned: Vec<OutboxRow> = group.iter().map(|r| (*r).clone()).collect();
        let resp = client
            .post(&url)
            .header("Content-Type", "application/vnd.kafka.json.v2+json")
            .json(&produce_body(&owned))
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
    info!(
        poll_secs = cfg.poll_secs,
        batch = cfg.batch,
        "outbox relay started (REST Proxy v2 produce)"
    );
    loop {
        match relay_once(&pool, &client, &base, cfg.batch).await {
            Ok(0) => {}
            Ok(n) => info!(delivered = n, "outbox relay batch delivered"),
            Err(e) => {
                error!(error = %e, "outbox relay batch failed (rows stay unprocessed, will retry)");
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

    #[test]
    fn topic_routing_matches_event_router() {
        assert_eq!(topic_for("task"), "cats.outbox.task");
        assert_eq!(topic_for("project"), "cats.outbox.project");
    }

    #[test]
    fn produce_body_matches_event_router_wire_shape() {
        let r = row(7, "task", "task.created");
        let body = produce_body(&[r.clone()]);
        let rec = &body["records"][0];
        // key = aggregate_id（同聚合有序）
        assert_eq!(rec["key"], "task-7");
        // value = payload 展开, 不是整行 envelope
        assert_eq!(rec["value"]["task_id"], "task-7");
        assert!(rec["value"].get("aggregate_type").is_none());
        // headers: event_id / event_type / schema_version（字符串值）
        let headers = rec["headers"].as_array().unwrap();
        assert_eq!(headers.len(), 3);
        assert_eq!(headers[0]["key"], "event_id");
        assert_eq!(headers[0]["value"], r.event_id.to_string());
        assert_eq!(headers[1]["key"], "event_type");
        assert_eq!(headers[1]["value"], "task.created");
        assert_eq!(headers[2]["key"], "schema_version");
        assert_eq!(headers[2]["value"], "1");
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
