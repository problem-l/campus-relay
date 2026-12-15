# -*- coding: utf-8 -*-
"""构建《软件工程》课程设计 Word 报告。

用法（仓库根目录）：
    python scripts/build_report.py

报告正文由 scripts/report/part1_requirements.md、part2_design.md、
part3_implementation_tests.md、part4_demo_summary.md 顺序拼接，经
scripts/lib/report_style.py 排版为 A4 三线表 + 图题 + 正文样式。
图/表标记语法：
    [图|figures/overview/fig4_1_architecture.png|图 4-1 系统三层架构图|15.24]
    [表|表 4-1 三层架构职责划分]
    | 列 1 | 列 2 |
    |---|---|
    | 内容 | 内容 |
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import report_style as rs  # noqa: E402

TEXT_W = rs.TEXT_W_CM
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
DEFAULT_PARTS = [
    "scripts/report/part1_requirements.md",
    "scripts/report/part2_design.md",
    "scripts/report/part3_implementation_tests.md",
    "scripts/report/part4_demo_summary.md",
]


def clean_inline(text: str) -> str:
    """移除轻量 Markdown 强调/行内代码标记，保留可读正文。"""
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = text.replace("**", "").replace("__", "")
    return text.strip()


def disp_w(text: str) -> int:
    return sum(2 if CJK.match(ch) else 1 for ch in str(text))


def col_widths(header: list[str], rows: list[list[str]]) -> list[float]:
    """按内容长度估算列宽，归一到版心宽度。"""
    n = len(header)
    hu, bu = [], []
    for c in range(n):
        cells = [r[c] if c < len(r) else "" for r in rows]
        hu.append(disp_w(header[c]))
        bu.append(max([disp_w(x) for x in cells] or [0]))
    short = 16
    w, longs, base = [0.0] * n, [], 0.0
    for i in range(n):
        if max(hu[i] * 0.1853, bu[i] * 0.1675) <= short * 0.1675:
            w[i] = max(hu[i] * 0.1853, bu[i] * 0.1675) + 0.50
        else:
            w[i] = 2.2
            longs.append(i)
        base += w[i]
    if longs:
        rem = TEXT_W - base
        total = sum(max(hu[i], bu[i]) for i in longs) or 1
        if rem > 0:
            for i in longs:
                w[i] += rem * max(hu[i], bu[i]) / total
    scale = TEXT_W / sum(w)
    return [x * scale for x in w]


def parse_table(lines: list[str], index: int) -> tuple[list[str], list[list[str]], int]:
    """读取 GFM 表格，返回表头、表体与下一行索引。"""
    raw: list[str] = []
    i = index
    while i < len(lines) and lines[i].strip().startswith("|"):
        raw.append(lines[i].strip())
        i += 1
    rows: list[list[str]] = []
    for line in raw:
        cells = [clean_inline(c) for c in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        rows.append(cells)
    if not rows:
        raise ValueError("表标记后没有 Markdown 表格")
    header, data = rows[0], rows[1:]
    n = len(header)
    data = [(row + [""] * n)[:n] for row in data]
    return header, data, i


def add_page_number_footer(doc) -> None:
    """在页脚中部添加 PAGE 域，便于打印与页码引用。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    footer = doc.sections[0].footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(text)
    run._r.append(fld_end)
    run.font.name = rs.FONT_EN
    run.font.size = Pt(9)


def cover(doc, team: dict) -> None:
    """渲染课程设计报告封面（组号/成员从 team_config.json 读取）。"""
    group_no = str(team.get("group_no", "XX"))
    members = team.get("members", [])
    rs.add_title(doc, "《软件工程》课程设计报告")
    rs.add_subtitle(doc, "校园顺路跑腿与快递代取众包调度平台（校顺达 / CampusRelay）")
    rs.add_meta_line(doc, f"第 {group_no} 组")
    leader = next((m for m in members if str(m.get("seat")) == "1"), None)
    leader_text = f"{leader.get('student_no', '')}  {leader.get('name', '')}" if leader else "待填写"
    rs.add_meta_line(doc, f"组　　长：{leader_text}")
    others = []
    for m in members:
        if str(m.get("seat")) == "1":
            continue
        name = str(m.get("name", "")).strip() or "待填"
        others.append(name)
    if others:
        rs.add_meta_line(doc, "组　　员：" + "、".join(others))
    rs.add_meta_line(doc, "完成时间：2026 年 12 月")
    rs.add_page_break(doc)

    # 目录（按固定 8 章生成；页码由 Word 自动排版，目录仅作导航）
    rs.add_h1(doc, "目　录")
    toc = [
        "第 1 章 需求分析",
        "第 2 章 可行性分析",
        "第 3 章 成员分工及进度计划",
        "第 4 章 总体设计",
        "第 5 章 详细设计",
        "第 6 章 代码实现与测试验证",
        "第 7 章 系统界面演示",
        "第 8 章 系统开发的总结与认识",
    ]
    for item in toc:
        rs.add_body(doc, item)
    rs.add_page_break(doc)


