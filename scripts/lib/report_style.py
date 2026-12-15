# -*- coding: utf-8 -*-
"""
《软件工程》实验报告 —— 排版规范复刻模块  (spec rev.1)
对照文档：24021017-李子奕-实验一.docx（136 段 / 5 表 / 9 图）

所有数值均来自该 docx 的 XML 实测（docDefaults / sectPr / rPr / pPr / tcPr）。
行内标 [统一版] 的是相对源文档的有意修正，见 C_format_spec.md 第 7 节。

依赖：python-docx >= 1.1 （本机 1.2.0）
"""

from docx import Document
from docx.shared import Pt, Cm, Twips, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

# ============================ 页面（§1） ============================
PAGE_W_CM = 21.00          # <w:pgSz w:w="11906" w:h="16838"/>
PAGE_H_CM = 29.70
MARGIN_TB_CM = 2.54        # w:top / w:bottom = 1440 twips
MARGIN_LR_CM = 2.80        # w:left / w:right = 1587 twips（Cm(2.8) 四舍五入到 1587）
HEADER_FOOTER_CM = 1.27    # w:header / w:footer = 720 twips
TEXT_W_CM = PAGE_W_CM - 2 * MARGIN_LR_CM      # 版心宽 15.40cm
TEXT_H_CM = PAGE_H_CM - 2 * MARGIN_TB_CM      # 版心高 24.62cm

# ============================ 字体（§2） ============================
FONT_CN_SONG = 'SimSun'          # 宋体（写 w:eastAsia="SimSun"）
FONT_CN_HEI = 'SimHei'           # 黑体（写 w:eastAsia="SimHei"）
FONT_EN = 'Times New Roman'      # w:ascii / w:hAnsi / w:cs

SZ_TITLE = 22.0        # 二号
SZ_SUBTITLE = 18.0     # 小二
SZ_META = 14.0         # 四号
SZ_H1 = 15.0           # 小三
SZ_H2 = 13.0
SZ_H3 = 11.5
SZ_BODY = 12.0         # 小四
SZ_CAPTION = 10.5      # 五号
SZ_TH = 10.5           # 表头 五号
SZ_TD = 9.5            # 表体 9.5pt

# 段前 / 段后（pt）与行距（倍数）—— 全部取自 w:spacing 的 twips/20、w:line/240
SP_TITLE_BEFORE = 60.0     # 1200 twips
SP_SUB_BEFORE = 18.0       # 360
SP_SUB_AFTER = 160.0       # 3200
SP_META_BEFORE = 8.0       # 源：姓名 10 / 学号 8   [统一版] 两行统一 8
SP_META_AFTER = 8.0        # 源：姓名 12 / 学号 8   [统一版] 两行统一 8
SP_H1_BEFORE, SP_H1_AFTER = 14.0, 6.0      # 280 / 120
SP_H2_BEFORE, SP_H2_AFTER = 10.0, 4.0      # 200 / 80
SP_H3_BEFORE, SP_H3_AFTER = 6.0, 2.0       # 120 / 40
SP_BODY_BEFORE, SP_BODY_AFTER = 0.0, 4.0   # 0 / 80
SP_FIG_BEFORE, SP_FIG_AFTER = 6.0, 2.0     # 120 / 40
SP_CAP_BEFORE, SP_CAP_AFTER = 4.0, 8.0     # 80 / 160
LS_H = 1.30                # 312 / 240
LS_H3 = 1.25               # 300 / 240
LS_DEFAULT = 1.15          # 276 / 240（段落未设 line 时继承）

FIRST_LINE_PT = 24.0       # 480 twips = 2 字符 @12pt
FIG_WIDTH_CM = 15.24       # Inches(6)；源文档 7 张用 15.24，另有 14.73 / 14.22 [统一版] 一律 15.24

# 表格线宽：w:sz 单位为 1/8 pt
RULE_THICK = 12    # 1.5pt 三线表上下框线
RULE_MID = 8       # 1.0pt 表头下框线
RULE_THIN = 4      # 0.5pt 表体行间细线
GRAY_ROW = 'E0E0E0'
GRAY_LAST = 'CCCCCC'

# ============================ 内部工具 ============================

def _set_run(run, eastasia, size_pt, bold=False, en=FONT_EN):
    """单个 run 的字体三元组：中文槽 w:eastAsia，西文槽 ascii/hAnsi，复杂文种 cs。"""
    run.font.name = en                      # 同时写 w:rFonts/@ascii 与 @hAnsi
    rf = run._element.get_or_add_rPr().get_or_add_rFonts()
    rf.set(qn('w:eastAsia'), eastasia)      # 中文字形只认这一槽
    rf.set(qn('w:cs'), en)
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = False
    run.font.color.rgb = RGBColor(0, 0, 0)
    return run


