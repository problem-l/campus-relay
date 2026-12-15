# 第6章 代码实现与测试验证

本章对应课程设计“代码实现每个功能模块”的要求。实现严格以第 5 章详细设计与 `design/01`～`05` 冻结规格为准：后端按 M1～M5 拆分业务模块，前端为原生单页应用，测试用标准库 `unittest` 组织。下面先说明工程结构与关键技术决策，再按模块解析与源码一一对应的实现要点，最后给出 TC-01～TC-12 用例、实际运行结果和需求追踪矩阵。除特别说明外，文中代码均为 3～6 行的关键片段，测试数字均取自仓库内实际执行输出。

## 6.1 工程结构与技术栈

系统是“零外部运行时依赖”的：后端只使用 Python 标准库（`http.server`、`sqlite3`、`json`、`hashlib`、`secrets`、`threading`），不需要 Flask、Django 或 ORM；前端直接由浏览器加载原生 HTML5/CSS3/ES6，不经 Node 或 Webpack 构建；部署只需 Python 3.12+。目录职责清晰：`app/server.py` 是 HTTP 层，用“正则路径 + HTTP 方法 → 处理函数”的路由表分发请求，统一返回 `{ok, data}` 或 `{ok, error}` 信封，并负责静态资源托管与 `create_http_server` 工厂；`app/config.py` 存放常量、9 个订单状态与信用档位规则；`app/db.py` 定义 10 张表、索引、连接与事务；`app/auth.py` 提供口令哈希、会话、鉴权与脱敏工具；`app/modules/` 是 M1～M5 业务模块及公共的 `ledger.py`、`orders_common.py`；`app/seed.py` 生成确定性演示数据；`app/static/` 为 1 个 HTML、1 个 CSS、5 个核心 JS 与 `views/` 下 13 个视图模块组成的单页前端；`app/tests/` 有 5 个 `test_*.py` 测试文件，以及定义两个测试基类的 `helpers.py` 与 `http_helpers.py`。HTTP 处理函数只做参数转发，业务规则全部下沉到模块，同一套规则因此可被 HTTP 级测试和模块级测试共同复用。

并发与持久化是最关键的两个工程决策。服务使用 `ThreadingHTTPServer`（`daemon_threads`，`request_queue_size=128`），所有线程共享一个受 `threading.Lock` 保护的 `SessionStore`，但 SQLite 连接绝不跨线程复用：`_handle_api` 每个请求调用 `open_db` 新开连接，并在 `finally` 中关闭。`open_db` 设置 `isolation_level=None`（关闭 Python 隐式事务）、`timeout=5.0` 与 `check_same_thread=False`，执行 `PRAGMA foreign_keys=ON` 和 `busy_timeout=5000`；`init_schema` 切换 WAL 日志模式并创建 10 张表与 5 个索引。所有写操作通过 `immediate_tx` 以 `BEGIN IMMEDIATE` 开启、成功提交、异常回滚，既避免读锁升级为写锁时的失败，也为 M3 并发抢单提供了串行化基础。静态文件解析会校验目标路径位于 `app/static` 内，防止目录穿越。

## 6.2 M1 双轨认证、骑手审核与信用分实现

双轨认证由 `app/auth.py` 与 M1 模块共同实现。`hash_password` 使用 `secrets.token_hex(16)` 生成随机盐，以 PBKDF2-HMAC-SHA256 迭代 100 000 次派生摘要，按 `pbkdf2_sha256$迭代数$盐$摘要` 存储；`verify_password` 复用存储的迭代数与盐重算，并用 `hmac.compare_digest` 做常量时间比较。登录或注册成功后签发 `secrets.token_urlsafe(32)` 令牌，保存在 `SessionStore` 的字典中，前端通过 `X-Session-Token` 请求头携带；`authenticate_request` 每次请求都重新读取 `users` 行，确保余额、信用分和角色的变化即时生效。

```
salt = secrets.token_hex(16)
digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                             salt.encode("utf-8"), PBKDF2_ITERATIONS).hex()
return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"
```

