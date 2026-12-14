# 校园顺路跑腿与快递代取众包调度平台（校顺达 / CampusRelay）实施计划

> **项目定位**：《软件工程》半开放式课程设计（个人独立全栈开发、建模、文档与汇报交付，基于严格 Git 工作流协同并上传 GitHub 供小组成员拉取使用）  
> **文档版本**：`v0.1.0-skeleton`（Block 0 冻结基线）

---

## 一、项目概述与课设要求映射

### 1.1 系统名称与定位
- **系统名称**：校园顺路跑腿与快递代取众包调度平台（简称 **校顺达 / CampusRelay**）
- **核心目标**：解决高校驿站取件排队耗时、社交群找代取信息杂乱、口头计价扯皮、顺路运力浪费、取件码明文泄露及丢件无仲裁等痛点，打造“**发单智能计价 → 顺路大厅防并发抢单 → 取件码脱敏水印与核验履约 → 超时/纠纷仲裁 → 校园热力看板**”闭环。

### 1.2 对照《课程设计要求.docx》逐项映射

| 课设硬性要求 | 本项目落地方式 | 对应产出位置 |
|---|---|---|
| 自选软件系统（图书管理系统除外） | 校园顺路跑腿与快递代取众包调度平台 | `app/`、`design/` |
| 至少包含 4 个功能模块 | 设计并实现 **5 大核心功能模块（M1～M5）** | `app/modules/` |
| 可借助 AI 进行系统界面实现与演示 | 原生现代 Web SPA + 顶部演示身份一键切换条 | `app/static/` |
| 文档 1：需求分析 | 痛点调研、3 类角色需求、5 模块规格、非功能需求 | `deliverables/第XX组-课程设计文档.docx` 第 1 章 |
| 文档 2：可行性分析 | 技术、经济、操作、校园合规与风控四维论证 | 同上 第 2 章 |
| 文档 3：成员分工及进度计划 | **个人独立完成全部实现与产出**；文档保留 6 人分工模板，通过 `design/team_config.json` 统一注入组号与名单 | 同上 第 3 章 |
| 文档 4：总体设计（系统流程图、E-R 图、数据流图等） | 总体架构图、系统流程图、全局 E-R 图、7 张关系表、顶层/0 层/1 层 DFD | 同上 第 4 章、`figures/overview/` |
| 文档 5：详细设计（各功能模块内部：用例图、类图、顺序图、活动图等） | 覆盖 M1～M5 每个模块内部的用例图、类图、顺序图、活动图与状态机 | 同上 第 5 章、`figures/modules/` |
| 文档 6：代码实现每个功能模块（语言不限） | Python 3.12 标准库零依赖后端 + 原生 Web 前端 + 20 线程并发抢单压测 | 同上 第 6 章、`app/` |
| 文档 7：系统界面演示 | M1～M5 全流程高清界面截图与交互走查说明 | 同上 第 7 章、`figures/screenshots/` |
| 文档 8：系统开发的总结与认识 | 软工全流程实践总结、AI 辅助界面工程边界与后续演进 | 同上 第 8 章 |
| 汇报：6 人一组，每组汇报 8 分钟 | 16 页精炼答辩 PPT + 逐页 8 分钟计时讲稿，突出设计过程与建模图 | `deliverables/第XX组-课程设计报告.ppt(x)` |
| 提交命名规范 | `第xx组-课程设计文档.docx`、`第xx组-课程设计报告.ppt` | `deliverables/` |

### 1.3 执行与模板约定
- **单人分块推进**：所有编码、建模绘图、截图采集、文档撰写与 PPT 制作均由本人独立按块（Block 0 ～ Block 5）完成，不绑定具体自然日日期，每完成一块通过验收并合并 `main` 后打版本 Tag。
- **团队信息配置化**：文档第 3 章“成员分工及进度计划”与封面组号、成员姓名/学号后续集中维护在 `design/team_config.json`（初期可使用占位符），供组员拉取仓库后一键生成对应组号的最终文档与 PPT。

