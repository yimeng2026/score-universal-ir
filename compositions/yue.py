# -*- coding: utf-8 -*-
"""《岳》D —— 独奏小提琴 × 乐队的单乐章对话体协奏曲（提案 v1 §D）。

立意
----
岳者，山之尊者。独奏（vn1）与乐队不是"伴奏关系"，是**对话**：
  * SoloEntry：独奏先开口（乐队退后陪衬）；
  * Dialogue：4 小节轮替——独奏一句、乐队一句（对话不是齐奏）；
  * Cadenza：独奏独白 50 小节（乐队全休止；density 豁免段的体裁理由）；
  * Return：乐队重新进入（带着华彩里长出的新材料回应独奏）；
  * Climax：两方齐声——对话达成一致；Coda 余音入谷。

调性：C 宫（岳的静穆）。运行：python compositions/yue.py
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

FORM = "symphony-yue"
SOLO = "vn1"
# 对话陪衬：独奏开口时留在台上的声部（低音地基 + 竖琴点染）
SOLO_PAD = ("cb", "cfg", "vc", "hp")


def dialogue_shape(plan, fills) -> dict:
    """对话体后处理：轮替 / 华彩独白 / 独奏先开口。"""
    stat = {"dialogue_swap": 0, "cadenza_muted": 0, "solo_bars": 0}
    fam = {p.id: (p.family or "") for p in plan.parts}
    for b in plan.blocks:
        if b.section == "Cadenza":
            # 独白：除独奏外全休止
            for p in plan.parts:
                if p.id == SOLO or p.id not in fills or b.index not in fills[p.id]:
                    continue
                segs = Z7._bar_segments(fills[p.id][b.index])
                for bi, seg in enumerate(segs):
                    if seg.strip() and not seg.strip().startswith("R"):
                        segs[bi] = "R d=1"
                        stat["cadenza_muted"] += 1
                fills[p.id][b.index] = Z7._join_bars(segs)
        elif b.section == "Dialogue":
            # 竞奏（气口工程 v2）：非对称轮替 5/3/4/7/2/6/4/3 小节组 +
            # 每组末小节**双方重叠**（交接无真空）+ 组首 hairpin=cresc、
            # 末小节 hairpin=stop——把"乒乓球"改成有呼吸的对话。
            GROUPS = (5, 3, 4, 7, 2, 6, 4, 3)
            cyc = sum(GROUPS)                       # 34 小节一循环
            def side_of(gbar):
                """返回 (独奏侧?, 组内位置, 是否组末/重叠小节)。"""
                p = gbar % cyc
                for gi, glen in enumerate(GROUPS):
                    if p < glen:
                        return (gi % 2 == 0), p, p == glen - 1, p == 0
                    p -= glen
                return True, 0, False, True
            for p in plan.parts:
                if p.id not in fills or b.index not in fills[p.id]:
                    continue
                segs = Z7._bar_segments(fills[p.id][b.index])
                ch = False
                for bi, seg in enumerate(segs):
                    if not seg.strip():
                        continue
                    gbar = b.start_bar + bi
                    solo_side, _pos, is_last, is_first = side_of(gbar)
                    is_solo_part = (p.id == SOLO or p.id in SOLO_PAD)
                    if seg.strip().startswith("R"):
                        continue
                    # 重叠小节双方都保留；否则非本侧静音
                    if not is_last and (solo_side != is_solo_part):
                        segs[bi] = "R d=1"
                        ch = True
                        stat["dialogue_swap"] += 1
                        continue
                    # hairpin 桥接：组首渐起、组末收束
                    if is_first or is_last:
                        hp = "cresc" if is_first else "stop"
                        lines = segs[bi].splitlines()
                        for k2, ln in enumerate(lines):
                            s = ln.strip()
                            if s and not s.startswith("R"):
                                if "hairpin=" not in s:
                                    lines[k2] = s + f" hairpin={hp}"
                                ch = True
                                break
                        segs[bi] = "\n".join(lines)
                if ch:
                    fills[p.id][b.index] = Z7._join_bars(segs)
        elif b.section == "SoloEntry":
            # 独奏先开口：重铜管在 SoloEntry 前半段退后
            for p in plan.parts:
                if p.id in ("tp1", "tp2", "tp3", "tp4", "tbn1", "tbn2", "tbn3",
                            "tba", "sd", "bd", "cym", "tam") \
                        and p.id in fills and b.index in fills[p.id]:
                    segs = Z7._bar_segments(fills[p.id][b.index])
                    for bi, seg in enumerate(segs):
                        if not seg.strip():
                            continue
                        gbar = b.start_bar + bi
                        if gbar - b.start_bar < b.bars // 2 and \
                                not seg.strip().startswith("R"):
                            segs[bi] = "R d=1"
                            stat["solo_bars"] += 1
                    fills[p.id][b.index] = Z7._join_bars(segs)
    return stat


def compose_yue(out_dir="artifacts/yue", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "concerto-yue", "岳（单乐章）", "C", "gong", 620,
                   "4/4", "♩=76", density="normal", texture="normal"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=620)
    plan.title = "岳"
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

    shape = dialogue_shape(plan, fills)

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
        "title": "岳 (D)",
        "form_spec": FORM,
        "tonality": "C gong",
        "solo": "violin (vn1)",
        "bars": [c for _, c in plan.form_sections],
        "dialogue_shape": shape,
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
    r = compose_yue()
    print("YUE build=%.1fs defects=%d shape=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["dialogue_shape"],
        r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/yue/report.json")
