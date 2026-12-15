# 03 认证边界、权限矩阵与 REST API 契约冻结规格（Block 0.5）

> **状态**：已冻结（后端路由、前端 API 调用与自动化测试的唯一接口契约）。
>
> **字段级补充**：请求/响应 JSON 字段、排序、结算公式与看板聚合口径以 `design/05_api_payloads.md` 为准（本文与 05 冲突处已按 05 同步修订）。

---

## 一、统一响应信封与错误码规范

### 1.1 JSON 响应格式
- **成功响应**：
  ```json
  { "ok": true, "data": { ... } }
  ```
- **失败响应**：
  ```json
  { "ok": false, "error": { "code": "ORDER_ALREADY_TAKEN", "message": "手慢了，该订单已被其他骑手抢走" } }
  ```

### 1.2 标准 HTTP 状态码映射
- `200 OK` / `201 Created`：请求成功或资源创建成功。
- `400 Bad Request`：参数缺失、类型非法、核验码错误、余额不足、举证字数不达标。
- `401 Unauthorized`：未携带有效 `X-Session-Token` 或会话已过期。
- `403 Forbidden`：角色越权、未认证骑手接单、信用分 `< 60` 禁止接单、禁止抢自己发布的订单、非相关方访问敏感操作。
- `404 Not Found`：订单/工单/点位不存在。
- `409 Conflict`：乐观锁抢单冲突（`ORDER_ALREADY_TAKEN`）、非法状态机跃迁（`INVALID_STATE_TRANSITION`）、重复提交评价/纠纷/仲裁或二次延时。

---

## 二、正常模式与演示模式双轨认证机制

1. **会话存储与密码安全**：
   - 密码使用标准库 `hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 100_000)` 存储，注册/登录均走真实密码校验。
   - 登录成功签发随机 32 字节安全令牌（`secrets.token_urlsafe(32)`），保存于服务端线程安全会话表，前端通过 `X-Session-Token` 请求头传递。
2. **演示模式（顶部一键切换）**：
   - 仅当目标账号满足 `users.is_demo == 1` 时，才允许通过 `POST /api/auth/demo-switch` 无密码切换（否则返回 `403 DEMO_ONLY_SWITCH`）。
   - 切换后同样签发真实 `X-Session-Token` 并覆盖当前会话，**绝不绕过任何后端 RBAC 或资源级权限校验**。
3. **敏感字段服务端脱敏规则**：
   - **取件码（`pickup_code`）**：
     - `GET /api/orders/lobby` 列表接口：**永远不返回 `pickup_code` 字段**，仅返回 `pickup_code_masked`。
     - `GET /api/orders/{id}` 详情接口：仅当订单处于 `{ACCEPTED, PICKED_UP, DELIVERED, DISPUTED}` **且** 当前用户为该单 `creator_id`、`runner_id` 或 `role == 'admin'` 时返回明文 `pickup_code`；其余场景一律返回 `null`（终态订单数据库中已置空为 `""`）。
   - **核验码（`verify_code`）**：
     - 仅向该单发单人 `creator_id`（以及演示查看提示时的本人卡片）返回明文；抢单大厅、非相关方及接单骑手详情中一律隐藏 `verify_code`。

---

## 三、RBAC 与资源级权限矩阵

