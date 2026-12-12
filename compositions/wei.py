# -*- coding: utf-8 -*-
"""《微》XV —— 微分音交响诗（范式采样终点：四分之一音空间）。

谱面：D 宫五声 + 商/羽位的四分之一音倾斜（Cs = 四分之一升、Ff = 四分
之一降）——五声基因向音程内部延伸（微音程是音高的"呼吸"）。
音频：**自研加法合成**直接从谱面事件生成（MS4.7.8 实证不播放
quarter-sharp——基频量化回落，故绕开 MuseScore 渲染层）。
结构：微场（分部长音+微差拍）→ 微旋律 → 干涉场（50 音分对峙）→ 回归。
运行：python compositions/wei.py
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
from scoreir import instruments as I                   # noqa: E402
import zhan_v7 as Z7                                   # noqa: E402

FORM = "symphony-wei"
MV_TONIC, MV_MODE = "D", "gong"
# 微倾斜表：商位(C?—即 E)四分之一升、羽位(B)四分之一降 → 微音程在五声内部
MICRO_MAP = {"E5": "Es5", "E4": "Es4", "B4": "Bf4", "B5": "Bf5",
             "B3": "Bf3", "E6": "Es6"}


def micro_inflect(plan, fills) -> dict:
    """微分音后处理：Field/Melody/Interference 段对指定声部施加微倾斜。"""
    stat = {"inflected": 0, "plain": 0}
    inflect_parts = {"Field": ("vn1", "vn2", "va"),
                     "Melody": ("vn1", "fl1", "ob1"),
                     "Interference": ("vn1", "vn2", "fl1", "cl1")}
    for b in plan.blocks:
        parts = inflect_parts.get(b.section)
        if parts is None:
            continue
        for p in plan.parts:
            if p.id not in parts or p.id not in fills \
                    or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            ch = False
            for bi, seg in enumerate(segs):
                if not seg.strip() or seg.strip().startswith("R"):
                    continue
                out = []
                for ln in seg.splitlines():
                    s = ln.strip()
                    if not s or s.startswith("R"):
                        out.append(ln)
                        continue
                    toks = s.split()
                    for k, t in enumerate(toks):
                        if t in MICRO_MAP:
                            toks[k] = MICRO_MAP[t]
                            stat["inflected"] += 1
                    out.append(" ".join(toks))
                segs[bi] = "\n".join(out)
                ch = True
            if ch:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return stat


def compose_wei(out_dir="artifacts/wei", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "poem-micro", "微（单乐章微分音）", MV_TONIC, MV_MODE,
                   520, "4/4", "♩=66", density="sparse", texture="sparse"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=520,
                        orch_profile="default")
    plan.title = "微"
    grids = {b.index: G.grid_for(b.time, "sparse") for b in plan.blocks}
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

    inf = micro_inflect(plan, fills)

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
        "title": "微 (XV)",
        "form_spec": FORM,
        "tonality": f"{MV_TONIC} {MV_MODE}（+四分之一音倾斜：Es/Bf 微音程）",
        "bars": [c for _, c in plan.form_sections],
        "micro_inflect": inf,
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
    r = compose_wei()
    print("WEI build=%.1fs defects=%d inflect=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["micro_inflect"],
        r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/wei/report.json")
