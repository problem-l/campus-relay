# 01 业务领域规则与状态机冻结规格（Block 0.5）

> **状态**：已冻结（作为 Block 1 编码、Block 2 建模与 Block 4 报告撰写的唯一业务规则基准）。

---

## 一、三类系统角色与五大模块边界

### 1.1 系统角色
1. **发单用户（`user`）**：校内学生或教职工。可发布快递代取/跑腿订单、查看计价与托管冻结明细、未接单前取消、提供 4 位核验码签收并评价，或在核验结算前发起纠纷维权。普通用户在通过骑手资质审核后，其账户 `runner_status` 变为 `APPROVED`（可兼任接单员，但严禁接自己发布的订单）。
2. **认证校园骑手（`runner`）**：通过 `runner_applications` 实名与学号审核的用户（`runner_status == 'APPROVED'`）。可在顺路大厅抢单、查看带本人学号姓名动态水印的取件码、上传取件凭证、申请单次延时、输入核验码完成送达结算、回复纠纷举证。
3. **平台管理员（`admin`）**：负责审核骑手资质、维护计价与抽成规则（`pricing_rules`）、裁决纠纷工单（`disputes`）、查看校园热力与保障金流水看板。

### 1.2 五大功能模块（M1 ～ M5）
- **M1 实名认证与双向信用分管理**：双轨认证、骑手申请审核、双向信用分奖惩审计、四档接单权限与低信用发单约束。
- **M2 需求发布与智能自动计价**：校园驿站/楼栋选址、透明阶梯计价、下单冻结计价快照与模拟资金托管、4 位核验码生成。
- **M3 顺路大厅抢单与履约状态机**：可解释顺路评分排序、防并发乐观锁抢单、取件码脱敏水印与终态销毁、9 状态履约与核验评价。
- **M4 异常超时监控与纠纷仲裁**：独立超时预警标记、骑手单次延时、核验前纠纷冻结、管理员三账联动原子仲裁。
- **M5 校园接单热力与收益数据看板**：热门路线矩阵、24 小时趋势、准时率、骑手排行、风险保障金池与流水明细。

---

## 二、订单状态机冻结规格（9 状态 + 独立超时预警）

### 2.1 状态枚举与属性定义

| 状态枚举 | 中文含义 | 是否终态 | 是否展示明文取件码 | 是否参与超时预警 |
|---|---|---|---|---|
| `PENDING` | 待接单 | 否 | 否（全员隐藏） | 否 |
| `ACCEPTED` | 已接单待取件 | 否 | 仅中标骑手与发单人 | 是 |
| `PICKED_UP` | 已取件配送中 | 否 | 仅中标骑手与发单人 | 是 |
| `DELIVERED` | 已送达待核验 | 否 | 仅中标骑手与发单人 | 是 |
| `COMPLETED` | 已完成结算 | 是 | **否（明文已清空销毁）** | 否 |
| `CANCELLED` | 已取消 | 是 | **否（明文已清空销毁）** | 否 |
| `DISPUTED` | 纠纷冻结仲裁中 | 否 | 仅中标骑手、发单人与管理员 | 否（已冻结待裁决） |
| `RESOLVED_REFUND` | 仲裁退款/赔付结案 | 是 | **否（明文已清空销毁）** | 否 |
| `RESOLVED_RELEASE` | 仲裁放款结案 | 是 | **否（明文已清空销毁）** | 否 |

### 2.2 状态流转图

```mermaid
flowchart LR
    PENDING["PENDING (待接单)"] -->|发单人取消| CANCELLED["CANCELLED (已取消)"]
    PENDING -->|骑手抢单| ACCEPTED["ACCEPTED (已接单)"]
    ACCEPTED -->|骑手弃单 -5分| PENDING
    ACCEPTED -->|骑手取件| PICKED_UP["PICKED_UP (配送中)"]
    PICKED_UP -->|骑手送达| DELIVERED["DELIVERED (待核验)"]
    DELIVERED -->|核验码通过并结算| COMPLETED["COMPLETED (已完成结算)"]
    ACCEPTED -->|核验前发起纠纷| DISPUTED["DISPUTED (纠纷冻结)"]
    PICKED_UP -->|核验前发起纠纷| DISPUTED
    DELIVERED -->|核验前发起纠纷| DISPUTED
    DISPUTED -->|裁决退款/赔付| RESOLVED_REFUND["RESOLVED_REFUND (退款结案)"]
    DISPUTED -->|裁决驳回并放款| RESOLVED_RELEASE["RESOLVED_RELEASE (放款结案)"]
```

