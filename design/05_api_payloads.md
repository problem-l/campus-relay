# 05 API 字段级契约与实现口径附录（Block 1A 落地版）

> **定位**：本文件是 [03_api_and_auth.md](03_api_and_auth.md) 的字段级补充，用于统一后端、前端与测试对请求/响应 JSON 的理解；不改变 01/02 中已冻结的业务规则。凡 03 与本文冲突处，以本文为准并已在 03 中同步修订。

---

## 一、通用约定

1. 除静态资源外，所有接口返回统一信封：
   - 成功：`{"ok": true, "data": ...}`
   - 失败：`{"ok": false, "error": {"code": "ERROR_CODE", "message": "中文提示"}}`
2. 请求/响应均为 UTF-8 JSON；时间戳统一为本地时间字符串 `YYYY-MM-DD HH:MM:SS`；金额为 JSON number，保留两位小数。
3. 鉴权头：`X-Session-Token: <token>`（登录/注册/演示切换接口在 `data.token` 中返回）。
4. **公开接口（无需 Token）**：`POST /api/auth/register`、`POST /api/auth/login`、`GET /api/auth/demo-accounts`、`POST /api/auth/demo-switch`、`GET /api/locations`、`GET /api/pricing/rules`、`POST /api/demo/reset`、`POST /api/demo/orders/{id}/simulate-timeout`。
5. 其余接口均需 Token；`X-Session-Token` 无效或缺失返回 `401 UNAUTHORIZED`。
6. `POST /api/demo/reset` 会清空服务端全部会话；重置后客户端必须重新登录。
7. 权限口径：`GET /api/orders/lobby` 与骑手履约操作**仅对 `runner_status == 'APPROVED'` 的普通用户开放**，普通发单用户返回 `403`（与 03 的 RBAC 表一致），管理员同样返回 `403`。

### 1.1 常用错误码

| HTTP | code | 触发场景 |
|---:|---|---|
| 400 | `INVALID_PARAMS` | 参数缺失/类型非法/取值越界 |
| 400 | `INSUFFICIENT_BALANCE` | 下单余额不足 |
| 400 | `INVALID_VERIFY_CODE` | 核验码错误 |
| 400 | `EVIDENCE_TOO_SHORT` | 低信用发单人纠纷举证不足 20 字 |
| 401 | `UNAUTHORIZED` | 未登录/会话失效/账号或密码错误 |
| 403 | `FORBIDDEN` | 角色或资源级越权（如抢自单、非管理员审核、非本人操作） |
| 403 | `RUNNER_NOT_APPROVED` | 未通过骑手认证却访问骑手接口/抢单 |
| 403 | `LOW_CREDIT_FORBIDDEN` | 信用分 `< 60` 骑手抢单 |
| 403 | `DEMO_ONLY_SWITCH` | 尝试免密切换非演示账号 |
| 404 | `NOT_FOUND` | 订单/纠纷/点位/申请不存在 |
| 409 | `DUPLICATE_STUDENT_NO` | 注册学号已存在 |
| 409 | `ORDER_ALREADY_TAKEN` | 抢单时订单已被他人抢走或版本冲突 |
| 409 | `INVALID_STATE_TRANSITION` | 非法状态机跃迁/重复仲裁/重复审核等 |
| 409 | `RUNNER_ORDER_LIMIT` | 超过当前信用档位在途上限 |
| 409 | `DUPLICATE_REVIEW` | 重复评价 |
| 409 | `DISPUTE_EXISTS` | 同一订单重复发起纠纷 |
| 409 | `DISPUTE_ALREADY_RESOLVED` | 重复裁决 |
| 409 | `DELAY_LIMIT_REACHED` | 同一订单第二次申请延时 |
| 409 | `INSUFFICIENT_INSURANCE_POOL` | 保障金池不足以支付追赔偿付 |

---

## 二、实体 JSON 结构

### 2.1 `User`
与 `app/auth.py::serialize_user` 保持一致：
```json
{
  "id": 2, "student_no": "stu_zhang", "name": "张同学",
  "role": "user", "runner_status": "NONE",
  "credit_score": 88, "credit_tier": "正常骑手", "max_active_orders": 2,
  "is_high_credit": false, "balance": 120.0,
  "preferred_pickup_id": null, "preferred_drop_id": null,
  "is_demo": true, "active_runner_orders": 0, "active_creator_orders": 3,
  "created_at": "2026-12-14 11:30:00"
}
```
`credit_tier / max_active_orders / is_high_credit` 由 `credit_score` 按四档规则计算；管理员/发单用户也返回该字段用于统一展示，不代表其接单权限。

### 2.2 `Location`
```json
{"id": 1, "name": "东区菜鸟驿站", "category": "station", "zone": "EAST", "x_coord": 78.0, "y_coord": 30.0}
```

