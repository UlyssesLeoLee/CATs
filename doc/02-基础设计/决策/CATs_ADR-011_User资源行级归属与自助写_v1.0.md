# CATs ADR-011：User 资源行级归属与自助写（D-1 落地）

> **文档编号**：CATs-ADR-011
> **版本**：v1.0
> **日期**：2026-12-19
> **状态**：✅ 已接受（Sprint 3 §5.1 D-1 拍板 A 案，2026-10-25 Mavis 代签；Sprint 4 T-14 实施）
> **决策者**：架构师 Lead + Sponsor（Ulysses 知情，per DEC-008 代签；真人到位后追溯签字）
> **关联**：`CATs_WBS_Sprint3_跟踪_v1.0.md` §5.1 D-1、`CATs_WBS_Sprint4_跟踪_v1.0.md` T-14、BACKEND_STATUS §4.1u、`crates/cats-rbac/src/lib.rs`、`crates/user-service/src/{rbac,handlers}.rs`

---

## 1. 背景（Context）

权限矩阵 v0.4 §4.1u 记录了两条同根因的待拍板项：

- **4-bis（越权读）**：`Role::User` 对 `Resource::User × Read` 有权限，但矩阵是角色级、无行级语义 —— 任何已登录用户可读**任意**用户档案。
- **5（自助写阻断）**：`Role::User` 对 `Resource::User` 没有 `Create` / `Update` —— 普通用户不能自助注册、不能改自己的档案。对商业化产品这不是本意。

user-service 的 `rbac.rs` 已做资源 × 操作级鉴权（2026-10-07），但行级归属明示「不在本轮自行发明，记入 §4.1u 待拍板」，并以单测钉住旧行为。

## 2. 决策（Decision）

**D-1 拍板 A 案：收紧读 + 放开自助写**（Sprint 3 §5.1，2026-10-25）。Sprint 4 T-14 实施如下：

### 2.1 矩阵变更（cats-rbac `default_permissions`）

| 角色 | 资源 | 操作 | 变更 |
|------|------|------|------|
| User | User | Create | **新增**（自助注册） |
| User | User | Update | **新增**（自助改档案；行级归属另强制） |
| User | User | Read | 保留（矩阵层）；**行级归属在服务层强制** |
| User | User | Delete | 不变（仍禁止） |
| 其他角色 | — | — | 不变 |

### 2.2 行级归属闸门（cats-rbac `check_user_row_access`）

```rust
pub fn check_user_row_access(roles: &[Role], actor_id: Uuid, target_id: Uuid) -> Result<(), RbacError>
```

- **特权角色**（Sponsor / ArchitectLead / DatabaseLead / QualityLead —— 矩阵中对 User 有 Read 的非普通 User 角色）直接放行；
- **普通 User** 仅当 `actor_id == target_id` 放行，否则 `RbacError::Forbidden`（403）。
- **复用既有 Forbidden 变体**（`required_role=Sponsor` 表示「读他人档案需特权角色」），不新增错误变体 → 错误码契约与 `http_status` 映射零涟漪。

### 2.3 服务层接线（user-service handlers）

`GET /v1/users/{id}` 与 `PUT /v1/users/{id}`：角色检查（`rbac::enforce`）通过 → 解析目标 UUID → 调 `check_user_row_access`。拒绝时返回 403 `operation_not_permitted`（message 注明 row ownership）。`POST /v1/users` 走矩阵 Create，无行级约束（注册即创建自己的档案）。

## 3. 理由（Rationale）

1. **角色级矩阵 + 行级闸门分层**：矩阵回答「这类操作该角色有没有」，行级回答「这一行是不是你的」。把行级语义塞进角色矩阵会导致角色爆炸（每个用户一个角色）；分层是标准 RBAC+ABAC 混合实践。
2. **复用 Forbidden 变体**：新增错误变体会波及全仓 `RbacError` 匹配点与错误码表；复用现有变体保持契约稳定（错误码表 v1.1 三方对齐刚收口，T-25）。
3. **特权角色白名单与矩阵一致**：白名单恰是矩阵中对 User 有 Read 的非 User 角色，不引入矩阵外的隐式权限。
4. **自助注册放开 Create 而非匿名注册**：注册仍需 envoy 验签后的身份头（`X-Cats-User-Id`/`X-Cats-Roles`），与全仓凭据契约一致；匿名注册属认证层设计（ADR-005/008），不在本 ADR 范围。

## 4. 后果（Consequences）

- **正面**：越权读关闭（普通 User 读他人档案 403）；自助注册/改档案可用；旧单测 `plain_user_cannot_create_users` / `plain_user_can_read_user_resource` 按新行为改写，e2e（Sponsor 路径）不受影响。
- **负面/成本**：user-service 每个读/改请求多一次 UUID 比较（O(1)，可忽略）；其他管理 User 资源的服务（如 BFF 聚合）若未来直读他人档案，需同样接线行级闸门或走特权角色。
- **测试**：cats-rbac 新增 6 单测（自助 Create/Update 放行、Delete 仍禁、行级 own/other/privileged/guest）；user-service 新增 `row_ownership_gate_own_vs_other` + 改写 2 条旧钉住用例。验收：`cargo test -p cats-rbac` 绿。
- **文档**：权限矩阵 v1.0（infra 层 super-admin/domain-lead 体系）与本 ADR 的 cats-rbac Role 体系是不同层，无需改动；BACKEND_STATUS §4.1u 待拍板项关闭。

## 5. 合规性

- 守门 #6「业务 logic 改 0」豁免依据：D-1 已拍板（Sprint 3 §5.1），T-14 是拍板后的授权实施车道。
- 错误码契约：未新增/修改错误码（复用 `operation_not_permitted` / Forbidden→403），错误码表 v1.1 三方对齐不受影响。

---

**文档结束（v1.0，2026-12-19）**
