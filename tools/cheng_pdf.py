# -*- coding: utf-8 -*-
"""《承》v2 连续版总谱 PDF：走 zhanv7 同款 SVG→PDF 管线（页面按内容定高）。"""
import sys, io, json
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
REPO = Path(r"D:\score-universal-ir")
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "compositions"))

from scoreir import work_plan as W
from scoreir import forms as F
from tools.compose import render_pdfs

FORM = "symphony-cheng"
rows = [
    ("yuan", "缘起", "D", "gong", 400, "4/4", "♩=72", "normal"),
    ("liubo", "流播", "G", "zhi", 400, "4/4", "♩=88", "normal"),
    ("ning", "凝晶", "E", "jue", 340, "3/2", "♩=46", "sparse"),
    ("guijian", "归简", "B", "yu", 360, "6/8", "♩=58", "sparse"),
    ("duihua", "对话", "D", "gong", 300, "4/4", "♩=80", "normal"),
]
movements = tuple(
    W.Movement(i + 1, f"cheng-{tag}", f"承·{name}", tonic, mode, bars,
               time, tempo, density=d, texture=d)
    for i, (tag, name, tonic, mode, bars, time, tempo, d) in enumerate(rows))
plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=1800,
                    orch_profile="default")
plan.title = "承"

score_text = (REPO / "artifacts/cheng/score.txt").read_text(encoding="utf-8")
out = REPO / "artifacts/cheng/pdf"
out.mkdir(parents=True, exist_ok=True)
led = render_pdfs(score_text, plan, out, movements=[1, 2, 3, 4, 5], parts=[],
                  score_pdf=True, part_pdf=False)
json.dump(led, open(out / "pdf-ledger.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
ok = [x for x in led["score"] if x["pdf"]]
print("score pdfs:", len(ok), "/", len(led["score"]))
for x in led["score"]:
    print(" ", x)

if len(ok) == len(led["score"]) and ok:
    from scoreir import pdfmerge
    paths = [x["pdf"] for x in led["score"]]
    merged = out / "cheng-v2-连续版.pdf"
    pdfmerge.merge(paths, merged)
    v = pdfmerge.verify(merged)
    print("merged:", merged, "verify:", {k: v[k] for k in ("ok", "pages", "bytes")})