### 2.3 `PricingRules`
```json
{
  "id": 1, "base_fee": 2.0, "cross_zone_fee": 1.0,
  "size_fees": {"SMALL": 0.0, "MEDIUM": 1.0, "LARGE": 2.5, "HEAVY": 4.0},
  "peak_fee": 1.0, "platform_rate": 0.05, "high_credit_platform_rate": 0.02,
  "insurance_rate": 0.02, "updated_at": "2026-12-15 10:30:00"
}
```

### 2.4 `Quote`
```json
{
  "pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "MEDIUM",
  "is_peak": false, "urgent_tip": 1.0,
  "pickup_zone": "EAST", "drop_zone": "EAST",
  "base_fee": 2.0, "cross_zone_fee": 0.0, "size_fee": 1.0,
  "peak_fee": 0.0, "urgent_tip": 1.0, "total_fee": 4.0,
  "breakdown": [
    {"key": "base_fee", "label": "起步价", "amount": 2.0},
    {"key": "cross_zone_fee", "label": "跨区距离费", "amount": 0.0},
    {"key": "size_fee", "label": "规格阶梯费", "amount": 1.0},
    {"key": "peak_fee", "label": "高峰/天气溢价", "amount": 0.0},
    {"key": "urgent_tip", "label": "加急赏金", "amount": 1.0}
  ],
  "pricing_snapshot": {
    "base_fee": 2.0, "cross_zone_fee": 0.0, "size_fee": 1.0,
    "peak_fee": 0.0, "urgent_tip": 1.0, "total_fee": 4.0,
    "platform_rate": 0.05, "high_credit_platform_rate": 0.02, "insurance_rate": 0.02
  }
}
```
`pricing_snapshot` 即落库 `orders.pricing_snapshot_json` 的内容；费率取请求执行时 `pricing_rules` 的当前值。

### 2.5 `OrderSummary`（列表项）
```json
{
  "id": 1, "order_no": "CR202612150001",
  "creator_id": 2, "creator_name": "张同学",
  "runner_id": null, "runner_name": null,
  "pickup_loc_id": 1, "pickup_loc_name": "东区菜鸟驿站", "pickup_zone": "EAST",
  "drop_loc_id": 5, "drop_loc_name": "梅园 3 栋", "drop_zone": "EAST",
  "package_size": "MEDIUM", "is_peak": false, "urgent_tip": 1.0,
  "pickup_code_masked": "3-****-89",
  "total_fee": 4.0, "platform_fee": 0.0, "insurance_fee": 0.0, "runner_income": 0.0,
  "status": "PENDING", "version": 1, "delay_count": 0,
  "pickup_proof": "", "deadline_at": "2026-12-15 12:30:00",
  "created_at": "2026-12-15 11:40:00",
  "accepted_at": null, "picked_up_at": null, "delivered_at": null, "completed_at": null,
  "is_timeout": false
}
```
- **列表项永不包含 `pickup_code` / `verify_code` / `pricing_snapshot_json` / `note`**。
- `is_timeout = (now > deadline_at) AND status IN ('ACCEPTED','PICKED_UP','DELIVERED')`（仅作为实时计算字段，不改写 `status`）。
- `GET /api/orders/lobby` 仅对认证骑手额外附加：
  - `match_score`：`0～100` 整数；
  - `match_reasons`：按“取件、楼栋、片区、时窗”顺序输出命中标签，如 `["同驿站顺路(+40)","同楼栋直达(+30)"]`。
- 列表排序：`/api/orders/mine` 与 `/api/orders/runner` 按 `created_at DESC, id DESC`；`/api/orders/lobby` 按 `match_score DESC, total_fee DESC, created_at ASC`。

### 2.6 `OrderDetail`（`GET /api/orders/{id}` 与订单动作返回）
`OrderDetail = OrderSummary` + 以下字段：
```json
{
  "note": "纸箱中等大小",
  "pickup_code": "3-102-89",
  "verify_code": "2468",
  "pricing_snapshot": {"...": "与 2.4 的 pricing_snapshot 相同"},
  "creator": {"id": 2, "student_no": "stu_zhang", "name": "张同学"},
  "runner": {"id": 6, "student_no": "run_top", "name": "陈学长"},
  "order_logs": [
    {"id": 1, "order_id": 1, "operator_id": 2, "operator_name": "张同学",
     "action": "create", "from_status": "", "to_status": "PENDING",
     "remark": "发单并冻结托管费用", "created_at": "2026-12-15 11:40:00"}
  ],
  "dispute": null,
  "review": null
}
```
- `order_logs` 按 `id ASC` 返回。
- `pickup_code` 服务端可见性：仅当前用户是 `creator_id`、`runner_id` 或 `role == 'admin'`，**且** 订单状态属于 `ACCEPTED / PICKED_UP / DELIVERED / DISPUTED`，否则为 `null`（终态一律 `null`）。
- `verify_code`：仅当前用户是 `creator_id` 时返回明文，其余一律 `null`。
- `dispute` 为 `Dispute` 或 `null`；`review` 为 `Review` 或 `null`。
- `runner` 在未接单时为 `null`。