---

## 二、系统业务设计与核心规则基线

### 2.1 三类系统角色
1. **发单用户（学生 / 教职工）**：发起快递代取或顺路跑腿订单、查看透明计价明细、实时追踪状态、提供 4 位收货核验码完成签收、评价或提交纠纷维权。
2. **众包接单员（认证校园骑手）**：提交实名与学号资质审核、按“取件驿站 → 目标楼栋”顺路分筛选抢单、查看动态水印取件码、上传取件凭证与输入核验码送达、查看接单收益与信用等级。
3. **平台管理员（运营 / 仲裁员）**：审核骑手资质、配置动态计价与抽成规则、裁决超时与纠纷工单（资金划转 + 双向信用分奖惩）、查看校园热力与风控大盘。

### 2.2 五大功能模块规格（M1 ～ M5）

| 模块编号 | 模块名称 | 核心业务能力与边界 | 软工建模与测试亮点 |
|---|---|---|---|
| **M1** | **实名认证与双向信用分管理** | 校园账号注册/登录；骑手实名资质申请与管理员审核（待审→通过/驳回）；**双向信用分体系**（初始 85 分、满分 100 分）；阶梯接单权益控制 | 角色继承类图、资质审核活动图、信用分变动审计日志 |
| **M2** | **需求发布与智能自动计价** | 下单选择取件驿站、目标宿舍楼栋、包裹规格（小/中/大/超重）、期望送达时限与加急选项；规则化实时计价；生成 4 位收货核验码 | 计价引擎策略设计、后台规则可配置、前端实时试算 |
| **M3** | **顺路大厅抢单与履约状态机** | 基于驿站→楼栋重合度的顺路排序；**防并发抢单原子锁**；**取件码安全脱敏与学号水印**；严谨订单生命周期状态机与核验码签收 | 三方泳道活动图、防并发抢单顺序图、20 线程并发抢单压测 |
| **M4** | **异常超时监控与纠纷仲裁** | 自动检测超时订单标红预警（支持骑手在合理场景申请一次延时）；标准化纠纷举证与管理员仲裁闭环；自动触发资金赔付/退款与信用分奖惩 | 纠纷工单状态流转、仲裁原子事务顺序图 |
| **M5** | **校园接单热力与收益数据看板** | 驿站→宿舍区热门路线排行与热力分布、24 小时发单/完单趋势、全校准时率、骑手收益与信用榜、平台风险保障金池与抽成流水 | SQL 多维聚合查询、零依赖前端 SVG/Canvas 可视化看板 |

### 2.3 核心机制与业务规则

1. **透明阶梯计价公式（M2）**
   - 计算公式：`订单总价 = 起步价(¥2.0) + 跨区距离费 + 规格阶梯费 + 高峰/恶劣天气溢价 + 用户加急赏金`
   - 分账拆分：订单完成后按规则提取极小比例进入**平台风险保障金池**（及平台管理费），其余净收益实时计入骑手账户。
2. **双向信用分奖惩与接单上限（M1）**
   - **加分项**：按时送达 `+1` 分、发单人好评 `+1` 分（封顶 100 分）。
   - **扣分项**：无故取消已接订单 `-5` 分、无故超时送达 `-8` 分、破损/丢件/错拿裁定担责 `-20` 分；恶意虚假客诉扣发单人 `-10` 分。
   - **阶梯权益**：
     - `90～100 分`（优质骑手）：同时在途单上限 `3` 单，享受低平台抽成；
     - `80～89 分`（正常骑手）：同时在途单上限 `2` 单；
     - `70～79 分`（观察骑手）：同时在途单上限 `1` 单；
     - `< 60 分`：系统自动冻结接单权限，需申诉或学习恢复。
