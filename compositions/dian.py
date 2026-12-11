# -*- coding: utf-8 -*-
"""《点》X —— 音色旋律/点描交响诗（Klangfarbenmelodie 范式采样）。

立意（勋伯格 1911 的预言："音高重复的旋律中，音色的变化可以产生
一种几乎等同于音高轮廓的效果"）
--------------------------------------------------------------
一条五声旋律线在乐器间接力——**音高不动、音色承担旋律职能**：
  Relay1 接力 I：每小节换一件乐器（vn1→fl1→cl1→tp1→hp→fg1→tb→glock…）；
  Cluster1 偶发簇块对撞（点聚成块的瞬间）；
  Relay2 接力 II：音区逐段翻转（同一条线的八度镜像）；
  Line 归线：全体齐奏一条线——点归于线（点描的高潮是"合一"）；
  Relay3 接力 III：属方向翻转；
  Cluster2 簇块再撞；Coda 点散入空间。

三面度量的负空间验证作品：组织面应极高（每节编制剧烈波动）、
遮蔽碰撞应趋零（永远只有一条线在响）。
运行：python compositions/dian.py   （产出 artifacts/dian/）
"""
from __future__ import annotations

import json
import re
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

FORM = "symphony-dian"
MV_TONIC, MV_MODE = "D", "gong"
# 接力轮换表（音色旋律的"旋律承担者"序列）
RELAY = ["vn1", "fl1", "cl1", "tp1", "hp", "fg1", "tb", "glock",
         "ob1", "cel", "vn2", "mar"]
OCT_FLIP = {"Relay2", "Relay3"}      # 音区翻转的接力段
CLUSTER_SEAT = {                     # Cluster 段的簇块座位（编钟同款）
    "cb": 0, "tba": 0, "cfg": 0, "fg4": 0,
    "vc": 1, "fg3": 1,
    "va": 2, "fg2": 2,
    "hn1": 2, "hn2": 3, "hn3": 3, "hn4": 3,
    "vn2": 3, "cl3": 4, "cl4": 4, "ob3": 4, "ob4": 4,
    "fl3": 4, "fl4": 4,
}
_WW_HARMONY = {"cl3", "cl4", "ob3", "ob4", "fl3", "fl4"}
_LINE_SEAT = ("vn1", "vn2", "va", "vc", "fl1", "ob1", "cl1")  # Line 段齐奏


def _relay_melody(plan, fills, src_map) -> int:
    """接力：把源旋律（vn1 的 Relay1 段）逐小节分给轮换乐器，其余休止。"""
    n = 0
    for b in plan.blocks:
        if not b.section.startswith("Relay"):
            continue
        for p in plan.parts:
            if p.id not in fills or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            ch = False
            for bi, seg in enumerate(segs):
                if not seg.strip():
                    continue
                gbar = b.start_bar + bi
                holder = RELAY[gbar % len(RELAY)]
                if p.id == holder:
                    if p.id in src_map and b.index in src_map[p.id]:
                        src_segs = Z7._bar_segments(src_map[p.id][b.index])
                        src = src_segs[bi].strip() if bi < len(src_segs) else ""
                        if src and not src.startswith("R"):
                            toks = [t for t in src.split()
                                    if not t.startswith("dyn=")]
                            flip = b.section in OCT_FLIP
                            if flip:
                                out = []
                                for t in toks:
                                    m = re.match(
                                        r"^([A-G][#b]?)(\d)((?:\+.*)?)$", t)
                                    if m:
                                        t = f"{m.group(1)}{int(m.group(2)) + 1}{m.group(3)}"
                                    out.append(t)
                                toks = out
                            segs[bi] = " ".join(toks) + " dyn=mp"
                            ch = True
                            n += 1
                            continue
                    segs[bi] = f"{segs[bi]} " if not seg.strip().startswith("R") else segs[bi]
                    ch = True
                elif not seg.strip().startswith("R"):
                    segs[bi] = "R d=1"
                    ch = True
                    n += 1
            if ch:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return n


