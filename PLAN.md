# 校园顺路跑腿与快递代取众包调度平台（校顺达 / CampusRelay）实施计划

> **项目定位**：《软件工程》半开放式课程设计（个人独立全栈开发、建模、自动化测试与 Word 报告交付，基于严格 Git 工作流协同并上传 GitHub 供小组成员拉取协作）  
> **交付范围声明**：本项目交付**可运行全栈系统源码、全套建模图资产、10 张界面截图、Word 课程设计文档（`deliverables/第XX组-课程设计文档.docx`）与课程设计汇报 PPT（`deliverables/第XX组-课程设计报告.pptx`，按用户新增要求）**。  
> **文档版本**：`v1.0.1-release`（Block 1～4 已完成，封面组长信息完善）

---

## 一、项目概述与课设要求映射

### 1.1 系统名称与定位
- **系统名称**：校园顺路跑腿与快递代取众包调度平台（简称 **校顺达 / CampusRelay**）
- **核心目标**：解决高校驿站取件排队耗时、社交群找代取信息杂乱、口头计价扯皮、顺路运力浪费、取件码明文泄露及丢件无仲裁等痛点，打造“**发单智能计价与托管 → 顺路评分大厅与防并发抢单 → 取件码脱敏水印与核验签收 → 独立超时预警与纠纷仲裁 → 校园热力与资金看板**”闭环。

### 1.2 对照《课程设计要求.docx》逐项映射

| 课设要求 | 本项目落地方式 | 对应产出位置 |
|---|---|---|
| 自选软件系统（图书管理系统除外） | 校园顺路跑腿与快递代取众包调度平台 | `app/`、`design/` |
| 至少包含 4 个功能模块 | 设计并实现 **5 大核心功能模块（M1～M5）** | `app/modules/` |
| 可借助 AI 进行系统界面实现与演示 | 原生现代 Web SPA + 正常登录/演示身份一键切换双模式 | `app/static/` |
| 文档 1：需求分析 | 痛点调研、3 类角色需求、5 模块规格（`FR-01`～`FR-10`）、非功能需求 | `deliverables/第XX组-课程设计文档.docx` 第 1 章 |
| 文档 2：可行性分析 | 技术、经济、操作、校园合规与风控四维论证 | 同上 第 2 章 |
| 文档 3：成员分工及进度计划 | **系统实现由组长独立完成**；按实际 6 人协作（调研、测试、建模复核、文档校对等）配置在 `design/team_config.json` | 同上 第 3 章 |
| 文档 4：总体设计（系统流程图、E-R 图、数据流图等） | 三层架构图、系统流程图、10 张表全局 E-R 图、顶层/0 层/1 层 DFD（共 6 张总体图） | 同上 第 4 章、`figures/overview/` |
| 文档 5：详细设计（各功能模块内部：用例图、类图、顺序图、活动图等） | 系统总用例图 + M1～M5 模块内部用例图、类图、顺序图、活动图与状态机（共 12 张详细图） | 同上 第 5 章、`figures/modules/` |
| 文档 6：代码实现每个功能模块（语言不限） | Python 3.12+ 标准库零依赖后端 + 原生 Web 前端 + `TC-01`～`TC-12` 测试与 20 线程并发压测 + RTM 追踪 | 同上 第 6 章、`app/` |
| 文档 7：系统界面演示 | M1～M5 全流程高清界面截图（10 张固定剧本）与交互走查说明 | 同上 第 7 章、`figures/screenshots/` |
| 文档 8：系统开发的总结与认识 | 软工全流程实践总结、AI 辅助界面工程边界与后续演进 | 同上 第 8 章 |
| 汇报与 PPT | **交付 16:9 汇报 PPT（15 页，含讲稿备注）**；Word 报告为 8 章完整版 | `deliverables/第XX组-课程设计报告.pptx` |
| 提交命名规范 | `deliverables/第XX组-课程设计文档.docx`（由 `team_config.json` 注入组号） | `deliverables/` |

### 1.3 执行与模板约定
- **单人分块推进**：所有编码、建模绘图、自动化测试、截图采集与 Word 文档构建均按块（Block 0 ～ Block 4）推进，不绑定具体自然日日期，每完成一块通过验收并合并 `main` 后打版本 Tag。
- **设计冻结先行**：所有编码与建模严格以 `design/01_domain_and_rules.md`、`design/02_database_schema.md`、`design/03_api_and_auth.md`、`design/04_test_and_rtm.md` 冻结基线为准，严禁文档与代码各自演变。
- **团队信息配置化**：组号、6 位组员的真实协作分工（编码实现、需求调研、测试验收、建模复核、文档校对等）及阶段记录维护在 `design/team_config.json`，供拉取仓库后一键注入 Word 文档第 3 章与封面。

