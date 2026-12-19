-- =====================================================================
-- CATs T-23: EXPLAIN hot-query archive (CI 实证路线, 与 T-33 先例一致)
-- 引用: doc/03-详细设计/SQL/CATs_T-04_SQL_EXPLAIN复核报告_v1.1.md §3 (5 条 query)
--       .github/workflows/ci-rust-test.yaml e2e job 步骤
--       "EXPLAIN hot-query archive (T-23)"
--
-- 用法（CI 内）:
--   本文件按 `-- @database <db>` 标记分段。CI 步骤用 awk 把各段拆成
--   explain-archive/<db>.queries.sql，再对对应库执行:
--     psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -U postgres -d <db> -f <段文件>
--   原始 plan 输出归档到 explain-archive/<db>.txt，随 artifact
--   `explain-hot-queries` 上传（retention 30 天）。
--
-- 与报告 §3 的口径差异（如实登记，详见报告 §8）:
--   * 报告写于 Sprint 2，彼时 schema 假设 projects.org_id /
--     translation_memory.tenant_id+approved+embedding。现行 migrations
--     （crates/project-service/migrations/20260920_0001_init.sql 等）中:
--       - projects 用 workspace_id（org_id 零引用）
--       - translation_memory 无 tenant_id/approved/embedding 列，
--         向量在 tm_vectors(embedding vector(1024), HNSW)
--     故 Q1/Q3/Q4 按现行真实列名改写，语义与报告一致（分页/精确命中/
--     余弦模糊匹配）。$1/$2 参数用字面量替代。
--   * CI seed 规模: 10K projects / 100K tasks / 10K TM+向量，
--     小于 Sprint 2 的 10K/100K/500K 基线；latency 数字不可直接与 §3 对比，
--     归档价值在 plan 形状 + BUFFERS 实证。
--   * seed 在 e2e suite 全部跑完之后执行，不污染任何测试种子数据。
-- =====================================================================

-- @database project_db
\echo '=== T-23 EXPLAIN archive: project_db ==='
SELECT version();

-- ---- seed（仅供 EXPLAIN ANALYZE 有真实数据量；在 e2e suite 之后执行）----
INSERT INTO projects (workspace_id, name, source_lang, target_lang, status, owner_user_id, created_at)
SELECT '11111111-1111-4111-8111-111111111111'::uuid,
       'seed-project-' || g,
       'en', 'zh',
       CASE WHEN g % 10 = 0 THEN 'archived' ELSE 'active' END,
       '22222222-2222-4222-8222-222222222222'::uuid,
       now() - (g || ' minutes')::interval
FROM generate_series(1, 10000) AS g;

INSERT INTO translation_memory (project_id, source_lang, target_lang, source_text, target_text, source_hash)
SELECT p.id, 'en', 'zh',
       'seed source ' || g,
       '种子译文 ' || g,
       md5(g::text)
FROM (SELECT id FROM projects
      WHERE workspace_id = '11111111-1111-4111-8111-111111111111'::uuid
      ORDER BY created_at DESC LIMIT 1) AS p
CROSS JOIN generate_series(1, 10000) AS g;

INSERT INTO tm_vectors (project_id, tm_id, embedding)
SELECT project_id, id,
       ('[' || (SELECT string_agg((random() * 0.1)::numeric(6,4)::text, ',')
                FROM generate_series(1, 1024)) || ']')::vector
FROM translation_memory;

ANALYZE projects;
ANALYZE translation_memory;
ANALYZE tm_vectors;

-- ---- Q1. project-service 列 workspace 项目（分页）----
-- 报告 §3 Q1 的 org_id 按现行 schema 改写为 workspace_id（见文件头）。
\echo '=== Q1: projects pagination (workspace_id + status, ORDER BY created_at DESC LIMIT 20) ==='
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT id, name, workspace_id, created_at
FROM projects
WHERE workspace_id = '11111111-1111-4111-8111-111111111111'::uuid
  AND status = 'active'
ORDER BY created_at DESC
LIMIT 20 OFFSET 0;

-- ---- Q3. translation-core TM 100% 命中（精确匹配）----
-- 报告 §3 Q3 的 tenant_id/approved 在现行 schema 不存在；
-- 按 project_id + source_text 精确命中改写（tm_id 即 translation_memory.id）。
\echo '=== Q3: TM exact match (project_id + source_text, LIMIT 5) ==='
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT id AS tm_id, source_text, target_text
FROM translation_memory
WHERE project_id = (SELECT id FROM projects
                    WHERE workspace_id = '11111111-1111-4111-8111-111111111111'::uuid
                    ORDER BY created_at DESC LIMIT 1)
  AND source_text = 'seed source 4242'
LIMIT 5;