def _cluster_bars(plan, fills) -> int:
    """Cluster 段：偶发簇块对撞（编钟座位制，5 层投影）。"""
    n = 0
    for b in plan.blocks:
        if not b.section.startswith("Cluster"):
            continue
        for p in plan.parts:
            if p.id not in CLUSTER_SEAT or p.id not in fills \
                    or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            for bi, seg in enumerate(segs):
                if not seg.strip() or seg.strip().startswith("R"):
                    continue
                gbar = b.start_bar + bi
                row = CL.penta_row(MV_TONIC, MV_MODE)
                cl = CL.cluster_on(row[(gbar // 4) % 5], row,
                                   34 + (gbar % 2) * 12, n=5)
                midi = cl[CLUSTER_SEAT[p.id] % len(cl)]
                if p.id in _WW_HARMONY:                    midi += 12
                head = seg.splitlines()[0].strip()
                toks = [t for t in head.split() if t.startswith(("dyn=", "expr="))]
                segs[bi] = f"{Z7._midi_to_name(midi)} d=1 " + " ".join(toks)
                n += 1
            fills[p.id][b.index] = Z7._join_bars(segs)
    return n


def _line_unison(plan, fills) -> int:
    """Line 段：全体齐奏一条线（点归于线）——源旋律原样给七件乐器。"""
    n = 0
    for b in plan.blocks:
        if b.section != "Line":
            continue
        for p in plan.parts:
            if p.id not in _LINE_SEAT or p.id not in fills \
                    or b.index not in fills[p.id]:
                continue
            if "vn1" not in fills or b.index not in fills["vn1"]:
                continue
            src_segs = Z7._bar_segments(fills["vn1"][b.index])
            segs = Z7._bar_segments(fills[p.id][b.index])
            for bi, seg in enumerate(segs):
                if not seg.strip():
                    continue
                src = src_segs[bi].strip() if bi < len(src_segs) else ""
                if not src or src.startswith("R"):
                    continue
                toks = [t for t in src.split() if not t.startswith("dyn=")]
                dyn = "ff" if p.id == "vn1" else "mf"
                segs[bi] = " ".join(toks) + f" dyn={dyn}"
                n += 1
            fills[p.id][b.index] = Z7._join_bars(segs)
    return n


def compose_dian(out_dir="artifacts/dian", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "poem-klang", "点（单乐章音色旋律）", MV_TONIC, MV_MODE,
                   490, "4/4", "♩=60", density="sparse", texture="sparse"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=490,
                        orch_profile="default")
    plan.title = "点"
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

    src_map = {"vn1": dict(fills.get("vn1", {}))}
    relay = _relay_melody(plan, fills, src_map)
    clus = _cluster_bars(plan, fills)
    line = _line_unison(plan, fills)

    score = G.render_score(plan, fills)
    rep = G.judge(score, spec=FORM)
    fixed_text, fix = G.repair(plan, score, rep, max_rounds=4, spec=FORM)
    final = fix["final"]
    (out / "score.txt").write_text(fixed_text, encoding="utf-8")
    from scoreir import export_musicxml as MXML
    MXML.export_file(fixed_text, out / "score.musicxml")

    from scoreir import audit_orch, aesthetics as AE, growth as GR
    a = AE.analyze(audit_orch.parse(fixed_text),
                   AE.fit_ngram([audit_orch.parse(fixed_text)]))
    report = {
        "title": "点 (X)",
        "form_spec": FORM,
        "tonality": f"{MV_TONIC} {MV_MODE}（音色旋律：一条线十二件乐器接力）",
        "bars": [c for _, c in plan.form_sections],
        "klangfarben": {"relay_bars": relay, "cluster_bars": clus,
                        "line_bars": line},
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
    r = compose_dian()
    print("DIAN build=%.1fs defects=%d klang=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["klangfarben"],
        r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/dian/report.json")