---

## 二、系统业务设计与核心规则基线

> 以下核心规则已在 Block 0.5 完整冻结，详细字段、接口与合法迁移矩阵见 `design/01~04_*.md`。

### 2.1 三类系统角色
1. **发单用户（学生 / 教职工）**：发起快递代取或顺路跑腿订单、查看透明计价与分账明细、托管订单金额、实时追踪状态、提供 4 位收货核验码完成签收、评价（`reviews`）或提交纠纷维权。
2. **众包接单员（认证校园骑手）**：提交实名与学号资质审核（`runner_applications`）、按“顺路评分 + 收益”筛选大厅抢单、查看动态水印取件码、上传取件凭证与输入核验码送达、申请单次延时、查看接单收益与信用等级。
3. **平台管理员（运营 / 仲裁员）**：审核骑手资质、配置动态计价与抽成规则、裁决超时预警与纠纷工单（资金划转 + 双向信用分奖惩）、查看校园热力与保障金流水大盘。

### 2.2 五大功能模块规格（M1 ～ M5）

| 模块编号 | 模块名称 | 核心业务能力与边界 | 软工建模与测试亮点 |
|---|---|---|---|
| **M1** | **实名认证与双向信用分管理** | 正常注册/登录 + 演示一键切换双模式；骑手实名申请与管理员审核；**双向信用分体系**（初始 85 分、`0～100`）；四档阶梯接单权益与低信用约束 | 角色继承类图、资质审核活动图、信用边界测试（`TC-01`～`TC-03`） |
| **M2** | **需求发布与智能自动计价** | 下单选择取件驿站、目的楼栋、包裹规格、送达时限与加急赏金；透明规则化试算；**下单冻结 `pricing_snapshot_json` 计价快照**与托管扣款；生成 4 位核验码 | 计价策略类图、规则改价快照隔离测试（`TC-04`） |
| **M3** | **顺路大厅抢单与履约状态机** | 可解释顺路评分（`0～100` 分）排序；**SQLite `BEGIN IMMEDIATE` + 乐观锁 `version` 防并发抢单**；**取件码脱敏水印与完单销毁**；9 状态订单状态机与核验码签收评价 | 三方泳道活动图、并发抢单顺序图、20 线程压测（`TC-05`～`TC-09`） |
| **M4** | **异常超时监控与纠纷仲裁** | **超时作为独立预警标记（保留原履约状态）**；骑手合理场景单次延时（`+20` 分钟）；核验结算前发起纠纷冻结；管理员三类裁决单事务原子联动资金与信用分 | 仲裁活动图与原子事务顺序图、三账平衡测试（`TC-10`～`TC-11`） |
| **M5** | **校园接单热力与收益数据看板** | 驿站→楼栋热门路线矩阵、24 小时发单/完单趋势、全校准时率、骑手收益与信用榜、平台风险保障金池与 `fund_transactions` 流水明细 | 多维聚合统计、零依赖 SVG/Canvas 可视化看板（`TC-12`） |

### 2.3 冻结核心业务规则摘要（详见 `design/01_domain_and_rules.md`）

1. **完整订单状态机（9 状态 + 独立超时预警）**
   - 正常主链路：`PENDING`（待接单）→ `ACCEPTED`（已接单待取件）→ `PICKED_UP`（配送中）→ `DELIVERED`（已送达待核验）→ `COMPLETED`（已完成结算）。
   - 分支与终态：`PENDING → CANCELLED`（发单人取消并全额退还托管金）；`ACCEPTED → PENDING`（骑手无故弃单释放回大厅并扣 `-5` 分）；`ACCEPTED / PICKED_UP / DELIVERED → DISPUTED`（核验结算前允许发起纠纷冻结）→ 管理员仲裁终态 `RESOLVED_REFUND`（退款/赔付结案）或 `RESOLVED_RELEASE`（放款结案）。
   - **独立超时预警**：当 `now > deadline_at` 且状态属于 `{ACCEPTED, PICKED_UP, DELIVERED}` 时展示超时预警标记，**不覆盖订单原始履约状态**；已结算（`COMPLETED`）订单暂不支持售后追偿；正常履约与纠纷仲裁使用两笔独立订单演示。
