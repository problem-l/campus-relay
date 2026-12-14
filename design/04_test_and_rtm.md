# 04 需求追踪矩阵、测试验收标准与图表清单（Block 0.5）

> **状态**：已冻结（覆盖 `FR-01`～`FR-10` 需求追踪、`TC-01`～`TC-12` 测试标准、18 张建模图与 10 张截图剧本）。

---

## 一、需求追踪矩阵（RTM）

| 需求编号 | 需求描述 | 所属模块 | 对应设计图 | 核心数据表 | 核心 API | 验收测试 |
|---|---|---|---|---|---|---|
| `FR-01` | 正常注册/登录与演示账号一键切换、RBAC 鉴权 | M1 | `fig5_0`, `fig5_1` | `users` | `/api/auth/*` | `TC-01` |
| `FR-02` | 骑手实名申请与管理员资质审核流转 | M1 | `fig5_1`, `fig5_2` | `users`, `runner_applications` | `/api/runner/applications`, `/api/admin/runner-applications/*/review` | `TC-02` |
| `FR-03` | 双向信用分四档接单上限与低信用发单限制 | M1 | `fig5_1`, `fig5_2` | `users`, `credit_logs`, `orders` | `/api/orders`, `/api/orders/*/grab` | `TC-03` |
| `FR-04` | 校园点位选址、透明阶梯计价与历史快照冻结 | M2 | `fig5_3`, `fig5_4` | `campus_locations`, `pricing_rules`, `orders`, `fund_transactions` | `/api/pricing/quote`, `/api/pricing/rules`, `/api/orders` | `TC-04` |
| `FR-05` | 可解释顺路评分计算与大厅智能排序 | M3 | `fig5_5`, `fig5_7` | `orders`, `campus_locations`, `users` | `/api/orders/lobby` | `TC-05` |
| `FR-06` | 乐观锁并发抢单防超卖与禁抢自单守卫 | M3 | `fig4_6`, `fig5_6` | `orders`, `order_logs` | `/api/orders/{id}/grab` | `TC-06` |
| `FR-07` | 取件码分级脱敏水印展示与终态自动销毁 | M3 | `fig5_5`, `fig5_7` | `orders` | `/api/orders/lobby`, `/api/orders/{id}`, `/api/orders/{id}/verify` | `TC-07` |
| `FR-08` | 核验码签收防重复结算、合法状态流转与订单评价 | M3 | `fig5_5`, `fig5_7` | `orders`, `fund_transactions`, `reviews`, `credit_logs` | `/api/orders/{id}/verify`, `/api/orders/{id}/review` | `TC-08`, `TC-09` |
| `FR-09` | 独立超时预警标记、单次延时与三账联动仲裁闭环 | M4 | `fig5_8`, `fig5_9` | `orders`, `disputes`, `fund_transactions`, `credit_logs` | `/api/orders/{id}/delay`, `/api/disputes/*`, `/api/admin/disputes/*/resolve` | `TC-10`, `TC-11` |
| `FR-10` | 校园热力矩阵、24 小时趋势、保障金流水与一键重置 | M5 | `fig5_10`, `fig5_11` | `orders`, `fund_transactions`, `users`, `campus_locations` | `/api/dashboard/overview`, `/api/demo/reset` | `TC-12` |

---

## 二、软件测试与质量保证方案（Block 1E 执行并纳入报告第 6.6 节）