### 2.7 `Dispute`
```json
{
  "id": 1, "order_id": 8, "order_no": "CR202612150008", "order_status": "DISPUTED",
  "claimant_id": 3, "claimant_name": "李同学", "claimant_credit_score": 85,
  "low_credit_claimant": false,
  "runner_id": 7, "runner_name": "赵同学",
  "reason_type": "DAMAGED", "evidence_text": "……",
  "runner_reply": "……", "decision": "", "payout_amount": 0.0,
  "status": "OPEN", "resolved_by": null, "resolved_by_name": null,
  "total_fee": 4.0, "created_at": "2026-12-15 11:12:00", "resolved_at": null
}
```
- `low_credit_claimant = (claimant_credit_score < 60)`。
- 列表按 `created_at DESC, id DESC`，普通用户/骑手仅返回其作为发单人（`claimant_id`）或该单中标骑手（`order.runner_id`）的工单；管理员返回全量。
- `GET /api/disputes` 返回 `Dispute[]`。

### 2.8 `Review`
```json
{"id": 1, "order_id": 7, "reviewer_id": 2, "target_user_id": 6,
 "rating": 5, "comment": "取件很及时，包装完好！", "credit_delta": 1,
 "created_at": "2026-12-15 11:20:00"}
```

### 2.9 `RunnerApplication`
```json
{
  "id": 5, "user_id": 3, "student_no": "stu_li", "user_name": "李同学",
  "real_name": "李明哲", "id_card_masked": "3201********1024",
  "apply_note": "每日中午12点往返南苑驿站与竹园宿舍区", "status": "PENDING",
  "reject_reason": "", "reviewed_by": null, "reviewed_by_name": null,
  "created_at": "2026-12-15 11:10:00", "reviewed_at": null,
  "credit_score": 85, "runner_status": "PENDING"
}
```
- `runner_status` 取 `users.runner_status` 的最新值；列表/提交接口也应返回该字段。

### 2.10 `CreditLog`
```json
{"id": 1, "user_id": 6, "order_id": 12, "order_no": "CR202612140001",
 "delta": 1, "score_after": 96, "reason": "按时送达核验结算",
 "created_at": "2026-12-14 12:10:00"}
```

### 2.11 `FundTransaction`
```json
{
  "id": 1, "order_id": 1, "order_no": "CR202612150001",
  "user_id": 2, "user_name": "张同学",
  "account_scope": "escrow", "tx_type": "ESCROW_FREEZE",
  "amount": 4.0, "balance_after": 4.0,
  "remark": "订单托管冻结 ¥4.00", "created_at": "2026-12-15 11:40:00"
}
```
`order_no/user_name` 为关联查询字段，无关联时为 `null`。

---

## 三、认证与演示控制

| 方法 | 路径 | 权限 | 请求体与响应 `data` |
|---|---|---|---|
| POST | `/api/auth/register` | 公开 | 入参 `{student_no, name, password}`（密码至少 4 位）→ 201 `{token, user: User}`；学号重复 `409 DUPLICATE_STUDENT_NO` |
| POST | `/api/auth/login` | 公开 | 入参 `{student_no, password}` → 200 `{token, user: User}`；错误 `401 UNAUTHORIZED` |
| POST | `/api/auth/logout` | 已登录 | 无请求体 → 200 `{}`（销毁当前 Token） |
| GET | `/api/auth/me` | 已登录 | → 200 `User` |
| GET | `/api/auth/demo-accounts` | 公开 | → 200 `User[]`（8 个演示账号，不含 password_hash） |
| POST | `/api/auth/demo-switch` | 公开 | 入参 `{student_no}`（仅 `is_demo=1`）→ 200 `{token, user: User}`；非演示账号 `403 DEMO_ONLY_SWITCH`；不存在 `404 NOT_FOUND` |
| POST | `/api/demo/reset` | 公开 | 无请求体 → 200 `{reset: true, message: "演示数据已重置", counts: {users: 8, campus_locations: 10, orders: 16, runner_applications: 5, fund_transactions: 39, credit_logs: 21, reviews: 7, disputes: 1, order_logs: 55, pricing_rules: 1}}`；同时清空全部会话 |

---

## 四、M1 实名认证、审核与信用分

