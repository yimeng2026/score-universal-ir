"""结构审计：按曲类档位挑判据，而不是拿一把尺子量所有乐谱。

与另外两层的关系
----------------
    audit_sem   语义：连音线 / 换气 / 力度 / 交叉关系（读谱面文本）
    audit       几何：符头 / 弧线 / 小节号的坐标（读渲染 SVG）
    structure   结构：篇幅 / 蓝图 / 顶点 / 主题进入 / 和声方格（读谱面文本 + 档位）

这一层不重写语义与动机代码，而是**编排**：`forms.FormSpec` 说这一档开哪几条、
阈值多少，这里照着跑，把结果按 code 归账。新增的结构级判据只写在这里。

为什么判据要能被关掉
--------------------
v2.9 之前所有作品都是夜曲，于是「最高音只能出现一次」被当成全局真理。可赋格
有多个高点、练习曲靠上行级进能把动机覆盖率刷满分、布鲁斯的 ♭3 与 ♮3 同响是
风格、纽姆谱根本没有小节。判据算错对象时，它报的「零缺陷」比不判更危险。
所以这里每条判据都有 level：hard / warn / off，默认 off。
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Sequence

from . import audit_sem, forms, motifs, pedal_ornament as po

HARD = "hard"
WARN = "warn"
WEIGHT = {HARD: 10, WARN: 1}

_NAME_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_KEY_RE = re.compile(r"^([A-G][#b]?)")
_CAESURA_KEYS = ("caesura", "phrase-breaks", "breaks")


# ---------------------------------------------------------------- 上下文

@dataclass
class Context:
    text: str
    score: audit_sem.Score
    resolution: forms.Resolution
    plan: list[forms.Planned]
    sections: list[tuple[str, int, int]] = field(default_factory=list)
    by_bar: dict[int, list[audit_sem.Event]] = field(default_factory=dict)

    @property
    def spec(self) -> forms.FormSpec:
        return self.resolution.spec

    @property
    def bars(self) -> int:
        return self.score.bars

    @property
    def events(self) -> int:
        return sum(len(v) for v in self.score.voices.values())

    @property
    def voices(self) -> tuple[str, ...]:
        return tuple(self.score.voices)

    @property
    def tonic_pc(self) -> int | None:
        return _tonic_pc(self.score.headers.get("key", ""))

    def events_in(self, start: int, end: int,
                  voice: str | None = None) -> list[audit_sem.Event]:
        src = self.score.voices.get(voice, []) if voice else [
            e for evs in self.score.voices.values() for e in evs]
        return [e for e in src if start <= e.measure <= end]

    def pcs_in(self, start: int, end: int,
               voice: str | None = None) -> set[int]:
        out: set[int] = set()
        for e in self.events_in(start, end, voice):
            for p in e.pitches:
                out.add(motifs.midi(p) % 12)
        return out

    def first_note(self, start: int, end: int,
                   voice: str | None = None) -> int | None:
        for e in self.events_in(start, end, voice):
            if e.pitches:
                return motifs.midi(max(e.pitches, key=motifs.midi))
        return None

    def bass_by_bar(self, start: int, end: int,
                    voice: str = "lh") -> dict[int, int | None]:
        out: dict[int, int | None] = {}
        evs = self.events_in(start, end, voice)
        for bar in range(start, end + 1):
            cand = [e for e in evs if e.measure == bar and e.pitches]
            if cand:
                out[bar] = motifs.midi(min(cand[0].pitches, key=motifs.midi)) % 12
            else:
                out[bar] = None
        return out


def _tonic_pc(key: str) -> int | None:
    """`F# minor` / `C Major` / `1=C` → 主音 pitch class。"""
    key = key.strip()
    if "=" in key:
        key = key.split("=", 1)[1].strip()
    m = _KEY_RE.match(key)
    if not m:
        return None
    letter, alt = m.group(1)[0], m.group(1)[1:]
    return (_NAME_PC[letter] + {"": 0, "#": 1, "b": -1}[alt]) % 12


def _root_pc(chord: str) -> int | None:
    m = _KEY_RE.match(chord.strip())
    if not m:
        return None
    letter, alt = m.group(1)[0], m.group(1)[1:]
    return (_NAME_PC[letter] + {"": 0, "#": 1, "b": -1}[alt]) % 12


def _defect(code: str, level: str, where: str, detail: str,
            bar: int | None = None) -> dict:
    return {"code": code, "level": level, "where": where,
            "detail": detail, "bar": bar}


# ---------------------------------------------------------------- 判据实现

def _semantic(ctx: Context) -> list[dict]:
    """复用 audit_sem 的 19 条；cross_relation 交给单独判据，避免重复记账。"""
    cfg = ctx.spec.checks["semantic"]
    disabled = set(cfg.get("disabled", ()))
    rep = audit_sem.audit(ctx.score)
    out = []
    for d in rep["defects"]:
        if d["code"] == "cross_relation" or d["code"] in disabled:
            continue
        level = HARD if d["severity"] == audit_sem.SERIOUS else WARN
        if cfg["level"] == WARN:
            level = WARN
        out.append(_defect("semantic." + d["code"], level, d.get("where", ""),
                           d.get("detail", ""), d.get("bar")))
    return out


def _cross_relation(ctx: Context) -> list[dict]:
    rep = audit_sem.audit(ctx.score)
    return [_defect("cross_relation", WARN, d.get("where", ""),
                    d.get("detail", ""), d.get("bar"))
            for d in rep["defects"] if d["code"] == "cross_relation"]


def _scale_in_range(ctx: Context) -> list[dict]:
    lo, hi = ctx.spec.bar_range
    # 档位可以在篇幅档之上再收窄。交响曲单乐章要求 ≥400 小节、整部 ≥1600 ——
    # 它们仍归在 cyclic 档里（篇幅档位必须互斥，不能另开一档与 cyclic 重叠），
    # 「比一般交响曲多」这条要求写在这里。
    lo = max(lo, ctx.spec.param("scale_in_range", "min_bars", lo))
    hi = min(hi, ctx.spec.param("scale_in_range", "max_bars", hi))
    if lo <= ctx.bars <= hi:
        return []
    return [_defect("scale_in_range", HARD, "全曲",
                    f"{ctx.bars} 小节超出 {ctx.spec.name} 的篇幅区间 {lo}–{hi}")]


def _blueprint(ctx: Context) -> list[dict]:
    """蓝图是配方：只有谱面显式声明档位时才逐段核对。"""
    if not ctx.sections:
        return [_defect("blueprint", HARD, "谱面头",
                        "声明了 # form-spec 却没有写 # form，无法核对段落配方")]
    real = [(n, b - a + 1) for n, a, b in ctx.sections]
    want = [(p.label, p.bars) for p in ctx.plan]
    if real == want:
        return []
    out = []
    for i in range(max(len(real), len(want))):
        r = real[i] if i < len(real) else ("<缺>", 0)
        w = want[i] if i < len(want) else ("<多>", 0)
        if r != w:
            out.append(_defect("blueprint", HARD, f"第 {i + 1} 段",
                               f"谱面写 {r[0]}({r[1]})，配方要 {w[0]}({w[1]})"))
    return out


def _voices_match(ctx: Context) -> list[dict]:
    if not ctx.spec.voices:
        return []
    if ctx.voices == ctx.spec.voices:
        return []
    return [_defect("voices_match", HARD, "谱面头",
                    f"声部 {','.join(ctx.voices)}，{ctx.spec.name} 要 "
                    f"{','.join(ctx.spec.voices)}")]


def _density(ctx: Context) -> list[dict]:
    lo = ctx.spec.param("density", "min", 1.5)
    if ctx.bars <= 0:
        return [_defect("density", HARD, "全曲", "没有小节")]
    # 豁免段（协奏曲华彩等）：华彩本来就该稀疏——独奏一人说话，把
    # 「密度 ≥ 全曲阈值」硬套上去是在惩罚体裁本身。豁免段的声部与其
    # 事件不计入密度分母/分子。
    exempt = tuple(ctx.spec.param("density", "exempt_sections", ()) or ())
    if exempt and ctx.sections:
        excl_bars: set[int] = set()
        for n, a, b in ctx.sections:
            if n in exempt:
                excl_bars.update(range(a, b + 1))
        if excl_bars:
            kept = 0
            for pid, evs in ctx.score.voices.items():
                kept += sum(1 for e in evs if not e.is_rest
                            and e.measure not in excl_bars)
            d = kept / max(1, ctx.bars - len(excl_bars))
            if d >= lo:
                return []
            return [_defect("density", HARD, "全曲",
                            f"密度 {d:.2f} 事件/小节（豁免段除外），低于 {lo}")]
    d = ctx.events / ctx.bars
    if d >= lo:
        return []
    return [_defect("density", HARD, "全曲",
                    f"密度 {d:.2f} 事件/小节，低于 {lo}")]


def _single_climax(ctx: Context) -> list[dict]:
    """全曲最高音只许出现一次（连续窗口），且落在黄金分割区间。"""
    win = ctx.spec.param("single_climax", "window", (0.55, 0.72))
    cap = ctx.spec.param("single_climax", "max_events", 4)
    tops: list[tuple[int, int]] = []
    best = -1
    for e in (x for evs in ctx.score.voices.values() for x in evs):
        for p in e.pitches:
            m = motifs.midi(p)
            if m > best:
                best, tops = m, [(e.measure, 1)]
            elif m == best:
                tops.append((e.measure, 1))
    if not tops:
        return [_defect("single_climax", HARD, "全曲", "谱面里没有音高")]
    bars = sorted(b for b, _ in tops)
    out = []
    if len(tops) > cap:
        out.append(_defect("single_climax", HARD, "全曲",
                           f"最高音出现 {len(tops)} 个事件，超过上限 {cap}；"
                           "两个顶点叫没有结构", bars[0] + 1))
    if bars[-1] - bars[0] > 2:
        out.append(_defect("single_climax", HARD, "全曲",
                           f"最高音分散在第 {bars[0] + 1}–{bars[-1] + 1} 小节，不成一个顶点",
                           bars[0] + 1))
    pos = (bars[0] + 1) / max(1, ctx.bars)
    if not (win[0] <= pos <= win[1]):
        out.append(_defect("single_climax", HARD, f"第 {bars[0] + 1} 小节",
                           f"顶点位置 {pos:.1%} 不在黄金窗口 {win[0]:.0%}–{win[1]:.0%}",
                           bars[0] + 1))
    return out


def _tonal_arc(ctx: Context) -> list[dict]:
    """只在蓝图声明「这里要转调」的边界上查：相邻段要共享足够多的音级。

    注意不能用「交集非空」——两个七声音阶各有 7 个音级，12 个音级里
    7+7>12，交集必然非空，那条判据永远报零，等于没有判据。要数**多少个**
    共同音：C→G 有 6 个（近关系、平滑），C→F# 只有 2 个（远关系硬切）。
    """
    out = []
    if not ctx.sections:
        return out
    need = ctx.spec.param("tonal_arc", "min_common", 4)
    for i, p in enumerate(ctx.plan):
        if not p.key_relation or p.key_relation == "tonic" or i == 0:
            continue
        prev = ctx.sections[i - 1]
        cur = ctx.sections[i]
        a = ctx.pcs_in(prev[1], prev[2])
        b = ctx.pcs_in(cur[1], cur[2])
        if not a or not b:
            continue
        common = a & b
        if len(common) < need:
            out.append(_defect("tonal_arc", WARN, p.label,
                               f"与前一段 {prev[0]} 只有 {len(common)} 个共同音级 "
                               f"{sorted(common)}（要 ≥{need}），是远关系硬切",
                               cur[1] + 1))
    return out


def _motif_coverage(ctx: Context) -> list[dict]:
    lo = ctx.spec.param("motif_coverage", "min", 0.90)
    rep = motifs.report(ctx.text, ctx.voices[0] if ctx.voices else "rh")
    if rep["coverage"] >= lo:
        return []
    return [_defect("motif_coverage", HARD, "全曲",
                    f"动机覆盖 {rep['coverage']:.0%}（{rep['bars']}/{rep['total']} 小节），"
                    f"低于 {lo:.0%}")]


def _theme_entries(ctx: Context) -> list[dict]:
    """主题进入次数 + 答题必须落在属调（相对主题上方纯五度）。"""
    if not ctx.sections:
        return []
    lo = ctx.spec.param("theme_entries", "min", 2)
    interval = ctx.spec.param("theme_entries", "answer_interval", 7)
    themes = [(p, s) for p, s in zip(ctx.plan, ctx.sections) if p.role == "theme"]
    answers = [(p, s) for p, s in zip(ctx.plan, ctx.sections) if p.role == "answer"]
    out = []
    if len(themes) + len(answers) < lo:
        out.append(_defect("theme_entries", HARD, "全曲",
                           f"主题/答题共进入 {len(themes) + len(answers)} 次，少于 {lo} 次"))
    if not themes or not answers:
        return out
    ref = ctx.first_note(themes[0][1][1], themes[0][1][2], ctx.voices[0])
    if ref is None:
        return out
    for p, s in answers:
        got = ctx.first_note(s[1], s[2], ctx.voices[0])
        if got is None:
            continue
        delta = got - ref
        if delta not in (interval, interval - 12):
            out.append(_defect("theme_entries", HARD, p.label,
                               f"答题起音相对主题差 {delta} 半音，属调答题应是 "
                               f"+{interval} 或 {interval - 12}", s[1] + 1))
    return out


def _variation_bass(ctx: Context) -> list[dict]:
    """变奏可以换织体，低音骨架得留着。逐小节比 bass pitch class。"""
    if not ctx.sections:
        return []
    lo = ctx.spec.param("variation_bass", "min_ratio", 0.75)
    theme = next(((p, s) for p, s in zip(ctx.plan, ctx.sections)
                  if p.role == "statement"), None)
    if not theme:
        return []
    ref = ctx.bass_by_bar(theme[1][1], theme[1][2])
    voice = "lh" if "lh" in ctx.voices else ctx.voices[-1]
    out = []
    ref_vals = [ref[k] for k in sorted(ref)]
    for p, s in zip(ctx.plan, ctx.sections):
        if p.role != "variation":
            continue
        got = ctx.bass_by_bar(s[1], s[2], voice)
        # 比的是**段内相对位置**：主题在第 0–7 小节、变奏在第 8–15 小节，
        # 拿绝对小节号当 key 去 join 会全部落空，报出一条假缺陷。
        got_vals = [got[k] for k in sorted(got)]
        pairs = list(zip(ref_vals, got_vals))
        hit = sum(1 for a, b in pairs if a is not None and a == b)
        ratio = hit / max(1, len(pairs))
        if ratio < lo:
            out.append(_defect("variation_bass", HARD, p.label,
                               f"低音骨架与主题只有 {ratio:.0%} 相同，低于 {lo:.0%}",
                               s[1] + 1))
    return out


def _harmonic_grid(ctx: Context) -> list[dict]:
    """12 小节布鲁斯：逐小节读左手实际低音，和声方格不许改。"""
    grid: Sequence[str] = ctx.spec.param("harmonic_grid", "grid", ())
    if not grid:
        return []
    out = []
    if ctx.bars != len(grid):
        out.append(_defect("harmonic_grid", HARD, "全曲",
                           f"{ctx.bars} 小节，方格要 {len(grid)} 小节"))
    voice = "lh" if "lh" in ctx.voices else ctx.voices[-1]
    for bar in range(min(ctx.bars, len(grid))):
        root = _root_pc(grid[bar])
        if root is None:
            continue
        pcs = set()
        for e in ctx.events_in(bar, bar, voice):
            for p in e.pitches:
                pcs.add(motifs.midi(p) % 12)
        # 先看每小节第一个和弦的根音，再看整小节有没有出现过
        if root not in pcs:
            out.append(_defect("harmonic_grid", HARD, f"第 {bar + 1} 小节",
                               f"方格要 {grid[bar]}（根音 pc={root}），"
                               f"左手实际写的是 {sorted(pcs)}", bar + 1))
    return out


def _figure_persistence(ctx: Context) -> list[dict]:
    """练习曲的结构是节奏型贯穿，不是动机展开。逐小节数时值序列。"""
    lo = ctx.spec.param("figure_persistence", "min_ratio", 0.75)
    voice = ctx.voices[0]
    patterns: dict[int, tuple[float, ...]] = {}
    for bar in range(ctx.bars):
        evs = [e for e in ctx.events_in(bar, bar, voice) if not e.is_rest]
        patterns[bar] = tuple(round(e.dur, 6) for e in evs)
    counts = Counter(p for p in patterns.values() if p)
    if not counts:
        return [_defect("figure_persistence", HARD, "全曲", "旋律声部没有音符")]
    pattern, n = counts.most_common(1)[0]
    ratio = n / ctx.bars
    if ratio >= lo:
        return []
    bad = [b + 1 for b, p in patterns.items() if p and p != pattern][:5]
    return [_defect("figure_persistence", HARD, "全曲",
                    f"主导节奏型只覆盖 {n}/{ctx.bars} 小节（{ratio:.0%}），低于 "
                    f"{lo:.0%}；偏离的小节如 {bad}")]


def _text_phrase(ctx: Context) -> list[dict]:
    """换气点必须落在歌词句读（显式 # caesura 或段落末小节）。"""
    raw = ""
    for k in _CAESURA_KEYS:
        raw = ctx.score.headers.get(k, "")
        if raw:
            break
    if raw.strip():
        marks = {int(x) for x in re.findall(r"\d+", raw)}
    elif ctx.sections:
        marks = {b for _n, _a, b in ctx.sections}
    else:
        marks = {ctx.bars}
    seen = {e.measure + 1 for e in
            (x for evs in ctx.score.voices.values() for x in evs)
            if e.flag("phrase")}
    out = []
    for m in sorted(marks - seen):
        out.append(_defect("text_phrase", HARD, f"第 {m} 小节",
                           "句读处没有换气点（phrase=true）", m))
    for m in sorted(seen - marks):
        out.append(_defect("text_phrase", WARN, f"第 {m} 小节",
                           "换气点落在句读之外", m))
    return out