-- ---- Q4. translation-core TM 模糊匹配（pgvector 余弦, HNSW）----
-- 报告 §3 Q4 的 embedding 列在现行 schema 位于 tm_vectors；
-- 查询向量用 1024 维常量字面量（0.01 × 1024）替代 $1。
\echo '=== Q4: TM fuzzy match (tm_vectors HNSW cosine, threshold 0.85, LIMIT 10) ==='
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT tm.id AS tm_id, tm.source_text, tm.target_text,
       1 - (v.embedding <=> q.vec) AS similarity
FROM tm_vectors v
JOIN translation_memory tm
  ON tm.project_id = v.project_id AND tm.id = v.tm_id
CROSS JOIN (SELECT ('[' || (SELECT string_agg('0.0100', ',')
                            FROM generate_series(1, 1024)) || ']')::vector AS vec) q
WHERE v.project_id = (SELECT id FROM projects
                      WHERE workspace_id = '11111111-1111-4111-8111-111111111111'::uuid
                      ORDER BY created_at DESC LIMIT 1)
  AND 1 - (v.embedding <=> q.vec) >= 0.85
ORDER BY v.embedding <=> q.vec
LIMIT 10;

-- ---- Q6. game-localization 单元定位 + content_hash 增量比对（T-38）----
-- 判据要求 T-38 落地后附 game_locale_units 索引实证。
-- seed 10K 单元挂 seed 项目；两条查询分别命中 UNIQUE(project_id,engine,unit_id)
-- 与 idx_glu_content_hash。
INSERT INTO game_locale_units (project_id, engine, unit_id, source_text, content_hash)
SELECT p.id, 'godot', 'unit-' || g, 'game source ' || g, md5(g::text)
FROM (SELECT id FROM projects
      WHERE workspace_id = '11111111-1111-4111-8111-111111111111'::uuid
      ORDER BY created_at DESC LIMIT 1) AS p
CROSS JOIN generate_series(1, 10000) AS g;

ANALYZE game_locale_units;

\echo '=== Q6a: game_locale_units unique lookup (project_id, engine, unit_id) ==='
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT id, source_text, content_hash
FROM game_locale_units
WHERE project_id = (SELECT id FROM projects
                    WHERE workspace_id = '11111111-1111-4111-8111-111111111111'::uuid
                    ORDER BY created_at DESC LIMIT 1)
  AND engine = 'godot'
  AND unit_id = 'unit-4242';

\echo '=== Q6b: game_locale_units incremental diff (project_id + content_hash) ==='
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT unit_id, source_text
FROM game_locale_units
WHERE project_id = (SELECT id FROM projects
                    WHERE workspace_id = '11111111-1111-4111-8111-111111111111'::uuid
                    ORDER BY created_at DESC LIMIT 1)
  AND content_hash = md5('4242');

-- @database task_db
\echo '=== T-23 EXPLAIN archive: task_db ==='
SELECT version();

-- ---- seed（100K tasks，project_id 固定字面量；created_at 散布最近 30 天）----
-- 2026-12-20 订正：task_db 权威 schema 为 20260920_0001_init.sql（通用任务模型，
-- task_type/input_payload/progress）；旧 org_id/title/media_type 模型已停用
-- （见 crates/task-service/migrations/0001_init_task_db.sql 停用说明）。
INSERT INTO tasks (project_id, task_type, status, input_payload, created_by, created_at)
SELECT '33333333-3333-4333-8333-333333333333'::uuid,
       'translate',
       (ARRAY['pending','in_progress','completed'])[1 + g % 3],
       '{}'::jsonb,
       '55555555-5555-4555-8555-555555555555'::uuid,
       now() - ((g % 43200) || ' minutes')::interval
FROM generate_series(1, 100000) AS g;

ANALYZE tasks;

-- ---- Q2. task-service 列项目任务 + 状态过滤 ----
-- 报告 §3 Q2 的 org_id 按现行 schema 改写为 project_id；$2 用
-- ARRAY['pending','in_progress'] 字面量替代。
\echo '=== Q2: tasks by project + status filter (ORDER BY created_at DESC LIMIT 50) ==='
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT id, project_id, status, created_at
FROM tasks
WHERE project_id = '33333333-3333-4333-8333-333333333333'::uuid
  AND status = ANY(ARRAY['pending','in_progress'])
ORDER BY created_at DESC
LIMIT 50 OFFSET 0;

-- ---- Q5. report-service 跨库只读用量统计（report 复用 task_db）----
-- 报告 §3 Q5 的 org_id 改写为 project_id；$2/$3 时间窗用 now() 相对字面量
-- 替代（最近 7 天），保证任何日期跑 CI 都命中 seed 数据。
\echo '=== Q5: report daily task count (project_id + 7-day window, GROUP BY day) ==='
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT date_trunc('day', created_at) AS day, COUNT(*) AS task_count
FROM tasks
WHERE project_id = '33333333-3333-4333-8333-333333333333'::uuid
  AND created_at >= now() - interval '7 days'
  AND created_at <  now()
GROUP BY day
ORDER BY day;