### 2.3 合法状态迁移矩阵

| 动作（Action） | 前置状态 | 操作角色 | 前置校验条件 | 目标状态 | 核心副作用 |
|---|---|---|---|---|---|
| `create` | — | `user` / `runner` | 账户余额 `>= total_fee`；若发单人信用 `< 60` 则在途单 `< 1` | `PENDING` | 扣减可用余额入托管；冻结 `pricing_snapshot_json`；生成 4 位 `verify_code`；写 `fund_transactions(ESCROW_FREEZE)` |
| `cancel` | `PENDING` | 订单发单人 | 仅未接单前允许取消 | `CANCELLED` | 全额退还 `total_fee` 至发单人余额；清空明文 `pickup_code`；写 `fund_transactions(ESCROW_REFUND)` |
| `grab` | `PENDING` | 认证骑手 | `runner_id != creator_id`；`runner_status == 'APPROVED'`；`credit_score >= 60`；在途单数 `< 信用档位上限`；`version` 乐观锁匹配 | `ACCEPTED` | 锁定 `runner_id`、`accepted_at`、`version += 1` |
| `abandon` | `ACCEPTED` | 中标骑手 | 尚未点击取件；仅 `ACCEPTED` 阶段允许弃单 | `PENDING` | 置空 `runner_id` 与 `accepted_at`、`version += 1`；骑手信用 `-5` 分（写 `credit_logs`） |
| `pickup` | `ACCEPTED` | 中标骑手 | 须填写取件凭证说明或模拟凭证编号 `pickup_proof` | `PICKED_UP` | 记录 `picked_up_at` 与 `pickup_proof` |
| `deliver` | `PICKED_UP` | 中标骑手 | — | `DELIVERED` | 记录 `delivered_at` |
| `verify` | `DELIVERED` | 发单人 或 中标骑手提交核验码 | 提交的 4 位 `verify_code` 与订单一致；非 `COMPLETED`（防重复结算） | `COMPLETED` | 解冻托管资金按快照分账（骑手净收益 + 平台抽成 + 保障金入账）；**清空明文 `pickup_code`**；记录 `completed_at`；判定是否准时（`delivered_at <= deadline_at` 则骑手 `+1`，否则 `-8`） |
| `open_dispute` | `ACCEPTED` / `PICKED_UP` / `DELIVERED` | 订单发单人 | 当前订单尚无 `disputes` 记录；若发单人信用 `< 60`，`evidence_text` 长度须 `>= 20` 字符 | `DISPUTED` | 创建 `disputes` 工单（`OPEN`），冻结结算 |
| `resolve_refund` | `DISPUTED` | `admin` | 工单状态非 `RESOLVED`（防重复仲裁） | `RESOLVED_REFUND` | 全额退款或保障金追加赔付至发单人；按责任扣骑手 `-20` 或 `-10` 分；**清空明文 `pickup_code`**；单事务闭环 |
| `resolve_release` | `DISPUTED` | `admin` | 工单状态非 `RESOLVED`（防重复仲裁） | `RESOLVED_RELEASE` | 按快照正常放款给骑手并提取抽成/保障金；若认定恶意客诉扣发单人 `-10` 分；**清空明文 `pickup_code`**；单事务闭环 |

### 2.4 独立超时预警、单次延时与演示范围边界
1. **独立超时预警标记（非状态值）**：
   - 实时计算字段 `is_timeout = (now > deadline_at) AND (status IN ('ACCEPTED', 'PICKED_UP', 'DELIVERED'))`。
   - 超时只标红预警与记录超时时长，**保留订单原本处于 `ACCEPTED`、`PICKED_UP` 或 `DELIVERED` 的真实状态**。
2. **骑手单次延时**：
   - 当订单处于 `ACCEPTED` 或 `PICKED_UP` 且 `delay_count == 0` 时，中标骑手可申请一次延时，`deadline_at` 向后顺延 `20` 分钟，`delay_count` 置为 `1` 并写入 `order_logs`。同一订单禁止第二次延时。
