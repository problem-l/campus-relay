# -*- coding: utf-8 -*-
"""
Block 2 详细设计图 A：系统总用例图 + M1（类图 / 活动图）+ M2（用例图 / 类图）。

生成 5 张 300dpi PNG 到 figures/modules/：
    fig5_0_system_usecase.png
    fig5_1_m1_class.png
    fig5_2_m1_activity_audit.png
    fig5_3_m2_usecase_pricing.png
    fig5_4_m2_class_pricing.png

约定：
- 画布宽固定 432 units = 432pt = 6.00in（Word 版心），因此 1 unit = 1pt；
- 全部中文走 Microsoft YaHei（uml_render / uml_dyn 已设定）；
- 内容以 design/01~04 冻结规格与 app/modules(m1_auth_credit, m2_pricing) 真实命名为准；
- 可重复执行并覆盖输出：python scripts/build_m1_m2_figures.py [fig5_0 ...]
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lib'))

from uml_render import Canvas                     # noqa: E402
from uml_dyn import DynCanvas                     # noqa: E402
from matplotlib.lines import Line2D              # noqa: E402

ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, 'figures', 'modules')
W = 432.0


# ===========================================================================
# 通用小工具
# ===========================================================================
def _txt(cv, x, y, s, fs=6.9, rot=0, ha='center', va='center', bg=True,
         italic=True, bold=False, color='black', zorder=12):
    """带（可选）白色底的文字：圆角/折线标签压在线上时形成断口。"""
    kw = dict(ha=ha, va=va, fontsize=fs, rotation=rot, zorder=zorder,
              color=color)
    if italic:
        kw['style'] = 'italic'
    if bold:
        kw['fontweight'] = 'bold'
    if bg:
        kw['bbox'] = dict(fc='white', ec='none', pad=0.7)
    cv.ax.text(x, y, s, **kw)


def _actor(cv, cx, top, label, scale=1.0, fs=8.4, label_va='top'):
    a = cv.actor(cx, top, '', scale=scale)
    ly = a['bottom'] + 16 * scale
    cv.ax.text(cx, ly, label, ha='center', va=label_va, fontsize=fs,
               color='black', linespacing=1.15)
    return a, ly


def _new_canvas(H, name):
    cv = Canvas(W, H, out=os.path.join(OUT_DIR, name))
    cv.OVERFLOW = []
    return cv


def _note(cv, x, y, w, h, lines, fs=6.0, fold=8.0):
    """UML 注释框（右上折角），不属于类/用例图元，不参与连线穿框检查。"""
    from matplotlib.patches import Polygon
    pts = [(x, y), (x + w, y), (x + w, y + h - fold),
           (x + w - fold, y + h), (x, y + h)]
    cv.ax.add_patch(Polygon(pts, closed=True, fc='white', ec='black',
                            lw=0.9, zorder=4))
    cv.ax.plot([x + w - fold, x + w - fold, x + w],
               [y + h - fold, y + h, y + h], color='black', lw=0.8, zorder=5)
    step = fs * 1.5
    y0 = y + 5 + step * 0.5
    for i, t in enumerate(lines):
        cv.ax.text(x + 5, y0 + i * step, t, ha='left', va='center',
                   fontsize=fs, color='black', zorder=6)


def _finish(cv, name, bad_expected=0):
    bad, cross = cv.report(verbose=True)
    print('[fig] %s  boxes=%d segs=%d  bad=%d cross=%d' %
          (name, len(cv.boxes), len(cv.segs), len(bad), len(cross)))
    cv.save()
    return {'name': name, 'bad': len(bad), 'cross': len(cross)}


# ===========================================================================
# 图 5.0  系统总用例图
# ===========================================================================
def build_fig5_0():
    name = 'fig5_0_system_usecase.png'
    H = 600.0
    cv = _new_canvas(H, name)
    cv.boundary(78, 20, 358, 574, '校顺达 CampusRelay 校园跑腿调度平台')

    # ---- 参与者
    U, ly_u = _actor(cv, 42, 64, '发单用户', fs=8.4)       # arm y = 113
    R, ly_r = _actor(cv, 392, 92, '认证骑手', fs=8.4)      # arm y = 141
    A, ly_a = _actor(cv, 392, 388, '平台管理员', fs=8.4)   # arm y = 437
    u_arm = (U['right'], U['arm_y'])
    r_arm = (R['left'], R['arm_y'])
    a_arm = (A['left'], A['arm_y'])

    # ---- 顶部公共用例（3 个）
    SX, SW, SH = 218, 160, 26
    stack = {}
    stack['login'] = cv.usecase(SX, 56, SW, SH, '注册 / 登录 / 退出', fs=8.4)
    stack['demo'] = cv.usecase(SX, 96, SW, SH, '演示账号一键切换', fs=8.4)
    stack['dash'] = cv.usecase(SX, 136, SW, SH, '查看校园热力与收益看板', fs=8.4)

    # ---- 左列：发单用户用例（中心 x=146, 宽 116）
    LX, LW, RH = 146, 116, 28
    ROW0, PITCH = 176.0, 34.0
    left_names = [
        '提交骑手实名申请',
        '查看申请进度与信用分',
        '查看点位与计价规则',
        '试算价格',
        '创建订单并托管冻结',
        '冻结计价快照',
        '取消未接单订单',
        '查看我的订单',
        '核验签收',
        '评价订单',
        '发起纠纷',
    ]
    left = {}
    for i, nm in enumerate(left_names):
        left[i] = cv.usecase(LX, ROW0 + PITCH * i, LW, RH, nm, fs=7.7)

    # ---- 右列：认证骑手 + 平台管理员用例（中心 x=290, 宽 116）
    RX = 290
    right_names = [
        '浏览顺路大厅',
        '抢单 / 弃单',
        '取件 / 送达',
        '申请延时',
        '提交纠纷举证',
        '审核骑手资质申请',
        '校验申请状态',
        '维护计价规则',
        '仲裁纠纷',
        '模拟超时（演示）',
        '查看保障金池与全量流水',
        '一键重置演示数据',
    ]
    right = {}
    for i, nm in enumerate(right_names):
        right[i] = cv.usecase(RX, ROW0 + PITCH * i, LW, RH, nm, fs=7.7)

    # ---- 关联：发单用户 -> 左列 + 顶部公共
    for i in range(len(left_names)):
        e = left[i]
        cv.assoc(u_arm, (LX - LW / 2, e['cy']))
    for k in ('login', 'demo', 'dash'):
        e = stack[k]
        cv.assoc(u_arm, (SX - SW / 2, e['cy']))

    # ---- 关联：认证骑手 -> 顶部公共 + 右列前 5 个
    for k in ('login', 'demo', 'dash'):
        e = stack[k]
        cv.assoc(r_arm, (SX + SW / 2, e['cy']))
    for i in range(5):
        e = right[i]
        cv.assoc(r_arm, (RX + LW / 2, e['cy']))

    # ---- 关联：平台管理员 -> 右列后 7 个
    for i in range(5, len(right_names)):
        e = right[i]
        cv.assoc(a_arm, (RX + LW / 2, e['cy']))

    # ---- «extend»：演示账号一键切换 -> 注册 / 登录 / 退出
    cv.dep((SX, 96 - SH / 2), (SX, 56 + SH / 2), label='')
    _txt(cv, SX + 8, 76, '«extend»', fs=6.9, ha='left')

    # ---- «include»：创建订单并托管冻结 -> 冻结计价快照（走 gutter 左车道）
    y5 = ROW0 + PITCH * 4
    y6 = ROW0 + PITCH * 5
    cv.dep((LX + LW / 2, y5), (LX + LW / 2, y6),
           label='',
           elbow=[(LX + LW / 2, y5), (218, y5), (218, y6),
                  (LX + LW / 2, y6)])
    _txt(cv, 210.5, (y5 + y6) / 2, '«include»', fs=6.6, rot=90)

    # ---- «include»：审核骑手资质申请 -> 校验申请状态（走 gutter 右车道）
    yr6 = ROW0 + PITCH * 5
    yr7 = ROW0 + PITCH * 6
    cv.dep((RX - LW / 2, yr6), (RX - LW / 2, yr7),
           label='',
           elbow=[(RX - LW / 2, yr6), (222, yr6), (222, yr7),
                  (RX - LW / 2, yr7)])
    _txt(cv, 215.5, (yr6 + yr7) / 2, '«include»', fs=6.6, rot=90)

    # ---- 模块覆盖图例
    cv.ax.text(W / 2, 587, 'M1 认证与信用 ｜ M2 需求发布与计价 ｜ '
               'M3 顺路大厅与履约 ｜ M4 超时与纠纷 ｜ M5 热力看板',
               ha='center', va='center', fontsize=6.8, color='black')

    return _finish(cv, name)


# ===========================================================================
# 图 5.1  M1 领域类图
# ===========================================================================
def build_fig5_1():
    name = 'fig5_1_m1_class.png'
    H = 630.0
    cv = _new_canvas(H, name)

    # ---------------- AuthService（全宽）
    AUTH_OPS = [
        '+ register(payload): {token, user}',
        '+ login(payload): {token, user}',
        '+ demoSwitch(studentNo): {token, user}',
        '+ submitApplication(payload): RunnerApplication',
        '+ reviewApplication(appId, payload): RunnerApplication',
        '+ applyCreditChange(userId, delta, reason): Integer',
        '+ updatePreferences(payload): User',
    ]
    auth = cv.class_box(12, 14, 408, 'AuthService', [], AUTH_OPS,
                        stereo='«service»  app/auth.py · m1_auth_credit.py')

    # ---------------- 左列：User / CreditLog
    USER_ATTR = [
        '- id: Integer {PK}',
        '- student_no: Text {UNIQUE}',
        '- password_hash: Text',
        '- name: Text',
        "- role: Text = 'user'   {user/admin}",
        "- runner_status: Text = 'NONE'",
        '- credit_score: Integer = 85',
        '- balance: Real = 100.0',
        '- preferred_pickup_id, preferred_drop_id: Integer {FK}',
        '- is_demo: Integer = 0',
    ]
    USER_OPS = [
        '+ isApprovedRunner(): Boolean',
        '+ serialize(): Map',
    ]
    user = cv.class_box(12, 146.97, 190, 'User', USER_ATTR, USER_OPS)

    CL_ATTR = [
        '- id: Integer {PK}',
        '- user_id: Integer {FK}',
        '- order_id: Integer {FK, NULL}',
        '- delta: Integer',
        '- score_after: Integer',
        '- reason: Text',
    ]
    CL_OPS = ['+ append(delta, reason): CreditLog']
    cl = cv.class_box(12, user['y1'] + 34, 190, 'CreditLog',
                      CL_ATTR, CL_OPS)

    # ---------------- 右列：SessionStore / RunnerApplication
    SS_ATTR = ['- _lock: threading.Lock', '- _tokens: Dict[str, int]']
    SS_OPS = [
        '+ issue(userId): str',
        '+ getUserId(token): int',
        '+ revoke(token): void',
        '+ clear(): void',
    ]
    ss = cv.class_box(230, 146.97, 186, 'SessionStore', SS_ATTR, SS_OPS,
                      stereo='«service»  app/auth.py')

    RA_ATTR = [
        '- id: Integer {PK}',
        '- user_id: Integer {FK}',
        '- real_name: Text',
        '- id_card_masked: Text',
        "- apply_note: Text = ''",
        "- status: Text = 'PENDING'",
        "- reject_reason: Text = ''",
        '- reviewed_by: Integer {FK, NULL}',
        '- reviewed_at: Text {NULL}',
    ]
    RA_OPS = [
        '+ approve(adminId): void',
        '+ reject(reason, adminId): void',
    ]
    ra = cv.class_box(230, ss['y1'] + 26, 186,
                      'RunnerApplication',
                      RA_ATTR, RA_OPS)

    # ---------------- CreditTier 抽象策略 + 四档子类
    y_tier = max(cl['y1'], ra['y1']) + 26
    CT_ATTR = [
        '- tier: String',
        '- maxActiveOrders: Integer',
        '- platformRate: Real',
    ]
    CT_OPS = [
        '+ getCreditTier(score): CreditTier {static}',
        '+ canGrab(activeOrders): Boolean',
    ]
    ct = cv.class_box(121, y_tier, 190, 'CreditTier', CT_ATTR, CT_OPS,
                      stereo='«abstract»  get_credit_tier()')

    sub_specs = [
        ('HighCreditTier', '优质骑手', '90~100', 8),
        ('NormalTier', '正常骑手', '80~89', 114),
        ('WatchTier', '观察骑手', '60~79', 220),
        ('FrozenTier', '冻结禁接', '0~59', 326),
    ]
    subs = []
    ys = ct['y1'] + 18
    for nm, tier, rng, sx in sub_specs:
        attrs = ["- tier: '%s'" % tier, "- scoreRange: '%s'" % rng]
        subs.append((cv.class_box(sx, ys, 98, nm, attrs, []), sx + 49))
    # 子类 -> 抽象父类 泛化（空心三角在父类端）
    targets = [155, 195, 235, 280]
    for (_b, scx), tx in zip(subs, targets):
        cv.generalize((scx, ys), (tx, ct['y1']))
    H2 = ys + subs[0][0]['h'] + 16
    cv.resize(H=H2)
    H = H2

    # ---------------- 依赖与关联
    # AuthService -> User / SessionStore（竖直线，间隙标注）
    cv.dep((80, auth['y1']), (80, user['y0']), label='')
    _txt(cv, 87, (auth['y1'] + user['y0']) / 2, '«认证»', fs=6.9, ha='left')
    cv.dep((320, auth['y1']), (320, ss['y0']), label='')
    _txt(cv, 327, (auth['y1'] + ss['y0']) / 2, '«令牌»', fs=6.9, ha='left')

    # AuthService -> RunnerApplication（右侧走廊）
    cv.dep((420, 40), (416, 322), label='',
           elbow=[(420, 40), (424, 40), (424, 322), (416, 322)])
    _txt(cv, 424, 190, '«提交/审核»', fs=6.6, rot=90)

    # AuthService -> CreditLog（左侧内走廊）
    cv.dep((12, 56), (12, cl['cy']), label='',
           elbow=[(12, 56), (8, 56), (8, cl['cy']), (12, cl['cy'])])
    _txt(cv, 8, 250, '«写审计»', fs=6.6, rot=90)

    # AuthService -> CreditTier（左侧外走廊，至抽象父类左端点）
    cv.dep((12, 34), (ct['x0'], ct['cy']), label='',
           elbow=[(12, 34), (3, 34), (3, ct['cy']), (ct['x0'], ct['cy'])])
    _txt(cv, 56, ct['cy'] - 8, '«档位解析»', fs=6.7)

    # User ◆— RunnerApplication（组合：申请人提交申请）
    cv.aggregate((user['x1'], 250), (ra['x0'], 300), '提交申请',
                 m_whole='1', m_part='0..*', filled=True,
                 elbow=[(user['x1'], 250), (216, 250), (216, 300),
                        (ra['x0'], 300)],
                 label_at=(216, 275, 90),
                 m1_at=(208, 241), m2_at=(222, 311))

    # User ◇— CreditLog（聚合：信用审计记录）
    cv.aggregate((70, user['y1']), (70, cl['y0']), '信用审计',
                 m_whole='1', m_part='0..*', filled=False,
                 label_at=(96, (user['y1'] + cl['y0']) / 2, 0),
                 m1_at=(62, user['y1'] + 7), m2_at=(62, cl['y0'] - 8))

    # UML 注释：表映射与角色判别
    _note(cv, 230, 407, 186, 34, [
        '注：表 users / runner_applications / credit_logs',
        "role ∈ {user, admin}；runner_status='APPROVED'",
        '即认证骑手；审核通过后联动 users.runner_status',
    ], fs=5.8, fold=7)

    return _finish(cv, name)


# ===========================================================================
# 图 5.2  M1 骑手实名申请与后台审核活动图
# ===========================================================================
def build_fig5_2():
    name = 'fig5_2_m1_activity_audit.png'
    H = 628.0
    cv = DynCanvas(W, H, out=os.path.join(OUT_DIR, name))
    top, bot = 8.0, H - 8.0
    LANES = [('用户', 0.0, 118.0), ('管理员', 118.0, 238.0), ('系统', 238.0, 432.0)]
    for t, xa, xb in LANES:
        cv.lane(xa, top, xb, bot, t)
    cv.lane_splits([118.0, 238.0], top, bot)

    # ---------------- 节点
    cv.node_start(62, 36)
    a1 = cv.activity(62, 72, 96, 34, '提交实名申请\n姓名/证件号/说明')
    d1 = cv.decision(310, 72, 100, 38, '已是骑手或\n待审核?')
    a_fail1 = cv.activity(397, 112, 62, 30, '返回 409\n重复申请')
    cv.node_end(397, 146, r=6.5)
    a2 = cv.activity(310, 158, 116, 38, '写入 PENDING 申请\n联动 runner_status')
    a3 = cv.activity(178, 216, 108, 36, '查看待审列表\n审核申请')
    d2 = cv.decision(178, 262, 92, 38, '审核结论?')
    a4 = cv.activity(326, 300, 132, 38, '更新为 APPROVED\nrunner_status=APPROVED')
    a5r = cv.activity(178, 352, 104, 32, '填写驳回理由')
    a6r = cv.activity(320, 352, 136, 32, '更新为 REJECTED\nrunner_status=REJECTED')
    a7r = cv.activity(62, 400, 100, 38, '查看驳回理由\n修改资料后重提')
    a5a = cv.activity(62, 462, 100, 34, '认证成功\n进入顺路大厅')
    a6a = cv.activity(62, 504, 92, 32, '发起抢单')
    d3 = cv.decision(330, 504, 136, 42, '抢单资格校验\n未认证/信用/上限?')
    a7 = cv.activity(292, 566, 92, 34, '抢单成功\nstatus=ACCEPTED')
    a8 = cv.activity(388, 566, 84, 34, '返回 403/409\n未认证或超限')
    cv.node_end(292, 604, r=6.5)
    cv.node_end(388, 604, r=6.5)

    # ---------------- 活动边
    def flow(pts, **kw):
        cv.flow(pts, **kw)

    flow([(62, 40.6), (62, 55)])
    flow([(110, 72), (260, 72)])
    flow([(360, 72), (397, 72), (397, 97)])
    flow([(310, 91), (310, 139)])
    flow([(397, 127), (397, 139.5)])
    flow([(252, 158), (178, 158), (178, 198)])
    flow([(178, 234), (178, 243)])
    flow([(224, 262), (246, 262), (246, 300), (260, 300)])
    flow([(178, 281), (178, 336)])
    flow([(230, 352), (252, 352)])
    flow([(280, 368), (280, 400), (112, 400)])
    flow([(12, 400), (7, 400), (7, 72), (14, 72)])
    flow([(392, 300), (420, 300), (420, 462), (112, 462)])
    flow([(62, 479), (62, 488)])
    flow([(108, 504), (262, 504)])
    flow([(292, 525), (292, 549)])
    flow([(398, 504), (414, 504), (414, 549)])
    flow([(292, 583), (292, 597.5)])
    flow([(388, 583), (388, 597.5)])

    # ---------------- 守卫/分支标签
    cv.txt(372, 63, '[是]', fs=6.5, ha='left', bg=True)
    cv.txt(318, 112, '[否]', fs=6.5, ha='left', bg=True)
    cv.txt(236, 251, '[通过]', fs=6.5, ha='center', bg=True)
    cv.txt(186, 302, '[驳回]', fs=6.5, ha='left', bg=True)
    cv.txt(300, 536, '[通过]', fs=6.5, ha='left', bg=True)
    cv.txt(405, 493, '[否]', fs=6.5, ha='center', bg=True)
    cv.txt(11.5, 250, '重新提交', fs=6.1, rot=90, bg=True)

    cv.report_labels()
    cv.bounds_ok()
    bad, cross = cv.report(verbose=True)
    print('[fig] %s  bad=%d cross=%d' % (name, len(bad), len(cross)))
    cv.save()
    return {'name': name, 'bad': len(bad), 'cross': len(cross), 'dyn': cv}


# ===========================================================================
# 图 5.3  M2 发单计价用例图
# ===========================================================================
def build_fig5_3():
    name = 'fig5_3_m2_usecase_pricing.png'
    H = 308.0
    cv = _new_canvas(H, name)
    cv.boundary(72, 22, 360, 294, 'M2 需求发布与智能自动计价')

    U, ly_u = _actor(cv, 38, 150, '发单用户', fs=8.4)      # arm y = 199
    A, ly_a = _actor(cv, 396, 60, '平台管理员', fs=8.4)    # arm y = 109
    u_arm = (U['right'], U['arm_y'])
    a_arm = (A['left'], A['arm_y'])

    LW, LH = 116, 30
    LCX, RCX = 142, 296
    left_rows = [
        ('查看点位与计价规则', 62),
        ('试算价格', 104),
        ('创建订单', 146),
        ('取消订单', 218),
        ('查看我的订单', 258),
    ]
    right_rows = [
        ('维护计价规则', 62),
        ('校验费率区间', 108),
        ('校验点位与价格参数', 152),
        ('托管扣款', 194),
        ('冻结计价快照', 236),
    ]
    L, R = {}, {}
    for i, (nm, y) in enumerate(left_rows):
        L[i] = cv.usecase(LCX, y, LW, LH, nm, fs=8.0)
    for i, (nm, y) in enumerate(right_rows):
        R[i] = cv.usecase(RCX, y, LW, LH, nm, fs=8.0)

    # 发单用户 -> 左列 5 个用例
    for i in range(len(left_rows)):
        cv.assoc(u_arm, (LCX - LW / 2, left_rows[i][1]))
    # 平台管理员 -> 维护计价规则
    cv.assoc(a_arm, (RCX + LW / 2, right_rows[0][1]))

    # ---- «include»
    def inc_left_to_right(src, tgt, label_at=None, label_rot=0,
                          use_edge=False):
        p1 = (LCX + LW / 2, src['cy'])
        if use_edge:
            p2 = cv.ellipse_edge(tgt, (LCX, src['cy']))
        else:
            p2 = (RCX - LW / 2, tgt['cy'])
        cv.dep(p1, p2, label='')
        if label_at:
            _txt(cv, label_at[0], label_at[1], '«include»', fs=6.2,
                 rot=label_rot, bg=True)

    # 试算价格 -> 校验点位与价格参数
    inc_left_to_right(L[1], R[2], label_at=(220, 119), label_rot=31,
                      use_edge=True)
    # 创建订单 -> 校验点位与价格参数
    inc_left_to_right(L[2], R[2], label_at=(215, 139), label_rot=5,
                      use_edge=True)
    # 创建订单 -> 托管扣款
    inc_left_to_right(L[2], R[3], label_at=(212, 170), label_rot=52)
    # 创建订单 -> 冻结计价快照
    inc_left_to_right(L[2], R[4], label_at=(220, 201), label_rot=67)

    # 维护计价规则 -> 校验费率区间（gutter 竖向）
    cv.dep((RCX - LW / 2, 62), (RCX - LW / 2, 108),
           label='',
           elbow=[(RCX - LW / 2, 62), (224, 62), (224, 108),
                  (RCX - LW / 2, 108)])
    _txt(cv, 218.5, 85, '«include»', fs=6.2, rot=90)

    return _finish(cv, name)


# ===========================================================================
# 图 5.4  M2 计价引擎、快照冻结与托管流水类图
# ===========================================================================
def build_fig5_4():
    name = 'fig5_4_m2_class_pricing.png'
    H = 634.0
    cv = _new_canvas(H, name)
    LX, LW = 12, 184
    RX, RW = 232, 180
    GAP = 24

    # ---------------- 左列
    OS_OPS = [
        '+ quote(payload): Quote',
        '+ createOrder(user, payload): Order',
        '+ cancelOrder(user, orderId): Order',
        '+ listMyOrders(user): List<Order>',
        '+ updatePricingRules(user, payload): PricingRule',
        '+ getPricingRules(): PricingRule',
    ]
    osv = cv.class_box(LX, 16, LW, 'OrderService', [], OS_OPS,
                       stereo='«service»  m2_pricing.py')
    PE_OPS = [
        '+ quotePrice(payload): Quote',
        '+ buildQuote(pickup, drop, size, peak, tip): Quote',
    ]
    pe = cv.class_box(LX, osv['y1'] + GAP, LW, 'PricingEngine', [], PE_OPS,
                      stereo='«service»')
    Q_ATTR = [
        '- pickup_loc_id, drop_loc_id: Integer',
        '- package_size: Text',
        '- is_peak: Boolean',
        '- urgent_tip: Real',
        '- base_fee, cross_zone_fee: Real',
        '- size_fee, peak_fee: Real',
        '- total_fee: Real',
        '- breakdown: List<Map>',
        '- pricing_snapshot: PricingSnapshot',
    ]
    quote = cv.class_box(LX, pe['y1'] + GAP, LW, 'Quote', Q_ATTR, ['+ toDict(): Map'])
    PR_ATTR = [
        '- id: Integer {PK, =1}',
        '- base_fee: Real = 2.00',
        '- cross_zone_fee: Real = 1.00',
        '- size_fees_json: Text',
        '- peak_fee: Real = 1.00',
        '- platform_rate: Real = 0.05',
        '- high_credit_platform_rate: Real = 0.02',
        '- insurance_rate: Real = 0.02',
        '- updated_at: Text',
    ]
    PR_OPS = [
        '+ getPricingRules(): PricingRule',
        '+ updatePricingRules(user, payload): PricingRule',
    ]
    pr = cv.class_box(LX, quote['y1'] + GAP, LW, 'PricingRule', PR_ATTR, PR_OPS)

    # ---------------- 右列
    O_ATTR = [
        '- id: Integer {PK}',
        '- order_no: Text {UNIQUE}',
        '- creator_id / runner_id: Integer {FK}',
        '- pickup_loc_id / drop_loc_id: Integer {FK}',
        '- package_size: Text',
        '- is_peak: Boolean',
        '- urgent_tip: Real',
        '- total_fee: Real',
        '- platform_fee / insurance_fee: Real',
        '- runner_income: Real',
        '- pricing_snapshot_json: Text',
        "- status: Text = 'PENDING'",
        '- verify_code: Text',
    ]
    O_OPS = ['+ isTimeout(now): Boolean', '+ applyCancel(): void']
    order = cv.class_box(RX, 16, RW, 'Order', O_ATTR, O_OPS)
    PS_ATTR = [
        '- base_fee / cross_zone_fee: Real',
        '- size_fee / peak_fee: Real',
        '- urgent_tip: Real',
        '- total_fee: Real',
        '- platform_rate: Real',
        '- high_credit_platform_rate: Real',
        '- insurance_rate: Real',
    ]
    PS_OPS = [
        '+ toJSON(): Text',
        '+ calcPlatformFee(rate): Real',
        '+ calcInsuranceFee(): Real',
    ]
    ps = cv.class_box(RX, order['y1'] + GAP, RW, 'PricingSnapshot', PS_ATTR, PS_OPS)
    FT_ATTR = [
        '- id: Integer {PK}',
        '- order_id: Integer {FK, NULL}',
        '- user_id: Integer {FK, NULL}',
        '- account_scope: Text',
        '- tx_type: Text',
        '- amount: Real',
        '- balance_after: Real',
        '- remark: Text',
        '- created_at: Text',
    ]
    FT_OPS = [
        '+ insertTx(orderId, scope, txType, amount)',
        '+ escrowBalance(): Real',
    ]
    ft = cv.class_box(RX, ps['y1'] + GAP, RW, 'FundTransaction',
                      FT_ATTR, FT_OPS)
    CL_ATTR = [
        '- id: Integer {PK}',
        '- name: Text {UNIQUE}',
        '- category: Text',
        '- zone: Text',
        '- x_coord / y_coord: Real',
    ]
    CL_OPS = ['+ getLocations(): List<CampusLocation>']
    cl = cv.class_box(RX, ft['y1'] + GAP, RW, 'CampusLocation',
                      CL_ATTR, CL_OPS)

    # ---------------- 依赖 / 关联 / 组合
    # OrderService -> PricingEngine
    cv.dep((90, osv['y1']), (90, pe['y0']), label='')
    _txt(cv, 97, (osv['y1'] + pe['y0']) / 2, '«调用»', fs=6.9, ha='left')

    # OrderService -> Order（横穿 gutter）
    cv.dep((LX + LW, 64), (RX, 64), label='')
    _txt(cv, 214, 64, '«下单»', fs=6.8)

    # OrderService -> PricingRule（左侧走廊）
    cv.dep((LX, 42), (LX, pr['cy']), label='',
           elbow=[(LX, 42), (5, 42), (5, pr['cy']), (LX, pr['cy'])])
    _txt(cv, 8.2, 270, '«维护规则»', fs=6.4, rot=90)

    # PricingEngine -> PricingRule（gutter 车道 x=201）
    cv.dep((LX + LW, 168), (LX + LW, pr['y0'] + 58), label='',
           elbow=[(LX + LW, 168), (201, 168), (201, pr['y0'] + 58),
                  (LX + LW, pr['y0'] + 58)])
    _txt(cv, 201, 300, '«读取规则»', fs=6.4, rot=90)

    # PricingEngine -> PricingSnapshot（gutter 车道 x=224）
    cv.dep((LX + LW, 148), (RX, ps['cy']), label='',
           elbow=[(LX + LW, 148), (224, 148), (224, ps['cy']), (RX, ps['cy'])])
    _txt(cv, 224, 215, '«生成快照»', fs=6.4, rot=90)

    # PricingEngine -> CampusLocation（gutter 车道 x=207）
    cv.dep((LX + LW, 158), (RX, cl['cy']), label='',
           elbow=[(LX + LW, 158), (207, 158), (207, cl['cy']), (RX, cl['cy'])])
    _txt(cv, 207, 330, '«片区比对»', fs=6.4, rot=90)

    # PricingEngine -> Quote（左列竖向）
    cv.dep((90, pe['y1']), (90, quote['y0']), label='')
    _txt(cv, 97, (pe['y1'] + quote['y0']) / 2, '«计算生成»', fs=6.9, ha='left')

    # Order ◆— PricingSnapshot（组合：冻结快照）
    cv.aggregate((262, order['y1']), (262, ps['y0']), '冻结快照',
                 m_whole='1', m_part='1', filled=True,
                 label_at=(300, (order['y1'] + ps['y0']) / 2, 0),
                 m1_at=(254, order['y1'] + 7), m2_at=(254, ps['y0'] - 7))

    # Order — FundTransaction（右侧走廊 x=419）
    y_ft = ft['cy']
    cv.assoc((RX + RW, 90), (RX + RW, y_ft),
             elbow=[(RX + RW, 90), (419, 90), (419, y_ft), (RX + RW, y_ft)],
             name='产生', label_at=(419, 255, 90))
    _txt(cv, 421.5, 104, '1', fs=6.9, italic=False)
    _txt(cv, 421.5, y_ft - 26, '0..*', fs=6.9, italic=False)

    # 注释：表映射与快照冻结约束
    _note(cv, 12, 520, 184, 76, [
        '注：表映射与快照冻结约束',
        'PricingRule → pricing_rules',
        'Order → orders',
        'FundTransaction → fund_transactions',
        'CampusLocation → campus_locations',
        'Order 通过 pricing_snapshot_json 冻结快照',
        '管理员修改规则仅影响之后新发布的订单',
    ], fs=6.1, fold=8)

    return _finish(cv, name)


# ===========================================================================
# main
# ===========================================================================
BUILDERS = {
    'fig5_0': build_fig5_0,
    'fig5_1': build_fig5_1,
    'fig5_2': build_fig5_2,
    'fig5_3': build_fig5_3,
    'fig5_4': build_fig5_4,
}


def main(argv):
    os.makedirs(OUT_DIR, exist_ok=True)
    keys = argv or list(BUILDERS)
    for k in keys:
        if k not in BUILDERS:
            raise SystemExit('unknown figure key: %s (use %s)' %
                             (k, ', '.join(BUILDERS)))
    for k in keys:
        BUILDERS[k]()


if __name__ == '__main__':
    main(sys.argv[1:])
