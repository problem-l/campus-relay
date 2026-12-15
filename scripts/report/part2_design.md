# 第4章 总体设计

本章以 design/01～05 的冻结规格为唯一基准，状态枚举、类名、表名与错误码均与代码和建模图一致，从设计目标、架构、业务流程、数据模型、数据流与接口权限六个方面给出系统总体设计。

## 4.1 设计目标与总体思路

系统面向高校取件排队、口头计价扯皮、顺路运力浪费、取件码泄露与丢件难仲裁等痛点，围绕发单用户、认证校园骑手与平台管理员三类角色，用 M1 认证与信用、M2 发单计价、M3 大厅履约、M4 超时仲裁、M5 热力看板五个模块，形成发单、托管、抢单、履约、核验、仲裁与看板的闭环。

设计坚持先冻结、后实现：状态机、10 张表、接口契约、权限矩阵与测试用例在编码前确定，编码、建模、测试与本报告共用同一基线。系统采用表现层、业务层、持久层三层架构，层间只允许相邻调用；数据以 users 与 orders 为中心，共 10 张关系表，下单时把计价参数与明细冻结进 orders.pricing_snapshot_json，使历史订单不受后续改价影响。

认证采用正常模式与演示模式双轨：前者用 PBKDF2 加盐口令和随机令牌，后者仅切换 is_demo=1 的预置账号，二者签发同构的 X-Session-Token 并执行同一套权限校验。所有竞态写操作以 BEGIN IMMEDIATE 为事务边界，抢单叠加 version 乐观锁和条件 UPDATE，下单托管、核验结算与仲裁裁决均整体提交或回滚，并以唯一约束和状态守卫保证幂等。

## 4.2 系统三层架构

