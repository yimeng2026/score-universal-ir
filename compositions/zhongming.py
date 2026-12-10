# -*- coding: utf-8 -*-
"""《编钟·华夏》E —— 双乐章，五声簇垂直投影 + 琵琶和弦（文献轮 v2 提案新候选曲）。

立意（提案 v2 §3-E）
--------------------
致敬曾侯乙编钟：横向五声音列**纵向投影**成块状簇和声（徐昌俊《凤凰》技法，
彭志「五声簇」术语）；II 鸣钟用音列流转化对位 + 琵琶和弦（空五度+大二度）点染。
**方向性调性**（Mahler 式 progressive tonality，顶层档位 require_return=False
显式声明）：I=D 宫 → II=A 徵，钟声余韵向上五度开放，不回主调。

配器即投影（masking-aware，回应文献轮 R1）
------------------------------------------
簇不是写进某一声部的和弦，而是**铺在乐队上**：bass 声部取簇底层（宫），
弦乐中声部取中两层，圆号取上层，木管和声取顶两层——木管整体高于铜管音区，
避开 Piston 听觉遮蔽（quality.register_collision 的审计即为此设）。

运行：python compositions/zhongming.py   （产出 artifacts/zhongming/）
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
import zhan_v7 as Z7                                   # noqa: E402  复用谱面文本工具

FORM = "symphony-zhongming"

# 簇的移根循环（级数 0=宫 3=徵 4=羽 …）：每 4 小节换一次根，簇跟和声走
_DEG_CYCLE = (0, 3, 4, 1, 0, 4, 3, 0)

# 声部 → 簇层分配（0=底层宫 … 4=顶层角）。木管和声在顶两层——高于铜管。
_CLUSTER_SEAT: dict[str, int] = {
    "cb": 0, "tba": 0, "cfg": 0, "fg4": 0,
    "vc": 1, "fg3": 1, "bcl": 1,
    "va": 2, "fg2": 2, "fg1": 2,
    "hn1": 2, "hn2": 3, "hn3": 3, "hn4": 3,
    "vn2": 3, "cl3": 4, "cl4": 4, "ob3": 4, "ob4": 4,
    "fl3": 4, "fl4": 4,
}
_PIPA_SEAT = {"vc": 0, "va": 1, "vn2": 2, "hp": 2, "mar": 1, "cel": 2}
# 木管和声座位（簇层 +12 八度抬升的集合）
_WW_HARMONY = {"cl3", "cl4", "ob3", "ob4", "fl3", "fl4"}


def _mv_meta(plan):
    """乐章 → (tonic, mode)。build_plan 的 movement_meta: (idx, label, start, key, time, tempo)"""
    out = {}
    for idx, _label, _start, key, _time, _tempo in plan.movement_meta:
        t, m = key.split()
        out[idx] = (t, m)
    return out


def _attrs_of(seg: str) -> str:
    """保留该小节的力度/表情记号（dyn=… expr=…），时值由调用方给。"""
    head = seg.splitlines()[0].strip() if seg.strip() else ""
    toks = [t for t in head.split() if re.match(r"^(dyn=|expr=)", t)]
    return (" " + " ".join(toks)) if toks else ""


def bells_projection(plan, fills) -> dict:
    """编钟投影后处理：I 全乐章簇块化；II 的 Pipa 段琵琶和弦分解。返回统计。"""
    meta = _mv_meta(plan)
    stat = {"cluster_bars": 0, "pipa_bars": 0, "snapped": 0}
    for b in plan.blocks:
        tonic, mode = meta[b.movement]
        row = CL.penta_row(tonic, mode)
        for p in plan.parts:
            if p.id not in fills or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            changed = False
            for bi, seg in enumerate(segs):
                if not seg.strip() or seg.strip().startswith("R"):
                    continue
                gbar = b.start_bar + bi
                if b.movement == 1:
                    # —— I：簇块。铜管/木管旋律 = 领奏层照常，其余按座位入簇 ——
                    if p.id in _CLUSTER_SEAT:
                        deg = _DEG_CYCLE[(gbar // 4) % len(_DEG_CYCLE)]
                        root_pc = row[deg]
                        cl = CL.cluster_on(root_pc, row, 36 + (gbar % 2) * 12,
                                           n=5)
                        midi = cl[_CLUSTER_SEAT[p.id] % len(cl)]
                        # 木管和声整体抬八度——高于铜管簇层，避 Piston 遮蔽
                        if p.id in _WW_HARMONY:
                            midi += 12
                        segs[bi] = f"{Z7._midi_to_name(midi)} d=1{(_attrs_of(seg))}"
                        changed = True
                        stat["cluster_bars"] += 1
                    elif p.role == "melody":
                        segs[bi] = _snap_bar(seg, row)
                        changed = True
                        stat["snapped"] += 1
                elif b.movement == 2 and p.id == "bcl" and b.section != "Pipa":
                    # —— II：低音单簧管做五声踏板（不动则无方向性平行）——
                    deg = _DEG_CYCLE[(gbar // 4) % len(_DEG_CYCLE)]
                    midi = CL.nearest_in_pcs(46 + row[deg], row)
                    segs[bi] = f"{Z7._midi_to_name(midi)} d=1{(_attrs_of(seg))}"
                    changed = True
                elif b.movement == 2 and b.section == "Pipa" and p.id in _PIPA_SEAT:
                    # —— II Pipa 段：琵琶和弦分解 root(+2)d1 → +7 → +9 ——
                    deg = _DEG_CYCLE[(gbar // 2) % len(_DEG_CYCLE)]
                    r = CL.nearest_in_pcs(48 + row[deg] + (gbar % 2) * 12, row)
                    c = CL.pipa_chord(r)
                    segs[bi] = (f"{Z7._midi_to_name(c[0])} d=2 dyn=p\n"
                                f"{Z7._midi_to_name(c[1])} d=1\n"
                                f"{Z7._midi_to_name(c[2])} d=1")
                    changed = True
                    stat["pipa_bars"] += 1
            if changed:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return stat


def _snap_bar(seg: str, row: list[int]) -> str:
    """旋律小节：音高吸附到五声 pc（保时值/力度/装饰记号）。"""
    lines = []
    for ln in seg.splitlines():
        s = ln.strip()
        if not s or s.startswith("R"):
            lines.append(ln)
            continue
        toks = s.split()
        m = re.match(r"^([A-G][#b]?)(\d)$", toks[0].split("+")[0])
        if m:
            midi = I.name_to_midi(toks[0])
            if midi is not None:
                toks[0] = Z7._midi_to_name(CL.nearest_in_pcs(midi, row))
        lines.append(" ".join(toks))
    return "\n".join(lines)


def _deparallel(plan, fills, pair=("bcl", "cb")) -> int:
    """去平行：II 乐章里 pair 两声部若同向保持纯五/纯八（含同度），把上方
    声部吸附到低一档五声 pc（对位第一戒；cluster.py nearest_in_pcs）。"""
    from scoreir import cluster as _CL
    meta = _mv_meta(plan)
    fixed = 0
    for b in plan.blocks:
        if b.movement != 2 or b.section == "Pipa":
            continue
        tonic, mode = meta[b.movement]
        row = _CL.penta_row(tonic, mode)
        fa = fills.get(pair[0], {}).get(b.index)
        fb = fills.get(pair[1], {}).get(b.index)
        if not fa or not fb:
            continue
        sa = Z7._bar_segments(fa)
        sb = Z7._bar_segments(fb)
        n = min(len(sa), len(sb))
        for i in range(1, n):
            pa, pb = _first_midi(sa[i - 1]), _first_midi(sb[i - 1])
            ca, cb2 = _first_midi(sa[i]), _first_midi(sb[i])
            if None in (pa, pb, ca, cb2):
                continue
            da, db = ca - pa, cb2 - pb
            if da == 0 or db == 0 or (da > 0) != (db > 0):
                continue
            iv = abs(ca - cb2) % 12
            if iv in (0, 7) and abs(pa - pb) % 12 == iv:
                new = _CL.nearest_in_pcs(ca - 1, row)
                if new >= ca:
                    new = ca - 1
                sa[i] = _swap_first(sa[i], new)
                fixed += 1
        fills[pair[0]][b.index] = Z7._join_bars(sa)
    return fixed


def _first_midi(seg: str):
    for ln in seg.splitlines():
        s = ln.strip()
        if not s or s.startswith("R"):
            continue
        m = re.match(r"^([A-G][#b]?)(\d)$", s.split()[0].split("+")[0])
        if m:
            return I.name_to_midi(s.split()[0].split("+")[0])
    return None


def _swap_first(seg: str, new_midi: int) -> str:
    lines = seg.splitlines()
    for k, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("R"):
            continue
        toks = s.split()
        toks[0] = Z7._midi_to_name(new_midi)
        lines[k] = " ".join(toks)
        break
    return "\n".join(lines)


def compose_zhongming(out_dir="artifacts/zhongming", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "symphony-zhongming-bells", "第一乐章 · 铸钟",
                   "D", "gong", 300, "4/4", "♩=54",
                   density="sparse", texture="sparse"),
        W.Movement(2, "symphony-zhongming-flow", "第二乐章 · 鸣钟",
                   "A", "zhi", 400, "4/4", "♩=84",
                   density="normal", texture="normal"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=700)
    plan.title = "编钟·华夏"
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

    proj = bells_projection(plan, fills)
    depar = _deparallel(plan, fills)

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
        "title": "编钟·华夏 (E)",
        "form_spec": FORM,
        "tonality": "I: D gong -> II: A zhi (progressive, require_return=False)",
        "bars_per_movement": [c for _, c in plan.form_sections],
        "projection": proj, "deparallel_fixed": depar,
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
    r = compose_zhongming()
    print("ZHONGMING build=%.1fs defects=%d proj=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["projection"],
        r["bars_per_movement"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/zhongming/report.json")