def _register_range(ctx: Context) -> list[dict]:
    lo = ctx.spec.param("register_range", "lo", 21)
    hi = ctx.spec.param("register_range", "hi", 108)
    bad = []
    for e in (x for evs in ctx.score.voices.values() for x in evs):
        for p in e.pitches:
            m = motifs.midi(p)
            if not (lo <= m <= hi):
                bad.append((e.measure + 1, p, m))
    if not bad:
        return []
    show = "、".join(f"m{b} {p}({m})" for b, p, m in bad[:5])
    return [_defect("register_range", WARN, "全曲",
                    f"{len(bad)} 个音超出 {ctx.spec.name} 的编制音域 "
                    f"MIDI {lo}–{hi}：{show}", bad[0][0])]


def _cadence(ctx: Context) -> list[dict]:
    tonic = ctx.tonic_pc
    if tonic is None:
        return []
    out = []
    targets = ctx.sections or [("全曲", 0, ctx.bars - 1)]
    for name, _a, b in targets:
        pcs = ctx.pcs_in(b, b)
        if pcs and tonic not in pcs:
            out.append(_defect("cadence", WARN, name,
                               f"末小节音级 {sorted(pcs)} 不含主音 pc={tonic}", b + 1))
    return out


# 推断出来的档位只是**建议**。下面这几条是纯事实核对、不含体裁偏好，可以照常判；
# 其余（单顶点 / 覆盖率 / 主题进入 / 和声方格 / 音型贯穿 …）全部只出提示、不扣分。
# 否则一首 50 小节的早期小品被推断成「中型夜曲」后，会立刻被 92 小节那首的
# 覆盖率阈值判成缺陷 —— 这正是「判据算错对象」在档位层面的翻版。
INFERRED_ALWAYS: frozenset[str] = frozenset({
    "semantic", "scale_in_range", "voices_match", "cross_relation",
})