演示模式只改变“拿令牌的方式”，不降低校验强度：`demo-switch` 仅对 `is_demo=1` 的账号签发同构令牌，目标不是演示账号时返回 403 `DEMO_ONLY_SWITCH`；切换后仍需通过全部 RBAC 与资源级校验，前端顶部的演示身份条只是入口。RBAC 由 `require_admin`、`require_approved_runner` 强制，资源级权限（只能取消自己的订单、只能评价自己的完单、只有中标骑手能弃单/延时/回复等）在业务函数内逐项判断，不依赖前端隐藏按钮。

骑手资质流程为：提交申请写入 `runner_applications` 并同步 `users.runner_status='PENDING'`；管理员审核在单个事务中同时更新工单与用户状态，重复审核返回 409，被驳回者才可重新提交。信用分由 `get_credit_tier` 划分为四档（表 6-1）；`apply_credit_change` 在调用方的事务内把分数截断到 `[0, 100]`，更新 `users` 并写入 `credit_logs`（记录实际发生的 delta 与 `score_after`），使“当前信用分 = 初始分 + 日志累计变动”成为可审计的不变量。发单人信用分低于 60 时，同时未完结订单被限制为 1 笔，发起纠纷的举证不足 20 字符返回 400 `EVIDENCE_TOO_SHORT`。

[表|表 6-1 骑手信用分四档接单权益与抽成费率]
| 信用分区间 | 等级 | 同时在途上限 | 平台抽成 |
|---|---|---|---|
| 90～100 | 优质骑手 | 3 单 | 2% |
| 80～89 | 正常骑手 | 2 单 | 5% |
| 60～79 | 观察骑手 | 1 单 | 5% |
| 0～59 | 冻结禁接 | 0 单（禁止接单） | — |

## 6.3 M2 计价快照与托管实现

`pricing_rules` 是 `id=1` 的单例表。`_build_quote` 按“总价 = 起步价 + 异区距离费 + 规格阶梯费 + 高峰溢价 + 加急赏金”计算：仅当取件点位与送达点位片区不同才收跨区费，规格费按 `SMALL/MEDIUM/LARGE/HEAVY` 查阶梯表，金额统一保留两位小数。`/api/pricing/quote` 只读不落库，返回带中文标签的 `breakdown` 与 `pricing_snapshot`；`/api/orders` 则在事务内用数据库当前规则重算，不信任客户端提交的金额。

`create_order` 在 `BEGIN IMMEDIATE` 中完成校验、计价、冻结与落库：校验取件码（1～64 字符）与送达时限（默认 60 分钟，可设 5～1440 分钟）；拒绝余额不足与低信用发单人的第二笔在途单；以 `CR+YYYYMMDD+4 位当日序号` 在事务内生成 `order_no`（配合 UNIQUE 约束）；用 `secrets.randbelow(9000)+1000` 生成 4 位 `verify_code`；扣减发单人余额后，同事务插入订单、`create` 日志与 `ESCROW_FREEZE` 托管流水。下单时把五项拆解、总价与三项费率（含 `high_credit_platform_rate`）冻结进 `pricing_snapshot_json`，此后结算与仲裁只读快照，因此管理员调整 `base_fee`、`platform_rate` 等规则仅影响新订单（TC-04 验证了订单 A 在改价后仍按旧快照分账）。`cancel_order` 仅允许发单人取消 `PENDING` 订单，用条件 UPDATE 防并发，成功后全额退款、写 `ESCROW_REFUND` 流水与日志，并在同一事务中清空明文 `pickup_code`。

```
snapshot = {"base_fee": base_fee, "cross_zone_fee": cross_zone_fee, "size_fee": size_fee,
            "peak_fee": peak_fee, "urgent_tip": tip, "total_fee": total_fee,
            "platform_rate": rules["platform_rate"], "insurance_rate": rules["insurance_rate"]}
insert_fund_tx(conn, order_id, creator["id"], "escrow", "ESCROW_FREEZE",
               total_fee, escrow_balance(conn), remark, now_s)
```

## 6.4 M3 顺路评分、乐观锁抢单与履约实现

顺路评分对每笔 `PENDING` 订单按四个独立维度累加并返回命中标签：与骑手偏好取件驿站或在途单取件点相同得 +40，目的楼栋匹配得 +30，目的片区匹配得 +20，距截止时间不少于 25 分钟且（无在途单或与在途最晚截止相差不超过 20 分钟）得 +10。标签分别为“同驿站顺路(+40)”“同楼栋直达(+30)”“同片区顺带(+20)”“时窗充裕适配(+10)”，大厅按 `match_score DESC, total_fee DESC, created_at ASC, id ASC` 排序。基准数据专门设计了梯度，`run_top` 重置后看到的 4 笔待抢单评分严格为 100/60/30/10（TC-05）。