3. **防并发抢单机制（M3）**
   - 采用 **SQLite `BEGIN IMMEDIATE` 事务 + 订单乐观锁版本号 `version` 原子更新**，配合信用分门槛与在途单数上限校验：
     - 核心 SQL 条件：`WHERE id = ? AND status = 'PENDING' AND version = ?`，同时将 `status` 置为 `ACCEPTED`、`runner_id = ?`、`version = version + 1`。
     - 并发场景下仅首个抢单事务影响行数 `rowcount == 1` 成功，其余并发请求立即返回“手慢了，订单已被抢”，从数据库层杜绝超卖与重复接单。
4. **取件码安全防线与核验码签收（M3）**
   - **接单前隐藏**：大厅仅展示取件驿站、目的楼栋、规格与赏金，取件码完全隐藏。
   - **接单后水印脱敏**：仅对本单中标骑手开放查看，展示区叠加当前骑手学号与姓名动态水印，防恶意截屏扩散。
   - **完单自动销毁**：订单进入 `COMPLETED` 或 `CANCELLED` 后，敏感取件码字段自动脱敏/清零，仅保留不可逆操作审计摘要。
   - **4 位收货核验码**：下单自动生成，骑手送达后须由发单人提供核验码校验通过方能完成结算。
5. **完整订单状态机（M3 & M4）**
   - 主状态：`PENDING`（待接单）→ `ACCEPTED`（已接单待取件）→ `PICKED_UP`（已取件配送中）→ `DELIVERED`（已送达待核验）→ `COMPLETED`（已完成结算）
   - 异常与终态分支：`CANCELLED`（发单人未接单前取消 / 协商取消）、`TIMEOUT`（超时预警/转仲裁）、`DISPUTED`（纠纷冻结仲裁中）→ 仲裁后终态归档 `RESOLVED_REFUND`（退款/赔付结束）或 `RESOLVED_RELEASE`（放款结束）。
6. **纠纷仲裁闭环（M4）**
   - 发单人提交纠纷类型（丢件 / 破损 / 错拿 / 严重超时）及凭证 → 订单自动锁定结算进入 `DISPUTED` → 骑手补充取件照片/位置说明举证 → 管理员后台裁决（支持“全额退款+保障金赔付”“部分赔付”“驳回诉求并正常放款”）→ 单事务原子完成资金流水记录、双向信用分更新与工单闭环。

### 2.4 核心数据表规划（7 张表）

| 表名 | 英文标识 | 核心字段与设计约束 |
|---|---|---|
| 用户与骑手资质表 | `users` | `id`, `student_no`(唯一), `name`, `role`(user/runner/admin), `runner_status`, `credit_score`, `balance`, `preferred_route` |
| 校园点位与距离矩阵表 | `campus_locations` | `id`, `name`, `category`(station/dorm/teaching), `zone`, `x_coord`, `y_coord` |
| 计价与风控规则表 | `pricing_rules` | `id`, `base_fee`, `cross_zone_fee`, `size_fees_json`, `peak_fee`, `platform_rate`, `insurance_rate`, `updated_at` |
| 跑腿订单主表 | `orders` | `id`, `order_no`, `creator_id`, `runner_id`, `pickup_loc_id`, `drop_loc_id`, `package_size`, `pickup_code`, `verify_code`, `total_fee`, `runner_income`, `status`, `version`(乐观锁), `deadline_at`, `created_at` |
| 订单状态流转日志表 | `order_logs` | `id`, `order_id`, `operator_id`, `from_status`, `to_status`, `remark`, `created_at` |
| 纠纷仲裁工单表 | `disputes` | `id`, `order_id`, `claimant_id`, `reason_type`, `evidence_text`, `runner_reply`, `decision`, `payout_amount`, `status`, `resolved_by`, `created_at` |
| 信用分变动审计表 | `credit_logs` | `id`, `user_id`, `order_id`, `delta`, `score_after`, `reason`, `created_at` |

---

## 三、技术选型与目录规范

