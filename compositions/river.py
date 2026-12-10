# -*- coding: utf-8 -*-
"""《大河》F —— 单乐章 genesis 交响诗（提案 v2 §F）。

立意（Hepokoski teleological genesis）
------------------------------------
大河之源的涓滴动机在全曲中不断聚合变形——碎片 → 成形 → 加厚 → 展开 →
收窄蓄力——到 Estuary（入海口）才以**完整形态**爆发一次。这是对"主题
记不住"的结构性解法：主题不是一开始就给全貌，而是逐步显现，最后定格。

单乐章方向性调性：A 商 → D 宫。同源五声（G gong 移商 vs D gong），只差
G↔F# 一个 pc——Estuary 段把音高吸附到 D 宫行即完成"入海"，tonal_arc
的共用音判据天然平滑（4/5 共用）。

动态隐喻（编钟 Echo 教训的应用）：上游段落 pp-mp 保持远景，Gorge 渐强
蓄力，Estuary fff 爆发——张力弧由结构本身给出，不靠全曲拉平。
运行：python compositions/river.py   （产出 artifacts/river/）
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
from scoreir import instruments as I                   # noqa: E402
import zhan_v7 as Z7                                   # noqa: E402  谱面文本工具

FORM = "symphony-river"          # 顶层包装；乐章内部档位 POEM_GENESIS
MV_SPEC = "poem-genesis"
MV_TONIC, MV_MODE = "A", "shang"     # 起点：A 商（G 宫系统）
END_TONIC, END_MODE = "D", "gong"    # 终点：D 宫（progressive 落点）

# genesis 累积配器：前段薄（碎片感），后段厚（全貌）
_UPSTREAM_MUTE = {"tp1", "tp2", "tp3", "tp4", "tbn1", "tbn2", "tbn3", "tba",
                  "sd", "bd", "cym", "tam", "vn2", "va", "fg3"}
_UPSTREAM_SECTIONS = frozenset({"Source", "Rill", "Tributary"})
_NEVER_MUTE = {"cb", "cfg", "fg4", "tba", "timp", "hp", "vc"}
# D 宫低音踏板段（Estuary/Delta）
_BASS_SEAT = {"cb", "cfg", "fg4", "tba", "vc"}


def _attrs_of(seg: str) -> str:
    head = seg.splitlines()[0].strip() if seg.strip() else ""
    toks = [t for t in head.split() if t.startswith(("dyn=", "expr="))]
    return (" " + " ".join(toks)) if toks else ""


def _set_dyn(seg: str, new_dyn: str) -> str:
    """整小节替换力度记号（保留音高/时值/表情）。"""
    lines = []
    for ln in seg.splitlines():
        s = ln.strip()
        if not s:
            lines.append(ln)
            continue
        toks = [t for t in s.split() if not t.startswith("dyn=")]
        lines.append(" ".join(toks) + f" dyn={new_dyn}")
    return "\n".join(lines)


# genesis 动态弧：上游远景 → 峡谷蓄力 → 入海口爆发
_DYN_BY_SECTION = {
    "Source": "pp", "Rill": "p", "Tributary": "mp", "Stream": "mp",
    "Rapids": "mf", "Gorge": "mf", "Estuary": "fff", "Delta": "ff",
}


def genesis_shape(plan, fills) -> dict:
    """genesis 结构后处理：上游薄化 + 入海口 D 宫吸附 + 低音踏板。"""
    stat = {"muted_bars": 0, "sea_snapped": 0, "pedal_bars": 0}
    sea_row = CL.penta_row(END_TONIC, END_MODE)
    for b in plan.blocks:
        sea = b.section in ("Estuary", "Delta")
        for p in plan.parts:
            if p.id not in fills or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            changed = False
            for bi, seg in enumerate(segs):
                if not seg.strip():
                    continue
                # genesis 动态弧（编钟 Echo 教训：张力弧由结构给出）
                if not seg.strip().startswith("R"):
                    want = _DYN_BY_SECTION.get(b.section)
                    if want and p.family != "percussion":
                        segs[bi] = _set_dyn(segs[bi], want)
                        changed = True
                if (not sea and b.section in _UPSTREAM_SECTIONS
                        and p.id in _UPSTREAM_MUTE and p.id not in _NEVER_MUTE
                        and not seg.strip().startswith("R")):
                    segs[bi] = "R d=1"
                    changed = True
                    stat["muted_bars"] += 1
                elif sea and not seg.strip().startswith("R"):
                    # 入海：音高吸附到 D 宫行（A 商 → D 宫只差 G↔F#）
                    gbar = b.start_bar + bi
                    row = sea_row
                    if p.id in _BASS_SEAT:
                        deg = (0, 4, 0, 3)[gbar % 4]   # 宫-羽-宫-徵 轮换踏板
                        midi = CL.nearest_in_pcs(36 + row[deg], row)
                        segs[bi] = f"{Z7._midi_to_name(midi)} d=1{(_attrs_of(seg))}"
                        stat["pedal_bars"] += 1
                    else:
                        lines = []
                        for ln in seg.splitlines():
                            s = ln.strip()
                            if not s or s.startswith("R"):
                                lines.append(ln)
                                continue
                            toks = s.split()
                            m = I.name_to_midi(toks[0].split("+")[0]) if toks else None
                            if m is not None:
                                toks[0] = Z7._midi_to_name(CL.nearest_in_pcs(m, row))
                            lines.append(" ".join(toks))
                        segs[bi] = "\n".join(lines)
                    stat["sea_snapped"] += 1
                    changed = True
            if changed:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return stat


def compose_river(out_dir="artifacts/river", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, MV_SPEC, "大河（单乐章）", MV_TONIC, MV_MODE, 620,
                   "4/4", "♩=72", density="normal", texture="normal"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=620)
    plan.title = "大河"
    dens = {b.index: movements[b.movement - 1].density for b in plan.blocks}
    grids = {b.index: G.grid_for(b.time, dens.get(b.index, b.texture or "normal"))
             for b in plan.blocks}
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

    shape = genesis_shape(plan, fills)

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
        "title": "大河 (F)",
        "form_spec": FORM,
        "tonality": "A shang -> D gong (single-movement progressive)",
        "bars": [c for _, c in plan.form_sections],
        "genesis_shape": shape,
        "build_seconds": round(time.time() - t0, 1),
        "defects_final": len(final["defects"]),
        "defect_codes": [d.get("code") for d in final["defects"]],
        "escalated_blocks": sum(1 for x in ledger
                                if x.get("consensus", {}).get("escalated")),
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
    r = compose_river()
    print("RIVER build=%.1fs defects=%d shape=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["genesis_shape"],
        r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/river/report.json")
