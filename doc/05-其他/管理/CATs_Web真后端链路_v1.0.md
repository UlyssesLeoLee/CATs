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