2. **透明计价与快照冻结（M2）**
   - 计算公式：`total_fee = 起步价 + 异区距离费 + 规格阶梯费 + 高峰溢价 + 加急赏金`。
   - 下单时冻结 `pricing_snapshot_json` 存入 `orders`，确保管理员修改 `pricing_rules` 后历史订单金额与结算比例保持不变。
3. **可解释顺路推荐评分（M3）**
   - `match_score = 取件驿站匹配(40) + 目的楼栋匹配(30) + 目的区域匹配(20) + 配送时窗适配(10)`（可叠加，满分 100 分），大厅按 `match_score DESC, total_fee DESC, created_at ASC` 排序并展示命中标签。
4. **双向信用分体系与四档接单上限（M1）**
   - 初始 85 分，范围 `[0, 100]`：
     - `90～100 分`（优质骑手）：同时在途上限 **3 单**，平台抽成 `2%`；
     - `80～89 分`（正常骑手）：同时在途上限 **2 单**，平台抽成 `5%`；
     - `60～79 分`（观察骑手）：同时在途上限 **1 单**，平台抽成 `5%`；
     - `0～59 分`（冻结禁接）：**禁止接单**。
   - **发单人低信用约束**：`< 60 分` 限制同时在途未完结订单最多 1 单，发起纠纷须填写 ≥20 字举证并标红提示。
   - **硬性不变量**：禁止抢自己发布的订单、禁止未认证骑手接单、禁止重复评价、禁止重复结算、禁止重复纠纷或重复仲裁。
5. **双轨认证与演示友好机制**
   - **正常模式**：注册/登录 + PBKDF2 加盐密码校验 + `X-Session-Token` 会话鉴权。
   - **演示模式**：顶部一键切换仅切换预置虚拟演示账号（`is_demo = 1`），底层签发同构 Token 且严格执行服务端 RBAC 与资源级越权校验（非相关方读取订单隐藏明文取件码）。
   - **演示辅助**：支持**一键重置演示数据**（`/api/demo/reset`）与**模拟超时预警**（`/api/demo/orders/{id}/simulate-timeout`）。

### 2.4 核心数据表规划（10 张表，详见 `design/02_database_schema.md`）

| 序号 | 表名 | 英文标识 | 核心字段与设计约束 |
|---|---|---|---|
| 1 | 用户与账户表 | `users` | `id`, `student_no`(唯一), `name`, `password_hash`, `role`, `runner_status`, `credit_score`, `balance`, `preferred_pickup_id`, `preferred_drop_id`, `is_demo` |
| 2 | 骑手资质审核表 | `runner_applications` | `id`, `user_id`, `real_name`, `id_card_masked`, `apply_note`, `status`(PENDING/APPROVED/REJECTED), `reject_reason`, `reviewed_by`, `reviewed_at` |
| 3 | 校园点位与区域表 | `campus_locations` | `id`, `name`, `category`(station/dorm/teaching), `zone`, `x_coord`, `y_coord` |
| 4 | 计价与风控规则表 | `pricing_rules` | `id`, `base_fee`, `cross_zone_fee`, `size_fees_json`, `peak_fee`, `platform_rate`, `high_credit_platform_rate`, `insurance_rate`, `updated_at` |
| 5 | 跑腿订单主表 | `orders` | `id`, `order_no`, `creator_id`, `runner_id`, `pickup_loc_id`, `drop_loc_id`, `package_size`, `pickup_code`, `pickup_code_masked`, `verify_code`, `total_fee`, `platform_fee`, `insurance_fee`, `runner_income`, `pricing_snapshot_json`, `status`, `version`, `delay_count`, `pickup_proof`, `deadline_at`, `accepted_at`, `picked_up_at`, `delivered_at`, `completed_at` |
| 6 | 订单状态流转日志表 | `order_logs` | `id`, `order_id`, `operator_id`, `action`, `from_status`, `to_status`, `remark`, `created_at` |
| 7 | 资金与保障金流水表 | `fund_transactions` | `id`, `order_id`, `user_id`, `account_scope`(user/runner/escrow/platform/insurance), `tx_type`, `amount`, `balance_after`, `remark`, `created_at` |
| 8 | 纠纷仲裁工单表 | `disputes` | `id`, `order_id`(唯一), `claimant_id`, `reason_type`, `evidence_text`, `runner_reply`, `decision`, `payout_amount`, `status`, `resolved_by`, `resolved_at` |
| 9 | 订单评价表 | `reviews` | `id`, `order_id`(唯一), `reviewer_id`, `target_user_id`, `rating`(1～5), `comment`, `credit_delta`, `created_at` |
| 10 | 信用分变动审计表 | `credit_logs` | `id`, `user_id`, `order_id`, `delta`, `score_after`, `reason`, `created_at` |

