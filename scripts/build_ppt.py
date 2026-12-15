# -*- coding: utf-8 -*-
"""生成课程设计汇报 PPT（16:9，python-pptx，离线可重建）。

用法：
    python scripts/build_ppt.py
建议使用带 python-pptx 的 Python（scripts/requirements-dev.txt 已声明）。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "figures"

NAVY = RGBColor(0x0B, 0x24, 0x47)
NAVY2 = RGBColor(0x12, 0x3C, 0x68)
TEAL = RGBColor(0x0D, 0x94, 0x88)
TEAL_LIGHT = RGBColor(0xE3, 0xF7, 0xF3)
BG = RGBColor(0xF3, 0xF8, 0xFC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x12, 0x23, 0x3D)
GRAY = RGBColor(0x62, 0x74, 0x8B)
LINE = RGBColor(0xE3, 0xEB, 0xF3)
AMBER = RGBColor(0xD9, 0x8A, 0x00)
GREEN = RGBColor(0x0F, 0x9F, 0x6E)
FONT = "Microsoft YaHei"


def text_box(slide, text, left, top, width, height, size=18, color=INK,
             bold=False, align=PP_ALIGN.LEFT, font=FONT, anchor=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return box


def rect(slide, left, top, width, height, fill, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(left), Inches(top), Inches(width), Inches(height))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    s.shadow.inherit = False
    return s


def add_page_frame(slide, title, subtitle=None, num=None, section="CampusRelay"):
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = WHITE
    # 顶部细装饰线
    rect(slide, 0, 0, 13.333, 0.09, TEAL, shape=MSO_SHAPE.RECTANGLE)
    text_box(slide, section, 0.55, 0.24, 5.6, 0.3, 10, TEAL, True)
    text_box(slide, title, 0.55, 0.50, 11.8, 0.55, 26, NAVY, True)
    if subtitle:
        text_box(slide, subtitle, 0.57, 1.02, 12.1, 0.36, 11.5, GRAY)
    # 页脚
    rect(slide, 0.55, 7.18, 12.2, 0.012, LINE, shape=MSO_SHAPE.RECTANGLE)
    text_box(slide, "校顺达 CampusRelay · 软件工程课程设计", 0.55, 7.23, 7.4, 0.18, 8.5, GRAY)
    if num is not None:
        text_box(slide, f"{num:02d} / 15", 11.55, 7.23, 1.2, 0.18, 8.5, GRAY, align=PP_ALIGN.RIGHT)


def add_image_fit(slide, path, left, top, width, height, caption=None):
    with Image.open(path) as im:
        iw, ih = im.size
    scale = min(width / iw, height / ih)
    w = iw * scale
    h = ih * scale
    x = left + (width - w) / 2
    y = top + (height - h) / 2
    slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
    if caption:
        text_box(slide, caption, left, top + height + 0.05, width, 0.22, 8.5, GRAY, align=PP_ALIGN.CENTER)


def bullet_box(slide, items, left, top, width, height, size=13, color=INK):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(6)
        p.line_spacing = 1.25
        run = p.add_run()
        run.text = "· " + item
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.color.rgb = color
    return box


def add_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def build(out_path: Path) -> None:
    team = json.loads((ROOT / "design" / "team_config.json").read_text(encoding="utf-8"))
    group = team.get("group_no", "XX")
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # 1 封面
    slide = prs.slides.add_slide(blank)
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = NAVY
    rect(slide, 0, 0, 0.18, 7.5, TEAL, shape=MSO_SHAPE.RECTANGLE)
    text_box(slide, "校顺达 CampusRelay", 0.8, 0.75, 6.2, 0.4, 18, TEAL, True)
    text_box(slide, "校园顺路跑腿与快递代取\n众包调度平台", 0.8, 1.55, 8.6, 1.8, 38, WHITE, True)
    text_box(slide, "《软件工程》课程设计汇报", 0.85, 3.55, 8.5, 0.45, 20, RGBColor(0xBF, 0xE4, 0xDF))
    text_box(slide, f"第 {group} 组 · 2026 年 12 月", 0.85, 4.25, 8.0, 0.35, 14, RGBColor(0xC9, 0xD9, 0xE8))
    # 右下装饰
    for i, color in enumerate([TEAL, RGBColor(0x52, 0xC4, 0xB6), RGBColor(0x9B, 0xE2, 0xD8)]):
        rect(slide, 9.8 + i * 0.75, 5.35 - i * 0.18, 0.5, 0.5, color, shape=MSO_SHAPE.OVAL)
    text_box(slide, "透明计价 · 可解释顺路匹配 · 水印取件码 · 三账原子仲裁", 0.85, 6.55, 11.6, 0.3, 12, RGBColor(0x9F, 0xD3, 0xCC))
    add_notes(slide, "开场：各位老师、同学好，我是第XX组组长，本次汇报校顺达 CampusRelay——校园顺路跑腿与快递代取众包调度平台。项目目标是打通发单计价、顺路抢单、履约脱敏、异常仲裁和运营看板五个环节，并交付可运行源码、18 张建模图、10 张界面截图和完整课程设计文档。")

    # 2 汇报结构
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "汇报结构", "从需求到代码、测试与演示的完整软件工程链路", 2)
    items = [
        ("01", "背景与需求", "校园代取痛点、三类角色、五大模块"),
        ("02", "总体设计", "三层架构、数据模型、DFD 与接口"),
        ("03", "详细设计", "M1～M5 用例/类/顺序/活动/状态机"),
        ("04", "实现与测试", "关键事务、脱敏、看板；TC-01～TC-12"),
        ("05", "系统演示", "双模式、热门路线、水印取件码与仲裁"),
        ("06", "总结展望", "工程体会、AI 边界与可演进方向"),
    ]
    for i, (no, title, sub) in enumerate(items):
        col = i % 3
        row = i // 3
        x = 0.65 + col * 4.2
        y = 1.65 + row * 2.35
        rect(slide, x, y, 3.85, 1.85, BG, LINE)
        text_box(slide, no, x + 0.25, y + 0.25, 0.6, 0.35, 15, TEAL, True)
        text_box(slide, title, x + 0.95, y + 0.20, 2.75, 0.4, 16, NAVY, True)
        text_box(slide, sub, x + 0.25, y + 0.85, 3.35, 0.6, 11, GRAY)
    add_notes(slide, "汇报分为六部分，约 8 分钟：先说明需求和设计，再讲实现与测试，最后演示系统并总结。")

    # 3 背景与痛点
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "项目背景：校园代取的真实痛点", "从“信息撮合”升级为“可计价、可履约、可审计”的闭环", 3)
    pains = [
        ("排队耗时", "驿站取件高峰排队，单件代取沟通成本高"),
        ("信息杂乱", "社交群找代取信息分散，价格与时窗口径不一"),
        ("计价扯皮", "口头定价、临时加价，历史订单无法追溯"),
        ("取件码泄露", "明文取件码在群聊中扩散，隐私与丢件风险高"),
        ("纠纷无据", "丢件/破损难举证，骑手与发单人缺乏仲裁机制"),
        ("运力浪费", "顺路同学未被有效匹配，热门路线供需错配"),
    ]
    for i, (title, desc) in enumerate(pains):
        x = 0.6 + (i % 3) * 4.15
        y = 1.55 + (i // 3) * 1.75
        rect(slide, x, y, 3.85, 1.35, BG, LINE)
        rect(slide, x, y, 0.09, 1.35, TEAL, shape=MSO_SHAPE.RECTANGLE)
        text_box(slide, title, x + 0.28, y + 0.20, 3.3, 0.3, 14, NAVY, True)
        text_box(slide, desc, x + 0.28, y + 0.62, 3.25, 0.5, 10.5, GRAY)
    text_box(slide, "目标：发单 → 顺路匹配 → 履约核验 → 异常仲裁 → 运营看板 的全链路数字化", 0.65, 6.55, 12.0, 0.3, 12, TEAL, True)
    add_notes(slide, "校园代取的痛点不是简单的信息发布，而是计价透明、履约安全、异常可仲裁。校顺达用五个模块覆盖这条闭环。")

    # 4 需求与角色
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "需求分析与五模块规格", "3 类角色 · 10 项功能需求 · 5 个功能模块", 4)
    roles = [
        ("发单用户", "下单 / 托管 / 核验 / 评价 / 纠纷", TEAL_LIGHT),
        ("认证骑手", "申请审核 / 抢单 / 取件 / 送达 / 延时", RGBColor(0xFF, 0xF5, 0xE3)),
        ("平台管理员", "审核 / 规则 / 仲裁 / 看板 / 全量流水", RGBColor(0xEC, 0xEF, 0xFF)),
    ]
    for i, (name, desc, fill) in enumerate(roles):
        x = 0.65 + i * 4.15
        rect(slide, x, 1.45, 3.85, 1.35, fill)
        text_box(slide, name, x + 0.25, 1.62, 3.4, 0.35, 16, NAVY, True)
        text_box(slide, desc, x + 0.25, 2.08, 3.35, 0.4, 10.5, GRAY)
    modules = [
        ("M1", "实名认证与双向信用分", "双轨认证 · 骑手审核 · 四档信用"),
        ("M2", "需求发布与智能计价", "五项计价 · 快照冻结 · 托管扣款"),
        ("M3", "顺路大厅与履约状态机", "可解释评分 · 乐观锁抢单 · 水印取件码"),
        ("M4", "超时监控与纠纷仲裁", "独立预警 · 单次延时 · 三账原子裁决"),
        ("M5", "校园热力与收益看板", "路线矩阵 · 24h 趋势 · 保障金流水"),
    ]
    for i, (code, title, desc) in enumerate(modules):
        x = 0.65 + (i % 3) * 4.15
        y = 3.15 + (i // 3) * 1.55
        rect(slide, x, y, 3.85, 1.22, WHITE, LINE)
        text_box(slide, code, x + 0.18, y + 0.18, 0.55, 0.3, 12, TEAL, True)
        text_box(slide, title, x + 0.72, y + 0.12, 2.95, 0.3, 12, NAVY, True)
        text_box(slide, desc, x + 0.20, y + 0.62, 3.45, 0.4, 9.5, GRAY)
    text_box(slide, "FR-01～FR-10 与 TC-01～TC-12 通过 RTM 双向追踪", 0.65, 6.45, 12.0, 0.3, 11.5, TEAL, True)
    add_notes(slide, "需求按角色和模块拆解为 FR-01～FR-10，并用 RTM 追踪到 API 与测试用例；设计文档在编码前冻结。")

    # 5 总体架构
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "总体设计：三层架构与零依赖部署", "原生 Web SPA + Python 标准库 REST + SQLite 10 表", 5)
    add_image_fit(slide, FIG / "overview" / "fig4_1_architecture.png", 0.55, 1.38, 8.1, 5.55, "图 4-1 系统三层架构图")
    bullet_box(slide, [
        "表现层：HTML5/CSS3/ES6 SPA，原生 SVG 看板，零构建门槛",
        "业务层：ThreadingHTTPServer、认证与 RBAC、M1～M5 服务、事务/乐观锁",
        "持久层：SQLite 10 表，WAL、外键、busy_timeout、BEGIN IMMEDIATE",
        "运行时零外部依赖：只需 Python 3.12+",
    ], 8.95, 1.75, 3.85, 4.7, 12)
    add_notes(slide, "架构强调可运行、可演示、零外部依赖：前端是原生 SPA，后端只用 Python 标准库，数据落在 SQLite；所有接口通过 X-Session-Token 鉴权。")

    # 6 业务流程
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "系统总体业务流程", "从发单托管到核验评价，异常分支可回放", 6)
    add_image_fit(slide, FIG / "overview" / "fig4_2_system_flowchart.png", 0.55, 1.34, 8.8, 5.55, "图 4-2 系统总体业务流程图")
    bullet_box(slide, [
        "发单：五项计价 → pricing_snapshot 冻结 → 托管扣款 → PENDING",
        "抢单：可解释评分排序 → BEGIN IMMEDIATE + version 条件更新",
        "履约：取件 → 送达 → 4 位核验码 → 原子分账与评价",
        "异常：取消 / 超时预警 / 单次延时 / 纠纷三裁决",
    ], 9.55, 1.80, 3.25, 4.8, 11.5)
    add_notes(slide, "流程图展示了主链路和异常分支：正常订单在核验后结算；超时只做独立预警，不覆盖原状态；纠纷在核验前冻结并走三账联动仲裁。")

    # 7 数据模型
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "数据模型：10 张表与全局 E-R", "用户、订单、资金、信用、纠纷五条主线", 7)
    add_image_fit(slide, FIG / "overview" / "fig4_3_er_diagram.png", 0.55, 1.32, 8.6, 5.65, "图 4-3 数据库全局 E-R 图")
    bullet_box(slide, [
        "users 为中心：发单人、骑手、管理员统一账户",
        "orders 与 users 双向关联：creator_id / runner_id",
        "资金三域：user / runner / escrow / platform / insurance",
        "disputes 与 reviews 对 order_id 唯一，防重复",
        "credit_logs 记录每次信用变动审计",
    ], 9.35, 1.75, 3.5, 5.0, 10.8)
    add_notes(slide, "10 张表按账户、点位、计价、订单、日志、资金、纠纷、评价、信用拆分；关键唯一约束保证评价、纠纷和结算幂等。")

    # 8 M1 M2 设计
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "M1 / M2：认证信用与透明计价", "双轨认证 + 四档信用；五项计价 + 快照冻结", 8)
    add_image_fit(slide, FIG / "modules" / "fig5_1_m1_class.png", 0.55, 1.38, 4.9, 5.4, "图 5-1 M1 领域类图")
    add_image_fit(slide, FIG / "modules" / "fig5_4_m2_class_pricing.png", 5.65, 1.38, 4.55, 5.4, "图 5-2 M2 计价类图")
    bullet_box(slide, [
        "信用四档：90+ / 80-89 / 60-79 / <60",
        "优质骑手：在途 3 单、平台抽成 2%",
        "其余档位：抽成 5%，低信用禁接单",
        "计价公式：起步 + 跨区 + 规格 + 高峰 + 赏金",
        "下单冻结 pricing_snapshot，历史订单不受改价影响",
    ], 10.35, 1.75, 2.55, 5.1, 9.5)
    add_notes(slide, "M1 的四档信用直接影响在途上限和抽成；M2 的核心不是算价，而是下单时冻结快照，保证管理员后续改价不会漂移历史订单。")

    # 9 M3 抢单
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "M3：可解释顺路匹配与乐观锁抢单", "评分 = 驿站 40 + 楼栋 30 + 片区 20 + 时窗 10", 9)
    add_image_fit(slide, FIG / "modules" / "fig5_6_m3_seq_grab.png", 0.55, 1.38, 4.95, 5.45, "图 5-3 并发抢单顺序图")
    add_image_fit(slide, FIG / "modules" / "fig5_5_m3_state_order.png", 5.75, 1.38, 4.4, 5.45, "图 5-4 9 状态订单状态机")
    bullet_box(slide, [
        "大厅只暴露 PENDING + 脱敏取件码",
        "BEGIN IMMEDIATE + 条件 UPDATE",
        "WHERE status='PENDING' AND version=?",
        "20 线程压测：1 成功 + 19×409",
    ], 10.4, 2.0, 2.5, 3.9, 10.5)
    add_notes(slide, "抢单顺序图展示写事务、条件更新和 409 冲突分支；状态机强调超时只是独立标记，不覆盖 ACCEPTED / PICKED_UP / DELIVERED。")

    # 10 履约与脱敏
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "M3：三方泳道履约与取件码安全", "明文只在履约阶段对相关方可见，终态不可逆销毁", 10)
    add_image_fit(slide, FIG / "modules" / "fig5_7_m3_activity_swimlane.png", 0.55, 1.38, 5.6, 5.45, "图 5-5 三方泳道履约活动图")
    add_image_fit(slide, FIG / "screenshots" / "shot_05_m3_watermark_pickup.png", 6.45, 1.58, 6.1, 4.1, "图 5-6 带学号姓名水印的取件码")
    bullet_box(slide, [
        "PENDING：只返回 masked 摘要",
        "履约中：发单人 / 中标骑手 / 管理员可见明文",
        "前端叠加“学号 + 姓名”平铺水印，防复制截图",
        "COMPLETED / CANCELLED / RESOLVED_*：pickup_code=''",
    ], 6.55, 5.78, 5.9, 1.2, 9.5)
    add_notes(slide, "取件码分三阶段：抢单前隐藏，履约相关方可见并叠加动态水印，终态同事务清空。这是隐私与丢件溯源的关键设计。")

    # 11 M4
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "M4：独立超时预警与三账联动仲裁", "预警告警不篡改状态；纠纷裁决资金、保障金、信用同事务", 11)
    add_image_fit(slide, FIG / "modules" / "fig5_9_m4_seq_arbitration.png", 0.55, 1.38, 5.4, 5.45, "图 5-7 管理员仲裁顺序图")
    add_image_fit(slide, FIG / "modules" / "fig5_8_m4_activity_dispute.png", 6.2, 1.38, 4.8, 5.45, "图 5-8 超时/延时/纠纷活动图")
    bullet_box(slide, [
        "is_timeout = now > deadline_at 且状态在途",
        "单次延时 +20min，第二次 409",
        "FULL_REFUND / PARTIAL_PAYOUT / REJECT_CLAIM",
        "终态清空取件码，重复仲裁 409",
    ], 11.2, 2.0, 1.85, 4.0, 9.2)
    add_notes(slide, "超时是独立预警，保留原履约状态；仲裁在一个事务里完成退款、保障金追加、平台/骑手分账和信用变动，避免三账不一致。")

    # 12 M5 看板
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "M5：校园热力与收益数据看板", "KPI + 24h 趋势 + 路线矩阵 + 骑手榜 + 资金流水", 12)
    add_image_fit(slide, FIG / "screenshots" / "shot_09_m5_heatmap_dashboard.png", 0.55, 1.35, 7.7, 5.55, "图 7-9 管理员的校园热力与运营看板（整页）")
    bullet_box(slide, [
        "准时率 85.7%（7 单完成 / 6 单准时）",
        "保障金池 ¥20.58；平台抽成 ¥1.09",
        "4 座驿站 × 6 个楼栋/教学点热力矩阵",
        "管理员看全量流水；普通用户看本人流水",
    ], 8.55, 1.8, 4.15, 4.6, 11.2)
    add_notes(slide, "看板是运营闭环的观察窗口：KPI、24 小时趋势、热门路线、骑手收益与信用榜、资金流水一屏聚合；不同角色看到的数据范围不同。")

    # 13 演示截图
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "系统界面演示：从发单到仲裁", "10 张固定剧本截图，覆盖双角色主流程", 13)
    shots = [
        ("screenshots/shot_01_home_auth_switch.png", "首页与演示身份切换", 0.55, 1.38),
        ("screenshots/shot_03_m2_create_quote.png", "发单与实时计价", 3.55, 1.38),
        ("screenshots/shot_04_m3_lobby_match.png", "顺路大厅 100/60/30/10", 6.55, 1.38),
        ("screenshots/shot_08_m4_dispute_arbitrate.png", "管理员三账裁决", 9.55, 1.38),
    ]
    for rel, cap, x, y in shots:
        add_image_fit(slide, FIG / rel, x, y, 2.95, 2.25, None)
        text_box(slide, cap, x, y + 2.32, 2.95, 0.28, 8.5, GRAY, align=PP_ALIGN.CENTER)
    shots2 = [
        ("screenshots/shot_02_m1_runner_audit.png", "骑手资质审核", 0.55, 4.18),
        ("screenshots/shot_05_m3_watermark_pickup.png", "取件码水印", 3.55, 4.18),
        ("screenshots/shot_06_m3_verify_review.png", "核验结算", 6.55, 4.18),
        ("screenshots/shot_07_m4_timeout_delay.png", "超时预警与延时", 9.55, 4.18),
    ]
    for rel, cap, x, y in shots2:
        add_image_fit(slide, FIG / rel, x, y, 2.95, 2.25, None)
        text_box(slide, cap, x, y + 2.32, 2.95, 0.28, 8.5, GRAY, align=PP_ALIGN.CENTER)
    add_notes(slide, "这页拼贴展示 8 张关键截图：双模式入口、M1 审核、M2 计价、M3 大厅/水印/结算、M4 超时与仲裁。第 7 章有逐张操作说明。")

    # 14 测试结果
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "测试与质量：55 个用例全部通过", "TC-01～TC-12 + 20 线程并发压测 + 契约回归", 14)
    add_image_fit(slide, FIG / "screenshots" / "shot_10_qa_concurrency_test.png", 0.55, 1.35, 7.85, 5.5, "图 6-1 自动化测试与并发压测面板")
    stats = [
        ("55 / 55", "unittest 用例通过", GREEN),
        ("12 / 12", "TC 编号全覆盖", TEAL),
        ("1 / 19", "并发：成功 / 409 冲突", AMBER),
        ("0 / 0 / 0", "失败 / 错误 / 跳过", GREEN),
    ]
    for i, (value, label, color) in enumerate(stats):
        x = 8.75 + (i % 2) * 2.05
        y = 1.55 + (i // 2) * 1.35
        rect(slide, x, y, 1.95, 1.15, BG, LINE)
        text_box(slide, value, x + 0.12, y + 0.12, 1.7, 0.42, 20, color, True)
        text_box(slide, label, x + 0.12, y + 0.64, 1.7, 0.32, 8.2, GRAY)
    bullet_box(slide, [
        "运行：python -m unittest discover -s app/tests -p \"test_*.py\" -v",
        "实际耗时约 51.2s，零外部依赖",
        "并发测试：Barrier 同步 20 线程，version 仅 +1、grab 日志 1 条",
        "契约回归覆盖 null/类型错误、401/403、201、敏感字段",
    ], 8.75, 4.35, 4.15, 2.2, 9.6)
    add_notes(slide, "测试以真实 HTTP 层 + 临时 SQLite 执行，50 多秒全绿；20 线程并发抢同一单严格 1 成功 19 冲突，验证了乐观锁和事务边界。")

    # 15 总结
    slide = prs.slides.add_slide(blank)
    add_page_frame(slide, "总结与展望", "设计冻结先行，分块实现与验证，形成可复现课程设计资产", 15)
    left = [
        "先冻结规则/表/API/测试清单，再编码与建模",
        "资金、信用、订单状态全部放入显式事务",
        "脱敏与销毁属于同事务状态迁移，不是前端隐藏",
        "自动化测试把演示数据与业务规则固定下来",
    ]
    right = [
        "接入学校统一身份认证与真实地图轨迹",
        "推送通知、实时消息与移动端适配",
        "数据库扩展/读写分离与灰度发布",
        "扩大测试覆盖与故障注入，走向生产级",
    ]
    rect(slide, 0.65, 1.45, 5.9, 4.65, TEAL_LIGHT)
    text_box(slide, "工程体会", 0.9, 1.65, 5.3, 0.4, 16, NAVY, True)
    bullet_box(slide, left, 0.9, 2.2, 5.3, 3.6, 11.5)
    rect(slide, 6.85, 1.45, 5.9, 4.65, BG)
    text_box(slide, "后续演进", 7.1, 1.65, 5.3, 0.4, 16, NAVY, True)
    bullet_box(slide, right, 7.1, 2.2, 5.3, 3.6, 11.5)
    text_box(slide, "谢谢聆听 · 欢迎批评指正", 0.65, 6.4, 12.0, 0.45, 18, TEAL, True, align=PP_ALIGN.CENTER)
    add_notes(slide, "最后一页总结：设计冻结、显式事务、同事务脱敏和自动化测试是本项目最重要的工程实践；未来可以接入真实身份、地图和消息能力。谢谢大家。")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    print(f"[ok] {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    team = json.loads((ROOT / "design" / "team_config.json").read_text(encoding="utf-8"))
    group = team.get("group_no", "XX")
    out = Path(args.out) if args.out else ROOT / "deliverables" / f"第{group}组-课程设计报告.pptx"
    build(out)


if __name__ == "__main__":
    main()
