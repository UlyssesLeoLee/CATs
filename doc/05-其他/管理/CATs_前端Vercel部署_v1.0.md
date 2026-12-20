# CATs 前端 Vercel 部署记录 v1.0

> 文档编号：CATs-OPS-001 ｜ 版本：v1.0 ｜ 日期：2026-12-20 ｜ 状态：已上线
> 关联：apps/cats-client（Svelte 5 + Vite 静态 SPA，hash 路由）

## 1. 部署边界

| 层 | 托管 | 说明 |
|---|---|---|
| 前端 cats-client | **Vercel**（静态站） | 本文档 |
| 后端 12 个 Rust 服务 + PostgreSQL + Kafka/Debezium | k3s（设计态，见部署设计书） | Vercel serverless 无法托管常驻进程/有状态中间件 |

## 2. 生产信息

- **生产 URL**：https://cats-client.vercel.app
- Vercel 项目：`cats-client`（scope：lidian727 / ulyssesleolee）
- 首次部署：2026-12-20，本地预构建 dist 直传（`vercel deploy --prod`），部署 ID `5U43EBBXzUNZVr7oDbHBvgwN8KHz`
- 验证：index.html 200（zh-CN 真实页面）；JS 563380 B / CSS 18262 B 均 200，与本地构建字节一致；无 SSO 墙

## 3. 重新部署步骤

```bash
cd apps/cats-client
npm ci            # npm ≥12 需 allowScripts（package.json 已含 esbuild@0.21.5 批准）
npm run build     # vite build → dist/（base "./"，hash 路由，无需 SPA rewrite）
cd dist
vercel link --yes --project cats-client   # 首次
vercel deploy --prod --yes
curl -s -o /dev/null -w "%{http_code}" https://cats-client.vercel.app   # 期望 200
```

## 4. 已知限制

- 前端当前为 MVP mock/本地态，未接真后端 API（后端未公网部署）；接真后端需配置 API base 并解决 CORS/公网入口。
- Tauri 桌面端（ADR-004）不受影响，Vercel 仅托管 Web 形态。
- 未接 Git 自动部署（CLI 直传）；如需 push-to-deploy，另加 vercel.json + Git 集成。

## 修订履历

| 版本 | 日期 | 修订 | 签署 |
|---|---|---|---|
| v1.0 | 2026-12-20 | 首版：Vercel 上线记录 + 重部署步骤 | 架构师 Lead / PMO Lead（Hermes 代签 per DEC-008） |