def _pedal_phrase(ctx: Context) -> list[dict]:
    """踏板按乐句换，不跨段落边界。

    **只在谱面真的写了 `ped=` 时才判**。四部已交付的旧作品一个踏板记号都没有，
    如果「没有踏板」也算缺陷，等于拿新尺子把旧谱全判红 —— 那不是完善机制，
    是判据算错对象。这里管的是「用了就得用对」：踩下与抬起必须落在同一段内，
    且全曲至少换一次（一直踩到底不叫踏板法，叫没写）。
    """
    marks: list[tuple[int, float, str]] = []
    for voice, evs in ctx.score.voices.items():
        t = 0.0
        for e in evs:
            action, _err = po.parse_pedal(e.keys.get("ped"))
            if action:
                marks.append((e.measure, t, action))
            t += float(e.dur)
    if not marks:
        # 「没用不扣分」是默认；只有档位显式写了 require 才要求踏板存在。
        # 这是新增档位自己的选择，四部旧作品用的 nocturne 档不带这个参数。
        if ctx.spec.checks.get("pedal_phrase", {}).get("require"):
            return [_defect("pedal_phrase", HARD, "全曲",
                            f"{ctx.spec.name} 要求写出踏板换句", None)]
        return []
    marks.sort(key=lambda m: (m[0], m[1]))
    sections = ctx.sections or [(p.label, p.start, p.end) for p in ctx.plan]

    def sec(bar: int) -> int:
        for i, (_name, a, b) in enumerate(sections):
            if a <= bar <= b:
                return i
        return -1

    out: list[dict] = []
    down: int | None = None
    changes = 0
    for bar, _t, action in marks:
        if action == "down":
            down = bar
        elif action in ("up", "change"):
            changes += 1
            if down is not None and sections and sec(down) != sec(bar):
                out.append(_defect(
                    "pedal_phrase", HARD, f"m{bar + 1}",
                    f"第 {down + 1} 小节踩下的踏板跨过段落边界，直到第 {bar + 1} "
                    "小节才抬起/换踏板；踏板要跟着乐句换", bar))
            down = bar if action == "change" else None
    if changes == 0:
        out.append(_defect("pedal_phrase", HARD, "全曲",
                           "写了踏板却一次都没有抬起或换踏板", marks[0][0]))
    return out