### 3.1 技术栈（零外部运行时依赖）
- **后端语言与服务**：Python 3.12 标准库（`http.server.ThreadingHTTPServer` + `sqlite3` + `json` + `hashlib` + `threading`），SQLite 开启 `WAL` 模式与 `PRAGMA foreign_keys = ON`。**优势**：组员从 GitHub 拉取仓库后，只需本机有标准 Python 3 即可一键启动，无需配置 MySQL、Redis 或虚拟环境。
- **前端界面**：原生现代 HTML5 / CSS3 / ES6 单页应用（无 Node/Webpack 构建门槛），内建顶部**“演示身份一键切换（发单同学 / 认证骑手 / 平台管理员）”**切换栏及零依赖 SVG/Canvas 校园热力可视化看板。
- **工程与文档生成工具链**（开发机运行 `scripts/` 时按需使用）：Python `matplotlib` / `Pillow`（300dpi 建模图与几何防重叠校验）、`python-docx`（排版规范 Word 报告）、LibreOffice + `pdftoppm`（文档/PPT 转图视觉质检）。

### 3.2 仓库目录树与职责边界

```text
campus-relay/                  # 独立 Git 仓库根目录（严格隔离于外层个人实验文件）
├── .gitignore                 # 忽略缓存、运行时 SQLite *.db、Office 锁文件、临时质检图
├── PLAN.md                    # 本文档：全局设计基线、分块计划与 Git 协作规范
├── app/                       # Block 1：完整可运行系统源码
│   ├── modules/               # M1～M5 后端业务模块与数据访问层
│   ├── static/                # 原生现代 Web SPA 前端页面、样式与看板可视化
│   ├── tests/                 # 端到端业务流测试与 20 线程并发抢单压测
│   └── data/                  # 运行时 SQLite 数据库存放位置（*.db 被 gitignore 忽略）
├── design/                    # 团队配置（team_config.json）、建模规格与文档/讲稿 Markdown
├── scripts/                   # 建模图绘制脚本、Word 文档构建脚本、PPT 构建与质检脚本
├── figures/                   # 全部高分辨率图片资产
│   ├── overview/              # 总体设计图（架构图、系统流程图、E-R 图、多级 DFD）
│   ├── modules/               # M1～M5 详细设计 UML 图（用例图、类图、顺序图、活动图）
│   └── screenshots/           # 系统真实运行界面高清截图
└── deliverables/              # 最终交付产物：第xx组-课程设计文档.docx 与 第xx组-课程设计报告.ppt(x)
```

> **仓库洁净原则**：严禁将外层目录中的个人实验一～三文件（`24021017-*`）或便携 Python 运行时（`tools/py312/`）提交进本仓库。

---

## 四、单人分块实施计划（Block 0 ～ Block 5）

本计划**仅按任务块切分，不绑定具体日历时间**；每一块在独立特性分支完成验证后合并至 `main` 并打里程碑 Tag。