---

## 三、技术选型与目录规范

### 3.1 技术栈与工具链约定
- **后端服务（零外部运行时依赖）**：Python 3.12+ 标准库（`http.server.ThreadingHTTPServer` + `sqlite3` + `json` + `hashlib` + `threading`），SQLite 开启 `WAL` 模式、`PRAGMA foreign_keys = ON` 与 `busy_timeout = 5000`。
- **前端界面**：原生现代 HTML5 / CSS3 / ES6 单页应用（无 Node/Webpack 构建门槛），内建顶部**“演示身份一键切换 + 一键重置演示数据”**控制条、实时计价试算、骑手取件码学号水印遮罩、零依赖 SVG/Canvas 校园热力可视化看板。
- **建模与报告构建工具链（`scripts/` 自包含）**：
  - 将外层前期实验沉淀的 `uml_render.py`、`uml_dyn.py`、`check_docx.py`、`report_style.py` 精简移植至 `campus-relay/scripts/lib/`，彻底解耦外层父目录。
  - 在 `scripts/requirements-dev.txt` 中声明构建依赖：`matplotlib`、`Pillow`、`python-docx`（无需 `python-pptx`）。
  - 文档视觉质检脚本须自动探测 Windows 默认安装的 LibreOffice（如 `C:\Program Files\LibreOffice\program\soffice.exe`）与 `pdftoppm`，不强依赖 `soffice` 位于系统 `PATH` 中。

### 3.2 仓库目录树与职责边界

```text
campus-relay/                  # 独立 Git 仓库根目录（严格隔离于外层个人实验文件）
├── .gitignore                 # 忽略缓存、运行时 SQLite *.db、Office 锁文件、临时质检图
├── README.md                  # 仓库入口说明：一键启动、测试命令与 Word 报告生成指引
├── PLAN.md                    # 本文档：全局设计基线、分块计划与 Git 协作规范
├── app/                       # Block 1（1A～1E）：完整可运行系统源码
│   ├── modules/               # M1～M5 后端业务模块、事务层与认证鉴权
│   ├── static/                # 原生现代 Web SPA 前端页面、样式与看板可视化
│   ├── tests/                 # 自动化测试套件（TC-01～TC-12）与 20 线程并发抢单压测
│   └── data/                  # 运行时 SQLite 数据库存放位置（*.db 被 gitignore 忽略）
├── design/                    # Block 0.5 冻结规格文档与团队信息配置
│   ├── 01_domain_and_rules.md # 状态机、计价快照、顺路评分、双向信用分与水印脱敏规则
│   ├── 02_database_schema.md  # 10 张表 DDL 规格、事务边界与种子演示剧本
│   ├── 03_api_and_auth.md     # 双轨认证、RBAC 权限矩阵与 REST API 契约
│   ├── 04_test_and_rtm.md     # RTM 需求追踪矩阵、TC-01～TC-12 验收标准、18 图与 10 截图清单
│   └── team_config.json       # 组号与 6 人实际分工/进度配置模板
├── scripts/                   # 建模绘图脚本、Word 文档构建脚本与质检脚本
│   ├── lib/                   # 自包含移植的 UML 渲染与文档样式检查库
│   └── requirements-dev.txt   # 仅开发机构建图表与 Word 文档所需的 Python 依赖
├── figures/                   # 全部高分辨率图片资产（见 design/04_test_and_rtm.md 清单）
│   ├── overview/              # 总体设计图 6 张
│   ├── modules/               # M1～M5 详细设计 UML 图 12 张
│   └── screenshots/           # 系统真实运行界面高清截图 10 张
└── deliverables/              # 最终交付产物：第XX组-课程设计文档.docx
```

> **仓库洁净原则**：严禁将外层目录中的个人实验一～三文件（`24021017-*`）或便携 Python 运行时（`tools/py312/`）提交进本仓库。

---

