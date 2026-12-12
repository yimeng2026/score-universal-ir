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

v2 文献轮新增三条（配器五经典 + 对位第一戒，全 WARN 级）：
  4) register_collision  —— Piston《Orchestration》听觉遮蔽：全奏中铜管会把
                            同音区木管完全盖掉。逐小节统计木管音高落入铜管
                            音域范围的比例，超阈值小节占比过高即告警。
  5) timbre_stagnation   —— Rimsky-Korsakov 第一原则「音色的持续轮换」：
                            主导音色族连续不变超过 N 小节即织体僵化。
  6) parallel_fifths_octaves —— 对位第一戒（也是 ECM-HPO 的 voice-leading
                            罚项）：相邻小节两声部同向进行且音程保持纯五/
                            纯八（或同度）即告警。

全部 WARN 级（不影响 hard==0 的既有门禁），阈值经 spec.param 可配且默认宽松，
保证对已发布 v5/v6/v7 不产生意外回归；留白需档位显式声明方豁免。
"""
from __future__ import annotations

from collections import defaultdict, Counter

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
    allowed = int(ctx.spec.param("quality.silence_streak", "allowed", 10) or 10)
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
    need = int(ctx.spec.param("quality.dynamics_variety", "min_kinds", 4) or 4)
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
    floor = float(ctx.spec.param("quality.register_utilization", "min", 0.18) or 0.18)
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


def _fam_of(pid: str) -> str:
    """声部 → 乐器家族（woodwind/brass/strings/percussion/…）；认不出 = ""。"""
    inst = I.resolve(pid)
    return inst.family if inst is not None else ""


def _bar_pitches(ctx, fam_filter: str) -> dict[int, set[int]]:
    """逐小节收集某家族声部的实音 MIDI 集合（只登记有声事件）。"""
    out: dict[int, set[int]] = defaultdict(set)
    for pid, evs in ctx.score.voices.items():
        if _is_percussionish(pid) or _fam_of(pid) != fam_filter:
            continue
        for e in evs:
            if e.is_rest:
                continue
            for p in e.pitches:
                m = I.name_to_midi(p) if hasattr(I, "name_to_midi") else None
                if m is None:
                    m = _midi_fallback(p)
                if m is not None:
                    out[e.measure].add(m)
    return out


def _register_collision(ctx) -> list[dict]:
    """跨族近距碰撞（Piston：全奏中同音区铜管盖掉木管）。

    口径（v2 修订）：木管音符与**正在发声**的铜管音符距离 ≤ 阈值（默认
    2 半音）才算被遮——只比音域跨度会虚高（铜管写作本身跨度大，低音
    大号一响整个音域都算"覆盖"）。近距碰撞才是真正的频谱竞争。
    """
    max_ratio = float(ctx.spec.param("quality.register_collision", "max_masked_ratio", 0.50) or 0.50)
    near = int(ctx.spec.param("quality.register_collision", "near_semitones", 2) or 2)
    ww = _bar_pitches(ctx, "woodwind")
    br = _bar_pitches(ctx, "brass")
    both = sorted(set(ww) & set(br))
    if not both:
        return []
    total = masked = 0
    bad_bars: list[int] = []
    for b in both:
        w, r = ww[b], br[b]
        if not w:
            continue
        hit = sum(1 for m in w if any(abs(m - x) <= near for x in r))
        total += len(w)
        masked += hit
        if hit / len(w) >= max_ratio:
            bad_bars.append(b)
    if not total or masked / total < max_ratio:
        return []
    sample = ", ".join(f"{b + 1}" for b in bad_bars[:8])
    more = f" 等 {len(bad_bars)} 小节" if len(bad_bars) > 8 else ""
    return [structure._defect(
        "quality.register_collision", structure.WARN, "score",
        f"铜木管同响的 {len(both)} 小节里，木管音符 {masked}/{total}"
        f"（{masked / total:.0%}）被铜管音域覆盖（如 bar {sample}{more}）；"
        f"按 Piston 听觉遮蔽原则，全奏中铜管会使同音区木管不可闻。"
        f"请错开音区（铜管下沉、木管上扬）或削减同区叠置。")]


def _timbre_stagnation(ctx) -> list[dict]:
    """主导音色族停滞（Rimsky：音色的持续轮换）。

    逐小节选出主导家族（打击/键盘除外），同一家族连续主导超过 max_run
    小节即告警——织体僵化，缺音色更新。口径（v2 修订）：家族得分按
    **编制规模归一化**（家族发声事件数 / 该家族声部数）——否则 21 支木管
    凭数量优势永远"主导"，四乐章色偏无法被度量（山河四季实测教训）。
    """
    max_run = int(ctx.spec.param("quality.timbre_stagnation", "max_run", 48) or 48)
    skip = {"percussion", "keyboard", "voice"}
    fam_size: Counter = Counter()
    for pid in ctx.score.voices:
        f = _fam_of(pid)
        if f and f not in skip and not _is_percussionish(pid):
            fam_size[f] += 1
    by_bar: dict[int, Counter] = defaultdict(Counter)
    for pid, evs in ctx.score.voices.items():
        fam = _fam_of(pid)
        if not fam or fam in skip or _is_percussionish(pid):
            continue
        for e in evs:
            if not e.is_rest:
                by_bar[e.measure][fam] += 1
    out: list[dict] = []
    run_fam, run_start = "", 0
    for b in range(ctx.score.bars):
        c = by_bar[b]
        fam = ""
        if c:
            fam = max(c, key=lambda f: c[f] / max(1, fam_size.get(f, 1)))
        if fam and fam == run_fam:
            continue
        if run_fam and b - run_start > max_run:
            out.append(structure._defect(
                "quality.timbre_stagnation", structure.WARN,
                f"bar {run_start + 1}-{b}",
                f"{run_fam} 连续主导 {b - run_start} 小节（>{max_run}，按家族"
                f"规模归一）；Rimsky 第一原则要求音色持续轮换——请在该段引入"
                f"对照音色组、独奏点染或织体重配。"))
        run_fam, run_start = fam, b
    if run_fam and ctx.score.bars - run_start > max_run:
        out.append(structure._defect(
            "quality.timbre_stagnation", structure.WARN,
            f"bar {run_start + 1}-{ctx.score.bars}",
            f"{run_fam} 连续主导 {ctx.score.bars - run_start} 小节（>{max_run}）；"
            f"音色停滞直达曲尾——请重配结尾织体。"))
    return out


def _parallel_fifths_octaves(ctx) -> list[dict]:
    """平行五八度/同度（对位第一戒；ECM-HPO 的 voice-leading 罚项同源）。

    近似：取每声部每小节首个发声音，比较相邻小节——两声部同向移动且
    音程保持纯五（mod 12 == 7）或纯八/同度（mod 12 == 0）即记一次。
    只对双方发声小节都 ≥ min_bars 的声部对检查，控制 55 声部规模。
    """
    max_report = int(ctx.spec.param("quality.parallel_fifths_octaves", "max_report", 6) or 6)
    min_bars = int(ctx.spec.param("quality.parallel_fifths_octaves", "min_bars", 30) or 30)
    seqs: dict[str, dict[int, int]] = {}
    for pid, evs in ctx.score.voices.items():
        if _is_percussionish(pid) or _fam_of(pid) in ("percussion", "keyboard"):
            continue
        d: dict[int, int] = {}
        for e in sorted(evs, key=lambda x: (x.measure, x.tick if hasattr(x, "tick") else 0)):
            if e.is_rest:
                continue
            if e.measure in d:
                continue
            for p in e.pitches:
                m = I.name_to_midi(p) if hasattr(I, "name_to_midi") else None
                if m is None:
                    m = _midi_fallback(p)
                if m is not None:
                    d[e.measure] = m
                    break
        if len(d) >= min_bars:
            seqs[pid] = d
    pids = sorted(seqs)
    out: list[dict] = []
    seen: set[str] = set()
    for i in range(len(pids)):
        a = seqs[pids[i]]
        for j in range(i + 1, len(pids)):
            b = seqs[pids[j]]
            common = sorted(set(a) & set(b))
            for k in range(len(common) - 1):
                b0, b1 = common[k], common[k + 1]
                if b1 != b0 + 1:
                    continue
                da, db = a[b1] - a[b0], b[b1] - b[b0]
                if da == 0 or db == 0 or (da > 0) != (db > 0):
                    continue
                iv = abs(a[b0] - b[b0]) % 12
                if iv in (0, 7) and abs(a[b1] - b[b1]) % 12 == iv:
                    kind = "纯五度" if iv == 7 else "八度/同度"
                    key = (pids[i], pids[j], b0)
                    tag = f"{pids[i]}×{pids[j]}@bar{b0 + 1}"
                    if tag in seen:
                        continue
                    seen.add(tag)
                    out.append(structure._defect(
                        "quality.parallel_fifths_octaves", structure.WARN,
                        f"{pids[i]} / {pids[j]}",
                        f"bar {b0 + 1}→{b1 + 1} 出现平行{kind}"
                        f"（{pids[i]} 与 {pids[j]} 同向保持同一音程）；"
                        f"对位第一戒。若为有意的平行和声块（如民乐五度叠置），"
                        f"请在档位 param 中豁免或改用反向进行。"))
                    if len(out) >= max_report:
                        return out
    return out


def _midi_fallback(name: str) -> int | None:
    import re
    m = re.fullmatch(r"([A-G])([#b]?)(\d)", name.strip())
    if not m:
        return None
    base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m.group(1)]
    acc = {"#": 1, "b": -1}.get(m.group(2), 0)
    return base + acc + (int(m.group(3)) + 1) * 12


def _phrase_continuation(ctx) -> list[dict]:
    """乐句接续（气口工程 v1）：区分"有意义的沉默"与"生成接缝"。

    对每个有音高声部统计**重启率**：一次进入若其前面连续静默 ≥ rest_bars
    小节、且与上一发声音的跳进 > leap 半音，记为"重启"（接缝特征：
    乐句在块边界处被丢弃重写）。重启率超过 max_restart 即告警——
    这是"断断续续"批评的可判定化。级进接续、重叠进入、短休止后的
    同音回落都不算（那是句读/气口）。
    """
    rest_bars = int(ctx.spec.param("quality.phrase_continuation", "rest_bars", 4) or 4)
    leap = int(ctx.spec.param("quality.phrase_continuation", "leap", 7) or 7)
    max_restart = float(ctx.spec.param("quality.phrase_continuation", "max_restart", 0.45) or 0.45)
    out: list[dict] = []
    for pid, evs in ctx.score.voices.items():
        if _is_percussionish(pid) or len(evs) < 80:
            continue
        # 逐小节：首末发声音高
        first: dict[int, int] = {}
        last: dict[int, int] = {}
        for e in evs:
            if e.is_rest or not e.pitches:
                continue
            m = I.name_to_midi(e.pitches[0]) if hasattr(I, "name_to_midi") else None
            if m is None:
                m = _midi_fallback(e.pitches[0])
            if m is None:
                continue
            first.setdefault(e.measure, m)
            last[e.measure] = m
        if len(first) < 12:
            continue
        entries = restarts = 0
        prev_last: tuple[int, int] | None = None   # (bar, midi)
        for b in sorted(first):
            if prev_last is not None:
                gap = b - prev_last[0] - 1          # 中间静默小节数
                if gap >= 1:
                    entries += 1
                    if gap >= rest_bars and abs(first[b] - prev_last[1]) > leap:
                        restarts += 1
            prev_last = (b, last[b])
        if entries >= 8:
            ratio = restarts / entries
            if ratio > max_restart:
                out.append(structure._defect(
                    "quality.phrase_continuation", structure.WARN, pid,
                    f"声部 {pid} 重启率 {ratio:.0%}（{restarts}/{entries} 次进入为"
                    f"长静默≥{rest_bars}小节后的>{leap}半音大跳）——乐句在块边界"
                    f"被丢弃重写（接缝而非气口）。建议：跨块级进接续、"
                    f"句尾用渐弱收束、气口长度与句法对齐。"))
    return out


CHECKS: dict = {
    "quality.silence_streak": _silence_streak,
    "quality.dynamics_variety": _dynamics_variety,
    "quality.register_utilization": _register_utilization,
    "quality.register_collision": _register_collision,
    "quality.timbre_stagnation": _timbre_stagnation,
    "quality.parallel_fifths_octaves": _parallel_fifths_octaves,
    "quality.phrase_continuation": _phrase_continuation,
}