| 分块 | 分支名称 | 核心任务与交付物 | 完成验收标准 | 里程碑 Tag |
|---|---|---|---|---|
| **Block 0**（已完成） | `main`（初始基线） | 搭建 `campus-relay/` 独立目录骨架、编写 `.gitignore` 与 `PLAN.md`、初始化严格 Git 仓库 | 目录完整、无多余源码、工作区 clean、`v0.1.0-skeleton` 已打标 | `v0.1.0-skeleton` |
| **Block 1** | `feat/block1-core-app` | 1. 落地 SQLite Schema 与校园站点/订单种子数据脚本；<br>2. 按 M1～M5 拆分实现后端 REST API 与事务逻辑（含乐观锁抢单与仲裁原子事务）；<br>3. 实现 Web SPA 前端（含角色一键切换条、取件码水印脱敏、热力看板）；<br>4. 编写 `start.bat` / `start.sh` 与自动化测试（含 20 线程并发抢单压测） | 全部单元测试与并发抢单测试 100% 通过（20 并发仅 1 人成功）；浏览器端到端跑通发单→抢单→取件→核验→仲裁→看板全流程 | `v0.2.0-app` |
| **Block 2** | `feat/block2-modeling` | 1. 编写 `design/` 建模规格与 `scripts/` 绘图脚本；<br>2. 生成总体设计图（系统架构图、系统流程图、E-R 图、顶层/0层/1层 DFD）；<br>3. 生成 M1～M5 模块内部详细设计 UML 图（用例图、类图、顺序图、活动图） | 全套 300dpi 图片中文无方块、几何自检无连线穿框/标签压盖；图内类名、表名、状态名与 Block 1 代码 100% 一致 | `v0.3.0-models` |
| **Block 3** | `feat/block3-screenshots` | 启动本地服务并加载演示数据，系统采集 M1～M5 关键页面与弹窗的高清截图至 `figures/screenshots/` | 截图清晰无遮挡、覆盖所有核心业务状态与角色视角，关键数字与演示剧本一致 | （随 Block 4 合入或打小版本） |
| **Block 4** | `feat/block4-report-docx` | 1. 维护 `design/team_config.json`（组号与 6 人占位配置）；<br>2. 编写 8 章完整 Markdown 正文（嵌入核心代码节选与并发压测实测数据）；<br>3. 构建 `deliverables/第XX组-课程设计文档.docx` | 覆盖课设全部 8 章要求；经 LibreOffice 转 PDF + `pdftoppm` 逐页抽检，无断表、孤行、错图或占位符遗漏 | `v0.4.0-docx` |
| **Block 5** | `feat/block5-presentation` | 1. 编写 8 分钟答辩讲稿；<br>2. 生成约 16 页 `deliverables/第XX组-课程设计报告.pptx`（并兼容导出 `.ppt`）；<br>3. 全仓终审与一键启动复核 | PPT 逐页渲染无溢出遮挡，讲稿计时控制在 7.5～8 分钟内，代码/文档/PPT 三者完全一致 | `v1.0.0-release` |

---

## 五、文档 8 章大纲与 8 分钟汇报 PPT 规划速查

### 5.1 课程设计文档 8 章结构
1. **第 1 章 需求分析**：高校快递代取痛点调研、3 类角色用例分析、M1～M5 功能规格表、并发与安全非功能需求。
2. **第 2 章 可行性分析**：技术可行性（标准库零依赖）、经济与部署可行性、操作可行性、校园合规与取件码风控分析。
3. **第 3 章 成员分工及进度计划**：6 人职责分工模板表 + 分阶段项目进度表（由 `team_config.json` 自动渲染）。
4. **第 4 章 总体设计**：系统三层架构图、**系统流程图**、**全局 E-R 图**、7 张数据库物理表设计、**顶层 DFD / 0 层 DFD / 核心履约 1 层 DFD**。
5. **第 5 章 详细设计（按 M1～M5 逐模块展开）**：系统总用例图 + M1～M5 模块内部**用例图、类图、顺序图、活动图**与状态机说明（重点刻画 M3 防并发抢单顺序图、三方泳道全流程活动图与 M4 仲裁原子事务）。
6. **第 6 章 代码实现**：M1～M5 关键模块代码实现解析（计价策略、乐观锁 SQL、水印脱敏、状态机校验、仲裁事务、SQL 热力聚合）+ 20 线程并发抢单压测结果。
7. **第 7 章 系统界面演示**：按“用户下单 → 骑手顺路抢单 → 水印取件与核验签收 → 超时/纠纷仲裁 → 校园热力看板”主线展示高清截图与界面说明。
8. **第 8 章 系统开发的总结与认识**：工程化建模与代码一致性体会、AI 辅助界面开发的效率与边界反思、后续扩展方向。

### 5.2 8 分钟答辩 PPT 结构（16 页控时）
- `0.5 min`（P1）：封面、题目定位与组员分工
- `1.0 min`（P2～P3）：校园痛点、需求拆解与可行性论证
- `1.5 min`（P4～P5）：总体架构、系统流程图、E-R 图与多级 DFD 精讲
- `2.5 min`（P6～P11）：M1～M5 模块组成、设计思路与核心 UML 图（重讲 M3 并发抢单顺序图、三方泳道活动图、M4 仲裁机制）
- `2.0 min`（P12～P14）：核心代码亮点、并发压测实证与现场系统演示衔接
- `0.5 min`（P15～P16）：开发总结、心得体会与致谢 Q&A

