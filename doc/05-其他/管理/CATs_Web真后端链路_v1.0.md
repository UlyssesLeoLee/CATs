# CATs Web 真后端链路 v1.0

- 文档编号: CATs-OPS-002
- 日期: 2026-12-20
- 状态: MVP 演示链路（非生产）
- 关联: CATs-OPS-001（前端 Vercel 部署）、ADR-15（客户端策略）、ADR-17（边缘 envoy）、`deploy/docker-compose-mvp.yml`

## 1. 链路总览

```
浏览器
  └─ https://cats-client.vercel.app        (Vercel 静态前端, cats-client)
       └─ fetch(VITE_API_BASE + /v1/…)     (构建时注入的边缘公网 URL)
            └─ https://<tunnel>.trycloudflare.com   (cloudflared 临时隧道)
                 └─ 本机 127.0.0.1:8080 envoy-edge  (jwt_authn 验签 + CORS + 注入 X-Cats-*)
                      └─ docker compose 内网各服务 (auth/project/task/…:8080)
                           └─ postgres (pgvector pg18, 8 个 logical db, db-init 已跑 migration)
```

- **边缘是唯一鉴权点**: envoy `jwt_authn`（HS256, `JWT_SECRET`）验签后注入
  `x-cats-user-id`(sub) / `x-cats-roles`(roles_csv)，并剥离客户端自带同名头。
  上游服务只认这两个头（per project-service/src/rbac.rs 全仓凭据契约）。
- **CORS**: envoy `envoy.filters.http.cors`（2026-12-20 新增），白名单
  `https://cats-client.vercel.app` + `http://localhost:5173/4173`；
  新增前端来源在 `deploy/envoy-mvp.yaml` 的 `typed_per_filter_config` 追加。
- **前端三态**（`apps/cats-client/src/lib/api.ts`）:
  1. Tauri 壳 → invoke → cats-bff（行为不变）
  2. Web + `VITE_API_BASE` 已注入 → 真 HTTP（本链路）
  3. Web 未注入 → mock 预览（Vercel 默认 build 行为不变）

## 2. 启动步骤（本机演示）

前置: Docker Desktop 运行中、cloudflared 已装、Rust 工具链（镜像内构建无需本机 cargo）。

```powershell
# 1) 演示密钥（不入仓；自行生成，auth-service 与 envoy 共用）
$env:JWT_SECRET = "<随机串>"

# 2) 构建镜像 + 起栈（首次镜像构建 20–40 分钟）
cd deploy
docker compose -f docker-compose-mvp.yml build
docker compose -f docker-compose-mvp.yml up -d
# db-init oneshot 建 8 库并跑 migration；kafka-init 预建 topic

# 3) 种子演示账号（argon2id；口令自行生成，不入仓）
#    INSERT INTO users_credential … ON CONFLICT DO NOTHING（auth_db）
docker exec -i cats-mvp-pg psql -U postgres -d auth_db < seed-admin.sql

# 4) 公网隧道（临时 URL，进程存活期间有效）
cloudflared tunnel --url http://localhost:8080

# 5) 前端注入边缘 URL 重构建 + 重部署
cd apps/cats-client
$env:VITE_API_BASE = "https://<tunnel>.trycloudflare.com"
npm run build
cd dist
vercel deploy --prod --yes
```

验证: 公网页面登录（admin + 演示口令）→ 项目列表（真 PG）→ 新建项目 → 派发翻译任务。

## 3. 演示账号与数据约定

- 用户名 `admin`（auth-service 对 username=admin 附加 Sponsor 角色）；口令在
  部署机本地保存，**不入仓、不写入本文档**。
- `workspace_id` 用固定演示 UUID `00000000-0000-4000-8000-000000000001`
  （projects.workspace_id 无 FK 约束）；M1 接真工作区管理后替换。
- 术语库 / TM / 离线队列在 Web 模式仍为本地/mock 能力（glossary-service 待 M1）。

## 4. 已知限制（诚实披露）

1. **隧道 URL 是临时的**: trycloudflare  quick tunnel 重启即换 URL，前端需随之
   重构建重部署。生产应换命名隧道（Cloudflare 账号 + 固定域名）或 VPS/ingress。
2. **本机演示栈不是生产**: compose MVP 栈无 HA/备份/监控；生产路径是 k3s
   （`deploy/k3s/`）+ CNPG + Kafka Strimzi（per 部署设计书）。