def _run(paragraph, text, eastasia, size_pt, bold=False):
    return _set_run(paragraph.add_run(text), eastasia, size_pt, bold)


def _para(doc, before=None, after=None, line=None, first_line=None,
          align=None, keep_next=False):
    """新建段落并落 pPr；None 表示“不写该属性”，让其继承样式默认值。"""
    p = doc.add_paragraph()
    pf = p.paragraph_format
    if before is not None:
        pf.space_before = Pt(before)
    if after is not None:
        pf.space_after = Pt(after)
    if line is not None:
        pf.line_spacing = line
    if first_line is not None:
        pf.first_line_indent = Pt(first_line)
        # Word 的“首行缩进 2 字符”会同时写 firstLineChars；480tw@12pt 恰为 2 字符
        p._p.get_or_add_pPr().find(qn('w:ind')).set(qn('w:firstLineChars'), '200')
    if align is not None:
        pf.alignment = align
    if keep_next:
        pf.keep_with_next = True
    return p


# ============================ 1. 文档初始化 ============================

def setup_document():
    """A4 纵向、上下 2.54cm / 左右 2.80cm、页眉页脚距 1.27cm、无分节。"""
    doc = Document()                      # python-docx 默认模板（与源文档同源）
    sec = doc.sections[0]
    sec.page_width = Cm(PAGE_W_CM)        # -> 11906 twips
    sec.page_height = Cm(PAGE_H_CM)       # -> 16838 twips
    sec.top_margin = Cm(MARGIN_TB_CM)     # -> 1440
    sec.bottom_margin = Cm(MARGIN_TB_CM)
    sec.left_margin = Cm(MARGIN_LR_CM)    # -> 1587
    sec.right_margin = Cm(MARGIN_LR_CM)
    sec.header_distance = Cm(HEADER_FOOTER_CM)   # 720
    sec.footer_distance = Cm(HEADER_FOOTER_CM)
    sec.gutter = Cm(0)
    sec.different_first_page_header_footer = False

    # 源文档 docDefaults：Cambria/宋体 11pt、段后 10pt、1.15 倍行距，段落全部继承它；
    # 这里显式写进 Normal，渲染等效，且换模板时不会漂移。
    normal = doc.styles['Normal']
    normal.font.name = FONT_EN
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), FONT_CN_SONG)
    normal.font.size = Pt(11)
    npf = normal.paragraph_format
    npf.space_before = Pt(0)
    npf.space_after = Pt(10)
    npf.line_spacing = LS_DEFAULT
    return doc


# ============================ 2. 封面 ============================

def add_title(doc, text='《软件工程》实验报告'):
    """大标题：黑体 22pt 加粗、居中、段前 60pt、段后继承 10pt。"""
    p = _para(doc, before=SP_TITLE_BEFORE, align=WD_ALIGN_PARAGRAPH.CENTER)
    _run(p, text, FONT_CN_HEI, SZ_TITLE, bold=True)
    return p


def add_subtitle(doc, text):
    """副标题：宋体 18pt 加粗、居中、段前 18pt、段后 160pt。"""
    p = _para(doc, before=SP_SUB_BEFORE, after=SP_SUB_AFTER,
              align=WD_ALIGN_PARAGRAPH.CENTER)
    _run(p, text, FONT_CN_SONG, SZ_SUBTITLE, bold=True)
    return p


def add_meta_line(doc, text, before_pt=SP_META_BEFORE, after_pt=SP_META_AFTER):
    """姓名 / 学号行：宋体 14pt 不加粗、居中。text 形如 '姓　　名：李子奕'。"""
    p = _para(doc, before=before_pt, after=after_pt, align=WD_ALIGN_PARAGRAPH.CENTER)
    _run(p, text, FONT_CN_SONG, SZ_META, bold=False)   # 源文档“学号”行 eastAsia 误设 TNR
    return p


def add_page_break(doc):
    """封面结束后的分页：空段落里放一个 <w:br w:type="page"/>（源文档 P4 的做法）。"""
    p = doc.add_paragraph()
    p.add_run().add_break(WD_BREAK.PAGE)
    return p


# ============================ 3. 标题 ============================

def add_h1(doc, text):
    """一级标题（一、二、…）：黑体 15pt 加粗、左对齐、段前 14pt / 段后 6pt、1.3 倍、keepNext。"""
    p = _para(doc, before=SP_H1_BEFORE, after=SP_H1_AFTER, line=LS_H, keep_next=True)
    _run(p, text, FONT_CN_HEI, SZ_H1, bold=True)
    return p