## 四、分块实施计划（Block 0 ～ Block 4）

本计划**仅按任务块切分，不绑定具体日历时间**；每一大块在独立特性分支完成验证后通过 `git merge --no-ff` 合并至 `main` 并打里程碑 Tag。

| 分块 | 分支名称 | 核心任务与交付物 | 完成验收标准 | 里程碑 Tag |
|---|---|---|---|---|
| **Block 0**（已完成） | `main`（初始基线） | 搭建 `campus-relay/` 独立目录骨架、编写 `.gitignore` 与 `PLAN.md`、初始化 Git 仓库并推送 GitHub | 目录完整、工作区 clean、`v0.1.0-skeleton` 已打标 | `v0.1.0-skeleton` |
| **Block 0.5**（已完成） | `docs/block0.5-design-freeze` | 冻结状态机、10 张表、双轨权限、REST API、顺路评分、RTM、12 项测试用例、18 张建模图与 10 张截图清单；更新 `PLAN.md`、新增 `README.md` 与 `design/team_config.json` | 全套设计文档交叉字段 100% 一致，无状态机与表结构矛盾 | `v0.1.5-design-freeze` |
| **Block 1**（拆分为 1A～1E 渐进提交） | `feat/block1-core-app` | **1A**：10 表建库、确定性演示剧本与一键重置、双轨认证、M1 审核与信用分；<br>**1B**：M2 计价试算与快照冻结、M3 顺路评分与乐观锁并发抢单；<br>**1C**：M3 履约签收/取件码销毁/评价、M4 独立超时预警/模拟超时/单次延时/仲裁原子事务、M5 看板多维聚合；<br>**1D**：Web SPA 前端与 SVG/Canvas 热力看板；<br>**1E**：`TC-01`～`TC-12` 自动化测试（含 20 线程压测）与 `start.bat`/`start.sh` | `TC-01`～`TC-12` 全通过（20 并发抢单严格 1 胜 19 `409`）；浏览器端到端跑通正常履约（订单 A）与超时/仲裁（订单 B）两套流程 | `v0.2.0-app` |
| **Block 2**（已完成） | `feat/block2-modeling` | 移植自包含 `scripts/lib/`；编写脚本并生成 **6 张总体设计图**与 **12 张 M1～M5 详细设计图**（清单见 `design/04_test_and_rtm.md`） | 18 张 300dpi 图片中文无方块、几何自检无连线穿框/标签压盖；类名、表名、状态名与 Block 1 代码 100% 一致 | `v0.3.0-models` |
| **Block 3**（已完成） | `feat/block3-screenshots` | 重置演示数据库并启动本地服务，按 `shot_01`～`shot_10` 固定剧本采集高清界面截图至 `figures/screenshots/` | 10 张截图清晰无遮挡、覆盖双订单演示主线与全部核心角色视角，关键数字与演示剧本一致 | `v0.3.1-screenshots` |
| **Block 4**（已完成） | `feat/block4-report-docx` | 完善 8 章完整 Markdown 正文（第 6 章末尾含“6.6 软件测试与质量保证”及 RTM 表，第 3 章由 `team_config.json` 注入）；构建并质检 Word 报告与汇报 PPT | 覆盖课设全部 8 章要求；Word 经 LibreOffice + `pdftoppm` 转图逐页抽检无断表、孤行、错图或占位符遗漏；PPT 16:9 可放映 | `v1.0.0-release` |

---

## 五、课程设计文档 8 章大纲

1. **第 1 章 需求分析**：高校快递代取痛点调研、3 类角色用例分析、M1～M5 功能需求编号规格（`FR-01`～`FR-10`）、并发/脱敏/事务一致性非功能需求。
2. **第 2 章 可行性分析**：技术可行性（Python 标准库零依赖）、经济与部署可行性、操作可行性（双轨演示模式）、校园合规与取件码风控分析。
3. **第 3 章 成员分工及进度计划**：6 人真实协作分工表（明确系统编码实现由组长主责，其余成员分工调研、测试、建模复核与文档校对）+ Block 0～Block 4 阶段进度记录表（由 `design/team_config.json` 自动渲染）。
4. **第 4 章 总体设计**：系统三层架构图（`fig4_1`）、系统总流程图（`fig4_2`）、10 表全局 E-R 图（`fig4_3`）、10 张数据库物理表设计明细、顶层/0 层/1 层 DFD（`fig4_4`～`fig4_6`）。
5. **第 5 章 详细设计（按 M1～M5 逐模块展开）**：系统总用例图（`fig5_0`）+ M1～M5 各模块内部用例图、类图、顺序图、活动图与 9 状态订单状态机图（`fig5_1`～`fig5_11`），重点精讲 M3 乐观锁并发抢单、三方泳道履约、M4 独立超时预警与仲裁原子事务。
6. **第 6 章 代码实现与测试验证**：
   - `6.1～6.5`：M1～M5 核心代码实现解析（双轨认证与信用档位、计价快照冻结、顺路评分与乐观锁 SQL、水印脱敏与核验销毁、仲裁三账联动事务、看板 SQL 聚合）。
   - `6.6` **软件测试与质量保证**：`TC-01`～`TC-12` 测试用例设计表、20 线程并发抢单压测实测数据与输出摘录、全系统**需求追踪矩阵（RTM）**。
