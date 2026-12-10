# -*- coding: utf-8 -*-
"""作品级质量判据 —— 把《战无不胜》v5→v7 创作评审的教训固化为 IR 一级审计。

三条判据各自源自一次真实返工：
  1) silence_streak      —— v7 深谷被渲染成 12:27 处 13 秒近静音，评审无法区分
                            "有意留白"与"导出空白"。规范：长留白必须在档位里
                            显式声明（param silence_streak.allowed），否则告警。
  2) dynamics_variety    —— 评审"机械动力学"：全曲力度记号种类过少即告警
                            （v5 曾只有 mp..fff 六种，靠 sfz/渐层避免单调）。
  3) register_utilization—— verifier 块级实测 vn1 音域利用仅 0.17（块状同度）。
                            全曲级：任何非打击声部利用率过低即告警。

全部 WARN 级（不影响 hard==0 的既有门禁），阈值经 spec.param 可配且默认宽松，
保证对已发布 v5/v6/v7 不产生意外回归；留白需档位显式声明方豁免。
"""
from __future__ import annotations

from collections import defaultdict

from . import structure
from . import instruments as I


def _is_percussionish(pid: str) -> bool:
    low = pid.lower()
    return any(k in low for k in
               ("perc", "gong", "timp", "cym", "bell", "chime", "xyl",
                "marim", "vib", "tri", "tam", "drum", "harp", "celesta",
                "piano", "orgel", "organ"))


def _rest_streaks(bars_events: dict[int, bool], total: int) -> list[tuple[int, int]]:
    """返回 [(start, length), ...] 连续静音小节段。

    bars_events 只登记**有声**小节（True）；缺席键 = 该小节无任何非休止事件 = 静音。
    """
    out: list[tuple[int, int]] = []
    i = 0
    while i < total:
        if not bars_events.get(i, False):  # 缺席键 = 无非休止事件 = 静音
            j = i
            while j < total and not bars_events.get(j, False):
                j += 1
            out.append((i, j - i))
            i = j
        else:
            i += 1
    return out


def _silence_streak(ctx) -> list[dict]:
    """连续全休止小节超过档位声明即告警（教训：13 秒近静音不可判读）。"""
    allowed = int(ctx.spec.param("silence_streak", "allowed", 10) or 10)
    # 逐小节：该小节是否存在任何非休止事件
    by_bar: dict[int, bool] = defaultdict(bool)
    for evs in ctx.score.voices.values():
        for e in evs:
            if not e.is_rest:
                by_bar[e.measure] = True
    streaks = [s for s in _rest_streaks(by_bar, ctx.score.bars) if s[1] > allowed]
    out: list[dict] = []
    for start, ln in streaks:
        out.append(structure._defect(
            "quality.silence_streak", structure.WARN,
            f"bar {start + 1}+{ln}",
            f"连续 {ln} 小节全休止（>允许值 {allowed}）。若为有意留白，"
            f"请在档位 param silence_streak.allowed 显式声明，避免被"
            f"判读为导出空白（v7 教训：12:27 处 13s 近静音不可判读）。"))
    return out


def _dynamics_variety(ctx) -> list[dict]:
    """全曲力度记号种类过少 → 机械感（评审：机械动力学）。"""
    need = int(ctx.spec.param("dynamics_variety", "min_kinds", 4) or 4)
    kinds = set()
    for evs in ctx.score.voices.values():
        for e in evs:
            d = e.dyn
            if d:
                kinds.add(d.lower())
    if len(kinds) < need:
        return [structure._defect(
            "quality.dynamics_variety", structure.WARN, "score",
            f"全曲力度记号仅 {sorted(kinds)}（{len(kinds)} 种 < 要求 {need}），"
            f"存在『机械动力学』风险；请在高潮/过渡处补充渐层或 sfz/fp 对比。")]
    return []


def _register_utilization(ctx) -> list[dict]:
    """非打击声部音域利用过低 → 块状同度（verifier 块级 0.17 的全曲版）。"""
    floor = float(ctx.spec.param("register_utilization", "min", 0.18) or 0.18)
    span = 48.0  # 常见管弦乐可用跨度（≈4 个八度）
    warned: set[str] = set()
    out: list[dict] = []
    for pid, evs in ctx.score.voices.items():
        if _is_percussionish(pid) or len(evs) < 80:
            continue
        midis: list[int] = []
        for e in evs:
            for p in e.pitches:
                m = I.name_to_midi(p) if hasattr(I, "name_to_midi") else None
                if m is None:
                    m = _midi_fallback(p)
                if m is not None:
                    midis.append(m)
        if len(midis) < 80:
            continue
        util = (max(midis) - min(midis)) / span
        if util < floor and pid not in warned:
            warned.add(pid)
            out.append(structure._defect(
                "quality.register_utilization", structure.WARN, pid,
                f"声部 {pid} 全曲音域利用仅 {util:.2f}（<{floor}），呈块状同度；"
                f"请用八度张开/音区对比拓宽（v6 共识引擎 broaden 的全曲级对应）。"))
    return out


def _midi_fallback(name: str) -> int | None:
    import re
    m = re.fullmatch(r"([A-G])([#b]?)(\d)", name.strip())
    if not m:
        return None
    base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m.group(1)]
    acc = {"#": 1, "b": -1}.get(m.group(2), 0)
    return base + acc + (int(m.group(3)) + 1) * 12


CHECKS: dict = {
    "quality.silence_streak": _silence_streak,
    "quality.dynamics_variety": _dynamics_variety,
    "quality.register_utilization": _register_utilization,
}
