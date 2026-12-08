"""动机统计：把「连贯」变成可数的数字。

为什么需要这一层
----------------
长曲散架，几乎从来不是因为写得少，而是因为**材料太多**：一段一个新主题，
听起来像二十首曲子拼在一起。判断一首曲子连贯不连贯，靠耳朵说"挺顺的"没有
约束力；靠数动机有。

这个模块只做一件事：给定一条旋律，数出指定音程型的动机出现了多少次、以什么
形态出现、覆盖了多少小节。分母是小节总数，所以两首曲子的覆盖率可以直接比。

设计约束（与 `audit` / `audit_sem` 一致）
----------------------------------------
1. **只认音程与节奏，不认"好不好听"**。没有判定器的维度不编代理指标。
2. **四种形态分开数**。混在一起的总数没有信息量：任何下行级进都算"叹息"，
   那样一首音阶练习曲的连贯性也能刷到满分。
3. **覆盖率是比例，不是计数**。写八小节只出现三次，和写九十小节出现三十次，
   密度完全不同 —— 而后者才是长篇该有的样子。

四种形态
--------
    原型 与该动机第一次出现时音高完全相同（陈述）
    模进 音程型相同、音高不同，且保持「长—短」的节奏（移调展开）
    碎片 音程型相同，但被拆成短音符（节奏减值，发展段的手法）
    倒影 音程型反向（上行的叹息 / 下行的呼唤，问答结构）

用法
----
    >>> from scoreir import motifs
    >>> rep = motifs.report(open("corpus/scores/piano/night-voyage.txt").read())
    >>> rep["coverage"]          # 有动机的小节 / 总小节
    0.935
"""

from __future__ import annotations

import re
from typing import Iterable, Sequence

from . import audit_sem

# 默认动机表：名字 → (方向, 允许的半音程)。方向 +1 表示"上行才算原型"。
DEFAULT_MOTIFS: dict[str, tuple[int, tuple[int, ...]]] = {
    "sigh": (-1, (1, 2)),     # 叹息：下行大/小二度（歌剧里的 sospiro）
    "call": (+1, (5, 7)),     # 呼唤：上行纯四/纯五度
}

_SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_NOTE = re.compile(r"^([A-G])([#b]?)(-?\d)$")
_LONG = 1.0                   # 「长音」的门槛：一拍及以上


def midi(name: str) -> int:
    m = _NOTE.match(name.strip())
    if not m:
        raise ValueError(f"不是单音：{name!r}")
    return 12 * (int(m.group(3)) + 1) + _SEMI[m.group(1)] + {"": 0, "#": 1, "b": -1}[m.group(2)]


def events_from_text(text: str, voice: str = "rh") -> list[tuple[int, int, float]]:
    """谱面文本 → [(midi, 小节, 时值)]。和弦只取最高音（动机在顶声部）。"""
    score = audit_sem.parse(text)
    evs: Iterable = score.voices.get(voice) or next(iter(score.voices.values()), [])
    out: list[tuple[int, int, float]] = []
    for e in evs:
        if e.is_rest or not e.pitches:
            continue
        top = max(e.pitches, key=midi)
        # audit_sem 的时值以全音符为 1（1/4 = 0.25），这里统一换成拍（1/4 = 1.0）：
        # 「长音」的门槛按拍说才有人听得懂。
        out.append((midi(top), e.measure, float(e.dur) * 4.0))
    return out


def scan(events: Sequence[tuple[int, int, float]],
         motif_table: dict[str, tuple[int, tuple[int, ...]]] | None = None) -> dict:
    """数动机。`events` 的时值单位是拍（1/8 音符 = 0.5）。"""
    table = motif_table or DEFAULT_MOTIFS
    proto: dict[str, tuple[int, int]] = {}
    stats = {name: {"proto": 0, "seq": 0, "frag": 0, "inv": 0} for name in table}
    bars: set[int] = set()

    for i in range(len(events) - 1):
        (a, bar_a, dur_a), (b, _bar_b, _dur_b) = events[i], events[i + 1]
        step = b - a
        for name, (direction, intervals) in table.items():
            if abs(step) not in intervals:
                continue
            forward = (step > 0) == (direction > 0)
            proto.setdefault(name, (a, b))
            if (a, b) == proto[name]:
                stats[name]["proto"] += 1
            elif dur_a < _LONG:
                # 先判节奏，再判方向。倒影是**旋律变形**，它保留原型的节奏；
                # 一串八分音符的上行级进不是「叹息的倒影」，它是跑动。原来的
                # 顺序先判方向，于是任何上行级进都记成倒影 —— 一首音阶练习曲
                # 能数出几百个「倒影」，这个指标就废了。
                stats[name]["frag"] += 1
            elif not forward:
                stats[name]["inv"] += 1
            else:
                stats[name]["seq"] += 1
            bars.add(bar_a)

    return {"motifs": stats, "bars": sorted(bars), "events": len(events)}


def report(text: str, voice: str = "rh", *,
           motif_table: dict[str, tuple[int, tuple[int, ...]]] | None = None) -> dict:
    """谱面文本 → 连贯性报告。`total` 取自文本里的小节数，`coverage` 是覆盖比例。"""
    score = audit_sem.parse(text)
    res = scan(events_from_text(text, voice), motif_table)
    total = max(1, score.bars)
    return {
        "motifs": res["motifs"],
        "bars": len(res["bars"]),
        "total": total,
        "coverage": round(len(res["bars"]) / total, 3),
        "events": res["events"],
    }


def totals(rep: dict) -> dict[str, int]:
    """每种动机的四个形态之和。"""
    return {name: sum(d.values()) for name, d in rep["motifs"].items()}


def line(rep: dict) -> str:
    """一行可打印的摘要。"""
    parts = []
    for name, d in rep["motifs"].items():
        parts.append(f"{name} 原型{d['proto']}/模进{d['seq']}/碎片{d['frag']}/倒影{d['inv']}")
    return (f"{' · '.join(parts)} · 覆盖 {rep['bars']}/{rep['total']} 小节"
            f" = {rep['coverage']:.0%}")