系统采用三层架构，如图 4-1 所示。一次 API 请求的调用链为：浏览器 SPA 经 fetch 携带 X-Session-Token 调用 /api/*，app/server.py 路由并构造 RequestContext 后转发至 app/modules 下的 M1～M5 业务函数；业务函数在事务中读写 SQLite，路由层把结果包装为统一信封，AppError 由集中异常处理映射为 HTTP 状态码。业务层中 server.py 只做鉴权与转发，m1～m5 承载规则，auth.py、ledger.py 与 orders_common.py 提供公共能力。

[图|figures/overview/fig4_1_architecture.png|图 4-1 系统三层架构图|15.24]

[表|表 4-1 三层架构职责划分]
| 层次 | 主要组成 | 核心职责 | 关键技术 |
|---|---|---|---|
| 表现层 | app/static 下的原生 SPA，含 index.html、api.js、state.js、order-actions.js、views | 登录与演示切换、发单试算、顺路大厅、履约与纠纷操作、核验评价、看板渲染 | HTML5/CSS3/ES6、fetch、localStorage、原生 SVG/Canvas |
| 业务层 | app/server.py、app/auth.py、app/modules/m1～m5、ledger.py、orders_common.py | 鉴权、参数校验、计价评分、状态机、托管分账、信用变动、仲裁裁决、看板聚合 | ThreadingHTTPServer、统一信封、PBKDF2、X-Session-Token、BEGIN IMMEDIATE |
| 持久层 | app/db.py、app/seed.py 与 SQLite 10 张表 | 建表与索引、外键与 CHECK 约束、WAL 与忙等待、事务辅助、确定性种子重置 | sqlite3、WAL、foreign_keys=ON、busy_timeout=5000、immediate_tx |

持久层在 open_db 中统一设置 PRAGMA journal_mode=WAL、PRAGMA foreign_keys=ON 与 PRAGMA busy_timeout=5000，并以 immediate_tx 封装 BEGIN IMMEDIATE、提交与回滚，避免各模块重复书写事务样板。每请求独立连接数据库，会话表由线程锁保护，配合 ThreadingHTTPServer 支撑并发。

## 4.3 系统总体业务流程

系统总体业务流程如图 4-2 所示，以订单生命周期为主轴，左侧为正常履约主线，右侧为超时预警、延时与纠纷仲裁分支，底部由 M5 看板汇聚数据并反馈运营。主要环节如下。

[图|figures/overview/fig4_2_system_flowchart.png|图 4-2 系统总体业务流程图|15.24]

（1）准入：注册获得默认信用 85 与余额 100.00，登录或演示切换得到令牌；实名申请写 PENDING 并同步 runner_status，管理员通过后成为 APPROVED 骑手，驳回可重提；偏好点位用于评分。

（2）发单：发单人填写驿站、楼栋、规格、高峰、赏金、取件码与时限，服务端按五项费用之和重算总价。下单事务校验余额与低信用发单上限，生成单号与 4 位核验码，扣款并写 ESCROW_FREEZE 流水，冻结计价快照，订单以 PENDING、version=1、delay_count=0 入库。

（3）评分：大厅仅取 PENDING 订单，按取件、楼栋、片区、时窗四项（40/30/20/10）计算 match_score 与标签，再按分数降序、总额降序、创建时间升序返回，绝不返回明文取件码与核验码。

（4）抢单：校验订单存在、骑手资格、禁抢自单、信用、在途上限、状态与版本；在 BEGIN IMMEDIATE 中用条件 UPDATE 置 ACCEPTED、version 加一并写日志，冲突则回滚并返回 409 ORDER_ALREADY_TAKEN；20 线程压测目标为 1 成功、19 冲突。

（5）履约：填写 pickup_proof 后订单为 PICKED_UP，确认送达后为 DELIVERED；取件码明文仅向发单人、中标骑手与管理员开放并叠加学号姓名水印。核验码通过后按冻结快照与骑手结算前档位分账，写骑手净收益、平台抽成、保障金三条流水，同事务清空取件码并置 COMPLETED；发单人可评价一次，好评再给骑手加 1 分，重复返回 409 DUPLICATE_REVIEW。

（6）异常：仅 PENDING 可取消退款并清空取件码；处于 ACCEPTED、PICKED_UP 或 DELIVERED 时，now 晚于 deadline_at 只计算 is_timeout=true 标红预警而不改写状态，演示控制可模拟超时；ACCEPTED/PICKED_UP 且 delay_count=0 可延时 20 分钟一次，二次返回 409 DELAY_LIMIT_REACHED。

（7）纠纷：核验前，发单人可在订单处于 ACCEPTED、PICKED_UP 或 DELIVERED 且无纠纷记录时发起，系统写 OPEN 工单并冻结为 DISPUTED，低信用须不少于 20 字举证，骑手可抗辩；管理员在单个事务内完成退款或放款、保障金追加赔付、信用增减、取件码清空与工单结案，裁决结果对应 RESOLVED_REFUND 或 RESOLVED_RELEASE；已 COMPLETED 订单不支持售后，正常与纠纷用两笔订单演示。

（8）看板：M5 只读聚合核心 KPI、24 小时趋势、路线矩阵、骑手榜与流水，为运营和调价提供反馈；一键重置会清空全部会话并按确定性剧本重建 10 张表。

## 4.4 数据库全局 E-R 设计

全局 E-R 图如图 4-3 所示，以 users 与 orders 为双中心，覆盖 10 个实体。用户侧：users 与 runner_applications、credit_logs、fund_transactions、reviews、disputes 均为一对多联系；users 通过 creator_id 与 runner_id 和 orders 形成发布、承接两条一对多联系；偏好点位引用 campus_locations。订单侧：campus_locations 通过 pickup_loc_id 和 drop_loc_id 与 orders 一对多，点位分为 station、dorm、teaching 三类并归属 EAST、WEST、SOUTH、NORTH 四片区；orders 与 order_logs、fund_transactions 一对多；orders 与 disputes、reviews 均为一对一，由 order_id 唯一约束保证；pricing_rules 是 id 固定为 1 的单例，与订单没有物理外键，而是通过 orders.pricing_snapshot_json 形成逻辑上的 1 对 1 冻结关系。

[图|figures/overview/fig4_3_er_diagram.png|图 4-3 数据库全局 E-R 图|15.24]

完整性由外键与唯一约束共同保证：student_no、campus_locations.name、orders.order_no 分别唯一；orders.status 只取九个枚举；reviews.rating 受 CHECK（1～5）约束。五个索引分别建立在 orders(status, created_at)、orders(runner_id, status)、orders(creator_id, status)、fund_transactions(account_scope, created_at) 与 credit_logs(user_id, created_at) 上，支撑大厅、骑手在途统计、资金池流水与信用审计。

## 4.5 核心数据表设计

10 张表按职责分为两组：账户、点位、规则与订单侧为 users、runner_applications、campus_locations、pricing_rules、orders；订单日志、资金、纠纷、评价与信用侧为 order_logs、fund_transactions、disputes、reviews、credit_logs。逐表说明见表 4-2 与表 4-3。

[表|表 4-2 账户、点位、规则与订单主表设计]
| 序号 | 表名 | 作用 | 关键字段与约束 |
|---|---|---|---|
| 1 | users | 账户、角色、骑手资质、信用与余额 | student_no 唯一；role（user/admin）；runner_status（NONE/PENDING/APPROVED/REJECTED）；credit_score 默认 85；balance 默认 100.0；偏好点位外键；is_demo |
| 2 | runner_applications | 骑手实名申请与审核记录 | user_id 外键；real_name、id_card_masked 脱敏证件号；apply_note；status（PENDING/APPROVED/REJECTED）；reject_reason；reviewed_by、reviewed_at |
| 3 | campus_locations | 校园驿站、宿舍与教学楼点位 | name 唯一；category（station/dorm/teaching）；zone（EAST/WEST/SOUTH/NORTH）；x_coord、y_coord（0～100） |
| 4 | pricing_rules | 计价、抽成与保障金率单例配置 | id 固定为 1；base_fee、cross_zone_fee、size_fees_json、peak_fee；platform_rate、high_credit_platform_rate、insurance_rate；updated_at |
| 5 | orders | 订单主表，承载状态、快照与结算 | order_no 唯一；creator_id、runner_id 外键；pickup_loc_id、drop_loc_id 外键；status 九枚举；version、delay_count；pickup_code、pickup_code_masked、verify_code；total_fee、platform_fee、insurance_fee、runner_income；pricing_snapshot_json；各时间戳 |

[表|表 4-3 订单日志、资金、纠纷、评价与信用审计表设计]
| 序号 | 表名 | 作用 | 关键字段与约束 |
|---|---|---|---|
| 6 | order_logs | 状态流转与业务动作审计 | order_id、operator_id 外键；action（create/grab/abandon/pickup/deliver/verify/delay/cancel/open_dispute/resolve_refund/resolve_release）；from_status、to_status、remark、created_at |
| 7 | fund_transactions | 托管、退款、分账、抽成与保障金流水 | order_id、user_id 可空外键；account_scope（user/runner/escrow/platform/insurance）；tx_type（ESCROW_FREEZE/ESCROW_REFUND/RUNNER_SETTLE/PLATFORM_FEE/INSURANCE_IN/INSURANCE_PAYOUT）；amount、balance_after、remark、created_at |
| 8 | disputes | 纠纷仲裁工单 | order_id 唯一外键；claimant_id、resolved_by 外键；reason_type（LOST/DAMAGED/WRONG_ITEM/SEVERE_TIMEOUT）；evidence_text、runner_reply；decision（FULL_REFUND/PARTIAL_PAYOUT/REJECT_CLAIM）；payout_amount；status（OPEN/RESOLVED）；resolved_at |
| 9 | reviews | 发单人对骑手的订单评价 | order_id 唯一外键，每单限评一次；reviewer_id、target_user_id 外键；rating（CHECK 1～5）；comment；credit_delta（0 或 1）；created_at |
| 10 | credit_logs | 双向信用分变动审计 | user_id 外键；order_id 可空外键；delta 为实际变动；score_after 为截断后分值；reason；created_at |

约束设计有四处关键点。第一，orders 将明文 pickup_code 与脱敏摘要 pickup_code_masked 分离，终态在同一事务内把明文置为空字符串，仅保留摘要；四位 verify_code 由 secrets 随机生成，仅按发单人身份在服务端裁剪。第二，pricing_snapshot_json 保存五项费用、total_fee 与三项费率，核验结算以快照取费率、以骑手结算前档位选费率，保证改价只影响新订单。第三，fund_transactions 用 account_scope 加 tx_type 刻画各类账户与资金池，池类账户 user_id 允许为空，每笔 balance_after 与对应账户此前余额衔接。第四，幂等同时依靠模型约束与事务校验：disputes.order_id 与 reviews.order_id 唯一，状态条件更新阻止重复结算与重复仲裁。

## 4.6 数据流图

顶层数据流图如图 4-4 所示，把系统视为单一加工（加工 0），只保留系统边界与外部实体间的数据流。发单用户输入登录、注册或演示切换信息、发单需求、核验码、评价与举证，获得订单状态与预警、计价与托管回执、信用与仲裁结果；认证骑手输入实名申请、顺路偏好、抢单/取件/送达/延时、弃单与抗辩，获得顺路评分、水印取件码、审核状态、结算收益与信用变动；平台管理员输入审核决定、计价与抽成规则、仲裁裁决与模拟超时，获得待审申请、纠纷工单、M5 看板及保障金池流水。

[图|figures/overview/fig4_4_dfd_context.png|图 4-4 系统顶层数据流图|15.24]

0 层数据流图如图 4-5 所示，把加工 0 分解为 M1～M5，并以 D1～D6 六组逻辑存储归纳 10 张表。M1 处理注册登录、演示切换、实名申请与审核，读写 D1，输出档位权益与审核结果；M2 处理发单与规则维护，读 D2、写 D3 与 D4，输出 Quote、快照与托管回执；M3 处理大厅、抢单、弃单、取件、送达、核验与评价，读 D1 与 D3、读写 D3、写 D4 与 D6；M4 处理延时、模拟超时、纠纷与裁决，读写 D2、D3、D5，写 D4 并联动 D1 的信用；M5 只读聚合 D1～D6 输出看板。存储映射为 D1 用户与信用（users、runner_applications、credit_logs）、D2 点位与计价（campus_locations、pricing_rules）、D3 订单与日志（orders、order_logs）、D4 资金流水、D5 纠纷工单、D6 订单评价。

[图|figures/overview/fig4_5_dfd_level0.png|图 4-5 系统 0 层数据流图|15.24]

1 层数据流图如图 4-6 所示，对 M3、M4 进一步分解为 7 个加工，并把存储细分为 D1～D7。3.1 顺路评分读 D1、D2 输出匹配标签；3.2 大厅列表读 D2，过滤排序并隐藏取件码与核验码；3.3 乐观锁抢单以 BEGIN IMMEDIATE 与 version 条件更新 D2 并写 D3；3.4 取件与送达、弃单推进状态并写 D2、D3；3.5 核验结算与评价向 D2 写终态与结算字段、向 D4 写分账流水、向 D5 写信用审计、向 D7 写评价，并清空明文取件码；4.1 超时预警与延时计算 is_timeout 并受理唯一一次 20 分钟延时；4.2 纠纷仲裁读写 D6、D2，向 D4、D5 写流水与信用，并联动 D1 余额。1 层存储为 D1 users 与 campus_locations、D2 orders、D3 order_logs、D4 fund_transactions、D5 credit_logs、D6 disputes、D7 reviews。

[图|figures/overview/fig4_6_dfd_level1_fulfillment.png|图 4-6 顺路抢单与履约结算 1 层数据流图|15.24]

## 4.7 接口与权限总体设计

系统提供面向资源的 REST API，路径以 /api 为前缀并按资源分组。所有接口返回 UTF-8 JSON 信封：成功为 {"ok": true, "data": ...}，失败为 {"ok": false, "error": {"code": "...", "message": "..."}}；参数或核验码错误返回 400，未认证返回 401，越权返回 403，资源不存在返回 404，乐观锁冲突、非法状态迁移与重复提交返回 409。

认证采用会话令牌机制：注册与登录的口令经 PBKDF2-HMAC-SHA256 加盐迭代 10 万次保存，验证成功后由 secrets.token_urlsafe(32) 签发令牌并存入服务端 SessionStore；客户端通过 X-Session-Token 请求头携带，登出或重置会撤销会话。演示模式仅允许切换 is_demo=1 的 8 个预置账号，否则返回 403 DEMO_ONLY_SWITCH，切换后签发同构令牌并继续接受同一套校验。公开接口包括注册登录、演示账号与切换、点位与规则查询、演示重置与模拟超时，其余须登录。

权限采用 RBAC 加资源级校验的双层模型：角色层区分游客、普通发单用户、认证骑手与平台管理员，资源层再校验当前用户是否为订单发单人、中标骑手或纠纷相关方，并按身份裁剪敏感字段。顺路大厅仅认证骑手开放，普通用户与管理员访问均返回 403；核验码只向发单人返回明文，中标骑手须当场输入；取件码明文仅向发单人、中标骑手或管理员且订单处于 ACCEPTED、PICKED_UP、DELIVERED、DISPUTED 时返回，列表接口永不返回 pickup_code、verify_code、pricing_snapshot_json 与 note。审核骑手申请、维护计价规则与仲裁纠纷仅管理员可为，看板按角色脱敏。常见 409 错误有 ORDER_ALREADY_TAKEN、INVALID_STATE_TRANSITION 等。字段级契约见 design/05 附录，实现见第6章。

# 第5章 详细设计

第5章在第4章架构、数据模型与接口边界的基础上，按系统总用例图加 M1～M5 逐模块展开。类图描述静态结构与职责，活动图描述跨角色流程与判断，顺序图刻画并发抢单与仲裁事务的消息时序，状态机描述订单生命周期，命名与错误码继续与代码和冻结规格保持一致。

## 5.1 系统总用例图

系统总用例图如图 5-1 所示，涵盖发单用户、认证骑手、平台管理员三类参与者，以及注册/登录/退出、演示账号一键切换、查看校园热力与收益看板三个共用用例。发单用户一侧包括提交骑手实名申请、查看申请进度与信用分、查看点位与计价规则、试算价格、创建订单并托管冻结、冻结计价快照、取消未接单订单、查看我的订单、核验签收、评价订单与发起纠纷；认证骑手一侧包括浏览顺路大厅、抢单/弃单、取件/送达、申请延时与提交纠纷举证；平台管理员一侧包括审核骑手资质申请、校验申请状态、维护计价规则、仲裁纠纷、模拟超时（演示）、查看保障金池与全量流水、一键重置演示数据。

[图|figures/modules/fig5_0_system_usecase.png|图 5-1 系统总用例图|15.24]

图中以 «include» 标出创建订单包含冻结计价快照、审核申请包含校验申请状态，以 «extend» 表示演示切换扩展正常登录注册；普通用户通过审核后成为认证骑手，同一账号既可发单也可接单，但禁止抢自己的订单。

## 5.2 M1 实名认证与双向信用分

M1 的领域类图如图 5-2 所示。AuthService 以 register、login、demoSwitch、submitApplication、reviewApplication、applyCreditChange 与 updatePreferences 统一认证与信用入口，对应 auth.py 与 m1_auth_credit.py。User 映射 users，含唯一学号、口令哈希、role、runner_status、默认 85 的 credit_score、默认 100.0 的 balance、偏好点位与 is_demo。SessionStore 维护线程锁与令牌映射；RunnerApplication 映射申请，含实名、脱敏证件号、状态、驳回理由与审核人；CreditLog 映射信用审计；CreditTier 为抽象策略，派生 HighCreditTier、NormalTier、WatchTier 与 FrozenTier 四个子类。role 取 user 或 admin，runner_status 为 APPROVED 即认证骑手。

[图|figures/modules/fig5_1_m1_class.png|图 5-2 M1 用户、骑手申请与信用分领域类图|15.24]

实名申请与审核活动如图 5-3 所示：用户提交实名姓名与脱敏证件号，管理员提交返回 403 FORBIDDEN，已通过或审核中返回 409 INVALID_STATE_TRANSITION；校验通过后写入 PENDING 申请并同步 users.runner_status。管理员通过时申请与用户资质同时置为 APPROVED，驳回时记录理由并置为 REJECTED，用户可修改资料后重提；未通过者访问大厅或抢单会被 403 RUNNER_NOT_APPROVED 拦截，通过后抢单还需接受禁抢自单、信用分与在途上限检查。

[图|figures/modules/fig5_2_m1_activity_audit.png|图 5-3 M1 骑手实名申请与后台审核活动图|15.24]

信用分初始 85，每次变动截断至 0～100，并在 credit_logs 记录实际 delta、score_after 与原因；四档权益见表 5-1。低于 60 分的发单人未完结发单最多 1 笔，发起纠纷须提交不少于 20 字举证。奖惩为：按时送达加 1 分，好评（rating 不低于 4）加 1 分，弃单扣 5 分，超时送达扣 8 分，仲裁认定骑手主要责任扣 20 分、部分责任扣 10 分，认定发单人恶意客诉扣 10 分；每次变动都写信用审计，评价另记 reviews.credit_delta。正常登录走真实口令校验，演示模式仅切换 is_demo=1 账号并签发同构令牌，登录后仍由 authenticate_request 做角色校验，重置会清空会话。

[表|表 5-1 骑手信用四档、在途上限与抽成率]
| 信用分区间 | 等级称号 | 同时在途上限 | 平台抽成率 | 接单权限 |
|---|---|---|---|---|
| 90～100 | 优质骑手 | 3 单 | 2% | 允许 |
| 80～89 | 正常骑手 | 2 单 | 5% | 允许 |
| 60～79 | 观察骑手 | 1 单 | 5% | 允许 |
| 0～59 | 冻结禁接 | 0 单 | — | 禁止 |

## 5.3 M2 需求发布与智能计价

M2 的用例图如图 5-4 所示：发单用户可查看点位与计价规则、试算价格、创建订单、取消订单与查看我的订单，管理员维护计价规则；试算与创建都包含校验点位与价格参数，创建还包含托管扣款与冻结计价快照，维护规则包含校验费率区间。

[图|figures/modules/fig5_3_m2_usecase_pricing.png|图 5-4 M2 发单计价与规则管理用例图|15.24]

M2 的类图如图 5-5 所示：OrderService 提供 quote、createOrder、cancelOrder、listMyOrders、getPricingRules 与 updatePricingRules；PricingEngine 生成 Quote；Quote 保存输入、五项费用、total_fee、breakdown 与 pricing_snapshot；PricingRule 映射 pricing_rules 单例，Order 映射 orders，PricingSnapshot 是 Order 的组合部件，FundTransaction 记录流水，CampusLocation 提供片区信息。这种分工把“怎么算价”与“何时冻结、何时扣款”分开，快照写入订单后即成为历史结算的唯一依据。

[图|figures/modules/fig5_4_m2_class_pricing.png|图 5-5 M2 计价引擎、快照冻结与托管流水类图|15.24]

计价公式为 total_fee = base_fee + cross_zone_fee + size_fee + peak_fee + urgent_tip：起步价默认 2.00 元；取件与送达片区不同时收跨区费，默认 1.00 元；规格费默认 SMALL 0.00、MEDIUM 1.00、LARGE 2.50、HEAVY 4.00；高峰费默认 1.00 元；加急赏金不小于 0 且最多两位小数。创建订单时后端按数据库当前规则重新计算，不信任客户端金额，校验点位存在且不同、截止时间晚于当前（或按 5～1440 分钟、缺省 60 分钟）、余额充足与低信用发单上限，在 BEGIN IMMEDIATE 内生成业务单号与四位核验码、扣款并写 ESCROW_FREEZE 流水、冻结含五项费用与三项费率的快照，订单以 PENDING、version=1 入库。取消仅限发单人在 PENDING 阶段操作，退款并写 ESCROW_REFUND、清空取件码。管理员更新规则须金额与费率非负、费率不超过 1，只影响新订单。

## 5.4 M3 顺路大厅与履约状态机

订单的 9 状态与独立超时预警状态机如图 5-6 所示。九个状态为 PENDING、ACCEPTED、PICKED_UP、DELIVERED、COMPLETED、CANCELLED、DISPUTED、RESOLVED_REFUND 与 RESOLVED_RELEASE，后四者为终态。主链路为 PENDING→ACCEPTED→PICKED_UP→DELIVERED→COMPLETED；PENDING 可取消，ACCEPTED 可弃单退回 PENDING，ACCEPTED、PICKED_UP、DELIVERED 可进入 DISPUTED 并裁决至两个 RESOLVED 终态。状态迁移在校验 from_status 与 version 后进行，成功后 version 加一，非法迁移返回 409 INVALID_STATE_TRANSITION。超时不是状态：is_timeout 为真当且仅当 now 晚于 deadline_at 且状态为 ACCEPTED、PICKED_UP 或 DELIVERED，只标红预警而不改写状态；模拟超时可人为触发该标记。各状态明文取件码的可见范围见表 5-2。

[图|figures/modules/fig5_5_m3_state_order.png|图 5-6 M3 订单 9 状态与独立超时预警状态机图|15.24]

[表|表 5-2 订单状态与明文取件码可见规则]
| 状态枚举 | 中文含义 | 是否终态 | 明文取件码可见范围 |
|---|---|---|---|
| PENDING | 待接单 | 否 | 全员不可见，仅返回脱敏摘要 |
| ACCEPTED | 已接单待取件 | 否 | 发单人、中标骑手、管理员 |
| PICKED_UP | 已取件配送中 | 否 | 发单人、中标骑手、管理员 |
| DELIVERED | 已送达待核验 | 否 | 发单人、中标骑手、管理员 |
| COMPLETED | 已完成结算 | 是 | 同事务清空 |
| CANCELLED | 已取消 | 是 | 同事务清空 |
| DISPUTED | 纠纷冻结仲裁中 | 否 | 发单人、中标骑手、管理员 |
| RESOLVED_REFUND | 仲裁退款/赔付结案 | 是 | 同事务清空 |
| RESOLVED_RELEASE | 仲裁放款结案 | 是 | 同事务清空 |

防并发乐观锁抢单顺序如图 5-7 所示：骑手携带令牌与可选 version 请求 /api/orders/{id}/grab，服务在 BEGIN IMMEDIATE 内读取订单与骑手最新行，自检 APPROVED 资格、禁抢自单、信用不低于 60、在途单数小于档位上限，再以条件 UPDATE 在 id、status='PENDING' 与 version 全部匹配时置 runner_id、ACCEPTED、accepted_at，并令 version 加一；rowcount 为 1 时写 grab 日志并提交，否则回滚返回 409 ORDER_ALREADY_TAKEN。写锁叠加条件更新实现防超卖，压测结果见第6章。

[图|figures/modules/fig5_6_m3_seq_grab.png|图 5-7 M3 防并发乐观锁抢单顺序图|15.24]

发单人、骑手与系统三方泳道活动图如图 5-8 所示。发单后系统计价、冻结托管与快照并置 PENDING，大厅返回脱敏取件码；发单人可在未接单前取消并退款，认证骑手在按 match_score 排序的大厅中选择订单并携带 version 抢单。骑手填写 pickup_proof 取件，系统置 PICKED_UP；确认送达置 DELIVERED；发单人或中标骑手输入正确核验码后，系统按快照分账、写三条资金流水、清空取件码并按准时与否变更信用；发单人最后可评价一次，好评再加 1 分。泳道下半部覆盖取消、弃单、单次延时、纠纷与骑手举证的异常分支。取件码按表 5-2 分级可见并叠加操作者水印，终态同事务销毁明文；核验码只向发单人下发；评价仅限 COMPLETED 且每单一次，重复返回 409 DUPLICATE_REVIEW。

[图|figures/modules/fig5_7_m3_activity_swimlane.png|图 5-8 M3 发单人、骑手与系统三方泳道履约活动图|15.24]

## 5.5 M4 异常超时与纠纷仲裁

超时预警、单次延时与纠纷仲裁活动如图 5-9 所示。延时仅限中标骑手、订单处于 ACCEPTED 或 PICKED_UP 且 delay_count 为 0，系统将 deadline_at 推迟 20 分钟、delay_count 置 1、version 加一并写 delay 日志；状态不符返回 409 INVALID_STATE_TRANSITION，第二次申请返回 409 DELAY_LIMIT_REACHED。超时预警只计算 is_timeout。纠纷只能由发单人在核验结算前且订单处于 ACCEPTED、PICKED_UP、DELIVERED 时发起，已有记录返回 409 DISPUTE_EXISTS；低信用举证不足返回 400 EVIDENCE_TOO_SHORT。系统写 disputes(OPEN) 并把订单冻结为 DISPUTED，中标骑手可对 OPEN 工单回复；管理员裁决前校验工单 OPEN 与订单 DISPUTED，重复仲裁返回 409 DISPUTE_ALREADY_RESOLVED。

[图|figures/modules/fig5_8_m4_activity_dispute.png|图 5-9 M4 超时预警、单次延时与纠纷仲裁活动图|15.24]

管理员仲裁的单事务顺序如图 5-10 所示：管理员提交 decision、payout_amount 与 penalize_claimant，服务在 BEGIN IMMEDIATE 内读取纠纷、订单与用户余额后进入三路裁决。FULL_REFUND 要求获赔总额 P 不低于订单总额 T，超出部分从保障金池支出并写 INSURANCE_PAYOUT，池余额不足返回 409 INSUFFICIENT_INSURANCE_POOL，骑手扣 20 分，订单置 RESOLVED_REFUND。PARTIAL_PAYOUT 要求 0<P<T，托管退发单人 P，余款 R=T−P 按核验结算口径分账，骑手扣 10 分，订单置 RESOLVED_REFUND。REJECT_CLAIM 要求 payout_amount 为 0 或缺省，按 T 正常结算并写三条流水，若 penalize_claimant 为真则发单人扣 10 分，订单置 RESOLVED_RELEASE。三路都更新工单为 RESOLVED、写 resolved_by 与 resolved_at、令订单 version 加一、记录 completed_at、清空 pickup_code 并追加 order_logs；任一失败整体回滚。响应包含 dispute、order、settlement 与 credit_changes。三账联动即用户余额与托管、平台与保障金池、信用分在同一事务内同步变化，杜绝半成品状态。

[图|figures/modules/fig5_9_m4_seq_arbitration.png|图 5-10 M4 管理员仲裁单事务顺序图|15.24]

## 5.6 M5 校园热力与收益看板

M5 的用例图如图 5-11 所示：三类角色登录后均可查看看板总览并按角色脱敏，五个被包含的子用例分别是 KPI 总览、24 小时趋势、路线热力矩阵、骑手收益与信用榜、保障金池与资金流水。管理员可见全量流水与完整学号，普通用户与骑手只见本人流水，骑手学号脱敏为前四位加星号。

[图|figures/modules/fig5_10_m5_usecase_dashboard.png|图 5-11 M5 校园热力与收益看板用例图|15.24]

聚合与渲染顺序如图 5-12 所示：浏览器带令牌请求 /api/dashboard/overview，服务鉴权后以 orders、fund_transactions、users 左连接 orders、campus_locations 与 orders 四组只读聚合产出 KPI 与 24 小时趋势、保障金池与抽成流水、骑手榜、驿站到楼栋矩阵；随后组装 kpis、trends_24h、route_matrix、rider_top、fund_transactions 与 viewer，按角色裁剪条数与学号，返回 JSON；浏览器用原生 SVG/Canvas 绘制 KPI 卡片、折线、热力矩阵、排行榜与流水表，不依赖第三方图表库。

[图|figures/modules/fig5_11_m5_seq_analytics.png|图 5-12 M5 多维聚合统计与零依赖看板渲染顺序图|15.24]

口径如下：total_orders 为订单总数，completed_orders 为 COMPLETED 数，on_time_rate 为按时完单数除以完单数再乘 100，保留一位小数且完单为 0 时取 0.0；active_disputes 为 OPEN 工单数；insurance_pool_balance 与 platform_fee_total 分别为 insurance 与 platform 作用域流水金额之和；active_orders 统计 PENDING、ACCEPTED、PICKED_UP、DELIVERED、DISPUTED；trends_24h 固定 24 桶，发单按 created_at、完单按 completed_at 分桶；route_matrix 取件侧为 station、送达侧为 dorm 与 teaching；rider_top 按收益、信用、编号取前 10，收益计 COMPLETED 与 RESOLVED_RELEASE，准时率只计 COMPLETED；流水对管理员取最近 50 条，对其他角色只取本人最近 20 条。

## 5.7 关键设计决策与权衡

类图刻画静态结构与数据表映射，活动图刻画跨角色流程与失败出口，顺序图只用于并发抢单与仲裁两处事务难点，状态机描述生命周期。因此 M1 用类图加活动图，M2 用用例图加类图，M3 用状态机、顺序图与泳道活动图，M4 用活动图加顺序图，M5 用用例图加顺序图。

防重与幂等采用状态守卫、唯一约束、条件更新和单一事务的组合：抢单依赖 BEGIN IMMEDIATE、条件 UPDATE 与 rowcount；核验只接受 DELIVERED，重放返回 409；纠纷与评价由 order_id 唯一约束兜底，重复仲裁由 OPEN 状态拦截；延时由 delay_count 限制；信用、资金、状态与日志同事务提交并写审计。

主要权衡如下：SQLite 采用单文件与写串行，以零运维、可一键重建换取对高并发写入的让步；超时作为独立标记保留真实履约状态，但使用方必须同时检查状态与 is_timeout；终态销毁明文取件码牺牲事后追溯能力以换取隐私安全；已 COMPLETED 订单不做售后追偿，简化资金闭环；计价快照以冗余换取历史账目确定性，但快照 JSON 不参与 SQL 聚合；演示模式降低门槛，却通过 is_demo 白名单、同构令牌与同一套权限校验守住边界。字段级 payload 契约集中在 design/05 附录，实现与测试验证在第6章展开。