7. **第 7 章 系统界面演示**：按“用户下单 → 骑手顺路抢单与水印取件 → 核验签收与评价（正常订单）→ 模拟超时/单次延时与纠纷仲裁（异常订单）→ 校园热力与保障金看板”主线展示 `shot_01`～`shot_10` 高清截图与操作说明。
8. **第 8 章 系统开发的总结与认识**：先冻结设计再分块实现的工程化体会、AI 辅助界面工程的边界反思、可演进方向（真实校内统一身份认证、实时地图轨迹等）。

---

## 六、严格的 Git 工作流与 GitHub 团队拉取规范

### 6.1 分支管理规范
- `main`：**唯一受保护主干分支**，任何时刻必须保证可运行、文档与代码一致、无半成品代码。
  - **禁止直接在 `main` 上提交开发代码**（除 Block 0 初始化外）。
  - **禁止对 `main` 执行 `git push --force`**。
  - 所有特性块必须在独立分支完成测试/质检后，通过 `git merge --no-ff <branch>` 合并回 `main`（保留清晰的特性合并历史），随后立即打里程碑 Tag。
- **特性与维护分支命名**：
  - `docs/block0.5-design-freeze`、`feat/block1-core-app`、`feat/block2-modeling`、`feat/block3-screenshots`、`feat/block4-report-docx`
  - 修复分支：`fix/<issue-short-name>`
  - 小组成员完善信息分支：`docs/team-info`（组员拉取后填写自己姓名学号与重新生成 Word 文档时使用）

### 6.2 提交信息规范（Conventional Commits）
格式：`<type>(<scope>): <subject>`（小写英文动词开头，祈使句，简明扼要，单次提交只做一件事）
- 允许的 `type`：`feat`、`fix`、`docs`、`design`、`test`、`chore`。
- **提交前强制自检**：执行 `git status` 与 `git diff --cached` 确认无运行时 `*.db`、临时质检图、Office 锁文件（`~$*`）混入暂存区。

### 6.3 里程碑 Tag 策略
每次将分块 `--no-ff` 合并进 `main` 并验证通过后，立即创建附注标签（Annotated Tag）：
1. `v0.1.0-skeleton` —— Block 0 目录骨架与 `PLAN.md`（已打标）
2. `v0.1.5-design-freeze` —— Block 0.5 设计冻结基线（规则/10 表/API/RTM/清单）
3. `v0.2.0-app` —— Block 1 完整系统源码与 `TC-01`～`TC-12` 全部测试通过
4. `v0.3.0-models` —— Block 2 全套 18 张总体与详细建模图完成
5. `v0.3.1-screenshots` —— Block 3 10 张标准界面演示截图采集完成
6. `v1.0.0-release` —— Block 4 课程设计 Word 文档与 PPT 质检通过、终审发布
7. `v1.0.1-release` —— 完善封面组长姓名并重新生成 Word/PPT（组号与组员 2～6 仍待填）

### 6.4 小组成员拉取与协作指引
1. **同步最新进度**：
   ```powershell
   git checkout main
   git pull --rebase origin main
   ```
2. **补充组号与成员名单并重新生成 Word 文档**：
   ```powershell
   git checkout -b docs/team-info
   # 编辑 design/team_config.json 后运行 Block 4 文档构建脚本
   git add design/team_config.json deliverables/
   git commit -m "docs(team): fill group number and member roster"
   git push -u origin docs/team-info
   ```
   然后在 GitHub 发起 Pull Request 合并至 `main`。
