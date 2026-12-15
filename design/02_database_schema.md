# 02 数据库物理结构、事务与演示剧本冻结规格（Block 0.5）

> **状态**：已冻结（共 10 张关系表，SQLite 3 标准库实现）。

---

## 一、SQLite 运行与并发控制基线

每次打开数据库连接必须执行以下 PRAGMA：
```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
```

- 写事务涉及竞态资源（如并发抢单、下单托管扣款、核验结算、纠纷仲裁）时，统一使用 **`BEGIN IMMEDIATE`** 获取写锁，避免并发升级死锁并确保 `version` 乐观锁与账本原子性。
- 所有金额字段统一存储为 `REAL`（计算时使用 `round(x, 2)` 保留两位小数），时间戳统一采用 ISO-8601 UTC/本地标准字符串（`YYYY-MM-DD HH:MM:SS`）。

---

## 二、10 张核心数据表结构规格

### 表 1：`users`（用户与账户表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 用户主键 |
| `student_no` | `TEXT` | `NOT NULL UNIQUE` | 学号/工号（登录账号） |
| `name` | `TEXT` | `NOT NULL` | 显示姓名 |
| `password_hash` | `TEXT` | `NOT NULL` | `pbkdf2_hmac` 盐值+哈希串 |
| `role` | `TEXT` | `NOT NULL DEFAULT 'user'` | 基础角色：`user` / `admin` |
| `runner_status` | `TEXT` | `NOT NULL DEFAULT 'NONE'` | 骑手资质：`NONE` / `PENDING` / `APPROVED` / `REJECTED` |
| `credit_score` | `INTEGER` | `NOT NULL DEFAULT 85` | 双向信用分（`0～100`） |
| `balance` | `REAL` | `NOT NULL DEFAULT 100.0` | 账户可用模拟余额（元） |
| `preferred_pickup_id` | `INTEGER` | `NULL REFERENCES campus_locations(id)` | 骑手偏好取件驿站 |
| `preferred_drop_id` | `INTEGER` | `NULL REFERENCES campus_locations(id)` | 骑手偏好送达楼栋 |
| `is_demo` | `INTEGER` | `NOT NULL DEFAULT 0` | `1` 表示系统预置演示虚拟账号 |
| `created_at` | `TEXT` | `NOT NULL` | 创建时间 |

### 表 2：`runner_applications`（骑手资质申请审核表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 申请主键 |
| `user_id` | `INTEGER` | `NOT NULL REFERENCES users(id)` | 申请用户 ID |
| `real_name` | `TEXT` | `NOT NULL` | 实名登记姓名（演示虚构） |
| `id_card_masked` | `TEXT` | `NOT NULL` | 脱敏证件号/校园卡编号 |
| `apply_note` | `TEXT` | `NOT NULL DEFAULT ''` | 常走路线与申请说明 |
| `status` | `TEXT` | `NOT NULL DEFAULT 'PENDING'` | `PENDING` / `APPROVED` / `REJECTED` |
| `reject_reason` | `TEXT` | `NOT NULL DEFAULT ''` | 驳回理由 |
| `reviewed_by` | `INTEGER` | `NULL REFERENCES users(id)` | 审核管理员 ID |
| `created_at` | `TEXT` | `NOT NULL` | 申请时间 |
| `reviewed_at` | `TEXT` | `NULL` | 审核时间 |

### 表 3：`campus_locations`（校园点位与片区表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 点位主键 |
| `name` | `TEXT` | `NOT NULL UNIQUE` | 点位名称（如“东区菜鸟驿站”） |
| `category` | `TEXT` | `NOT NULL` | `station` / `dorm` / `teaching` |
| `zone` | `TEXT` | `NOT NULL` | 所属片区：`EAST` / `WEST` / `SOUTH` / `NORTH` |
| `x_coord` | `REAL` | `NOT NULL` | 校园平面归一化 X 坐标（`0～100`） |
| `y_coord` | `REAL` | `NOT NULL` | 校园平面归一化 Y 坐标（`0～100`） |

### 表 4：`pricing_rules`（计价与风控规则配置表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY CHECK (id = 1)` | 单例配置主键 |
| `base_fee` | `REAL` | `NOT NULL DEFAULT 2.0` | 起步价 |
| `cross_zone_fee` | `REAL` | `NOT NULL DEFAULT 1.0` | 异区附加费 |
| `size_fees_json` | `TEXT` | `NOT NULL` | JSON：`{"SMALL":0.0,"MEDIUM":1.0,"LARGE":2.5,"HEAVY":4.0}` |
| `peak_fee` | `REAL` | `NOT NULL DEFAULT 1.0` | 高峰/恶劣天气附加费 |
| `platform_rate` | `REAL` | `NOT NULL DEFAULT 0.05` | 普通/观察骑手平台抽成率 |
| `high_credit_platform_rate` | `REAL` | `NOT NULL DEFAULT 0.02` | 优质骑手（90+）平台抽成率 |
| `insurance_rate` | `REAL` | `NOT NULL DEFAULT 0.02` | 风险保障金池提取比例 |
| `updated_at` | `TEXT` | `NOT NULL` | 最近更新时间 |

