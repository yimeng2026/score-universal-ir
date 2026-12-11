# -*- coding: utf-8 -*-
"""外部评审报告全文提取（两份 docx → markdown-ish 文本）。"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from docx import Document

JOBS = [
    (r"D:\国风交响作品集详细评审报告.docx",
     r"D:\score-universal-ir\artifacts\review-portfolio.md"),
    (r"D:\承_母带审听与作品评审报告.docx",
     r"D:\score-universal-ir\artifacts\review-cheng.md"),
]
for src, dst in JOBS:
    doc = Document(src)
    lines = []
    for p in doc.paragraphs:
        t = p.text.strip()
        if t:
            style = p.style.name if p.style else ""
            if style.startswith("Heading"):
                level = style.replace("Heading ", "") or "2"
                try:
                    lines.append("#" * int(level) + " " + t)
                except ValueError:
                    lines.append("## " + t)
            else:
                lines.append(t)
    for tbl in doc.tables:
        lines.append("\n[表格]")
        for row in tbl.rows:
            lines.append(" | ".join(c.text.strip() for c in row.cells))
    open(dst, "w", encoding="utf-8").write("\n\n".join(lines))
    print(dst, len(lines), "paras")
