"""管弦乐总谱与分谱渲染。

与钢琴渲染的关系
----------------
图元全部来自 `engrave.py`（一份实现）；这里只做**编排**：多行谱表、乐器名与缩写、
家族方括号、两行谱表的乐器用花括号、移调显示、分谱抽取。

两件必须显式说清的事
--------------------
1. **谱面文本一律是实音（音乐会音高）**。移调只在显示时做：`# pitch: transposed`
   的总谱与所有分谱按各自乐器移调显示。理由是审计：交叉关系、叠置、音域这些判据
   都要在实音上判，若文本里混着写谱音高，同一个和声会被判成三套音。
   代价是**写谱的人不能直接照抄分谱** —— 分谱上的音高与源文本差一个音程，
   这是刻意的：源文本是「音乐」，分谱是「给演奏者的视图」。
2. **不按乐器表重排声部**。总谱次序由谱面决定；次序不对由审计报出来，
   渲染器不静默纠正（与 `staff=` 跨谱表同一条纪律：演奏者读的是写出来的谱）。

分谱抽取
--------
`render_part_pages()` 把一件乐器单独排成一份谱：移调显示、乐器名作标题、
没有事件的小节画全小节休止。钢琴 / 管风琴这类两行谱表的乐器保留两行。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import escape as html_escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import crossstaff, expression, instruments as inst_mod, pedal_ornament as po, spacing
from .engrave import (
    HEAD_W,
    _Pen,
    _acc_left,
    _chord_offsets,
    _draw_brace,
    _draw_clef,
    _draw_flat,
    _draw_articulation,
    _draw_ledger,
    _draw_natural,
    _draw_notehead,
    _draw_ornaments,
    _draw_sharp,
    _draw_stem_flags,
    _draw_time_sig,
    _dur_beats,
    _is_dotted,
    _key_signature,
    _parse_time,
    draw_rest,
    _y_of,
    parse_key,
)
from .render_piano import PEvent, PNote, _key_altered, _note_from_analysis
from .visual_spec import UnifiedScoreStyle

LG = 12.0
STAFF_H = 4 * LG
ROW_GAP = 26.0          # 同一乐器的两行谱表之间
PART_GAP = 30.0         # 相邻乐器之间
FAMILY_GAP = 38.0       # 不同家族之间
# 行距压缩的下限。0.28 倍时行距只剩 8px，谱号（上下各探出约 18px）会咬进相邻
# 谱表 —— 这是「放得下但读不出来」，必须报错而不是照画。
MIN_GAP_SCALE = 0.55
LABEL_W = 138.0         # 乐器名栏（要放得下全名 + 方括号）
SYS_TOP_PAD = 58.0
SYS_BOT_PAD = 46.0
BARLINE_W = 1.4


# ---------------------------------------------------------------------------
# 模型
# ---------------------------------------------------------------------------

@dataclass
class OPart:
    """一件乐器的一个 part（`fl1` / `fl2` 是两个 part，同一件乐器）。"""

    id: str
    inst: Optional[inst_mod.Instrument]
    name: str
    abbrev: str
    clef: str
    staves: int = 1
    unpitched: bool = False
    tacet: bool = False
    # 本 part 实际用的移调（实音 = 写谱 + (semitones, steps)）。**优先于乐器表**：
    # 同一件乐器在真实总谱里有 A 调 / 降 B 调 / C 调多种变体，导入器从文件的
    # `<transpose>` 读到的是那一份谱实际用的移调。
    transpose: Tuple[int, int] = (0, 0)
    # 头里**写没写** `# transpose:`。必须与「值是 0」区分开：C 调小号显式写
    # `0,0`，若按「值为 0 就退回乐器表」处理，会被降 B 调的默认值顶替。
    transpose_set: bool = False
    measures: List[Dict[int, List[PEvent]]] = field(default_factory=list)

    @property
    def family(self) -> str:
        return self.inst.family if self.inst else "strings"


@dataclass
class OScore:
    title: str = ""
    composer: str = ""
    fifths: int = 0
    minor: bool = False
    time_sig: str = "4/4"
    beats: float = 4.0
    pitch: str = "concert"          # concert | transposed（仅影响总谱显示）
    parts: List[OPart] = field(default_factory=list)
    n_measures: int = 0
    # 每个小节实际被填了多少拍（由内容算出，不看全局 `# time:` 头）。
    # 全曲只用 4/4、3/4、2/4，拍数 4/3/2 与小节一一对应、不会歧义 —— 所以
    # 这里能反推出真实拍号，而不必依赖谱面声明（谱面只有一处全局头，
    # 三、四乐章若照它印 4/4 就是错的）。
    measure_beats: List[float] = field(default_factory=list)
    # 逐乐章调号/速度（来自 `# movements:` 头）。缺省空 = 用全局 fifths（旧行为不变）。
    measure_fifths: List[int] = field(default_factory=list)
    tempo_marks: dict = field(default_factory=dict)   # {start_measure: "♩=132 ..."}
    movement_starts: set = field(default_factory=set)

    def fifths_of(self, mi: int) -> int:
        if 0 <= mi < len(self.measure_fifths):
            return self.measure_fifths[mi]
        return self.fifths

    def tempo_of_start(self, mi: int) -> str:
        return self.tempo_marks.get(mi, "")

    def movement_in_range(self, lo: int, hi: int) -> int | None:
        """[lo,hi] 内是否有乐章起点（含 lo）——用来在该系统首画速度术语。"""
        for s in sorted(self.movement_starts):
            if lo <= s <= hi:
                return s
        return None

    def meter_of(self, mi: int) -> str:
        """第 mi 小节的拍号文本。算不出来时退回全局声明。"""
        if not (0 <= mi < len(self.measure_beats)):
            return self.time_sig
        b = self.measure_beats[mi]
        if abs(b - round(b)) < 1e-6 and int(round(b)) in (2, 3, 4, 6, 12):
            return f"{int(round(b))}/4"
        return self.time_sig

    @property
    def transposed(self) -> bool:
        return str(self.pitch or "").strip().lower() in ("transposed", "written")


# ---------------------------------------------------------------------------
# IR → OScore
# ---------------------------------------------------------------------------

def _meta_of(data: Dict[str, Any]) -> Dict[str, str]:
    meta: Dict[str, str] = {}
    for node in data.get("nodes", []):
        if (node.get("type") or "") != "header":
            continue
        a = node.get("analysis") or {}
        if a.get("_partScoped"):
            continue                      # 分 part 的头不进全局
        key = str(a.get("key") or "").strip().lower()
        val = a.get("value")
        if key and val is not None:
            meta[key] = str(val).strip()
    return meta


def build_oscore(bundle: Any) -> OScore:
    data = bundle.to_dict() if hasattr(bundle, "to_dict") else bundle
    meta = _meta_of(data)
    fifths, _mode = parse_key(meta.get("key", "C Major"))
    beats, _n, _d = _parse_time(meta.get("time", "4/4"))

    order: List[str] = list(data.get("metadata", {}).get("voiceOrder") or [])
    headers: Dict[str, Dict[str, str]] = dict(
        data.get("metadata", {}).get("voiceHeaders") or {})

    parts: Dict[str, OPart] = {}
    closed: Dict[str, bool] = {}
    onsets: Dict[str, float] = {}
    current = ""

    for node in data.get("nodes", []):
        ntype = (node.get("type") or "").lower()
        a = node.get("analysis") or {}
        surface = (node.get("surface") or "").strip()

        if ntype == "header":
            if a.get("_voiceMarker") and a.get("voice"):
                current = str(a["voice"]).strip().lower()
                if current not in order:
                    order.append(current)
            continue

        if ntype in ("barline", "bar") or surface == "|":
            if current and parts.get(current) and parts[current].measures:
                closed[current] = True
                onsets[current] = 0.0
            continue

        if not current:
            continue
        part = parts.get(current)
        if part is None:
            hdr = headers.get(current, {})
            inst = inst_mod.resolve(current, hdr.get("instrument", ""))
            clef = str(hdr.get("clef") or (inst.clef if inst else "treble")).strip().lower()
            part = OPart(
                id=current,
                inst=inst,
                name=str(hdr.get("name") or (inst.name if inst else current)),
                abbrev=str(hdr.get("abbrev") or (inst.abbrev if inst else current)),
                clef=clef,
                staves=int(inst.staves if inst else 1),
                unpitched=str(hdr.get("unpitched", "")).strip().lower()
                in ("1", "true", "yes") or bool(inst and inst.unpitched),
                tacet=str(hdr.get("tacet", "")).strip().lower() in ("1", "true", "yes"),
                transpose=inst_mod.parse_transpose(hdr.get("transpose", "")),
                transpose_set="transpose" in hdr,
            )
            parts[current] = part

        dur = _dur_beats(a.get("d", a.get("duration")))
        rest = bool(a.get("rest")) or str(a.get("noteName", "")).lower() in ("r", "rest") \
            or surface.upper() in ("R", "0", "REST") or ntype == "rest"
        notes: List[PNote] = []
        if a.get("stack"):
            for sub in a["stack"]:
                n = _note_from_analysis(sub)
                if n:
                    notes.append(n)
        elif not rest:
            n = _note_from_analysis(a)
            if n:
                notes.append(n)

        # 两行谱表的乐器：`staff=treble|bass` 选第几行；单行乐器忽略
        staff_idx = 0
        if part.staves > 1:
            target, _bad = crossstaff.parse_staff(a.get("staff"))
            if target == "bass":
                staff_idx = 1

        pedal, _bp = po.parse_pedal(a.get("ped"))
        ornaments, _bo = po.parse_ornaments(a.get("orn"))
        ev = PEvent(onset=0.0, dur=dur, notes=notes, rest=rest,
                    dynamic=str(a.get("dynamic") or a.get("dyn") or ""),
                    text=str(a.get("text") or ""),
                    artic=str(a.get("artic") or ""),
                    expr=expression.tokens(a),
                    pedal=pedal, ornaments=tuple(ornaments), staff="")

        if not part.measures or closed.get(current):
            part.measures.append({})
            closed[current] = False
            onsets[current] = 0.0
        on = onsets.get(current, 0.0)
        if on > 0 and on + dur - 1e-6 > beats:
            part.measures.append({})
            on = 0.0
        ev.onset = on
        onsets[current] = on + dur
        part.measures[-1].setdefault(staff_idx, []).append(ev)

    ordered = [parts[p] for p in order if p in parts]
    n_measures = max((len(p.measures) for p in ordered), default=0)
    for p in ordered:
        while len(p.measures) < n_measures:
            p.measures.append({})

    mbeats: List[float] = []
    for mi in range(n_measures):
        total = 0.0
        for p in ordered:
            s_fill = sum(e.dur for st in p.measures[mi].values() for e in st)
            total = max(total, s_fill)
        mbeats.append(round(total, 4))

    # 逐乐章调号/速度（`# movements:` 头）。无此头 → 空表，fifths_of 回退全局，旧行为不变。
    mstarts: List[tuple] = []
    for row in str(meta.get("movements") or "").split(";"):
        cols = row.split("|")
        if len(cols) >= 6:
            try:
                _key, _time, _tempo, _start = cols[2], cols[3], cols[4], int(cols[5])
            except ValueError:
                continue
            f5, _t = parse_key(_key.strip() or "C")
            mstarts.append((_start, f5, _time.strip(), _tempo.strip()))
    mstarts.sort()
    m_fifths: List[int] = []
    tempo_marks: dict = {}
    mv_starts: set = set()
    for mi in range(n_measures):
        cur = fifths
        for s, f5, _tm, _tp in mstarts:
            if s <= mi:
                cur = f5
        m_fifths.append(cur)
    for s, f5, tm, tp in mstarts:
        if tp:
            tempo_marks[s] = tp
        mv_starts.add(s)

    return OScore(
        title=str(meta.get("title") or ""),
        composer=str(meta.get("composer") or ""),
        fifths=fifths, minor=(_mode or "").lower().startswith("min"),
        time_sig=str(meta.get("time") or "4/4"), beats=beats,
        pitch=str(meta.get("pitch") or "concert"),
        parts=ordered, n_measures=n_measures, measure_beats=mbeats,
        measure_fifths=m_fifths, tempo_marks=tempo_marks, movement_starts=mv_starts,
    )


# ---------------------------------------------------------------------------
# 显示层：实音 → 写谱音
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DNote:
    """显示用音符：letter/octave/midi/step + 升降号（整数，可为 ±2）。"""

    letter: str
    octave: int
    midi: int
    step: int
    acc: int


def _transpose_of(part: "OPart") -> dict:
    """本 part 的移调：显式头优先，否则用乐器表。"""
    if part.transpose_set:
        return {"semitones": part.transpose[0], "steps": part.transpose[1]}
    inst = part.inst
    return {"semitones": inst.semitones if inst else 0,
            "steps": inst.steps if inst else 0}


def _display_notes(notes: Sequence[PNote], inst: Optional[inst_mod.Instrument],
                   transposed: bool,
                   override: Tuple[int, int] = (0, 0),
                   override_set: bool = False) -> List[DNote]:
    """实音 → 显示音。`override` 是本 part 头里写的 `# transpose:`，优先于乐器表。"""
    semi, steps = override if override != (0, 0) else (
        (inst.semitones, inst.steps) if inst is not None else (0, 0))
    if override_set:
        semi, steps = override
    moving = semi != 0 or steps != 0
    out: List[DNote] = []
    for n in notes:
        if n.midi is None:
            continue
        if transposed and moving:
            letter, octave, midi = inst_mod.transpose(
                n.letter, n.octave, n.midi, -semi, -steps)
            step = inst_mod.step_of(letter, octave)
            acc = inst_mod.accidental_for(step, midi)
        else:
            letter, octave, midi, step = n.letter, n.octave, n.midi, n.step
            acc = {"#": 1, "b": -1}.get(n.acc, 0)
        out.append(DNote(letter, octave, midi, step, acc))
    return out


def _draw_acc(pen: _Pen, x: float, y: float, acc: int) -> None:
    """升降号。**重升降号按两个记号并排画** —— 字体里没有 𝄪/𝄫 的可靠字形，
    而两个记号并排是读得懂的；这是已知取舍，不是遗漏。"""
    if acc == 0:
        _draw_natural(pen, x, y)
    elif acc > 0:
        for k in range(acc):
            _draw_sharp(pen, x + k * 10.0, y)
    else:
        for k in range(-acc):
            _draw_flat(pen, x + k * 10.0, y)


def _acc_text(acc: int) -> str:
    return {0: "", 1: "#", -1: "b", 2: "##", -2: "bb"}.get(acc, "")


# ---------------------------------------------------------------------------
# 版面
# ---------------------------------------------------------------------------

class _StaffRow:
    """一条谱表线：渲染与版面的最小单位。

    items 是画在这条线上的声部：常规 = 1 个（无符干强制）；
    同类乐器合并（staff_merge.plan_merges 的 pair）= 2 个，
    上声部 force_up=True、下声部 force_up=False。
    两行谱表乐器（钢琴）= 两条线，brace_span=True 的那条向下一行画花括号。
    """

    __slots__ = ("items", "label", "family", "group_key", "brace_span")

    def __init__(self, items, label, family, group_key, brace_span=False):
        self.items = items            # List[Tuple[OPart, int, str, Optional[bool]]]
        self.label = label            # None = 用 part.name/abbrev 旧逻辑
        self.family = family
        self.group_key = group_key
        self.brace_span = brace_span


def _rows_of(score: OScore, parts: Sequence[OPart],
             merge: bool = False) -> List[_StaffRow]:
    """把 part 摊成谱表线（一条 = 一个 y 坐标）。

    merge=False：旧行为逐字复刻 —— 每行 1 个声部、无符干强制、标签走旧逻辑。
    merge=True：按 staff_merge.plan_merges 把成对的同类 a2/a3 合成一条线。
    """
    from . import staff_merge as sm  # 局部 import 防循环

    lines: List[_StaffRow] = []
    if not merge:
        for p in parts:
            if p.staves <= 1:
                lines.append(_StaffRow([(p, 0, p.clef, None)], None, p.family,
                                       f"p:{p.id}", False))
            else:
                lines.append(_StaffRow([(p, 0, "treble", None)], None, p.family,
                                       f"p:{p.id}", True))
                lines.append(_StaffRow([(p, 1, "bass", None)], None, p.family,
                                       f"p:{p.id}", False))
        return lines

    for g in sm.plan_merges(parts):
        if g.kind == "pair":
            p1, p2 = g.parts
            lines.append(_StaffRow(
                [(p1, 0, p1.clef, True), (p2, 0, p2.clef, False)],
                g.label, p1.family, f"m:{g.label}", False))
        else:
            p = g.parts[0]
            if p.staves <= 1:
                lines.append(_StaffRow([(p, 0, p.clef, None)], None,
                                       p.family, f"p:{p.id}", False))
            else:
                lines.append(_StaffRow([(p, 0, "treble", None)], None,
                                       p.family, f"p:{p.id}", True))
                lines.append(_StaffRow([(p, 1, "bass", None)], None,
                                       p.family, f"p:{p.id}", False))
    return lines


def _row_layout(parts: Sequence[Any], gap_scale: float = 1.0
                ) -> Tuple[List[float], float]:
    """每行谱表底线的 y（相对系统顶），以及系统总高。

    `gap_scale` 只压缩**行间空隙**，不缩谱表本身 —— 谱表缩到看不清比放不下更糟。

    接受两种输入：`Sequence[OPart]`（旧行为，逐字不变）或
    `_StaffRow` 线列表（合并谱表时）。同一组内（同一 part / 同一合并对）
    用 row_gap，组之间用 part_gap，族变化加 family_gap。
    """
    row_gap = ROW_GAP * gap_scale
    part_gap = PART_GAP * gap_scale
    family_gap = FAMILY_GAP * gap_scale
    ys: List[float] = []
    y = SYS_TOP_PAD
    if parts and getattr(parts[0], "items", None) is not None:
        prev = None
        for ln in parts:
            if prev is not None:
                if ln.family != prev.family:
                    y += family_gap
                elif ln.group_key != prev.group_key:
                    y += part_gap
                else:
                    y += row_gap
            prev = ln
            for _it in ln.items:
                y += STAFF_H
                ys.append(y)
        total = (ys[-1] + SYS_BOT_PAD) if ys else SYS_TOP_PAD + SYS_BOT_PAD
        return ys, total
    prev_family = None
    for p in parts:
        if prev_family is not None and p.family != prev_family:
            y += family_gap - part_gap
        for r in range(max(1, p.staves)):
            y += STAFF_H
            ys.append(y)
            if r < p.staves - 1:
                y += row_gap
        prev_family = p.family
        y += part_gap
    total = (ys[-1] + SYS_BOT_PAD) if ys else SYS_TOP_PAD + SYS_BOT_PAD
    return ys, total


def _fit(parts_or_rows: Sequence[Any], page: Any) -> Tuple[float, float]:
    """找出能把这套编制放进一页的最小空隙压缩比；放不下就**报错**。

    静默截断是最坏的结果：谱面下半截没了，而 PDF 看起来一切正常。

    压缩比有下限 `MIN_GAP_SCALE`：`ROW_GAP * 0.28` 只剩 8px，比谱表线距（12px）
    还窄，谱号与调号上下咬在一起 —— 页面"放得下"，但读不出来，缩略图上还看不出。
    55 行谱表的总谱在 A3 上就是这种情况（实测整页压字），必须换 A2 而不是继续压。

    接受 `Sequence[OPart]` 或 `_StaffRow` 线列表（合并谱表时行数变少，同一套
    搜索逻辑直接生效）。
    """
    rows = parts_or_rows
    n_units = (len(parts_or_rows) if not (parts_or_rows and
               getattr(parts_or_rows[0], "items", None) is not None)
               else sum(len(r.items) for r in parts_or_rows))
    avail = (page.height - page.margin_top - page.header_height
             - page.margin_bottom - page.footer_height - 20)
    # 先按 1.0 倍算一次基准：它是「不放大也不压缩」的自然行距。
    _, base = _row_layout(parts_or_rows, 1.0)
    base_per_page = page.systems_per_page(base) if hasattr(page, "systems_per_page") else 1
    # 放大只用于「一页本来只放得下一个系统」的场合（55 行谱表的总谱就是这样，
    # 不放大就空半个版面）。若放大后会挤掉一个系统（A3 上 20 行的谱本来能放 3 个），
    # 那就宁可不放大 —— 大页的意义是装更多系统，不是把行距吹开。
    if base_per_page <= 1:
        for scale in (1.9, 1.6, 1.35, 1.2):
            _ys, total = _row_layout(parts_or_rows, scale)
            if total <= avail:
                return scale, total
    last = 0.0
    for scale in (1.0, 0.85, 0.7, 0.6, MIN_GAP_SCALE):
        _ys, total = _row_layout(parts_or_rows, scale)
        last = total
        if total <= avail:
            return scale, total
    raise ValueError(
        f"这一页放不下 {n_units} 个谱表行：压缩到可读下限（{MIN_GAP_SCALE:.2f} 倍，"
        f"行距 {ROW_GAP * MIN_GAP_SCALE:.0f}px）仍需 {last:.0f}px，页面只给 {avail:.0f}px。"
        f"请改用更大的页面（{getattr(page, 'name', '')} → score-a2）"
        f"或减少同时出现的 part。")


def _measure_weights(score: OScore, parts: Sequence[OPart]) -> List[float]:
    out: List[float] = []
    for mi in range(score.n_measures):
        spans: List[Tuple[float, float]] = []
        for p in parts:
            for evs in p.measures[mi].values():
                spans.extend((e.onset, e.dur) for e in evs)
        out.append(spacing.measure_weight(spans) if spans else 1.0)
    return out


def _system_plan(score: OScore, parts: Sequence[OPart]) -> List[List[int]]:
    weights = _measure_weights(score, parts)
    if not weights:
        return []
    avg = sum(weights) / len(weights)
    budget = 4.0 * avg * 1.15
    systems = spacing.plan_systems(weights, budget, min_measures=2, max_measures=6)
    # 拍号变化处强制断行：新拍号总在行首印，读者一眼就看到换了拍子；
    # 否则要么印在行中间（要额外算 x 偏移），要么干脆不印（拍数对不上）。
    meters = [score.meter_of(i) for i in range(len(weights))]
    out: List[List[int]] = []
    for sysm in systems:
        cur: List[int] = []
        for mi in sysm:
            if cur and meters[mi] != meters[cur[-1]]:
                out.append(cur)
                cur = []
            cur.append(mi)
        if cur:
            out.append(cur)
    return out


def _measure_positions(parts: Sequence[OPart], mi: int, avail: float) -> Dict[float, float]:
    spans: List[Tuple[float, float]] = []
    for p in parts:
        for evs in p.measures[mi].values():
            spans.extend((e.onset, e.dur) for e in evs)
    if not spans:
        return {}
    return spacing.elastic_positions(spans, max(avail, 1.0), min_gap=22.0)


# ---------------------------------------------------------------------------
# 画一个谱表行的内容
# ---------------------------------------------------------------------------

def _draw_row_notes(pen: _Pen, events: List[PEvent], part: OPart, clef: str,
                    bottom_step: int, bot: float, x_of, fifths: int,
                    transposed: bool, dyn_y: float,
                    expr_items: Optional[list] = None,
                    force_up: Optional[bool] = None) -> None:
    """force_up：合并谱表行的符干方向（True=上/False=下）。
    None = 旧行为（按音区与谱表中点比较）。"""
    acc_state: Dict[Tuple[str, int], int] = {}
    beams = _beam_groups_local(events)
    placed: List[Tuple[int, float, bool, float, float, float]] = []

    for i, ev in enumerate(events):
        cx = x_of(ev.onset)
        if ev.rest:
            draw_rest(pen, cx + 8, bot, ev.dur, LG)
            continue
        notes = _display_notes(ev.notes, part.inst, transposed,
                                part.transpose, part.transpose_set)
        if not notes:
            continue
        steps = [n.step for n in notes]
        mid = bottom_step + 4
        # 合并行：符干方向由声部角色定（上声部一律朝上、下声部一律朝下），
        # 不再按音区判断 —— 两个声部各自往中间挤会让分奏读成一团。
        up = force_up if force_up is not None else (
            (max(steps) - mid) <= (mid - min(steps)))
        offsets = _chord_offsets(steps, up)
        ys = [_y_of(n.step, bottom_step, bot, LG) for n in notes]
        y_top, y_bot = min(ys), max(ys)

        acc_x = cx + min(offsets) - _acc_left()
        for n in notes:
            if part.unpitched:
                continue          # 打击乐位置没有升降号可言
            key_alter = {"#": 1, "b": -1}.get(_key_altered(fifths, n.letter), 0)
            state = acc_state.get((n.letter, n.octave), key_alter)
            if n.acc != state:
                _draw_acc(pen, acc_x, _y_of(n.step, bottom_step, bot, LG), n.acc)
                acc_state[(n.letter, n.octave)] = n.acc

        for n, dx in zip(notes, offsets):
            _draw_ledger(pen, cx + dx, n.step, bottom_step, bot, LG)
            _draw_notehead(pen, cx + dx, _y_of(n.step, bottom_step, bot, LG), ev.dur)

        ref_step = max(steps) if up else min(steps)
        if _is_dotted(ev.dur):
            dot_y = _y_of(ref_step, bottom_step, bot, LG)
            if (ref_step - bottom_step) % 2 == 0:
                dot_y -= LG / 2
            pen.ellipse(cx + max(offsets) + 12, dot_y, 2.2, 2.2, rot=0)

        placed.append((i, cx, up, y_top, y_bot, ev.dur))
        _draw_ornaments(pen, ev, cx, ys, bottom_step, bot, LG)
        if getattr(ev, "artic", ""):
            _draw_articulation(pen, ev.artic, cx, max(ys) if up else min(ys), up)
        if ev.dynamic:
            pen.text(cx, dyn_y, ev.dynamic, cls="dyn", anchor="middle")
        if ev.text:
            pen.text(cx, bot - STAFF_H - 8, ev.text, cls="tempo", anchor="middle")
        if ev.expr:
            # 记下这个发声事件的位置与记号，供系统级统一画圆滑线/发卡线。
            expr_items.append((cx, y_top, y_bot, up, tuple(ev.expr)))

    _draw_beams(pen, placed, beams)


def _beam_groups_local(events: List[PEvent]) -> Dict[int, int]:
    """同一谱表行内的符杠分组：连续 8 分及更短的音符，且拍内不跨拍。"""
    groups: Dict[int, int] = {}
    gid = 0
    run: List[int] = []
    beat_start = None
    for i, ev in enumerate(events):
        beamable = (not ev.rest) and ev.dur <= 1.0 + 1e-9 and ev.dur > 0
        if beamable:
            b = int(ev.onset // 1.0)
            if run and b != beat_start:
                if len(run) >= 2:
                    for k in run:
                        groups[k] = gid
                    gid += 1
                run = []
            if not run:
                beat_start = b
            run.append(i)
        else:
            if len(run) >= 2:
                for k in run:
                    groups[k] = gid
                gid += 1
            run = []
    if len(run) >= 2:
        for k in run:
            groups[k] = gid
    return groups


def _draw_beams(pen: _Pen, placed: List[Tuple[int, float, bool, float, float, float]],
                beams: Dict[int, int]) -> None:
    """成组音符：统一符干方向，符干末端落在同一条斜线上，再画符杠。"""
    groups: Dict[int, List[Tuple[int, float, bool, float, float, float]]] = {}
    for item in placed:
        gid = beams.get(item[0])
        if gid is not None:
            groups.setdefault(gid, []).append(item)

    for items in groups.values():
        up = sum(1 for it in items if it[2]) * 2 >= len(items)
        xs = [it[1] for it in items]
        refs = [(it[3] if up else it[4]) for it in items]
        ends = [(r - 40.0 if up else r + 40.0) for r in refs]
        x0, x1 = xs[0], xs[-1]
        slope = (ends[-1] - ends[0]) / max(1.0, (x1 - x0))
        slope = max(-0.12, min(0.12, slope))
        base = (ends[0] + ends[-1]) / 2.0 - slope * (x0 + x1) / 2.0

        tips: List[Tuple[float, float]] = []
        for (i, cx, _up, y_top, y_bot, dur), ref in zip(items, refs):
            ex = cx + (6.8 if up else -6.8)
            ey = base + slope * ex
            if up and ey > ref - 20.0:
                ey = ref - 20.0
            if (not up) and ey < ref + 20.0:
                ey = ref + 20.0
            pen.line(ex, ref, ex, ey, 1.7, pen.ink)
            tips.append((ex, ey))
            if dur <= 0.25 + 1e-9:      # 十六分：多一条符杠的位置先占着
                pass

        # 主符杠
        (ax, ay), (bx, by) = tips[0], tips[-1]
        pen.line(ax, ay, bx, by, 5.0, pen.ink, role="beam")
        # 十六分 / 三十二分：再加平行符杠
        n_extra = 0
        for (i, cx, _up, y_top, y_bot, dur) in items:
            if dur <= 0.25 + 1e-9:
                n_extra = max(n_extra, 1)
            if dur <= 0.125 + 1e-9:
                n_extra = max(n_extra, 2)
        for k in range(1, n_extra + 1):
            off = (7.0 if up else -7.0) * k
            pen.line(ax, ay + off, bx, by + off, 5.0, pen.ink, role="beam")

    # 未成组的音符：单独画符干与符尾
    for (i, cx, up, y_top, y_bot, dur) in placed:
        if beams.get(i) is not None:
            continue
        ref = y_top if up else y_bot
        _draw_stem_flags(pen, cx, ref, up, dur, LG)


def _draw_staff(pen: _Pen, x0: float, x1: float, bot: float) -> None:
    for k in range(5):
        y = bot - k * LG
        pen.line(x0, y, x1, y, 1.0, pen.ink, role="staff")


def _whole_rest(pen: _Pen, cx: float, bot: float) -> None:
    """全小节休止：挂在第四线下面的一块实心矩形。"""
    y = bot - 3 * LG
    pen.rect(cx - 7, y, 14, 5, fill=pen.ink, role="rest")


# ---------------------------------------------------------------------------
# 总谱 / 分谱页面
# ---------------------------------------------------------------------------

def _svg_head(W: int, H: int, st: UnifiedScoreStyle, score: OScore, sha: str,
              version: str, badge: str) -> List[str]:
    fam = '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Noto Sans", sans-serif'
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'  <metadata><scoreir version="{html_escape(version)}" rule="orchestra" sha256="{sha}"/></metadata>',
        '  <rect width="100%" height="100%" fill="#FFFFFF"/>',
        '  <style>',
        f'    text {{ font-family: {fam}; }}',
        f'    .title {{ font-size: {st.title_size}px; font-weight: 700; fill: {st.ink_primary}; }}',
        f'    .meta {{ font-size: {st.meta_size}px; fill: {st.ink_secondary}; }}',
        f'    .badge {{ font-size: {st.badge_size}px; font-weight: 700; fill: {st.accent_fg}; }}',
        f'    .inst {{ font-size: 15px; fill: {st.ink_primary}; text-anchor: end; }}',
        f'    .mnum {{ font-size: 13px; font-weight: 700; fill: {st.ink_secondary}; }}',
        f'    .mus {{ font-family: "Segoe UI Symbol", "Noto Music", "Bravura", serif; fill: {st.ink_primary}; }}',
        f'    .smufl {{ font-family: "Bravura", "Noto Music", "Segoe UI Symbol", serif; fill: {st.ink_primary}; }}',
        f'    .tsig {{ font-size: 26px; font-weight: 700; fill: {st.ink_primary}; }}',
        f'    .dyn {{ font-size: 19px; font-weight: 700; font-style: italic; fill: {st.ink_primary}; '
        f'font-family: "Times New Roman", serif; }}',
        f'    .clef8 {{ font-size: 14px; font-weight: 700; fill: {st.ink_primary}; }}',
        f'    .tempo {{ font-size: 15px; font-style: italic; fill: {st.ink_primary}; '
        f'font-family: "Segoe UI Symbol", "Microsoft YaHei", sans-serif; }}',
        f'    .composer {{ font-size: 15px; fill: {st.ink_secondary}; text-anchor: end; }}',
        '  </style>',
    ]


def _render_page(score: OScore, parts: Sequence[OPart], st: UnifiedScoreStyle,
                 systems: List[List[int]], page: Any, page_index: int,
                 page_count: int, bundle: Any, *, part_mode: bool,
                 first_system: bool, gap_scale: float = 1.0,
                 merge: bool = False) -> str:
    W = int(page.width)
    H = int(page.height)
    mx = st.margin_x
    rows = _rows_of(score, parts, merge)
    ys, sys_h = _row_layout(rows, gap_scale)

    pen = _Pen(st)
    sha = ""
    if hasattr(bundle, "sources") and bundle.sources:
        sha = str(bundle.sources[0].get("sha256") or "")
    version = str(getattr(bundle, "irVersion", "2.0.0"))
    badge = "ORCHESTRA · 分谱" if part_mode else "ORCHESTRA · 总谱"
    parts_svg = _svg_head(W, H, st, score, sha, version, badge)

    y0 = st.margin_top
    header_h = int(page.running_header) if page_index > 0 else st.header_height
    if page_index > 0:
        parts_svg.append(f'<text x="{mx}" y="{y0 + 18}" class="meta">'
                         f'{html_escape(score.title)}　（续）</text>')
        parts_svg.append(f'<text x="{W - mx}" y="{y0 + 18}" class="composer">'
                         f'{page_index + 1} / {page_count}</text>')
    else:
        badge_w = max(150, len(badge) * 14 + 30)
        parts_svg.append(f'<rect x="{mx}" y="{y0}" width="{badge_w}" height="32" rx="6" '
                         f'fill="{st.accent_bg}" stroke="{st.accent_border}"/>')
        parts_svg.append(f'<text x="{mx + 14}" y="{y0 + 22}" class="badge">{badge}</text>')
        key_txt = ("无升降号" if score.fifths == 0 else
                   f"{abs(score.fifths)} 个{'升' if score.fifths > 0 else '降'}号")
        parts_svg.append(f'<text x="{mx + badge_w + 14}" y="{y0 + 22}" class="meta">'
                         f'{html_escape(score.time_sig)} · {key_txt} · '
                         f'{len(parts)} 个 part</text>')
        if score.composer:
            parts_svg.append(f'<text x="{W - mx}" y="{y0 + 22}" class="composer">'
                             f'{html_escape(score.composer)}</text>')
        parts_svg.append(f'<text x="{W / 2}" y="{y0 + 44}" text-anchor="middle" '
                         f'class="title">{html_escape(score.title)}</text>')
    div_y = y0 + header_h - 12
    parts_svg.append(f'<line x1="{mx}" y1="{div_y}" x2="{W - mx}" y2="{div_y}" '
                     f'stroke="{st.rule_divider_color}" stroke-width="2"/>')

    body_y = y0 + header_h
    bottom_limit = H - 96
    avail_v = max(0.0, bottom_limit - body_y)
    n_sys = max(1, len(systems))
    sys_step = max(sys_h + 24.0, avail_v / n_sys)

    m = re.match(r"^(\d+)\s*/\s*(\d+)$", score.time_sig or "4/4")
    time_num, time_den = (int(m.group(1)), int(m.group(2))) if m else (4, 4)

    label_w = 0.0 if part_mode else LABEL_W
    staff_x0 = mx + label_w
    staff_x1 = W - mx

    for sys_idx, m_idxs in enumerate(systems):
        chunk = [mi for mi in m_idxs if mi < score.n_measures]
        if not chunk:
            continue
        sy = body_y + sys_idx * sys_step
        row_bots = [sy + y for y in ys]

        # 本行的小节实际是几拍 → 印对应拍号。只在本行拍号与上一小节不同时印，
        # 因为 _system_plan 已在拍号变化处断行，所以"不同"就等于"换拍了"。
        sys_meter = score.meter_of(chunk[0])
        prev_meter = score.meter_of(chunk[0] - 1) if chunk[0] > 0 else ""
        sys_fifths = score.fifths_of(chunk[0])
        show_time = (chunk[0] == 0) or (sys_meter != prev_meter)
        _mm = re.match(r"^(\d+)\s*/\s*(\d+)$", sys_meter)
        t_num, t_den = ((int(_mm.group(1)), int(_mm.group(2))) if _mm
                        else (time_num, time_den))
        # 本系统是否为某乐章首系统 → 画该乐章速度术语（治"全谱无速度记号"）。
        mv_start_here = None
        if score.tempo_of_start(chunk[0]):
            mv_start_here = chunk[0]

        # 系统左端竖线 + 家族方括号（系统级，不归任何一个 part）
        pen.part = ""
        pen.line(staff_x0 - 2, row_bots[0] - STAFF_H, staff_x0 - 2, row_bots[-1],
                 1.2, st.barline_color)
        if not part_mode:
            _draw_brackets_rows(pen, rows, row_bots, staff_x0)

        # 谱表线 + 谱号 + 调号 + 拍号。头部右边界要**按最宽的那一行**算：
        # 降号多的行调号更宽，按固定宽度留白会让首小节的音符压在调号上。
        header_x = staff_x0 + 6
        row_iter = [(ln, bot) for ln, bot in zip(rows, row_bots)]
        head_end = staff_x0 + 6
        # 分谱一律移调显示（演奏者读的是写谱音高）；
        transposed = score.transposed or part_mode
        for line, bot in row_iter:
            p0, r0, clef0, _f = line.items[0]
            pen.part = p0.id
            _draw_staff(pen, staff_x0, staff_x1, bot)
            _draw_clef(pen, header_x, clef0, bot, LG)
            fifths = sys_fifths
            if transposed:
                fifths = inst_mod.written_fifths(
                    sys_fifths, score.minor, **_transpose_of(p0))
            kx = _key_signature(pen, header_x + 30, clef0, fifths, bot, LG)
            if p0.unpitched:
                # 无音高打击乐不画调号：打击乐谱表上的「音名」是**位置**，
                # 不是音高，画上调号等于宣称它有调性。
                kx = header_x + 30
            end = kx
            if show_time:
                _draw_time_sig(pen, kx + 4, t_num, t_den, bot, LG)
                end = kx + 4 + 34
            head_end = max(head_end, end)
            if not part_mode:
                if line.label is not None:
                    # 合并行：标签来自 staff_merge 规划器（"Fl. 2/3"），
                    # 本身已短，首系统与续页都用同一个。
                    label = line.label
                elif r0 == 0:
                    label = p0.name if (sys_idx == 0 and first_system) else p0.abbrev
                else:
                    continue  # 两行谱表的第二行不重复印名
                # **右对齐**到谱表左侧（详见下一块的宽度注释：外框在 staff_x0-2 起，
                # 名字右边界再往右就会与它相交）。
                pen.text(staff_x0 - 16, bot - 2 * LG + 5, label, cls="inst",
                         anchor="end")

        # 乐章首系统：在最高谱表上方画该乐章速度术语（治"全谱无速度记号"）。
        if mv_start_here is not None:
            _tm = score.tempo_of_start(mv_start_here)
            if _tm:
                pen.part = ""
                pen.text(head_end + 14, row_bots[0] - STAFF_H - 4, _tm,
                         cls="tempo", anchor="start")

        # 小节
        n_m = len(chunk)
        cursor = head_end + 14
        avail_w = max(120.0, (staff_x1 - cursor) - 8)
        weights = [max(0.5, _measure_weights(score, parts)[mi]) for mi in chunk]
        total_w = sum(weights) or 1.0
        # 小节号画在**系统顶部**并在音符之后：贴在谱表上方会被高音区的符头盖住，
        # 而被盖住的号等于没写（读者定位不到）。
        barnums: List[Tuple[float, int]] = []
        # 本系统里每个声部的发声事件位置（供系统级画圆滑线/发卡线）
        sys_expr: Dict[Tuple[str, int], list] = {}
        rows_meta: Dict[Tuple[str, int], Tuple[float, str]] = {}

        for k, mi in enumerate(chunk):
            m_w = avail_w * (weights[k] / total_w)
            x0, x1 = cursor, cursor + m_w
            cursor = x1
            if mi > 0:
                barnums.append((x0 + 3, mi + 1))

            pos = _measure_positions(parts, mi, m_w - 32)
            snap = sorted(pos)

            def _x_of(onset: float, _pos=pos, _snap=snap, _left=x0 + 13):
                key = round(float(onset), 6)
                if key in _pos:
                    return _left + _pos[key]
                if not _snap:
                    return _left
                near = min(_snap, key=lambda t: abs(t - float(onset)))
                return _left + _pos[near]

            for line, bot in row_iter:
                merged = line.label is not None
                any_evs = any(p.measures[mi].get(r) for (p, r, _c, _f) in line.items)
                first_item = True
                for (part, row_i, clef, fup) in line.items:
                    pen.part = part.id
                    evs = part.measures[mi].get(row_i, [])
                    if not evs:
                        if merged:
                            # 合并行的空声部不画整小节休止：另一声部在响，
                            # 两份休止比一份空白更不像分奏记谱。
                            # 但整行都没人响 → 只画一个（画在第一个声部上）。
                            if not any_evs and first_item:
                                _whole_rest(pen, (x0 + x1) / 2, bot)
                            first_item = False
                            continue
                        _whole_rest(pen, (x0 + x1) / 2, bot)
                        continue
                    first_item = False
                    # 整小节休止要**居中**，不能按起音位置画在左边缘：全休止符挂在
                    # 小节中间是记谱惯例，贴着小节线画会被读成"某种起音"。
                    bar_beats = (score.measure_beats[mi]
                                 if mi < len(score.measure_beats) else score.beats)
                    if (len(evs) == 1 and evs[0].rest
                            and evs[0].dur >= bar_beats - 1e-6):
                        _whole_rest(pen, (x0 + x1) / 2, bot)
                        continue
                    bottom_step = inst_mod.CLEF_BOTTOM_STEP.get(clef, 30)
                    _mf = score.fifths_of(mi)
                    fifths = _mf
                    if transposed:
                        fifths = inst_mod.written_fifths(
                            _mf, score.minor, **_transpose_of(part))
                    _draw_row_notes(pen, evs, part, clef, bottom_step, bot, _x_of,
                                    fifths, transposed, bot + 24,
                                    expr_items=sys_expr.setdefault((part.id, row_i), []),
                                    force_up=fup)
                    rows_meta[(part.id, row_i)] = (bot, clef)

            # 小节线：每条谱表线一根（合并行也是一条线一根）
            for line, bot in row_iter:
                pen.part = line.items[0][0].id
                pen.line(x1, bot - STAFF_H, x1, bot, BARLINE_W, st.barline_color)
            last = (sys_idx == len(systems) - 1) and (k == n_m - 1)
            if last:
                for line, bot in row_iter:
                    pen.part = line.items[0][0].id
                    pen.line(x1 + 5, bot - STAFF_H, x1 + 5, bot, 4.0, st.barline_color)

        # 系统级的东西不归任何一个 part
        pen.part = ""
        # 圆滑线 / 发卡线：按声部在本系统内统一画（可跨小节，受系统边界截断）
        for key, items in sys_expr.items():
            if not items:
                continue
            bot, clef = rows_meta[key]
            pen.part = key[0]
            _draw_expr_items(pen, items, bot, clef)
        pen.part = ""
        for bx, num in barnums:
            pen.text(bx, sy + 22, str(num), cls="mnum")

    parts_svg.extend(pen.parts)
    parts_svg.append("</svg>")
    return "\n".join(parts_svg)


def _draw_slur_arc(pen: _Pen, a, b, above: bool) -> None:
    """两音之间画圆滑线（二次贝塞尔）。a/b 是 (cx, y_top, y_bot, up, tokens)。"""
    ax, bx = a[0], b[0]
    if abs(bx - ax) < 6:
        return
    span = abs(bx - ax)
    bulge = max(12.0, min(46.0, span * 0.11))
    if above:
        ya, yb = a[1] - 8, b[1] - 8
        cy = min(ya, yb) - bulge
    else:
        ya, yb = a[2] + 8, b[2] + 8
        cy = max(ya, yb) + bulge
    mx = (ax + bx) / 2
    pen.path(f"M {ax:.1f} {ya:.1f} Q {mx:.1f} {cy:.1f} {bx:.1f} {yb:.1f}",
             w=1.8, role="slur")


def _draw_hairpin(pen: _Pen, a, b, staff_bot: float, label: str) -> None:
    """发卡线：cresc 由窄到宽，dim 由宽到窄。画在**谱表底线之下**。"""
    ax, bx = a[0], b[0]
    if abs(bx - ax) < 6:
        return
    y = staff_bot + 15
    gap = 6.0
    if label == "dim":
        pen.path(f"M {ax:.1f} {y - gap:.1f} L {bx:.1f} {y:.1f} "
                 f"L {ax:.1f} {y + gap:.1f}", w=1.2, role="hairpin")
    else:
        pen.path(f"M {ax:.1f} {y:.1f} L {bx:.1f} {y - gap:.1f} "
                 f"M {ax:.1f} {y:.1f} L {bx:.1f} {y + gap:.1f}",
                 w=1.2, role="hairpin")


def _draw_expr_items(pen: _Pen, items: list, bot: float, clef: str) -> None:
    """系统内一个声部的圆滑线与发卡线。items 按时间顺序。

    圆滑线两端在同一系统内就画；跨系统被系统边界切断时，未闭合的线收到本系统末音。
    发卡线同理。
    """
    above = clef != "bass"
    slur_stack: list[int] = []
    hairpin_open = None
    for idx, it in enumerate(items):
        for t in it[4]:
            if t == "slur:open":
                slur_stack.append(idx)
            elif t == "slur:close" and slur_stack:
                _draw_slur_arc(pen, items[slur_stack.pop()], it, above)
            elif t.startswith("hairpin:"):
                lab = t.split(":", 1)[1]
                if lab in ("cresc", "dim") and hairpin_open is None:
                    hairpin_open = (idx, lab)
                elif lab == "close" and hairpin_open:
                    s, lb = hairpin_open
                    _draw_hairpin(pen, items[s], it, bot, lb)
                    hairpin_open = None
    # 未在同一系统内闭合的跨度一律不画：跨系统画到系统末音会变成贯穿全行的
    # 大弧（比缺一条连音线更糟）。宁缺勿错。


def _draw_brackets_rows(pen: _Pen, rows: Sequence[_StaffRow],
                        row_bots: List[float], staff_x0: float) -> None:
    """家族方括号 + 两行谱表乐器的花括号（行版：消费 _StaffRow）。"""
    spans: List[Tuple[int, int]] = []
    start = 0
    for i, r in enumerate(rows):
        if i and r.family != rows[i - 1].family:
            spans.append((start, i - 1))
            start = i
    if rows:
        spans.append((start, len(rows) - 1))

    for a, b in spans:
        if b <= a:
            continue
        top = row_bots[a] - STAFF_H
        bot = row_bots[b]
        x = staff_x0 - 12
        pen.line(x, top, x, bot, 2.4, pen.ink, role="bracket")
        pen.line(x, top, x + 8, top, 2.4, pen.ink, role="bracket")
        pen.line(x, bot, x + 8, bot, 2.4, pen.ink, role="bracket")

    for i, r in enumerate(rows):
        if r.brace_span and i + 1 < len(rows):
            _draw_brace(pen, staff_x0 - 10, row_bots[i] - STAFF_H, row_bots[i + 1])


def _draw_brackets(pen: _Pen, parts: Sequence[OPart], row_bots: List[float],
                   staff_x0: float) -> None:
    """家族方括号 + 两行谱表乐器的花括号。"""
    idx = 0
    spans: List[Tuple[int, int]] = []
    start = 0
    for i, p in enumerate(parts):
        if i and p.family != parts[i - 1].family:
            spans.append((start, i - 1))
            start = i
    if parts:
        spans.append((start, len(parts) - 1))

    # 把 part 下标换成行下标
    row_of: Dict[int, Tuple[int, int]] = {}
    r = 0
    for i, p in enumerate(parts):
        n = max(1, p.staves)
        row_of[i] = (r, r + n - 1)
        r += n

    for a, b in spans:
        if b <= a:
            continue
        ra, rb = row_of[a][0], row_of[b][1]
        top = row_bots[ra] - STAFF_H
        bot = row_bots[rb]
        x = staff_x0 - 12
        pen.line(x, top, x, bot, 2.4, pen.ink, role="bracket")
        pen.line(x, top, x + 8, top, 2.4, pen.ink, role="bracket")
        pen.line(x, bot, x + 8, bot, 2.4, pen.ink, role="bracket")

    for i, p in enumerate(parts):
        if p.staves > 1:
            ra, rb = row_of[i]
            _draw_brace(pen, staff_x0 - 10, row_bots[ra] - STAFF_H, row_bots[rb])


def _pages_for(score: OScore, parts: Sequence[OPart], page: Any,
               merge: bool = False
               ) -> Tuple[float, List[List[List[int]]]]:
    systems = _system_plan(score, parts)
    rows = _rows_of(score, parts, merge)
    gap_scale, sys_h = _fit(rows, page)
    per = page.systems_per_page(int(sys_h))
    from . import paginate
    spans = paginate.plan_pages(len(systems), per)
    return gap_scale, [systems[a:b] for a, b in spans]


def render_orchestra_pages(bundle: Any, style: UnifiedScoreStyle, page: Any,
                           merge: bool = False) -> List[str]:
    score = build_oscore(bundle)
    parts = score.parts
    gap_scale, pages = _pages_for(score, parts, page, merge)
    return [_render_page(score, parts, style, syss, page, i, len(pages), bundle,
                         part_mode=False, first_system=(i == 0),
                         gap_scale=gap_scale, merge=merge)
            for i, syss in enumerate(pages)]


def render_part_pages(bundle: Any, part_id: str, style: UnifiedScoreStyle,
                      page: Any) -> List[str]:
    score = build_oscore(bundle)
    part = next((p for p in score.parts if p.id == part_id), None)
    if part is None:
        raise ValueError(f"谱面里没有 part '{part_id}'；"
                         f"已有：{', '.join(p.id for p in score.parts)}")
    score.title = f"{score.title} · {part.name}" if score.title else part.name
    parts = [part]
    gap_scale, pages = _pages_for(score, parts, page)
    return [_render_page(score, parts, style, syss, page, i, len(pages), bundle,
                         part_mode=True, first_system=(i == 0), gap_scale=gap_scale)
            for i, syss in enumerate(pages)]


def _png_pages(svgs: List[str], out_dir: str | Path, page: Any, stem: str,
               pdf: bool) -> dict:
    from . import pdfmerge
    from .renderer import rasterize_many

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    svg_files: List[str] = []
    for i, svg in enumerate(svgs, start=1):
        svg_path = out / f"{stem}_p{i}.svg"
        svg_path.write_text(svg, encoding="utf-8")
        svg_files.append(str(svg_path))
    # 先全部写盘再批量光栅化：Inkscape 的启动开销远大于渲染本身。
    done = rasterize_many(svg_files, width=int(page.width))
    pngs: List[str] = []
    for s_path in svg_files:
        png_path = str(Path(s_path).with_suffix(".png"))
        pngs.append(png_path if done.get(s_path) else s_path)
    pdf_path, check = "", {}
    if pdf:
        box = (0.0, 0.0, page.width / page.dpi * 72.0, page.height / page.dpi * 72.0)
        res = pdfmerge.merge_svgs(svg_files, out / f"{stem}.pdf",
                                  work_dir=out, media_box=box)
        if res.get("ok"):
            pdf_path, check = res["pdf"], res
        else:
            # 失败原因不能丢。渲染成功但 PDF 没出来时，只看到 `pdf: ""` 是没用的
            # —— 交付物缺了最关键的一环却查不出为什么。
            check = {"ok": False, "reason": res.get("reason", "未知原因"),
                     "page": res.get("page")}
    return {"pages": len(svgs), "png": pngs, "pdf": pdf_path,
            "page": page.name, "size": [page.width, page.height], "verify": check}


def render_orchestra_png_pages(bundle: Any, style: UnifiedScoreStyle,
                               out_dir: str | Path, page: Any = None,
                               stem: str = "score", pdf: bool = True,
                               merge: bool = False) -> dict:
    from . import paginate
    spec = page or paginate.SCORE_A3      # 总谱默认大页
    return _png_pages(render_orchestra_pages(bundle, style, spec, merge),
                      out_dir, spec, stem, pdf)


def render_part_png_pages(bundle: Any, part_id: str, style: UnifiedScoreStyle,
                          out_dir: str | Path, page: Any = None,
                          stem: str | None = None, pdf: bool = True) -> dict:
    from . import paginate
    spec = page or paginate.A4
    return _png_pages(render_part_pages(bundle, part_id, style, spec), out_dir,
                      spec, stem or f"part-{part_id}", pdf)


__all__ = [
    "OPart", "OScore", "DNote", "build_oscore", "render_orchestra_pages",
    "render_part_pages", "render_orchestra_png_pages", "render_part_png_pages",
]
