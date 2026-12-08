"""MusicXML → 管弦乐字面谱文本（实音）。

与 `musicxml.py` 的分工
-----------------------
`musicxml.py` 服务钢琴/单声部：它把所有 part 合并成 `rh` / `lh` 两个声部。
这对双行谱表是对的，对总谱是**毁灭性的** —— 40 件乐器会变成两个声部。
所以管弦乐走独立的一条路径，不去改那条已经跑通的路径。

三条硬契约
----------
1. **输出文本一律实音**。文件里的 `<transpose>` 与谱号八度变化在导入时被
   **应用掉**，渲染时再按 `# transpose:` 移回去显示。理由：交叉关系、叠置、
   音域都要在实音上判；文本里混写谱音高会让同一个和声被判成三套音。
2. **认不出的 part 丢掉并计数**，不猜。丢得太多就整份谱拒收。
3. **不能表达的东西如实记账**，不静默降级。见 `ImportReport.limits`。

为什么按拍号/调号切段，而不是整份拒收
--------------------------------------
量过：选中的 518 份管弦乐里，240 份中途换拍号或换调号 —— 拒收它们等于只留
最简单的那些短曲，而交响规模的谱几乎全军覆没。所以遇到变化就**切段**：每段
是内部拍号与调号恒定的一份完整谱，一段音乐都不丢。段太短（< `min_measures`）
的丢弃并计数。

已知格式限制（不是 bug，是本项目文本格式的边界）
------------------------------------------------
* 文本格式里**一个事件的时值不能跨小节**（`build_pscore` / `build_oscore`
  溢出就新开小节），所以跨小节的连音线**无法合并**，保留为两个音（等于重新
  起音）。小节内的连音线正常合并。两者都计数。
* 文本格式**没有中途换谱号**。出现换谱号只记账，不拒收。
* 谱号八度变化 ±2（15ma / 15mb）我们画不出来，整份拒收并说明原因。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path

from .. import instruments as I
from .musicxml import _fmt_dur, _int, _text

_ACC_TXT = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}

# (sign, line, clef-octave-change) → 我们的谱号名。±2 我们画不出来。
_CLEF_MAP = {
    ("G", "2", "0"): "treble",
    ("G", "2", "-1"): "treble-8vb",
    ("G", "2", "1"): "treble-8va",
    ("F", "4", "0"): "bass",
    ("F", "4", "-1"): "bass-8vb",
    ("F", "4", "1"): "bass-8va",
    ("C", "3", "0"): "alto",
    ("C", "4", "0"): "tenor",
    ("percussion", "", "0"): "percussion",
    ("percussion", "2", "0"): "percussion",
}

# MusicXML 装饰音 → 我们的 `orn=` 词表（pedal_ornament.ORNAMENT_KINDS）。
# 注意它们在 `<notations><ornaments>` 里面，不是 `<note>` 的直接子元素 ——
# 第一版写成 `note.findall("ornaments/*")`，在 518 份语料里一个都没找到。
_ORNAMENT_MAP = {
    "trill-mark": "trill",
    "mordent": "mordent",
    "inverted-mordent": "mordent-lower",
    "turn": "turn",
    "delayed-turn": "turn",
    "inverted-turn": "turn",
}


@dataclass
class OEvent:
    onset: Fraction
    dur: Fraction
    pitches: list[str] = field(default_factory=list)
    staff: int = 1
    voice: str = "1"
    tie_start: bool = False
    tie_stop: bool = False
    ornaments: list[str] = field(default_factory=list)

    @property
    def is_rest(self) -> bool:
        return not self.pitches


@dataclass
class OPart:
    xml_id: str = ""
    name: str = ""
    abbrev: str = ""
    instrument_name: str = ""
    clef: str = "treble"
    staves: int = 1
    transpose: tuple[int, int] = (0, 0)     # <transpose>：(半音, 音级)
    clef_octave: int = 0                    # <clef-octave-change>
    # 源谱**有没有声明**移调。没有声明时实音未知 —— 与「声明了 0,0」（C 调小号）
    # 是两回事，文本里必须能分开，否则审计分不清「真不移调」和「导出漏了」。
    transpose_declared: bool = False
    clef_octave_declared: bool = False
    unpitched: bool = False
    measures: list[list[OEvent]] = field(default_factory=list)
    times: list[str | None] = field(default_factory=list)      # 每小节声明的拍号
    keys: list[tuple[int, str] | None] = field(default_factory=list)  # 每小节声明的写谱调号

    @property
    def offset(self) -> tuple[int, int]:
        """实音 = 写谱 + offset。**移调与谱号八度变化合成一个量**，因为渲染时
        只需要一个「实音 → 写谱」的逆运算；分两处存就会有一处被忘掉。"""
        return (self.transpose[0] + 12 * self.clef_octave,
                self.transpose[1] + 7 * self.clef_octave)


@dataclass
class ImportReport:
    """导入过程中的账。**每一项都是事实，不下判断。**"""

    parts_total: int = 0
    parts_kept: int = 0
    parts_dropped: list[str] = field(default_factory=list)
    voices_split: int = 0
    ties_merged: int = 0
    ties_across_bar: int = 0
    graces: int = 0
    ornaments: int = 0
    clef_changes: int = 0
    measure_rests_fixed: int = 0
    clamped: int = 0
    measures: int = 0
    notes: int = 0
    segments: int = 0
    limits: list[str] = field(default_factory=list)
    rejected: str = ""

    def as_dict(self) -> dict:
        return {
            "partsTotal": self.parts_total,
            "partsKept": self.parts_kept,
            "partsDropped": self.parts_dropped[:40],
            "voicesSplit": self.voices_split,
            "tiesMerged": self.ties_merged,
            "tiesAcrossBar": self.ties_across_bar,
            "graces": self.graces,
            "ornaments": self.ornaments,
            "clefChanges": self.clef_changes,
            "measureRestsFixed": self.measure_rests_fixed,
            "clamped": self.clamped,
            "measures": self.measures,
            "notes": self.notes,
            "segments": self.segments,
            "limits": self.limits,
            "rejected": self.rejected,
        }


@dataclass
class ODoc:
    title: str = ""
    composer: str = ""
    rights: str = ""
    tempo: str = ""
    parts: list[OPart] = field(default_factory=list)
    report: ImportReport = field(default_factory=ImportReport)


@dataclass
class Segment:
    """一段内部拍号与调号恒定的谱。"""

    index: int
    start: int          # 起始小节（含）
    end: int            # 结束小节（不含）
    time: str
    fifths: int
    minor: bool
    text: str = ""
    report: ImportReport | None = None


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------

def _root_of(source: str | Path) -> ET.Element:
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source
                                   and source.lower().endswith((".xml", ".musicxml"))):
        return ET.parse(str(source)).getroot()
    return ET.fromstring(source)


def _pitch_of(note: ET.Element) -> str:
    """写谱音高。`<unpitched>` 用 display-step/octave —— 那是**谱表位置**。"""
    pitch = note.find("pitch")
    if pitch is not None:
        step = _text(pitch, "step", "C").upper()
        alter = _int(pitch, "alter", 0)
        octave = _int(pitch, "octave", 4)
        return f"{step}{_ACC_TXT.get(alter, '')}{octave}"
    unp = note.find("unpitched")
    if unp is not None:
        step = _text(unp, "display-step", "C").upper()
        octave = _int(unp, "display-octave", 4)
        return f"{step}{octave}"
    return ""


def _dur_of(node: ET.Element, divisions: int) -> Fraction:
    raw = _text(node, "duration", "0")
    try:
        value = Fraction(int(raw))
    except ValueError:
        return Fraction(0)
    return value / divisions if divisions > 0 else Fraction(0)


def _measure_beats(time_sig: str | None) -> Fraction:
    """拍号对应的整小节时值，单位四分音符。未知拍号返回 0。"""
    if not time_sig or "/" not in time_sig:
        return Fraction(0)
    num, _, den = time_sig.partition("/")
    try:
        return Fraction(int(num) * 4, int(den))
    except (ValueError, ZeroDivisionError):
        return Fraction(0)


def _parse_part(part_el: ET.Element, report: ImportReport) -> OPart | None:
    part = OPart(xml_id=part_el.get("id", ""))
    divisions = 1
    first_clef: str | None = None
    current_time: str | None = None

    for measure_el in part_el.findall("measure"):
        attrs = measure_el.find("attributes")
        declared_time: str | None = None
        declared_key: tuple[int, str] | None = None
        if attrs is not None:
            if _text(attrs, "divisions"):
                divisions = max(1, _int(attrs, "divisions", 1))
            staves = _int(attrs, "staves", 0)
            if staves > 1:
                part.staves = max(part.staves, staves)
            for clef_el in attrs.findall("clef"):
                sign = _text(clef_el, "sign", "G")
                line = _text(clef_el, "line", "")
                octv = _text(clef_el, "clef-octave-change", "0") or "0"
                mapped = _CLEF_MAP.get((sign, line, octv))
                if mapped is None:
                    if octv in ("2", "-2"):
                        report.rejected = (f"谱号八度变化 {octv}（15ma/15mb）"
                                           f"我们画不出来：{sign}{line}")
                    else:
                        report.rejected = f"不支持的谱号 {sign}{line}（八度变化 {octv}）"
                    return None
                if first_clef is None:
                    first_clef = mapped
                    part.clef_octave = int(octv)
                    part.clef_octave_declared = clef_el.find("clef-octave-change") is not None
                elif mapped != first_clef:
                    report.clef_changes += 1
            tr = attrs.find("transpose")
            if tr is not None and part.transpose == (0, 0):
                part.transpose_declared = True
                chromatic = _int(tr, "chromatic", 0)
                diatonic = _int(tr, "diatonic", 0)
                octv = _int(tr, "octave-change", 0)
                part.transpose = (chromatic + 12 * octv, diatonic + 7 * octv)
            key_el = attrs.find("key")
            if key_el is not None:
                declared_key = (_int(key_el, "fifths", 0),
                                _text(key_el, "mode", "major").lower())
            time_el = attrs.find("time")
            if time_el is not None:
                declared_time = (f"{_text(time_el, 'beats', '4')}/"
                                 f"{_text(time_el, 'beat-type', '4')}")
        if declared_time:
            current_time = declared_time

        events: list[OEvent] = []
        cursor = Fraction(0)
        last: OEvent | None = None
        pending_grace: list[str] = []

        for child in measure_el:
            tag = child.tag
            if tag == "note":
                is_grace = child.find("grace") is not None
                dur = _dur_of(child, divisions)
                staff = _int(child, "staff", 1)
                voice_no = _text(child, "voice", "1")
                pitch = _pitch_of(child)
                rest_el = child.find("rest")
                is_rest = rest_el is not None
                is_chord = child.find("chord") is not None

                if is_rest and rest_el.get("measure") == "yes":
                    # 整小节休止符：MusicXML 允许 <duration> 写成任意值（PDMX 里
                    # 就写过 31），真正决定时值的是拍号。绝不能信 duration。
                    whole = _measure_beats(current_time)
                    if whole:
                        if whole != dur:
                            report.measure_rests_fixed += 1
                        dur = whole
                    else:
                        note = (f"整小节休止符所在小节没有拍号，沿用源谱 duration={dur}")
                        if note not in report.limits:
                            report.limits.append(note)

                if is_grace:
                    # 倚音不占时间，挂到**下一个**有音高的音符上
                    if pitch:
                        pending_grace.append(pitch)
                        report.graces += 1
                    continue

                ties = {t.get("type") for t in child.findall("tie")}
                orns = [_ORNAMENT_MAP[o.tag]
                        for o in child.findall("notations/ornaments/*")
                        if o.tag in _ORNAMENT_MAP]
                report.ornaments += len(orns)

                if is_chord and last is not None:
                    if pitch:
                        last.pitches.append(pitch)
                        last.tie_start = last.tie_start or "start" in ties
                        last.tie_stop = last.tie_stop or "stop" in ties
                    continue

                ev = OEvent(onset=cursor, dur=dur, staff=staff, voice=voice_no,
                            tie_start="start" in ties, tie_stop="stop" in ties,
                            ornaments=list(orns))
                if not is_rest and pitch:
                    ev.pitches.append(pitch)
                if pending_grace and ev.pitches:
                    ev.ornaments = [f"grace:{p}" for p in pending_grace] + ev.ornaments
                    pending_grace = []
                events.append(ev)
                last = ev
                cursor += dur

            elif tag == "backup":
                cursor = max(Fraction(0), cursor - _dur_of(child, divisions))
                last = None
            elif tag == "forward":
                cursor += _dur_of(child, divisions)
                last = None

        part.measures.append(events)
        part.times.append(declared_time)
        part.keys.append(declared_key)
        report.notes += sum(len(e.pitches) for e in events)

    part.clef = first_clef or "treble"
    part.unpitched = any(
        n.find("unpitched") is not None
        for m in part_el.findall("measure") for n in m.findall("note"))
    return part


def _merge_ties(part: OPart, report: ImportReport) -> None:
    """小节**内**的连音线合并；跨小节的保留为两个音并计数。

    跨小节为什么不合：文本格式里一个事件的时值不能越过小节线
    （`build_pscore` / `build_oscore` 溢出就新开小节），合了会把后面所有
    小节挤歪。
    """
    for events in part.measures:
        by_voice: dict[tuple[int, str], list[OEvent]] = {}
        for ev in events:
            by_voice.setdefault((ev.staff, ev.voice), []).append(ev)
        merged_all: list[OEvent] = []
        for key in sorted(by_voice):
            seq = sorted(by_voice[key], key=lambda e: e.onset)
            out: list[OEvent] = []
            pending: OEvent | None = None
            for ev in seq:
                if (pending is not None and ev.tie_stop and pending.tie_start
                        and pending.pitches == ev.pitches):
                    pending.dur += ev.dur
                    pending.tie_start = ev.tie_start
                    report.ties_merged += 1
                    if not pending.tie_start:
                        pending = None
                    continue
                out.append(ev)
                pending = ev if ev.tie_start else None
            merged_all.extend(out)
        events[:] = merged_all

    for i in range(len(part.measures) - 1):
        a, b = part.measures[i], part.measures[i + 1]
        if not a or not b:
            continue
        for ea in a:
            if not ea.tie_start or not ea.pitches:
                continue
            for eb in b:
                if eb.tie_stop and eb.pitches == ea.pitches:
                    report.ties_across_bar += 1
                    break


def parse_orchestra(source: str | Path) -> ODoc:
    """解析 MusicXML（partwise）为 ODoc。认不出的东西进 report，不静默丢。"""
    root = _root_of(source)
    if root.tag == "score-timewise":
        raise ValueError("暂不支持 score-timewise，请另存为 score-partwise")

    doc = ODoc()
    work = root.find("work")
    doc.title = _text(work, "work-title") or _text(root, "movement-title")
    doc.composer = _text(root, "identification/creator")
    doc.rights = _text(root, "identification/rights")

    part_meta = {sp.get("id", ""): (
        _text(sp, "part-name"),
        _text(sp, "part-abbreviation"),
        _text(sp, "score-instrument/instrument-name"),
    ) for sp in root.findall("part-list/score-part")}

    for part_el in root.findall("part"):
        doc.report.parts_total += 1
        part = _parse_part(part_el, doc.report)
        if part is None:
            return doc
        name, abbr, inst = part_meta.get(part.xml_id, ("", "", ""))
        part.name = name or part.xml_id
        part.abbrev = abbr
        part.instrument_name = inst
        doc.parts.append(part)

    if not doc.parts:
        doc.report.rejected = "没有任何 part"
        return doc

    doc.report.measures = max((len(p.measures) for p in doc.parts), default=0)

    sound = root.find(".//sound[@tempo]")
    if sound is not None and sound.get("tempo"):
        try:
            doc.tempo = f"\u2669={round(float(sound.get('tempo')))}"
        except ValueError:
            pass

    for part in doc.parts:
        _merge_ties(part, doc.report)
    return doc


# ---------------------------------------------------------------------------
# 切段：拍号 / 调号恒定的区间
# ---------------------------------------------------------------------------

def _global_grid(doc: ODoc) -> tuple[list[str], list[tuple[int, bool]]] | None:
    """每小节的全局拍号与**音乐会调号**。

    调号以**参考 part**（第一个不移调的 part）为准。早期版本要求所有 part 的
    写谱调号折算后必须一致，结果 518 份里拒掉 88 份 —— 真实总谱里总有某个
    part 的 `<key>` 与 `<transpose>` 对不上（导出瑕疵、或者移调乐器靠 part 名
    表达而没写 `<transpose>`）。这类不一致**记账**，不拒收：参考 part 是弦乐/
    长笛，它的调号就是音乐会调号。
    """
    n = doc.report.measures
    ref = next((p for p in doc.parts if p.offset == (0, 0)), None)
    if ref is None:
        ref = doc.parts[0]
    key_src = ref if any(ref.keys) else next(
        (p for p in doc.parts if any(p.keys)), ref)

    times: list[str] = []
    keys: list[tuple[int, bool]] = []
    cur_time: str | None = None
    cur_key: tuple[int, bool] | None = None
    disagreements = 0

    for i in range(n):
        declared_times = {p.times[i] for p in doc.parts
                          if i < len(p.times) and p.times[i]}
        if len(declared_times) > 1:
            doc.report.rejected = (f"第 {i + 1} 小节各 part 拍号不一致 "
                                   f"{sorted(declared_times)}")
            return None
        if declared_times:
            cur_time = declared_times.pop()
        times.append(cur_time or "4/4")

        if i < len(key_src.keys) and key_src.keys[i]:
            f, mode = key_src.keys[i]                 # type: ignore[misc]
            minor = str(mode).lower().startswith("min")
            off = key_src.offset
            if off != (0, 0):
                f = I.written_fifths(f, minor, semitones=-off[0], steps=-off[1])
            cur_key = (f, minor)
        if cur_key is not None:
            for p in doc.parts:
                if p is key_src or not (i < len(p.keys) and p.keys[i]):
                    continue
                f, mode = p.keys[i]                   # type: ignore[misc]
                minor = str(mode).lower().startswith("min")
                off = p.offset
                if off != (0, 0):
                    f = I.written_fifths(f, minor, semitones=-off[0], steps=-off[1])
                if (f, minor) != cur_key:
                    disagreements += 1
        keys.append(cur_key or (0, False))

    if disagreements:
        doc.report.limits.append(
            f"{disagreements} 处其它 part 的写谱调号折算后与参考 part 不一致，"
            f"已按参考 part 处理（多为导出瑕疵或缺 <transpose>）")
    return times, keys


def segments(doc: ODoc, *, min_measures: int = 8) -> list[Segment]:
    """按拍号/调号变化切段。段太短的丢弃（计数在 report.limits 里）。"""
    if doc.report.rejected:
        return []
    grid = _global_grid(doc)
    if grid is None:
        return []
    times, keys = grid
    n = len(times)
    if n == 0:
        return []

    cuts = [0]
    for i in range(1, n):
        if times[i] != times[i - 1] or keys[i] != keys[i - 1]:
            cuts.append(i)
    cuts.append(n)

    out: list[Segment] = []
    short = 0
    for a, b in zip(cuts, cuts[1:]):
        if b - a < min_measures:
            short += 1
            continue
        out.append(Segment(index=len(out), start=a, end=b,
                           time=times[a], fifths=keys[a][0], minor=keys[a][1]))
    if short:
        doc.report.limits.append(f"{short} 段短于 {min_measures} 小节，已丢弃")
    if len(out) > 1:
        doc.report.limits.append(
            f"按拍号/调号变化切成 {len(out)} 段（文本格式只有全局拍号与调号）")
    doc.report.segments = len(out)
    return out


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------

def _to_concert(pitch: str, offset: tuple[int, int]) -> str:
    """写谱音高 → 实音。offset 为 (0,0) 时原样返回（省一次往返）。"""
    if offset == (0, 0):
        return pitch
    m = re.match(r"^([A-G])(bb|b|##|#)?(\d)$", pitch)
    if not m:
        return pitch
    letter, acc_txt, octave = m.group(1), m.group(2) or "", int(m.group(3))
    acc = {"bb": -2, "b": -1, "": 0, "#": 1, "##": 2}[acc_txt]
    midi = (octave + 1) * 12 + I.LETTER_SEMITONE[letter] + acc
    step = I.step_of(letter, octave)
    nl, no, nm = I.transpose(letter, octave, midi, offset[0], offset[1])
    nstep = I.step_of(nl, no)
    return f"{nl}{_ACC_TXT.get(I.accidental_for(nstep, nm), '')}{no}"


def _part_ids(keys: list[str], indices: list[int | None]) -> list[str]:
    """给每条声部一个唯一、可读、能被 resolve 认出的 id。"""
    used: set[str] = set()
    out: list[str] = []
    for key, idx in zip(keys, indices):
        inst = I.BY_KEY.get(key)
        short = inst.aliases[0] if inst and inst.aliases else key
        base = f"{short}{idx}" if idx else short
        n = base
        k = 2
        while n in used:
            n = f"{base}v{k}"
            k += 1
        used.add(n)
        out.append(n)
    return out


def _resolve_ambiguous(m: I.NameMatch, keys: set[str]) -> str:
    a = m.ambiguous
    if a == "voice-letter":
        return {"s": "soprano", "a": "alto", "t": "tenor", "b": "bass-voice"}.get(
            m.normalized.strip()[:1], "")
    if a in ("bass", "basso"):
        # 有合唱声部而没有低音提琴 → 这是男低音声部；否则按低音提琴。
        # 早期版本在「低音提琴已经出现过」时返回空串，把 27 条 'Bass' 声部
        # 整条丢掉 —— 重复的乐器由 _part_ids 自动加 v2 后缀，不该丢音乐。
        choral = bool(keys & {"soprano", "alto", "tenor"})
        if choral and "contrabass" not in keys:
            return "bass-voice"
        return "contrabass"
    if a == "baritone":
        return "bass-voice" if (keys & {"soprano", "alto", "tenor"}) else "contrabass"
    return ""


def _hdr(value: str, limit: int = 120) -> str:
    """谱头值必须**单行**。

    真实语料里 part 名会带换行（'Tromba\nin'），直接拼进 `# name:` 会把一行
    劈成两行：往返失败、而且谱面看起来只是「多了一行怪文本」。
    """
    out = re.sub(r"\s+", " ", str(value or "")).strip()
    return out[:limit]


def _dur_text(d: Fraction) -> str:
    """四分音符数 → `d=` 值。分母是 1 时写成整数，与仓库里手写的谱一致。"""
    s = _fmt_dur(d)
    num, _, den = s.partition("/")
    return num if den == "1" else s


def _beats_of(time_sig: str) -> Fraction:
    try:
        num, den = str(time_sig).split("/", 1)
        return Fraction(int(num)) * 4 / int(den)
    except (ValueError, ZeroDivisionError):
        return Fraction(4)


# 小节时值溢出（源谱如此）的容忍上限，单位四分音符。
# 1/160 拍这种是连音符取整的累积误差，夹紧最后一个事件即可；超过它就是
# 源谱把多个小节塞进了一个 <measure>，**不能猜**该怎么切 —— 整段拒收。
OVERFLOW_TOLERANCE = Fraction(1, 25)


def _lane_lines(ordered: list[OEvent], beats: Fraction, *, pid: str,
                bar_no: int, off: tuple[int, int], multi: bool,
                staff_value: str, report: ImportReport) -> list[str] | None:
    """一条时间线 → 若干行。返回 None 表示这一段必须拒收（原因写进 report）。"""
    tag = f"[{staff_value}] " if multi else ""
    end = max((e.onset + e.dur for e in ordered), default=Fraction(0))
    # 同一时间线内事件重叠 = 源谱用 <backup> 在同一个 voice 里写了并行声部。
    # 文本格式每条时间线只有一串事件，表达不了。
    reach = Fraction(0)
    for ev in ordered:
        if ev.onset < reach:
            report.rejected = (
                f"{pid} 第 {bar_no} 小节{tag}有重叠事件"
                f"（{ev.onset} 拍处，早于前一个事件的结束 {reach} 拍）"
                f"：源谱在同一个 voice 里写了并行声部，文本格式无法表达")
            return None
        reach = max(reach, ev.onset + ev.dur)
    over = end - beats
    if over > OVERFLOW_TOLERANCE:
        # 源谱把多个小节塞进了一个 <measure>。文本格式的小节边界是硬的
        # （build_oscore 一遇到越界事件就新开小节，后面全部错位），
        # 而切分点无从推断 —— 拒收，而不是猜。
        report.rejected = (
            f"{pid} 第 {bar_no} 小节{tag}时值超出 {over} 拍"
            f"（源谱如此，疑似多小节合并，无法安全切分）")
        return None
    clamp = over if over > 0 else Fraction(0)
    if clamp:
        report.clamped += 1
        report.limits.append(
            f"{pid} 第 {bar_no} 小节{tag}时值超出 {clamp} 拍"
            f"（连音符取整，已夹紧末尾事件）")
        # 从末尾往前扣，**只扣休止符**：把音符缩短或删掉会改音乐，
        # 而溢出只是前面连音符取整的累积误差，扣休止符不损失任何信息。
        remaining = clamp
        kept: list[OEvent] = []
        for ev in reversed(ordered):
            if remaining <= 0:
                kept.append(ev)
                continue
            d = ev.dur - remaining
            if d > 0:
                kept.append(replace(ev, dur=d))
                remaining = Fraction(0)
            elif not ev.pitches:
                remaining = -d              # 休止符整段抵消，不输出
            else:
                report.rejected = (
                    f"{pid} 第 {bar_no} 小节{tag}超出 {clamp} 拍，"
                    f"但末尾是音符，不能靠缩短来抵消")
                return None
        if remaining > 0:
            report.rejected = (
                f"{pid} 第 {bar_no} 小节{tag}超出 {clamp} 拍，"
                f"末尾没有足够的休止符可扣")
            return None
        ordered = list(reversed(kept))

    out: list[str] = []
    cursor = Fraction(0)
    for ev in ordered:
        if ev.onset > cursor:
            out.append(_rest_line(ev.onset - cursor, multi, staff_value))
        surface = "+".join(_to_concert(p, off) for p in ev.pitches) \
            if ev.pitches else "R"
        pieces = [surface, f"d={_dur_text(ev.dur)}"]
        if multi:
            pieces.append(f"staff={staff_value}")
        if ev.ornaments:
            pieces.append("orn=" + ",".join(ev.ornaments))
        out.append(" ".join(pieces))
        cursor = max(cursor, ev.onset + ev.dur)
    if cursor < beats:
        out.append(_rest_line(beats - cursor, multi, staff_value))
    return out


def _rest_line(dur: Fraction, multi: bool, staff_value: str) -> str:
    """补出来的休止符在两行谱表里也必须带 `staff=` —— 否则它落不到任何一条
    时间线上，那条线在谱面上就是没有休止符的空白。"""
    line = f"R d={_dur_text(dur)}"
    return f"{line} staff={staff_value}" if multi else line


def to_orchestra_text(doc: ODoc, seg: Segment, *,
                      max_drop_ratio: float = 0.25) -> tuple[str, ImportReport]:
    """一个 Segment → 管弦乐字面谱文本。丢 part 超过比例就整段拒收。"""
    report = ImportReport(
        parts_total=doc.report.parts_total,
        ties_merged=doc.report.ties_merged,
        ties_across_bar=doc.report.ties_across_bar,
        graces=doc.report.graces,
        ornaments=doc.report.ornaments,
        clef_changes=doc.report.clef_changes,
        notes=doc.report.notes,
        limits=list(doc.report.limits),
    )

    # 先给每个 part 认乐器，**再**决定怎么分声部：两行谱表的乐器（钢琴 / 管风琴）
    # 靠 `staff=treble|bass` 属性表达，本来就该是一个 part；按 (staff, voice) 拆
    # 会把它变成两个 part，谱面多出一行谱表。
    part_key: dict[str, str] = {}
    part_match: dict[str, I.NameMatch] = {}
    for part in doc.parts:
        m = I.match_name(part.name) or I.match_name(part.instrument_name)
        key = m.key
        if not key and m.ambiguous:
            key = _resolve_ambiguous(m, {k for k in part_key.values() if k})
        part_key[part.xml_id] = key
        part_match[part.xml_id] = m

    rows: list[dict] = []
    for part in doc.parts:
        key = part_key.get(part.xml_id, "")
        inst_staves = I.BY_KEY[key].staves if key else 1
        multi = max(part.staves, inst_staves) > 1
        groups: dict[object, dict] = {}
        for events in part.measures[seg.start:seg.end]:
            for ev in events:
                gk = ev.voice if multi else (ev.staff, ev.voice)
                if gk not in groups:
                    groups[gk] = {"part": part, "multi": multi,
                                  "staff": 0 if multi else ev.staff,
                                  "voice": ev.voice}
        for gk in sorted(groups, key=lambda k: (str(k))):
            rows.append(groups[gk])

    resolved: list[dict] = []
    for row in rows:
        part = row["part"]
        m = part_match[part.xml_id]
        key = part_key[part.xml_id]
        if m.non_orchestral:
            report.parts_dropped.append(f"{part.name}（非管弦乐：{m.non_orchestral}）")
            continue
        if not key:
            report.parts_dropped.append(f"{part.name}（认不出）")
            continue
        row["key"] = key
        row["match"] = m
        resolved.append(row)

    if not resolved:
        report.rejected = "没有任何 part 能认出乐器"
        return "", report
    dropped = len(rows) - len(resolved)
    if dropped > len(rows) * max_drop_ratio:
        report.rejected = (f"{dropped}/{len(rows)} 条声部认不出，超过 "
                           f"{max_drop_ratio:.0%} 上限")
        return "", report

    report.parts_kept = len({r["part"].xml_id for r in resolved})
    report.voices_split = len(resolved) - report.parts_kept

    indices = [r["match"].index for r in resolved]
    ids = _part_ids([r["key"] for r in resolved], indices)

    lines = [f"# title: {_hdr(doc.title) or 'Untitled'}"]
    if doc.composer:
        lines.append(f"# composer: {_hdr(doc.composer)}")
    if doc.rights:
        lines.append(f"# rights: {_hdr(doc.rights)}")
    letter, acc = I.tonic_of(seg.fifths, seg.minor)
    lines.append(f"# key: {letter}{_ACC_TXT.get(acc, '')} "
                 f"{'minor' if seg.minor else 'major'}")
    lines.append(f"# time: {seg.time}")
    if doc.tempo:
        lines.append(f"# tempo: {doc.tempo}")
    lines.append(f"# parts: {','.join(ids)}")

    for row, pid in zip(resolved, ids):
        part = row["part"]
        inst = I.BY_KEY[row["key"]]
        if part.staves > 2:
            # 文本格式的 `staff=` 只有 treble / bass 两个值，3 行以上的谱表
            # （罗西尼《威廉·退尔》的大提琴独奏就是 5 行）表达不了。
            report.rejected = (f"{part.name} 有 {part.staves} 行谱表，"
                               f"文本格式只支持 treble/bass 两行")
            return "", report
        lines.append(f"# part: {pid}")
        lines.append(f"# instrument: {row['key']}")
        if part.name and _hdr(part.name) != pid:
            lines.append(f"# name: {_hdr(part.name)}")
        clef = part.clef
        lines.append(f"# clef: {clef}")
        off = part.offset
        # 源谱**声明过**移调才写头。写了头就等于断言「实音 = 写谱 + 这个量」，
        # 而没声明移调时实音是未知的 —— 写一个 `0,0` 上去，会让审计把「导出漏了
        # 移调信息」当成「C 调变体」，于是低音提琴写谱 E2 被当成实音 E2，
        # 一口气报出几百条越界。
        if part.transpose_declared or part.clef_octave_declared:
            lines.append(f"# transpose: {off[0]},{off[1]}")
        if part.unpitched:
            lines.append("# unpitched: 1")
        if row["match"].players:
            report.limits.append(
                f"{part.name} 一份谱覆盖 {row['match'].players} 位演奏者，"
                f"无法拆成单件乐器")
        if inst.transposing and not (part.transpose_declared
                                     or part.clef_octave_declared):
            # 乐器表认为它移调，文件却既没有 <transpose> 也没有谱号八度变化。
            # **不猜**：C 调小号 / C 调单簧管本来就移调为 0，猜错比不猜更糟。
            # 文本里不写 `# transpose:` 头 —— 审计据此知道这个 part 实音未知。
            report.limits.append(
                f"{row['key']} 在乐器表里是移调乐器，但这份谱没给移调信息，"
                f"按不移调导入（可能是 C 调变体，也可能是导出漏了）")

        beats = _beats_of(seg.time)
        # 时间线：两行谱表按 staff 分成两条（`staff=treble` / `staff=bass`），
        # 单行谱表只有一条。**每条线各自补休止符、各自守恒** —— 合并成一条
        # 补，补出来的休止符落不到任何一条线上，谱面那半小节就是空白。
        if row["multi"]:
            staff_ids = list(range(1, max(2, part.staves) + 1))
        else:
            staff_ids = [row["staff"]]
        for mi in range(seg.start, seg.end):
            events = part.measures[mi] if mi < len(part.measures) else []
            lanes: dict[int, list[OEvent]] = {sid: [] for sid in staff_ids}
            for e in events:
                if e.voice != row["voice"] or e.staff not in lanes:
                    continue
                lanes[e.staff].append(e)
            for sid in staff_ids:
                label = "bass" if sid == 2 else "treble"
                ordered = sorted(lanes[sid], key=lambda e: e.onset)
                lane = _lane_lines(ordered, beats, pid=pid, bar_no=mi + 1,
                                   off=off, multi=row["multi"],
                                   staff_value=label, report=report)
                if lane is None:
                    return "", report
                lines.extend(lane)
            lines.append("|")
    if report.ties_across_bar:
        report.limits.append(
            f"{report.ties_across_bar} 处跨小节连音线保留为两个音"
            f"（文本格式的事件时值不能跨小节）")
    if report.clef_changes:
        report.limits.append(
            f"{report.clef_changes} 处中途换谱号未表达（文本格式没有中途换谱号）")
    report.limits = list(dict.fromkeys(report.limits))
    return "\n".join(lines) + "\n", report


def convert_orchestra(source: str | Path, *, min_measures: int = 8
                      ) -> list[Segment]:
    """MusicXML → 若干段管弦乐文本。空列表表示拒收（原因在 doc.report）。"""
    doc = parse_orchestra(source)
    out: list[Segment] = []
    for seg in segments(doc, min_measures=min_measures):
        text, report = to_orchestra_text(doc, seg)
        seg.text = text
        seg.report = report
        if text:
            out.append(seg)
    return out


__all__ = ["OEvent", "OPart", "ODoc", "ImportReport", "Segment",
           "parse_orchestra", "segments", "to_orchestra_text", "convert_orchestra"]