### 表 5：`orders`（跑腿订单主表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 订单主键 |
| `order_no` | `TEXT` | `NOT NULL UNIQUE` | 业务单号（如 `CR202612140001`） |
| `creator_id` | `INTEGER` | `NOT NULL REFERENCES users(id)` | 发单人 ID |
| `runner_id` | `INTEGER` | `NULL REFERENCES users(id)` | 中标骑手 ID |
| `pickup_loc_id` | `INTEGER` | `NOT NULL REFERENCES campus_locations(id)` | 取件驿站 ID |
| `drop_loc_id` | `INTEGER` | `NOT NULL REFERENCES campus_locations(id)` | 送达楼栋 ID |
| `package_size` | `TEXT` | `NOT NULL` | `SMALL` / `MEDIUM` / `LARGE` / `HEAVY` |
| `is_peak` | `INTEGER` | `NOT NULL DEFAULT 0` | 是否高峰时段加价 |
| `urgent_tip` | `REAL` | `NOT NULL DEFAULT 0.0` | 加急赏金 |
| `pickup_code` | `TEXT` | `NOT NULL DEFAULT ''` | 快递取件码（**终态时清空为 `""`**） |
| `pickup_code_masked` | `TEXT` | `NOT NULL` | 脱敏取件码摘要（如 `3-****-89`） |
| `verify_code` | `TEXT` | `NOT NULL` | 4 位收货核验码 |
| `note` | `TEXT` | `NOT NULL DEFAULT ''` | 备注说明 |
| `total_fee` | `REAL` | `NOT NULL` | 订单总额（已冻结） |
| `platform_fee` | `REAL` | `NOT NULL DEFAULT 0.0` | 实际平台抽成（结算时落库） |
| `insurance_fee` | `REAL` | `NOT NULL DEFAULT 0.0` | 实际保障金提取（结算时落库） |
| `runner_income` | `REAL` | `NOT NULL DEFAULT 0.0` | 骑手净收益 |
| `pricing_snapshot_json` | `TEXT` | `NOT NULL` | **下单时冻结的计价参数与明细快照** |
| `status` | `TEXT` | `NOT NULL DEFAULT 'PENDING'` | 9 个合法状态枚举之一 |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` | 乐观锁版本号 |
| `delay_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 延时申请次数（上限 `1`） |
| `pickup_proof` | `TEXT` | `NOT NULL DEFAULT ''` | 取件凭证说明/编号 |
| `deadline_at` | `TEXT` | `NOT NULL` | 承诺送达截止时间 |
| `created_at` | `TEXT` | `NOT NULL` | 下单时间 |
| `accepted_at` | `TEXT` | `NULL` | 接单时间 |
| `picked_up_at` | `TEXT` | `NULL` | 取件时间 |
| `delivered_at` | `TEXT` | `NULL` | 实际送达时间 |
| `completed_at` | `TEXT` | `NULL` | 核验结算/终态归档时间 |

### 表 6：`order_logs`（订单状态流转审计表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 日志主键 |
| `order_id` | `INTEGER` | `NOT NULL REFERENCES orders(id)` | 订单 ID |
| `operator_id` | `INTEGER` | `NOT NULL REFERENCES users(id)` | 操作人 ID |
| `action` | `TEXT` | `NOT NULL` | 操作动作名（`create`/`grab`/`delay` 等） |
| `from_status` | `TEXT` | `NOT NULL DEFAULT ''` | 变更前状态 |
| `to_status` | `TEXT` | `NOT NULL` | 变更后状态 |
| `remark` | `TEXT` | `NOT NULL DEFAULT ''` | 备注 |
| `created_at` | `TEXT` | `NOT NULL` | 发生时间 |

### 表 7：`fund_transactions`（资金托管与保障金流水表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 流水主键 |
| `order_id` | `INTEGER` | `NULL REFERENCES orders(id)` | 关联订单 ID |
| `user_id` | `INTEGER` | `NULL REFERENCES users(id)` | 关联用户 ID（平台/保障金账户可为 `NULL`） |
| `account_scope` | `TEXT` | `NOT NULL` | `user` / `runner` / `escrow` / `platform` / `insurance` |
| `tx_type` | `TEXT` | `NOT NULL` | `ESCROW_FREEZE` / `ESCROW_REFUND` / `RUNNER_SETTLE` / `PLATFORM_FEE` / `INSURANCE_IN` / `INSURANCE_PAYOUT` |
| `amount` | `REAL` | `NOT NULL` | 变动金额（正数入账，负数出账） |
| `balance_after` | `REAL` | `NOT NULL DEFAULT 0.0` | 对应账户/池变动后余额 |
| `remark` | `TEXT` | `NOT NULL DEFAULT ''` | 流水摘要 |
| `created_at` | `TEXT` | `NOT NULL` | 记账时间 |

