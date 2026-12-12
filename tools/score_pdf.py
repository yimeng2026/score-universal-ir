# -*- coding: utf-8 -*-
"""通用连续版总谱 PDF 驱动：任意作品 → SVG 管线（页面按内容定高，不裁底）。

用法：python tools/score_pdf.py <work> [<work> ...]     （work 见 WORKS）
输出：artifacts/<dir>/pdf/<work>-连续版.pdf + 分节 PDF，全部 pdfmerge.verify。
"""
import sys, io, json
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
REPO = Path(r"D:\score-universal-ir")
sys.path.insert(0, str(REPO))

from scoreir import work_plan as W
from tools.compose import render_pdfs
from scoreir import pdfmerge

# (key, 目录, form_spec, total_bars, orch_profile,
#  movements=[(spec, 标题, tonic, mode, bars, time, tempo, density)])
WORKS = {
    "shanhe": ("shanhe", "symphony-shanhe", 1640, "default", [
        ("symphony-sonata", "第一乐章 · 春醒", "D", "gong", 410, "4/4", "♩=96", "normal"),
        ("symphony-scherzo", "第二乐章 · 夏长", "A", "shang", 400, "2/4", "♩=160", "dense"),
        ("symphony-slow", "第三乐章 · 秋收", "G", "yu", 400, "3/4", "♩=58", "sparse"),
        ("symphony-finale-choral-v7", "第四乐章 · 冬藏", "D", "gong", 430, "4/4", "♩=92", "normal")]),
    "silkroad": ("silkroad", "symphony-silkroad", 1500, "default", [
        ("silk-overture", "第一乐章 · 启程", "D", "gong", 300, "4/4", "♩=88", "normal"),
        ("silk-kucha", "第二乐章 · 龟兹乐舞", "A", "yu", 290, "6/8", "♩.=132", "dense"),
        ("silk-desert", "第三乐章 · 大漠驼铃", "F#", "zhi", 290, "7/8", "♩=72", "sparse"),
        ("silk-dunhuang", "第四乐章 · 敦煌壁画", "E", "jue", 290, "3/2", "♩=48", "sparse"),
        ("silk-pamir", "第五乐章 · 帕米尔风暴", "D", "gong", 330, "12/8", "♩=144", "dense")]),
    "jieqi": ("jieqi", "symphony-jieqi", 1440, "default", [
        ("jieqi-li", "立春", "D", "gong", 180, "4/4", "♩=66", "normal"),
        ("jieqi-jing", "惊蛰", "E", "shang", 180, "6/8", "♩=132", "dense"),
        ("jieqi-mang", "芒种", "F#", "jue", 180, "2/4", "♩=138", "dense"),
        ("jieqi-shu", "大暑", "A", "zhi", 180, "3/4", "♩=152", "dense"),
        ("jieqi-lu", "白露", "B", "yu", 180, "12/8", "♩=48", "sparse"),
        ("jieqi-shuang", "霜降", "A", "zhi", 180, "3/4", "♩=60", "sparse"),
        ("jieqi-xue", "大雪", "B", "yu", 180, "4/4", "♩=54", "sparse"),
        ("jieqi-gui", "冬至", "D", "gong", 180, "6/8", "♩=76", "normal")]),
    "yue": ("yue", "symphony-yue", 620, "default", [
        ("concerto-yue", "岳（单乐章）", "C", "gong", 620, "4/4", "♩=76", "normal")]),
    "zhongming": ("zhongming", "symphony-zhongming", 700, "default", [
        ("symphony-zhongming-bells", "第一乐章 · 铸钟", "D", "gong", 300, "4/4", "♩=54", "sparse"),
        ("symphony-zhongming-flow", "第二乐章 · 鸣钟", "A", "zhi", 400, "4/4", "♩=84", "normal")]),
    "river": ("river", "symphony-river", 620, "default", [
        ("poem-genesis", "大河（单乐章）", "A", "shang", 620, "4/4", "♩=72", "normal")]),
    "yan": ("yan", "symphony-yan", 820, "default", [
        ("poem-chaconne", "衍（单乐章恰空）", "A", "yu", 820, "3/4", "♩=84", "normal")]),
    "hui": ("hui", "symphony-hui", 750, "default", [
        ("poem-fugue", "回（单乐章赋格）", "D", "shang", 750, "4/4", "♩=76", "normal")]),
    "heng": ("heng", "symphony-heng", 580, "default", [
        ("poem-arch", "衡（单乐章拱形）", "F", "shang", 580, "4/4", "♩=72", "normal")]),
    "dian": ("dian", "symphony-dian", 490, "default", [
        ("poem-klang", "点（单乐章音色旋律）", "D", "gong", 490, "4/4", "♩=60", "sparse")]),
    "liu": ("liu", "symphony-liu", 600, "default", [
        ("poem-phase", "流（单乐章相位）", "D", "gong", 600, "12/8", "♩=104", "dense")]),
    "bian": ("bian", "symphony-bian", 650, "default", [
        ("concerto-due", "辩（单乐章双协奏）", "G", "gong", 650, "4/4", "♩=84", "normal")]),
    "electro": ("electro", "symphony-electro", 600, "default", [
        ("poem-electro", "电（单乐章）", "D", "gong", 600, "4/4", "♩=112", "normal")]),
    "wei": ("wei", "symphony-wei", 520, "default", [
        ("poem-micro", "微（单乐章微分音）", "D", "gong", 520, "4/4", "♩=66", "sparse")]),
    "xi": ("xi", "symphony-xi", 600, "default", [
        ("poem-breath", "息（单乐章无缝旋律）", "D", "gong", 600, "4/4", "♩=60", "sparse")]),
}


def render_one(key: str) -> dict:
    dirn, form, total, profile, rows = WORKS[key]
    movements = tuple(
        W.Movement(i + 1, spec, title, tonic, mode, bars, time, tempo,
                   density=d, texture=d)
        for i, (spec, title, tonic, mode, bars, time, tempo, d)
        in enumerate(rows))
    plan = W.build_plan(movements=movements, form_spec=form,
                        total_bars=total, orch_profile=profile)
    score_text = (REPO / "artifacts" / dirn / "score.txt").read_text(
        encoding="utf-8")
    out = REPO / "artifacts" / dirn / "pdf"
    out.mkdir(parents=True, exist_ok=True)
    led = render_pdfs(score_text, plan, out,
                      movements=list(range(1, len(rows) + 1)), parts=[],
                      score_pdf=True, part_pdf=False)
    ok = [x for x in led["score"] if x["pdf"]]
    if len(ok) != len(led["score"]):
        return {"work": key, "ok": False, "ledger": led}
    paths = [x["pdf"] for x in led["score"]]
    merged = out / f"{key}-连续版.pdf"
    if len(paths) == 1:
        import shutil
        shutil.copyfile(paths[0], merged)
    else:
        pdfmerge.merge(paths, merged)
    v = pdfmerge.verify(merged)
    return {"work": key, "ok": bool(v.get("ok")), "pages": v.get("pages"),
            "bytes": v.get("bytes"), "out": str(merged)}


if __name__ == "__main__":
    for key in sys.argv[1:]:
        r = render_one(key)
        print(json.dumps(r, ensure_ascii=False))
