# -*- coding: utf-8 -*-
"""
UML 图元渲染库 —— 300dpi 黑白，精确控制，供实验二两张图共用。

设计要点
--------
1. 坐标系：原点在左上角，y 向下（与 B_class_design.md / A_usecase_design.md 的坐标表一致），
   调用方直接抄坐标表即可，无需 y 取反。
2. 物理尺寸锁定：图宽固定 6.0 in = 15.24 cm，插入 Word 时 1:1 无缩放，
   因此"图内 pt" = "文档内 pt"，字号所见即所得。
   units_per_pt = W / 432.0（432pt = 6in）。
3. 所有连线端点必须落在图元边界上 —— 由 ellipse_edge / rect_edge 计算，
   杜绝冒烟图暴露的"箭头钻进椭圆内部"缺陷。
4. 连线跨越其他连线时用白色描边做视觉断口（工程制图惯例），
   不允许穿越类框 —— 由 diagnose() 自动检查。

用法
----
    from uml_render import Canvas, Box, Ellipse

    with Canvas(1520, 1400, out='fig.png') as cv:
        cv.actor(120, 400, '读者')
        cv.usecase(400, 300, 260, 90, '查找图书')
        cv.assoc((200, 380), (330, 320))
        cv.report()          # 打印几何自检结果
"""

import math
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.patches import Ellipse, Polygon, FancyArrowPatch, Rectangle
from matplotlib.lines import Line2D

# ---------------------------------------------------------------- 样式常量
# Microsoft YaHei 优先：它是本机唯一同时具备 «» 字形（U+00AB/00BB）
# 与 Bold 700 字重的中文字体，SimHei 缺 guillemet 会把 «use» 渲染成豆腐块。
FONT_CN = ['Microsoft YaHei', 'SimHei', 'SimSun']
FONT_EN = ['Times New Roman', 'DejaVu Serif']

LW_BOX = 1.4          # 图元外框线宽
LW_LINE = 1.2         # 关系线线宽
LW_DEP = 1.0          # 依赖虚线线宽
DASH_DEP = (0, (6, 4))
DASH_EXT = (0, (6, 4))

FS_CLASS = 9.6        # 类名
FS_STEREO = 6.8       # «control» 构造型
FS_MEMBER = 7.2       # 属性/操作行
FS_UC = 8.6           # 用例名
FS_ACTOR = 8.6        # 参与者名
FS_REL = 6.9          # 关系名 / «include»
FS_MULT = 6.9         # 多重性

GRAY_HEAD = '#F2F2F2'   # 类名格浅底

# 中西文混排宽度估算（单位 em）：全角 1.0，半角约 0.52
_ASCII_W = 0.52


def text_em(s):
    """估算字符串宽度，返回以当前字号 em 为单位的宽度。"""
    w = 0.0
    for ch in s:
        if ord(ch) < 0x2E80:
            w += _ASCII_W
        else:
            w += 1.0
    return w