def add_h2(doc, text):
    """二级标题（2.1 …）：黑体 13pt 加粗、段前 10pt / 段后 4pt、1.3 倍、keepNext。"""
    p = _para(doc, before=SP_H2_BEFORE, after=SP_H2_AFTER, line=LS_H, keep_next=True)
    _run(p, text, FONT_CN_HEI, SZ_H2, bold=True)
    return p


def add_h3(doc, text):
    """三级标题（4.1.1 …）：黑体 11.5pt 加粗、段前 6pt / 段后 2pt、1.25 倍、keepNext。"""
    p = _para(doc, before=SP_H3_BEFORE, after=SP_H3_AFTER, line=LS_H3, keep_next=True)
    _run(p, text, FONT_CN_HEI, SZ_H3, bold=True)
    return p


# ============================ 4. 正文 ============================

def add_body(doc, text='', indent=True, align=None):
    """正文：宋体 12pt、首行缩进 2 字符（24pt/480tw）、段前 0 / 段后 4pt、1.3 倍行距。"""
    p = _para(doc, before=SP_BODY_BEFORE, after=SP_BODY_AFTER, line=LS_H,
              first_line=FIRST_LINE_PT if indent else None, align=align)
    if text:
        _run(p, text, FONT_CN_SONG, SZ_BODY, bold=False)
    return p


def add_numbered(doc, text):
    """编号条目“1. …”：格式与正文完全相同，序号是纯文本（源文档无 w:numPr）。"""
    return add_body(doc, text)


def add_bullet(doc, text, level=1):
    """项目符号“• …”。level=1 与正文同缩进；level=2 [统一版] 用左缩进 0.85cm 代替 3 个半角空格。"""
    if level <= 1:
        return add_body(doc, '• ' + text)
    p = _para(doc, before=SP_BODY_BEFORE, after=SP_BODY_AFTER, line=LS_H)
    p.paragraph_format.left_indent = Cm(0.85)     # 源：正文缩进 + 3 个半角空格
    _run(p, '• ' + text, FONT_CN_SONG, SZ_BODY, bold=False)
    return p


# ============================ 5. 图 ============================

def add_figure(doc, png, caption, width_cm=FIG_WIDTH_CM):
    """图：图片独占一段（居中、段前 6pt / 段后 2pt），图题在图片下方的下一段。"""
    w = min(width_cm, TEXT_W_CM - 0.01)            # 图宽不得超过版心 15.40cm
    p = _para(doc, before=SP_FIG_BEFORE, after=SP_FIG_AFTER,
              align=WD_ALIGN_PARAGRAPH.CENTER, keep_next=True)   # [统一版] 源未设 keepNext
    p.add_run().add_picture(str(png), width=Cm(w))
    cap = _para(doc, before=SP_CAP_BEFORE, after=SP_CAP_AFTER,
                align=WD_ALIGN_PARAGRAPH.CENTER)
    _run(cap, caption, FONT_CN_SONG, SZ_CAPTION, bold=True)
    return p, cap


# ============================ 6. 表 ============================

def _cm_to_twips(cm):
    """1 twip = 1/1440 in = 635 EMU；走整数避免 gridCol 与 tcW 各舍入一次而差 1twip。"""
    return int(round(cm * 360000 / 635.0))


def _set_col_widths(table, widths_cm):
    """把 w:gridCol/@w 与每个 w:tcW/@w 写成同一整数值（源文档两处不一致、且合计漂 1twip）。"""
    grid = table._tbl.find(qn('w:tblGrid'))
    for i, wcm in enumerate(widths_cm):
        tw = _cm_to_twips(wcm)
        grid.findall(qn('w:gridCol'))[i].set(qn('w:w'), str(tw))
        for cell in table.columns[i].cells:
            cell.width = Twips(tw)