| 方法 | 路径 | 权限 | 请求体与响应 `data` |
|---|---|---|---|
| POST | `/api/runner/applications` | 已登录普通用户 | 入参 `{real_name, id_card_masked, apply_note?}` → 201 `RunnerApplication`；管理员 `403 FORBIDDEN`；已 `APPROVED`/`PENDING` 重复提交 `409 INVALID_STATE_TRANSITION` |
| GET | `/api/runner/applications/mine` | 已登录 | → 200 `RunnerApplication[]`（本人，`id DESC`） |
| GET | `/api/admin/runner-applications` | 管理员 | 可选查询参数 `?status=PENDING` → 200 `RunnerApplication[]`（`PENDING` 优先，其后 `id DESC`） |
| POST | `/api/admin/runner-applications/{id}/review` | 管理员 | 入参 `{decision: "APPROVED"|"REJECTED", reject_reason?}` → 200 `RunnerApplication`；重复审核 `409 INVALID_STATE_TRANSITION` |
| GET | `/api/users/me/credit-logs` | 已登录 | → 200 `{credit_score, tier_info: {tier, max_active_orders, is_high_credit}, logs: CreditLog[]}`，`logs` 按 `id DESC` |
| PUT | `/api/users/me/preferences` | 已登录 | 入参可部分提供 `{preferred_pickup_id?, preferred_drop_id?}`；**未出现的字段保持原值**，显式传 `null` 清空；点位不存在 `404 NOT_FOUND` → 200 `User` |

---

## 五、M2 计价、下单与托管

| 方法 | 路径 | 权限 | 请求体与响应 `data` |
|---|---|---|---|
| GET | `/api/locations` | 公开 | → 200 `Location[]`（按 `id ASC`） |
| GET | `/api/pricing/rules` | 公开 | → 200 `PricingRules` |
| PUT | `/api/pricing/rules` | 管理员 | 入参可部分提供 `{base_fee?, cross_zone_fee?, size_fees?{SMALL?,MEDIUM?,LARGE?,HEAVY?}, peak_fee?, platform_rate?, high_credit_platform_rate?, insurance_rate?}`；金额/费率必须 `>= 0`，三项费率 `<= 1`；只更新出现的字段并把 `updated_at` 置为当前时间 → 200 `PricingRules`；仅影响之后创建的新订单 |
| POST | `/api/pricing/quote` | 已登录 | 入参 `{pickup_loc_id, drop_loc_id, package_size, is_peak?, urgent_tip?}` → 200 `Quote`；两个点位必须存在且不同；`urgent_tip >= 0` |
| POST | `/api/orders` | 已登录普通用户/认证骑手（管理员 `403`） | 入参见下 → 201 `OrderDetail` |
| GET | `/api/orders/mine` | 已登录 | → 200 `OrderSummary[]`（当前用户发布的订单） |

### 5.1 创建订单请求字段（冻结）

```json
{
  "pickup_loc_id": 1,
  "drop_loc_id": 5,
  "package_size": "MEDIUM",
  "is_peak": false,
  "urgent_tip": 1.0,
  "pickup_code": "3-102-89",
  "note": "纸箱中等大小",
  "deadline_at": "2026-12-15 12:30:00",
  "deadline_minutes": 60
}
```

- 必填：`pickup_loc_id`、`drop_loc_id`、`package_size`、`pickup_code`。
- `deadline_at` 与 `deadline_minutes` 二选一：优先使用 `deadline_at`（必须可解析且 `> now`）；否则用 `deadline_minutes`（整数，范围 `5～1440`，缺省 `60`）。
- `pickup_code` 非空（1～64 字符）；落库前生成 `pickup_code_masked = mask_pickup_code(pickup_code)`；`verify_code` 由后端用 `secrets` 随机生成 `1000～9999` 四位数字。
- `urgent_tip` 缺省 `0`，必须 `>= 0` 且最多两位小数。
- 后端必须**重新计算价格**，不信任客户端金额；创建与托管扣款、`pricing_snapshot_json` 冻结、`verify_code` 生成、`ESCROW_FREEZE` 流水、`order_logs(create)` **同一 `BEGIN IMMEDIATE` 事务**内完成。
- 校验：余额 `>= total_fee`（否则 `400 INSUFFICIENT_BALANCE`）；发单人信用 `< 60` 时，其未完结发单数（`PENDING/ACCEPTED/PICKED_UP/DELIVERED/DISPUTED`）必须 `< 1`，否则 `409 RUNNER_ORDER_LIMIT` 或专门 `409 CREATOR_ORDER_LIMIT`（本实现统一用 `409 RUNNER_ORDER_LIMIT` 前缀错误语义，`message` 说明为低信用发单限制）。
- `order_no = "CR" + YYYYMMDD + 4 位当日递增序号`，在写事务内取当日最大值 +1 生成，保证唯一。
- 订单初始 `status=PENDING`、`version=1`、`delay_count=0`。

### 5.2 取消订单

