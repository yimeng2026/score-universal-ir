# -*- coding: utf-8 -*-
"""《辩》XIII —— 双协奏曲（vn1 × vc 两个独奏主体，乐队为裁判）。

立意
----
竞、对、和三段主体戏剧：
  SoloA 甲说（vn1 近场，乐队退后）/ SoloB 乙说（vc 近场，vn1 休止）；
  Duel 竞：逐 4 小节接龙（一个说时另一个必须停）；
  Debate 对：逐 2 小节快辩（问答加密）；
  Union 和：双独奏八度齐奏合题，乐队全奏背书。
调性：G 宫（与其余作品的 D/C 均拉开）。
运行：python compositions/bian.py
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

FORM = "symphony-bian"
S1, S2 = "vn1", "vc"
PAD = ("cb", "cfg", "timp", "hp")
DYN = {"Rit0": "f", "SoloA": "mp", "SoloB": "mp", "Duel": "mf",
       "Rit1": "f", "Debate": "mf", "Union": "fff", "CodaDue": "ff"}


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


def duel_shape(plan, fills) -> dict:
    """双独奏戏剧后处理（气口工程 v2：非对称轮替+重叠交接+hairpin桥接）。"""
    stat = {"soloA": 0, "soloB": 0, "duel": 0, "debate": 0, "union": 0}
    # 竞：非对称组（对话的长短句）；辩：2/3 交替快辩
    DUEL_G = (5, 3, 4, 6, 2, 5, 3, 4)
    DUEL_C = sum(DUEL_G)
    DEB_G = (3, 2, 2, 3)
    DEB_C = sum(DEB_G)

    def side(gbar, groups, cyc):
        p = gbar % cyc
        for gi, glen in enumerate(groups):
            if p < glen:
                return (gi % 2 == 0), p == glen - 1, p == 0
            p -= glen
        return True, False, True

    for b in plan.blocks:
        sec = b.section
        for p in plan.parts:
            if p.id not in fills or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            ch = False
            for bi, seg in enumerate(segs):
                if not seg.strip():
                    continue
                gbar = b.start_bar + bi
                sounding = not seg.strip().startswith("R")
                if sec == "SoloA":
                    # 甲说：乐队退后，vn1 独白
                    if sounding and p.id not in (S1,) + PAD:
                        segs[bi] = "R d=1"; ch = True; stat["soloA"] += 1
                elif sec == "SoloB":
                    # 乙说：vc 独白，vn1 停
                    if sounding and p.id not in (S2,) + PAD:
                        segs[bi] = "R d=1"; ch = True; stat["soloB"] += 1
                elif sec == "Duel":
                    # 非对称接龙 + 组末重叠（交接无真空）+ hairpin
                    if not sounding:
                        continue
                    me_side, is_last, is_first = side(gbar, DUEL_G, DUEL_C)
                    is_solo_side = (p.id == S1) if me_side else (p.id == S2)
                    is_me = (p.id in (S1, S2)) and is_solo_side
                    if p.id in (S1, S2):
                        if not is_me and not is_last:
                            segs[bi] = "R d=1"; ch = True; stat["duel"] += 1
                            continue
                    elif p.id not in PAD:
                        segs[bi] = "R d=1"; ch = True; stat["duel"] += 1
                        continue
                    if is_first or is_last:
                        hp = "cresc" if is_first else "stop"
                        lines = segs[bi].splitlines()
                        for k2, ln in enumerate(lines):
                            s = ln.strip()
                            if s and not s.startswith("R") and "hairpin=" not in s:
                                lines[k2] = s + f" hairpin={hp}"
                                ch = True
                                break
                        segs[bi] = "\n".join(lines)
                elif sec == "Debate":
                    # 2/3 交替快辩
                    if not sounding:
                        continue
                    me_side, is_last, is_first = side(gbar, DEB_G, DEB_C)
                    is_solo_side = (p.id == S1) if me_side else (p.id == S2)
                    if p.id in (S1, S2) and not is_solo_side and not is_last:
                        segs[bi] = "R d=1"; ch = True; stat["debate"] += 1
                    elif p.id not in (S1, S2) and p.id not in PAD:
                        segs[bi] = "R d=1"; ch = True; stat["debate"] += 1
                elif sec == "Union":
                    # 八度合题：vc 抬八度贴 vn1
                    if p.id == S2 and sounding:
                        segs[bi] = _oct_up(seg)
                        ch = True
                    if p.id in (S1, S2):
                        stat["union"] += 1
                # 力度面
                if sounding and p.family != "percussion":
                    want = DYN.get(sec)
                    if want:
                        segs[bi] = _set_dyn(segs[bi], want)
                        ch = True
            if ch:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return stat


def _oct_up(seg: str) -> str:
    import re
    from scoreir import instruments as I
    lines = []
    for ln in seg.splitlines():
        s = ln.strip()
        if not s or s.startswith("R"):
            lines.append(ln)
            continue
        toks = s.split()
        m = re.match(r"^([A-G][#b]?)(\d)((?:\+.*)?)$", toks[0])
        if m:
            toks[0] = f"{m.group(1)}{min(7, int(m.group(2)) + 1)}{m.group(3)}"
        lines.append(" ".join(toks))
    return "\n".join(lines)


def compose_bian(out_dir="artifacts/bian", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "concerto-due", "辩（单乐章双协奏）", "G", "gong",
                   650, "4/4", "♩=84", density="normal", texture="normal"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=650,
                        orch_profile="default")
    plan.title = "辩"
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

    shape = duel_shape(plan, fills)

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
        "title": "辩 (XIII)",
        "form_spec": FORM,
        "tonality": "G gong（vn1 × vc 双协奏）",
        "bars": [c for _, c in plan.form_sections],
        "duel_shape": shape,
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
    r = compose_bian()
    print("BIAN build=%.1fs defects=%d shape=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["duel_shape"], r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
