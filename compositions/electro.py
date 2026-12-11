# -*- coding: utf-8 -*-
"""《电》XIV —— 电声乐器与交响乐的 fusion 交响诗。

诚实前提（实证）：MS4 捆绑音源无合成器（Synth Pad/Lead 均回退
grand-piano，经 mscz 反查确认），故电子感由**真实电声乐器 + groove
织体**承担：eb 八分脉冲、ep 反拍 comping、ro 风琴垫音、eg 主唱、
tqp 断电微光。
运行：python compositions/electro.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "compositions"))

from scoreir import cluster as CL                      # noqa: E402
from scoreir import gen_orch as G                      # noqa: E402
from scoreir import work_plan as W                     # noqa: E402
from scoreir import router as RT                       # noqa: E402
from scoreir import consensus as C                     # noqa: E402
import zhan_v7 as Z7                                   # noqa: E402

FORM = "symphony-electro"
MV_TONIC, MV_MODE = "D", "gong"
EB_PULSE = (0, 3, 5, 6)                 # 八分槽位：哒-哒-哒-哒
EP_COMPS = (1, 3, 5, 7)                 # 反拍和弦
DEG_CYCLE = (0, 4, 3, 0, 2, 4, 1, 3)    # 低音级数游走（宫商角徵羽）


def _bar_events(row, deg, style):
    """按风格生成一小节的 8 个八分事件。"""
    root = 36 + row[deg]
    if style == "eb":
        fifth = root + 7
        seq = []
        for s in range(8):
            if s in EB_PULSE:
                n = root if s in (0, 5) else fifth
                seq.append(f"{Z7._midi_to_name(n)} d=1/2")
            else:
                seq.append("R d=1/2")
        return seq
    if style == "ep":
        seq = []
        triad = (root + 24, root + 24 + 4, root + 24 + 7)
        chord = "+".join(Z7._midi_to_name(m) for m in triad)
        for s in range(8):
            seq.append(f"{chord} d=1/2" if s in EP_COMPS else "R d=1/2")
        return seq
    if style == "ro":
        pad = (root + 24, root + 24 + 7, root + 24 + 12)
        chord = "+".join(Z7._midi_to_name(m) for m in pad)
        return [f"{chord} d=4"]
    return []


def groove(plan, fills) -> dict:
    """电声组律动后处理：eb 脉冲 / ep comping / ro 垫音 / eg 主唱。"""
    stat = {"eb": 0, "ep": 0, "ro": 0, "eg": 0, "muted": 0}
    for b in plan.blocks:
        row = CL.penta_row(MV_TONIC, MV_MODE)
        for p in plan.parts:
            if p.id not in fills or b.index not in fills[p.id]:
                continue
            style = {"eb": "eb", "ep": "ep", "ro": "ro"}.get(p.id)
            if style and b.section in ("ThemeE", "Groove", "RepriseE",
                                       "AnswerE", "PlugIn"):
                segs = []
                for bi in range(b.bars):
                    gbar = b.start_bar + bi
                    deg = DEG_CYCLE[gbar % 8]
                    evs = _bar_events(row, deg, style)
                    segs.append("\n".join(evs))
                fills[p.id][b.index] = "\n|\n".join(segs) + "\n|\n"
                stat[style] += b.bars
            # eg 主唱：ThemeE 复制 vn1 旋律线
            if p.id == "eg" and b.section == "ThemeE" \
                    and "vn1" in fills and b.index in fills["vn1"]:
                fills["eg"][b.index] = fills["vn1"][b.index]
                stat["eg"] += b.bars
            # AnswerE：电声退后（只留 ro 垫音 + eb 弱脉冲）
            if b.section == "AnswerE" and p.id in ("eg", "tqp") \
                    and not p.id.startswith("_"):
                segs = Z7._bar_segments(fills[p.id][b.index])
                for bi, seg in enumerate(segs):
                    if seg.strip() and not seg.strip().startswith("R"):
                        segs[bi] = "R d=1/2"
                        stat["muted"] += 1
                fills[p.id][b.index] = Z7._join_bars(segs)
            # Off 断电：只留 ep/tqp 微光
            if b.section == "Off" and p.id not in ("ep", "tqp", "hp", "cel"):
                segs = Z7._bar_segments(fills[p.id][b.index])
                for bi, seg in enumerate(segs):
                    if seg.strip() and not seg.strip().startswith("R"):
                        segs[bi] = "R d=1"
                        stat["muted"] += 1
                fills[p.id][b.index] = Z7._join_bars(segs)
    return stat


def compose_electro(out_dir="artifacts/electro", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "poem-electro", "电（单乐章）", MV_TONIC, MV_MODE,
                   600, "4/4", "♩=112", density="normal", texture="normal"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=600,
                        orch_profile="default")
    plan.title = "电"
    grids = {b.index: G.grid_for(b.time, "normal") for b in plan.blocks}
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

    gro = groove(plan, fills)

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
        "title": "电 (XIV)",
        "form_spec": FORM,
        "tonality": "D gong（电声组×乐队 fusion）",
        "bars": [c for _, c in plan.form_sections],
        "groove": gro,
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
    r = compose_electro()
    print("ELECTRO build=%.1fs defects=%d groove=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["groove"], r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