def _ornament_style(ctx: Context) -> list[dict]:
    """装饰音种类符合体裁；同样只在谱面真的用了装饰音时才判。

    巴洛克小品禁止踏板、只允许倚音/颤音/波音/回音，并要求至少两种；
    浪漫小品可以加琶音。两档篇幅、编制、蓝图全同，靠这条判据分开。
    """
    cfg = ctx.spec.checks.get("ornament_style", {})
    allowed = tuple(cfg.get("allowed", ()))
    disallow_pedal = bool(cfg.get("disallow_pedal", False))
    min_kinds = int(cfg.get("min_kinds", 0) or 0)
    used: list[tuple[str, audit_sem.Event]] = []
    pedal_bars: list[int] = []
    for _voice, evs in ctx.score.voices.items():
        for e in evs:
            if e.keys.get("ped"):
                pedal_bars.append(e.measure + 1)
            orns, _errs = po.parse_ornaments(e.keys.get("orn"))
            for o in orns:
                used.append((o.kind, e))
    if not used and not pedal_bars:
        return []
    out: list[dict] = []
    for kind, e in used:
        if kind not in allowed:
            out.append(_defect("ornament_style", HARD, str(e),
                               f"{ctx.spec.name} 不允许装饰音「{kind}」", e.measure))
    if disallow_pedal and pedal_bars:
        out.append(_defect("ornament_style", HARD, f"m{pedal_bars[0]}",
                           f"{ctx.spec.name} 不写踏板（羽管键琴没有踏板）",
                           pedal_bars[0] - 1))
    kinds = {k for k, _e in used}
    if min_kinds and len(kinds) < min_kinds:
        out.append(_defect("ornament_style", HARD, "全曲",
                           f"只用了 {len(kinds)} 种装饰音，本档位要求至少 {min_kinds} 种",
                           used[0][1].measure if used else None))
    return out