`grab_order` 先做业务校验：订单存在（404）→ 骑手已认证（403）→ 禁止抢自单（403）→ 信用分低于 60（403 `LOW_CREDIT_FORBIDDEN`）→ 超过所在档位在途上限（409 `RUNNER_ORDER_LIMIT`）→ 状态或版本冲突（409 `ORDER_ALREADY_TAKEN`）。并发安全最终由事务内的条件 UPDATE 兜底：只有满足 `status='PENDING'` 且 `version` 与读取时一致的请求才能把行更新为 `ACCEPTED` 并把 `version` 加 1；若 `rowcount` 不为 1，立即回滚并返回 409。由于 `BEGIN IMMEDIATE` 让 20 个抢单写事务排队执行，第一个成功者把版本从 1 变为 2，其余请求必然看到状态已变或版本不匹配，不会出现双中标或 500。`abandon_order` 用同样的模式在 `ACCEPTED` 阶段把订单释放回 `PENDING`，并扣骑手 5 分。

```
cur = db.execute("""
    UPDATE orders SET runner_id = ?, status = 'ACCEPTED', accepted_at = ?,
           version = version + 1
    WHERE id = ? AND status = 'PENDING' AND version = ?""",
    (user["id"], accepted_at, order_id, version_to_match))
```

取件、送达、核验与评价延续“条件 UPDATE + 状态日志”的模式。`pickup` 必须带非空 `pickup_proof`；`deliver` 只能从 `PICKED_UP` 进入 `DELIVERED`。`verify_order` 仅允许发单人或中标骑手在 `DELIVERED` 状态提交核验码：错误返回 400 `INVALID_VERIFY_CODE`；通过后按订单快照与结算时信用档位计算平台抽成、保障金和骑手净收益，把订单更新为 `COMPLETED` 并清空 `pickup_code`，再写骑手入账、平台抽成、保障金三条流水，最后按 `delivered_at <= deadline_at` 给骑手 +1 或 -8 分；已完成的订单再次提交返回 409，保证只结算一次。评价仅限发单人对 `COMPLETED` 订单提交一次，`reviews.order_id` 的 UNIQUE 约束与显式查询双重防重，重复评价返回 409 `DUPLICATE_REVIEW`，评分不低于 4 星时给骑手加 1 分。

取件码遵循三阶段脱敏：`PENDING` 阶段任何接口都只返回 `pickup_code_masked`（如 `3-****-89`）；履约中（`ACCEPTED/PICKED_UP/DELIVERED/DISPUTED`）仅当查看者是发单人、中标骑手或管理员时 `order_detail_dict` 才返回明文，其余人得到 `null`；进入 `COMPLETED/CANCELLED/RESOLVED_*` 终态的同一事务内将 `pickup_code` 置为空串，只保留脱敏摘要，实现不可逆销毁。`verify_code` 始终只对本单发单人可见。这些裁剪集中在一个序列化函数中，避免各接口各自为政导致泄露。

## 6.5 M4/M5 超时预警、仲裁与看板实现

`is_timeout` 是序列化时实时计算的派生字段，而不是订单状态：当 `now > deadline_at` 且状态属于 `ACCEPTED`、`PICKED_UP`、`DELIVERED` 时返回真，其余为假。因此超时只会标红预警，不会改写原履约状态，已完成订单也不会再被判定超时。演示接口 `simulate-timeout` 把在途订单的 `deadline_at` 拨回当前时间前 10 分钟并写日志，状态保持不变，便于不等待真实倒计时触发预警。`apply_delay` 只允许中标骑手在 `ACCEPTED` 或 `PICKED_UP` 且 `delay_count=0` 时调用，条件 UPDATE 把截止时间顺延 20 分钟并置 `delay_count=1`；再次申请返回 409 `DELAY_LIMIT_REACHED`，保证单次延时。

```
def is_timeout(order_row, now=None):
    current = now or now_str()
    return bool(str(current) > str(order_row["deadline_at"])
                and order_row["status"] in TIMEOUT_ELIGIBLE_STATUSES)
```