### 表 8：`disputes`（纠纷仲裁工单表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 工单主键 |
| `order_id` | `INTEGER` | `NOT NULL UNIQUE REFERENCES orders(id)` | 每笔订单最多一条纠纷 |
| `claimant_id` | `INTEGER` | `NOT NULL REFERENCES users(id)` | 申诉发单人 ID |
| `reason_type` | `TEXT` | `NOT NULL` | `LOST` / `DAMAGED` / `WRONG_ITEM` / `SEVERE_TIMEOUT` |
| `evidence_text` | `TEXT` | `NOT NULL` | 发单人举证描述 |
| `runner_reply` | `TEXT` | `NOT NULL DEFAULT ''` | 骑手抗辩与举证 |
| `decision` | `TEXT` | `NOT NULL DEFAULT ''` | `FULL_REFUND` / `PARTIAL_PAYOUT` / `REJECT_CLAIM` |
| `payout_amount` | `REAL` | `NOT NULL DEFAULT 0.0` | 退赔金额（含保障金追加） |
| `status` | `TEXT` | `NOT NULL DEFAULT 'OPEN'` | `OPEN` / `RESOLVED` |
| `resolved_by` | `INTEGER` | `NULL REFERENCES users(id)` | 仲裁管理员 ID |
| `created_at` | `TEXT` | `NOT NULL` | 提交时间 |
| `resolved_at` | `TEXT` | `NULL` | 结案时间 |

### 表 9：`reviews`（订单评价表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 评价主键 |
| `order_id` | `INTEGER` | `NOT NULL UNIQUE REFERENCES orders(id)` | 每笔订单限评一次 |
| `reviewer_id` | `INTEGER` | `NOT NULL REFERENCES users(id)` | 发单人 ID |
| `target_user_id` | `INTEGER` | `NOT NULL REFERENCES users(id)` | 被评骑手 ID |
| `rating` | `INTEGER` | `NOT NULL CHECK (rating BETWEEN 1 AND 5)` | 1～5 星评分 |
| `comment` | `TEXT` | `NOT NULL DEFAULT ''` | 评语 |
| `credit_delta` | `INTEGER` | `NOT NULL DEFAULT 0` | 触发的骑手信用变动（`0` 或 `+1`） |
| `created_at` | `TEXT` | `NOT NULL` | 评价时间 |

### 表 10：`credit_logs`（双向信用分变动审计表）

| 字段名 | SQLite 类型 | 约束与默认值 | 说明 |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | 审计主键 |
| `user_id` | `INTEGER` | `NOT NULL REFERENCES users(id)` | 用户 ID |
| `order_id` | `INTEGER` | `NULL REFERENCES orders(id)` | 关联订单 ID |
| `delta` | `INTEGER` | `NOT NULL` | 分值增减量 |
| `score_after` | `INTEGER` | `NOT NULL` | 变动后总分（`0～100`） |
| `reason` | `TEXT` | `NOT NULL` | 变更原因 |
| `created_at` | `TEXT` | `NOT NULL` | 记录时间 |

### 核心索引设计
- `idx_orders_status_created` ON `orders(status, created_at)`
- `idx_orders_runner_status` ON `orders(runner_id, status)`
- `idx_orders_creator_status` ON `orders(creator_id, status)`
- `idx_fund_tx_scope_time` ON `fund_transactions(account_scope, created_at)`
- `idx_credit_logs_user_time` ON `credit_logs(user_id, created_at)`

---

## 三、核心事务原子边界

1. **并发抢单事务（M3）**：
   - `BEGIN IMMEDIATE` → 校验骑手 `runner_status == 'APPROVED'`、`credit_score >= 60`、`order.creator_id != runner_id`、当前骑手在途单数 `< max_active_for(credit_score)` → 执行条件更新：
     ```sql
     UPDATE orders
     SET runner_id = ?, status = 'ACCEPTED', accepted_at = ?, version = version + 1
     WHERE id = ? AND status = 'PENDING' AND version = ?
     ```
   - 若 `cursor.rowcount != 1`，回滚并返回 HTTP `409`（`ORDER_ALREADY_TAKEN`）；若等于 `1`，追加 `order_logs` 并提交。