CHECKS: dict[str, Callable[[Context], list[dict]]] = {
    "semantic": _semantic,
    "scale_in_range": _scale_in_range,
    "blueprint": _blueprint,
    "voices_match": _voices_match,
    "density": _density,
    "single_climax": _single_climax,
    "tonal_arc": _tonal_arc,
    "motif_coverage": _motif_coverage,
    "theme_entries": _theme_entries,
    "variation_bass": _variation_bass,
    "harmonic_grid": _harmonic_grid,
    "figure_persistence": _figure_persistence,
    "text_phrase": _text_phrase,
    "cross_relation": _cross_relation,
    "register_range": _register_range,
    "cadence": _cadence,
    "pedal_phrase": _pedal_phrase,
    "ornament_style": _ornament_style,
}


# ---------------------------------------------------------------- 入口

def resolve_for(text: str) -> forms.Resolution:
    """从谱面文本取出事实，再解析档位。CLI 与测试共用。"""
    sc = audit_sem.parse(text)
    return forms.resolve(headers=sc.headers, bars=sc.bars,
                         voices=tuple(sc.voices))


def build_context(text: str, res: forms.Resolution | None = None) -> Context:
    sc = audit_sem.parse(text)
    res = res or resolve_for(text)
    plan = res.spec.sections(sc.bars) if res.strict else []
    sections = [(n, a, b) for n, a, b in sc.form]
    # 蓝图的段数可能与谱面不一致，逐段 zip 时按较短的一侧走，差额由 blueprint 判据报
    by_bar: dict[int, list[audit_sem.Event]] = {}
    for evs in sc.voices.values():
        for e in evs:
            by_bar.setdefault(e.measure, []).append(e)
    return Context(text, sc, res, plan, sections, by_bar)


