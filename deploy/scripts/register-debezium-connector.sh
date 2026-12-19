#!/usr/bin/env bash
# register-debezium-connector.sh — 幂等注册 CATs outbox Debezium connector (T-22)
# 引用: doc/03-详细设计/接口设计/CATs_Debezium_outbox集成_v1.0.md §4
#       deploy/k3s/kafka/cats-debezium-connect.yaml (Connect worker, REST 8083)
#       deploy/k3s/kafka/debezium-outbox-connector.json (connector 配置)
#
# 用法:
#   kubectl -n cats-data port-forward svc/cats-debezium-connect 8083:8083 &
#   bash deploy/scripts/register-debezium-connector.sh
#
# 环境变量:
#   CONNECT_URL     默认 http://localhost:8083
#   CONNECTOR_FILE  默认 <repo>/deploy/k3s/kafka/debezium-outbox-connector.json
#
# 幂等语义:
#   connector 不存在 → POST /connectors（创建）
#   connector 已存在 → PUT /connectors/<name>/config（用文件内容覆盖配置，
#                      重启 task 使新配置生效；不 DELETE，避免 offset 丢失）
#   重复执行结果一致。依赖: curl + (jq 或 python3) 用于 JSON 提取。
set -euo pipefail

CONNECT_URL="${CONNECT_URL:-http://localhost:8083}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONNECTOR_FILE="${CONNECTOR_FILE:-${SCRIPT_DIR}/../k3s/kafka/debezium-outbox-connector.json}"

if [ ! -f "$CONNECTOR_FILE" ]; then
  echo "!! connector 配置文件不存在: $CONNECTOR_FILE" >&2
  exit 1
fi

# JSON 提取工具（jq 优先，python3 兜底）
json_get() { # json_get <file> <python-expr-on-obj>
  if command -v jq >/dev/null 2>&1; then
    case "$2" in
      name)   jq -r '.name' "$1" ;;
      config) jq -c '.config' "$1" ;;
      *) echo "!! unknown json_get key: $2" >&2; return 1 ;;
    esac
  elif command -v python3 >/dev/null 2>&1; then
    python3 - "$1" "$2" <<'PY'
import json, sys
obj = json.load(open(sys.argv[1], encoding="utf-8"))
key = sys.argv[2]
if key == "name":
    print(obj["name"])
elif key == "config":
    print(json.dumps(obj["config"], ensure_ascii=False))
else:
    sys.exit(f"unknown key {key}")
PY
  else
    echo "!! 需要 jq 或 python3 之一来解析 connector JSON" >&2
    exit 1
  fi
}

NAME="$(json_get "$CONNECTOR_FILE" name)"
echo "==> connector: ${NAME} (connect: ${CONNECT_URL})"

# [1/4] 等 Connect REST 就绪（最多 60s）
ready=0
for _ in $(seq 1 30); do
  if curl -fsS "${CONNECT_URL}/connector-plugins" >/dev/null 2>&1; then
    ready=1; break
  fi
  sleep 2
done
if [ "$ready" != "1" ]; then
  echo "!! Connect REST 60s 内未就绪: ${CONNECT_URL}（先 port-forward / 查 pod 状态）" >&2
  exit 1
fi
echo "    Connect REST 就绪"

# [2/4] 幂等注册: 存在则 PUT config，不存在则 POST
existing="$(curl -fsS "${CONNECT_URL}/connectors")"
if printf '%s' "$existing" | grep -q "\"${NAME}\""; then
  echo "==> [2/4] ${NAME} 已存在 → PUT /connectors/${NAME}/config（覆盖配置）"
  cfg="$(json_get "$CONNECTOR_FILE" config)"
  resp="$(mktemp)"
  http="$(curl -sS -o "$resp" -w '%{http_code}' \
    -X PUT -H 'Content-Type: application/json' \
    --data "$cfg" "${CONNECT_URL}/connectors/${NAME}/config")"
  if [ "$http" != "200" ] && [ "$http" != "201" ]; then
    echo "!! PUT config 失败 HTTP ${http}:" >&2
    cat "$resp" >&2; echo >&2
    rm -f "$resp"
    exit 1
  fi
  rm -f "$resp"
else
  echo "==> [2/4] ${NAME} 不存在 → POST /connectors（创建）"
  resp="$(mktemp)"
  http="$(curl -sS -o "$resp" -w '%{http_code}' \
    -X POST -H 'Content-Type: application/json' \
    --data @"$CONNECTOR_FILE" "${CONNECT_URL}/connectors")"
  if [ "$http" != "201" ]; then
    echo "!! POST /connectors 失败 HTTP ${http}:" >&2
    cat "$resp" >&2; echo >&2
    rm -f "$resp"
    exit 1
  fi
  rm -f "$resp"
fi
echo "    注册成功"

# [3/4] 等 connector + task 进入 RUNNING（最多 120s；FAILED 立即报错带 trace）
state=""
for _ in $(seq 1 60); do
  status="$(curl -fsS "${CONNECT_URL}/connectors/${NAME}/status")"
  state="$(printf '%s' "$status" | python3 -c 'import json,sys; print(json.load(sys.stdin)["connector"]["state"])' 2>/dev/null \
        || printf '%s' "$status" | jq -r '.connector.state')"
  if [ "$state" = "RUNNING" ]; then
    break
  fi
  if [ "$state" = "FAILED" ]; then
    echo "!! connector FAILED，状态详情:" >&2
    printf '%s\n' "$status" >&2
    exit 1
  fi
  sleep 2
done
if [ "$state" != "RUNNING" ]; then
  echo "!! 120s 内未进入 RUNNING（当前: ${state:-unknown}）:" >&2
  curl -fsS "${CONNECT_URL}/connectors/${NAME}/status" >&2 || true
  echo >&2
  exit 1
fi
echo "==> [3/4] connector RUNNING"

# [4/4] 汇总
echo "==> [4/4] 完成。后续验证（插 outbox 行 → 观察 topic）见集成文档 §5:"
echo "    curl ${CONNECT_URL}/connectors/${NAME}/status"
echo "    kafka-console-consumer --bootstrap-server <broker>:9092 --topic cats.outbox.project --from-beginning"