# -*- coding: utf-8 -*-
"""用 Word 打开 docx：统计页数/字数、导出 PDF、渲染页面 PNG 供视觉复核。

用法：tools/py312/python.exe tools/check_docx.py <docx> [起始页 结束页]
"""
import sys
import os
import pathlib
import pythoncom
import win32com.client

ROOT = pathlib.Path(__file__).resolve().parent.parent
WD_STAT_PAGES = 2
WD_FORMAT_PDF = 17


def main():
    src = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
                       ROOT / '24021017-李子奕-实验二.docx').resolve()
    pdf = src.with_suffix('.pdf')
    pythoncom.CoInitialize()
    app = win32com.client.DispatchEx('Word.Application')
    app.Visible = False
    app.DisplayAlerts = 0
    doc = app.Documents.Open(str(src), ReadOnly=False, AddToRecentFiles=False)
    try:
        pages = doc.ComputeStatistics(WD_STAT_PAGES)
        words = doc.ComputeStatistics(0)          # wdStatisticWords
        chars = doc.ComputeStatistics(3)          # wdStatisticCharacters
        print('[word] 页数 %d / 字数 %d / 字符(不计空格) %d' % (pages, words, chars))
        if pdf.exists():
            pdf.unlink()
        doc.SaveAs(str(pdf), FileFormat=WD_FORMAT_PDF)
    finally:
        doc.Close(False)
        app.Quit()
    pythoncom.CoUninitialize()
    print('[pdf] %s  %.1f KB' % (pdf.name, pdf.stat().st_size / 1024))

    import fitz
    d = fitz.open(str(pdf))
    p1 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    p2 = int(sys.argv[3]) if len(sys.argv) > 3 else len(d)
    outdir = ROOT / '_pages'
    outdir.mkdir(exist_ok=True)
    for n in range(p1 - 1, min(p2, len(d))):
        pix = d[n].get_pixmap(dpi=120)
        f = outdir / ('p%02d.png' % (n + 1))
        pix.save(str(f))
        print('[png] %s  %dx%d' % (f.name, pix.width, pix.height))
    print('[done] 共 %d 页' % len(d))


if __name__ == '__main__':
    main()
