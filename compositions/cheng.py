# -*- coding: utf-8 -*-
"""《承》—— 第七部：一部作品内的音乐史（PARADIGM-OF-NATURAL-GROWTH §五契约）。

五节五范式（1800 小节）：
  I  缘起（共性写作）   D 宫   回环范式、功能骨架
  II 流播（民族乐派）   G 徵   宫位轮换 + 色偏配器
  III 凝晶（音色音响）  E 角   五声簇块状（编钟座位制）+ 方向悬置
  IV 归简（套曲节制）   B 羽   四段小编制轮转（movement_forces 契约）
  V  对话（对话体）     D 宫   独奏与乐队轮替达成一致——螺旋闭合
                        （与 I 同名 D 宫，音色世界全然不同）

可证伪验证点：五节的判据告警分布应各不相同——否则"范式可判定"失败。
运行：python compositions/cheng.py   （产出 artifacts/cheng/）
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

FORM = "symphony-cheng"
SOLO = "vn1"
SOLO_PAD = ("cb", "cfg", "vc", "hp")

# 节内力度弧：生长的张力（凝晶内敛、对话最强）
DYN_BY_MV = {1: "mf", 2: "f", 3: "mp", 4: "p", 5: "ff"}
# 外部评审 P1：IV 归简（13:00-20:00 低谷）需内部推进——四段 pp→mf 阶梯；
# V 对话（20:00-25:00 过渡）需导向高潮——mf→f→fff→ff 蓄势阶梯
CHENG_DYN_BY_SECTION = {
    4: {"guijian.a": "pp", "guijian.b": "p", "guijian.c": "mp",
        "guijian.d": "mf"},
    5: {"duihua.a": "mf", "duihua.b": "f", "duihua.c": "fff",
        "duihua.d": "ff"},
}


def _octave_up(seg: str) -> str:
    """旋律小节整体抬八度（保留记号）。"""
    lines = []
    for ln in seg.splitlines():
        s = ln.strip()
        if not s or s.startswith("R"):
            lines.append(ln)
            continue
        toks = []
        for t in s.split():
            m = re.match(r"^([A-G][#b]?)(\d)((?:\+\d+)?(?:\+.*)?)$", t)
            if m:
                toks.append(f"{m.group(1)}{min(7, int(m.group(2)) + 1)}{m.group(3)}")
            else:
                toks.append(t)
        lines.append(" ".join(toks))
    return "\n".join(lines)
# III 凝晶：簇座位（编钟同款）
_CLUSTER_SEAT = {
    "cb": 0, "tba": 0, "cfg": 0, "fg4": 0,
    "vc": 1, "fg3": 1, "bcl": 1,
    "va": 2, "fg2": 2, "fg1": 2,
    "hn1": 2, "hn2": 3, "hn3": 3, "hn4": 3,
    "vn2": 3, "cl3": 4, "cl4": 4, "ob3": 4, "ob4": 4,
    "fl3": 4, "fl4": 4,
}
_WW_HARMONY = {"cl3", "cl4", "ob3", "ob4", "fl3", "fl4"}
_DEG_CYCLE = (0, 3, 4, 1, 0, 4, 3, 0)


def _mv_meta(plan):
    out = {}
    for idx, _label, _start, key, _time, _tempo in plan.movement_meta:
        t, m = key.split()
        out[idx] = (t, m)
    return out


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


def grow(plan, fills) -> dict:
    """生长后处理：II 色偏 / III 簇晶 / V 轮替对话 / 全程力度弧。"""
    meta = _mv_meta(plan)
    stat = {"dyn_bars": 0, "cluster_bars": 0, "swap_bars": 0}
    for b in plan.blocks:
        tonic, mode = meta[b.movement]
        row = CL.penta_row(tonic, mode)
        want_dyn = None  # v2: 力度改由 CHENG_DYN_BY_SECTION/DYN_BY_MV 逐段给出
        for p in plan.parts:
            if p.id not in fills or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            changed = False
            for bi, seg in enumerate(segs):
                if not seg.strip():
                    continue
                gbar = b.start_bar + bi
                # 力度弧（v2：归简节内阶梯 + 对话节蓄势阶梯）
                want = (CHENG_DYN_BY_SECTION.get(b.movement, {}).get(b.section)
                        or DYN_BY_MV.get(b.movement))
                if want and p.family != "percussion" \
                        and not seg.strip().startswith("R"):
                    segs[bi] = _set_dyn(segs[bi], want)
                    changed = True
                    stat["dyn_bars"] += 1
                # 归简节内部推进：c/d 段旋律音区爬升（叠加阶梯力度）
                if b.movement == 4 and p.id == SOLO \
                        and b.section in ("guijian.c", "guijian.d") \
                        and not seg.strip().startswith("R"):
                    segs[bi] = _octave_up(segs[bi])
                    changed = True
                # III 凝晶：五声簇块状
                if b.movement == 3 and p.id in _CLUSTER_SEAT \
                        and not seg.strip().startswith("R"):
                    deg = _DEG_CYCLE[(gbar // 4) % len(_DEG_CYCLE)]
                    cl = CL.cluster_on(row[deg], row, 34 + (gbar % 2) * 12, n=5)
                    midi = cl[_CLUSTER_SEAT[p.id] % len(cl)]
                    if p.id in _WW_HARMONY:
                        midi += 12
                    segs[bi] = f"{Z7._midi_to_name(midi)} d=1"
                    changed = True
                    stat["cluster_bars"] += 1
                # V 对话：4 小节轮替（独奏组 vs 乐队）
                if b.movement == 5 and not seg.strip().startswith("R"):
                    solo_side = (p.id == SOLO or p.id in SOLO_PAD)
                    group_solo = ((gbar // 4) % 2 == 0)
                    if group_solo != solo_side:
                        segs[bi] = "R d=1"
                        changed = True
                        stat["swap_bars"] += 1
            if changed:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return stat


def compose_cheng(out_dir="artifacts/cheng", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    rows = [
        ("yuan", "缘起", "D", "gong", 400, "4/4", "♩=72", "normal"),
        ("liubo", "流播", "G", "zhi", 400, "4/4", "♩=88", "normal"),
        ("ning", "凝晶", "E", "jue", 340, "3/2", "♩=46", "sparse"),
        ("guijian", "归简", "B", "yu", 360, "6/8", "♩=58", "sparse"),
        ("duihua", "对话", "D", "gong", 300, "4/4", "♩=80", "normal"),
    ]
    movements = tuple(
        W.Movement(i + 1, f"cheng-{tag}", f"承·{name}", tonic, mode, bars,
                   time, tempo, density=d, texture=d)
        for i, (tag, name, tonic, mode, bars, time, tempo, d) in
        enumerate(rows))
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=1800)
    plan.title = "承"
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

    shape = grow(plan, fills)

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
    # 可证伪验证点：分节告警分布
    per_stage: dict[str, dict] = {}
    from collections import Counter
    for i, (tag, name, *_rest) in enumerate(
            [("yuan", "缘起"), ("liubo", "流播"), ("ning", "凝晶"),
             ("guijian", "归简"), ("duihua", "对话")], start=1):
        rep_i = SO_AUDIT(tag, i, plan, fixed_text)
        per_stage[f"{i}.{name}"] = dict(Counter(
            d["code"].split(".")[-1] for d in rep_i))
    report = {
        "title": "承 (VII)",
        "form_spec": FORM,
        "tonality": "D宫→G徵→E角→B羽→D宫（螺旋闭合）",
        "bars_per_movement": [c for _, c in plan.form_sections],
        "growth": shape,
        "per_stage_warns": per_stage,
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


def SO_AUDIT(tag, mv, plan, text):
    """切出该节的小节范围做独立审计（验证告警分布差异）。"""
    import io, sys as _sys
    from scoreir import structure_orch as SO
    start = next(b.start_bar for b in plan.blocks if b.movement == mv)
    end = max(b.end_bar for b in plan.blocks if b.movement == mv)
    # 只取该节文本（按小节切割整谱太重，改用子谱：头 + 该节小节段）
    lines = text.splitlines()
    head, body, cur = [], [], 0
    in_bar = False
    buf = []
    for ln in lines:
        if ln.startswith("#"):
            head.append(ln)
            continue
        if ln.strip() == "|":
            cur += 1
            if start <= cur - 1 < end:
                body.extend(buf + ["|"])
            buf = []
            continue
        buf.append(ln)
    sub = "\n".join(head + body)
    rep = SO.audit(sub, spec=f"cheng-{tag}")
    return [d for d in rep["defects"] if d.get("level") == "warn"]


if __name__ == "__main__":
    r = compose_cheng()
    print("CHENG build=%.1fs defects=%d growth=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["growth"],
        r["bars_per_movement"]))
    print("per_stage:", json.dumps(r["per_stage_warns"], ensure_ascii=False))
    print("aest:", json.dumps(r["aesthetics"]))