3. **演示用“模拟超时”**：
   - 管理员或演示控制条可调用 `/api/demo/orders/{id}/simulate-timeout`，将目标在途订单的 `deadline_at` 拨回至 `now - 10 minutes`，立即触发 `is_timeout = true` 预警效果而无需等待真实倒计时。
4. **售后追偿边界**：
   - 仅允许在核验结算前（`ACCEPTED`、`PICKED_UP`、`DELIVERED`）发起纠纷冻结；**已进入 `COMPLETED` 终态的订单暂不支持售后追偿**。
   - 系统演示与验收剧本中，**正常履约结算**与**异常超时纠纷仲裁**使用两笔独立订单分别演示，互不冲突。

---

## 三、透明阶梯计价与快照冻结规则（M2）

### 3.1 计价公式
$$\text{total\_fee} = \text{base\_fee} + \text{cross\_zone\_fee} + \text{size\_fee} + \text{peak\_fee} + \text{urgent\_tip}$$

- `base_fee`：起步价（默认 `¥2.00`）。
- `cross_zone_fee`：当取件点位 `pickup.zone != drop.zone` 时加收跨区距离费（默认 `¥1.00`，同区为 `¥0.00`）。
- `size_fee`：包裹规格阶梯费（默认 `SMALL: ¥0.00`、`MEDIUM: ¥1.00`、`LARGE: ¥2.50`、`HEAVY: ¥4.00`）。
- `peak_fee`：高峰/恶劣天气时段溢价（由发单勾选项或规则开关触发，默认 `¥1.00`，非高峰 `¥0.00`）。
- `urgent_tip`：用户自愿加急赏金（`>= 0.00`，精确到分）。

### 3.2 平台抽成与保障金分账
- `insurance_fee = round(total_fee * insurance_rate, 2)`（默认 `insurance_rate = 0.02`，入账平台风险保障金池）。
- `platform_rate` 按结算/接单骑手在冻结或结算时适用档位确定：优质骑手（`90～100`）适用 `high_credit_platform_rate = 0.02`，其余适用 `platform_rate = 0.05`（均从下单时冻结的快照读取费率配置）。
- `platform_fee = round(total_fee * applied_platform_rate, 2)`。
- `runner_income = round(total_fee - platform_fee - insurance_fee, 2)`。

### 3.3 计价快照冻结原则
- 创建订单时，将当时生效的 `pricing_rules` 参数及各项拆解明细序列化存入 `orders.pricing_snapshot_json`。
- 管理员后续在后台修改 `pricing_rules` 表中的费率时，**仅对之后新发布的订单生效**；已有历史订单的 `total_fee` 与结算分账严格依据各自冻结的 `pricing_snapshot_json` 计算，确保历史账目永不漂移。

---

## 四、可解释顺路推荐评分算法（M3）

面向认证骑手的顺路大厅（`GET /api/orders/lobby`）对所有 `PENDING` 订单实时计算 `match_score`（整数 `0～100`）并返回命中标签数组 `match_reasons`：

| 匹配维度 | 分值 | 判定条件 | 命中标签 |
|---|---:|---|---|
| **取件驿站匹配** | `+40` | 订单 `pickup_loc_id == 骑手常驻取件驿站 preferred_pickup_id`，**或** 与骑手当前在途订单存在相同 `pickup_loc_id` | `同驿站顺路(+40)` |
| **目的楼栋匹配** | `+30` | 订单 `drop_loc_id == 骑手偏好目的楼栋 preferred_drop_id`，**或** 与骑手当前在途订单存在相同 `drop_loc_id` | `同楼栋直达(+30)` |
| **目的区域匹配** | `+20` | 订单目的点位 `drop.zone == 骑手偏好目的点位所属 zone`（或与骑手在途单目的 `zone` 一致） | `同片区顺带(+20)` |
| **配送时窗适配** | `+10` | 距离订单 `deadline_at` 剩余时间 `>= 25 分钟`，且（骑手当前无在途单 或 与骑手在途单最晚截止时间差 `<= 20 分钟`） | `时窗充裕适配(+10)` |

- **可叠加性**：四项维度独立判定、可累加，满分 `100` 分；未设置偏好且无在途单时仅按时窗项计分（`0` 或 `10` 分）。
- **大厅默认排序**：`match_score DESC, total_fee DESC, created_at ASC`。

