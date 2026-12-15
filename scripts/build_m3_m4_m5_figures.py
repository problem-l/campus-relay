# -*- coding: utf-8 -*-
"""
Block 2 模块详细设计图 B（M3 + M4 + M5，共 7 张，300dpi PNG）。

运行：
    python scripts/build_m3_m4_m5_figures.py
    python scripts/build_m3_m4_m5_figures.py --only fig5_5

输出（相对仓库根目录，自动覆盖）：
    figures/modules/fig5_5_m3_state_order.png      订单 9 状态与独立超时预警状态机图
    figures/modules/fig5_6_m3_seq_grab.png         防并发乐观锁抢单顺序图
    figures/modules/fig5_7_m3_activity_swimlane.png 三方泳道履约活动图
    figures/modules/fig5_8_m4_activity_dispute.png 超时、单次延时与纠纷仲裁活动图
    figures/modules/fig5_9_m4_seq_arbitration.png  管理员仲裁单事务顺序图
    figures/modules/fig5_10_m5_usecase_dashboard.png M5 看板用例图
    figures/modules/fig5_11_m5_seq_analytics.png   多维聚合与零依赖看板渲染顺序图

约定：
  * 画布宽 432pt = 6.0in = 15.24cm，Word 版心 1:1 插入；字号即文档字号。
  * 中文统一使用 Microsoft YaHei（lib/uml_render.py 的 FONT_CN），300dpi。
  * 画法严格对齐 design/01~04：9 状态枚举、错误码 ORDER_ALREADY_TAKEN /
    INVALID_STATE_TRANSITION / DISPUTE_ALREADY_RESOLVED 等。
  * 每张图保存后立即做几何自检：连线穿框 / 标签压盖 / 越界。
"""

import argparse
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)
ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, 'figures', 'modules')

from uml_render import (Canvas, text_em, LW_BOX, LW_LINE,  # noqa: E402
                        DASH_DEP, FONT_CN)  # noqa: F401
from uml_dyn import (DynCanvas, FS_MSG, FS_GUARD, FS_ACT, FS_LANE,  # noqa: E402
                     ACT_W, LANE_HEAD_H)  # noqa: F401

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import (Ellipse, FancyBboxPatch, Polygon,  # noqa: E402
                                Rectangle, Circle)
from matplotlib.lines import Line2D  # noqa: E402

W = 432.0
DPI = 300

FS_SMALL = 6.2       # 注释正文
FS_LABEL = 6.5       # 状态机迁移标签 / 段内说明
FS_STATE_EN = 7.4    # 状态英文枚举
FS_STATE_CN = 6.2    # 状态中文含义


# ============================================================ 通用工具
_TOKEN_RE = re.compile(r"[A-Za-z0-9_@#.$%&+\-*/=<>'\"()\[\]{}:,.;!?|~^]+|\s+|.", re.S)
_CLOSE_PUNCT = '，。；：、）》」』】！？,.;:!?'
_OPEN_PUNCT = '（《「『【'


def _wrap_raw(s, fs, max_w):
    """按给定字号把文本折行，使每行估算宽度不超过 max_w（单位与画布一致=pt）。"""
    out = []
    for raw in str(s).split('\n'):
        tokens = _TOKEN_RE.findall(raw)
        line = ''
        for tok in tokens:
            if tok.isspace():
                if line and not line.endswith(' '):
                    line += ' '
                continue
            trial = line + tok
            if text_em(trial) * fs <= max_w or not line:
                # 单个 token 过长时强制拆字
                if text_em(tok) * fs > max_w:
                    for ch in tok:
                        if line and text_em(line + ch) * fs > max_w:
                            out.append(line.rstrip())
                            line = ch
                        else:
                            line += ch
                else:
                    line = trial
            else:
                out.append(line.rstrip())
                line = tok
        out.append(line.rstrip())
    return out


def wrap_text(s, fs, max_w):
    """折行后做中文避头尾修正：收尾标点不落行首、开头标点不落行尾。"""
    lines = _wrap_raw(s, fs, max_w)
    fixed = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        # 行首是收尾标点 -> 并回上一行；行尾是开头标点 -> 移到下一行
        if fixed and ln[0] in _CLOSE_PUNCT:
            fixed[-1] += ln[0]
            ln = ln[1:].lstrip()
            if not ln:
                continue
        while fixed and fixed[-1] and fixed[-1][-1] in _OPEN_PUNCT:
            ch = fixed[-1][-1]
            fixed[-1] = fixed[-1][:-1]
            ln = ch + ln
        fixed.append(ln)
    return fixed


def lbl(cv, x, y, s, fs=FS_LABEL, ha='center', va='center', bold=False,
        italic=False, bg=True, rot=0):
    """登记式标签（供 report_labels 自检）。"""
    cv.txt(x, y, s, fs=fs, ha=ha, va=va, rot=rot, bg=bg, bold=bold,
           italic=italic)