纠纷流程覆盖发起、抗辩、裁决三个环节。`open_dispute` 仅限发单人、仅限核验前的三种状态、且该订单尚无工单（`disputes.order_id` 唯一），写 OPEN 工单并把订单置为 `DISPUTED`；`reply_dispute` 仅允许本单中标骑手在 OPEN 期间提交抗辩。`resolve_dispute` 在单个 `BEGIN IMMEDIATE` 中完成裁决，支持三类决定：`FULL_REFUND` 按快照总额退还托管，允许用保障金池追加赔付（先校验池余额，不足返回 409 且整体回滚），骑手扣 20 分；`PARTIAL_PAYOUT` 退还部分金额，剩余部分按核验口径分账，骑手扣 10 分；`REJECT_CLAIM` 按快照正常放款，还可认定发单人恶意客诉扣 10 分。所谓“三账”指发单人与骑手的 `users` 余额、`fund_transactions` 中的平台/保障金池流水、以及 `credit_logs` 信用审计；`pool_balance` 直接按 `account_scope` 对流水求和，不维护冗余余额字段，使账实天然一致。工单用 `status='OPEN'` 条件更新为 `RESOLVED`，二次裁决返回 409 `DISPUTE_ALREADY_RESOLVED`。

M5 看板 `get_overview` 为只读聚合：KPI 由 SQL 计算（完成单数与准时单数、进行中纠纷、未完结订单、保障金池与平台抽成）；24 小时趋势固定输出 24 个整点桶，先按 `substr(created_at, 1, 13)` 分组计数再补零；路线矩阵以“驿站 × 宿舍/教学楼”输出计数矩阵与 Top10 热门路线；骑手榜按 `COMPLETED` 与 `RESOLVED_RELEASE` 的 `runner_income` 汇总，用 LEFT JOIN 保留零单骑手并按收益、信用分排序。非管理员看到的学号脱敏为“前 4 位 + ****”，资金流水管理员可见全量最近 50 条、普通用户仅见本人 20 条。重置后看板基线为：总单 16、完成 7、准时率 85.7%、进行中纠纷 1、保障金池 20.58 元、平台抽成 1.09 元、未完结订单 8，TC-12 逐项与底层 SQL 对照。

## 6.6 软件测试与质量保证

### 6.6.1 测试策略与环境

测试全部基于标准库 `unittest`，不引入 pytest 或第三方断言库，入口为 `python -m unittest discover -s app/tests -p "test_*.py" -v`。测试基类分两层：`IsolatedDatabaseTestCase` 面向模块级基线，每个用例在独立的 `TemporaryDirectory` 中调用 `reset_demo_database` 重建临时库，并在结束时按 LIFO 先关闭连接再删除目录，绝不读写 `app/data` 下的默认库；`HttpTestCase` 在其上通过 `create_http_server` 在后台线程启动真实 HTTP 服务（端口自动分配），用 `http.client` 发请求，解析统一信封并断言状态码、错误码与敏感字段。每次请求独立开连接的设计让测试可以在另一连接上直接核对落库结果。

用例组织为“基线回归 + TC 验收”：`test_seed`（14 条）检查 10 张表的基线、订单状态分布、信用与资金流水闭环、终态取件码销毁及重置幂等；`test_m1_auth_credit`（13 条）覆盖注册登录、演示切换、审核、信用日志与偏好；`test_api_contract`（6 条）从 HTTP 层检查参数类型、404/405、敏感字段不泄露、201 语义及 401/403 信封；`test_tc_01_09`（12 条）与 `test_tc_10_12`（10 条）按 TC 编号验收。基线冻结值为：8 个用户、10 个点位、16 笔订单、5 条骑手申请、39 条资金流水、21 条信用日志、7 条评价、1 个纠纷、55 条订单日志与 1 条计价规则；订单状态分布为 `PENDING` 4、`ACCEPTED` 1、`PICKED_UP` 1、`DELIVERED` 1、`DISPUTED` 1、`COMPLETED` 7、`CANCELLED` 1。

### 6.6.2 TC-01～TC-12 测试用例表

依据 `design/04_test_and_rtm.md` 冻结的验收标准，表 6-2 列出 12 条端到端用例。每条用例在独立临时库上通过真实 HTTP 请求执行，断言状态码、错误码、数据状态及账目一致性。

