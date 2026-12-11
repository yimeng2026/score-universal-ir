# -*- coding: utf-8 -*-
"""《衍》VIII —— 恰空交响诗（范式采样的缺型：变奏周期）。

立意
----
八小节五声低音主题 × 八次变奏，3/4 帕萨卡利亚步速。低音骨架**逐变奏
保持**（variation_bass hard 判据首次实战——判据与体裁互证）；配器按
轮转式加厚（R4 rotational form：Theme 独奏 5 人 → Var6 全奏 → Var7
骤减回归独奏 → Var8/Finale 全奏收束——"骤减回归"是 Rimsky 音色轮换
的戏剧用法）。

可证伪点：variation_bass 若在各变奏段报缺陷，说明低音保持失败；
figure_persistence 观察主题节奏型的贯穿度。
运行：python compositions/yan.py   （产出 artifacts/yan/）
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
import zhan_v7 as Z7                                   # noqa: E402  谱面文本工具

FORM = "symphony-yan"
MV_TONIC, MV_MODE = "A", "yu"        # A 羽（恰空的暗色调）

# 八小节低音主题（A 羽五声内：A B C# E F#），3/4 全音符步进
OSTINATO = ["A2", "E2", "B2", "C#3", "E2", "A2", "F#2", "E2"]
BASS_IDS = ("cb", "cfg", "fg4", "tba", "vc")
# 力度弧：pp → fff（恰空的能量生长），Var7 骤减回归 pp（轮转戏剧）
DYN_BY_SECTION = {
    "Theme": "pp", "Var1": "p", "Var2": "mp", "Var3": "mp",
    "Var4": "mf", "Var5": "f", "Var6": "ff", "Var7": "pp",
    "Var8": "fff", "Finale": "ff",
}


def _set_dyn(seg: str, new_dyn: str) -> str:
    lines = []
    for ln in seg.splitlines():
        s = ln.strip()
        if not s:
            lines.append(ln)
            continue
        toks = [t for t in s.split() if not t.startswith("dyn=")]
        lines.append(" ".join(toks) + f" dyn={new_dyn}")
    return "\n".join(lines)


def ostinato_lock(plan, fills) -> int:
    """低音锁定：所有变奏段的低音声部重写为同一八小节主题（恰空契约）。"""
    n = 0
    for b in plan.blocks:
        for pid in BASS_IDS:
            if pid not in fills or b.index not in fills[pid]:
                continue
            segs = Z7._bar_segments(fills[pid][b.index])
            for bi, seg in enumerate(segs):
                if not seg.strip():
                    continue
                gbar = b.start_bar + bi
                note = OSTINATO[gbar % 8]
                attrs = _attrs_of(seg)
                segs[bi] = f"{note} d=1{attrs}"
                n += 1
            fills[pid][b.index] = Z7._join_bars(segs)
    return n


def _attrs_of(seg: str) -> str:
    head = seg.splitlines()[0].strip() if seg.strip() else ""
    toks = [t for t in head.split() if t.startswith(("dyn=", "expr="))]
    return (" " + " ".join(toks)) if toks else ""


def dyn_arc(plan, fills) -> int:
    """恰空能量弧：逐变奏力度阶梯（Var7 骤减回归 pp）。"""
    n = 0
    for b in plan.blocks:
        want = DYN_BY_SECTION.get(b.section)
        if not want:
            continue
        for p in plan.parts:
            if p.family == "percussion" or p.id not in fills \
                    or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            ch = False
            for bi, seg in enumerate(segs):
                if seg.strip() and not seg.strip().startswith("R"):
                    segs[bi] = _set_dyn(segs[bi], want)
                    ch = True
                    n += 1
            if ch:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return n


def compose_yan(out_dir="artifacts/yan", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "poem-chaconne", "衍（单乐章恰空）", MV_TONIC, MV_MODE,
                   820, "3/4", "♩=84", density="normal", texture="normal"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=820,
                        orch_profile="default")
    plan.title = "衍"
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

    locked = ostinato_lock(plan, fills)
    arc = dyn_arc(plan, fills)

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
        "title": "衍 (VIII)",
        "form_spec": FORM,
        "tonality": f"{MV_TONIC} {MV_MODE}（恰空低音 × 8 变奏）",
        "bars": [c for _, c in plan.form_sections],
        "ostinato_locked_bars": locked, "dyn_arc_bars": arc,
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
    r = compose_yan()
    print("YAN build=%.1fs defects=%d locked=%d arc=%d bars=%s" % (
        r["build_seconds"], r["defects_final"], r["ostinato_locked_bars"],
        r["dyn_arc_bars"], r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/yan/report.json")