def _tc_borders(cell, top, bottom):
    """逐格写 tcBorders（三线表）：上下线可取 (val, sz, color)，左右恒为 none。"""
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = OxmlElement('w:tcBorders')
    for side, spec in (('top', top), ('left', ('none', 0, '000000')),
                       ('bottom', bottom), ('right', ('none', 0, '000000'))):
        el = OxmlElement('w:' + side)
        el.set(qn('w:val'), spec[0])
        el.set(qn('w:sz'), str(spec[1]))
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), spec[2])
        tcBorders.append(el)
    tcPr.append(tcBorders)          # 紧跟 tcW；随后设 vAlign 会自动插在它后面（符合 schema）
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def add_table(doc, rows, cols, header, caption=None, data=None,
              col_widths_cm=None, center_cols=None):
    """
    三线表。
      rows/cols  : 总行数（含表头）/ 列数
      header     : 表头文字列表（长度 = cols）
      caption    : '表 1-1 xxx'，[统一版] 放在表格上方；源文档完全没有表题段
      data       : 二维列表，缺省则建空行
      col_widths_cm : 各列宽（cm），缺省等分 15.40cm；合计应 = 15.40
      center_cols   : 表体前 N 列居中，其余左对齐（源文档每表不同，见 §3）
    """
    widths = list(col_widths_cm) if col_widths_cm else [TEXT_W_CM / cols] * cols
    if center_cols is None:
        center_cols = 2

    if caption:                                  # [统一版] 表题在表上方、与表同页
        cap = _para(doc, before=SP_CAP_BEFORE + 2.0, after=2.0,
                    align=WD_ALIGN_PARAGRAPH.CENTER, keep_next=True)
        _run(cap, caption, FONT_CN_SONG, SZ_CAPTION, bold=True)

    table = doc.add_table(rows=rows, cols=cols)          # 无 tblStyle => Normal Table
    table.alignment = WD_TABLE_ALIGNMENT.CENTER          # <w:jc w:val="center"/>
    _set_col_widths(table, widths)                       # gridCol 与 tcW 同步 [统一版]

    for r in range(rows):
        trPr = table.rows[r]._tr.get_or_add_trPr()
        trPr.append(OxmlElement('w:cantSplit'))          # 行内不断开
        if r == 0:
            trPr.append(OxmlElement('w:tblHeader'))      # 跨页重复表头
        for c in range(cols):
            cell = table.cell(r, c)
            if r == 0:                                   # 表头：1.5pt 上框 + 1.0pt 下框
                _tc_borders(cell, ('single', RULE_THICK, '000000'),
                            ('single', RULE_MID, '000000'))
                cp = cell.paragraphs[0]
                cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _set_cell_spacing(cp)
                _run(cp, header[c], FONT_CN_HEI, SZ_TH, bold=True)
            else:                                        # 表体：0.5pt 浅灰行线
                last = (r == rows - 1)
                _tc_borders(cell,
                            ('single', RULE_THIN, GRAY_LAST if last else GRAY_ROW),
                            ('single', RULE_THICK if last else RULE_THIN,
                             '000000' if last else GRAY_ROW))
                cp = cell.paragraphs[0]
                if c < center_cols:
                    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _set_cell_spacing(cp)
                value = ''
                if data and r - 1 < len(data) and c < len(data[r - 1]):
                    value = data[r - 1][c]
                if value:
                    _run(cp, str(value), FONT_CN_SONG, SZ_TD, bold=False)
    return table


def _set_cell_spacing(paragraph):
    """[统一版] 单元格段落段前/段后归零、单倍行距；源文档继承文档默认 10pt+1.15倍。"""
    pf = paragraph.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing = 1.0


# ============================ 7. 编号小工具 ============================

CN_DIGITS = '零一二三四五六七八九十'


def cn_index(n):
    """1 -> 一 … 10 -> 十（一级标题的中文序号）。"""
    if n <= 10:
        return CN_DIGITS[n]
    if n < 20:
        return '十' + CN_DIGITS[n - 10]
    return CN_DIGITS[n // 10] + '十' + (CN_DIGITS[n % 10] if n % 10 else '')


if __name__ == '__main__':
    import sys
    doc = setup_document()
    add_title(doc)
    add_subtitle(doc, '实验二：总体设计与详细设计')
    add_meta_line(doc, '姓　　名：李子奕')
    add_meta_line(doc, '学　　号：24021017')
    add_page_break(doc)
    add_h1(doc, cn_index(1) + '、实验概述与目的')
    add_body(doc, '自检用示例正文，用于核对首行缩进与行距。')
    add_h2(doc, '1.1 示例二级标题')
    add_body(doc, '正文段落。')
    add_h3(doc, '1.1.1 示例三级标题')
    add_bullet(doc, '一级项目符号')
    add_bullet(doc, '二级项目符号', level=2)
    add_numbered(doc, '1. 编号条目')
    add_figure(doc, sys.argv[1] if len(sys.argv) > 1 else 'media/image1.png', '图 1-1 示例图')
    add_table(doc, 3, 3, ['列一', '列二', '列三'], caption='表 1-1 示例表',
              data=[['甲', '乙', '丙'], ['丁', '戊', '己']])
    out = sys.argv[2] if len(sys.argv) > 2 else 'selftest.docx'
    doc.save(out)
    print('saved:', out)