def arrow(cv, pts, dashed=False, lw=1.15, head=True, hs=7.0, style='open'):
    """折线箭头：端点已由调用方裁剪到图元边界。"""
    cv._poly(pts, dashed=dashed, lw=lw)
    if head:
        d = (pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
        cv.arrow_head(pts[-1], d, style, size=cv.pt(hs))


def note_box(cv, x0, y0, w, title, body, fs=FS_SMALL, pad=5.0, fill='#FFFFFF',
             reg_solid=True, line_gap=1.32):
    """UML 注释框（右上折角）。返回 x0/y0/x1/y1 供锚点计算。"""
    maxw = w - 2 * pad - 2.0
    lines = []
    if title:
        lines.append(('H', title))
    for ln in wrap_text(body, fs, maxw):
        lines.append(('B', ln))
    line_h = fs * line_gap
    h = 2 * pad + len(lines) * line_h + (1.0 if title else 0.0)
    fold = 7.0
    pts = [(x0, y0), (x0 + w - fold, y0), (x0 + w, y0 + fold),
           (x0 + w, y0 + h), (x0, y0 + h)]
    cv.ax.add_patch(Polygon(pts, closed=True, fc=fill, ec='black', lw=1.0,
                            zorder=4))
    cv.ax.add_line(Line2D([x0 + w - fold, x0 + w - fold, x0 + w],
                          [y0, y0 + fold, y0 + fold],
                          color='black', lw=0.9, zorder=5))
    yy = y0 + pad
    for kind, line in lines:
        if kind == 'H':
            lbl(cv, x0 + pad, yy + line_h * 0.45, line, fs=fs + 0.4, ha='left',
                va='center', bold=True, bg=False)
        else:
            lbl(cv, x0 + pad, yy + line_h * 0.45, line, fs=fs, ha='left',
                va='center', bg=False)
        yy += line_h
    if reg_solid:
        cv.boxes.append(('note:' + (title or body)[:10], x0, y0, x0 + w,
                         y0 + h))
        cv.solids.append(('note:' + (title or body)[:10], x0, y0, x0 + w,
                          y0 + h))
    return {'x0': x0, 'y0': y0, 'x1': x0 + w, 'y1': y0 + h, 'w': w, 'h': h,
            'cx': x0 + w / 2, 'cy': y0 + h / 2}


def usecase_shape(cv, cx, cy, w, h, text, fs=7.0):
    """登记式用例椭圆（返回椭圆 dict，与 Canvas.usecase 结构一致）。"""
    cv.ax.add_patch(Ellipse((cx, cy), w, h, fill=True, fc='white',
                            ec='black', lw=LW_BOX, zorder=2))
    cv.txt(cx, cy, text, fs=fs, bg=False, zorder=6)
    cv.boxes.append((text.replace('\n', ' ')[:14], cx - w / 2, cy - h / 2,
                     cx + w / 2, cy + h / 2))
    cv.solids.append((text.replace('\n', ' ')[:14], cx - w / 2, cy - h / 2,
                      cx + w / 2, cy + h / 2))
    return {'cx': cx, 'cy': cy, 'rx': w / 2, 'ry': h / 2}


def actor_reg(cv, cx, top, label, scale=0.8, fs=8.0, label_dy=None, solid=True):
    """火柴人参与者 + 登记标签；返回 actor dict 与登记包围盒。"""
    a = cv.actor(cx, top, '', scale=scale)
    ly = a['bottom'] + 16 * scale + (label_dy or 0.0)
    cv.txt(cx, ly, label, fs=fs, bg=False, zorder=9)
    if solid:
        cv.boxes.append(('actor:' + label, a['left'], a['top'] - 2,
                         a['right'], a['bottom'] + 1))
        cv.solids.append(('actor:' + label, a['left'], a['top'] - 2,
                          a['right'], a['bottom'] + 1))
    a['label_y'] = ly
    return a


def assoc_line(cv, a, el, side='left', dashed=False):
    """参与者到用例的关联线（从手臂端到椭圆边缘）。"""
    if side == 'left':
        p1 = (a['right'], a['arm_y'])
        p2 = cv.ellipse_edge(el, p1)
    else:
        p1 = (a['left'], a['arm_y'])
        p2 = cv.ellipse_edge(el, p1)
    if dashed:
        cv.dep(p1, p2, label='')
    else:
        cv.assoc(p1, p2)
    return p1, p2


def finish(cv, path):
    """统一自检与保存。"""
    bad, cross = cv.report(verbose=True)
    cv.report_labels(verbose=True)
    cv.bounds_ok(verbose=True)
    cv.save(path)
    return cv


# ============================================================ fig5_5 状态机
def build_fig5_5():
    """订单 9 状态机 + 独立超时预警 / 取件码销毁 / 版本合法迁移注释。"""
    H = 394.0
    out = os.path.join(OUT_DIR, 'fig5_5_m3_state_order.png')
    cv = DynCanvas(W, H, out=out, dpi=DPI)

    SW, SH = 90.0, 36.0
    CX = 175.0
    ys = {'PENDING': 46.0, 'ACCEPTED': 106.0, 'PICKED_UP': 166.0,
          'DELIVERED': 226.0, 'COMPLETED': 286.0}
    pos = {
        'CANCELLED': (50.0, 46.0), 'DISPUTED': (50.0, 166.0),
        'RESOLVED_REFUND': (75.0, 340.0),
        'RESOLVED_RELEASE': (245.0, 340.0),
    }
    cn = {'PENDING': '待接单', 'ACCEPTED': '已接单待取件',
          'PICKED_UP': '已取件配送中', 'DELIVERED': '已送达待核验',
          'COMPLETED': '已完成结算', 'CANCELLED': '已取消',
          'DISPUTED': '纠纷冻结仲裁中', 'RESOLVED_REFUND': '退款/赔付结案',
          'RESOLVED_RELEASE': '放款结案'}
    finals = {'COMPLETED', 'CANCELLED', 'RESOLVED_REFUND', 'RESOLVED_RELEASE'}

    N = {}

    def state(name, cx, cy):
        terminal = name in finals
        cv.ax.add_patch(FancyBboxPatch(
            (cx - SW / 2, cy - SH / 2), SW, SH,
            boxstyle='round,pad=0,rounding_size=7', fill=True, fc='white',
            ec='black', lw=1.35, zorder=3))
        if terminal:
            cv.ax.add_patch(FancyBboxPatch(
                (cx - SW / 2 + 2.6, cy - SH / 2 + 2.6), SW - 5.2, SH - 5.2,
                boxstyle='round,pad=0,rounding_size=5', fill=False,
                ec='black', lw=0.85, zorder=4))
        cv.txt(cx, cy - 6.6, name, fs=FS_STATE_EN, bold=True, bg=False,
               zorder=7)
        cv.txt(cx, cy + 7.6, cn[name], fs=FS_STATE_CN, bg=False, zorder=7)
        cv.boxes.append((name, cx - SW / 2, cy - SH / 2, cx + SW / 2,
                         cy + SH / 2))
        cv.solids.append((name, cx - SW / 2, cy - SH / 2, cx + SW / 2,
                          cy + SH / 2))
        N[name] = {'cx': cx, 'cy': cy, 'x0': cx - SW / 2, 'x1': cx + SW / 2,
                   'y0': cy - SH / 2, 'y1': cy + SH / 2}

    for n in ('PENDING', 'ACCEPTED', 'PICKED_UP', 'DELIVERED', 'COMPLETED'):
        state(n, CX, ys[n])
    for n, (cx, cy) in pos.items():
        state(n, cx, cy)

    # 初始状态
    cv.ax.add_patch(Circle((CX, 13.0), 4.8, fc='black', ec='black', zorder=4))
    arrow(cv, [(CX, 17.8), (CX, N['PENDING']['y0'])], hs=7.0)
    lbl(cv, CX + 6, 20.0, 'create', fs=6.4, ha='left', italic=True)

    def edge(pts, label=None, at=None, fs=FS_LABEL, ha='left', dashed=False,
             lb_ha='left'):
        arrow(cv, pts, dashed=dashed)
        if label:
            x, y = at if at else ((pts[0][0] + pts[-1][0]) / 2,
                                  (pts[0][1] + pts[-1][1]) / 2)
            lbl(cv, x, y, label, fs=fs, ha=lb_ha, va='center')

    # 正常主链路
    edge([(N['PENDING']['x0'], 46), (N['CANCELLED']['x1'], 46)],
         '取消/退款', (112.5, 37.5), lb_ha='center')
    edge([(CX, N['PENDING']['y1']), (CX, N['ACCEPTED']['y0'])],
         '抢单', (CX + 5, 76), lb_ha='left')
    edge([(CX, N['ACCEPTED']['y1']), (CX, N['PICKED_UP']['y0'])],
         '取件', (CX + 5, 136), lb_ha='left')
    edge([(CX, N['PICKED_UP']['y1']), (CX, N['DELIVERED']['y0'])],
         '送达', (CX + 5, 196), lb_ha='left')
    edge([(CX, N['DELIVERED']['y1']), (CX, N['COMPLETED']['y0'])],
         '核验码通过\n并结算', (CX + 5, 256), lb_ha='left')
    # 弃单：ACCEPTED -> PENDING（右侧回环）
    edge([(N['ACCEPTED']['x1'], 116), (258, 116), (258, 54),
          (N['PENDING']['x1'], 54)], '弃单 -5 分', (262, 85), lb_ha='left')
    # 纠纷发起：ACCEPTED / PICKED_UP / DELIVERED -> DISPUTED
    edge([(N['ACCEPTED']['x0'], 106), (120, 106), (120, 136), (25, 136),
          (25, N['DISPUTED']['y0'])], '发起纠纷', (72, 129), lb_ha='center')
    edge([(N['PICKED_UP']['x0'], 163), (N['DISPUTED']['x1'], 163)],
         '发起纠纷', (112.5, 156.5), lb_ha='center')
    edge([(N['DELIVERED']['x0'], 226), (112, 226), (112, 176),
          (N['DISPUTED']['x1'], 176)], '发起纠纷', (116, 201), lb_ha='left')
    # 仲裁分支：DISPUTED -> RESOLVED_*
    edge([(35, N['DISPUTED']['y1']), (35, 240), (75, 240), (75, 322)],
         '裁决退款/赔付', (79, 285), lb_ha='left')
    edge([(80, N['DISPUTED']['y1']), (80, 312), (245, 312), (245, 322)],
         '裁决驳回并放款', (163, 318.5), lb_ha='center')

    # 右侧注释（UML note + 虚线锚点）
    n1 = note_box(cv, 300, 22, 128, '合法迁移与版本',
                  '每次迁移校验 from_status 与 version，成功后 version+1；'
                  '非法迁移或版本不匹配返回 409 '
                  'INVALID_STATE_TRANSITION。',
                  fs=FS_SMALL)
    arrow(cv, [(300, 44), (N['PENDING']['x1'], 44)], dashed=True, head=False)
    n2 = note_box(cv, 300, 130, 128, '独立超时预警（不是状态）',
                  'is_timeout = (now > deadline_at) 且 status 为 '
                  'ACCEPTED / PICKED_UP / DELIVERED；仅标红预警，'
                  '不改写订单状态。', fs=FS_SMALL)
    arrow(cv, [(300, 166), (N['PICKED_UP']['x1'], 166)], dashed=True,
          head=False)
    n3 = note_box(cv, 300, 244, 128, '取件码终态销毁',
                  "进入 COMPLETED / CANCELLED / RESOLVED_* 的同一事务置 "
                  "pickup_code = ''，仅保留 pickup_code_masked。",
                  fs=FS_SMALL)
    arrow(cv, [(300, 286), (N['COMPLETED']['x1'], 286)], dashed=True,
          head=False)

    # 图例（右下）
    ly = 336.0
    cv.ax.add_patch(Circle((306, ly), 4.0, fc='black', ec='black', zorder=4))
    lbl(cv, 316, ly, '初始状态（create）', fs=6.2, ha='left', bg=False)
    cv.ax.add_patch(Rectangle((302, ly + 14), 16, 10, fill=False,
                              ec='black', lw=1.2, zorder=4))
    cv.ax.add_patch(Rectangle((303.6, ly + 15.6), 12.8, 6.8, fill=False,
                              ec='black', lw=0.8, zorder=4))
    lbl(cv, 322, ly + 19, '双线框 = 终态', fs=6.2, ha='left', bg=False)

    return finish(cv, out)




# ============================================================ 顺序图渲染器
def obj_lifeline(cv, x, top, lines, stereo=None, w=64.0, fs=7.2, line_h=9.2,
                 pad=4.2, underline=True):
    """对象生命线头框（支持多行，带下划线）；返回布局 dict。"""
    if isinstance(lines, str):
        lines = [lines]
    sh = 9.0 if stereo else 0.0
    h = 2 * pad + line_h * len(lines) + sh
    cv.ax.add_patch(Rectangle((x - w / 2, top), w, h, fill=True, fc='white',
                              ec='black', lw=LW_BOX, zorder=3))
    if stereo:
        cv.txt(x, top + sh * 0.55, stereo, fs=6.2, italic=True, bg=False,
               color='#333', zorder=9)
    cy0 = top + sh + pad
    for i, ln in enumerate(lines):
        f = fs if i == 0 else fs - 0.5
        cy = cy0 + line_h * (i + 0.5)
        cv.txt(x, cy, ln, fs=f, bg=False, zorder=9)
        if underline:
            wl = text_em(ln) * f
            cv.ax.add_line(Line2D([x - wl / 2, x + wl / 2],
                                  [cy + f * 0.55, cy + f * 0.55],
                                  color='black', lw=0.9, zorder=10))
    return {'cx': x, 'top': top, 'y0': top, 'y1': top + h, 'bottom': top + h,
            'x0': x - w / 2, 'x1': x + w / 2}


def _msg_lines(m):
    return str(m.get('text', '')).count('\n') + 1


def render_sequence(out, lifes, msgs, acts, frames, y0=74.0, pitch=18.5,
                    extras=None, tail=16.0, notes=(), note_gap=18.0,
                    frame_top_pad=0.0):
    """通用顺序图渲染。

    lifes : [{'kind':'actor'|'obj', 'x':.., 'label':.., 'stereo':.., 'w':..,
              'fs':..}]
    msgs  : [{'kind':'sync'|'return'|'self', 's':idx, 'd':idx, 'text':..,
              'fs':.., 'dir':'R'|'L', 'guard':..}]
    acts  : [(life_idx, r0, r1)]  r 索引按消息行
    frames: [{'tag','x0','x1','guard','r0','r1','top_off','bot_off',
              'seps':[(row, guard, off)]}]
    notes : [{'x0','y0','w','title','body','fs'}]（y0 为 null 时排在末尾）
    """
    extras = extras or {}
    ys = []
    yy = y0
    for i, m in enumerate(msgs):
        if i == 0:
            ys.append(yy)
            continue
        prev = msgs[i - 1]
        fs = m.get('fs', FS_MSG)
        nl = _msg_lines(m)
        gap = pitch + (nl - 1) * (fs * 1.28) + extras.get(i, 0.0)
        if prev.get('kind') == 'self':
            gap += 13.0
        yy += gap
        ys.append(yy)
    last_y = ys[-1]
    # 预计算注释高度，确定画布高度
    note_hs = []
    for nt in notes:
        fs = nt.get('fs', FS_SMALL)
        maxw = nt['w'] - 2 * 5.0 - 2.0
        nlines = len(wrap_text(nt.get('body', ''), fs, maxw)) + (1 if nt.get('title') else 0)
        note_hs.append(2 * 5.0 + nlines * fs * 1.32 + (1.0 if nt.get('title') else 0))
    note_total = sum(h + 8.0 for h in note_hs)
    H = last_y + tail + (note_gap + note_total if notes else 0.0) + 6.0
    if frames:
        H = max(H, last_y + tail + 6.0)
    cv = DynCanvas(W, H, out=out, dpi=DPI)

    # 生命线头
    life = []
    for i, lf in enumerate(lifes):
        x = lf['x']
        if lf['kind'] == 'actor':
            life.append(cv.lifeline_actor(x, lf.get('top', 10.0), lf['label'],
                                          scale=lf.get('scale', 0.55),
                                          fs=lf.get('fs', 7.4)))
        else:
            life.append(obj_lifeline(
                cv, x, lf.get('top', 12.0), lf['label'],
                stereo=lf.get('stereo'), w=lf.get('w', 64.0),
                fs=lf.get('fs', 7.2)))
    # 激活条
    for (idx, r0, r1) in acts:
        cv.activation(lifes[idx]['x'], ys[r0] - 8.0, ys[r1] + 8.0)
    # 生命线虚线（激活区间留空）
    for i, lf in enumerate(lifes):
        spans = sorted((ys[a[1]] - 8.0, ys[a[2]] + 8.0)
                       for a in acts if a[0] == i)
        y = life[i]['bottom']
        for s0, s1 in spans:
            if s0 > y + 1:
                cv.lifeline_down(lf['x'], y, s0)
            y = max(y, s1)
        if y < H - 6:
            cv.lifeline_down(lf['x'], y, H - 6)

    def active(idx, row):
        return any(a[0] == idx and a[1] <= row <= a[2] for a in acts)

    hw = ACT_W / 2
    for r, m in enumerate(msgs):
        yy = ys[r]
        kind = m.get('kind', 'sync')
        fs = m.get('fs', FS_MSG)
        text = m['text']
        if kind == 'self':
            s = m['s']
            out_x = hw if active(s, r) else 0.0
            cv.msg_self(lifes[s]['x'], yy, text, kind='sync',
                        dx=m.get('dx', 20.0), dy=m.get('dy', 13.0),
                        d=m.get('dir', 'R'), out=out_x, fs=fs)
            continue
        s, d = m['s'], m['d']
        sign = 1.0 if d > s else -1.0
        sx = lifes[s]['x'] + (hw * sign if active(s, r) else 0.0)
        tx = lifes[d]['x'] - (hw * sign if active(d, r) else 0.0)
        cv.msg(sx, tx, yy, text, kind=kind, above=True,
               guard=m.get('guard', ''), fs=fs, label_dx=m.get('label_dx', 0.0))

    # 组合片段
    for f in frames:
        r0, r1 = f['r0'], f['r1']
        fy0 = ys[r0] - f.get('top_off', 36.0)
        fy1 = ys[r1] + f.get('bot_off', 8.0)
        seps = [(ys[r] - off, g) for (r, g, off) in f.get('seps', [])]
        cv.fragment(f['x0'], fy0, f['x1'], fy1, tag=f['tag'],
                    guard=f.get('guard', ''), seps=seps)

    # 注释
    ny = last_y + tail + note_gap
    for nt, nh in zip(notes, note_hs):
        x0 = nt['x0']
        y0n = nt.get('y0') or ny
        nb = note_box(cv, x0, y0n, nt['w'], nt.get('title'), nt.get('body', ''),
                      fs=nt.get('fs', FS_SMALL))
        if nt.get('anchor'):
            ax_, ay_ = nt['anchor']
            arrow(cv, [(nb['cx'], nb['y0']), (ax_, ay_)], dashed=True, head=False)
        ny = y0n + nb['h'] + 8.0
    return cv, ys, H


# ============================================================ fig5_10 用例图
def build_fig5_10():
    """M5 校园热力与收益看板用例图（三类角色 + 角色化数据范围注释）。"""
    H = 402.0
    out = os.path.join(OUT_DIR, 'fig5_10_m5_usecase_dashboard.png')
    cv = DynCanvas(W, H, out=out, dpi=DPI)

    bx0, by0, bx1, by1 = 96.0, 16.0, 424.0, 390.0
    cv.ax.add_patch(Rectangle((bx0, by0), bx1 - bx0, by1 - by0, fill=False,
                              ec='black', lw=1.35, zorder=0))
    cv.txt((bx0 + bx1) / 2, by0 + 11, 'M5 校园接单热力与收益数据看板',
           fs=8.4, bold=True, bg=False, zorder=5)

    # 主用例 + 5 个 include 用例
    main = usecase_shape(cv, 160, 166, 118, 66,
                         '查看数据看板总览\n（按角色脱敏）', fs=7.2)
    ucs = [
        ('查看 KPI 总览\n总单量/完单/准时率/活跃纠纷', 62),
        ('查看 24h 趋势\n按小时分桶的发单/完单曲线', 114),
        ('查看路线热力矩阵\n驿站→楼栋矩阵与热门路线', 166),
        ('查看骑手收益/信用榜\n收益、信用分与准时率', 218),
        ('查看保障金池与资金流水\n保障金池余额、平台抽成与流水', 270),
    ]
    els = []
    for text, cy in ucs:
        els.append(usecase_shape(cv, 328, cy, 158, 36, text, fs=6.6))

    # include 依赖：主用例 -> 5 个被包含用例（统一落到各椭圆最左点）
    lab_xs = [236.0, 236.0, 236.0, 236.0, 236.0]
    for el, lx in zip(els, lab_xs):
        p2 = (el['cx'] - el['rx'], el['cy'])
        p1 = cv.ellipse_edge(main, p2)
        cv.dep(p1, p2, label='')
        t = (lx - p1[0]) / (p2[0] - p1[0])
        ly = p1[1] + t * (p2[1] - p1[1]) - 6.8
        lbl(cv, lx, ly, '«include»', fs=5.9, italic=True)

    # 三类角色
    actors = {}
    actors['user'] = actor_reg(cv, 42, 54, '发单用户（普通用户）', scale=0.78,
                               fs=7.6)
    actors['runner'] = actor_reg(cv, 42, 156, '认证骑手', scale=0.78, fs=7.6)
    actors['admin'] = actor_reg(cv, 42, 258, '平台管理员', scale=0.78, fs=7.6)
    for key, a in actors.items():
        p1 = (a['right'], a['arm_y'])
        p2 = cv.ellipse_edge(main, p1)
        cv.assoc(p1, p2)

    # 角色范围注释（系统边界内左下空白区，虚线锚定主用例）
    n1 = note_box(
        cv, 104, 304, 134, '角色化数据范围',
        '三类角色登录后均可查看；管理员含全量流水（50 条）与完整学号；'
        '普通用户/骑手脱敏（学号前 4 位+****）；骑手可见个人收益与准时率。',
        fs=5.9)
    arrow(cv, [(n1['cx'], n1['y0']), (160, 199)], dashed=True, head=False)
    lbl(cv, 108, 378, '数据来源：GET /api/dashboard/overview（只读，无写事务）',
        fs=5.9, ha='left', bg=False)

    return finish(cv, out)



# ============================================================ fig5_6 抢单顺序图
def build_fig5_6():
    """防并发乐观锁抢单顺序图：BEGIN IMMEDIATE + 条件 UPDATE + alt 成功/冲突。"""
    out = os.path.join(OUT_DIR, 'fig5_6_m3_seq_grab.png')
    lifes = [
        {'kind': 'actor', 'x': 34.0, 'label': '认证骑手 Runner', 'fs': 6.9,
         'scale': 0.55},
        {'kind': 'obj', 'x': 126.0, 'label': ':API / Router',
         'stereo': '«boundary»', 'w': 74.0},
        {'kind': 'obj', 'x': 232.0, 'label': ':OrderService',
         'stereo': '«control»', 'w': 76.0},
        {'kind': 'obj', 'x': 356.0, 'label': ':SQLite',
         'stereo': '«database»', 'w': 62.0},
    ]
    msgs = [
        {'kind': 'sync', 's': 0, 'd': 1, 'fs': 6.0,
         'text': 'POST /api/orders/{id}/grab\nX-Session-Token, version'},
        {'kind': 'sync', 's': 1, 'd': 2, 'fs': 6.8,
         'text': 'grab_order(user, order_id,\nversion)'},
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 6.8,
         'text': 'BEGIN IMMEDIATE（获取写锁）'},
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 6.1,
         'text': '读取订单与骑手：status、version、\n'
                 'runner_status、credit_score、在途数'},
        {'kind': 'return', 's': 3, 'd': 2, 'fs': 6.8,
         'text': 'order 行、runner 行'},
        {'kind': 'self', 's': 2, 'fs': 5.9, 'dir': 'R', 'dx': 12.0,
         'text': '自检：APPROVED 资格、\n'
                 '禁抢自单、credit_score>=60、\n在途单数<信用档位上限'},
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 6.0,
         'text': "UPDATE orders SET runner_id=?,\n"
                 "status='ACCEPTED', accepted_at=?,\n"
                 "version=version+1 WHERE id=? AND\n"
                 "status='PENDING' AND version=?"},
        {'kind': 'return', 's': 3, 'd': 2, 'fs': 6.8, 'text': 'rowcount'},
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 6.5,
         'text': "INSERT order_logs（action='grab',\nPENDING→ACCEPTED）"},
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 6.8, 'text': 'COMMIT'},
        {'kind': 'sync', 's': 2, 'd': 1, 'fs': 6.0,
         'text': "返回订单详情\nstatus='ACCEPTED',\nversion=version+1"},
        {'kind': 'sync', 's': 1, 'd': 0, 'fs': 5.9,
         'text': "200 {ok:true,\ndata:{status:'ACCEPTED'}}"},
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 6.7, 'text': 'ROLLBACK'},
        {'kind': 'sync', 's': 2, 'd': 1, 'fs': 5.8,
         'text': "AppError(409,\n'ORDER_ALREADY_TAKEN')\n"
                 "'手慢了，该订单已被其他骑手抢走'"},
        {'kind': 'sync', 's': 1, 'd': 0, 'fs': 5.9,
         'text': "409 {ok:false,\nerror:{code:\n'ORDER_ALREADY_TAKEN'}}"},
    ]
    acts = [(1, 0, 14), (2, 1, 13), (3, 2, 12)]
    frames = [{
        'tag': 'alt', 'x0': 6.0, 'x1': 428.0,
        'guard': '[rowcount=1 成功]',
        'r0': 8, 'r1': 14, 'top_off': 20.0, 'bot_off': 10.0,
        'seps': [(12, '[rowcount=0 冲突]', 28.0)],
    }]
    cv, ys, H = render_sequence(out, lifes, msgs, acts, frames,
                                y0=100.0, extras={8: 10.0, 12: 24.0})
    return finish(cv, out)