def run_checks(ctx: Context, res: forms.Resolution,
               checks: Mapping[str, Callable[[Context], list[dict]]],
               defects: list[dict], advisories: list[dict]) -> None:
    """按档位启用情况跑一遍判据，把结果分到 defects / advisories。

    **两个入口共用这一份分发规则**（钢琴的 `audit` 与管弦乐的
    `structure_orch.audit`）：复制一份就意味着「推断档位只给 info」
    这类规则改了一处另一处不会跟着改。
    """
    s = res.spec
    for code in forms.CHECK_CODES:
        level = s.level(code)
        if level == "off":
            continue
        fn = checks.get(code)
        if fn is None:
            continue
        # 未声明档位 → 不核对配方。推断出来的结果只是建议，不能拿它审判谱面。
        if code == "blueprint" and not res.strict:
            continue
        for d in fn(ctx):
            # hard 判据可以被档位整体降成 warn，反之不行
            d["level"] = WARN if level == WARN else d["level"]
            if not res.explicit and code not in INFERRED_ALWAYS:
                d["level"] = "info"
                d["detail"] += "（推断档位，仅供参考；显式声明 # form-spec 才会判缺陷）"
                advisories.append(d)
            else:
                defects.append(d)


def audit(text_or_path: str | Path, *,
          spec: str | None = None) -> dict:
    """跑一份谱面的结构审计。`spec` 可强制覆盖谱面声明（调试/对照用）。"""
    raw = text_or_path
    # 多行字符串直接交给 Path() 会在 Windows 上撞「文件名过长」；只有看起来
    # 像路径的短单行才去碰文件系统。
    looks_like_path = isinstance(raw, Path) or (
        isinstance(raw, str) and "\n" not in raw and len(raw) < 240)
    if looks_like_path:
        p = Path(raw)
        if p.is_file():
            raw = p.read_text(encoding="utf-8")
    text = raw if isinstance(raw, str) else str(raw)
    sc = audit_sem.parse(text)
    if spec:
        res = forms.Resolution(forms.get(spec), True,
                               (f"命令行强制指定档位：{spec}",))
    else:
        res = resolve_for(text)
    ctx = build_context(text, res)
    s = res.spec

    defects: list[dict] = []
    advisories: list[dict] = []
    run_checks(ctx, res, CHECKS, defects, advisories)

    hard = sum(1 for d in defects if d["level"] == HARD)
    warn = len(defects) - hard
    by_code: dict[str, int] = Counter(d["code"].split(".")[0] for d in defects)
    return {
        "ok": hard == 0,
        "hard": hard, "warn": warn,
        "score": hard * WEIGHT[HARD] + warn * WEIGHT[WARN],
        "spec": s.key, "name": s.name,
        "explicit": res.explicit, "strict": res.strict,
        "axes": {"scale": s.scale, "genre": s.genre,
                 "style": s.style, "medium": s.medium},
        "bars": ctx.bars, "events": ctx.events,
        "voices": list(ctx.voices),
        "enabled": s.enabled(),
        "exemptSemanticCodes": sorted(exempt_codes(s.key)) if res.explicit else [],
        "blueprint": [p.as_dict() for p in ctx.plan],
        "byCode": dict(by_code),
        "defects": defects,
        "advisories": advisories,
        "reasons": list(res.reasons),
    }