---

## 五、双向信用分体系与硬性不变量（M1）

### 5.1 信用分基本参数与四档权益
- 新用户默认初始信用分：`85` 分；合法取值区间：`[0, 100]`（每次变更后截断至 `0～100`）。
- **骑手四档接单权限（完整覆盖 0～100 全区间）**：

| 信用分区间 | 等级称号 | 同时在途接单上限（`ACCEPTED`/`PICKED_UP`/`DELIVERED`） | 平台抽成费率 |
|---|---|---:|---:|
| `90 ～ 100` | 优质骑手 | `3` 单 | `2%`（低抽成激励） |
| `80 ～ 89` | 正常骑手 | `2` 单 | `5%` |
| `60 ～ 79` | 观察骑手 | `1` 单 | `5%` |
| `0 ～ 59` | 冻结禁接 | `0` 单（**禁止接单**） | — |

- **发单人低信用约束（`< 60` 分）**：
  1. 同时处于未完结状态（`PENDING`/`ACCEPTED`/`PICKED_UP`/`DELIVERED`/`DISPUTED`）的发单数量上限降为 `1` 单。
  2. 发起纠纷工单时，必须填写不少于 `20` 个字的详细举证说明，且管理后台工单列表中显示“低信用发起方”预警标签。

### 5.2 双向信用分奖惩明细

| 触发事件 | 对象角色 | 分值变动 | 备注 |
|---|---|---:|---|
| 按时送达并完成核验（`delivered_at <= deadline_at`） | 骑手 | `+1` | 封顶 `100` |
| 发单人给出好评（`rating >= 4`） | 骑手 | `+1` | 每单限评一次 |
| 已接单未取件前无故弃单（`ACCEPTED -> PENDING`） | 骑手 | `-5` | 释放回大厅 |
| 实际送达超出截止时间（`delivered_at > deadline_at`） | 骑手 | `-8` | 在核验结算时兑现 |
| 仲裁裁定骑手主要责任（全额退款/赔付） | 骑手 | `-20` | 最低降至 `0` |
| 仲裁裁定双方部分责任（部分赔付） | 骑手 | `-10` | 最低降至 `0` |
| 仲裁裁定发单人恶意虚假客诉（`resolve_release` 且勾选恶意客诉） | 发单人 | `-10` | 最低降至 `0` |

### 5.3 系统硬性不变量（后端接口强制守卫）
1. **禁止抢自己发布的订单**：`order.creator_id == current_user.id` 时抢单返回 `403/409`。
2. **禁止未认证骑手接单**：`current_user.runner_status != 'APPROVED'` 时抢单返回 `403`。
3. **禁止重复评价**：`reviews.order_id` 设 `UNIQUE` 约束，同一订单仅可评价一次。
4. **禁止重复结算**：仅 `status == 'DELIVERED'` 允许核验结算，事务内原子校验防止余额多次入账。
5. **禁止重复纠纷或重复仲裁**：`disputes.order_id` 设 `UNIQUE` 约束，且仅 `disputes.status == 'OPEN'` 允许裁决。

---

## 六、取件码脱敏水印与 4 位核验码安全机制（M3）

1. **阶段一：待接单（`PENDING`）** —— 接口仅返回 `pickup_code_masked`（如 `"****"`）与驿站、楼栋、规格、赏金；严禁向任何大厅浏览者下发明文取件码。
2. **阶段二：履约中（`ACCEPTED` / `PICKED_UP` / `DELIVERED` / `DISPUTED`）** —— 仅当当前登录用户为该单发单人、中标骑手或管理员时，接口才返回明文 `pickup_code`；前端取件码弹窗/卡片层强制叠加**当前骑手学号 + 姓名半透明平铺水印**与防复制提示。
3. **阶段三：终态归档（`COMPLETED` / `CANCELLED` / `RESOLVED_*`）** —— 状态进入终态的同一数据库事务内，**将 `orders.pickup_code` 置为空字符串 `""`（仅保留脱敏摘要 `pickup_code_masked`，如 `"3-****-89"`）**，实现不可逆销毁，杜绝历史取件码泄露。
4. **4 位收货核验码（`verify_code`）**：下单随机生成 `1000～9999` 四位数字，仅对发单人可见；送达后须核验一致方可执行资金结算。