class Canvas:
    """画布上下文：负责坐标系、导出、以及几何自检的登记簿。"""

    def __init__(self, W, H, out=None, dpi=300, pad=0.0, base_pt=432.0):
        self.W, self.H = float(W), float(H)
        self.dpi = dpi
        self.out = out
        self.upp = self.W / base_pt          # units per pt
        self.fig_w_in = 6.0                  # 固定 15.24cm
        self.fig_h_in = self.fig_w_in * self.H / self.W

        self.boxes = []      # (name, x0, y0, x1, y1) 参与"连线不得穿越"检查
        self.segs = []       # (name, (x1,y1), (x2,y2))  线段登记
        self._pending = []

        plt.rcParams['font.sans-serif'] = FONT_CN
        plt.rcParams['axes.unicode_minus'] = False

        self.fig = plt.figure(figsize=(self.fig_w_in, self.fig_h_in), dpi=dpi)
        self.ax = self.fig.add_axes([0, 0, 1, 1])   # 满版，无留白
        self.ax.set_xlim(-pad, self.W + pad)
        self.ax.set_ylim(self.H + pad, -pad)        # y 反转：原点左上
        self.ax.set_aspect('equal')
        self.ax.axis('off')
        self.ax.set_facecolor('white')

    # ----------------------------------------------------------- 生命周期
    def resize(self, W=None, H=None):
        """按内容实际高度收缩画布（保持 15.24cm 宽，pt 与文档一致）。"""
        if W:
            self.W = float(W)
            self.upp = self.W / 432.0
        if H:
            self.H = float(H)
        self.fig_h_in = self.fig_w_in * self.H / self.W
        self.fig.set_size_inches(self.fig_w_in, self.fig_h_in)
        self.ax.set_xlim(0, self.W)
        self.ax.set_ylim(self.H, 0)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        if a[0] is None:
            self.save(self.out)
        return False

    def save(self, path=None):
        path = path or self.out
        if not path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(path)) or '.', exist_ok=True)
        self.fig.savefig(path, dpi=self.dpi, facecolor='white',
                         bbox_inches=None, pad_inches=0)
        plt.close(self.fig)
        print(f'[ok] {path}  {os.path.getsize(path)//1024} KB')

    # ----------------------------------------------------------- 几何工具
    def pt(self, size):
        """pt -> data units"""
        return size * self.upp

    # ============================================================ 参与者
    def actor(self, cx, top, label='', scale=1.0, fs=FS_ACTOR):
        """火柴人。cx/ top 为头顶圆心 x 与头顶 y；整体高约 96*scale。"""
        s = scale
        r = 13 * s
        head_cy = top + r
        self.ax.add_patch(plt.Circle((cx, head_cy), r, fill=False,
                                     ec='black', lw=LW_BOX))
        neck = head_cy + r
        hip = neck + 34 * s
        # 躯干
        self.ax.add_line(Line2D([cx, cx], [neck, hip], color='black', lw=LW_BOX))
        # 手臂（自颈部下 10）
        ay = neck + 10 * s
        self.ax.add_line(Line2D([cx - 19 * s, cx + 19 * s], [ay, ay],
                                color='black', lw=LW_BOX))
        # 腿
        fy = hip + 26 * s
        self.ax.add_line(Line2D([cx, cx - 16 * s], [hip, fy], color='black', lw=LW_BOX))
        self.ax.add_line(Line2D([cx, cx + 16 * s], [hip, fy], color='black', lw=LW_BOX))
        if label:
            self.ax.text(cx, fy + 16 * s, label, ha='center', va='top',
                         fontsize=fs, color='black')
        return {'cx': cx, 'top': top, 'bottom': fy, 'left': cx - 19 * s,
                'right': cx + 19 * s, 'mid': (cx, head_cy), 'arm_y': ay,
                'head_left': cx - r, 'head_right': cx + r, 'scale': s}

    # ============================================================ 用例椭圆
    def usecase(self, cx, cy, w, h, text, name=None, fs=FS_UC):
        e = Ellipse((cx, cy), w, h, fill=True, fc='white', ec='black', lw=LW_BOX)
        self.ax.add_patch(e)
        self.ax.text(cx, cy, text, ha='center', va='center', fontsize=fs,
                     color='black', linespacing=1.35)
        self._reg_box(name or text, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
        return {'cx': cx, 'cy': cy, 'rx': w / 2, 'ry': h / 2}

    def ellipse_edge(self, el, toward):
        """从椭圆中心指向 toward 的射线与椭圆的交点（用于裁剪连线）。"""
        cx, cy, rx, ry = el['cx'], el['cy'], el['rx'], el['ry']
        dx, dy = toward[0] - cx, toward[1] - cy
        if dx == 0 and dy == 0:
            return (cx, cy)
        t = 1.0 / math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
        return (cx + dx * t, cy + dy * t)

    # ============================================================ 系统边界
    def boundary(self, x0, y0, x1, y1, title=''):
        self.ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=True,
                                    fc='white', ec='black', lw=LW_BOX, zorder=0))
        if title:
            self.ax.text((x0 + x1) / 2, y0 + 5, title, ha='center', va='top',
                         fontsize=FS_UC, fontweight='bold', color='black')
        return {'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1}

    def rect_edge(self, box, toward):
        """从矩形中心指向 toward 的射线与矩形边框的交点。"""
        cx, cy = (box['x0'] + box['x1']) / 2, (box['y0'] + box['y1']) / 2
        dx, dy = toward[0] - cx, toward[1] - cy
        if dx == 0 and dy == 0:
            return (cx, cy)
        hw, hh = (box['x1'] - box['x0']) / 2, (box['y1'] - box['y0']) / 2
        tx = hw / abs(dx) if dx else float('inf')
        ty = hh / abs(dy) if dy else float('inf')
        t = min(tx, ty)
        return (cx + dx * t, cy + dy * t)

    # ============================================================ 类框
    def class_box(self, x, y, w, name, attrs, ops, stereo=None,
                  name_h=None, row_h=None, name_fs=FS_CLASS, mem_fs=FS_MEMBER,
                  reg_name=None, fit_check=True):
        """
        三段式类框。x, y 为左上角。
        返回 dict 含 x0/y0/x1/y1/cx/ 各格分界线 y，供走线使用。
        """
        row_h = row_h or self.pt(mem_fs) * 1.42
        pad = self.pt(mem_fs) * 0.55
        if name_h is None:                     # 类名格必须容得下粗体字高（约 1.8em）
            name_h = self.pt(name_fs) * 1.8
        sh = self.pt(FS_STEREO) * 1.5 if stereo else 0.0
        nh = name_h + sh
        ah = len(attrs) * row_h + pad
        oh = len(ops) * row_h + pad
        h = nh + ah + oh

        self.ax.add_patch(Rectangle((x, y), w, h, fill=True, fc='white',
                                    ec='black', lw=LW_BOX, zorder=2))
        # 类名格浅底
        self.ax.add_patch(Rectangle((x, y), w, nh, fill=True, fc=GRAY_HEAD,
                                    ec='black', lw=LW_BOX, zorder=3))
        y_at = y
        if stereo:
            self.ax.text(x + w / 2, y + sh * 0.55, stereo, ha='center', va='center',
                         fontsize=FS_STEREO, style='italic', color='#444', zorder=5)
        self.ax.text(x + w / 2, y + sh + (nh - sh) / 2, name, ha='center',
                     va='center', fontsize=name_fs, fontweight='bold',
                     color='black', zorder=5)
        # 分隔线 1
        y_sep1 = y + nh
        self.ax.add_line(Line2D([x, x + w], [y_sep1, y_sep1], color='black',
                                lw=1.0, zorder=4))
        # 分隔线 2
        y_sep2 = y_sep1 + ah
        self.ax.add_line(Line2D([x, x + w], [y_sep2, y_sep2], color='black',
                                lw=1.0, zorder=4))
        # 属性 / 操作：先量最大行宽，必要时整框等比缩小字号（避免溢出）
        maxw = 0.0
        for t in list(attrs) + list(ops):
            maxw = max(maxw, text_em(t) * mem_fs)
        avail_pt = (w - 2 * pad) / self.upp
        fs_use = mem_fs
        if maxw > avail_pt * 0.995:
            fs_use = max(6.1, mem_fs * avail_pt * 0.995 / maxw)
        for i, t in enumerate(attrs):
            yy = y_sep1 + pad * 0.5 + row_h * (i + 0.5)
            self.ax.text(x + pad, yy, t, ha='left', va='center',
                         fontsize=fs_use, color='black', zorder=5)
        for i, t in enumerate(ops):
            yy = y_sep2 + pad * 0.5 + row_h * (i + 0.5)
            self.ax.text(x + pad, yy, t, ha='left', va='center',
                         fontsize=fs_use, color='black', zorder=5)

        # 缩放后仍溢出才报警
        if fit_check and maxw * fs_use / mem_fs > avail_pt * 1.005:
            self.OVERFLOW.append((name, round(maxw * fs_use / mem_fs, 1),
                                  round(avail_pt, 1)))

        self._reg_box(reg_name or name, x, y, x + w, y + h)
        return {'x0': x, 'y0': y, 'x1': x + w, 'y1': y + h, 'h': h,
                'cx': x + w / 2, 'cy': y + h / 2,
                'sep1': y_sep1, 'sep2': y_sep2, 'nh': nh, 'fs': fs_use}

    # ============================================================ 连线
    def _poly(self, pts, dashed=False, lw=LW_LINE, mask=False, zorder=6):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ln, = self.ax.plot(xs, ys, color='black', lw=lw, zorder=zorder,
                           solid_capstyle='butt', dash_capstyle='butt')
        if dashed:
            ln.set_linestyle(DASH_DEP)
        if mask:   # 白色描边 -> 跨越其他线时形成断口
            ln.set_path_effects([pe.Stroke(linewidth=lw + 4.2, foreground='white'),
                                 pe.Normal()])
        self._reg_segs(pts)
        return ln

    def _reg_segs(self, pts):
        for i in range(len(pts) - 1):
            self.segs.append(((pts[i][0], pts[i][1]), (pts[i + 1][0], pts[i + 1][1])))

    # --- 箭头样式
    def arrow_head(self, tip, direction, style='open', size=None, zorder=7):
        """style: open(依赖/消息) hollow(泛化三角) solid(组合/导航实心)"""
        size = size or self.pt(8.0)
        dx, dy = direction
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n
        px, py = -uy, ux
        if style == 'open':
            L, Wd = size, size * 0.5
            base = (tip[0] - ux * L, tip[1] - uy * L)
            self.ax.add_line(Line2D([base[0] + px * Wd, tip[0], base[0] - px * Wd],
                                    [base[1] + py * Wd, tip[1], base[1] - py * Wd],
                                    color='black', lw=LW_LINE, zorder=zorder,
                                    solid_capstyle='round'))
        elif style in ('hollow', 'solid'):
            L, Wd = size * 1.35, size * 0.72
            base = (tip[0] - ux * L, tip[1] - uy * L)
            tri = [(tip[0], tip[1]),
                   (base[0] + px * Wd, base[1] + py * Wd),
                   (base[0] - px * Wd, base[1] - py * Wd)]
            self.ax.add_patch(Polygon(tri, closed=True, zorder=zorder,
                                      fc=('black' if style == 'solid' else 'white'),
                                      ec='black', lw=LW_LINE))

    def diamond(self, center, direction, filled=False, zorder=7,
                length=None, width=None):
        length = length or self.pt(11.0)
        width = width or self.pt(10.0)
        dx, dy = direction
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n
        px, py = -uy, ux
        c = center
        tip = (c[0] + ux * length / 2, c[1] + uy * length / 2)
        tail = (c[0] - ux * length / 2, c[1] - uy * length / 2)
        poly = [tip,
                (c[0] + px * width / 2, c[1] + py * width / 2),
                tail,
                (c[0] - px * width / 2, c[1] - py * width / 2)]
        self.ax.add_patch(Polygon(poly, closed=True, zorder=zorder,
                                  fc=('black' if filled else 'white'),
                                  ec='black', lw=LW_LINE))

    # --- 关系类型封装
    def dep(self, p1, p2, label='«use»', mid=True, mask=False, elbow=None,
            label_at=None, ha='center'):
        """依赖：虚线 + 开口箭头（p1 -> p2）"""
        pts = elbow or [p1, p2]
        self._poly(pts, dashed=True, lw=LW_DEP, mask=mask)
        d = (pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
        self.arrow_head(pts[-1], d, 'open')
        if label:
            if label_at:
                self._put_xy(label_at[0], label_at[1], label, rot=label_at[2],
                             ha=ha)
            else:
                self.label_mid(pts, label, italic=True)

    def _put_xy(self, x, y, text, rot=0, fs=None, italic=True, bg=False,
                ha='center', va='center'):
        kw = dict(ha=ha, va=va, fontsize=fs or FS_REL, color='black',
                  rotation=rot, zorder=9,
                  style='italic' if italic else 'normal')
        if bg:
            kw['bbox'] = dict(fc='white', ec='none', pad=0.8)
        self.ax.text(x, y, text, **kw)

    def assoc(self, p1, p2, name='', m1='', m2='', elbow=None, mask=False,
              readable=None, m_gap=9, nav=None, label_at=None,
              m1_at=None, m2_at=None, label_ha='center'):
        """关联：实线，两端可选多重性，中间可选关联名。"""
        pts = elbow or [p1, p2]
        self._poly(pts, dashed=False, lw=LW_LINE, mask=mask)
        if nav:
            d = (pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
            self.arrow_head(pts[-1], d, 'open')
        if m1:
            if m1_at:
                self._put_xy(m1_at[0], m1_at[1], m1, fs=FS_MULT, italic=False)
            else:
                self.label_near(pts, 0, m1, gap=m_gap, readable=readable)
        if m2:
            if m2_at:
                self._put_xy(m2_at[0], m2_at[1], m2, fs=FS_MULT, italic=False)
            else:
                self.label_near(pts, -1, m2, gap=m_gap, readable=readable)
        if name:
            if label_at:
                self._put_xy(label_at[0], label_at[1], name, rot=label_at[2],
                             ha=label_ha)
            else:
                self.label_mid(pts, name, italic=True)

    def aggregate(self, whole_pt, part_pt, name='', m_whole='', m_part='',
                  filled=False, elbow=None, mask=False, readable=None,
                  label_at=None, m1_at=None, m2_at=None, label_ha='center'):
        """聚合/组合：菱形在整体端。whole_pt 为整体端边界点。"""
        pts = elbow or [whole_pt, part_pt]
        self._poly(pts, dashed=False, lw=LW_LINE, mask=mask)
        d = (pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
        off = self.pt(5.5)
        n = math.hypot(*d) or 1
        c = (pts[0][0] + d[0] / n * off, pts[0][1] + d[1] / n * off)
        self.diamond(c, d, filled=filled)
        if m_whole:
            if m1_at:
                self._put_xy(m1_at[0], m1_at[1], m_whole, fs=FS_MULT, italic=False)
            else:
                self.label_near(pts, 0, m_whole, gap=self.pt(11), readable=readable)
        if m_part:
            if m2_at:
                self._put_xy(m2_at[0], m2_at[1], m_part, fs=FS_MULT, italic=False)
            else:
                self.label_near(pts, -1, m_part, gap=9, readable=readable)
        if name:
            if label_at:
                self._put_xy(label_at[0], label_at[1], name, rot=label_at[2],
                             ha=label_ha)
            else:
                self.label_mid(pts, name, italic=True)

    def generalize(self, child_pt, parent_pt, elbow=None, head_size=None):
        """泛化：实线 + 空心三角（指向父）"""
        pts = elbow or [child_pt, parent_pt]
        self._poly(pts, dashed=False, lw=LW_LINE)
        d = (pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
        self.arrow_head(pts[-1], d, 'hollow', size=head_size)

    # --- 标注
    def label_mid(self, pts, text, italic=False, dy=0.0, dx=0.0, bg=False,
                  perp=None):
        """在折线最长一段的中点标注文字，并沿法向偏移，避免压线/压框。"""
        best, blen = None, -1
        for i in range(len(pts) - 1):
            L = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
            if L > blen:
                blen, best = L, i
        a, b = pts[best], pts[best + 1]
        mx, my = (a[0] + b[0]) / 2 + dx, (a[1] + b[1]) / 2 + dy
        vertical = abs(b[0] - a[0]) < abs(b[1] - a[1])
        rot = 90 if vertical else 0
        if perp is None:
            perp = self.pt(6.2)
        n = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
        px, py = -(b[1] - a[1]) / n, (b[0] - a[0]) / n
        mx, my = mx + px * perp, my + py * perp
        kw = dict(ha='center', va='center', fontsize=FS_REL, color='black',
                  rotation=rot, zorder=9, style='italic' if italic else 'normal')
        if bg:
            kw['bbox'] = dict(fc='white', ec='none', pad=0.8)
        self.ax.text(mx, my, text, **kw)

    def label_near(self, pts, end, text, gap=9, readable=None, bg=False):
        """在折线某一端（end=0 起点 / -1 终点）沿线段方向向内偏移处标注多重性。"""
        if end == 0:
            a, b = pts[0], pts[1]
        else:
            a, b = pts[-1], pts[-2]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        ux, uy = dx / n, dy / n
        off = self.pt(13)                 # 距端点沿线的距离
        px, py = -uy, ux                  # 法向
        side = (readable or 1)            # +1 / -1 决定标注在线的哪一侧（交错避让）
        cx = a[0] + ux * off + px * gap * side
        cy = a[1] + uy * off + py * gap * side
        kw = dict(ha='center', va='center', fontsize=FS_MULT, color='black',
                  zorder=9)
        if bg:
            kw['bbox'] = dict(fc='white', ec='none', pad=0.6)
        self.ax.text(cx, cy, text, **kw)

    # ============================================================ 自检
    OVERFLOW = []

    def _reg_box(self, name, x0, y0, x1, y1):
        self.boxes.append((name, x0, y0, x1, y1))

    @staticmethod
    def _seg_rect_hit(p, q, r, shrink=3.5):
        """线段是否穿越矩形内部（端点可贴边，故矩形内缩 shrink）。"""
        x0, y0, x1, y1 = r[1] + shrink, r[2] + shrink, r[3] - shrink, r[4] - shrink
        if x1 <= x0 or y1 <= y0:
            return False
        # Liang-Barsky
        dx, dy = q[0] - p[0], q[1] - p[1]
        t0, t1 = 0.0, 1.0
        for pp, qq in ((-dx, p[0] - x0), (dx, x1 - p[0]),
                       (-dy, p[1] - y0), (dy, y1 - p[1])):
            if pp == 0:
                if qq < 0:
                    return False
            else:
                t = qq / pp
                if pp < 0:
                    t0 = max(t0, t)
                else:
                    t1 = min(t1, t)
                if t0 > t1:
                    return False
        return (t0, t1) != (0.0, 0.0) and t1 > 0.02 and t0 < 0.98

    @staticmethod
    def _cross(a1, a2, b1, b2):
        def ori(p, q, r):
            v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
            return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)
        o1, o2 = ori(a1, a2, b1), ori(a1, a2, b2)
        o3, o4 = ori(b1, b2, a1), ori(b1, b2, a2)
        return o1 != o2 and o3 != o4

    def report(self, verbose=True):
        """几何自检：连线穿框、线段交叉、文字溢出。"""
        bad, cross = [], []
        for i, (p, q) in enumerate(self.segs):
            for bx in self.boxes:
                # 连线端点落在本图元内 = 挂接，不算穿越
                if (bx[1] < p[0] < bx[3] and bx[2] < p[1] < bx[4]) or                    (bx[1] < q[0] < bx[3] and bx[2] < q[1] < bx[4]):
                    continue
                if self._seg_rect_hit(p, q, bx):
                    bad.append((bx[0], (round(p[0]), round(p[1])), (round(q[0]), round(q[1]))))
        for i in range(len(self.segs)):
            for j in range(i + 1, len(self.segs)):
                a1, a2 = self.segs[i]
                b1, b2 = self.segs[j]
                # 共享端点的相邻段不算交叉
                if min(abs(a1[0] - b1[0]) + abs(a1[1] - b1[1]),
                       abs(a1[0] - b2[0]) + abs(a1[1] - b2[1]),
                       abs(a2[0] - b1[0]) + abs(a2[1] - b1[1]),
                       abs(a2[0] - b2[0]) + abs(a2[1] - b2[1])) < 1.5:
                    continue
                if self._cross(a1, a2, b1, b2):
                    cross.append((a1, a2, b1, b2))
        if verbose:
            print(f'[check] 线段 {len(self.segs)} 条，图元 {len(self.boxes)} 个')
            print(f'[check] 穿框 {len(bad)} 处', *bad[:8], sep='\n  ' if bad else ' ')
            print(f'[check] 线线交叉 {len(cross)} 处',
                  *[(tuple(map(round, a1)), tuple(map(round, a2))) for a1, a2, _, _ in cross[:10]],
                  sep='\n  ' if cross else ' ')
            if self.OVERFLOW:
                print(f'[check] 文字溢出 {len(self.OVERFLOW)} 处')
                for n, need, avail in self.OVERFLOW:
                    print(f'   - {n}: 需要 {need:.1f}pt，可用 {avail:.1f}pt')
            else:
                print('[check] 文字无溢出')
        return bad, cross


# ---------------------------------------------------------------- 便捷函数
def fit_fs(cv, text, max_units, fs_max, fs_min=6.0):
    """返回使 text 塞进 max_units 宽度、且不超过 fs_max 的字号（不小于 fs_min）。"""
    em = text_em(text)
    avail_pt = max_units / cv.upp
    return max(fs_min, min(fs_max, avail_pt / em if em else fs_max))
