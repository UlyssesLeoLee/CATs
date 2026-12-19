# CATs T-04 SQL EXPLAIN 复核报告 v1.2（CI 实证版）

> 日期: 2026-12-20 · Sprint 4 T-23 收口 · 前版: v1.1（静态复核，保留不改写）
> 实证来源: PR #27 CI run 50539257967 · job 155943105553 · artifact `explain-hot-queries`
> 原始 plan 全文归档: 本目录 `explain-archive-v1.2/{project_db.txt, task_db.txt}`
> 引擎: PostgreSQL 18.7 (Debian 18.7-1.pgdg13+5)，CI service container
> 脚本: `deploy/scripts/explain-hot-queries.sql`（seed 100K projects / 100K TM / 10K vectors / 10K game_locale_units / 100K tasks，ANALYZE 后 EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)）

## 1. 结论

**7 条热查询计划全部实证归档，无 ERROR，全部命中预期索引路径（Q1 除外，见 §3 注记）。**
v1.1 的静态推断（分区裁剪 / HNSW / 索引分页）在真实 PG 18.7 上全部得到验证。

## 2. 实测汇总

| # | 查询 | 计划要点 | Execution Time |
|---|---|---|---|
| Q1 | projects 分页（workspace_id + status，LIMIT 20） | Seq Scan projects（见注记） | 2.101 ms |
| Q2 | tasks 列项目 + 状态过滤（LIMIT 50） | Index Scan `idx_tasks_created_at`，Filter status/project_id，Rows Removed 24 | **0.051 ms** |
| Q3 | TM 精确匹配（project_id + source_text） | Append 16 分区，**仅 p00 执行**（分区裁剪生效），其余 never executed | 2.434 ms |
| Q4 | TM 模糊匹配（HNSW cosine ≥0.85，LIMIT 10） | **Index Scan `idx_tm_vectors_hnsw`**（Order By embedding <=>），Nested Loop 回 TM p00 | 3.710 ms |
| Q5 | report 日用量（project_id + 7 天窗 GROUP BY day） | Bitmap Heap Scan（created_at 窗）+ HashAggregate，8 天桶 | 9.513 ms |
| Q6a | game_locale_units 单元定位 | **Index Scan UNIQUE(project_id, engine, unit_id)**，Index Searches: 1 | 1.773 ms |
| Q6b | game_locale_units 增量比对（content_hash） | **Index Scan `idx_glu_content_hash`** | 1.595 ms |

## 3. 注记与偏差

1. **Q1 Seq Scan**：seed 把 100K projects 全挂同一 workspace，选择率 100%，planner 弃 `idx_projects_workspace` 属正确行为；真实多租户分布下应走索引。不视为缺陷，留待生产数据复核。
2. **Q2 走 created_at 索引而非 (project_id, created_at) 复合**：单 project seed 下 LIMIT 50 提前终止，0.051ms 已极优；多 project 场景如退化再评估复合索引。
3. **schema 订正（本轮根因修复的连带）**：task_db 旧 init（org_id/title/media_type 模型）已停用，Q2/Q5 的 org_id 按权威 20260920 schema 改写为 project_id；status 枚举用 running（无 in_progress）；seed 去 created_by 列。
4. **Q6 为 T-38 新增**：game_locale_units 两条索引路径（UNIQUE 定位 + content_hash 增量）首次实证。
5. v1.1 §8 的 CI 归档设计已落地：`ci-rust-test.yaml` e2e job 内 EXPLAIN 步骤 + artifact 上传（retention 30 天），本目录为 run 50539257967 的落盘副本。

## 4. 复现

```
gh run download 50539257967 --repo UlyssesLeoLee/CATs --name explain-hot-queries
```

或本地有 PG 时：`bash deploy/scripts/run-explain-archive.sh`（逐库 psql -f，ON_ERROR_STOP=0 归档不阻断）。