`POST /api/orders/{id}/cancel`：仅本单发单人在 `PENDING` 时允许。事务内更新 `status=CANCELLED`、`completed_at=now`、`pickup_code=""`、`version += 1`，退还 `total_fee` 至发单人余额，写 `fund_transactions(account_scope='user', tx_type='ESCROW_REFUND', amount=+total_fee, balance_after=退款后余额)` 与 `order_logs(cancel)`；返回 `OrderDetail`。非本人 `403 FORBIDDEN`，非 `PENDING` 返回 `409 INVALID_STATE_TRANSITION`。

---

## 六、M3 顺路大厅与履约状态机

| 方法 | 路径 | 权限 | 请求体与响应 `data` |
|---|---|---|---|
| GET | `/api/orders/lobby` | 认证骑手 | → 200 `OrderSummary[]`（仅 `PENDING`，额外带 `match_score`、`match_reasons`，按评分规则排序，绝不返回取件码/核验码） |
| GET | `/api/orders/runner` | 认证骑手 | → 200 `OrderSummary[]`（`runner_id=当前用户`，带 `is_timeout`） |
| GET | `/api/orders/{id}` | 已登录 | → 200 `OrderDetail`（按 2.6 脱敏） |
| POST | `/api/orders/{id}/grab` | 认证骑手 | 入参可空或 `{version?}` → 200 `OrderDetail` |
| POST | `/api/orders/{id}/abandon` | 本单中标骑手 | 无请求体 → 200 `OrderDetail` |
| POST | `/api/orders/{id}/pickup` | 本单中标骑手 | 入参 `{pickup_proof}`（非空）→ 200 `OrderDetail` |
| POST | `/api/orders/{id}/deliver` | 本单中标骑手 | 无请求体 → 200 `OrderDetail` |
| POST | `/api/orders/{id}/verify` | 本单发单人或本单中标骑手 | 入参 `{verify_code}` → 200 `OrderDetail` |
| POST | `/api/orders/{id}/review` | 本单发单人 | 入参 `{rating: 1..5, comment?}` → 201 `{order: OrderDetail, review: Review}` |

### 6.1 顺路评分（服务端唯一实现）

按 [01_domain_and_rules.md](01_domain_and_rules.md) 第四节实现，标签固定为：

| 维度 | 分值 | 标签文案 |
|---|---:|---|
| 取件驿站匹配 | +40 | `同驿站顺路(+40)` |
| 目的楼栋匹配 | +30 | `同楼栋直达(+30)` |
| 目的区域匹配 | +20 | `同片区顺带(+20)` |
| 配送时窗适配 | +10 | `时窗充裕适配(+10)` |

- 骑手在途单口径：`status IN ('ACCEPTED','PICKED_UP','DELIVERED')` 且 `runner_id=当前用户`。
- 时窗条件：`(deadline_at - now) >= 25 分钟` 且（无在途单 或 `abs(本单 deadline_at - 在途单最晚 deadline_at) <= 20 分钟`）；比较使用本地时间。
- 使用 `now()` 计算剩余时间；重置后 `run_top` 的四笔 PENDING 订单评分必须为 `100 / 60 / 30 / 10`（顺序对应 `created_at ASC` 的 4 笔订单）。

### 6.2 抢单并发与错误优先级

`grab` 事务使用 `BEGIN IMMEDIATE`，先校验骑手资格，再执行：

```sql
UPDATE orders
SET runner_id = ?, status = 'ACCEPTED', accepted_at = ?, version = version + 1
WHERE id = ? AND status = 'PENDING' AND version = ?
```

- 若请求带 `version`，则与订单当前版本比对；不带则在当前写事务内读取当前 `version` 后进行条件更新。
- `rowcount != 1` → 回滚并返回 `409 ORDER_ALREADY_TAKEN`。
- 校验顺序与错误码：不存在 `404` → 未认证 `403 RUNNER_NOT_APPROVED` → 抢自单 `403 FORBIDDEN` → 信用 `< 60` `403 LOW_CREDIT_FORBIDDEN` → 在途数达到上限 `409 RUNNER_ORDER_LIMIT` → 状态/版本冲突 `409 ORDER_ALREADY_TAKEN`。
- 成功时追加 `order_logs(grab)`，提交后返回 `OrderDetail`。

### 6.3 其余状态跃迁