[表|表 6-2 TC-01～TC-12 测试用例设计]
| 编号 | 测试场景 | 关键输入与前置条件 | 预期验收标准 |
|---|---|---|---|
| TC-01 | 双轨认证与越权隔离 | 新注册账号密码登录；切换演示账号；用非演示账号调用 demo-switch；游客访问受保护接口 | 非演示账号切换返回 403；无 Token 返回 401；普通用户调管理员接口返回 403 |
| TC-02 | 骑手实名审核流程 | 学生提交 runner_applications；管理员驳回后再次提交并通过 | 未通过前抢单返回 403；通过后 runner_status 为 APPROVED，可进入大厅并抢单 |
| TC-03 | 双向信用分四档边界 | 95、85、72、52 分骑手依次抢单；55 分学生连续发单并提交不足 20 字纠纷举证 | 超出档位上限或低于 60 分抢单被拒；低信用第 2 笔在途单和短举证被拦截 |
| TC-04 | 计价试算与快照隔离 | 默认规则下创建订单 A；管理员修改 base_fee 与 platform_rate 后创建 B 并结算 A | B 按新规则计价；A 的总价与分账仍严格遵循冻结快照 |
| TC-05 | 顺路评分可解释性 | run_top 拉取 4 笔待抢单（同驿站、同楼栋、同区、时窗各异） | 评分严格为 100/60/30/10，按分降序并带命中标签；大厅不泄露取件码 |
| TC-06 | 20 线程并发抢单 | 1 笔 PENDING 订单；20 名认证骑手通过 Barrier 同时抢单 | 严格 1 个 200 + 19 个 409；version 仅 +1；grab 日志 1 条；无死锁与 500 |
| TC-07 | 取件码脱敏与终态销毁 | 抢单前大厅、旁观者、履约中骑手与完单后分别查询详情 | 大厅与旁观者无明文；中标骑手可见；COMPLETED 后数据库 pickup_code 为空串 |
| TC-08 | 核验码校验与防重复结算 | DELIVERED 订单先提交错误码，再提交正确码并重放 | 错误码 400；正确后状态为 COMPLETED；重放 409；骑手余额只增加一次 |
| TC-09 | 禁抢自单、禁重复评价与状态守卫 | 骑手抢本人发布的订单；PENDING 订单直接调用 deliver；同一完单评价两次 | 抢自单 403；非法状态跃迁 409；重复评价 409 且信用分只加一次 |
| TC-10 | 超时预警与单次延时 | 对 PICKED_UP 订单模拟超时；骑手申请延时一次后再申请 | 状态仍为 PICKED_UP 且 is_timeout=true；首次 +20 分钟成功，第二次 409 |
| TC-11 | 纠纷仲裁原子事务与防重 | 核验前发起纠纷并冻结；骑手举证；管理员执行全额退款、部分赔付或驳回裁决后再次裁决 | 二次裁决 409；余额、保障金、信用与流水严格平账；已完成订单拒绝纠纷 |
| TC-12 | 看板一致性与重置幂等 | 走完订单生命周期后查询 overview，并连续调用两次 reset | 看板指标与 SQL 聚合完全吻合；重置后 10 表计数回到基线且旧 Token 失效 |

### 6.6.3 实际测试结果

在 Windows 本机（Python 3.14.1、SQLite 3.50.4）执行上述命令，输出 `Ran 55 tests in 51.241s` 与 `OK`，即 55 条全部通过、0 failures、0 errors；其中模块级基线 27 条（`test_seed` 14 + `test_m1_auth_credit` 13），HTTP 级 28 条（`test_api_contract` 6 + `test_tc_01_09` 12 + `test_tc_10_12` 10）。五个文件的通过数分别为 6/13/14/12/10，与实际测试面板（第 7 章图 7-10）中的分组一致。TC-06 的 20 线程压测以 `threading.Barrier` 同时放行 20 名不同且信用足够的认证骑手，结果严格为 1 个 200 与 19 个 409，19 个失败响应的错误码均为 `ORDER_ALREADY_TAKEN`；数据库侧仅 1 名骑手中标、`version` 仅由 1 增至 2、`grab` 日志恰有 1 条，无死锁、无 500。TC-11 用 7 条用例覆盖三种裁决、保障金不足回滚、二次裁决与权限隔离，TC-12 用 2 条用例覆盖看板一致性与连续重置的幂等性，其余用例见表 6-2。

