# -*- coding: utf-8 -*-
"""
Block 2 总体设计图生成脚本（fig4_1 ～ fig4_6，300dpi PNG）。

内容基准：design/01_domain_and_rules.md、02_database_schema.md、
          03_api_and_auth.md、04_test_and_rtm.md（冻结规格）。

画布约定
--------
- 使用 scripts/lib/uml_render.py 与 uml_dyn.py 的 DynCanvas 体系：
  1 图元单位 = 1pt，画布宽 432pt（6.00in，适配 Word 版心），高按内容自适应。
- 中文字体 Microsoft YaHei（缺失时回退 SimHei / SimSun）。
- 所有图元、连线、文字均由本脚本确定性生成，可重复执行覆盖旧 PNG。

运行
----
    python scripts/build_overview_figures.py            # 生成全部 6 张
    python scripts/build_overview_figures.py fig4_1     # 只生成某一张
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'scripts' / 'lib'
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

import matplotlib                                           # noqa: E402
matplotlib.use('Agg')
import matplotlib.patheffects as pe                         # noqa: E402
from matplotlib.patches import Rectangle, Polygon, FancyBboxPatch, Circle  # noqa: E402
from matplotlib.lines import Line2D                         # noqa: E402

from uml_dyn import DynCanvas, text_em                       # noqa: E402
from uml_render import DASH_DEP                              # noqa: E402

OUT_DIR = ROOT / 'figures' / 'overview'
W = 432.0                                                    # 画布宽（pt）

# 灰阶配色（学术黑白打印友好）
G_HEAD = '#EDEDED'
G_LIGHT = '#F7F7F7'
G_MID = '#D9D9D9'
G_DARK = '#4A4A4A'


def tw(s, fs):
    """以 pt 为单位的文本宽度保守估算（半角按 0.58em，防止 YaHei 实际字宽溢出）。"""
    def em(line):
        return sum(1.0 if ord(ch) >= 0x2E80 else 0.58 for ch in line)
    return max((em(line) for line in str(s).split('\n')), default=0.0) * fs


class Fig(DynCanvas):
    """在 DynCanvas 上封装矩形节点 / 判定菱形 / 数据存储 / 折线箭头。"""

    def __init__(self, H, out=None, width=W):
        super().__init__(width, H, out=out)
        self.W, self.H = float(width), float(H)
        self.warnings = []

    # ------------------------------------------------------------ 基础图元
    def title(self, text, y=12.0, fs=9.4):
        self.txt(self.W / 2, y, text, fs=fs, bold=True, bg=False)

    def free(self, x, y, s, fs=6.2, **kw):
        kw.setdefault('bg', False)
        self.txt(x, y, s, fs=fs, **kw)

    def _shape(self, x, y, w, h, rounded=True, radius=5.0, fill='white',
               dashed=False, lw=1.15, ec='black', zorder=3):
        if rounded:
            p = FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0,rounding_size=%.2f' % radius,
                               fill=True, fc=fill, ec=ec, lw=lw, zorder=zorder,
                               linestyle=(0, (4.2, 2.4)) if dashed else '-')
        else:
            p = Rectangle((x, y), w, h, fill=True, fc=fill, ec=ec, lw=lw, zorder=zorder,
                          linestyle=(0, (4.2, 2.4)) if dashed else '-')
        self.ax.add_patch(p)
        return p

    def node(self, x, y, w, h, lines=(), title=None, fill='white', title_fill=None,
             title_fs=7.0, body_fs=6.15, rounded=True, radius=5.0, dashed=False,
             lw=1.15, name=None, pad=5.0, align='center', title_bold=True,
             title_color='black', body_color='black', reg=True, line_gap=1.30,
             title_sep=1.38, valign='middle', zorder=3, ec='black'):
        """带标题与多行正文的节点框；自动收缩字号避免溢出并记录告警。"""
        lines = list(lines)
        # ---- 自适应字号
        avail_w = w - 2 * pad
        if title:
            need = tw(title, title_fs)
            if need > avail_w > 0:
                title_fs = max(5.4, title_fs * avail_w / need)
        if lines:
            need = max(tw(t, body_fs) for t in lines)
            if need > avail_w > 0:
                body_fs = max(5.2, body_fs * avail_w / need)
        # 高度检查
        th = (title_fs * title_sep) if title else 0.0
        bh = len(lines) * body_fs * line_gap if lines else 0.0
        total = th + bh + 2.4
        if total > h - 2:
            k = max(0.82, (h - 4.0) / total)
            title_fs *= k
            body_fs *= k
            th = (title_fs * title_sep) if title else 0.0
            bh = len(lines) * body_fs * line_gap if lines else 0.0
            total = th + bh + 2.4
        if total > h + 0.5:
            self.warnings.append('节点过挤: %r 需要 %.1f 可用 %.1f' % ((title or lines[:1]), total, h))
        if title and tw(title, title_fs) > avail_w * 1.03:
            self.warnings.append('标题溢出: %r %.1f>%.1f' % (title, tw(title, title_fs), avail_w))

        self._shape(x, y, w, h, rounded=rounded, radius=radius, fill=fill, dashed=dashed,
                    lw=lw, zorder=zorder, ec=ec)
        if title_fill is not None and title:
            th_bar = min(h, th + 2.0)
            if rounded:
                # 简化：标题填色条用矩形，略小于圆角
                self.ax.add_patch(Rectangle((x + 1.0, y + 1.0), w - 2.0, th_bar - 1.0,
                                            fill=True, fc=title_fill, ec='none', zorder=zorder + 0.2))
            else:
                self.ax.add_patch(Rectangle((x, y), w, th_bar, fill=True, fc=title_fill,
                                            ec='none', zorder=zorder + 0.2))
        if title and title_fill is not None:
            self.ax.add_line(Line2D([x + 0.8, x + w - 0.8], [y + th + 1.6, y + th + 1.6],
                                    color='#9A9A9A', lw=0.7, zorder=zorder + 0.3))

        # ---- 文字排布
        if valign == 'top':
            top = y + 3.0
        else:
            top = y + (h - total) / 2 + 1.2
        cx = x + w / 2
        cy = top
        if title:
            ty = cy + th / 2
            if align == 'left':
                self.txt(x + pad, ty, title, fs=title_fs, ha='left', bold=title_bold,
                         bg=False, color=title_color, zorder=zorder + 2)
            else:
                self.txt(cx, ty, title, fs=title_fs, ha='center', bold=title_bold,
                         bg=False, color=title_color, zorder=zorder + 2)
            cy += th
        for i, t in enumerate(lines):
            ly = cy + body_fs * line_gap * (i + 0.5)
            if align == 'left':
                self.txt(x + pad, ly, t, fs=body_fs, ha='left', bg=False,
                         color=body_color, zorder=zorder + 2)
            else:
                self.txt(cx, ly, t, fs=body_fs, ha='center', bg=False,
                         color=body_color, zorder=zorder + 2)
        if reg:
            nm = name or (title or (lines[0] if lines else 'node'))[:18]
            self.boxes.append((nm, x, y, x + w, y + h))
            self.solids.append((nm, x, y, x + w, y + h))
        return {'x0': x, 'y0': y, 'x1': x + w, 'y1': y + h, 'cx': x + w / 2, 'cy': y + h / 2}

    def diamond(self, cx, cy, w, h, text, fs=6.3, fill='white', name=None, lw=1.15):
        self.ax.add_patch(Polygon([(cx, cy - h / 2), (cx + w / 2, cy),
                                   (cx, cy + h / 2), (cx - w / 2, cy)],
                                  closed=True, fill=True, fc=fill, ec='black',
                                  lw=lw, zorder=3))
        lines = str(text).split('\n')
        # 菱形内可用宽度约 0.58*w
        avail = w * 0.60
        need = tw(text, fs)
        if need > avail > 0:
            fs = max(5.2, fs * avail / need)
        self.txt(cx, cy, text, fs=fs, bg=False, zorder=6)
        nm = name or text[:16]
        self.boxes.append((nm, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
        self.solids.append((nm, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
        return {'cx': cx, 'cy': cy, 'x0': cx - w / 2, 'x1': cx + w / 2,
                'y0': cy - h / 2, 'y1': cy + h / 2, 'kind': 'dia', 'w': w, 'h': h}

    def store(self, x, y, w, h, code, name, sub=None, fs=6.3, code_w=31.0,
              fill='white', name_fs=None):
        """DFD 数据存储（Gane-Sarson 风格：左端编号格 + 上下双线，右端开口）。"""
        self.ax.add_line(Line2D([x, x + w], [y, y], color='black', lw=1.2, zorder=3))
        self.ax.add_line(Line2D([x, x + w], [y + h, y + h], color='black', lw=1.2, zorder=3))
        self.ax.add_line(Line2D([x, x], [y, y + h], color='black', lw=1.2, zorder=3))
        if code_w:
            self.ax.add_line(Line2D([x + code_w, x + code_w], [y, y + h],
                                    color='black', lw=0.95, zorder=3))
            self.ax.add_patch(Rectangle((x, y), code_w, h, fill=True, fc=G_HEAD,
                                        ec='none', zorder=2.8))
            self.txt(x + code_w / 2, y + h / 2, code, fs=fs + 0.3, bold=True, bg=False, zorder=6)
        cx = x + code_w + (w - code_w) / 2
        if sub:
            self.txt(cx, y + h * 0.34, name, fs=fs + 0.2, bg=False, zorder=6, bold=True)
            self.txt(cx, y + h * 0.72, sub, fs=fs - 0.7, bg=False, zorder=6)
        else:
            self.txt(cx, y + h / 2, name, fs=name_fs or fs + 0.2, bg=False, zorder=6, bold=True)
        nm = '%s %s' % (code, name)
        self.boxes.append((nm, x, y, x + w, y + h))
        self.solids.append((nm, x, y, x + w, y + h))
        return {'x0': x, 'y0': y, 'x1': x + w, 'y1': y + h, 'cx': x + w / 2, 'cy': y + h / 2}

    def entity(self, x, y, w, h, lines, fill='white', fs=6.6, code=None):
        """DFD 外部实体（直角矩形，可带编号/角色小字）。"""
        if isinstance(lines, str):
            lines = [lines]
        self._shape(x, y, w, h, rounded=False, fill=fill, lw=1.3, zorder=3)
        total_h = len(lines) * fs * 1.32
        cy = y + h / 2 - total_h / 2
        for i, t in enumerate(lines):
            chosen = fs
            avail = w - 8
            if tw(t, chosen) > avail:
                chosen = max(5.4, chosen * avail / tw(t, chosen))
            self.txt(x + w / 2, cy + chosen * 1.32 * (i + 0.5), t, fs=chosen,
                     bold=(i == 0), bg=False, zorder=6)
        nm = lines[0][:16]
        self.boxes.append((nm, x, y, x + w, y + h))
        self.solids.append((nm, x, y, x + w, y + h))
        return {'x0': x, 'y0': y, 'x1': x + w, 'y1': y + h, 'cx': x + w / 2, 'cy': y + h / 2}

    # ------------------------------------------------------------ 连线
    def edge(self, pts, label=None, lxy=None, dashed=False, both=False, fs=6.1,
             lw=1.0, head=True, label_ha='center', label_bg=True, label_rot=0,
             italic=False, head_style='open', zorder=5, label_fs=None, label_valign='center',
             color='black', label_italic=None):
        """折线箭头（pts 依次经过）。label 默认放在最长段中点法向偏移处。"""
        pts = [tuple(p) for p in pts]
        for i in range(len(pts) - 1):
            ln = Line2D([pts[i][0], pts[i + 1][0]], [pts[i][1], pts[i + 1][1]],
                        color=color, lw=lw, solid_capstyle='butt', zorder=zorder)
            if dashed:
                ln.set_linestyle(DASH_DEP)
            self.ax.add_line(ln)
            self.segs.append((pts[i], pts[i + 1]))
        def _head(tip, d, col):
            if col == 'black':
                self.head(tip, d, head_style, L=7.2, hw=2.45, zorder=zorder + 2)
            else:
                n = math.hypot(d[0], d[1]) or 1.0
                ux, uy = d[0] / n, d[1] / n
                px, py = -uy, ux
                L, hw = 6.6, 2.2
                bx, by = tip[0] - ux * L, tip[1] - uy * L
                self.ax.add_line(Line2D([bx + px * hw, tip[0], bx - px * hw],
                                        [by + py * hw, tip[1], by - py * hw],
                                        color=col, lw=max(0.8, lw * 0.9), zorder=zorder + 2,
                                        solid_capstyle='round'))
        if head:
            d = (pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
            _head(pts[-1], d, color)
        if both:
            d = (pts[0][0] - pts[1][0], pts[0][1] - pts[1][1])
            _head(pts[0], d, color)
        if label:
            if lxy is None:
                # 最长段中点 + 法向偏移
                best, blen = 0, -1
                for i in range(len(pts) - 1):
                    L = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                    if L > blen:
                        blen, best = L, i
                a, b = pts[best], pts[best + 1]
                mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                n = max(blen, 1e-6)
                px, py = -(b[1] - a[1]) / n, (b[0] - a[0]) / n
                # 若段为竖直，标签在右侧；水平则在下方
                if abs(b[0] - a[0]) < abs(b[1] - a[1]):
                    mx += 11.0
                else:
                    my += 7.0
                lxy = (mx, my)
            self.txt(lxy[0], lxy[1], label, fs=label_fs or fs, ha=label_ha,
                     va=label_valign, bg=label_bg, rot=label_rot,
                     italic=(italic if label_italic is None else label_italic), zorder=12)

    def layer(self, x, y, w, h, title, fs=7.2, fill='white', head_fill=G_HEAD,
              dashed=False, lw=1.4, head_h=17.0):
        """带标题条的分层/分组容器；不参与文字压盖检查。"""
        self._shape(x, y, w, h, rounded=False, fill=fill, dashed=dashed, lw=lw, zorder=1)
        self.ax.add_patch(Rectangle((x, y), w, head_h, fill=True, fc=head_fill, ec='none', zorder=1.2))
        self.ax.add_line(Line2D([x, x + w], [y + head_h, y + head_h], color='black',
                                lw=0.8, zorder=1.4))
        self.txt(x + 7, y + head_h / 2, title, fs=fs, ha='left', bold=True, bg=False, zorder=3)
        return {'x0': x, 'y0': y, 'x1': x + w, 'y1': y + h}

    def legend(self, x, y, items, fs=5.9, sw=9.0, sh=6.0, gap=13.0, boxed=True, item_gap=4.0):
        """图例：items = [(kind, text)]，kind ∈ box/round/diamond/dash/line/arrow。"""
        cur = x
        for kind, text in items:
            if kind == 'box':
                self.ax.add_patch(Rectangle((cur, y - sh / 2), sw, sh, fill=True, fc='white',
                                            ec='black', lw=0.9, zorder=8))
            elif kind == 'fill':
                self.ax.add_patch(Rectangle((cur, y - sh / 2), sw, sh, fill=True, fc=G_HEAD,
                                            ec='black', lw=0.9, zorder=8))
            elif kind == 'round':
                self.ax.add_patch(FancyBboxPatch((cur, y - sh / 2), sw, sh,
                                                 boxstyle='round,pad=0,rounding_size=2.5',
                                                 fill=True, fc='white', ec='black', lw=0.9, zorder=8))
            elif kind == 'diamond':
                cx = cur + sw / 2
                self.ax.add_patch(Polygon([(cx, y - sh / 2 - 1), (cur + sw, y), (cx, y + sh / 2 + 1),
                                           (cur, y)], closed=True, fill=True,
                                          fc='white', ec='black', lw=0.9, zorder=8))
            elif kind == 'dash':
                self.ax.add_line(Line2D([cur, cur + sw], [y, y], color='black', lw=0.9,
                                        linestyle=DASH_DEP, zorder=8))
            elif kind == 'line':
                self.ax.add_line(Line2D([cur, cur + sw], [y, y], color='black', lw=1.0, zorder=8))
            elif kind == 'arrow':
                self.ax.add_line(Line2D([cur, cur + sw], [y, y], color='black', lw=1.0, zorder=8))
                self.head((cur + sw, y), (1, 0), 'open', L=5.2, hw=1.9, zorder=9)
            self.txt(cur + sw + item_gap, y, text, fs=fs, ha='left', bg=False, zorder=9)
            cur += sw + item_gap + tw(text, fs) + gap

    def check(self, name, labels=True):
        print('---- %s ----' % name)
        self.report(verbose=True)
        if labels:
            self.report_labels(verbose=True)
        self.bounds_ok(verbose=True)
        for wmsg in self.warnings:
            print('[warn]', wmsg)


# =====================================================================
# 图 4-1 系统总体三层架构图
# =====================================================================
def build_architecture():
    out = OUT_DIR / 'fig4_1_architecture.png'
    H = 414.0
    with Fig(H, out=out) as cv:
        cv.title('图 4-1  校顺达系统总体三层架构图')

        # ---------------- 表现层
        L1 = cv.layer(10, 30, 412, 68, '表现层  Web SPA（原生 HTML5 + CSS3 + JavaScript，零框架、零构建依赖）')
        bx, bw, gap = 16.0, 76.0, 6.0
        y_b, h_b = 52.0, 40.0
        fe = [
            ('M1 认证与信用', ['登录 · 演示切换', '骑手申请审核 · 信用']),
            ('M2 发单与计价', ['驿站 / 楼栋选址', '试算 · 托管 · 快照']),
            ('M3 顺路大厅履约', ['评分排序 · 抢单', '水印取件码 · 核验评价']),
            ('M4 超时与仲裁', ['超时预警 · 延时', '纠纷举证 · 裁决']),
            ('M5 热力看板', ['路线热力 · 24h', '准时率 · 保障金池']),
        ]
        for i, (t, ls) in enumerate(fe):
            cv.node(bx + i * (bw + gap), y_b, bw, h_b, ls, title=t, title_fs=6.9,
                    body_fs=5.95, name='表现层-' + t)

        # ---------------- 层间箭头 1
        ya, yb = 98.0, 124.0
        cv.edge([(96, ya), (96, yb)], lw=1.05)
        cv.edge([(108, yb), (108, ya)], lw=1.05)
        cv.free(216, (ya + yb) / 2, 'HTTP / JSON 请求 · X-Session-Token 鉴权 ｜ 统一响应信封 {ok, data} / {ok, error}',
                fs=6.2, bg=True)

        # ---------------- 业务层
        L2 = cv.layer(10, 124, 412, 160,
                      '业务层  Python 3.12 标准库 REST 服务（ThreadingHTTPServer，零第三方依赖）')
        cv.node(16, 146, 190, 36, ['ThreadingHTTPServer · BaseHTTPRequestHandler 路由分发',
                                   '统一响应信封 · 会话鉴权 · 2 MiB 请求体上限'],
                title='HTTP 接入层', title_fs=6.9, body_fs=5.95, name='接入层')
        cv.node(212, 146, 200, 36, ['PBKDF2 密码校验 · X-Session-Token 会话',
                                    'is_demo=1 演示切换 · 资源级权限与字段脱敏'],
                title='认证与 RBAC', title_fs=6.9, body_fs=5.95, name='RBAC')
        mods = [
            ('M1 实名与信用', ['双轨认证 · 骑手审核', '四档信用与接单上限']),
            ('M2 发单计价', ['阶梯计价 · 托管扣款', '快照冻结 · 核验码']),
            ('M3 大厅履约', ['顺路评分 · 乐观锁抢单', '9 状态 · 水印取件码']),
            ('M4 超时仲裁', ['超时预警 · 单次延时', '纠纷三账联动裁决']),
            ('M5 数据看板', ['热力矩阵 · 24h 趋势', '准时率 · 保障金池流水']),
        ]
        for i, (t, ls) in enumerate(mods):
            cv.node(bx + i * (bw + gap), 190, bw, 40, ls, title=t, title_fs=6.9,
                    body_fs=5.95, name='业务层-' + t)
        cv.node(16, 238, 396, 38,
                ['BEGIN IMMEDIATE 获取写锁 · 乐观锁 version 条件 UPDATE，冲突返回 409 ORDER_ALREADY_TAKEN',
                 '原子事务：抢单 / 核验结算 / 纠纷仲裁 · ledger 三账联动（余额 · 保障金池 · 信用分）· 价格快照不可漂移'],
                title='事务与一致性层', title_fs=6.9, body_fs=5.9, name='事务层')

        # ---------------- 层间箭头 2
        ya, yb = 284.0, 308.0
        cv.edge([(96, ya), (96, yb)], lw=1.05)
        cv.edge([(108, yb), (108, ya)], lw=1.05)
        cv.free(216, (ya + yb) / 2, 'sqlite3 连接（每请求 open / close）· BEGIN IMMEDIATE 写事务 · PRAGMA',
                fs=6.2, bg=True)

        # ---------------- 持久层
        L3 = cv.layer(10, 308, 412, 98,
                      '持久层  SQLite 3 单文件数据库（campus_relay.db，10 张关系表，WAL 模式）')
        groups = [
            ('用户与认证', ['users', 'runner_applications', 'credit_logs']),
            ('点位与计价', ['campus_locations', 'pricing_rules', '（pricing_rules 为单例）']),
            ('订单与履约', ['orders', 'order_logs', 'reviews']),
            ('资金与纠纷', ['fund_transactions', 'disputes', '（资金流水与仲裁）']),
        ]
        gx, gw, gg = 16.0, 96.0, 6.0
        for i, (t, ls) in enumerate(groups):
            cv.node(gx + i * (gw + gg), 328, gw, 46, ls, title=t, title_fs=6.7,
                    body_fs=5.85, name='持久层-' + t)
        cv.node(16, 380, 396, 18,
                ['PRAGMA journal_mode=WAL · foreign_keys=ON · busy_timeout=5000 ｜ UNIQUE(disputes.order_id, reviews.order_id) · 5 个复合查询索引'],
                body_fs=5.75, name='PRAGMA', pad=3.0, rounded=False)

        cv.check('fig4_1_architecture')


# =====================================================================
# 图 4-2 系统总体业务流程图
# =====================================================================
def build_system_flowchart():
    out = OUT_DIR / 'fig4_2_system_flowchart.png'
    H = 536.0
    with Fig(H, out=out) as cv:
        cv.title('图 4-2  校顺达系统总体业务流程图')

        # 主流程列（左）与异常分支列（右）
        MX, MW = 22.0, 222.0
        RX, RW = 258.0, 166.0
        mcx = MX + MW / 2
        MAIN = (MX, MX + MW)

        # 开始
        cv.ax.add_patch(Circle((mcx, 38), 4.2, fill=True, fc='black', ec='black', zorder=5))

        # ① 登录 / 演示切换
        n1 = cv.node(MX, 48, MW, 32,
                     ['is_demo=1 可免密切换；签发 X-Session-Token，全部接口过 RBAC'],
                     title='① 游客访问 → 登录 / 注册 / 演示账号切换', title_fs=6.9, body_fs=5.95,
                     name='登录')
        # ② M2 发单计价 + 托管
        n2 = cv.node(MX, 92, MW, 46,
                     ['选驿站 / 楼栋 / 规格 / 加急 → 试算 total_fee',
                      '校验余额 ≥ total_fee；信用 < 60 限 1 单在途',
                      '托管冻结 + pricing_snapshot_json + verify_code',
                      '→ 订单 PENDING（未接单前发单人可取消）'],
                     title='② M2 发单计价与资金托管（发单人）', title_fs=6.9, body_fs=5.9,
                     name='发单计价托管')
        # ③ M3 大厅评分
        n3 = cv.node(MX, 150, MW, 34,
                     ['match_score = 驿站 40 + 楼栋 30 + 片区 20 + 时窗 10',
                      '按分降序展示；仅给 pickup_code_masked，隐藏明文取件码 / 核验码'],
                     title='③ M3 顺路大厅评分与排序', title_fs=6.9, body_fs=5.85,
                     fill=G_HEAD, name='大厅评分')
        # ④ 抢单（乐观锁）
        n4 = cv.node(MX, 194, MW, 34,
                     ['校验 APPROVED · 非自单 · 信用 ≥ 60 · 在途 < 档位上限',
                      'BEGIN IMMEDIATE + version 条件 UPDATE；冲突回滚 409'],
                     title='④ 认证骑手抢单（乐观锁）', title_fs=6.9, body_fs=5.85,
                     fill=G_HEAD, name='乐观锁抢单')
        d1 = cv.diamond(mcx, 246, 140, 30, '抢单成功？', fs=6.5)
        # ⑤ 取件
        n5 = cv.node(MX, 270, MW, 34,
                     ['pickup_proof 必填 → PICKED_UP；可弃单（−5 分，回 PENDING）',
                      '明文取件码仅相关方可见，叠加学号 + 姓名动态水印'],
                     title='⑤ ACCEPTED → 取件（认证骑手）', title_fs=6.9, body_fs=5.85,
                     name='取件')
        # ⑥ 送达
        n6 = cv.node(MX, 314, MW, 34,
                     ['记录 delivered_at；超时只打 is_timeout 标记（不改状态）',
                      '核验前可发起纠纷冻结；骑手可申请一次延时 +20min'],
                     title='⑥ 送达 → DELIVERED', title_fs=6.9, body_fs=5.85,
                     name='送达')
        # ⑦ 核验结算
        n7 = cv.node(MX, 358, MW, 42,
                     ['核验码一致 → BEGIN IMMEDIATE 原子结算，按快照分账',
                      'runner_income / platform_fee / insurance_fee；按时 +1，超时 −8',
                      '清空 pickup_code → COMPLETED；写 fund_transactions / credit_logs'],
                     title='⑦ 核验结算（发单人或中标骑手提交 verify_code）', title_fs=6.9,
                     body_fs=5.85, fill=G_HEAD, name='核验结算')
        # ⑧ 评价
        n8 = cv.node(MX, 410, MW, 30,
                     ['每单限评一次（reviews.order_id UNIQUE）；rating ≥ 4 → 骑手 +1 信用'],
                     title='⑧ 订单评价与履约闭环', title_fs=6.9, body_fs=5.85,
                     name='评价')
        # M5 看板（全宽）
        n9 = cv.node(MX, 466, 402, 42,
                     ['只读聚合 orders / order_logs / fund_transactions / reviews / credit_logs：路线热力矩阵 · 24h 趋势 · 准时率 · 骑手收益信用榜 · 保障金池与流水',
                      '→ 管理员据此调整 pricing_rules 与运营策略（仅新订单生效），持续治理超时与纠纷'],
                     title='M5 校园接单热力与收益数据看板（闭环）', title_fs=6.9, body_fs=5.8,
                     fill=G_HEAD, name='M5看板')

        # 主流程连线
        cv.edge([(mcx, 42.2), (mcx, 48)])
        cv.edge([(mcx, 80), (mcx, 92)])
        cv.edge([(mcx, 138), (mcx, 150)])
        cv.edge([(mcx, 184), (mcx, 194)])
        cv.edge([(mcx, 228), (mcx, 231)])
        cv.edge([(mcx, 261), (mcx, 270)], label='是', lxy=(mcx + 9, 265.5), fs=6.2)
        cv.edge([(mcx, 304), (mcx, 314)])
        cv.edge([(mcx, 348), (mcx, 358)])
        cv.edge([(mcx, 400), (mcx, 410)])
        cv.edge([(mcx, 440), (mcx, 466)], label='订单 · 资金 · 流水 · 信用数据',
                lxy=(mcx + 7, 453), label_ha='left', fs=5.9)

        # ---------- 右侧异常 / 仲裁分支面板
        cv.node(RX, 92, RW, 44,
                ['PENDING + 本单发单人 → CANCELLED', '全额退还托管（ESCROW_REFUND）',
                 '清空 pickup_code；写 order_logs'],
                title='分支：接单前取消', title_fs=6.7, body_fs=5.8, fill=G_LIGHT,
                dashed=True, name='取消分支')
        cv.edge([(MX + MW, 115), (RX, 115)])
        cv.node(RX, 194, RW, 36,
                ['实名申请 runner_applications', '审核通过 → APPROVED（未认证抢单 403）'],
                title='前置：骑手实名与审核（M1）', title_fs=6.7, body_fs=5.8, fill=G_LIGHT,
                dashed=True, name='骑手资质')
        cv.edge([(RX, 212), (MX + MW, 212)], dashed=True)
        cv.node(RX, 234, RW, 38,
                ['409 ORDER_ALREADY_TAKEN（version 不匹配）',
                 '403：未认证 / 抢自单 / 信用 < 60 / 超在途上限',
                 '→ 返回顺路大厅重新选择'],
                title='分支：抢单失败', title_fs=6.7, body_fs=5.75, fill=G_LIGHT,
                dashed=True, name='抢单失败')
        cv.edge([(mcx + 70, 246), (RX, 246)], label='否', lxy=(mx_lbl := mcx + 82, 240),
                fs=6.2)
        cv.node(RX, 276, RW, 52,
                ['is_timeout = now > deadline_at 且状态 ∈',
                 '{ACCEPTED, PICKED_UP, DELIVERED}（保留原状态）',
                 'delay_count=0 时 +20min 一次，写 order_logs；二次 409',
                 '演示：simulate-timeout 将 deadline_at 拨回 now − 10min'],
                title='M4 独立超时预警与单次延时', title_fs=6.7, body_fs=5.7, fill=G_LIGHT,
                dashed=True, name='超时预警与延时')
        cv.edge([(MX + MW, 286), (RX, 286)], dashed=True)
        cv.node(RX, 338, RW, 108,
                ['ACCEPTED / PICKED_UP / DELIVERED 核验前发起',
                 '发单人举证 reason_type → DISPUTED（冻结结算）',
                 '骑手举证回复 runner_reply',
                 '管理员裁决 decision：',
                 '· FULL_REFUND / PARTIAL_PAYOUT → RESOLVED_REFUND',
                 '· REJECT_CLAIM → RESOLVED_RELEASE',
                 '单事务：退款 / 保障金赔付 / 放款 / 信用 −20 或 −10',
                 '清空 pickup_code；写 disputes / fund_transactions / credit_logs'],
                title='M4 纠纷冻结与三账联动仲裁', title_fs=6.7, body_fs=5.7, fill=G_LIGHT,
                dashed=True, name='纠纷仲裁')
        cv.edge([(MX + MW, 340), (RX, 340)], dashed=True)

        # ---------- 看板反馈闭环（左缘虚线回溯到发单计价）
        cv.edge([(MX, 487), (11, 487), (11, 115), (MX, 115)], dashed=True,
                label='看板反馈：管理员调整 pricing_rules（仅新单生效）· 超时与纠纷治理',
                lxy=(6.0, 300), label_rot=90, fs=5.6)

        # ---------- 图例
        cv.legend(22, 522, [('box', '角色操作（白底）'), ('fill', '系统处理（灰底）'),
                            ('dash', '异常 / 仲裁分支（虚线框）'), ('diamond', '判定'),
                            ('arrow', '数据 / 控制流')], fs=5.8, gap=9.0)

        cv.check('fig4_2_system_flowchart')


# =====================================================================
# 图 4-3 数据库全局 E-R 图（10 张表）
# =====================================================================
def build_er_diagram():
    out = OUT_DIR / 'fig4_3_er_diagram.png'
    H = 515.0
    with Fig(H, out=out) as cv:
        cv.title('图 4-3  校顺达数据库全局 E-R 图（10 张关系表）')

        AX, AW = 10.0, 108.0
        BX, BW = 150.0, 132.0
        CX, CW = 314.0, 108.0
        HEAD_H, ROW_H, TITLE_FS, ROW_FS = 15.0, 7.7, 6.6, 5.65

        def table(x, y, w, title, rows):
            h = HEAD_H + len(rows) * ROW_H + 3.0
            cv._shape(x, y, w, h, rounded=False, lw=1.15, zorder=3)
            cv.ax.add_patch(Rectangle((x, y), w, HEAD_H, fill=True, fc=G_HEAD,
                                      ec='none', zorder=3.2))
            cv.ax.add_line(Line2D([x, x + w], [y + HEAD_H, y + HEAD_H], color='black',
                                  lw=0.9, zorder=3.4))
            tfs = TITLE_FS
            if tw(title, tfs) > w - 8:
                tfs = max(5.5, tfs * (w - 8) / tw(title, tfs))
            cv.txt(x + w / 2, y + HEAD_H / 2, title, fs=tfs, bold=True, bg=False, zorder=6)
            fs = ROW_FS
            avail = w - 7
            need = max(tw(r, fs) for r in rows)
            if need > avail:
                fs = max(5.0, fs * avail / need)
            if need * fs / ROW_FS > avail * 1.01:
                cv.warnings.append('ER 行溢出: %s 需要 %.1f 可用 %.1f' % (title, need * fs / ROW_FS, avail))
            for i, r in enumerate(rows):
                yy = y + HEAD_H + 3.0 + ROW_H * (i + 0.5)
                cv.txt(x + 3.5, yy, r, fs=fs, ha='left', bg=False, zorder=6)
            cv.boxes.append((title[:18], x, y, x + w, y + h))
            cv.solids.append((title[:18], x, y, x + w, y + h))
            return {'x0': x, 'y0': y, 'x1': x + w, 'y1': y + h, 'cx': x + w / 2,
                    'cy': y + h / 2, 'h': h}

        def card(pts, c1='1', c2='N', s1=-1, s2=-1, off=9.0, gap=4.6, fs=5.4):
            """在折线起点 / 终点附近沿法向标注基数。"""
            p, q = pts[0], pts[1]
            n = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            ux, uy = (q[0] - p[0]) / n, (q[1] - p[1]) / n
            cv.txt(p[0] + ux * off - uy * s1 * gap, p[1] + uy * off + ux * s1 * gap,
                   c1, fs=fs, bg=False, zorder=9)
            p, q = pts[-1], pts[-2]
            n = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            ux, uy = (q[0] - p[0]) / n, (q[1] - p[1]) / n
            cv.txt(p[0] + ux * off - uy * s2 * gap, p[1] + uy * off + ux * s2 * gap,
                   c2, fs=fs, bg=False, zorder=9)

        def er(pts, c1='1', c2='N', s1=-1, s2=-1, name='', lxy=None, rot=0):
            cv.edge(pts, head=False, lw=0.95)
            card(pts, c1, c2, s1, s2)
            if name:
                if lxy is None:
                    a, b = pts[0], pts[1]
                    lxy = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 6)
                cv.txt(lxy[0], lxy[1], name, fs=5.2, bg=True, rot=rot, zorder=10)

        # ---------------- 表 1 行
        y1 = 34.0
        campus = table(AX, y1, AW, 'campus_locations 校园点位', [
            'PK id', 'UK name（点位名称）', 'category（驿站/宿舍/教学）',
            'zone（EAST/WEST/SOUTH/NORTH）'])
        users = table(BX, y1, BW, 'users 用户与账户', [
            'PK id', 'UK student_no（学号/工号）', 'name · role（user/admin）',
            'runner_status（四态）', 'credit_score（0～100，默认 85）',
            'balance（模拟余额）', 'FK preferred_pickup_id',
            'FK preferred_drop_id', 'is_demo（演示账号标记）'])
        runner = table(CX, y1, CW, 'runner_applications 骑手申请', [
            'PK id', 'FK user_id → users', 'real_name · apply_note',
            'status（PENDING/APPROVED/REJECTED）',
            'FK reviewed_by → users（管理员）', 'reviewed_at'])

        # ---------------- 表 2 行
        y2 = 153.3
        pricing = table(AX, y2, AW, 'pricing_rules 计价规则', [
            'PK id（单例 id = 1）', 'base_fee（默认 2.0）', 'cross_zone_fee（默认 1.0）',
            'size_fees_json（四档 JSON）', 'peak_fee（默认 1.0）',
            'platform_rate（默认 0.05）', 'high_credit_platform_rate',
            'insurance_rate（默认 0.02）'])
        credit = table(BX, y2, BW, 'credit_logs 信用审计', [
            'PK id', 'FK user_id → users', 'FK order_id → orders（可空）',
            'delta（分值增减）', 'score_after（0～100）', 'reason · created_at'])

        # ---------------- 表 3 行
        y3 = 260.0
        order_logs = table(AX, y3, AW, 'order_logs 状态审计', [
            'PK id', 'FK order_id → orders', 'FK operator_id → users',
            'action（create/grab/delay …）', 'from_status → to_status', 'remark · created_at'])
        orders = table(BX, y3, BW, 'orders 跑腿订单主表', [
            'PK id', 'UK order_no（业务单号）', 'FK creator_id → users（发单人）',
            'FK runner_id → users（中标骑手）',
            'FK pickup_loc_id → campus_locations', 'FK drop_loc_id → campus_locations',
            'status（9 状态枚举）', 'total_fee · version（乐观锁）',
            'pricing_snapshot_json（冻结快照）', 'verify_code · pickup_code（终态清空）',
            'deadline_at · delay_count · created_at'])
        disputes = table(CX, y3, CW, 'disputes 纠纷工单', [
            'PK id', 'FK order_id → orders（UNIQUE，1:1）',
            'FK claimant_id → users', 'FK resolved_by → users（管理员）',
            'status（OPEN/RESOLVED）', 'decision · payout_amount'])

        # ---------------- 表 4 行
        y4 = 394.7
        fund = table(BX, y4, BW, 'fund_transactions 资金流水', [
            'PK id', 'FK order_id → orders（可空）', 'FK user_id → users（可空）',
            'account_scope（5 类账户范围）', 'tx_type（6 种流水类型）',
            'amount · balance_after', 'remark · created_at'])
        reviews = table(CX, y4, CW, 'reviews 订单评价', [
            'PK id', 'FK order_id → orders（UNIQUE）', 'FK reviewer_id → users',
            'FK target_user_id → users', 'rating（1～5，CHECK）', 'credit_delta（0 或 +1）'])

        # ---------------- 关系连线
        # users 1:N runner_applications；campus 1:N users（偏好）；users 1:N orders
        er([(AX + AW, 48), (BX, 48)], '1', 'N', s1=-1, s2=-1)
        er([(BX + BW, 48), (CX, 48)], '1', 'N', s1=-1, s2=-1)
        # 直接垂直：users 1:N credit_logs；orders 1:N credit_logs；orders 1:N fund_transactions
        er([(BX + BW / 2, users['y1']), (BX + BW / 2, y2)], '1', 'N', s1=1, s2=1,
           name='user_id', lxy=(BX + BW / 2 + 5, 137), rot=0)
        er([(BX + BW / 2, y3), (BX + BW / 2, credit['y1'])], '1', 'N',
           s1=1, s2=1, name='order_id', lxy=(BX + BW / 2 + 5, 240.0))
        er([(BX + BW / 2, orders['y1']), (BX + BW / 2, y4)], '1', 'N',
           s1=-1, s2=-1, name='order_id', lxy=(BX + BW / 2 + 5, 379.0))
        # orders 1:N order_logs；orders 1:N disputes
        er([(BX, 280), (AX + AW, 280)], '1', 'N', s1=1, s2=1,
           name='order_id', lxy=((AX + AW + BX) / 2, 267.0))
        er([(BX + BW, 280), (CX, 280)], '1', '1', s1=-1, s2=-1)

        # ---- 左间隙车道：x=124 users→order_logs；x=130 campus→orders；x=136 users→orders
        er([(BX, 68), (124, 68), (124, 322), (AX + AW, 322)], '1', 'N', s1=-1, s2=1)
        er([(AX + AW, 58), (130, 58), (130, 340), (BX, 340)], '1', 'N', s1=-1, s2=-1)
        er([(BX, 90), (136, 90), (136, 300), (BX, 300)], '1', 'N', s1=-1, s2=-1)

        # ---- 右间隙车道：x=288 users→fund；x=294 orders→reviews；x=300 users→reviews；x=306 users→disputes
        er([(BX + BW, 112), (288, 112), (288, 448), (BX + BW, 448)], '1', 'N',
           s1=-1, s2=1)
        er([(BX + BW, 340), (294, 340), (294, 440), (CX, 440)], '1', '1',
           s1=-1, s2=-1)
        er([(BX + BW, 100), (300, 100), (300, 420), (CX, 420)], '1', 'N',
           s1=-1, s2=-1)
        er([(BX + BW, 88), (306, 88), (306, 172), (CX, 172)], '1', 'N',
           s1=-1, s2=-1)

        # ---------------- 说明
        cv.free(10, 486, '说明：1 / N 标注联系的基数（1:1 两端均为 1）；PK 主键、UK 唯一键、FK→表 外键。',
                fs=5.35, ha='left', color='#222222')
        cv.free(10, 496, 'operator_id 等审计引用以表内字段标注；pricing_snapshot_json 为下单时冻结的规则快照（非外键）。',
                fs=5.35, ha='left', color='#222222')
        cv.free(10, 506, 'users 与 campus_locations 的偏好点位、campus_locations 与 orders 的取/送点位均为 1:N 可选联系；外键由 PRAGMA foreign_keys=ON 强制。',
                fs=5.35, ha='left', color='#222222')

        cv.check('fig4_3_er_diagram')


# =====================================================================
# 图 4-4 顶层数据流图（Context DFD）
# =====================================================================
def build_dfd_context():
    out = OUT_DIR / 'fig4_4_dfd_context.png'
    H = 400.0
    with Fig(H, out=out) as cv:
        cv.title('图 4-4  校顺达系统顶层数据流图（Context DFD）')

        # 中心系统（单一加工 0）
        cv.node(148, 120, 136, 142,
                ['发单计价 · 资金托管 · 大厅履约',
                 '超时预警 · 纠纷仲裁 · 双向信用',
                 'REST /api/* · SQLite 10 张表',
                 '（加工 0 · 系统边界）'],
                title='校顺达众包调度平台', fill=G_HEAD, title_fs=8.6, body_fs=6.0,
                rounded=True, radius=12, name='系统0')

        # 外部实体
        cv.entity(4, 134, 64, 108, ['发单用户', '（学生 / 教职工）'], fs=6.4)
        cv.entity(364, 134, 64, 108, ['认证骑手', '（APPROVED）'], fs=6.4)
        cv.entity(162, 322, 108, 44, ['平台管理员', '（admin）'], fs=6.4)

        # 左侧数据流（发单用户 ↔ 系统）
        def lflow(y, text, out_dir=False, two=None):
            if out_dir:
                cv.edge([(148, y), (68, y)], lw=1.0)
            else:
                cv.edge([(68, y), (148, y)], lw=1.0)
            cv.txt(108, y - 6.4, text, fs=5.35, bg=False)
            if two:
                cv.txt(108, y + 7.0, two, fs=5.35, bg=False)
        lflow(140, '登录 / 注册 / 演示切换')
        lflow(168, '发单需求（点位/规格/加急）')
        lflow(196, '核验码 · 评价 · 纠纷举证')
        lflow(222, '订单状态 · 超时预警', out_dir=True)
        lflow(238, '计价与托管回执', out_dir=True, two='信用与仲裁结果')

        # 右侧数据流（认证骑手 ↔ 系统）
        def rflow(y, text, out_dir=False, two=None):
            if out_dir:
                cv.edge([(284, y), (364, y)], lw=1.0)
            else:
                cv.edge([(364, y), (284, y)], lw=1.0)
            cv.txt(324, y - 6.4, text, fs=5.35, bg=False)
            if two:
                cv.txt(324, y + 7.0, two, fs=5.35, bg=False)
        rflow(140, '实名申请 · 顺路偏好')
        rflow(168, '抢单/取件/送达/延时')
        rflow(196, '弃单 · 纠纷抗辩')
        rflow(222, '顺路评分 · 水印取件码', out_dir=True)
        rflow(238, '结算收益 · 信用变动', out_dir=True, two='审核状态 · 裁决结果')

        # 底部数据流（平台管理员 ↔ 系统）
        cv.edge([(182, 322), (182, 262)], lw=1.0)
        cv.txt(176, 288, '资质审核决定\n计价与抽成规则\n仲裁裁决 · 模拟超时', fs=5.6, ha='right',
               va='center', bg=False)
        cv.edge([(250, 262), (250, 322)], lw=1.0)
        cv.txt(256, 288, '待审申请 · 纠纷工单\nM5 看板（热力 / 准时率）\n保障金池 · 流水明细', fs=5.6,
               ha='left', va='center', bg=False)

        # 说明
        cv.free(216, 390,
                '说明：顶层 DFD 将系统视为单一加工 0，箭头标注系统与三类外部实体之间的数据流；'
                '内部 M1～M5 加工与数据存储分解见图 4-5、图 4-6。',
                fs=5.4, ha='center', color='#222222')

        cv.check('fig4_4_dfd_context')


# =====================================================================
# 图 4-5 0 层数据流图
# =====================================================================
def build_dfd_level0():
    out = OUT_DIR / 'fig4_5_dfd_level0.png'
    H = 466.0
    with Fig(H, out=out) as cv:
        cv.title('图 4-5  校顺达系统 0 层数据流图')

        PX, PW, PH = 160.0, 126.0, 52.0
        rows = [40.0, 118.0, 196.0, 274.0, 352.0]
        procs = [
            ('M1 实名认证与双向信用分', ['双轨认证 · 骑手审核', '四档信用与接单上限']),
            ('M2 需求发布与智能计价', ['点位选址 · 阶梯计价', '快照冻结 · 托管扣款']),
            ('M3 顺路大厅与履约状态机', ['顺路评分 · 乐观锁抢单', '9 状态 · 水印取件码']),
            ('M4 异常超时与纠纷仲裁', ['超时预警 · 单次延时', '纠纷冻结 · 三账联动']),
            ('M5 校园热力与收益看板', ['热力矩阵 · 24h 趋势', '准时率 · 保障金池流水']),
        ]
        for (t, ls), y in zip(procs, rows):
            cv.node(PX, y, PW, PH, ls, title=t, title_fs=6.7, body_fs=5.85,
                    fill=G_HEAD, name=t)

        # 外部实体（左列）
        cv.entity(8, 40, 68, 52, ['发单用户', '（user）'], fs=6.2)
        cv.entity(8, 196, 68, 52, ['认证骑手', '（APPROVED）'], fs=6.0)
        cv.entity(8, 274, 68, 52, ['平台管理员', '（admin）'], fs=6.0)

        # ---------- 实体 ↔ 加工 数据流（左通道：A=84, R=92, U=100）
        LANE = {'U': 100.0, 'R': 92.0, 'A': 84.0}

        def eflow(entity, y, label1, label2):
            lane = LANE[entity]
            cv.edge([(lane, y), (PX, y)], both=True, lw=0.95)
            cv.txt(131, y - 8.4, label1 + '\n' + label2, fs=5.1, bg=False, zorder=12)

        # 实体引出的主干
        cv.edge([(76, 46), (100, 46)], lw=0.95, head=False)
        cv.edge([(76, 242), (92, 242)], lw=0.95, head=False)
        cv.edge([(76, 320), (84, 320)], lw=0.95, head=False)
        # 主干竖线（U 到 M5，R 到 M5，A 到 M5）
        cv.edge([(100, 46), (100, 368)], lw=0.95, head=False)
        cv.edge([(92, 242), (92, 72)], lw=0.95, head=False)
        cv.edge([(92, 242), (92, 384)], lw=0.95, head=False)
        cv.edge([(84, 320), (84, 88)], lw=0.95, head=False)
        cv.edge([(84, 320), (84, 400)], lw=0.95, head=False)

        # M1
        eflow('U', 56, '→ 登录/演示切换', '← 会话令牌/信用')
        eflow('R', 72, '→ 实名申请', '← 审核状态')
        eflow('A', 88, '→ 审核决定', '← 待审申请')
        # M2
        eflow('U', 134, '→ 发单需求/选点', '← 计价/托管回执')
        eflow('A', 152, '→ 计价/抽成规则', '← 规则配置回执')
        # M3
        eflow('U', 212, '→ 取消/核验/评价', '← 状态/超时预警')
        eflow('R', 228, '→ 抢单/取件/送达/延时', '← 评分/取件码/收益')
        # M4
        eflow('U', 290, '→ 纠纷举证', '← 仲裁/退款结果')
        eflow('R', 306, '→ 纠纷抗辩', '← 裁决结果')
        eflow('A', 322, '→ 裁决/模拟超时', '← 纠纷工单/举证')
        # M5
        eflow('U', 368, '→ 看板查询', '← 脱敏宏观看板')
        eflow('R', 384, '→ 收益查询', '← 个人收益/排行')
        eflow('A', 400, '→ 看板查询', '← 全量看板/保障金流水')

        # ---------- 数据存储（右列分组）
        cv.layer(304, 22, 126, 348, '数据存储（D1～D6 分组）', fs=5.6, lw=1.0,
                 dashed=True, head_h=15.0)
        stores = [
            ('D1', '用户与信用', 46.0),
            ('D2', '点位与计价', 114.0),
            ('D3', '订单与日志', 192.0),
            ('D4', '资金流水', 234.0),
            ('D5', '纠纷工单', 282.0),
            ('D6', '订单评价', 324.0),
        ]
        for code, nm, sy in stores:
            cv.store(312, sy, 112, 34, code, nm, fs=6.0, code_w=28)

        # ---------- 加工 ↔ 存储 数据流（双向=读写，单向=写入/读取）
        def sflow(pts, both=False, label=None, lxy=None):
            cv.edge(pts, both=both, lw=0.8, label=label, lxy=lxy, fs=5.1, color='#555555')

        sflow([(286, 61), (312, 61)], both=True)                      # M1 ↔ D1
        sflow([(286, 131), (312, 131)], both=True)                    # M2 ↔ D2
        sflow([(286, 158), (291, 158), (291, 202), (312, 202)])       # M2 → D3
        sflow([(286, 166), (288, 166), (288, 246), (312, 246)])       # M2 → D4
        sflow([(286, 206), (294, 206), (294, 64), (312, 64)], both=True)   # M3 ↔ D1
        sflow([(286, 220), (312, 220)], both=True)                    # M3 ↔ D3
        sflow([(286, 242), (312, 242)])                               # M3 → D4
        sflow([(286, 236), (297, 236), (297, 340), (312, 340)])       # M3 → D6
        sflow([(286, 280), (300, 280), (300, 76), (312, 76)])         # M4 → D1
        sflow([(286, 292), (303, 292), (303, 212), (312, 212)], both=True)  # M4 ↔ D3
        sflow([(286, 300), (288, 300), (288, 256), (312, 256)])       # M4 → D4
        sflow([(286, 310), (312, 310)], both=True)                    # M4 ↔ D5
        # M5 只读聚合（数据存储区 → M5）
        sflow([(360, 370), (360, 380), (286, 380)])
        cv.txt(324, 373.5, '只读聚合 D1～D6', fs=5.1, bg=False)

        # ---------- 说明
        notes = [
            '数据存储分组：D1 用户与信用 = users / runner_applications / credit_logs；D2 点位与计价 = campus_locations / pricing_rules；',
            'D3 订单与日志 = orders / order_logs；D4 资金流水 = fund_transactions；D5 纠纷工单 = disputes；D6 订单评价 = reviews（对应 design/02 的 10 张表）。',
            '箭头语义：实体→加工为输入数据，加工→实体为输出数据；灰色箭头为数据存取（加工→存储为写入，存储→加工为读取，双向为读写）；M5 只读聚合各存储。',
        ]
        for i, note in enumerate(notes):
            cv.free(8, 428 + i * 11, note, fs=5.05, ha='left', color='#222222')

        cv.check('fig4_5_dfd_level0')


# =====================================================================
# 图 4-6 顺路抢单与履约结算 1 层数据流图
# =====================================================================
def build_dfd_level1_fulfillment():
    out = OUT_DIR / 'fig4_6_dfd_level1_fulfillment.png'
    H = 536.0
    with Fig(H, out=out) as cv:
        cv.title('图 4-6  顺路抢单与履约结算 1 层数据流图（M3 / M4 分解）')

        PX, PW, PH = 120.0, 120.0, 52.0
        PCX = PX + PW / 2
        rows = [40.0, 104.0, 168.0, 232.0, 296.0, 360.0, 424.0]
        procs = [
            ('3.1 顺路评分', ['match_score = 40+30+20+10', '输出 match_reasons']),
            ('3.2 大厅列表', ['PENDING 订单 · 按分排序', '隐藏 pickup_code / verify_code']),
            ('3.3 乐观锁抢单', ['BEGIN IMMEDIATE + version', '冲突 409 · 成功 ACCEPTED']),
            ('3.4 取件与送达', ['pickup_proof → PICKED_UP', '→ DELIVERED；弃单 −5']),
            ('3.5 核验结算与评价', ['verify_code → 原子分账', '清空 pickup_code · 评价']),
            ('4.1 超时预警与延时', ['is_timeout 独立标记', '单次延时 +20min']),
            ('4.2 纠纷仲裁', ['发单人举证 → DISPUTED', '三账联动裁决（单事务）']),
        ]
        for (t, ls), y in zip(procs, rows):
            cv.node(PX, y, PW, PH, ls, title=t, title_fs=6.5, body_fs=5.65,
                    fill=G_HEAD, name=t)

        # ---------- 外部实体（左列）
        cv.entity(4, 44, 46, 60, ['认证骑手', '（APPROVED）'], fs=6.0)
        cv.entity(4, 296, 46, 60, ['发单用户', '（user）'], fs=6.0)
        cv.entity(4, 416, 46, 60, ['平台管理员', '（admin）'], fs=5.9)

        # 实体主干
        LANE = {'R': 72.0, 'U': 64.0, 'A': 56.0}
        cv.edge([(50, 54), (72, 54)], lw=0.95, head=False)
        cv.edge([(72, 54), (72, 374)], lw=0.95, head=False)
        cv.edge([(50, 318), (64, 318)], lw=0.95, head=False)
        cv.edge([(64, 318), (64, 440)], lw=0.95, head=False)
        cv.edge([(50, 446), (56, 446)], lw=0.95, head=False)
        cv.edge([(56, 394), (56, 460)], lw=0.95, head=False)

        def eflow(entity, y, label1, label2):
            cv.edge([(LANE[entity], y), (PX, y)], both=True, lw=0.95)
            cv.txt(95.5, y - 8.0, label1 + '\n' + label2, fs=4.85, bg=False, zorder=12)

        eflow('R', 66, '→ 偏好/在途单', '← 匹配评分/标签')
        eflow('R', 124, '→ 大厅查询', '← 脱敏大厅列表')
        eflow('R', 188, '→ 抢单 version', '← 成功/409/403')
        eflow('R', 252, '→ 取件凭证/送达', '← 水印取件码')
        eflow('R', 310, '→ verify_code', '← 净收益/信用')
        eflow('U', 330, '→ 核验码/评价', '← 结算/评价结果')
        eflow('R', 374, '→ 延时申请', '← 超时预警')
        eflow('A', 394, '→ 模拟超时', '← 预警信息')
        eflow('U', 440, '→ 纠纷举证', '← 仲裁结果')
        eflow('A', 460, '→ 仲裁裁决', '← 工单/举证')

        # 加工间数据流
        for y0, lab in zip([92.0, 156.0, 220.0, 284.0],
                           ['顺路评分', 'PENDING 订单', 'ACCEPTED 订单', 'DELIVERED 订单']):
            cv.edge([(PCX, y0), (PCX, y0 + 12)], lw=0.95)
            cv.txt(PCX - 4, y0 + 6, lab, fs=4.7, ha='right', bg=False)

        # ---------- 数据存储（右列）
        cv.layer(312, 24, 118, 418, '数据存储（M3/M4 相关表）', fs=5.5, lw=1.0,
                 dashed=True, head_h=15.0)
        stores = [
            ('D1', '用户与点位', 'users · campus_locations', 42.0),
            ('D2', '订单主表', 'orders', 98.0),
            ('D3', '状态流水', 'order_logs', 156.0),
            ('D4', '资金流水', 'fund_transactions', 214.0),
            ('D5', '信用流水', 'credit_logs', 272.0),
            ('D6', '纠纷工单', 'disputes', 330.0),
            ('D7', '订单评价', 'reviews', 388.0),
        ]
        SX = 320.0
        for code, nm, sub, sy in stores:
            cv.store(SX, sy, 104, 42, code, nm, sub=sub, fs=5.6, code_w=25, name_fs=6.2)

        # ---------- 加工 ↔ 存储 数据流
        # 水平直达流（存储→加工=读，加工→存储=写）
        SC = '#555555'
        cv.edge([(SX, 60), (PX + PW, 60)], lw=0.8, color=SC)                        # 3.1 ← D1
        cv.edge([(SX, 120), (PX + PW, 120)], lw=0.8, color=SC)                      # 3.2 ← D2
        cv.edge([(PX + PW, 184), (SX, 184)], both=True, lw=0.8, color=SC)           # 3.3 ↔ D3
        cv.edge([(PX + PW, 304), (SX, 304)], lw=0.8, color=SC)                      # 3.5 → D5

        # 需要竖直车道的数据流：(源出口 y, 目标 y, 方向, 名称)
        lane_flows = [
            (76, 134, 'from', '3.1←D2'),
            (174, 125, 'rw', '3.3↔D2'),
            (196, 72, 'from', '3.3←D1'),
            (238, 131, 'rw', '3.4↔D2'),
            (248, 192, 'to', '3.4→D3'),
            (306, 112, 'rw', '3.5↔D2'),
            (316, 246, 'to', '3.5→D4'),
            (336, 66, 'rw', '3.5↔D1'),
            (344, 408, 'to', '3.5→D7'),
            (366, 107, 'rw', '4.1↔D2'),
            (380, 168, 'to', '4.1→D3'),
            (430, 352, 'rw', '4.2↔D6'),
            (438, 100, 'rw', '4.2↔D2'),
            (446, 240, 'to', '4.2→D4'),
            (454, 292, 'to', '4.2→D5'),
            (462, 54, 'rw', '4.2↔D1'),
        ]
        # 贪心分配车道：9 条车道，区间不重叠即可复用
        lane_occ = [[] for _ in range(10)]
        assigned = []
        for ey, ty, dr, nm in sorted(lane_flows, key=lambda f: (min(f[0], f[1]), f[1])):
            lo, hi = min(ey, ty), max(ey, ty)
            for li in range(10):
                if all(hi < a or lo > b for a, b in lane_occ[li]):
                    lane_occ[li].append((lo, hi))
                    assigned.append((li, ey, ty, dr, nm))
                    break
            else:
                cv.warnings.append('车道不足: %s' % nm)
        for li, ey, ty, dr, nm in assigned:
            lx = 246.0 + 7.5 * li
            if dr == 'rw':
                cv.edge([(PX + PW, ey), (lx, ey), (lx, ty), (SX, ty)], both=True, lw=0.8, color=SC)
            elif dr == 'to':
                cv.edge([(PX + PW, ey), (lx, ey), (lx, ty), (SX, ty)], lw=0.8, color=SC)
            else:
                cv.edge([(SX, ty), (lx, ty), (lx, ey), (PX + PW, ey)], lw=0.8, color=SC)

        # ---------- 说明
        notes = [
            '数据存储：D1 用户与点位 = users / campus_locations；D2 订单 = orders；D3 状态流水 = order_logs；D4 资金流水 = fund_transactions；',
            'D5 信用流水 = credit_logs；D6 纠纷 = disputes；D7 评价 = reviews。3.1 顺路评分读取骑手偏好、在途单点位与 PENDING 订单；',
            '箭头语义：黑色箭头为实体与加工、加工之间的数据流；灰色箭头为加工与存储之间的数据存取（→存储为写入，存储→加工为读取，双向为读写）。',
        ]
        for i, note in enumerate(notes):
            cv.free(8, 492 + i * 11, note, fs=5.0, ha='left', color='#222222')

        cv.check('fig4_6_dfd_level1_fulfillment')


BUILDERS = {
    'fig4_1': build_architecture,
    'fig4_2': build_system_flowchart,
    'fig4_3': build_er_diagram,
    'fig4_4': build_dfd_context,
    'fig4_5': build_dfd_level0,
    'fig4_6': build_dfd_level1_fulfillment,
}


def main(argv):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    keys = argv[1:] or list(BUILDERS.keys())
    for k in keys:
        if k not in BUILDERS:
            print('unknown figure:', k)
            continue
        BUILDERS[k]()


if __name__ == '__main__':
    main(sys.argv)
