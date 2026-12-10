# -*- coding: utf-8 -*-
"""《山河四季》A —— 四乐章（春/夏/秋/冬），管线泛化验证曲（提案 v1 §A）。

立意
----
一年四季 = 一个调性弧：D 宫 → A 商 → G 羽 → D 宫。每乐章**主导音色不同**
（提案压榨点"织体即季节"）：
  I 春  木管密度群（奏鸣曲式，萌发）
  II 夏 铜管+敲击（谐谑曲，鏖暑）
  III 秋 弦乐+竖琴（慢板，落叶）
  IV 冬 合唱终曲（色彩+碎片织体，雪落长河）
配器偏置走**作品级后处理**（zhongming bells_projection 同款模式）：逐乐章
静音/保留声部组，orchestration 的段落层级照常呼吸——色偏是作曲决策，
不是引擎改配。判据沿用 guofeng-v7 权重档案（四乐章档位复用）。

诚实边界：各乐章档位 scale_in_range min_bars=400 是已发布契约，故实际规模
1640 小节（410/400/400/430），不是提案初估的 1400。运行：
python compositions/shanhe.py   （产出 artifacts/shanhe/）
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
from scoreir import lyrics as LY                       # noqa: E402
import zhan_v7 as Z7                                   # noqa: E402  谱面文本工具

FORM = "symphony-shanhe"

# 冬之诗（原创，四句七言；尾句回扣春——四季闭环）
POEM = (
    "雪落长河寂无声",
    "千山暮色入归鸿",
    "一炉薪火传冬夜",
    "春在冰河深处生",
)

# 季节色偏：乐章 → (静音声部, 生效段落)。低音地基（cb/cfg/fg4/tba）永不静音。
_SEASON_MUTE: dict[int, dict[frozenset, set[str]]] = {
    # 春：木管密度群——铜管重炮、锣鼓与弦乐内层只在爆点段进（vn1 旋律保留）
    1: {frozenset({"Intro", "Expo.P", "Expo.TR", "Expo.S", "Dev", "Recap.S"}):
        {"tp1", "tp2", "tp3", "tp4", "tbn1", "tbn2", "tbn3", "tba",
         "sd", "bd", "cym", "tam", "vn2", "va"}},
    # 夏：铜管+敲击——木管只留主奏四人（fl1/ob1/cl1/pic1），竖琴族退后
    2: {frozenset({"A", "B", "A'"}):
        {"eh", "ebcl", "bcl", "fg1", "fg3",
         "fl2", "fl3", "fl4", "ob2", "ob3", "ob4", "cl2", "cl3", "cl4",
         "hp", "cel", "vib", "mar", "glock"}},
    # 秋：弦乐+竖琴——铜管只留圆号（铺底），木管只留主奏与 fg2，锣鼓全撤
    3: {frozenset({"A", "A'", "B", "A''", "Coda"}):
        {"tp1", "tp2", "tp3", "tp4", "tbn1", "tbn2", "tbn3",
         "sd", "bd", "cym", "tam", "xylo", "glock",
         "pic1", "eh", "ebcl", "bcl",
         "fl2", "fl3", "fl4", "ob2", "ob3", "ob4", "cl2", "cl3", "cl4",
         "fg1", "fg3"}},
    # 冬：色彩+碎片——重铜管与弦乐内层在 Fugato/Solo 段退后，钟琴/钢片琴常在
    4: {frozenset({"Fugato", "Solo"}):
        {"tp3", "tp4", "tbn2", "tbn3", "tba", "vn2", "va"}},
}
_NEVER_MUTE = {"cb", "cfg", "fg4", "tba", "timp", "hp"}


def apply_poem() -> None:
    LY._VERSES = POEM
    LY.CHARS = tuple(ch for line in POEM for ch in line if not ch.isspace())


def season_color(plan, fills) -> dict:
    """季节色偏后处理：乐章×段落 静音声部组。返回统计。"""
    muted_bars = 0
    for b in plan.blocks:
        rules = _SEASON_MUTE.get(b.movement, {})
        targets: set[str] = set()
        for secs, pids in rules.items():
            if b.section in secs:
                targets |= pids
        if not targets:
            continue
        for pid in targets:
            if pid in _NEVER_MUTE or pid not in fills or b.index not in fills[pid]:
                continue
            segs = Z7._bar_segments(fills[pid][b.index])
            for bi, seg in enumerate(segs):
                if seg.strip() and not seg.strip().startswith("R"):
                    segs[bi] = "R d=1"
                    muted_bars += 1
            fills[pid][b.index] = Z7._join_bars(segs)
    return {"muted_bars": muted_bars}


def compose_shanhe(out_dir="artifacts/shanhe", *, k=3) -> dict:
    apply_poem()
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "symphony-sonata", "第一乐章 · 春醒",
                   "D", "gong", 410, "4/4", "♩=96",
                   density="normal", texture="normal"),
        W.Movement(2, "symphony-scherzo", "第二乐章 · 夏长",
                   "A", "shang", 400, "2/4", "♩=160",
                   density="dense", texture="dense"),
        W.Movement(3, "symphony-slow", "第三乐章 · 秋收",
                   "G", "yu", 400, "3/4", "♩=58",
                   density="sparse", texture="sparse"),
        W.Movement(4, "symphony-finale-choral-v7", "第四乐章 · 冬藏",
                   "D", "gong", 430, "4/4", "♩=92",
                   density="normal", texture="normal", has_chorus=True),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=1640,
                        orch_profile="shanhe")
    plan.title = "山河四季"
    dens = {b.index: movements[b.movement - 1].density for b in plan.blocks}
    grids = {b.index: G.grid_for(b.time, dens.get(b.index, b.texture or "normal"))
             for b in plan.blocks}
    ledger: list = []
    drafter = C.make_drafter(policy=RT.DEFAULT, ledger=ledger, k=k)
    fills: dict[str, dict[int, str]] = {}
    t0 = time.time()
    chorus = {m.index for m in movements if m.has_chorus}
    for b in plan.blocks:
        g = grids[b.index]
        for p in plan.parts:
            if p.id not in b.active:
                continue
            dyn = [W.dynamics_for(b, i) for i in range(b.bars)]
            expr = None if p.family == "percussion" else W.expression_for(b, p)
            fixed = G.conform(drafter(b, p, g), g, b.bars, p.id,
                              dynamics=dyn, expr=expr)
            if p.instrument in LY._VOICE_KEYS and b.movement in chorus:
                fixed, _lp = LY.assign(p.instrument, fixed)
            fills.setdefault(p.id, {})[b.index] = fixed

    bias = season_color(plan, fills)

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
        "title": "山河四季 (A)",
        "form_spec": FORM,
        "tonality": "I: D gong -> II: A shang -> III: G yu -> IV: D gong",
        "bars_per_movement": [c for _, c in plan.form_sections],
        "season_bias": bias,
        "build_seconds": round(time.time() - t0, 1),
        "defects_final": len(final["defects"]),
        "defect_codes": [d.get("code") for d in final["defects"]],
        "escalated_blocks": sum(1 for x in ledger
                                if x.get("consensus", {}).get("escalated")),
        "lyric_chars": fixed_text.count(" lyric="),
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
    r = compose_shanhe()
    print("SHANHE build=%.1fs defects=%d bias=%s bars=%s lyrics=%d" % (
        r["build_seconds"], r["defects_final"], r["season_bias"],
        r["bars_per_movement"], r["lyric_chars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/shanhe/report.json")
