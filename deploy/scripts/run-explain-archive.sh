#!/usr/bin/env bash
# T-23 EXPLAIN 热查询归档 —— 本地复跑入口（CI 权威路径见 ci-rust-test.yaml e2e job）
# 引用: doc/03-详细设计/SQL/CATs_T-04_SQL_EXPLAIN复核报告_v1.2.md §4
# 用法: PGHOST=... PGUSER=... PGPASSWORD=... bash deploy/scripts/run-explain-archive.sh [outdir]
# 逐库 psql -f；ON_ERROR_STOP=0（归档不阻断，ERROR 会留在 txt 里供复核）。
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT="${1:-explain-archive}"
mkdir -p "$OUT"
SQL=deploy/scripts/explain-hot-queries.sql

split_and_run() {
  local db="$1" marker="$2"
  awk -v m="-- @database $marker" '
    $0 == m { found=1; next }
    found && /^-- @database / { exit }
    found { print }
  ' "$SQL" > "$OUT/$db.queries.sql"
  echo "--- $db ---"
  psql -h "${PGHOST:-127.0.0.1}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" \
       -d "$db" -v ON_ERROR_STOP=0 -f "$OUT/$db.queries.sql" > "$OUT/$db.txt" 2>&1 || true
  grep -c ERROR "$OUT/$db.txt" || true
}

split_and_run project_db project_db
split_and_run task_db task_db
echo "archive written to $OUT/"