# ============================================================ fig5_11 看板顺序图
def build_fig5_11():
    """多维聚合与零依赖看板渲染顺序图（Browser → API → SQLite → JSON → SVG/Canvas）。"""
    out = os.path.join(OUT_DIR, 'fig5_11_m5_seq_analytics.png')
    lifes = [
        {'kind': 'actor', 'x': 32.0, 'label': 'Browser（浏览器）', 'fs': 6.8,
         'scale': 0.55},
        {'kind': 'obj', 'x': 128.0, 'label': ':Dashboard API',
         'stereo': '«boundary»', 'w': 76.0},
        {'kind': 'obj', 'x': 252.0, 'label': ':SQLite',
         'stereo': '«database»', 'w': 60.0},
        {'kind': 'obj', 'x': 374.0, 'label': ':SVG / Canvas 渲染器',
         'stereo': '«boundary»', 'w': 86.0},
    ]
    msgs = [
        {'kind': 'sync', 's': 0, 'd': 1, 'fs': 6.0,
         'text': 'GET /api/dashboard/overview\nX-Session-Token'},
        {'kind': 'self', 's': 1, 'fs': 6.0, 'dir': 'R', 'dx': 10.0,
         'text': "鉴权：取当前登录用户\nrole == 'admin' → is_admin"},
        {'kind': 'sync', 's': 1, 'd': 2, 'fs': 5.9,
         'text': 'orders 聚合：总单量/完单数/准时率；\n'
                 '24h 趋势按 created_at 小时分桶'},
        {'kind': 'sync', 's': 1, 'd': 2, 'fs': 6.0,
         'text': 'fund_transactions 聚合：保障金池、\n平台抽成与最近流水'},
        {'kind': 'sync', 's': 1, 'd': 2, 'fs': 6.0,
         'text': 'users LEFT JOIN orders 聚合：\n骑手收益/信用 Top 榜与准时率'},
        {'kind': 'sync', 's': 1, 'd': 2, 'fs': 5.9,
         'text': 'campus_locations × orders 聚合：\n驿站→楼栋路线矩阵（4×6）'},
        {'kind': 'return', 's': 2, 'd': 1, 'fs': 6.6,
         'text': '返回聚合行（只读，无写事务）'},
        {'kind': 'self', 's': 1, 'fs': 5.9, 'dir': 'R', 'dx': 10.0,
         'text': '组装 kpis / trends_24h（24 桶）/\n'
                 'route_matrix / rider_top'},
        {'kind': 'self', 's': 1, 'fs': 5.8, 'dir': 'R', 'dx': 10.0,
         'text': '角色脱敏：\n管理员→全量流水 50 条、完整学号\n'
                 '普通用户/骑手→本人流水 20 条、\n学号前 4 位+****'},
        {'kind': 'sync', 's': 1, 'd': 0, 'fs': 5.8,
         'text': '200 JSON 聚合结果\nKPI/24h/矩阵/Top榜/流水'},
        {'kind': 'sync', 's': 0, 'd': 3, 'fs': 6.3,
         'text': '渲染 KPI 卡片 + 24h 发单/完单折线 + 准时率\n'
                 '（kpis / trends_24h）'},
        {'kind': 'sync', 's': 0, 'd': 3, 'fs': 6.2,
         'text': '渲染路线热力矩阵、骑手收益/信用 Top 榜、\n'
                 '资金流水表（按角色脱敏与个人收益展示）'},
        {'kind': 'return', 's': 3, 'd': 0, 'fs': 6.3,
         'text': 'SVG/Canvas 绘制完成（零依赖，无第三方图表库）'},
    ]
    acts = [(0, 0, 12), (1, 0, 9), (2, 2, 5), (3, 10, 12)]
    cv, ys, H = render_sequence(out, lifes, msgs, acts, [], y0=96.0)
    return finish(cv, out)



