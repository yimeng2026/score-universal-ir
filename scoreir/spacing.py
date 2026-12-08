"""弹性时值间距与系统分组（子系统 C 的排版内核）。

文档 v2.3 指出的第一个美感问题：按事件数均分或按 onset 线性缩放，四分音符与
十六分音符的视觉宽度差 4 倍，密集处符号相撞、稀疏处大片空白。

刻谱惯例（Gordon 式光学间距）不是线性的：人眼对"更长的音"要求的额外宽度
按对数增长。所以单位宽度取

    W(d) = W0 · (1 + K · log2(d / d_min)),  K = 0.65

d = d_min 时 W = 1；全音符（16 倍于十六分音符）时 W ≈ 1 + 0.65×4 = 3.6，
而不是 16。这样既保留了"长音更宽"的层级，又不会把一小节撑成半页。

本模块只做纯几何计算，不认识任何谱式，渲染器与测试共用同一份实现。
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

W0 = 1.0
K = 0.65
MIN_WEIGHT = 0.55   # 极短时值的权重下限：再短也要留出可辨的横向空间
MAX_RATIO = 16.0    # log2(d/dmin) 的上限（4 个八度），防止异常时值把版面拉爆


def elastic_weight(dur: float, dmin: float) -> float:
    """单个时值的相对宽度。dur 与 dmin 用同一单位（拍或四分音符）。"""
    if dur is None or dur <= 0:
        return W0
    dmin = max(float(dmin), 1e-9)
    ratio = min(max(float(dur) / dmin, 1.0), MAX_RATIO)
    return max(MIN_WEIGHT, W0 * (1.0 + K * math.log2(ratio)))


def time_columns(spans: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """把 (onset, dur) 序列压成"时间列"：[(onset, 该列的时长)]。

    列不是音符，而是时间轴上的一段。同时发声的两个声部共用列宽，
    所以多声部能对齐在同一时间网格上——这正是大谱表必须的。
    """
    onsets = sorted({round(float(o), 6) for o, _ in spans})
    if not onsets:
        return []
    ends: dict[float, float] = {}
    for o, d in spans:
        key = round(float(o), 6)
        ends[key] = max(ends.get(key, 0.0), float(d))
    cols: list[tuple[float, float]] = []
    for i, t in enumerate(onsets):
        if i + 1 < len(onsets):
            span = onsets[i + 1] - t
        else:
            span = ends.get(t, 0.0) or (onsets[1] - onsets[0] if len(onsets) > 1 else 1.0)
        cols.append((t, max(span, 1e-6)))
    return cols


def _waterfill(raw: Sequence[float], avail: float, min_px: float) -> list[float]:
    """按权重分配宽度，同时保证每列不窄于 min_px（注水法）。

    min_px 是"请求"而不是"保证"：一小节里塞了 16 个十六分音符、可用宽度
    只有 100px 时，16×18px 根本放不下。这时不能把宽度摊出去（音符会压到
    下一条小节线上），而是把下限整体缩到 avail/n —— 各列仍然按权重分，
    只是必然拥挤。真正的解法在上游：`measure_weight` 让密集小节占更宽的位置。
    """
    n = len(raw)
    if n == 0:
        return []
    total = sum(raw)
    if total <= 0 or avail <= 0:
        return [max(min_px, 0.0) for _ in raw]
    if min_px > 0:
        min_px = min(min_px, avail / n)
    px = [r / total * avail for r in raw]
    if min_px <= 0:
        return px
    for _ in range(8):
        deficit = sum(max(0.0, min_px - p) for p in px)
        if deficit <= 1e-9:
            break
        free = [i for i, p in enumerate(px) if p > min_px + 1e-9]
        pool = sum(px[i] for i in free)
        if pool <= 1e-9:
            break
        for i in free:
            px[i] -= deficit * px[i] / pool
        px = [max(p, min_px) for p in px]
    return px


def elastic_positions(spans: Sequence[tuple[float, float]], avail: float,
                      min_gap: float = 18.0, pad_left: float = 0.0) -> dict[float, float]:
    """onset → 相对 x。同一组 spans 必须来自同一小节（或同一系统）。"""
    cols = time_columns(spans)
    if not cols:
        return {}
    dmin = min(c[1] for c in cols)
    raw = [elastic_weight(c[1], dmin) for c in cols]
    px = _waterfill(raw, max(avail, 1.0), min_gap)
    out: dict[float, float] = {}
    acc = pad_left
    for (t, _), w in zip(cols, px):
        out[t] = acc
        acc += w
    return out


def measure_weight(spans: Iterable[tuple[float, float]]) -> float:
    """一小节的版面权重：时值对数宽度之和，用来决定每行放几小节。"""
    cols = time_columns(list(spans))
    if not cols:
        return 1.0
    dmin = min(c[1] for c in cols)
    return sum(elastic_weight(c[1], dmin) for c in cols)


def plan_systems(weights: Sequence[float], budget: float,
                 min_measures: int = 2, max_measures: int = 5) -> list[list[int]]:
    """按权重把小节分到各行：每行 2–5 小节，不按固定 4 小节切。

    收尾避免"最后一行只剩 1 小节"——那种版面比拥挤更难看，所以从上一行
    借一小节过来。
    """
    n = len(weights)
    if n == 0:
        return []
    budget = max(float(budget), 1.0)
    systems: list[list[int]] = []
    cur: list[int] = []
    acc = 0.0
    for i, w in enumerate(weights):
        w = max(float(w), 0.1)
        over = acc + w > budget and len(cur) >= min_measures
        full = len(cur) >= max_measures
        if cur and (over or full):
            systems.append(cur)
            cur, acc = [], 0.0
        cur.append(i)
        acc += w
    if cur:
        systems.append(cur)
    if len(systems) >= 2 and len(systems[-1]) < min_measures:
        prev = systems[-2]
        while len(systems[-1]) < min_measures and len(prev) > min_measures:
            systems[-1].insert(0, prev.pop())
    return systems


def beam_slope(x0: float, y0: float, x1: float, y1: float, max_dy: float,
               min_dy: float = 2.0) -> float:
    """符杠斜率：由组内首尾符干端点决定，但总落差不得超过 ±max_dy。

    刻谱惯例是"符杠可以倾斜，但不超过 1.5 个线距"。完全不斜会让同音反复
    显得呆板，所以同音高时也给一点固定斜度（min_dy）。
    """
    dx = x1 - x0
    if abs(dx) < 1e-6:
        return 0.0
    dy = y1 - y0
    dy = max(-max_dy, min(max_dy, dy))
    if abs(dy) < min_dy:
        dy = min_dy if dy >= 0 else -min_dy
    return dy / dx