- `abandon`：仅 `ACCEPTED` 且为中标骑手；置 `status=PENDING`、`runner_id=NULL`、`accepted_at=NULL`、`version += 1`；骑手信用 `-5`（写 `credit_logs`）；写 `order_logs(abandon)`。
- `pickup`：仅 `ACCEPTED` 且为中标骑手；`pickup_proof` 去空白后为空返回 `400 INVALID_PARAMS`；置 `status=PICKED_UP`、`picked_up_at=now`、`version += 1`、记录证明；写 `order_logs(pickup)`。
- `deliver`：仅 `PICKED_UP` 且为中标骑手；置 `status=DELIVERED`、`delivered_at=now`、`version += 1`；写 `order_logs(deliver)`。
- `verify`：仅 `DELIVERED`；核验码与订单 `verify_code` 不一致返回 `400 INVALID_VERIFY_CODE`；非 `DELIVERED`（含已结算重放）返回 `409 INVALID_STATE_TRANSITION`；仅发单人或中标骑手可调用。见 6.4。
- `review`：仅发单人、仅 `COMPLETED` 订单、每单一次（`reviews.order_id UNIQUE`）；`rating` 不是 1～5 整数返回 `400`；重复返回 `409 DUPLICATE_REVIEW`。写入 `reviews`，若 `rating >= 4` 则骑手 `+1` 并写 `credit_logs`（`reviews.credit_delta` 记 1，否则 0）。评价成功不改变订单资金。

### 6.4 核验结算公式（verify）

设 `snapshot` 为 `pricing_snapshot_json`，`T = snapshot.total_fee`，骑手为订单 `runner_id`：

1. 取结算时（信用变更前）骑手当前 `credit_score`，`>= 90` 取 `snapshot.high_credit_platform_rate`，否则取 `snapshot.platform_rate`，记为 `r`。
2. `platform_fee = round(T * r, 2)`；`insurance_fee = round(T * snapshot.insurance_rate, 2)`；`runner_income = round(T - platform_fee - insurance_fee, 2)`。
3. 事务内：校验并更新订单为 `COMPLETED`、`completed_at=now`、`pickup_code=""`、`version += 1`，落库三项费用；骑手余额 `+= runner_income`；平台池 `+= platform_fee`；保障金池 `+= insurance_fee`；写 3 条流水（`RUNNER_SETTLE`/`PLATFORM_FEE`/`INSURANCE_IN`），其 `balance_after` 分别为骑手余额、平台池累计、保障金池累计；写 `order_logs(verify)`。
4. 准时判定：`delivered_at <= deadline_at` 则骑手 `+1`，否则 `-8`（截断 `0～100`，写 `credit_logs`）。
5. `platform_fee/insurance_fee/runner_income` 最终写入 `orders` 对应字段。

### 6.5 取件码 / 核验码规则

- 列表接口永不返回 `pickup_code`、`verify_code`。
- `OrderDetail` 中 `pickup_code` 明文仅对订单发单人、中标骑手、管理员且状态在 `ACCEPTED/PICKED_UP/DELIVERED/DISPUTED` 时返回，其余 `null`。
- 终态（`COMPLETED/CANCELLED/RESOLVED_REFUND/RESOLVED_RELEASE`）在同一事务内把数据库 `pickup_code` 置为 `""`。
- `verify_code` 明文仅返回给发单人；中标骑手提交核验码时由前端输入，不通过接口下发明文。

---

## 七、M4 超时、延时与纠纷仲裁

| 方法 | 路径 | 权限 | 请求体与响应 `data` |
|---|---|---|---|
| POST | `/api/orders/{id}/delay` | 本单中标骑手 | 无请求体 → 200 `OrderDetail` |
| POST | `/api/demo/orders/{id}/simulate-timeout` | 公开（演示控制） | 无请求体 → 200 `{order_id, status, deadline_at, is_timeout: true}` |
| POST | `/api/disputes` | 本单发单人 | 入参 `{order_id, reason_type, evidence_text}` → 201 `Dispute` |
| GET | `/api/disputes` | 已登录 | → 200 `Dispute[]`（管理员全量；其余仅本人相关） |
| POST | `/api/disputes/{id}/reply` | 本单中标骑手 | 入参 `{runner_reply}`（非空）→ 200 `Dispute` |
| POST | `/api/admin/disputes/{id}/resolve` | 管理员 | 入参见 7.2 → 200 `{dispute, order, settlement, credit_changes}` |

### 7.1 延时、模拟超时、发起纠纷

- `delay`：仅本单中标骑手、`status IN ('ACCEPTED','PICKED_UP')` 且 `delay_count == 0`；`deadline_at += 20min`、`delay_count = 1`、`version += 1`；写 `order_logs(delay)`（`from_status=to_status=当前状态`）。第二次返回 `409 DELAY_LIMIT_REACHED`；其它非法状态 `409 INVALID_STATE_TRANSITION`。
- `simulate-timeout`：订单必须属于 `ACCEPTED/PICKED_UP/DELIVERED`；将 `deadline_at` 置为 `now - 10min`、`version += 1`、写 `order_logs(simulate_timeout)`；无需 Token。
- `open dispute`：仅本单发单人；订单状态须为 `ACCEPTED/PICKED_UP/DELIVERED` 且尚无纠纷记录；否则 `409 INVALID_STATE_TRANSITION` / `409 DISPUTE_EXISTS`。`reason_type` 必须属于 `LOST/DAMAGED/WRONG_ITEM/SEVERE_TIMEOUT`；`evidence_text` 去空白后不能为空；若发单人当前信用 `< 60`，`evidence_text` 长度必须 `>= 20` 字符，否则 `400 EVIDENCE_TOO_SHORT`。事务内创建 `disputes(status='OPEN')`、订单置 `DISPUTED`、`version += 1`、写 `order_logs(open_dispute)`。
- `reply`：仅该单中标骑手且纠纷仍 `OPEN`；`runner_reply` 非空；写 `disputes.runner_reply`；已结案返回 `409 INVALID_STATE_TRANSITION`。