# ============================================================ fig5_9 仲裁顺序图
def build_fig5_9():
    """管理员仲裁单事务顺序图：资金 + 保障金 + 信用联动，三裁决分支 alt。"""
    out = os.path.join(OUT_DIR, 'fig5_9_m4_seq_arbitration.png')
    lifes = [
        {'kind': 'actor', 'x': 24.0, 'label': '管理员 Admin', 'fs': 6.6,
         'scale': 0.55},
        {'kind': 'obj', 'x': 104.0, 'label': ':Dispute API',
         'stereo': '«boundary»', 'w': 68.0},
        {'kind': 'obj', 'x': 196.0, 'label': ':OrderService',
         'stereo': '«control»', 'w': 72.0},
        {'kind': 'obj', 'x': 308.0, 'label': [':Fund / Insurance', '/ Credit'],
         'stereo': '«control»', 'w': 76.0},
        {'kind': 'obj', 'x': 402.0, 'label': ':SQLite',
         'stereo': '«database»', 'w': 58.0},
    ]
    ledger_write = {'kind': 'sync', 's': 3, 'd': 4, 'fs': 5.6,
                    'text': 'UPDATE users；流水/信用 落库'}
    commit = {'kind': 'return', 's': 4, 'd': 2, 'fs': 6.0, 'label_dx': -50.0,
              'text': 'COMMIT（释放写锁）'}

    def state_upd(status):
        return {'kind': 'sync', 's': 2, 'd': 4, 'fs': 5.6, 'label_dx': -47.0,
                'text': ("UPDATE orders → %s\n"
                         "pickup_code=''，version+1；\n"
                         "UPDATE disputes → RESOLVED" % status)}

    refund = [
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 5.4,
         'text': 'FULL_REFUND: ESCROW_REFUND T+保障金\n'
                 'INSURANCE_PAYOUT −extra；骑手 −20'},
        dict(ledger_write),
        state_upd('RESOLVED_REFUND'),
        dict(commit),
    ]
    partial = [
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 5.3,
         'text': 'PARTIAL_PAYOUT: ESCROW_REFUND P\n'
                 '（0<P<T）；余款 R=T−P 按快照分账\n'
                 'RUNNER_SETTLE / PLATFORM_FEE /\n'
                 'INSURANCE_IN；骑手 −10'},
        dict(ledger_write),
        state_upd('RESOLVED_REFUND'),
        dict(commit),
    ]
    reject = [
        {'kind': 'sync', 's': 2, 'd': 3, 'fs': 5.4,
         'text': 'REJECT_CLAIM：按快照放款\n'
                 'RUNNER_SETTLE / PLATFORM_FEE /\n'
                 'INSURANCE_IN；penalize_claimant 时\n'
                 '发单人 −10'},
        dict(ledger_write),
        state_upd('RESOLVED_RELEASE'),
        dict(commit),
    ]
    msgs = [
        {'kind': 'sync', 's': 0, 'd': 1, 'fs': 5.4,
         'text': 'POST /api/admin/\ndisputes/{id}/resolve\n'
                 '{decision, payout_amount,\npenalize_claimant}'},
        {'kind': 'sync', 's': 1, 'd': 2, 'fs': 6.0,
         'text': 'resolve_dispute(admin,\ndispute_id, payload)'},
        {'kind': 'sync', 's': 2, 'd': 4, 'fs': 6.6,
         'text': 'BEGIN IMMEDIATE'},
        {'kind': 'sync', 's': 2, 'd': 4, 'fs': 5.7,
         'text': "SELECT dispute + order + users；\n"
                 "校验 dispute.status='OPEN' 且 order.status='DISPUTED'"},
        {'kind': 'return', 's': 4, 'd': 2, 'fs': 6.0,
         'text': 'dispute 行、order 行、余额'},
    ] + refund + partial + reject + [
        {'kind': 'sync', 's': 2, 'd': 1, 'fs': 5.6,
         'text': '返回 dispute/order/settlement\n及 credit_changes'},
        {'kind': 'sync', 's': 1, 'd': 0, 'fs': 5.4,
         'text': '200 {ok:true,\ndata:{dispute, order,\nsettlement}}'},
    ]
    acts = [(1, 0, 18), (2, 1, 17), (3, 5, 16), (4, 2, 16)]
    frames = [{
        'tag': 'alt', 'x0': 112.0, 'x1': 428.0, 'guard': '[FULL_REFUND]',
        'r0': 5, 'r1': 16, 'top_off': 27.0, 'bot_off': 8.0,
        'seps': [(9, '[PARTIAL_PAYOUT]', 40.0), (13, '[REJECT_CLAIM]', 40.0)],
    }]
    no = [
        {'x0': 10.0, 'w': 412.0, 'title': '单事务与一致性',
         'body': "资金/保障金/信用变动与订单、工单状态更新位于同一 BEGIN IMMEDIATE "
                 "事务，任一步失败整体 ROLLBACK；工单非 OPEN 的重复仲裁返回 409 "
                 "DISPUTE_ALREADY_RESOLVED；裁决后清空明文 pickup_code。",
         'fs': 5.6, 'anchor': None},
    ]
    cv, ys, H = render_sequence(out, lifes, msgs, acts, frames, y0=112.0,
                                pitch=16.5,
                                extras={5: 8.0, 9: 16.0, 13: 16.0, 17: 8.0},
                                notes=no, tail=10.0, note_gap=10.0)
    return finish(cv, out)



