"""MusicXML → 本项目的字面谱文本。

这是入口层的解耦点：所有 OMR（oemer、Audiveris、商业服务）与所有制谱软件
（MuseScore、Sibelius、Finale、Dorico）最终都吐 MusicXML。只要吃下 MusicXML，
就等于接上了整个乐谱生态，而不必绑定某一个识别引擎。

只做"标准 → 我们的字面层"这一件事，不做乐理推断；判断留给 theory 层。
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

# fifths → 调名。正数是升号调，负数是降号调。
_MAJOR_SHARP = ["C", "G", "D", "A", "E", "B", "F#", "C#"]
_MAJOR_FLAT = ["C", "F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb"]
_MINOR_SHARP = ["A", "E", "B", "F#", "C#", "G#", "D#", "A#"]
_MINOR_FLAT = ["A", "D", "G", "C", "F", "Bb", "Eb", "Ab"]

_STEP_ALTER = {"-2": "bb", "-1": "b", "0": "", "1": "#", "2": "##"}
_STAFF_VOICE = {1: "rh", 2: "lh"}


def key_name(fifths: int, mode: str | None) -> str:
    mode = (mode or "major").lower()
    n = max(-7, min(7, int(fifths)))
    if mode == "minor":
        name = _MINOR_SHARP[n] if n >= 0 else _MINOR_FLAT[-n]
        return f"{name} minor"
    name = _MAJOR_SHARP[n] if n >= 0 else _MAJOR_FLAT[-n]
    return f"{name} major"


@dataclass
class Event:
    onset: Fraction
    dur: Fraction
    pitches: list[str] = field(default_factory=list)  # ["A4", "C5"]，空表示休止
    voice: str = "rh"

    @property
    def is_rest(self) -> bool:
        return not self.pitches


@dataclass
class Part:
    name: str
    measures: list[dict[str, list[Event]]] = field(default_factory=list)


@dataclass
class ScoreDoc:
    title: str = ""
    composer: str = ""
    key: str = "C major"
    time: str = "4/4"
    tempo: str | None = None
    parts: list[Part] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def voice_names(self) -> list[str]:
        seen: list[str] = []
        for part in self.parts:
            for measure in part.measures:
                for v in measure:
                    if v not in seen:
                        seen.append(v)
        return seen

    @property
    def is_single_voice(self) -> bool:
        return len(self.voice_names) <= 1


def _text(el: ET.Element | None, path: str, default: str = "") -> str:
    if el is None:
        return default
    node = el.find(path)
    return (node.text or "").strip() if node is not None and node.text else default


def _int(el: ET.Element | None, path: str, default: int = 0) -> int:
    raw = _text(el, path)
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return default


def _pitch(note_el: ET.Element) -> str:
    pitch = note_el.find("pitch")
    if pitch is None:
        return ""
    step = _text(pitch, "step", "C").upper()
    alter = _int(pitch, "alter", 0)
    octave = _int(pitch, "octave", 4)
    return f"{step}{_STEP_ALTER.get(str(alter), '')}{octave}"


def _dur(node: ET.Element, divisions: int) -> Fraction:
    """MusicXML 的 duration 是 divisions 的整数倍；换成四分音符数。"""
    raw = _text(node, "duration", "0")
    try:
        value = Fraction(int(raw))
    except ValueError:
        value = Fraction(0)
    if divisions <= 0:
        return Fraction(0)
    return value / divisions


def parse(source: str | Path) -> ScoreDoc:
    """解析 MusicXML 文件或字符串。"""
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source
                                   and source.endswith((".xml", ".musicxml"))):
        root = ET.parse(str(source)).getroot()
    else:
        root = ET.fromstring(source)

    if root.tag == "score-timewise":
        raise ValueError("暂不支持 score-timewise，请用 MuseScore 另存为 score-partwise")

    doc = ScoreDoc()
    work = root.find("work")
    doc.title = _text(work, "work-title") or _text(root, "movement-title")
    doc.composer = _text(root, "identification/creator")

    part_names: dict[str, str] = {}
    for sp in root.findall("part-list/score-part"):
        part_names[sp.get("id", "")] = _text(sp, "part-name")

    for part_el in root.findall("part"):
        part = Part(name=part_names.get(part_el.get("id", ""), part_el.get("id", "")))
        divisions = 1
        for measure_el in part_el.findall("measure"):
            attrs = measure_el.find("attributes")
            if attrs is not None:
                if _text(attrs, "divisions"):
                    divisions = max(1, _int(attrs, "divisions", 1))
                key_el = attrs.find("key")
                if key_el is not None:
                    fifths = _int(key_el, "fifths", 0)
                    doc.key = key_name(fifths, _text(key_el, "mode", "major"))
                time_el = attrs.find("time")
                if time_el is not None:
                    doc.time = f"{_text(time_el, 'beats', '4')}/{_text(time_el, 'beat-type', '4')}"
            sound = measure_el.find("sound")
            if sound is not None and sound.get("tempo"):
                try:
                    bpm = round(float(sound.get("tempo")))
                    doc.tempo = f"\u2669={bpm}"
                except ValueError:
                    pass

            part.measures.append(_measure(measure_el, divisions, doc.warnings))
        doc.parts.append(part)

    if not doc.title:
        doc.title = "Untitled"
    return doc


def _measure(measure_el: ET.Element, divisions: int,
             warnings: list[str]) -> dict[str, list[Event]]:
    """一个小节 → {声部: [事件]}。用 backup/forward 还原多声部时间轴。"""
    events: dict[str, list[Event]] = {}
    cursor = Fraction(0)
    last: Event | None = None

    for child in measure_el:
        tag = child.tag
        if tag == "note":
            dur = _dur(child, divisions)
            is_chord = child.find("chord") is not None
            staff = _int(child, "staff", 1)
            voice_no = _text(child, "voice", "1")

            if is_chord and last is not None:
                if child.find("rest") is None:
                    last.pitches.append(_pitch(child))
                continue

            if staff == 2:
                vname = "lh"
            elif staff == 1:
                vname = "rh" if voice_no == "1" else f"rh{voice_no}"
            else:
                vname = f"v{voice_no}"

            ev = Event(onset=cursor, dur=dur, voice=vname)
            if child.find("rest") is None:
                ev.pitches.append(_pitch(child))
            if child.find("tie") is not None:
                warnings.append("含连音线（tie），已按两个音展开，发音会重复")
            events.setdefault(vname, []).append(ev)
            last = ev
            cursor += dur

        elif tag == "backup":
            cursor = max(Fraction(0), cursor - _dur(child, divisions))
            last = None
        elif tag == "forward":
            cursor += _dur(child, divisions)
            last = None

    for v in events:
        events[v].sort(key=lambda e: e.onset)
    return events


def _fmt_dur(d: Fraction) -> str:
    """四分音符数 → `d=` 值（全音符比例）。"""
    if d <= 0:
        return "1/4"
    whole = d / 4
    return f"{whole.numerator}/{whole.denominator}"


def to_text(doc: ScoreDoc, system: str | None = None, anchors: bool = False) -> str:
    """把 ScoreDoc 写成项目的字面谱文本。

    system 留空时自动选：单声部用 cmn，双声部（左右手）用 piano。
    """
    voices = doc.voice_names
    if system is None:
        system = "piano" if not doc.is_single_voice else "cmn"

    lines: list[str] = [
        f"# title: {doc.title}",
    ]
    if doc.composer:
        lines.append(f"# composer: {doc.composer}")
    lines += [
        f"# key: {doc.key}",
        f"# time: {doc.time}",
    ]
    if doc.tempo:
        lines.append(f"# tempo: {doc.tempo}")
    if not doc.is_single_voice:
        lines.append(f"# voices: {','.join(voices)}")

    for v in voices:
        if not doc.is_single_voice:
            lines.append(f"# voice: {v}")
        n_measures = max((len(p.measures) for p in doc.parts), default=0)
        for m in range(n_measures):
            row: list[Event] = []
            for part in doc.parts:
                if m < len(part.measures):
                    row.extend(part.measures[m].get(v, []))
            row.sort(key=lambda e: e.onset)
            for ev in row:
                surface = "+".join(ev.pitches) if ev.pitches else "R"
                pieces = [surface, f"d={_fmt_dur(ev.dur)}"]
                if anchors and ev.pitches:
                    pieces.append(f"anchor=p.{ev.pitches[0]}")
                lines.append(" ".join(pieces))
            lines.append("|")

    return "\n".join(lines) + "\n"


def convert(source: str | Path, system: str | None = None, anchors: bool = False) -> tuple[str, ScoreDoc]:
    doc = parse(source)
    return to_text(doc, system=system, anchors=anchors), doc
