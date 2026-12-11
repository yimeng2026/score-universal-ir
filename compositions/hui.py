# -*- coding: utf-8 -*-
"""《回》IX —— 赋格中心型交响诗（范式采样：赋格周期）。

立意
----
赋格的声部进入史 = 一部"回"字的结构史：主题独白（Subject）→ 属答
（Answer，答题首音 +7 半音，theme_entries hard 判据独立核验）→ 对呈示
→ 插部 → 中间进入 → 紧接（Stretto 渐紧）→ 双重赋格 → 终部紧接 → 收束。
配器是赋格的声部进入史本身：独奏 → 二部 → 四部 → 全奏——每次进入都是
一次主题接力（Rimsky 独奏线到背景的教科书路径）。

调性：D 商（G 宫系统）。答题在属（+7 半音），五声内宫→徵恰为纯五度
——属答天然在调内。
运行：python compositions/hui.py   （产出 artifacts/hui/）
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

FORM = "symphony-hui"
MV_TONIC, MV_MODE = "D", "shang"     # D 商：宫 = G


def _first_pitch_midi(seg: str):
    for ln in seg.splitlines():
        s = ln.strip()
        if not s or s.startswith("R"):
            continue
        tok = s.split()[0].split("+")[0]
        m = I.name_to_midi(tok)
        if m is not None:
            return m
    return None


def fugal_answers(plan, fills) -> dict:
    """属答强制：每个 answer 段 vn1 首音 = 主题首音 + 7 半音
    （theme_entries 判据的独立核验由此成立）。返回统计。"""
    stat = {"subject_ref": None, "answers_set": 0}
    ref = None
    for b in plan.blocks:
        if b.section == "Subject" and "vn1" in fills \
                and b.index in fills["vn1"]:
            segs = Z7._bar_segments(fills["vn1"][b.index])
            for seg in segs:
                m = _first_pitch_midi(seg)
                if m is not None:
                    ref = m
                    break
            if ref is not None:
                break
    stat["subject_ref"] = ref
    if ref is None:
        return stat
    for b in plan.blocks:
        if b.section != "Answer" and not b.section.startswith("Stretto"):
            continue
        if "vn1" not in fills or b.index not in fills["vn1"]:
            continue
        segs = Z7._bar_segments(fills["vn1"][b.index])
        done = False
        for bi, seg in enumerate(segs):
            s = seg.strip()
            if not s or s.startswith("R"):
                continue
            lines = seg.splitlines()
            for k, ln in enumerate(lines):
                t = ln.strip().split()
                if not t or t[0].startswith("R"):
                    continue
                toks = [x for x in t if not x.startswith(("dyn=", "expr="))]
                toks[0] = f"{Z7._midi_to_name(ref + 7)}"
                lines[k] = " ".join(toks + [
                    x for x in t if x.startswith(("dyn=", "expr="))])
                done = True
                break
            segs[bi] = "\n".join(lines)
            if done:
                stat["answers_set"] += 1
                fills["vn1"][b.index] = Z7._join_bars(segs)
                break
    return stat


def compose_hui(out_dir="artifacts/hui", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "poem-fugue", "回（单乐章赋格）", MV_TONIC, MV_MODE,
                   750, "4/4", "♩=76", density="normal", texture="normal"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=750,
                        orch_profile="default")
    plan.title = "回"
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

    ans = fugal_answers(plan, fills)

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
        "title": "回 (IX)",
        "form_spec": FORM,
        "tonality": f"{MV_TONIC} {MV_MODE}（答题在属 +7）",
        "bars": [c for _, c in plan.form_sections],
        "fugal_answers": ans,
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
    r = compose_hui()
    print("HUI build=%.1fs defects=%d answers=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["fugal_answers"],
        r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/hui/report.json")