| 接口分组 / 操作 | 未登录游客 | 普通发单用户 (`user`) | 认证骑手 (`runner_status=APPROVED`) | 平台管理员 (`admin`) |
|---|---|---|---|---|
| 注册 / 登录 / 演示账号列表与切换 | 允许 | 允许 | 允许 | 允许 |
| 查询点位与公开计价规则 | 允许 | 允许 | 允许 | 允许 |
| 申请成为校园骑手 | `401` | 允许 | 已有/驳回重申 | — |
| 审核骑手申请 / 调整计价规则 | `401` | `403` | `403` | 允许 |
| 计价试算与创建跑腿订单 | `401` | 允许（信用`<60`限1单） | 允许（同普通用户发单规则） | `403` / 可演示 |
| 取消未接单订单 | `401` | 仅限本人订单 | 仅限本人订单 | `403` |
| 浏览顺路大厅 / 抢单 / 弃单 / 取件 / 送达 / 延时 | `401` | `403`（未认证） | 允许（禁止抢自单、受信用档位限制） | `403` |
| 输入核验码完成签收 | `401` | 仅限本人订单 | 仅限本单中标骑手 | `403` |
| 评价订单（`reviews`） | `401` | 仅限本人已完结订单 | `403` | `403` |
| 发起纠纷 | `401` | 仅限本人未结算订单 | `403` | `403` |
| 纠纷骑手举证回复 | `401` | `403` | 仅限本单中标骑手 | `403` |
| 仲裁裁决 | `401` | `403` | `403` | 允许 |
| 查看 M5 热力与收益看板 | `401` | 允许（看脱敏宏观看板） | 允许（含个人收益） | 允许（含保障金池与全量流水） |

---

## 四、REST API 完整端点清单

### 4.1 认证与演示控制
| Method | Path | 权限 | 说明与关键参数/响应 |
|---|---|---|---|
| `POST` | `/api/auth/register` | 公开 | `student_no, name, password` → 201 创建用户（初始信用 85、模拟余额 100.0）并签发 Token |
| `POST` | `/api/auth/login` | 公开 | `student_no, password` → 200 返回 `token` 与 `user` |
| `POST` | `/api/auth/logout` | 已登录 | 销毁当前 Token |
| `GET` | `/api/auth/me` | 已登录 | 返回当前用户信息、信用档位与在途单数统计 |
| `GET` | `/api/auth/demo-accounts` | 公开 | 返回 8 个预置演示虚拟账号列表（脱敏，不含密码哈希） |
| `POST` | `/api/auth/demo-switch` | 公开 | `student_no`（仅限 `is_demo=1`）→ 签发新 Token 并返回切换后用户信息 |
| `POST` | `/api/demo/reset` | 公开（演示控制） | 一键重置 SQLite 10 张表至初始确定性演示剧本，并自动清理旧会话 |

### 4.2 M1：实名认证与双向信用分
| Method | Path | 权限 | 说明与关键参数/响应 |
|---|---|---|---|
| `POST` | `/api/runner/applications` | 已登录 | `real_name, id_card_masked, apply_note` → 提交骑手审核申请 |
| `GET` | `/api/runner/applications/mine` | 已登录 | 查看本人最近骑手申请状态 |
| `GET` | `/api/admin/runner-applications` | `admin` | 查询骑手申请列表（支持按 `status` 过滤） |
| `POST` | `/api/admin/runner-applications/{id}/review` | `admin` | `decision` (`APPROVED`/`REJECTED`), `reject_reason` → 联动更新 `users.runner_status` |
| `GET` | `/api/users/me/credit-logs` | 已登录 | 返回本人信用分变更审计列表与当前等级权益 |
| `PUT` | `/api/users/me/preferences` | 已登录 | `preferred_pickup_id, preferred_drop_id` → 更新顺路偏好点位 |

### 4.3 M2：需求发布与智能计价
| Method | Path | 权限 | 说明与关键参数/响应 |
|---|---|---|---|
| `GET` | `/api/locations` | 公开 | 返回 10 个校园驿站/楼栋/教学楼点位列表 |
| `GET` | `/api/pricing/rules` | 公开 | 返回当前计价与抽成规则 |
| `PUT` | `/api/pricing/rules` | `admin` | 更新基础价、跨区费、规格费、高峰费、抽成与保障金率（仅影响新订单） |
| `POST` | `/api/pricing/quote` | 已登录 | `pickup_loc_id, drop_loc_id, package_size, is_peak, urgent_tip` → 返回分项价格明细 |
| `POST` | `/api/orders` | 已登录（管理员 403） | 创建订单：后端重新算价、校验余额并托管扣款、冻结 `pricing_snapshot_json`、生成 `verify_code`；请求字段见 05 第 5.1 节 |
| `GET` | `/api/orders/mine` | 已登录 | 查询“我发布的订单”（自动计算 `is_timeout` 实时预警标记） |

