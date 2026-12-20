//! project_db 持久化（Sprint 5 T-41，设计书 §6.2 / §10.1）。
//!
//! 表 `game_locale_units` 挂载于既有 project_db（migration:
//! crates/project-service/migrations/20261219_0001_game_locale_units.sql），
//! 避免为低频域新增独立 PG 实例。本模块只做数据访问，不含业务裁决。
//!
//! 连接用 `connect_lazy`：启动不真连 PG（与 task/project-service 同模式），
//! 首次查询才建连；readyz 用 `ping` 显式探活。

use std::collections::BTreeMap;

use chrono::{DateTime, Utc};
use serde::Serialize;
use sqlx::postgres::PgPoolOptions;
use sqlx::{PgPool, Row};
use uuid::Uuid;

use crate::domain::GameLocaleUnit;
use crate::hash::content_hash;

/// 建 lazy 连接池（不真连；URL 非法才报错）。
pub fn connect_lazy(url: &str) -> Result<PgPool, sqlx::Error> {
    PgPoolOptions::new().max_connections(8).connect_lazy(url)
}

/// DB 可达性（readyz 用）。
pub async fn ping(pool: &PgPool) -> bool {
    sqlx::query("SELECT 1").execute(pool).await.is_ok()
}

/// 列表/快照用的存储视图（不含 JSONB 大字段，MVP 列表足够）。
#[derive(Debug, Clone, Serialize)]
pub struct StoredUnit {
    pub unit_id: String,
    pub source_text: String,
    pub context_hint: Option<String>,
    pub rich_text_dialect: String,
    pub content_hash: String,
    pub updated_at: DateTime<Utc>,
    pub orphaned_at: Option<DateTime<Utc>>,
}

/// 同事务 upsert 抽取单元（ON CONFLICT (project_id, engine, unit_id)）。
/// 返回写入条数。重新出现的 unit 清除 orphaned 标记。
pub async fn upsert_units(
    pool: &PgPool,
    project_id: Uuid,
    engine: &str,
    units: &[GameLocaleUnit],
) -> Result<u64, sqlx::Error> {
    let mut tx = pool.begin().await?;
    let mut n = 0u64;
    for u in units {
        let hash = content_hash(&u.source_text);
        let placeholders =
            serde_json::to_value(&u.placeholders).map_err(|e| sqlx::Error::Encode(Box::new(e)))?;
        let plural = match &u.plural {
            Some(p) => Some(serde_json::to_value(p).map_err(|e| sqlx::Error::Encode(Box::new(e)))?),
            None => None,
        };
        let ui = match &u.ui_constraint {
            Some(c) => Some(serde_json::to_value(c).map_err(|e| sqlx::Error::Encode(Box::new(e)))?),
            None => None,
        };
        let meta =
            serde_json::to_value(&u.engine_meta).map_err(|e| sqlx::Error::Encode(Box::new(e)))?;
        sqlx::query(
            "INSERT INTO game_locale_units \
             (project_id, engine, unit_id, source_text, context_hint, placeholders, \
              plural_spec, ui_constraint, rich_text_dialect, engine_meta, content_hash) \
             VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) \
             ON CONFLICT (project_id, engine, unit_id) DO UPDATE SET \
               source_text = EXCLUDED.source_text, \
               context_hint = EXCLUDED.context_hint, \
               placeholders = EXCLUDED.placeholders, \
               plural_spec = EXCLUDED.plural_spec, \
               ui_constraint = EXCLUDED.ui_constraint, \
               rich_text_dialect = EXCLUDED.rich_text_dialect, \
               engine_meta = EXCLUDED.engine_meta, \
               content_hash = EXCLUDED.content_hash, \
               orphaned_at = NULL, \
               updated_at = now()",
        )
        .bind(project_id)
        .bind(engine)
        .bind(&u.unit_id)
        .bind(&u.source_text)
        .bind(&u.context_hint)
        .bind(&placeholders)
        .bind(&plural)
        .bind(&ui)
        .bind(&u.rich_text_dialect)
        .bind(&meta)
        .bind(&hash)
        .execute(&mut *tx)
        .await?;
        n += 1;
    }
    tx.commit().await?;
    Ok(n)
}

/// 把本次抽取中消失的 unit 标记 orphaned（宽限期人工确认，不物理删除；
/// 设计书 §10.2）。best-effort：调用方失败仅记日志。
pub async fn mark_orphaned(
    pool: &PgPool,
    project_id: Uuid,
    engine: &str,
    orphaned: &[String],
) -> Result<u64, sqlx::Error> {
    if orphaned.is_empty() {
        return Ok(0);
    }
    let r = sqlx::query(
        "UPDATE game_locale_units SET orphaned_at = now() \
         WHERE project_id = $1 AND engine = $2 AND unit_id = ANY($3) \
           AND orphaned_at IS NULL",
    )
    .bind(project_id)
    .bind(engine)
    .bind(orphaned)
    .execute(pool)
    .await?;
    Ok(r.rows_affected())
}

/// 分页列表（unit_id 升序，确定性）。
pub async fn list_units(
    pool: &PgPool,
    project_id: Uuid,
    engine: &str,
    limit: i64,
    offset: i64,
) -> Result<Vec<StoredUnit>, sqlx::Error> {
    let rows = sqlx::query(
        "SELECT unit_id, source_text, context_hint, rich_text_dialect, \
                content_hash, updated_at, orphaned_at \
         FROM game_locale_units \
         WHERE project_id = $1 AND engine = $2 \
         ORDER BY unit_id LIMIT $3 OFFSET $4",
    )
    .bind(project_id)
    .bind(engine)
    .bind(limit)
    .bind(offset)
    .fetch_all(pool)
    .await?;
    Ok(rows
        .iter()
        .map(|r| StoredUnit {
            unit_id: r.get("unit_id"),
            source_text: r.get("source_text"),
            context_hint: r.get("context_hint"),
            rich_text_dialect: r.get("rich_text_dialect"),
            content_hash: r.get("content_hash"),
            updated_at: r.get("updated_at"),
            orphaned_at: r.get("orphaned_at"),
        })
        .collect())
}

/// 上次快照: unit_id → content_hash（增量比对基准，含 orphaned——
/// orphan 宽限期内仍算「上次见过」，避免反复判 added）。
pub async fn fetch_snapshot(
    pool: &PgPool,
    project_id: Uuid,
    engine: &str,
) -> Result<BTreeMap<String, String>, sqlx::Error> {
    let rows = sqlx::query(
        "SELECT unit_id, content_hash FROM game_locale_units \
         WHERE project_id = $1 AND engine = $2",
    )
    .bind(project_id)
    .bind(engine)
    .fetch_all(pool)
    .await?;
    Ok(rows
        .iter()
        .map(|r| {
            (
                r.get::<String, _>("unit_id"),
                r.get::<String, _>("content_hash"),
            )
        })
        .collect())
}