# ============================================================ fig5_8 仲裁活动图
def _fit_text(lines, w, h, fs_max=6.6, pad_x=10.0, pad_y=8.0, label=''):
    """活动节点文字自适应字号；返回 (text, fs)，并在必要时告警。"""
    fs = fs_max
    em_max = max(text_em(ln) for ln in lines)
    fs = min(fs, (w - pad_x) / em_max)
    need_h = len(lines) * fs * 1.30 + pad_y
    if need_h > h:
        fs = min(fs, (h - pad_y) / (len(lines) * 1.30))
    if fs < 5.2:
        print('[warn] activity text too small %.1f: %s' % (fs, label or lines[0]))
    return '\n'.join(lines), fs


def act_fit(cv, cx, cy, w, h, lines, fs_max=6.6):
    text, fs = _fit_text(lines, w, h, fs_max=fs_max)
    return cv.activity(cx, cy, w, h, text, fs=fs)


def dec_fit(cv, cx, cy, w, h, lines, fs_max=6.5):
    """菱形决策文字：按菱形中部可用宽度缩小字号。"""
    fs = fs_max
    em_max = max(text_em(ln) for ln in lines)
    block_h = len(lines) * fs * 1.35
    avail_w = w * max(0.35, 1.0 - block_h / (h * 1.05)) - 6.0
    fs = min(fs, avail_w / em_max)
    if fs < 5.2:
        print('[warn] decision text too small %.1f: %s' % (fs, lines[0]))
    return cv.decision(cx, cy, w, h, '\n'.join(lines), fs=fs)