def exempt_codes(spec_key: str) -> set[str]:
    """这一档位显式豁免的 audit_sem 判据码。

    只有谱面**自己声明**档位时豁免才生效；推断出来的档位不给任何豁免，
    否则「推断」会变成一条绕过判据的暗门。
    """
    s = forms.get(spec_key)
    out = set(s.param("semantic", "disabled", ()))
    if s.level("cross_relation") == "off":
        out.add("cross_relation")
    return out


def describe() -> str:
    return forms.describe()


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json

    ap = argparse.ArgumentParser(description="结构审计：按曲类档位挑判据")
    ap.add_argument("scores", nargs="*")
    ap.add_argument("--spec", help="强制指定档位（覆盖谱面声明）")
    ap.add_argument("--forms", action="store_true", help="列出全部曲类档位")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.forms or not args.scores:
        if args.forms:
            print(describe())
            return 0
        ap.print_help()
        return 2

    rows = [audit(p, spec=args.spec) for p in args.scores]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            flag = "OK " if r["ok"] else "FAIL"
            print(f"{flag} {r['spec']:18s} {r['bars']:3d} 小节 · "
                  f"硬 {r['hard']} / 警 {r['warn']} · "
                  f"{'显式' if r['explicit'] else '推断'}")
            for line in r["reasons"]:
                print(f"      · {line}")
            for d in r["advisories"][:6]:
                print(f"      · [{d['code']}] {d['detail']}")
            if len(r["advisories"]) > 6:
                print(f"      … 另有 {len(r['advisories']) - 6} 条提示")
            for d in r["defects"][:12]:
                print(f"      ! [{d['level']}] {d['code']} @ {d['where']}：{d['detail']}")
            if len(r["defects"]) > 12:
                print(f"      … 另有 {len(r['defects']) - 12} 条缺陷")
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