---

## 六、严格的 Git 工作流与 GitHub 团队拉取规范

### 6.1 分支管理规范
- `main`：**唯一受保护主干分支**，任何时刻必须保证可运行、文档与代码一致、无半成品代码。
  - **禁止直接在 `main` 上提交开发代码**（除 Block 0 初始化外）。
  - **禁止对 `main` 执行 `git push --force`**。
  - 所有特性块必须在独立分支完成测试/质检后，通过 `git merge --no-ff <branch>` 合并回 `main`（保留清晰的特性合并历史），随后立即打里程碑 Tag。
- **特性与维护分支命名**：
  - `feat/block1-core-app`、`feat/block2-modeling`、`feat/block3-screenshots`、`feat/block4-report-docx`、`feat/block5-presentation`
  - 修复分支：`fix/<issue-short-name>`
  - 小组成员完善信息分支：`docs/team-info`（组员拉取后填写自己姓名学号时使用）

### 6.2 提交信息规范（Conventional Commits）
格式：`<type>(<scope>): <subject>`（小写英文动词开头，祈使句，简明扼要，单次提交只做一件事）
- 允许的 `type`：
  - `feat`：新增业务模块、界面或接口（如 `feat(m3): implement optimistic lock order grabbing`）
  - `fix`：修复缺陷或并发/校验问题（如 `fix(m4): guard duplicate dispute submission`）
  - `docs`：文档正文、PLAN 或讲稿更新（如 `docs(report): complete chapter 4 architecture`）
  - `style` / `design`：建模图生成脚本或排版样式调整（如 `design(uml): add M3 sequence and activity diagrams`）
  - `test`：补充单元测试或并发压测（如 `test(concurrency): add 20-thread grab order stress test`）
  - `chore`：仓库配置、构建脚本、清理（如 `chore(init): initialize campus-relay directory skeleton and implementation plan`）
- **提交前强制自检**：执行 `git status` 与 `git diff --cached` 确认无运行时 `*.db`、临时截图、Office 锁文件（`~$*`）混入暂存区。

### 6.3 里程碑 Tag 策略
每次将分块 `--no-ff` 合并进 `main` 并验证通过后，立即创建附注标签（Annotated Tag）：
1. `v0.1.0-skeleton` —— Block 0 目录骨架与 `PLAN.md`
2. `v0.2.0-app` —— Block 1 完整系统源码与并发压测通过
3. `v0.3.0-models` —— Block 2 全套总体与详细建模图完成
4. `v0.4.0-docx` —— Block 4 课程设计 Word 文档质检通过
5. `v1.0.0-release` —— Block 5 答辩 PPT、讲稿与终审交付包全部就绪

### 6.4 首次上传 GitHub 操作指引
在 GitHub 创建空仓库（**不要**在网页端勾选生成 README / .gitignore，避免历史分叉）后，在 `d:\File\软件工程\campus-relay` 目录运行：

```powershell
git remote add origin https://github.com/<你的用户名>/campus-relay.git
git push -u origin main
git push origin --tags
```

### 6.5 小组其他成员拉取与协作指引
1. **首次克隆拉取**：
   ```powershell
   git clone https://github.com/<仓库所有者>/campus-relay.git
   cd campus-relay
   ```
2. **同步最新进度**：
   ```powershell
   git checkout main
   git pull --rebase origin main
   ```
3. **补充组号与成员名单 / 局部修改（建议新建分支）**：
   ```powershell
   git checkout -b docs/team-info
   # 修改 design/team_config.json 等文件并重新生成交付物后：
   git add -A
   git commit -m "docs(team): fill group number and member roster"
   git push -u origin docs/team-info
   ```
   然后在 GitHub 发起 Pull Request 合并至 `main`，确保 `main` 始终可追溯、无冲突。