def build(parts: list[str], out_file: Path) -> tuple[int, int, int, int]:
    team_file = ROOT / "design" / "team_config.json"
    team = json.loads(team_file.read_text(encoding="utf-8")) if team_file.exists() else {}
    doc = rs.setup_document()
    add_page_number_footer(doc)
    cover(doc, team)

    lines: list[str] = []
    for part in parts:
        path = ROOT / part
        if not path.exists():
            raise SystemExit(f"缺少报告分段：{path}")
        lines.extend(path.read_text(encoding="utf-8").splitlines())
        lines.append("")

    i, n_fig, n_tab, n_par = 0, 0, 0, 0
    n_code = 0
    in_code = False
    while i < len(lines):
        raw = lines[i].rstrip("\ufeff")
        s = raw.strip()
        if not s:
            i += 1
            continue
        if s.startswith("```"):
            in_code = not in_code
            i += 1
            continue
        if in_code:
            # 代码块以等宽小字号正文呈现，避免报告中出现 Markdown 围栏。
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(1)
            r = p.add_run(raw.replace("\t", "    "))
            r.font.name = "Consolas"
            r.font.size = Pt(8.5)
            n_code += 1
            i += 1
            continue
        if s.startswith("### "):
            rs.add_h3(doc, clean_inline(s[4:]))
        elif s.startswith("## "):
            rs.add_h2(doc, clean_inline(s[3:]))
        elif s.startswith("# "):
            rs.add_h1(doc, clean_inline(s[2:]))
        elif s.startswith("[图|"):
            parts_fig = [p.strip() for p in s.strip("[]").split("|")]
            if len(parts_fig) < 2:
                raise SystemExit(f"非法图标记：{s}")
            rel = parts_fig[1]
            image = ROOT / rel if not Path(rel).is_absolute() else Path(rel)
            cap = clean_inline(parts_fig[2]) if len(parts_fig) > 2 else ""
            width = float(re.sub(r"[^0-9.]", "", parts_fig[3])) if len(parts_fig) > 3 else rs.FIG_WIDTH_CM
            if not image.exists():
                raise SystemExit(f"缺少图片：{image}")
            rs.add_figure(doc, image, cap, width_cm=width)
            n_fig += 1
        elif s.startswith("[表|"):
            cap = clean_inline(s.strip("[]").split("|", 1)[1])
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            header, data, i = parse_table(lines, i)
            cc = 2 if len(header) >= 5 else 1
            rs.add_table(
                doc, len(data) + 1, len(header), header,
                caption=cap, data=data,
                col_widths_cm=col_widths(header, data), center_cols=cc,
            )
            n_tab += 1
            continue
        else:
            text = clean_inline(s)
            if text.startswith("- ") or text.startswith("* "):
                text = "· " + text[2:].strip()
            elif text.startswith("> "):
                text = text[2:].strip()
            if text:
                rs.add_body(doc, text)
                n_par += 1
        i += 1

    out_file.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_file))
    print(f"[ok] {out_file}")
    print(f"     正文段 {n_par} / 表 {n_tab} / 图 {n_fig} / 代码行 {n_code}")

    # 结构自检
    d = Document(str(out_file))
    sec = d.sections[0]
    print("[check] 页面 %.2f×%.2f 边距 %.2f/%.2f 版心 %.2f"
          % (sec.page_width.cm, sec.page_height.cm, sec.top_margin.cm,
             sec.left_margin.cm, sec.page_width.cm - sec.left_margin.cm - sec.right_margin.cm))
    drawing_count = sum(len(p._p.xpath(".//w:drawing")) for p in d.paragraphs)
    print("[check] 段落 %d / 表 %d / 节 %d / 图片 %d"
          % (len(d.paragraphs), len(d.tables), len(d.sections), drawing_count))
    for t in d.tables:
        total = sum(c.width.cm for c in t.rows[0].cells)
        if abs(total - TEXT_W) > 0.05:
            raise SystemExit(f"表格宽度异常：{total:.2f}cm != {TEXT_W:.2f}cm")
    chars = sum(len(p.text) for p in d.paragraphs)
    chars += sum(len(c.text) for t in d.tables for r in t.rows for c in r.cells)
    print(f"[check] 总字符 {chars}，表宽全部 = {TEXT_W:.2f}cm")
    return n_par, n_tab, n_fig, n_code


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="")
    parser.add_argument("--parts", nargs="*", default=None)
    args = parser.parse_args()

    team_file = ROOT / "design" / "team_config.json"
    team = json.loads(team_file.read_text(encoding="utf-8")) if team_file.exists() else {}
    out_name = args.out or team.get("report_filename") or "第XX组-课程设计文档.docx"
    out_file = ROOT / "deliverables" / Path(out_name).name
    parts = args.parts or DEFAULT_PARTS
    build(parts, out_file)


if __name__ == "__main__":
    main()
