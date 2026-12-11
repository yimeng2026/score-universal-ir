# -*- coding: utf-8 -*-
"""《流》XII —— 相位极简交响诗（Reich phasing 范式采样）。

过程即结构
----------
12/8 拍：一小节 = 一个 12 八分音符的五声细胞（D5 E5 F#5 A5 B5 A5 F#5 E5
落在 8 个槽位）。vn2 每小节比 vn1 晚起一拍 → 12 小节完成一次相位回归；
C 段 marimba 每小节错两拍（三重错位）；D 段相位重合（齐拍高潮）；
E 段 vn2 加速错两拍；F 段细胞逐轮拆解（每两轮丢一个音）收束。

figure_persistence hard 首次实战——八分脉冲流贯穿全曲，判据与体裁互证。
运行：python compositions/liu.py   （产出 artifacts/liu/）
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "compositions"))

from scoreir import gen_orch as G                      # noqa: E402
from scoreir import work_plan as W                     # noqa: E402
from scoreir import router as RT                       # noqa: E402
from scoreir import consensus as C                     # noqa: E402
import zhan_v7 as Z7                                   # noqa: E402  谱面文本工具

FORM = "symphony-liu"
MV_TONIC, MV_MODE = "D", "gong"

# 12 槽细胞：8 个发声位（槽号 → 音名）
CELL = {0: "D5", 2: "E5", 3: "F#5", 5: "A5", 6: "B5", 8: "A5", 10: "F#5",
        11: "E5"}
# 段配置：(section, bars, 每声部相位增量 {pid: 拍/小节}, 力度)
SECTIONS = [
    ("LiuA", 60, {"vn1": 0}, "pp"),
    ("LiuB", 120, {"vn1": 0, "vn2": 1}, "p"),
    ("LiuC", 120, {"vn1": 0, "vn2": 1, "mar": 2, "glock": 0}, "mp"),
    ("LiuD", 80, {"vn1": 0, "vn2": 0, "mar": 0, "glock": 0, "fl1": 0,
               "ob1": 0, "cl1": 0}, "f"),
    ("LiuE", 120, {"vn1": 0, "vn2": 2, "cl1": 1}, "mf"),
    ("LiuF", 100, {"vn1": 0, "vn2": 1}, "pp"),
]
DYN = {"LiuA": "pp", "LiuB": "p", "LiuC": "mp", "LiuD": "f", "LiuE": "mf", "LiuF": "pp"}


def _cell_line(bar_local: int, offset: int, oct_up: int = 0,
               drop: int = 0) -> list[str]:
    """一小节 12 个八分事件（d=1/2），相位偏移 offset 槽。

    drop>0 时（F 段拆解）：只保留前 8-drop 个发声位。
    """
    slots = sorted(CELL)
    if drop:
        slots = slots[:max(1, len(slots) - drop)]
    notes = {s: CELL[s] for s in slots}
    out = []
    for s in range(12):
        pos = (s - offset) % 12
        if pos in notes:
            name = notes[pos]
            if oct_up:
                nm = name[:-1]
                name = f"{nm}{int(name[-1]) + oct_up}"
            out.append(f"{name} d=1/2")
        else:
            out.append("R d=1/2")
    return out


def phase_process(plan, fills) -> dict:
    """确定性相位生成：覆盖 A-F 段的过程声部（其余声部保持起草结果）。"""
    stat = {"bars_written": 0, "parts": set()}
    for b in plan.blocks:
        cfg = next((s for s in SECTIONS if s[0] == b.section), None)
        if cfg is None:
            continue
        sec, _bars, shifts, _dyn = cfg
        for pid, sh in shifts.items():
            if pid not in fills or b.index not in fills[pid]:
                continue
            segs = []
            for bi in range(b.bars):
                gbar = b.start_bar + bi
                off = (gbar * sh) % 12
                oct_up = 1 if pid == "glock" else 0
                drop = 0
                if sec == "LiuF":
                    drop = min(7, gbar // 14)      # 每 14 小节丢一个音
                lines = _cell_line(gbar, off, oct_up, drop)
                lines = [ln + f" dyn={DYN[sec]}" for ln in lines]
                segs.append("\n".join(lines))
            fills[pid][b.index] = "\n|\n".join(segs) + "\n|\n"
            stat["bars_written"] += b.bars
            stat["parts"].add(pid)
    stat["parts"] = sorted(stat["parts"])
    return stat


def compose_liu(out_dir="artifacts/liu", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "poem-phase", "流（单乐章相位）", MV_TONIC, MV_MODE,
                   600, "12/8", "♩=104", density="dense", texture="dense"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=600,
                        orch_profile="default")
    plan.title = "流"
    grids = {b.index: G.grid_for(b.time, "dense") for b in plan.blocks}
    ledger: list = []
    drafter = C.make_drafter(policy=RT.DEFAULT, ledger=ledger, k=k)
    fills: dict[str, dict[int, str]] = {}
    t0 = time.time()
    for b in plan.blocks:
        g = grids[b.index]
        for p in plan.parts:
            if p.id not in b.active:
                continue
            dyn = [W.dynamics_for(b, i) for i in range(b.bars)]
            expr = None if p.family == "percussion" else W.expression_for(b, p)
            fixed = G.conform(drafter(b, p, g), g, b.bars, p.id,
                              dynamics=dyn, expr=expr)
            fills.setdefault(p.id, {})[b.index] = fixed

    proc = phase_process(plan, fills)

    score = G.render_score(plan, fills)
    rep = G.judge(score, spec=FORM)
    fixed_text, fix = G.repair(plan, score, rep, max_rounds=4, spec=FORM)
    final = fix["final"]
    (out / "score.txt").write_text(fixed_text, encoding="utf-8")
    from scoreir import export_musicxml as MXML
    MXML.export_file(fixed_text, out / "score.musicxml")

    from scoreir import audit_orch, aesthetics as AE
    a = AE.analyze(audit_orch.parse(fixed_text),
                   AE.fit_ngram([audit_orch.parse(fixed_text)]))
    report = {
        "title": "流 (XII)",
        "form_spec": FORM,
        "tonality": f"{MV_TONIC} {MV_MODE}（12/8 相位：12 八分细胞逐轮错拍）",
        "bars": [c for _, c in plan.form_sections],
        "phase_process": proc,
        "build_seconds": round(time.time() - t0, 1),
        "defects_final": len(final["defects"]),
        "defect_codes": [d.get("code") for d in final["defects"]],
        "aesthetics": {
            "tension_dynRange": round(a["tension"]["dynamicRange"], 4),
            "tension_peak": round(a["tension"]["peakPosition"], 3),
            "crowding_mean": round(a["crowding"]["mean"], 3),
            "crowding_max": a["crowding"]["max"],
            "surp_mean": round(a["surprisal"]["mean"], 3),
        },
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False,
                                                indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    r = compose_liu()
    print("LIU build=%.1fs defects=%d phase=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["phase_process"],
        r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/liu/report.json")