### 7.2 仲裁裁决公式（管理员单事务原子）

请求体：
```json
{"decision": "FULL_REFUND|PARTIAL_PAYOUT|REJECT_CLAIM", "payout_amount": 4.0, "penalize_claimant": false}
```

- **前置校验**：纠纷 `status == 'OPEN'` 且订单 `status == 'DISPUTED'`，否则 `409 DISPUTE_ALREADY_RESOLVED` / `INVALID_STATE_TRANSITION`。`decision` 非法 → `400 INVALID_PARAMS`。`payout_amount` 是**发单人最终获赔总额 `P`（含保障金追加赔付）**。
- **`FULL_REFUND`**：`P` 缺省等于 `T`，要求 `P >= T`；否则 `400 INVALID_PARAMS`。发单人获赔 `P = T + extra`（`extra = P - T`），其中 `T` 来自托管返还，`extra` 从保障金池支出（写 `INSURANCE_PAYOUT`，`account_scope='insurance'`、`amount=-extra`、`balance_after=扣减后保障金池余额`）；若 `extra > 当前保障金池余额` 返回 `409 INSUFFICIENT_INSURANCE_POOL`。骑手/平台均不获款；平台费、保障金费、骑手收益均置 0。骑手信用 `-20`（主要责任），订单置 `RESOLVED_REFUND`、`payout_amount=P`，纠纷 `decision='FULL_REFUND'`。
- **`PARTIAL_PAYOUT`**：`P` 必填且必须满足 `0 < P < T`（否则 `400 INVALID_PARAMS`）。托管中 `P` 退发单人，剩余 `R = T - P` 按核验结算相同口径分账：`platform_fee = round(R * r, 2)`、`insurance_fee = round(R * insurance_rate, 2)`、`runner_income = round(R - platform_fee - insurance_fee, 2)`，其中 `r` 取结算时（信用变更前）骑手档位对应费率。写 `ESCROW_REFUND`（user, +P）、`RUNNER_SETTLE`、`PLATFORM_FEE`、`INSURANCE_IN`；骑手信用 `-10`（部分责任），订单置 `RESOLVED_REFUND`、`payout_amount=P`，纠纷 `decision='PARTIAL_PAYOUT'`。
- **`REJECT_CLAIM`**：`payout_amount` 必须为 0 或缺省；`penalize_claimant` 仅在此决策下允许为 `true`。按 `T` 全额正常结算（同 6.4 第 1～2 步公式），发单人不获退款；写 `RUNNER_SETTLE`、`PLATFORM_FEE`、`INSURANCE_IN`；若 `penalize_claimant=true` 发单人信用 `-10`（写 `credit_logs`，截断 0～100）。订单置 `RESOLVED_RELEASE`、`payout_amount=0`，纠纷 `decision='REJECT_CLAIM'`。若 `penalize_claimant` 在非 `REJECT_CLAIM` 决策下为 true → `400 INVALID_PARAMS`。
- 所有决策共同要求：`disputes.status='RESOLVED'`、`resolved_by=admin_id`、`resolved_at=now`；订单 `version += 1`、`completed_at=now`、`pickup_code=""`；写相应 `order_logs`（`resolve_refund` / `resolve_release`）。
- 响应 `data`：
```json
{
  "dispute": {"...": "Dispute"},
  "order": {"...": "OrderDetail（管理员视角）"},
  "settlement": {
    "decision": "FULL_REFUND", "payout_amount": 4.0, "extra_from_insurance": 0.0,
    "platform_fee": 0.0, "insurance_fee": 0.0, "runner_income": 0.0
  },
  "credit_changes": [
    {"user_id": 7, "user_name": "赵同学", "delta": -20, "score_after": 52, "reason": "仲裁裁定骑手主要责任"}
  ]
}
```
- 信用变更原因文案固定：`仲裁裁定骑手主要责任`、`仲裁裁定双方部分责任`、`仲裁裁定发单人恶意客诉`（供前端/测试比对）。

---

## 八、M5 看板聚合口径

`GET /api/dashboard/overview`（已登录任意角色）返回：