| 用例编号 | 测试场景 | 关键输入与前置条件 | 预期验收标准 |
|---|---|---|---|
| `TC-01` | 双轨认证与越权隔离 | 新注册账号密码登录、演示切换正常/非法非演示账号、游客访问受保护接口 | 非演示账号切换返回 `403`；未携带 Token 返回 `401`；普通用户调管理员接口返回 `403` |
| `TC-02` | 骑手实名审核流程 | 普通学生提交 `runner_applications`，管理员驳回后再次提交并通过 | 未审核通过前接单返回 `403`；审核通过后 `runner_status='APPROVED'` 方可进入顺路抢单 |
| `TC-03` | 双向信用分四档边界 | `95` 分（3 单）、`85` 分（2 单）、`72` 分（1 单）、`52` 分（0 单）骑手依次抢单；`55` 分学生连续发单/无详细举证申诉 | 超出在途上限或 `< 60` 分抢单被拒；低信用发单人第 2 笔在途单及 `< 20` 字申诉被拦截 |
| `TC-04` | 计价试算与快照隔离 | 按默认规则创建订单 A，管理员修改 `base_fee` 与 `platform_rate` 后创建订单 B 并结算 A | 订单 B 按新规则计价；订单 A 总价与结算分账仍严格遵循冻结的 `pricing_snapshot_json` |
| `TC-05` | 顺路推荐评分可解释性 | 预设驿站/楼栋偏好的骑手拉取包含同驿站、同楼栋、同区、异区的 4 笔 `PENDING` 订单 | `match_score` 精确符合 `40/30/20/10` 叠加规则，列表按分数降序排列并带命中标签 |
| `TC-06` | **20 线程并发抢单压测** | 创建 1 笔 `PENDING` 订单，启动 20 个不同已认证且信用足够的骑手线程用 `threading.Barrier` 同时并发请求抢单 | **严格 1 个线程返回 `200` 成功，其余 19 个线程全部返回 `409`**；订单 `version` 仅增 1 次、无死锁或 500 错误 |
| `TC-07` | 取件码脱敏与终态销毁 | 抢单前在大厅列表、履约中由旁观者/中标骑手、完单后分别查询 `orders` 与接口返回 | 大厅与旁观者均拿不到 `pickup_code`；中标骑手履约中可见；`COMPLETED` 后数据库 `pickup_code == ''` |
| `TC-08` | 核验码校验与防重复结算 | `DELIVERED` 订单提交错误核验码；随后提交正确核验码并二次重放该请求 | 错误核验码返回 `400`；正确核验后状态变 `COMPLETED`，重放返回 `409`，骑手余额仅增加一次 |
| `TC-09` | 禁抢自单、禁重复评价与状态守卫 | 骑手抢本人发的单；对 `PENDING` 直接调 `deliver`；对同一已完单评价两次 | 抢自单返回 `403/409`；非法状态跃迁返回 `409`；第二次评价返回 `409` 且信用分仅加一次 |
| `TC-10` | 超时预警保留原状态与单次延时 | 对 `PICKED_UP` 订单触发模拟超时；骑手申请延时 1 次，再次申请第 2 次延时 | 超时后订单 `status` 仍为 `PICKED_UP` 且 `is_timeout=true`；第 1 次延时成功 `+20min`，第 2 次返回 `409` |
| `TC-11` | 纠纷仲裁原子事务与防重 | 核验前发起纠纷冻结，骑手举证，管理员执行全额退款/保障金赔付裁决后再次裁决 | 二次裁决返回 `409`；发单人余额、保障金池流水、骑手信用分变动与 `fund_transactions` 账目严格平账；已 `COMPLETED` 订单拒绝发起纠纷 |
| `TC-12` | M5 看板一致性与重置幂等 | 连续运行订单生命周期后查询 `/api/dashboard/overview`，再连续调用两次 `/api/demo/reset` | 看板准时率、保障金余额、24h 总单数与 SQL 底层聚合结果 100% 吻合；连续重置后数据数量与基线一致 |

---

## 三、Block 2 建模图冻结清单（共 18 张，300dpi PNG）

> **脚本自包含与质检约定**：将外层实验 `uml_render.py`、`uml_dyn.py` 移植到 `campus-relay/scripts/lib/`，所有图件须通过中文渲染与几何防重叠自检（无连线穿框、无文字截断/叠压），图内类名、表名与 9 个状态枚举必须与代码 100% 一致。

### 3.1 总体设计图（`figures/overview/`，6 张）
1. `fig4_1_architecture.png` —— 系统三层架构图（Web SPA 表现层 / Python REST 业务层 / SQLite 10 表持久层）
2. `fig4_2_system_flowchart.png` —— 系统总体业务流程图（含发单、抢单、履约、独立超时、仲裁与看板闭环）
3. `fig4_3_er_diagram.png` —— 全局 E-R 概念与逻辑图（覆盖 10 张核心实体及外键联系）
4. `fig4_4_dfd_context.png` —— 顶层数据流图（Context DFD）
5. `fig4_5_dfd_level0.png` —— 0 层数据流图（M1～M5 五大加工与核心数据存储）
6. `fig4_6_dfd_level1_fulfillment.png` —— 核心顺路抢单与履约结算 1 层 DFD

