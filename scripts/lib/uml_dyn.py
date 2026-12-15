# -*- coding: utf-8 -*-
"""
UML 动态图元渲染库 —— 顺序图 / 协作图 / 活动图，300dpi 黑白。

设计要点
--------
1. 坐标系：**1 图元单位 = 1pt**。画布宽固定 432pt（= 6.00 in = 15.24cm），
   插入 Word 时 1:1 无缩放，因此"图内 pt" = "文档内 pt"，字号所见即所得。
   画布高度按内容行数动态累加后传入。
2. 所有文字统一走 self.txt()：顺带登记包围盒，report_labels() 可查出
   "消息标签互相压盖 / 标签压住激活条"这类顺序图最典型的版面缺陷。
3. 生命线、链等"贯穿型长线"不登记进 segs，避免几何自检的假阳性；
   活动图复用父类 report() 做"边不穿节点"检查。
4. 消息端点自动避开激活条（由 builders 传入偏移）。

用法
----
    with DynCanvas(432, 300, out='fig.png') as cv:
        cv.lifeline_obj(60, 12, ':借书管理器', stereo='«control»')
        cv.msg(60, 180, 90, '校验借书证()')
        cv.report_labels()
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from uml_render import (Canvas, text_em, LW_BOX, LW_LINE, LW_DEP,  # noqa: E402
                        DASH_DEP, FONT_CN)

import matplotlib.pyplot as plt                                     # noqa: E402
from matplotlib.patches import Polygon, Rectangle, FancyBboxPatch, Circle  # noqa: E402
from matplotlib.lines import Line2D                                 # noqa: E402

# ---------------------------------------------------------------- 字号
FS_LIFE = 7.6        # 生命线头框名称
FS_STEREO = 6.2      # «boundary» 等构造型
FS_MSG = 7.2         # 消息名
FS_GUARD = 6.8       # 片段守卫 / 分支守卫
FS_FRAG = 7.2        # 片段标签 alt/opt
FS_ACT = 7.8         # 活动名
FS_EDGE = 6.6        # 活动边守卫
FS_OBJ = 7.4         # 协作图对象名
FS_SEQ = 6.9         # 协作图序号消息
FS_NODE = 7.0        # 初始/结束/并发条说明
FS_LANE = 8.2        # 泳道标题

LIFE_DASH = (0, (4.5, 3.2))
ACT_W = 7.0          # 激活条宽度（pt）
FRAG_TAG_W = 26.0    # 片段标签五边形宽
FRAG_TAG_H = 13.0    # 片段标签五边形高
LANE_HEAD_H = 19.0   # 泳道标题带高


class DynCanvas(Canvas):
    """在 Canvas 之上增加动态视图图元。"""

    def __init__(self, W, H, out=None, dpi=300, base_pt=432.0):
        super().__init__(W, H, out=out, dpi=dpi, base_pt=base_pt)
        self.OVERFLOW = []          # 覆盖掉父类的类属性，避免跨实例累积
        self.labels = []            # (name, x0, y0, x1, y1) 文字包围盒
        self.solids = []            # 不允许被文字压盖的实心/线框图元（激活条、对象框、活动节点）
        self.boxes = []             # 仅活动图节点参与"边不穿框"检查
        self.segs = []              # 仅活动图活动边参与交叉检查

    # ========================================================== 文字
    def txt(self, x, y, s, fs=FS_MSG, ha='center', va='center', rot=0,
            bg=True, italic=False, bold=False, color='black', reg=True,
            zorder=9):
        """统一文字出口：估宽登记包围盒，便于 report_labels() 查压字。"""
        kw = dict(ha=ha, va=va, fontsize=fs, color=color, rotation=rot,
                  rotation_mode='anchor', zorder=zorder)
        if italic:
            kw['style'] = 'italic'
        if bold:
            kw['fontweight'] = 'bold'
        if bg:
            kw['bbox'] = dict(fc='white', ec='none', pad=1.1)
        self.ax.text(x, y, s, **kw)
        if reg:
            lines = s.split('\n')
            w = max(text_em(t) for t in lines) * fs
            h = len(lines) * fs * 1.28
            if rot in (90, -90, 270):
                w, h = h, w
            x0 = x - w / 2 if ha == 'center' else (x if ha == 'left' else x - w)
            y0 = y - h / 2 if va == 'center' else (y if va == 'top' else y - h)
            self.labels.append((s.replace('\n', ' ')[:18], x0, y0, x0 + w, y0 + h))

    def _underline(self, cx, cy, s, fs, zorder=9):
        w = text_em(s) * fs
        y = cy + fs * 0.52
        self.ax.add_line(Line2D([cx - w / 2, cx + w / 2], [y, y],
                                color='black', lw=0.9, zorder=zorder))

    # ========================================================== 生命线
    def lifeline_obj(self, x, top, label, stereo=None, w=56.0, h=22.0,
                     bottom=None, underline=True):
        """对象生命线：头框 + 虚线。返回 dict（含 cx/y0/y1 等）。"""
        sh = 9.0 if stereo else 0.0
        hh = h + sh
        self.ax.add_patch(Rectangle((x - w / 2, top), w, hh, fill=True,
                                    fc='white', ec='black', lw=LW_BOX, zorder=3))
        if stereo:
            self.txt(x, top + sh * 0.52, stereo, fs=FS_STEREO, italic=True,
                     bg=False, color='#333', zorder=9)
        cy = top + sh + h / 2
        self.txt(x, cy, label, fs=FS_LIFE, bold=False, bg=False, zorder=9)
        if underline:
            self._underline(x, cy, label, FS_LIFE)
        b = bottom if bottom is not None else top + hh
        return {'cx': x, 'y0': top, 'y1': b, 'top': top, 'w': w, 'hh': hh,
                'bottom': top + hh, 'x0': x - w / 2, 'x1': x + w / 2}

    def lifeline_actor(self, x, top, label, scale=0.60, fs=7.6):
        """参与者生命线：火柴人 + 姓名 + 虚线。"""
        a = self.actor(x, top, '', scale=scale)
        ly = a['bottom'] + 11.0
        self.txt(x, ly, label, fs=fs, bg=False, zorder=9)
        return {'cx': x, 'y0': top, 'y1': top, 'top': top,
                'bottom': ly + 5.0, 'x0': a['left'], 'x1': a['right'], 'w': 0}

    def lifeline_down(self, x, y0, y1):
        """画生命线虚线主体（从头框/姓名下方到底部）。"""
        self.ax.add_line(Line2D([x, x], [y0, y1], color='black', lw=1.0,
                                linestyle=LIFE_DASH, zorder=1))

    def activation(self, x, y0, y1, w=ACT_W):
        self.ax.add_patch(Rectangle((x - w / 2, y0), w, y1 - y0, fill=True,
                                    fc='white', ec='black', lw=1.0, zorder=3))
        self.solids.append(('激活条@%d' % x, x - w / 2, y0, x + w / 2, y1))

    def destruction(self, x, y, w=13.0):
        d = self.pt(0) or 1
        self.ax.add_line(Line2D([x - w / 2, x + w / 2], [y - w / 2, y + w / 2],
                                color='black', lw=1.3, zorder=6))
        self.ax.add_line(Line2D([x - w / 2, x + w / 2], [y + w / 2, y - w / 2],
                                color='black', lw=1.3, zorder=6))

    # ========================================================== 消息
    def head(self, tip, d, kind='solid', L=8.4, hw=2.7, zorder=7):
        """消息/活动边专用箭头：细长比例（父类的实心三角偏宽，不适合消息）。"""
        n = math.hypot(d[0], d[1]) or 1.0
        ux, uy = d[0] / n, d[1] / n
        px, py = -uy, ux
        bx, by = tip[0] - ux * L, tip[1] - uy * L
        a = (bx + px * hw, by + py * hw)
        b = (bx - px * hw, by - py * hw)
        if kind == 'solid':
            self.ax.add_patch(Polygon([tip, a, b], closed=True, fc='black',
                                      ec='black', lw=0.7, zorder=zorder))
        else:
            self.ax.add_line(Line2D([a[0], tip[0], b[0]],
                                    [a[1], tip[1], b[1]], color='black',
                                    lw=1.15, zorder=zorder,
                                    solid_capstyle='round'))

    def msg(self, x0, x1, y, text, kind='sync', above=True, fs=FS_MSG,
            guard=None, gap=4.4, label_dx=0.0, ha='center'):
        """
        水平消息。kind: sync(实线+实心箭头) / return(虚线+开口箭头) / async(实线+开口箭头)
        x0 -> x1 为实际箭头方向；标签默认置箭线上方。
        """
        dashed = (kind == 'return')
        lw = 1.0 if dashed else 1.15
        self.ax.add_line(Line2D([x0, x1], [y, y], color='black', lw=lw,
                                linestyle=DASH_DEP if dashed else '-',
                                solid_capstyle='butt', zorder=6))
        d = (1 if x1 >= x0 else -1, 0)
        self.head((x1, y), d, 'solid' if kind == 'sync' else 'open')
        lab = (guard + ' ' if guard else '') + text
        nl = lab.count(chr(10)) + 1
        ly = (y - gap - fs * 0.62 * nl if above
              else y + gap + fs * 0.62 * nl)
        self.txt((x0 + x1) / 2 + label_dx, ly, lab, fs=fs, ha=ha)

    def msg_self(self, x, y, text, kind='sync', dx=22.0, dy=13.0, guard=None,
                 out=3.5, fs=FS_MSG, d='R'):
        """自消息：自激活条边缘折返；d='R' 向右折返、'L' 向左折返。"""
        dashed = (kind == 'return')
        sg = 1.0 if d != 'L' else -1.0
        x0 = x + out * sg
        pts = [(x0, y), (x0 + dx * sg, y), (x0 + dx * sg, y + dy), (x0, y + dy)]
        for i in range(len(pts) - 1):
            self.ax.add_line(Line2D([pts[i][0], pts[i + 1][0]],
                                    [pts[i][1], pts[i + 1][1]],
                                    color='black', lw=1.05,
                                    linestyle=DASH_DEP if dashed else '-',
                                    zorder=6))
        self.head((x0, y + dy), (-sg, 0),
                  'solid' if kind == 'sync' else 'open', L=7.0, hw=2.4)
        lab = (guard + ' ' if guard else '') + text
        nl = lab.count(chr(10)) + 1
        # 标签一律写在折返区上方：避免与下方组合片段的上边框抢同一条横线
        lx = x0 + (dx + 4.0) * sg
        self.txt(lx, y - 3.0 - (fs * 0.62 * nl), lab,
                 fs=FS_MSG - 0.3, ha=('left' if sg > 0 else 'right'))

    # ========================================================== 片段
    def fragment(self, x0, y0, x1, y1, tag='alt', guard='', seps=(),
                 fs=FS_GUARD):
        """组合片段：外框 + 左上五边形标签 + 可选分隔线与分支守卫。"""
        self.ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False,
                                    ec='black', lw=1.25, zorder=2))
        tw, th = FRAG_TAG_W, FRAG_TAG_H
        self.ax.add_patch(Polygon([(x0, y0), (x0 + tw, y0),
                                   (x0 + tw - 6, y0 + th), (x0, y0 + th)],
                                  closed=True, fc='white', ec='black',
                                  lw=1.15, zorder=4))
        self.txt(x0 + (tw - 6) / 2, y0 + th / 2, tag, fs=FS_FRAG, bold=True,
                 bg=False, zorder=6)
        if guard:
            self.txt(x0 + tw + 4, y0 + th / 2, guard, fs=fs, ha='left',
                     bg=False, zorder=6)
        for sy, sg in seps:
            self.ax.add_line(Line2D([x0, x1], [sy, sy], color='black', lw=1.0,
                                    linestyle=(0, (5, 3)), zorder=2))
            if sg:
                self.txt(x0 + 5, sy + 6.4, sg, fs=fs, ha='left', bg=True,
                         zorder=6)

    # ========================================================== 协作图
    def obj_box(self, cx, cy, w, h, label, underline=True):
        """协作图对象框；名称带下划线。"""
        self.ax.add_patch(Rectangle((cx - w / 2, cy - h / 2), w, h, fill=True,
                                    fc='white', ec='black', lw=LW_BOX, zorder=3))
        self.txt(cx, cy, label, fs=FS_OBJ, bg=False, zorder=9)
        if underline:
            self._underline(cx, cy, label, FS_OBJ)
        self.boxes.append((label, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
        self.solids.append((label, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
        return {'cx': cx, 'cy': cy, 'x0': cx - w / 2, 'x1': cx + w / 2,
                'y0': cy - h / 2, 'y1': cy + h / 2}

    def link(self, p1, p2):
        """协作图的链：实线、无箭头。"""
        self.ax.add_line(Line2D([p1[0], p2[0]], [p1[1], p2[1]], color='black',
                                lw=1.15, zorder=1))

    def link_edge(self, b1, b2, pad=0.0):
        """两个对象框之间的链端点（贴框边）。"""
        c1 = (b1['cx'], b1['cy'])
        c2 = (b2['cx'], b2['cy'])
        return self.rect_edge(b1, c2), self.rect_edge(b2, c1)

    def msg_on_link(self, p1, p2, seq, text, t=0.5, side=1, gap=5.0,
                    fs=FS_SEQ, arrow=True, alen=7.0):
        """
        链上的序号消息：沿链方向的小箭头 + 偏置的水平标签。
        side: +1 / -1 决定标签落在链的哪一侧（同链多条消息用不同 side 与 t 避让）。
        """
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n
        px, py = -uy, ux
        cx = p1[0] + dx * t
        cy = p1[1] + dy * t
        if arrow:
            a0 = (cx - ux * alen, cy - uy * alen)
            a1 = (cx + ux * alen, cy + uy * alen)
            self.ax.add_line(Line2D([a0[0], a1[0]], [a0[1], a1[1]],
                                    color='black', lw=1.3, zorder=6))
            self.head(a1, (ux, uy), 'solid', L=7.0, hw=2.4)
        lab = '%s: %s' % (seq, text)
        tw = text_em(lab) * fs
        th = fs * 1.28
        off = gap + (th / 2 if abs(uy) > 0.55 else 0.0)
        self.txt(cx + px * off * side, cy + py * off * side, lab, fs=fs)

    # ========================================================== 活动图
    def lane(self, x0, y0, x1, y1, title):
        self.ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False,
                                    ec='black', lw=1.25, zorder=1))
        self.ax.add_line(Line2D([x0, x1], [y0 + LANE_HEAD_H, y0 + LANE_HEAD_H],
                                color='black', lw=1.1, zorder=2))
        self.txt((x0 + x1) / 2, y0 + LANE_HEAD_H / 2, title, fs=FS_LANE,
                 bold=True, bg=False, zorder=5)

    def lane_splits(self, xs, y0, y1):
        for x in xs:
            self.ax.add_line(Line2D([x, x], [y0, y1], color='black', lw=1.25,
                                    zorder=1))

    def activity(self, cx, cy, w, h, text, fs=FS_ACT):
        self.ax.add_patch(FancyBboxPatch((cx - w / 2, cy - h / 2), w, h,
                                         boxstyle='round,pad=0,rounding_size=7',
                                         fill=True, fc='white', ec='black',
                                         lw=LW_BOX, zorder=3))
        self.txt(cx, cy, text, fs=fs, bg=False, zorder=6)
        self.boxes.append((text.replace('\n', ' ')[:14], cx - w / 2, cy - h / 2,
                           cx + w / 2, cy + h / 2))
        return {'cx': cx, 'cy': cy, 'x0': cx - w / 2, 'x1': cx + w / 2,
                'y0': cy - h / 2, 'y1': cy + h / 2, 'kind': 'act'}

    def decision(self, cx, cy, w, h, text='', fs=FS_ACT - 0.4):
        self.ax.add_patch(Polygon([(cx, cy - h / 2), (cx + w / 2, cy),
                                   (cx, cy + h / 2), (cx - w / 2, cy)],
                                  closed=True, fill=True, fc='white', ec='black',
                                  lw=LW_BOX, zorder=3))
        if text:
            self.txt(cx, cy, text, fs=fs, bg=False, zorder=6)
        self.boxes.append((text[:14] or 'decision', cx - w / 2, cy - h / 2,
                           cx + w / 2, cy + h / 2))
        return {'cx': cx, 'cy': cy, 'x0': cx - w / 2, 'x1': cx + w / 2,
                'y0': cy - h / 2, 'y1': cy + h / 2, 'kind': 'dia', 'w': w, 'h': h}

    def node_start(self, cx, cy, r=4.6):
        self.ax.add_patch(Circle((cx, cy), r, fill=True, fc='black',
                                 ec='black', zorder=4))

    def node_end(self, cx, cy, r=7.0):
        self.ax.add_patch(Circle((cx, cy), r, fill=True, fc='white',
                                 ec='black', lw=1.3, zorder=4))
        self.ax.add_patch(Circle((cx, cy), r * 0.56, fill=True, fc='black',
                                 ec='black', zorder=5))

    def bar(self, cx, cy, w=76.0, h=6.0):
        """分岔/汇合条（并发）。"""
        self.ax.add_patch(Rectangle((cx - w / 2, cy - h / 2), w, h, fill=True,
                                    fc='black', ec='black', zorder=4))
        return {'cx': cx, 'cy': cy, 'x0': cx - w / 2, 'x1': cx + w / 2,
                'y0': cy - h / 2, 'y1': cy + h / 2, 'kind': 'bar'}

    def flow(self, pts, label='', at=0.5, side=1, dashed=False, arrow=True,
             fs=FS_EDGE, mask=True):
        """活动边：折线 + 开口箭头；label 为守卫/说明。"""
        for i in range(len(pts) - 1):
            ln, = self.ax.plot([pts[i][0], pts[i + 1][0]],
                               [pts[i][1], pts[i + 1][1]], color='black',
                               lw=1.15, solid_capstyle='butt', zorder=2)
            if dashed:
                ln.set_linestyle(DASH_DEP)
            self.segs.append((pts[i], pts[i + 1]))
        if arrow:
            d = (pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
            self.head(pts[-1], d, 'open', L=7.6, hw=2.5)
        if label:
            i = min(int((len(pts) - 1) * at), len(pts) - 2)
            a, b = pts[i], pts[i + 1]
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            n = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            px, py = -(b[1] - a[1]) / n, (b[0] - a[0]) / n
            self.txt(mx + px * side * 6.0, my + py * side * 6.0, label, fs=fs)

    @staticmethod
    def edge_of(node, toward):
        """活动节点朝 toward 方向的边界点：菱形按真菱形求交，其余按包围盒。"""
        cx, cy = node['cx'], node['cy']
        dx, dy = toward[0] - cx, toward[1] - cy
        if dx == 0 and dy == 0:
            return (cx, cy)
        if node.get('kind') == 'dia':
            hw, hh = node['w'] / 2, node['h'] / 2
            t = 1.0 / (abs(dx) / hw + abs(dy) / hh)
            return (cx + dx * t, cy + dy * t)
        hw = (node['x1'] - node['x0']) / 2
        hh = (node['y1'] - node['y0']) / 2
        t = min(hw / abs(dx) if dx else float('inf'),
                hh / abs(dy) if dy else float('inf'))
        return (cx + dx * t, cy + dy * t)

    # ========================================================== 自检
    def report_labels(self, verbose=True):
        bad = []
        n = len(self.labels)
        for i in range(n):
            a = self.labels[i]
            for j in range(i + 1, n):
                b = self.labels[j]
                ox = min(a[3], b[3]) - max(a[1], b[1])
                oy = min(a[4], b[4]) - max(a[2], b[2])
                if ox > 2.0 and oy > 1.6:
                    area = ox * oy
                    amin = min((a[3] - a[1]) * (a[4] - a[2]),
                               (b[3] - b[1]) * (b[4] - b[2]))
                    if area > 0.30 * amin:
                        bad.append((a[0], b[0], round(ox, 1), round(oy, 1)))
        hit = []
        for a in self.labels:
            acx, acy = (a[1] + a[3]) / 2, (a[2] + a[4]) / 2
            for b in self.solids:
                # 文字本身就在该图元内部（对象框/活动节点的名字）不算压盖
                if b[1] - 1 <= acx <= b[3] + 1 and b[2] - 1 <= acy <= b[4] + 1:
                    continue
                ox = min(a[3], b[3]) - max(a[1], b[1])
                oy = min(a[4], b[4]) - max(a[2], b[2])
                if ox > 1.0 and oy > 0.8:
                    hit.append((a[0], b[0], round(ox, 1), round(oy, 1)))
        if verbose:
            print('[check] 文字块 %d 个' % n)
            if hit:
                print('[check] 文字压图元 %d 处' % len(hit))
                for x in hit[:10]:
                    print('   - %r 压 %r  %.1f×%.1f' % x)
            else:
                print('[check] 文字不压图元')
            if bad:
                print('[check] 文字互相压盖 %d 处' % len(bad))
                for x in bad[:12]:
                    print('   - %r × %r  重叠 %.1f×%.1f' % x)
            else:
                print('[check] 文字无压盖')
        return bad

    def bounds_ok(self, verbose=True):
        """文字/图元是否越出画布。"""
        over = []
        for nm, x0, y0, x1, y1 in self.labels:
            if x0 < -1 or y0 < -1 or x1 > self.W + 1 or y1 > self.H + 1:
                over.append((nm, round(x0), round(y0), round(x1), round(y1)))
        if verbose:
            print('[check] 越界 %d 处' % len(over), *over[:8], sep='\n  ' if over else ' ')
        return over


# ----------------------------------------------------------------- 便捷函数
def seq_height(n_rows, head_h=22.0, stereo=False, top=12.0, gap=22.0,
               lead=28.0, tail=18.0, self_rows=()):
    """顺序图总高度估算：self_rows 中的行号按 1.55 倍行距计。"""
    h = top + head_h + (9.0 if stereo else 0.0) + lead
    for i in range(n_rows):
        h += gap * (1.6 if i in self_rows else 1.0)
    return h + tail


if __name__ == '__main__':
    # 冒烟图：3 条生命线 + 1 个 alt 片段 + 1 条自消息
    out = os.path.join(os.path.dirname(HERE), '_design', '_smoke_seq.png')
    H = seq_height(5, self_rows=(2,))
    with DynCanvas(432, H, out=out) as cv:
        a = cv.lifeline_actor(48, 10, '读者', scale=0.55)
        b = cv.lifeline_obj(190, 12, ':借书管理器', stereo='«control»')
        c = cv.lifeline_obj(340, 12, ':借书证')
        for L in (a, b, c):
            cv.lifeline_down(L['cx'], L['bottom'], H - 8)
        cv.activation(b['cx'], 70, 150)
        cv.fragment(180, 62, 400, 160, tag='alt', guard='[借书证有效]',
                    seps=[(112, '[无效]')])
        cv.msg(48, 186, 80, '扫描读者编号', above=True)
        cv.msg(190, 336, 96, '校验借书证(编号)')
        cv.msg(340, 190, 112, '返回证状态', kind='return', above=False)
        cv.msg_self(190, 126, '查询借阅信息()')
        cv.msg(190, 340, 168, '查询身份与借阅信息')
        cv.msg(340, 190, 184, '返回身份与借阅信息', kind='return', above=False)
        cv.report_labels()
        cv.bounds_ok()