```json
{
  "kpis": {
    "total_orders": 16, "completed_orders": 7, "on_time_rate": 85.7,
    "active_disputes": 1, "insurance_pool_balance": 20.58,
    "platform_fee_total": 1.09, "active_orders": 8
  },
  "trends_24h": [
    {"hour": "11:00", "created_count": 1, "completed_count": 0}
  ],
  "route_matrix": {
    "pickups": [{"location_id": 1, "name": "东区菜鸟驿站", "zone": "EAST"}],
    "drops": [{"location_id": 5, "name": "梅园 3 栋", "zone": "EAST"}],
    "matrix": [[2, 0]],
    "top_routes": [
      {"pickup_loc_id": 1, "pickup_name": "东区菜鸟驿站",
       "drop_loc_id": 5, "drop_name": "梅园 3 栋", "order_count": 2, "total_fee": 8.0}
    ]
  },
  "rider_top": [
    {"user_id": 6, "name": "陈学长", "student_no": "run_top", "credit_score": 95,
     "completed_orders": 4, "total_income": 11.52, "on_time_rate": 100.0}
  ],
  "fund_transactions": [{"...": "FundTransaction"}],
  "viewer": {"is_admin": false, "user_id": 2}
}
```

**指标定义（必须与 SQL 底层聚合一致）：**
- `total_orders`：`COUNT(*) FROM orders`。
- `completed_orders`：`COUNT(*) FROM orders WHERE status='COMPLETED'`。
- `on_time_rate`：`completed_orders = 0` 时为 `0.0`；否则 `COUNT(status='COMPLETED' AND delivered_at IS NOT NULL AND delivered_at <= deadline_at) / completed_orders * 100`，保留 1 位小数。
- `active_disputes`：`COUNT(*) FROM disputes WHERE status='OPEN'`。
- `insurance_pool_balance`：`SUM(amount) FROM fund_transactions WHERE account_scope='insurance'`；`platform_fee_total`：`SUM(amount) WHERE account_scope='platform'`（均保留两位小数）。
- `active_orders`：`COUNT(*) FROM orders WHERE status IN ('PENDING','ACCEPTED','PICKED_UP','DELIVERED','DISPUTED')`。
- `trends_24h`：固定 24 项、从 `now-23h` 所在整点到当前整点（含）按小时升序；`hour` 为 `HH:00`；`created_count` 统计该小时 `created_at` 落在区间的订单数，`completed_count` 统计 `status='COMPLETED'` 且 `completed_at` 落在区间的订单数。
- `route_matrix.pickups`：所有 `category='station'` 点位（按 `id ASC`）；`drops`：所有 `category IN ('dorm','teaching')` 点位（按 `id ASC`）；`matrix[i][j]` 为对应路线全部订单数（含各状态）；`top_routes` 按 `order_count DESC, total_fee DESC, pickup_loc_id ASC, drop_loc_id ASC` 取前 10。
- `rider_top`：对所有 `runner_id` 非空的订单按骑手聚合；`completed_orders` 为 `status='COMPLETED'` 数；`total_income` 为 `SUM(runner_income)`（`status IN ('COMPLETED','RESOLVED_RELEASE')`）；`on_time_rate` 口径同全校（只取 `COMPLETED`）；按 `total_income DESC, credit_score DESC, user_id ASC` 取前 10；非管理员返回的 `student_no` 脱敏为前 4 位 + `****`。
- `fund_transactions`：管理员取全量最近 50 条；非管理员仅取 `user_id = 当前用户` 的最近 20 条。

---

## 九、Block 1A 数据基线自检（seed 重置后必须成立）

- 8 用户 / 10 点位 / 16 订单 / 5 骑手申请 / 39 资金流水 / 21 信用审计 / 7 评价 / 1 纠纷 / 55 订单日志 / 1 计价规则。
- 订单状态分布：`PENDING=4, ACCEPTED=1, PICKED_UP=1, DELIVERED=1, DISPUTED=1, COMPLETED=7, CANCELLED=1`。
- 每个用户 `credit_logs` 最新一条 `score_after == users.credit_score`（按 `id DESC`）；历史 7 条 `COMPLETED` 中 6 条准时、1 条超时；6 条历史好评均产生 `credit_logs +1`。
- 用户可用余额（`account_scope IN ('user','runner')`）、平台池、保障金池的 `fund_transactions.balance_after` 按时间顺序连续；托管域（`account_scope='escrow'`）按冻结交易枚举设计只记录 `ESCROW_FREEZE` 入账，不单独写解冻出账流水，其可核对余额以“未完结订单 `total_fee` 合计”为准（`27.50`），每笔冻结金额等于对应订单总额。保障金池 = `20.58`；平台抽成累计 = `1.09`；预置账号余额严格等于冻结文档值。
- 重置后 `run_top` 看到 4 笔 PENDING 订单的 `match_score` 依次为 `100 / 60 / 30 / 10`。
- 终态订单 `pickup_code == ''`。
