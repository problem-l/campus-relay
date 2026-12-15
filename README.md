# 校顺达（CampusRelay）—— 校园顺路跑腿与快递代取众包调度平台

《软件工程》半开放式课程设计项目仓库。本项目包含**完整可运行全栈系统源码（零外部运行时依赖）、全套总体与详细设计建模图资产、10 张界面截图、课程设计 Word 报告与汇报 PPT**。

---

## 核心功能模块（M1 ～ M5）

| 模块 | 名称 | 核心能力 |
|---|---|---|
| **M1** | 实名认证与双向信用分管理 | 正常注册/登录与演示身份一键切换双模式、骑手资质申请与后台审核、四档信用分接单权益控制与低信用发单约束 |
| **M2** | 需求发布与智能自动计价 | 校园驿站/楼栋选址、透明规则试算、**下单冻结 `pricing_snapshot_json` 计价快照**与托管扣款、自动生成 4 位核验码 |
| **M3** | 顺路大厅抢单与履约状态机 | 可解释顺路评分（`0～100`）排序、SQLite `BEGIN IMMEDIATE` + 乐观锁防并发抢单、取件码学号水印脱敏与完单销毁、核验签收与评价 |
| **M4** | 异常超时监控与纠纷仲裁 | 独立超时预警标记（保留原履约状态）、骑手单次延时（`+20` 分钟）、核验结算前纠纷冻结、管理员三账联动原子仲裁 |
| **M5** | 校园接单热力与收益数据看板 | 驿站→楼栋热门路线矩阵、24 小时发单/完单趋势、全校准时率、骑手收益榜、平台风险保障金池与资金流水明细 |

---

## 仓库目录与设计冻结文档索引

```text
campus-relay/
├── PLAN.md                        # 全局实施计划、分块里程碑与 Git 协作规范
├── README.md                      # 项目入口说明（本文件）
├── design/                        # Block 0.5 设计冻结规格文档与团队配置
│   ├── 01_domain_and_rules.md     # 9 状态订单状态机、计价快照、顺路评分、双向信用与脱敏规则
│   ├── 02_database_schema.md      # 10 张物理表规格、事务边界与演示数据剧本
│   ├── 03_api_and_auth.md         # 双轨认证、RBAC 权限矩阵与 REST API 契约
│   ├── 04_test_and_rtm.md         # 需求追踪矩阵 RTM、TC-01～TC-12 测试标准、18 图与 10 截图清单
│   ├── 05_api_payloads.md         # API 字段级请求/响应契约、结算口径与看板聚合定义
│   └── team_config.json           # 组号、6 人协作分工与进度配置模板
├── app/                           # 系统源码（Block 1 落地：modules / static / tests / data）
├── scripts/                       # 建模绘图、报告/PPT 构建与视觉质检脚本
│   ├── report/                    # 8 章报告正文 Markdown 分段
│   └── lib/                       # UML/DFD 渲染与 Word 排版自包含库
├── figures/                       # 总体设计图（overview）、详细 UML 图（modules）、界面截图（screenshots）
└── deliverables/                  # 最终交付物：第XX组-课程设计文档.docx、第XX组-课程设计报告.pptx
```

---

## 运行与测试说明

> 运行时零外部依赖：只需本机安装 **Python 3.12+** 即可启动服务与运行测试，无需 MySQL、Redis 或 Node.js 构建步骤。

1. **一键启动服务**（`app/start.bat` / `app/start.sh`）：
   - Windows：双击或在终端运行 `app\start.bat`（或 `python -m app.server`）
   - macOS / Linux：`bash app/start.sh`（或 `python3 -m app.server`）
   - 启动后浏览器访问默认地址（如 `http://127.0.0.1:8000`），系统自动初始化 SQLite（WAL 模式）并灌入演示剧本数据。
2. **演示模式与一键重置**：
   - 支持**正常注册登录**与**顶部演示身份一键切换**两种模式，后端统一走 Session Token 鉴权与资源级越权校验。
   - 点击界面顶部 **“重置演示数据”** 按钮（`POST /api/demo/reset`）可随时将数据库恢复为初始演示状态（包含待审核骑手、待抢单、配送中、超时预警、待仲裁纠纷及历史完单统计）。
   - 所有余额均为系统模拟余额，实名信息与取件码均为虚构演示数据。
3. **运行自动化测试与 20 线程并发压测**：
   ```powershell
   python -m unittest discover -s app/tests -p "test_*.py" -v
   ```

---

## Word 报告、PPT 生成与组员协作说明

1. **填写组号与组员信息**：
   ```powershell
   git checkout main
   git pull --rebase origin main
   git checkout -b docs/team-info
   ```
   编辑 [`design/team_config.json`](design/team_config.json)，将 `group_no` 替换为实际组号，并补全 6 位组员的学号、姓名与分工贡献。
2. **安装构建依赖并重新生成 Word/PPT**（仅重新生成图表与交付文档时需要；应用运行时仍零外部依赖）：
   ```powershell
   pip install -r scripts/requirements-dev.txt
   python scripts/build_report.py
   python scripts/build_ppt.py
   ```
   生成产物将输出至 `deliverables/第<组号>组-课程设计文档.docx` 与 `deliverables/第<组号>组-课程设计报告.pptx`。报告正文按章拆分为 `scripts/report/part1_requirements.md`～`part4_demo_summary.md`，图/表使用 `[图|…]`、`[表|…]` 标记；建模图重建脚本见 `scripts/build_*_figures.py`。
