# -*- coding: utf-8 -*-
"""《丝路行》B —— 五乐章混合拍号（提案 v1 §B），异域色彩 + 五声簇/琵琶融入。

立意
----
「一路换马不换缰」：五乐章五种宫位（D 宫 → A 羽 → F# 徵 → E 角 → D 宫）、
五种拍号（4/4 / 6/8 / 7/8 / 3/2 / 12/8），终回主调。异域色彩不靠半音堆砌，
走**同均三宫**的调式宫位变换（五声语汇内的西域感——专业纪律）。

技法融入（文献轮 v2 的 R3）
--------------------------
  II 龟兹乐舞：**琵琶和弦**（root+空五度+大二度）分解点染——琵琶正是龟兹
    乐舞的核心乐器，色彩叠置与乐舞段天然同源；
  IV 敦煌壁画：**五声簇垂直投影**（编钟同款座位制）——壁画的矿物色块
    就是块状簇和声的视觉原型。

密度阈值按拍号放宽（7/8 每小节先天少一拍）。无合唱。
运行：python compositions/silkroad.py   （产出 artifacts/silkroad/）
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

FORM = "symphony-silkroad"

# 五乐章宫位：I D 宫 → II A 羽 → III F# 徵 → IV E 角 → V D 宫（终回主调）
MOVEMENTS = (
    ("silk-overture", "第一乐章 · 启程", "D", "gong", 300, "4/4", "♩=88",
     "normal", "normal"),
    ("silk-kucha", "第二乐章 · 龟兹乐舞", "A", "yu", 290, "6/8", "♩.=132",
     "dense", "dense"),
    ("silk-desert", "第三乐章 · 大漠驼铃", "F#", "zhi", 290, "7/8", "♩=72",
     "sparse", "sparse"),
    ("silk-dunhuang", "第四乐章 · 敦煌壁画", "E", "jue", 290, "3/2", "♩=48",
     "sparse", "sparse"),
    ("silk-pamir", "第五乐章 · 帕米尔风暴", "D", "gong", 330, "12/8", "♩=144",
     "dense", "dense"),
)

# 琵琶座位（II 龟兹）：分解 root → +7 → +9
_PIPA_SEAT = {"vc": 0, "va": 1, "vn2": 2, "hp": 1, "mar": 2, "cel": 2}
# 簇座位（IV 敦煌，编钟同款）：0=底层宫 … 4=顶层角；木管和声抬八度
_CLUSTER_SEAT = {
    "cb": 0, "tba": 0, "cfg": 0, "fg4": 0,
    "vc": 1, "fg3": 1, "bcl": 1,
    "va": 2, "fg2": 2, "fg1": 2,
    "hn1": 2, "hn2": 3, "hn3": 3, "hn4": 3,
    "vn2": 3, "cl3": 4, "cl4": 4, "ob3": 4, "ob4": 4,
    "fl3": 4, "fl4": 4,
}
_WW_HARMONY = {"cl3", "cl4", "ob3", "ob4", "fl3", "fl4"}
# 龟兹/敦煌的移根循环（0=宫 3=徵 4=羽 …）
_DEG_CYCLE = (0, 3, 4, 1, 0, 4, 3, 0)


def kucha_pipa(plan, fills) -> int:
    """II 乐章 Dance/Whirl/Dance' 段：琵琶和弦分解（6/8：root d=1 ×3）。"""
    fixed = 0
    for b in plan.blocks:
        if b.movement != 2 or b.section not in ("Dance", "Whirl", "Dance'"):
            continue
        for p in plan.parts:
            if p.id not in _PIPA_SEAT or p.id not in fills or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            for bi, seg in enumerate(segs):
                if not seg.strip() or seg.strip().startswith("R"):
                    continue
                gbar = b.start_bar + bi
                tonic, mode = "A", "yu"
                row = CL.penta_row(tonic, mode)
                deg = _DEG_CYCLE[(gbar // 2) % len(_DEG_CYCLE)]
                r = CL.nearest_in_pcs(48 + row[deg] + (gbar % 2) * 12, row)
                c = CL.pipa_chord(r)
                segs[bi] = (f"{Z7._midi_to_name(c[0])} d=1 dyn=p\n"
                            f"{Z7._midi_to_name(c[1])} d=1\n"
                            f"{Z7._midi_to_name(c[2])} d=1")
                fixed += 1
            fills[p.id][b.index] = Z7._join_bars(segs)
    return fixed


def _attrs_of(seg: str) -> str:
    head = seg.splitlines()[0].strip() if seg.strip() else ""
    toks = [t for t in head.split() if t.startswith(("dyn=", "expr="))]
    return (" " + " ".join(toks)) if toks else ""


def dunhuang_cluster(plan, fills) -> dict:
    """IV 乐章 Mural/Mural' 段：五声簇块状（编钟同款，3/2 全小节持续）。"""
    stat = {"cluster_bars": 0, "snapped": 0}
    for b in plan.blocks:
        if b.movement != 4 or b.section not in ("Mural", "Mural'"):
            continue
        for p in plan.parts:
            if p.id not in fills or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            changed = False
            for bi, seg in enumerate(segs):
                if not seg.strip() or seg.strip().startswith("R"):
                    continue
                gbar = b.start_bar + bi
                row = CL.penta_row("E", "jue")
                if p.id in _CLUSTER_SEAT:
                    deg = _DEG_CYCLE[(gbar // 4) % len(_DEG_CYCLE)]
                    cl = CL.cluster_on(row[deg], row, 34 + (gbar % 2) * 12, n=5)
                    midi = cl[_CLUSTER_SEAT[p.id] % len(cl)]
                    if p.id in _WW_HARMONY:
                        midi += 12
                    segs[bi] = f"{Z7._midi_to_name(midi)} d=1{(_attrs_of(seg))}"
                    changed = True
                    stat["cluster_bars"] += 1
                elif p.role == "melody":
                    lines = []
                    for ln in seg.splitlines():
                        s = ln.strip()
                        if not s or s.startswith("R"):
                            lines.append(ln)
                            continue
                        toks = s.split()
                        m = I.name_to_midi(toks[0]) if toks else None
                        if m is not None:
                            toks[0] = Z7._midi_to_name(CL.nearest_in_pcs(m, row))
                        lines.append(" ".join(toks))
                    segs[bi] = "\n".join(lines)
                    changed = True
                    stat["snapped"] += 1
            if changed:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return stat


def mirage_solo(plan, fills) -> int:
    """独奏特写段（外部评审 P2：丝路 8-14 分钟区间加近场独奏）——
    III 大漠的 Mirage（蜃景）段：单簧管独奏近场特写，只留 cb/hp 陪衬。
    蜃景的叙事本就是'荒漠中只有一个声音'。"""
    keep = {"cl1", "cb", "hp"}
    n = 0
    for b in plan.blocks:
        if b.movement != 3 or b.section != "Mirage":
            continue
        for p in plan.parts:
            if p.id not in fills or b.index not in fills[p.id]:
                continue
            if p.id in keep:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            ch = False
            for bi, seg in enumerate(segs):
                if seg.strip() and not seg.strip().startswith("R"):
                    segs[bi] = "R d=1"
                    ch = True
                    n += 1
            if ch:
                fills[p.id][b.index] = Z7._join_bars(segs)
    return n


def compose_silkroad(out_dir="artifacts/silkroad", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = tuple(
        W.Movement(i + 1, f, t, tonic, mode, bars, time, tempo,
                   density=d, texture=tx)
        for i, (f, t, tonic, mode, bars, time, tempo, d, tx) in enumerate(MOVEMENTS))
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=1500)
    plan.title = "丝路行"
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

    pipa = kucha_pipa(plan, fills)
    mural = dunhuang_cluster(plan, fills)
    mirage = mirage_solo(plan, fills)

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
        "title": "丝路行 (B)",
        "form_spec": FORM,
        "tonality": "I: D gong -> II: A yu -> III: F# zhi -> IV: E jue -> V: D gong",
        "meters": ["4/4", "6/8", "7/8", "3/2", "12/8"],
        "bars_per_movement": [c for _, c in plan.form_sections],
        "techniques": {"pipa_bars": pipa, "mirage_muted_bars": mirage, **mural},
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
    r = compose_silkroad()
    print("SILKROAD build=%.1fs defects=%d tech=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["techniques"],
        r["bars_per_movement"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/silkroad/report.json")
