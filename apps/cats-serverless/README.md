# cats-serverless

CATs MVP API 的 serverless 形态：**Vercel Functions（官方 Rust runtime 2.x）+ Neon Postgres**。

契约与本地栈 `crates/{auth,project,task}-service` 对齐（登录/refresh 轮换/logout/me、
project CRUD+分页、task dispatch+list+outbox）。差异（有意，MVP 范围）：

- 无 envoy：JWT 验签 + CORS 在函数内完成
- 审计写入不在 serverless MVP（本地栈保留完整审计）
- task 创建同事务写 `outbox_event`；worker/Kafka 消费属后续阶段
- SSE `/events`、状态 PATCH、gRPC 编排不在本期

## 路由（api/ 文件路径 = URL）

| 方法 | 路径 | 文件 |
|------|------|------|
| GET | /api/healthz | api/healthz.rs |
| POST | /api/v1/auth/login | api/v1/auth/login.rs |
| POST | /api/v1/auth/refresh | api/v1/auth/refresh.rs |
| POST | /api/v1/auth/logout | api/v1/auth/logout.rs |
| GET | /api/v1/auth/me | api/v1/auth/me.rs |
| GET/POST | /api/v1/projects | api/v1/projects.rs |
| GET/PATCH/DELETE | /api/v1/projects/{id} | api/v1/projects/[id].rs |
| GET/POST | /api/v1/tasks | api/v1/tasks.rs |
| GET | /api/v1/tasks/{id} | api/v1/tasks/[id].rs |

## 环境变量（Vercel 项目设置，不入仓）

| 变量 | 说明 |
|------|------|
| JWT_SECRET | HS256 签名密钥（与本地栈同一演示密钥） |
| AUTH_DATABASE_URL | Neon auth_db **pooled** 连接串 |
| PROJECT_DATABASE_URL | Neon project_db pooled 连接串 |
| TASK_DATABASE_URL | Neon task_db pooled 连接串 |
| JWT_EXPIRY_SECS / JWT_REFRESH_EXPIRY_SECS | 可选，默认 900 / 604800 |
| JWT_ISSUER / JWT_AUDIENCE | 可选，设置后验签强制校验 |

## 本地验证

```powershell
cargo check          # 本目录（独立 workspace，不牵动主仓）
```

## 部署

```powershell
vercel link --yes --project cats-api
vercel env add JWT_SECRET production        # 交互输入，勿入仓
vercel env add AUTH_DATABASE_URL production
vercel env add PROJECT_DATABASE_URL production
vercel env add TASK_DATABASE_URL production
vercel deploy --prod --yes
```

前端 `VITE_API_BASE=https://<cats-api 域名>/api` 重新 build + deploy 即接上真后端。

## 已验证部署（2026-12-21）

- API 生产地址：`https://cats-api-lemon.vercel.app`（Vercel 项目 `lidian727/cats-api`，iad1）
- 前端生产地址：`https://cats-client.vercel.app`（`VITE_API_BASE=https://cats-api-lemon.vercel.app/api`）
- Neon 项目 `cats`（still-dew-07425690，aws-us-east-2，PG18）：auth_db / project_db / task_db
- 冒烟全过：healthz 200；login 200（argon2 over Neon）；refresh 轮换 200 + 旧 refresh 复用 401
  token_revoked；me 200；projects/tasks 列表 200；POST project 201；POST task 201（含 outbox）；
  PATCH 200；DELETE 软删除 200（status=archived）；OPTIONS 预检 204 + ACAO *
- 浏览器端到端：线上前端登录 → 项目列表/任务列表显示 API 创建的真实数据
- 契约修正记录：project 实体含 `status`（active/archived/completed），无 description/glossary/tm；
  列表参数 `page`/`page_size`（默认 1/20，page_size 1..=100），响应 `{total,page,page_size,items}`；
  DELETE 为软删除返 200+body；task limit 归一化 ≤0→50、>200→200；input_payload null→{}