### 6.6.4 需求追踪矩阵 RTM

需求追踪矩阵（表 6-3）把 FR-01～FR-10 映射到模块、数据表、核心 API 与验收用例；每条需求至少有一条 TC 覆盖，接口路径与 `app/server.py` 路由表一致，测试文件可直接定位对应实现。

[表|表 6-3 需求追踪矩阵 RTM]
| 需求编号 | 需求摘要 | 模块 | 核心数据表 | 核心 API | 验收测试 |
|---|---|---|---|---|---|
| FR-01 | 正常注册登录、演示切换与 RBAC 鉴权 | M1 | users | /api/auth/* | TC-01 |
| FR-02 | 骑手实名申请与资质审核 | M1 | users、runner_applications | /api/runner/applications；/api/admin/runner-applications/{id}/review | TC-02 |
| FR-03 | 双向信用四档上限与低信用发单限制 | M1 | users、credit_logs、orders | /api/orders；/api/orders/{id}/grab | TC-03 |
| FR-04 | 点位选址、阶梯计价与快照冻结 | M2 | campus_locations、pricing_rules、orders、fund_transactions | /api/pricing/quote；/api/pricing/rules；/api/orders | TC-04 |
| FR-05 | 可解释顺路评分与大厅排序 | M3 | orders、campus_locations、users | /api/orders/lobby | TC-05 |
| FR-06 | 乐观锁并发抢单与禁抢自单 | M3 | orders、order_logs | /api/orders/{id}/grab | TC-06 |
| FR-07 | 取件码分级脱敏与终态销毁 | M3 | orders | /api/orders/lobby；/api/orders/{id}；/api/orders/{id}/verify | TC-07 |
| FR-08 | 核验码签收防重复结算与评价 | M3 | orders、fund_transactions、reviews、credit_logs | /api/orders/{id}/verify；/api/orders/{id}/review | TC-08、TC-09 |
| FR-09 | 独立超时预警、单次延时与三账仲裁 | M4 | orders、disputes、fund_transactions、credit_logs | /api/orders/{id}/delay；/api/disputes；/api/disputes/{id}/reply；/api/admin/disputes/{id}/resolve | TC-10、TC-11 |
| FR-10 | 校园热力看板、资金流水与一键重置 | M5 | orders、fund_transactions、users、campus_locations | /api/dashboard/overview；/api/demo/reset | TC-12 |

## 6.7 质量保证小结

质量保证贯穿“冻结—实现—测试—交付”全过程。第一，设计冻结先行：规则、表结构、API 与测试标准在 `design/01`～`05` 中冻结为 v0.1.5-design-freeze，实现与报告只引用这一套字段与状态枚举；字段级冲突在编码阶段就回写设计文档并同步修订（提交 c2d1a41），避免代码与文档各自演变。第二，代码评审与静态自查：所有写路径统一走 `immediate_tx` 与 `ledger` 公共函数，评审重点放在状态机顺序、条件 UPDATE 与错误码；测试阶段发现并修复的问题均留痕，例如 9a2797f 修正了 `deliver` 的状态校验顺序，c2d1a41 补齐了 M1 的 null/类型校验。第三，回归测试：每个特性分支合并前运行全量 55 条测试，其中 HTTP 级用例以真实服务器覆盖端到端链路，API 契约测试锁定信封与错误码，20 线程用例验证并发不变量。

第四，演示数据基线：`seed.py` 生成确定性数据，10 张表行数、订单状态分布、看板 KPI 与顺路评分梯度都作为回归断言，`POST /api/demo/reset` 连续调用结果一致，截图与报告数字因此可复现。第五，Git 里程碑：每个分块在特性分支验证后用 `--no-ff` 合并并打附注标签，已形成 `v0.1.0-skeleton`、`v0.1.5-design-freeze`、`v0.2.0-app`、`v0.3.0-models`、`v0.3.1-screenshots`；`v1.0.0-release` 将在 Block 4 报告质检通过后创建。现状的边界也需说明：余额与取件码为模拟数据，会话保存在内存中，服务重启后需重新登录；20 线程压测证明的是抢单正确性而非高并发吞吐，真实上线需替换为持久化会话、独立数据库服务并补充容量测试。
