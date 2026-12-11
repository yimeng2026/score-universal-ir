# -*- coding: utf-8 -*-
"""《节气八阕》C —— 八乐章小编制套曲（提案 v1 §C），规模实验。

立意
----
从二十四节气选八阕，每阕一个动机 + 一个专属小编制（12–20 声部）——
"织体即节气"：立春是木管与独奏弦乐的萌发，大暑是铜管与锣鼓的鏖暑，
大雪是贴着说话的极简，冬至回 D 宫作合。**一均八阕**：D 均五调式轮转
（D宫 → E商 → F#角 → A徵 → B羽 → … → D宫），同均三宫的调式语汇内
完成八个性格面。

编制契约（新判据 movement_forces）
----------------------------------
orchestral_forces 只看全曲声明（55 个分谱全写上照样"合规"），对
"整阕静音一半编制"毫无约束力。节气八阕的阕级契约是**每阕实际发声
声部 ≥12**（hard）——这是 C 需要的引擎钩子。

规模实验的诚实边界：8 阕 × 180 小节 = 1440，渲染与母带成本约为
《战无不胜》的 90%；但每阕编制小，混合响度上限低，LRA 预期更宽。
运行：python compositions/jieqi.py   （产出 artifacts/jieqi/）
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

from scoreir import gen_orch as G                      # noqa: E402
from scoreir import work_plan as W                     # noqa: E402
from scoreir import router as RT                       # noqa: E402
from scoreir import consensus as C                     # noqa: E402
import zhan_v7 as Z7                                   # noqa: E402  谱面文本工具

FORM = "symphony-jieqi"

# 阕级力度底色（与 forms._JIEQI_ROWS 末列同源）——"织体即节气"的力度面
DYN_BY_MV = {1: "mp", 2: "f", 3: "mf", 4: "ff", 5: "p", 6: "mp", 7: "pp", 8: "mf"}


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


def anchor_reprise(plan, fills) -> int:
    """主题锚点（外部评审 P2）：第八阕·冬至的 d 段重现第一阕·立春的
    独奏动机——立春与冬至同为 D 宫，原样回归 + ff 力度 = 宏大变奏闭环。"""
    # 取立春 vn1 前 8 小节的旋律段
    first = None
    for b in plan.blocks:
        if b.movement == 1 and b.section.startswith("li.a"):
            first = b
            break
    if first is None or "vn1" not in fills or first.index not in fills["vn1"]:
        return 0
    src = Z7._bar_segments(fills["vn1"][first.index])[:8]
    n = 0
    for b in plan.blocks:
        if b.movement != 8 or not b.section.startswith("gui.d"):
            continue
        if "vn1" not in fills or b.index not in fills["vn1"]:
            continue
        segs = Z7._bar_segments(fills["vn1"][b.index])
        for bi in range(min(8, len(segs))):
            line = src[bi].strip()
            if not line or line.startswith("R"):
                continue
            toks = [t for t in line.split() if t.startswith(("d=", "expr="))
                    or re.match(r"^[A-G][#b]?\d(\+\d+)?$", t)]
            segs[bi] = " ".join(toks) + " dyn=ff" if toks else f"{line} dyn=ff"
            n += 1
        fills["vn1"][b.index] = Z7._join_bars(segs)
    return n


def season_dyn(plan, fills) -> int:
    """阕级力度弧：每阕统一到底色力度（节气性格的力度面）。"""
    n = 0
    for b in plan.blocks:
        want = DYN_BY_MV.get(b.movement)
        if not want:
            continue
        for p in plan.parts:
            if p.family == "percussion" or p.id not in fills or b.index not in fills[p.id]:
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

# 与 forms._JIEQI_ROWS 同源（调式/拍号/声部组），此处只带乐章声学参数
ROWS = (
    ("jieqi-li",     "立春", "D",  "gong",  "4/4",  "♩=66",  "normal"),
    ("jieqi-jing",   "惊蛰", "E",  "shang", "6/8",  "♩=132", "dense"),
    ("jieqi-mang",   "芒种", "F#", "jue",   "2/4",  "♩=138", "dense"),
    ("jieqi-shu",    "大暑", "A",  "zhi",   "3/4",  "♩=152", "dense"),
    ("jieqi-lu",     "白露", "B",  "yu",    "12/8", "♩=48",  "sparse"),
    ("jieqi-shuang", "霜降", "A",  "zhi",   "3/4",  "♩=60",  "sparse"),
    ("jieqi-xue",    "大雪", "B",  "yu",    "4/4",  "♩=54",  "sparse"),
    ("jieqi-gui",    "冬至", "D",  "gong",  "6/8",  "♩=76",  "normal"),
)


def compose_jieqi(out_dir="artifacts/jieqi", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = tuple(
        W.Movement(i + 1, key, f"节气{i + 1}·{name}", tonic, mode, 180,
                   time, tempo, density=d, texture=d)
        for i, (key, name, tonic, mode, time, tempo, d) in enumerate(ROWS))
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=1440)
    plan.title = "节气八阕"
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

    dyn_bars = season_dyn(plan, fills)
    reprise = anchor_reprise(plan, fills)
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
        "title": "节气八阕 (C)",
        "form_spec": FORM,
        "tonality": "一均八阕: D宫→E商→F#角→A徵→B羽→A徵→B羽→D宫",
        "meters": [r[4] for r in ROWS],
        "bars_per_movement": [c for _, c in plan.form_sections],
        "dyn_bars": dyn_bars, "anchor_reprise_bars": reprise,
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
    r = compose_jieqi()
    print("JIEQI build=%.1fs defects=%d bars=%s" % (
        r["build_seconds"], r["defects_final"], r["bars_per_movement"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/jieqi/report.json")