def build_fig5_8():
    """超时预警、单次延时与纠纷仲裁活动图（角色标注 + 裁决三分支）。"""
    H = 654.0
    out = os.path.join(OUT_DIR, 'fig5_8_m4_activity_dispute.png')
    cv = DynCanvas(W, H, out=out, dpi=DPI)

    cv.node_start(216, 14, r=4.6)

    # 1) 单次延时
    d1 = dec_fit(cv, 216, 62, 176, 56, [
        '骑手申请延时 +20min（仅一次）',
        '状态 ACCEPTED / PICKED_UP 且',
        'delay_count=0 且状态合法？'])
    f1 = act_fit(cv, 374, 62, 108, 36, [
        '409 DELAY_LIMIT_REACHED', '/ INVALID_STATE_TRANSITION'], fs_max=5.9)
    cv.node_end(374, 96, r=6.0)

    # 2) 超时预警（独立标记）与模拟超时
    a3 = act_fit(cv, 216, 136, 330, 38, [
        '管理员/演示控制：模拟超时 → deadline_at = now−10min',
        '系统实时计算 is_timeout = (now > deadline_at) 且状态为',
        'ACCEPTED / PICKED_UP / DELIVERED；仅标红预警，不改写 status'])

    # 3) 发起纠纷
    a4 = act_fit(cv, 216, 194, 336, 40, [
        '发单人：发起纠纷 POST /api/disputes（核验结算前）',
        '仅 ACCEPTED / PICKED_UP / DELIVERED 可发起；无既有工单',
        'reason_type、evidence_text；低信用（<60）须 ≥20 字举证'])

    d2 = dec_fit(cv, 216, 248, 178, 48, ['订单可争议', '且无既有工单？'])
    f2 = act_fit(cv, 374, 248, 108, 36, [
        '409 DISPUTE_EXISTS /', 'INVALID_STATE_TRANSITION'], fs_max=5.9)
    cv.node_end(374, 282, r=6.0)

    a5 = act_fit(cv, 216, 306, 300, 32, [
        '系统：INSERT disputes(OPEN)；orders→DISPUTED；',
        '冻结结算（BEGIN IMMEDIATE）'])

    # 4) 举证与裁决提交
    a6 = act_fit(cv, 216, 358, 340, 40, [
        '骑手：回复举证 runner_reply（仅 OPEN 工单）',
        '管理员：提交裁决 decision / payout_amount / penalize_claimant',
        '工单非 OPEN（重复仲裁）→ 409 DISPUTE_ALREADY_RESOLVED'], fs_max=6.0)

    # 5) 裁决三路
    d4 = dec_fit(cv, 216, 420, 170, 50, ['工单可裁决？', '裁决 decision？'])
    b1 = act_fit(cv, 76, 501, 128, 46, [
        'FULL_REFUND', '托管退款 T + 保障金追加 extra',
        '骑手信用 −20', '订单 → RESOLVED_REFUND'], fs_max=6.0)
    b2 = act_fit(cv, 216, 501, 124, 46, [
        'PARTIAL_PAYOUT', '退 P；余款 R=T−P 按快照分账',
        '骑手信用 −10', '订单 → RESOLVED_REFUND'], fs_max=6.0)
    b3 = act_fit(cv, 356, 501, 128, 46, [
        'REJECT_CLAIM', '按快照放款（骑手/平台/保障金）',
        '可选：发单人 −10（恶意客诉）', '订单 → RESOLVED_RELEASE'], fs_max=6.0)

    # 合并 + 终态归档
    merge = cv.decision(216, 552, 56, 26, '', fs=6.0)
    a7 = act_fit(cv, 216, 600, 336, 36, [
        "清空 pickup_code=''；disputes→RESOLVED；"
        "orders→RESOLVED_REFUND / RESOLVED_RELEASE；",
        '写 order_logs；COMMIT 提交（单事务原子）'])
    cv.node_end(216, 640, r=6.5)

    def fl(pts, **kw):
        cv.flow(pts, **kw)

    # 主链路
    fl([(216, 18.6), (216, 34)])
    fl([(304, 62), (320, 62)])
    fl([(374, 80), (374, 90)])
    fl([(216, 90), (216, 117)])
    fl([(216, 155), (216, 174)])
    fl([(216, 214), (216, 224)])
    fl([(305, 248), (320, 248)])
    fl([(374, 266), (374, 276)])
    fl([(216, 272), (216, 290)])
    fl([(216, 322), (216, 338)])
    fl([(216, 378), (216, 395)])
    # 三路裁决
    fl([(131, 420), (76, 420), (76, 478)])
    fl([(216, 445), (216, 478)])
    fl([(301, 420), (356, 420), (356, 478)])
    # 汇合
    fl([(216, 524), (216, 539)])
    fl([(76, 524), (76, 552), (188, 552)])
    fl([(356, 524), (356, 552), (244, 552)])
    fl([(216, 565), (216, 582)])
    fl([(216, 618), (216, 633.5)])

    # 守卫与分支说明
    cv.txt(312, 54, '[否]', fs=6.3, ha='center', bg=True)
    cv.txt(312.5, 240, '[否]', fs=6.3, ha='center', bg=True)
    cv.txt(220, 280, '[是]', fs=6.3, ha='left', bg=True)
    cv.txt(220, 100, '[是] deadline_at += 20min；\ndelay_count=1；写 order_logs',
           fs=6.1, ha='left', bg=True)
    cv.txt(103.5, 411, '[FULL_REFUND]', fs=6.3, ha='center', bg=True)
    cv.txt(220, 460, '[PARTIAL_PAYOUT]', fs=6.3, ha='left', bg=True)
    cv.txt(328.5, 411, '[REJECT_CLAIM]', fs=6.3, ha='center', bg=True)

    # 图例/说明：异常分支均整体回滚
    cv.txt(216, 600 + 0, '', fs=5.6, bg=False)

    bad, cross = cv.report(verbose=True)
    cv.report_labels(verbose=True)
    cv.bounds_ok(verbose=True)
    cv.save(out)
    return cv