### 4.4 M3：顺路大厅与履约状态机
| Method | Path | 权限 | 说明与关键参数/响应 |
|---|---|---|---|
| `GET` | `/api/orders/lobby` | 认证骑手 | 返回 `PENDING` 订单列表并附带 `match_score` 与 `match_reasons` 按顺路分排序；**隐藏 `pickup_code` 与 `verify_code`**（普通用户与管理员 `403`） |
| `GET` | `/api/orders/runner` | 认证骑手 | 查询“我接的订单”（含实时 `is_timeout` 标记） |
| `GET` | `/api/orders/{id}` | 已登录 | 订单详情 + `order_logs` + `dispute` + `review`；按权限脱敏 `pickup_code` 与 `verify_code` |
| `POST` | `/api/orders/{id}/grab` | 认证骑手 | `version`（可选，缺省读当前或校验传入版本）→ 原子抢单，冲突返回 `409` |
| `POST` | `/api/orders/{id}/abandon` | 中标骑手 | 仅 `ACCEPTED` 允许，释放回 `PENDING` 并扣骑手 `-5` 分 |
| `POST` | `/api/orders/{id}/cancel` | 本单发单人 | 仅 `PENDING` 允许，退还托管金额并清空取件码 |
| `POST` | `/api/orders/{id}/pickup` | 中标骑手 | `pickup_proof` → 跃迁为 `PICKED_UP` |
| `POST` | `/api/orders/{id}/deliver` | 中标骑手 | 跃迁为 `DELIVERED` 并记录 `delivered_at` |
| `POST` | `/api/orders/{id}/verify` | 发单人 / 中标骑手 | `verify_code` → 校验 4 位核验码，原子结算分账、清空 `pickup_code`、更新准时/超时信用 |
| `POST` | `/api/orders/{id}/review` | 本单发单人 | `rating`(1～5), `comment` → 写入 `reviews`（限一次），`rating >= 4` 骑手 `+1` 分 |

### 4.5 M4：异常超时监控与纠纷仲裁
| Method | Path | 权限 | 说明与关键参数/响应 |
|---|---|---|---|
| `POST` | `/api/orders/{id}/delay` | 中标骑手 | 仅 `ACCEPTED`/`PICKED_UP` 且 `delay_count == 0` 允许，`deadline_at += 20min` |
| `POST` | `/api/demo/orders/{id}/simulate-timeout` | 公开（演示控制） | 将在途订单 `deadline_at` 置为 `now - 10min`，立即触发超时预警 |
| `POST` | `/api/disputes` | 本单发单人 | `order_id, reason_type, evidence_text` → 核验结算前冻结订单进入 `DISPUTED` |
| `GET` | `/api/disputes` | 已登录 | 管理员看全量，普通用户/骑手仅看本人相关工单 |
| `POST` | `/api/disputes/{id}/reply` | 中标骑手 | `runner_reply` → 提交骑手抗辩与举证 |
| `POST` | `/api/admin/disputes/{id}/resolve` | `admin` | `decision` (`FULL_REFUND`/`PARTIAL_PAYOUT`/`REJECT_CLAIM`), `payout_amount`, `penalize_claimant`(bool) → 单事务完成资金结算、信用变动与取件码销毁；金额公式见 05 第 7.2 节 |

### 4.6 M5：校园热力与收益数据看板
| Method | Path | 权限 | 说明与关键参数/响应 |
|---|---|---|---|
| `GET` | `/api/dashboard/overview` | 已登录 | 返回：核心 KPI（总单量/完单数/全校准时率/活跃纠纷数/平台保障金池余额/平台抽成累计）、24 小时趋势数组、驿站→楼栋热门路线排行与矩阵热力、骑手收益与信用 Top 榜、近期 `fund_transactions` 流水（管理员看全量，非管理员脱敏）；字段与聚合口径见 05 第八节 |