3. **Vercel 只托管前端**: 12 个 actix 常驻服务 + PG + Kafka 与 serverless 不兼容，
   后端不上 Vercel（per CATs-OPS-001 §边界）。
4. Web 模式登录态存 localStorage（access_token）；refresh 流程 Web 端待接
   （Tauri 壳已有完整 JWT+refresh）。

## 5. Serverless 化演进（2026-12-21，取代 §4.3 结论）

用户定策：「PG 可以用 Neon，其他改造成适合 serverless 的模式」。落地：

- **PG → Neon**: project `cats`（`still-dew-07425690`，`aws-us-east-2`，PG18，
  0.25 CU scale-to-zero）。auth/project/task 三库已迁（migrations 按文件名序
  执行 + admin argon2id 种子）。连接串仅存部署机 scratch，**不入仓**。
  既有 Neon 项目 JiraLike 未动。
- **API → Vercel 原生 Rust runtime**: `apps/cats-serverless/`（`vercel_runtime`
  2.4.1，独立 workspace，9 端点：healthz + auth login/refresh/logout/me +
  projects 列表/创建/详情/更新/删除 + tasks 同形）。JWT 验签与 CORS 下沉函数内；
  Neon 用 **pooled** 连接串 + `OnceCell` 懒池。生产 `https://cats-api-lemon.vercel.app`
  （`lidian727/cats-api`，iad1）。
- **前端接线**: `VITE_API_BASE=https://cats-api-lemon.vercel.app/api` 重构建部署；
  浏览器 admin 登录 → 真数据。注意 `npm run build` 会清空 `dist/.vercel`，
  每次重构建后须重新 `vercel link --yes --project cats-client` 再 deploy。
- **端到端实测通过**: login 200 / refresh 轮换 200 + 旧 refresh 401
  `token_revoked` / me / logout / 项目 CRUD（DELETE 软删 archived）/ 任务
  CRUD（含 outbox 同事务写入）/ OPTIONS 204 + ACAO `*` / 分页与枚举边界。
- **坑**: JWT 的 `iss`/`aud` 不得序列化为 `null`（envoy jwt_authn 拒非字符串
  claim）→ Claims 用 `skip_serializing_if`。
- **仍留常驻**: translation-core gRPC(50051)、worker、Kafka+Debezium CDC 的
  serverless 归属未定（长任务需常驻消费者；Neon `wal_level=logical`/复制槽
  支持待验证）。§4.3「后端不上 Vercel」自此由本节取代：读写 API 已 serverless
  上 Vercel，常驻服务仍走 k3s 路径。

## 6. 本地 compose 栈排障记录（2026-12-21）

公网隧道登录 500 的三层根因与修复（全部已实证）：

1. **PG 卷口令与 compose 声明不一致**: pg_hba loopback=trust 掩盖了不匹配
   （socket psql「能连」是假象）。`ALTER USER postgres PASSWORD` 对齐 compose
   声明值（**未删卷、未重建 PG**）；验证走 TCP + `deploy_default` 网络。
2. **脱敏占位符入仓**: `0225820` 误将 auth-service `DATABASE_URL` 的口令写成
   字面 `***`（工具脱敏所致），重建容器后 SCRAM 必败。`288d19c` 还原。
   教训：改含口令行用拼接字符串写盘并 grep 验证无 `***`。
3. **worker 状态字面量违约**: `in_progress`/`qa_blocked` 不在
   `tasks_status_check`（pending|running|completed|failed|cancelled）内，
   claim 一执行即失败。`62317b2` 对齐 running/failed（psql 事务内实证 +
   24 单测全过）。

重建配方：`docker compose -f deploy/docker-compose-mvp.yml -f <scratch
override> up -d --no-deps auth-service`（JWT_SECRET 从运行中 envoy env 取，
仅内存）。宿主 8081 被 star-api-rest 占、8082 亦占 → auth 直连映射 8093
（override `ports: !override`，**不入仓**；栈内 envoy 走 docker 网络不受影响）。

envoy 身份头终案（规则 16 与可用性兼得）：路由级保留
`request_headers_to_remove: [x-cats-user-id, x-cats-roles]`，同层
`request_headers_to_add` 从验签后 dynamic metadata（`cats_payload`）重注入
`sub`/`roles_csv`（先 remove 后 add、空值不 add）。compose 与 k3s 两份配置同步。

终测：login 200 / projects·tasks 真数据 200 / 无 JWT+伪造 Sponsor 401 /
带 JWT 伪造 Admin·user-id 头被验签值覆盖（200）。