# ============================================================ fig5_7 三方泳道活动图
def build_fig5_7():
    """发单人 / 骑手 / 系统三方泳道履约活动图（正常主链路 + 异常/可选分支区）。"""
    H = 660.0
    out = os.path.join(OUT_DIR, 'fig5_7_m3_activity_swimlane.png')
    cv = DynCanvas(W, H, out=out, dpi=DPI)

    X_OWN, X_RUN, X_SYS = 59.0, 178.0, 335.0
    LANES = [('发单人', 0.0, 118.0), ('骑手', 118.0, 238.0),
             ('系统', 238.0, 432.0)]
    top, bot = 8.0, H - 8.0
    for t, xa, xb in LANES:
        cv.lane(xa, top, xb, bot, t)
    cv.lane_splits([118.0, 238.0], top, bot)

    # ---------------- 正常主链路
    cv.node_start(X_OWN, 34, r=4.4)
    a1 = act_fit(cv, X_OWN, 62, 100, 36, [
        '发单：驿站/楼栋/规格/', '加急赏金、备注'], fs_max=6.3)
    s1 = act_fit(cv, X_SYS, 62, 176, 58, [
        '阶梯计价 + 余额校验；',
        '托管扣款 ESCROW_FREEZE；',
        '冻结 pricing_snapshot_json；',
        '生成 4 位 verify_code，置 PENDING；',
        '大厅仅返回 pickup_code_masked'], fs_max=5.9)

    c1 = act_fit(cv, X_OWN, 120, 100, 44, [
        '取消（仅 PENDING）', '退款 ESCROW_REFUND', 'CANCELLED；清空取件码'],
        fs_max=5.9)
    cv.node_end(X_OWN, 160, r=6.0)
    b1 = act_fit(cv, X_RUN, 120, 112, 44, [
        '顺路大厅（认证骑手）', '仅 PENDING；match_score 降序',
        'pickup_code 脱敏'], fs_max=5.9)

    b2 = act_fit(cv, X_RUN, 174, 104, 34, [
        '抢单 POST /grab', '（携带 version）'], fs_max=6.1)
    s2 = act_fit(cv, X_SYS, 174, 176, 52, [
        '抢单事务：BEGIN IMMEDIATE；',
        '校验 APPROVED / 禁抢自单 / credit≥60 /',
        '在途<上限 / version；条件 UPDATE；',
        '→ ACCEPTED；失败 403/409（ORDER_ALREADY_TAKEN）'], fs_max=5.8)

    b3 = act_fit(cv, X_RUN, 228, 112, 36, [
        '取件：填写 pickup_proof', '查看带水印取件码'], fs_max=6.0)
    s3 = act_fit(cv, X_SYS, 228, 176, 36, [
        '置 PICKED_UP；记录 picked_up_at', '与 pickup_proof（单事务）'],
        fs_max=6.0)

    b4 = act_fit(cv, X_RUN, 282, 112, 36, [
        '送达：确认送达', '记录 delivered_at'], fs_max=6.1)
    s4 = act_fit(cv, X_SYS, 282, 176, 42, [
        '置 DELIVERED；记录 delivered_at；',
        'is_timeout = (now > deadline_at) 且状态为',
        'ACCEPTED/PICKED_UP/DELIVERED → 仅预警，不改写状态'],
        fs_max=5.5)

    a3 = act_fit(cv, X_OWN, 344, 100, 46, [
        '核验签收（发单人或骑手）', '输入 4 位 verify_code',
        '错误 400；非 DELIVERED 409'], fs_max=5.7)
    s5 = act_fit(cv, X_SYS, 344, 176, 46, [
        '核验码通过（仅 DELIVERED）：',
        '分账 RUNNER_SETTLE、PLATFORM_FEE、',
        'INSURANCE_IN；清空 pickup_code；',
        '准时 +1 / 超时 −8（credit_logs）'], fs_max=5.6)

    a4 = act_fit(cv, X_OWN, 398, 100, 44, [
        '评价（仅 COMPLETED）', 'rating 1～5 + comment',
        '每单限一次（UNIQUE）'], fs_max=5.8)
    s6 = act_fit(cv, X_SYS, 398, 176, 44, [
        '写入 reviews（每单限一次）；',
        'rating≥4 → 骑手信用 +1',
        'reviews.credit_delta / credit_logs'], fs_max=5.8)
    cv.node_end(X_SYS, 434, r=6.0)

    # ---------------- 异常 / 可选分支区
    sep_y = 444.0
    cv.ax.add_line(Line2D([4.0, 428.0], [sep_y, sep_y], color='black', lw=1.0,
                          linestyle=(0, (5, 3)), zorder=2))
    cv.txt(216, 436, '异常 / 可选分支（完整仲裁见 fig 5-8）', fs=6.0, bg=True,
           bold=True)

    b5 = act_fit(cv, X_RUN, 474, 112, 36, [
        '弃单（仅 ACCEPTED）', '骑手 −5 分，订单回 PENDING'], fs_max=5.9)
    s7 = act_fit(cv, X_SYS, 474, 176, 36, [
        '释放回 PENDING（清 runner_id）→ 回大厅',
        '骑手信用 −5（credit_logs / order_logs）'], fs_max=5.7)

    b6 = act_fit(cv, X_RUN, 514, 112, 36, [
        '申请延时（仅一次）', '仅 ACCEPTED / PICKED_UP，+20min'], fs_max=5.8)
    s8 = act_fit(cv, X_SYS, 514, 176, 36, [
        '校验 delay_count=0；deadline_at +20min；',
        '二次申请 409 DELAY_LIMIT_REACHED'], fs_max=5.8)

    a5 = act_fit(cv, X_OWN, 558, 100, 46, [
        '发起纠纷（核验前）', 'POST /api/disputes',
        'reason_type、evidence_text'], fs_max=5.7)
    s9 = act_fit(cv, X_SYS, 558, 176, 42, [
        '冻结订单 → DISPUTED；创建 disputes(OPEN)；',
        '发单人与中标骑手可举证；低信用须 ≥20 字',
        '管理员单事务裁决（见图 5-8）'], fs_max=5.7)

    b7 = act_fit(cv, X_RUN, 608, 112, 36, [
        '回复举证 runner_reply', '（仅 OPEN 工单，中标骑手）'], fs_max=5.8)
    s10 = act_fit(cv, X_SYS, 608, 176, 40, [
        '记录 runner_reply；',
        '转管理员仲裁（图 5-8）→ RESOLVED_*'], fs_max=5.8)
    cv.node_end(X_SYS, 642, r=5.6)

    def fl(pts, **kw):
        cv.flow(pts, **kw)

    # 主链路连线
    fl([(X_OWN, 38.6), (X_OWN, 44)])
    fl([(109, 62), (247, 62)])
    # PENDING 之后的两条受守卫出边：取消 / 进入大厅
    fl([(247, 74), (59, 74), (59, 98)])
    fl([(247, 84), (178, 84), (178, 98)])
    fl([(59, 142), (59, 154)])
    fl([(178, 142), (178, 157)])
    fl([(230, 174), (247, 174)])
    fl([(335, 200), (335, 205), (178, 205), (178, 210)])
    fl([(230, 228), (247, 228)])
    fl([(335, 246), (335, 255), (178, 255), (178, 264)])
    fl([(230, 282), (247, 282)])
    fl([(335, 303), (335, 312), (59, 312), (59, 321)])
    fl([(109, 344), (247, 344)])
    fl([(335, 367), (335, 372), (59, 372), (59, 376)])
    fl([(109, 398), (247, 398)])
    fl([(335, 420), (335, 428)])
    # 异常/可选分支区
    fl([(230, 474), (247, 474)])
    fl([(230, 514), (247, 514)])
    fl([(109, 558), (247, 558)])
    fl([(335, 579), (335, 585), (178, 585), (178, 590)])
    fl([(230, 608), (247, 608)])
    fl([(335, 628), (335, 636)])

    # 守卫标签
    cv.txt(34, 86, '[接单前取消]', fs=6.0, bg=True)
    cv.txt(183, 91, '[进入大厅]', fs=6.0, ha='left', bg=True)
    cv.txt(150, 305.5, '[正常：核验]', fs=6.0, bg=True)

    # 说明：异常分支与主链路的互斥关系

    bad, cross = cv.report(verbose=True)
    cv.report_labels(verbose=True)
    cv.bounds_ok(verbose=True)
    cv.save(out)
    return cv


# ============================================================ 入口
BUILDERS = [
    ('fig5_5', 'fig5_5_m3_state_order.png', build_fig5_5),
    ('fig5_6', 'fig5_6_m3_seq_grab.png', build_fig5_6),
    ('fig5_7', 'fig5_7_m3_activity_swimlane.png', build_fig5_7),
    ('fig5_8', 'fig5_8_m4_activity_dispute.png', build_fig5_8),
    ('fig5_9', 'fig5_9_m4_seq_arbitration.png', build_fig5_9),
    ('fig5_10', 'fig5_10_m5_usecase_dashboard.png', build_fig5_10),
    ('fig5_11', 'fig5_11_m5_seq_analytics.png', build_fig5_11),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='', help='只生成指定 key，逗号分隔')
    args = ap.parse_args()
    only = {s.strip() for s in args.only.split(',') if s.strip()}
    os.makedirs(OUT_DIR, exist_ok=True)
    for key, _fname, fn in BUILDERS:
        if only and key not in only:
            continue
        print('=' * 70)
        print('[build]', key)
        fn()


if __name__ == '__main__':
    main()
