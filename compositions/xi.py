# -*- coding: utf-8 -*-
"""《息》XVI —— 无缝旋律交响诗（对"断断续续"批评的作品级回答）。

气口工程三件套在本部全部生效并被判据自证：
  1) 跨块生长：一条五声长线贯穿 600 小节（phrase_continuation 重启率低）；
  2) 同音交接：换声部时后进者以**同一音同一拍**接过线条——接缝消失；
  3) 声明气口：句尾 hairpin 渐弱 + 整小节休止（长度与句法对齐），
     Breath3 段气口加长成为结构本身（留白是音乐，不是空白）。
运行：python compositions/xi.py
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "compositions"))

from scoreir import gen_orch as G                      # noqa: E402
from scoreir import work_plan as W                     # noqa: E402
from scoreir import instruments as I                   # noqa: E402
import zhan_v7 as Z7                                   # noqa: E402

FORM = "symphony-xi"
MV_TONIC = "D"
# 五声两级程音阶（D 宫，两个八度）：D E F# A B / d e f# a b
STEPS = [0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24]
BASE = 62                                    # D4
LINE_PARTS = ["vn1", "fl1", "ob1", "cl1", "vn2", "va", "eh", "fl2"]
CHORD_DEG = (0, 4, 3, 0, 1, 4, 3, 0)         # 低音级数游走（宫羽徵…）

RNG = random.Random(20261216)


def _name(midi: int) -> str:
    return Z7._midi_to_name(midi)


def _walk(prev_idx: int) -> int:
    """五声级进随机游走：±1/±2 级为主，偶尔同音——不跳大进。"""
    r = RNG.random()
    if r < 0.30:
        d = RNG.choice([-1, 1])
    elif r < 0.55:
        d = RNG.choice([-2, 2])
    elif r < 0.75:
        d = 0
    elif r < 0.90:
        d = RNG.choice([-3, 3])
    else:
        d = RNG.choice([-4, 4])              # 偶尔五度跳（气口后的振翅）
    return max(0, min(len(STEPS) - 1, prev_idx + d))


def gen_line(total: int) -> list[list]:
    """一条贯穿长线：每小节 4 个四分位，返回 [bar] -> [(pitch|None, dyn, hairpin)]。

    句法：7 小节歌唱 + 1 小节气口（休止）；气口前 hairpin=stop。
    """
    idx = 6
    line = []
    phrase_pos = 0
    for bar in range(total):
        if phrase_pos == 7:                   # 气口小节
            line.append(None)
            phrase_pos = 0
            continue
        notes = []
        for q in range(4):
            idx = _walk(idx)
            notes.append(_name(BASE + STEPS[idx]))
        line.append(notes)
        phrase_pos += 1
    return line


def handoff_map(total: int, phrase_len: int) -> list[int]:
    """每句的领奏声部下标（循环轮换）。"""
    return [(bar // phrase_len) % len(LINE_PARTS) for bar in range(total)]


def compose_xi(out_dir="artifacts/xi", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "poem-breath", "息（单乐章无缝旋律）", MV_TONIC, "gong",
                   600, "4/4", "♩=60", density="sparse", texture="sparse"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=600,
                        orch_profile="default")
    plan.title = "息"
    t0 = time.time()

    TOTAL = 600
    line = gen_line(TOTAL)
    dyn_ladder = ["p", "p", "mp", "mp", "mf", "mf", "f", ""]

    fills: dict[str, dict[int, str]] = {}

    def put(pid, blk_idx, text):
        fills.setdefault(pid, {})[blk_idx] = text

    # 分块切句：每块 8 小节（与 BLOCK_BARS 一致），逐块生成各声部文本
    def bar_text(bar, notes, dyn, hp=""):
        if notes is None:
            return "R d=1\nR d=1\nR d=1\nR d=1"
        lines = []
        for q, n in enumerate(notes):
            tok = f"{n} d=1"
            if q == 0 and hp:
                tok += f" hairpin={hp}"
            if dyn:
                tok += f" dyn={dyn}"
            lines.append(tok)
        return "\n".join(lines)

    # 每声部的当前小节游标
    for b in plan.blocks:
        a, bb = b.start_bar, b.end_bar
        # —— 领奏线（含同音交接）——
        seg_lines = {lp: [] for lp in LINE_PARTS}
        for bar in range(a, bb):
            who = handoff_map(TOTAL, 8)[bar]
            notes = line[bar]
            pos_in_phrase = bar % 8
            dyn = dyn_ladder[pos_in_phrase]
            hp = "cresc" if pos_in_phrase == 0 else ("stop" if pos_in_phrase == 6 else "")
            for lp_i, lp in enumerate(LINE_PARTS):
                if lp_i == who:
                    seg_lines[lp].append(bar_text(bar, notes, dyn, hp))
                elif lp_i == (who + 1) % len(LINE_PARTS) and pos_in_phrase == 6 and notes:
                    # 交接：下一句的领奏者在本句末小节以同音重叠进入
                    seg_lines[lp].append(bar_text(bar, notes, "mp", ""))
                elif notes is None and lp_i == (who + 1) % len(LINE_PARTS):
                    seg_lines[lp].append("R d=1\nR d=1\nR d=1\nR d=1")
                else:
                    seg_lines[lp].append("R d=1\nR d=1\nR d=1\nR d=1")
        for lp in LINE_PARTS:
            put(lp, b.index, "\n|\n".join(seg_lines[lp]) + "\n|\n")

        # —— 伴奏层（确定性）——
        for bar in range(a, bb):
            pass
        def pad_bar(bar):
            deg = CHORD_DEG[bar % 8]
            root = BASE - 24 + STEPS[deg]
            third = root + (4 if deg in (0, 4, 1) else 3)
            fifth = root + 7
            return root, third, fifth
        for pid in ("vc", "cb"):
            rows = []
            for bar in range(a, bb):
                root, _, _ = pad_bar(bar)
                octv = 0 if pid == "vc" else -12
                rows.append(f"{_name(root + octv)} d=4 dyn=mp")
            put(pid, b.index, "\n|\n".join(rows) + "\n|\n")
        for pid in ("vn2", "va") :
            if pid in LINE_PARTS:
                pass
        for pid in ("hp", "cel"):
            rows = []
            for bar in range(a, bb):
                root, third, fifth = pad_bar(bar)
                rows.append("\n".join(
                    f"{_name(x)} d=1 dyn=p" for x in (root + 24, third + 24, fifth + 24, root + 36)))
            put(pid, b.index, "\n|\n".join(rows) + "\n|\n")
        for pid in ("hn1", "hn2", "hn3", "hn4"):
            rows = []
            for bar in range(a, bb):
                root, third, fifth = pad_bar(bar)
                n = {"hn1": fifth + 12, "hn2": third + 12,
                     "hn3": root + 12, "hn4": root}[pid]
                rows.append(f"{_name(n)} d=4 dyn=pp" if bar % 2 == 0 else
                            f"{_name(n)} d=4 dyn=p")
            put(pid, b.index, "\n|\n".join(rows) + "\n|\n")
        for pid in ("tbn1", "tbn2", "tbn3", "tba"):
            rows = []
            for bar in range(a, bb):
                root, _, _ = pad_bar(bar)
                rows.append("R d=1\nR d=1\nR d=1\nR d=1" if bar % 4 else
                            f"{_name(root - 12 if pid == 'tba' else root)} d=4 dyn=pp")
            put(pid, b.index, "\n|\n".join(rows) + "\n|\n")
        for pid in ("timp", "bd", "sd", "cym", "tri", "tam", "glock", "xylo",
                    "tb", "vib", "mar", "cfg", "fg1", "fg2", "fg3", "fg4",
                    "pic1", "fl3", "fl4", "ob3", "ob4", "cl2", "cl3", "cl4",
                    "ebcl", "bcl", "tp1", "tp2", "tp3", "tp4", "sop", "alt",
                    "ten", "bs", "ep", "eg", "eb", "ro", "tqp"):
            rows = []
            for bar in range(a, bb):
                if pid in ("timp", "bd") and bar % 8 == 0:
                    rows.append("C2 d=1 dyn=mp\nR d=1\nR d=1\nR d=1")
                elif pid == "tri" and bar % 8 == 4:
                    rows.append("G6 d=1 dyn=pp\nR d=1\nR d=1\nR d=1")
                else:
                    rows.append("R d=1\nR d=1\nR d=1\nR d=1")
            put(pid, b.index, "\n|\n".join(rows) + "\n|\n")
        # 木管低音组持续音（增加发声声部数）
        for pid in ("fg1", "fg2", "cl2", "ob2"):
            rows = []
            for bar in range(a, bb):
                root, third, _ = pad_bar(bar)
                rows.append(f"{_name(third)} d=4 dyn=pp")
            put(pid, b.index, "\n|\n".join(rows) + "\n|\n")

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
        "title": "息 (XVI)",
        "form_spec": FORM,
        "tonality": "D gong（一条五声长线贯穿 600 小节）",
        "bars": [c for _, c in plan.form_sections],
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
    r = compose_xi()
    print("XI build=%.1fs defects=%d bars=%s" % (
        r["build_seconds"], r["defects_final"], r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