### 3.2 模块详细设计 UML 图（`figures/modules/`，12 张）
- **全局**：
  7. `fig5_0_system_usecase.png` —— 系统总用例图（3 类角色覆盖 M1～M5）
- **M1（实名认证与双向信用分）**：
  8. `fig5_1_m1_class.png` —— 用户角色、骑手申请与信用分领域类图
  9. `fig5_2_m1_activity_audit.png` —— 骑手实名申请与后台审核活动图
- **M2（需求发布与智能自动计价）**：
  10. `fig5_3_m2_usecase_pricing.png` —— M2 发单计价与规则管理用例图
  11. `fig5_4_m2_class_pricing.png` —— 计价引擎、快照冻结与托管流水类图
- **M3（顺路大厅抢单与履约状态机）**：
  12. `fig5_5_m3_state_order.png` —— 订单 9 状态与独立超时预警状态机图
  13. `fig5_6_m3_seq_grab.png` —— 防并发乐观锁抢单顺序图（含冲突 `409` 分支）
  14. `fig5_7_m3_activity_swimlane.png` —— 发单人/骑手/系统三方泳道全流程履约活动图
- **M4（异常超时监控与纠纷仲裁）**：
  15. `fig5_8_m4_activity_dispute.png` —— 超时预警、单次延时与纠纷仲裁活动图
  16. `fig5_9_m4_seq_arbitration.png` —— 管理员仲裁单事务（资金 + 保障金 + 信用分）顺序图
- **M5（校园接单热力与收益看板）**：
  17. `fig5_10_m5_usecase_dashboard.png` —— 校园热力与收益看板用例图
  18. `fig5_11_m5_seq_analytics.png` —— 多维聚合统计与零依赖看板渲染顺序图

---

## 四、Block 3 系统截图冻结剧本（`figures/screenshots/`，10 张）

> 采集前执行一次 `/api/demo/reset` 保证初始数据确定性；**正常履约结算**与**超时纠纷仲裁**采用两笔不同订单截图演示。

| 序号 | 文件名 | 演示角色 | 画面内容与验收要点 |
|---:|---|---|---|
| 1 | `shot_01_home_auth_switch.png` | 游客 / 发单同学 | 系统主界面与顶部演示身份一键切换条 + 一键重置按钮 |
| 2 | `shot_02_m1_runner_audit.png` | 平台管理员 | M1 骑手实名审核列表（含 `stu_li` 待审工单与通过/驳回操作）及信用分审计 |
| 3 | `shot_03_m2_create_quote.png` | 发单同学 (`stu_zhang`) | M2 发单表单与实时透明计价试算拆解（起步/异区/规格/加急） |
| 4 | `shot_04_m3_lobby_match.png` | 优质骑手 (`run_top`) | M3 顺路大厅按 `match_score` 排序卡片（展示 `100/60/30` 顺路标签，取件码隐藏） |
| 5 | `shot_05_m3_watermark_pickup.png` | 认证骑手 (`run_norm`) | 接单后取件码弹窗（可见明文取件码 + 叠加骑手学号姓名动态水印） |
| 6 | `shot_06_m3_verify_review.png` | 发单同学 (`stu_zhang`) | **正常订单**输入 4 位核验码签收并给出 5 星好评（显示结算明细与信用 `+1`） |
| 7 | `shot_07_m4_timeout_delay.png` | 认证骑手 / 管理员 | **异常订单**触发模拟超时预警标红（保留 `PICKED_UP` 原状态）及单次延时操作 |
| 8 | `shot_08_m4_dispute_arbitrate.png` | 平台管理员 (`admin01`) | M4 纠纷举证详情、骑手抗辩与管理员裁决弹窗（三账资金/信用预览） |
| 9 | `shot_09_m5_heatmap_dashboard.png` | 平台管理员 (`admin01`) | M5 校园热力与收益看板（路线热力矩阵、24h 趋势图、准时率、保障金池与排行榜） |
| 10 | `shot_10_qa_concurrency_test.png` | 开发者终端/测试面板 | `TC-01`～`TC-12` 自动化测试与 20 线程并发抢单压测全绿通过输出 |