2. **核验签收结算事务（M3）**：
   - `BEGIN IMMEDIATE` → 读取订单与 `pricing_snapshot_json`，校验 `status == 'DELIVERED'` 且 `verify_code` 匹配 → 计算 `platform_fee`、`insurance_fee`、`runner_income` → 更新骑手余额、写入 3 条 `fund_transactions`（`RUNNER_SETTLE`、`PLATFORM_FEE`、`INSURANCE_IN`） → 判定准时/超时写 `credit_logs` 并更新骑手 `credit_score` → **清空 `pickup_code = ''`**、置 `status = 'COMPLETED'`、`completed_at = now` → 提交。
3. **纠纷仲裁结案事务（M4）**：
   - `BEGIN IMMEDIATE` → 校验 `disputes.status == 'OPEN'` 与 `orders.status == 'DISPUTED'` →
     - 若 `FULL_REFUND` / `PARTIAL_PAYOUT`：按方案将托管款退还发单人（需要保障金额外赔付时扣减保障金池余额并记 `INSURANCE_PAYOUT`），若有剩余放款给骑手；扣减骑手信用（`-20` 或 `-10`）并写 `credit_logs`；订单置 `RESOLVED_REFUND`。
     - 若 `REJECT_CLAIM`：按快照正常结算放款给骑手与抽成；若勾选恶意客诉则扣发单人 `-10` 分并写 `credit_logs`；订单置 `RESOLVED_RELEASE`。
   - 同步更新 `disputes.status = 'RESOLVED'`、清空订单明文 `pickup_code = ''`、写入 `order_logs` 并提交。

---

## 四、确定性种子演示剧本与一键重置规格

调用 `reset_demo_database()`（及接口 `POST /api/demo/reset`）时，清空全部 10 张表并重建以下确定性演示数据集：

1. **8 个预置演示账号（`is_demo = 1`，统一演示密码如 `Demo@1234`）**：
   - 1 名管理员：`admin01`（平台运营管理员，信用 100）
   - 3 名发单用户：`stu_zhang`（张同学，信用 88，余额 120.00）、`stu_li`（李同学，信用 85，余额 95.00）、`stu_low`（低信用测试号，信用 **55**，用于验证低信用发单与纠纷限制）
   - 4 名骑手账号：
     - `run_top`（陈学长，已认证，信用 **95** [优质档，上限 3 单、抽成 2%]，偏好：东区菜鸟驿站 → 梅园 3 栋）
     - `run_norm`（王同学，已认证，信用 **85** [正常档，上限 2 单、抽成 5%]，偏好：西区快递服务中心 → 兰园 5 栋）
     - `run_watch`（赵同学，已认证，信用 **72** [观察档，上限 1 单、抽成 5%]）
     - `run_frozen`（孙同学，已认证但信用 **52** [冻结档，禁止接单]，用于验证低分拦截）
   - 另含 `stu_li` 提交的一条 **`PENDING` 待审核骑手申请**（`runner_applications`），方便立即演示管理员审批。
2. **10 个校园真实感点位（`campus_locations`）**：
   - 4 座驿站：东区菜鸟驿站（`EAST`）、西区快递服务中心（`WEST`）、南苑顺丰站点（`SOUTH`）、北区京东快递亭（`NORTH`）
   - 4 栋宿舍楼：梅园 3 栋（`EAST`）、松园 1 栋（`EAST`）、兰园 5 栋（`WEST`）、竹园 2 栋（`SOUTH`）
   - 2 栋教学/实验楼：第一教学楼（`NORTH`）、计算机实验中心（`WEST`）
3. **16 条跨 24 小时演示订单与配套流水**：
   - **4 条 `PENDING` 待抢单**：分别落在东/西/南/北区不同路线与规格（使 `run_top` 登录后可直观看到 `100` / `60` / `30` / `10` 分的顺路评分梯度）。
   - **1 条 `ACCEPTED` 进行中订单**（由 `run_norm` 接单，用于演示取件与Watermark弹窗）。
   - **1 条 `PICKED_UP` 超时预警订单**（`deadline_at = now - 12min`，演示独立超时预警标记保留 `PICKED_UP` 原状态）。
   - **1 条 `DELIVERED` 待核验订单**（供立即输入 4 位核验码演示正常履约签收与评价）。
   - **1 条 `DISPUTED` 待仲裁订单**（已有发单人举证与骑手回复，供演示管理员单事务裁决）。
   - **8 条历史订单（7 条 `COMPLETED` 中 6 条准时、1 条超时；1 条 `CANCELLED`）**：分布于过去 24 小时不同整点；`RESOLVED_REFUND` / `RESOLVED_RELEASE` 不在预置历史中，由演示时管理员仲裁产生。预置数据按事件时间回放生成完整的 `fund_transactions`（含平台保障金池初始 `20.00` 元与各订单分账、逐笔 `balance_after`）、`reviews` 与 `credit_logs`（含“按时 +1 / 超时 -8 / 好评 +1”累计到当前信用分），确保启动后 M5 校园热力矩阵、24 小时曲线、准时率与骑手排行榜立即有丰富且可核对的数据。
