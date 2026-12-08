"""层次化宏指令（Macro-IR）：把"逐音符平铺"压成"一条声明"。

文档 5.1 的问题：16 小节钢琴伴奏逐音符展开是 64–128 个 <EV:note> 节点，
大模型写到 64 小节就开始截断。解法不是让模型写得更快，而是让**表示层更密**：

    %pattern id=p1 template=alberti_bass chords=C,Am,F,G7 bars=4 voice=lh
    %motif   id=m1 notes=C5:1,E5:1,G5:2
    %motif_ref motif=m1 transpose=2 variation=sequence voice=rh
    %repeat  bars=1-4 times=2

一条宏指令 = 一个确定性的展开函数。模型只写意图，音符由引擎生成，
所以"压缩"不会牺牲无损：字面层（宏指令原文）与展开层（IRNode 序列）
各自有 sha256，两层都能独立校验。

设计要点：
  * 展开发生在**编译前**（文本级），所以展开结果与手写的谱面完全同构，
    不需要给引擎加任何宏专用分支；
  * 宏指令只在文本层出现，编译后是 `pattern` / `motif_ref` / `repeat`
    节点，decompile 原样吐回——字面往返仍然逐字相等；
  * 没写宏指令的谱文本走快速通道，一个字节都不动。
"""

from __future__ import annotations

import math
import re
import hashlib
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Iterable, Sequence

MACRO_PREFIX = "%"
MACRO_TYPES = ("pattern", "motif_ref", "repeat", "motif")

_STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# 和弦后缀 → 相对根音的半音集合（不含根音）
_QUALITY = {
    "": (4, 7), "maj": (4, 7), "M": (4, 7),
    "m": (3, 7), "min": (3, 7), "-": (3, 7),
    "7": (4, 7, 10), "maj7": (4, 7, 11), "M7": (4, 7, 11),
    "m7": (3, 7, 10), "min7": (3, 7, 10),
    "dim": (3, 6), "dim7": (3, 6, 9), "m7b5": (3, 6, 10),
    "aug": (4, 8), "sus4": (5, 7), "sus2": (2, 7),
    "add9": (4, 7, 14), "9": (4, 7, 10, 14), "maj9": (4, 7, 11, 14),
}


def _frac_text(beats: float) -> str:
    """拍数 → 谱面的 d= 字面（全音符比例，且是 1/n 或 n/m 形式）。"""
    f = Fraction(beats).limit_denominator(64) / 4
    return f"{f.numerator}/{f.denominator}"


def _midi(name: str) -> int | None:
    m = re.match(r"^([A-G])([#b]?)(-?\d)$", str(name).strip())
    if not m:
        return None
    letter, acc, octave = m.groups()
    delta = 1 if acc == "#" else (-1 if acc == "b" else 0)
    return (int(octave) + 1) * 12 + _STEP[letter] + delta


def _name(midi: int) -> str:
    return f"{_NAMES[midi % 12]}{midi // 12 - 1}"


def parse_chord(symbol: str, octave: int = 3) -> list[int]:
    """`Am` / `G7` / `F#m7` / `C/E` → 从低到高的 MIDI 列表。"""
    sym = str(symbol or "").strip()
    if not sym:
        return []
    bass_letter = ""
    if "/" in sym:
        sym, bass_letter = sym.split("/", 1)
        bass_letter = bass_letter.strip()
    m = re.match(r"^([A-G])([#b]?)(.*)$", sym)
    if not m:
        return []
    letter, acc, rest = m.groups()
    root_pc = _STEP[letter] + (1 if acc == "#" else -1 if acc == "b" else 0)
    intervals = _QUALITY.get(rest.strip(), _QUALITY.get(rest.strip().lower(), (4, 7)))
    root = (octave + 1) * 12 + root_pc
    out = [root] + [root + i for i in intervals]
    if bass_letter:
        bm = re.match(r"^([A-G])([#b]?)$", bass_letter)
        if bm:
            bpc = _STEP[bm.group(1)] + (1 if bm.group(2) == "#" else -1 if bm.group(2) == "b" else 0)
            bass = (octave + 1) * 12 + bpc
            while bass > root:
                bass -= 12
            out = [bass] + [p for p in out if p != bass]
    return sorted(out)


def _parallel(a: Sequence[str], b: Sequence[str], sep: str) -> list[str]:
    """两条等长序列 → 和弦符号文本（对应规则里的 stack.separator）。"""
    return [sep.join(pair) for pair in zip(a, b)]


PATTERNS = ("alberti_bass", "broken_chord", "block_chord", "waltz",
            "arpeggio_updown", "pulse")


def pattern_events(template: str, chord: str, beats: float, octave: int = 3
                   ) -> list[tuple[list[str], float]]:
    """织体模板 → [(音名列表, 时值拍数)]，时值之和恰好等于 beats。"""
    midis = parse_chord(chord, octave)
    if not midis:
        return [([], beats)]
    root = midis[0]
    third = midis[1] if len(midis) > 1 else root + 4
    fifth = midis[2] if len(midis) > 2 else root + 7
    top = midis[-1] + 12

    def n(ms: Iterable[int]) -> list[str]:
        return [_name(x) for x in ms]

    if template == "alberti_bass":
        cell = [root, fifth, third, fifth]
        steps = max(1, int(round(beats * 2)))          # 八分音符
        unit = beats / steps
        return [(n([cell[i % 4]]), unit) for i in range(steps)]

    if template == "broken_chord":
        steps = max(1, int(round(beats)))              # 四分音符
        unit = beats / steps
        cell = [root, third, fifth, top]
        return [(n([cell[i % 4]]), unit) for i in range(steps)]

    if template == "block_chord":
        steps = max(1, int(round(beats)))
        unit = beats / steps
        return [(n(midis), unit) for _ in range(steps)]

    if template == "waltz":
        steps = max(1, int(round(beats)))
        unit = beats / steps
        out: list[tuple[list[str], float]] = [(n([root]), unit)]
        for _ in range(steps - 1):
            out.append((n(midis[1:] or midis), unit))
        return out

    if template == "arpeggio_updown":
        steps = max(2, int(round(beats * 2)))
        unit = beats / steps
        seq = [root, third, fifth, top, top, fifth, third, root]
        return [(n([seq[i % 8]]), unit) for i in range(steps)]

    # pulse
    steps = max(1, int(round(beats * 2)))
    unit = beats / steps
    return [(n([root]), unit) for _ in range(steps)]


# ---------------------------------------------------------------- 文本展开

@dataclass
class MacroReport:
    macroLines: int = 0
    patterns: int = 0
    motifs: int = 0
    refs: int = 0
    repeats: int = 0
    barsFromMacros: int = 0
    eventLines: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def tokensBefore(self) -> int:
        """逐音符平铺的 Token 估算：每个音符行约 3 个 token（音名 + d= + 换行）。"""
        return self.eventLines * 3

    @property
    def tokensAfter(self) -> int:
        return self.macroLines * 8

    @property
    def compression(self) -> float:
        return round(self.tokensBefore / max(1, self.tokensAfter), 2)

    def to_dict(self) -> dict:
        return {
            "macroLines": self.macroLines, "patterns": self.patterns,
            "motifs": self.motifs, "refs": self.refs, "repeats": self.repeats,
            "barsFromMacros": self.barsFromMacros, "expandedEventLines": self.eventLines,
            "tokensBefore": self.tokensBefore, "tokensAfter": self.tokensAfter,
            "compression": self.compression, "errors": self.errors,
        }


def _params(rest: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in rest.split():
        if "=" in item:
            k, v = item.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _parse_notes(spec: str) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        pitch, _, dur = part.partition(":")
        out.append((pitch.strip(), float(dur) if dur.strip() else 1.0))
    return out


def _split_bars(events: list[tuple[list[str], float]], beats: float
                ) -> list[list[tuple[list[str], float, bool]]]:
    """把事件流按拍数切成整小节。

    跨小节线的长音被拆成两段，**前一段**带 tied=True——`tie` 的语义是"本音
    连到下一个小节里的同一个音"，标记必须落在被连接的那一头，否则连音线会
    从后一段往后再找音，找不到就整条丢掉。
    """
    bars: list[list[tuple[list[str], float, bool]]] = [[]]
    acc = 0.0
    for pitches, dur in events:
        ps = [pitches] if isinstance(pitches, str) else list(pitches)
        left = dur
        pieces: list[tuple[int, float]] = []      # (小节下标, 这一片占几拍)
        while left > 1e-9:
            room = beats - acc
            take = min(left, room)
            pieces.append((len(bars) - 1, take))
            acc += take
            left -= take
            if acc >= beats - 1e-9:
                bars.append([])
                acc = 0.0
        for k, (bi, take) in enumerate(pieces):
            bars[bi].append((ps, take, k < len(pieces) - 1))
    if bars and not bars[-1]:
        bars.pop()
    if bars:
        total = sum(d for _, d, _ in bars[-1])
        if beats - total > 1e-9:
            bars[-1].append((["R"], beats - total, False))
    return [b for b in bars if b]


def _format_bar(bar: Sequence[tuple[list[str], float, bool]]) -> list[str]:
    lines = []
    for pitches, dur, tied in bar:
        token = "+".join(pitches) if pitches else "R"
        extra = f" d={_frac_text(dur)}"
        if tied:
            extra += " tie=1"
        lines.append(f"{token}{extra}")
    return lines


@dataclass
class _VoiceBlock:
    name: str
    measures: list[list[str]] = field(default_factory=list)   # 每小节的原始行
    pending: list[str] = field(default_factory=list)

    def close_measure(self) -> None:
        if self.pending:
            self.measures.append(self.pending)
            self.pending = []


def _measure_dur(lines: Iterable[str]) -> float:
    total = 0.0
    for line in lines:
        m = re.search(r"d=(\S+)", line)
        if not m:
            total += 1.0
            continue
        raw = m.group(1)
        try:
            f = Fraction(raw)
            total += float(f) * 4
        except (ValueError, ZeroDivisionError):
            total += 1.0
    return total


def expand_text(text: str, beats: float = 4.0, sep: str = "+",
                voice_default: str = "rh") -> tuple[str, MacroReport]:
    """把宏指令展开成逐音符谱面文本。没有宏指令时原样返回。"""
    report = MacroReport()
    if MACRO_PREFIX not in text:
        return text, report

    headers: list[str] = []
    blocks: dict[str, _VoiceBlock] = {}
    order: list[str] = []
    repeats: list[tuple[int, int, int, str]] = []
    motifs: dict[str, list[tuple[str, float]]] = {}
    current: str | None = None
    had_voice_marker = False

    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            key = stripped.lstrip("#").partition(":")[0].strip().lower()
            if key == "voice":
                had_voice_marker = True
                current = stripped.partition(":")[2].strip().lower() or voice_default
                if current not in blocks:
                    blocks[current] = _VoiceBlock(current)
                    order.append(current)
                blocks[current].close_measure()
                continue
            headers.append(line)
            continue
        if stripped == "|":
            name = current or voice_default
            blk = blocks.setdefault(name, _VoiceBlock(name))
            if name not in order:
                order.append(name)
            blk.close_measure()
            continue
        if stripped.startswith(MACRO_PREFIX):
            report.macroLines += 1
            head, _, rest = stripped[1:].partition(" ")
            params = _params(rest)
            kind = head.strip().lower()
            # 声部归属：显式 voice= 优先，其次靠 `# voice:` 段标记，最后才用默认值。
            # 不认 voice= 的话，`%pattern … voice=lh` 会静默写进右手，
            # 左手整段伴奏凭空消失，而错误列表里一个字都没有。
            # `%repeat` 是例外：它的 voice= 是"复制哪几个声部"的选择子
            # （可以是 all），不该凭空建出一个叫 all 的空声部。
            if kind == "repeat":
                name = (current or voice_default).lower()
            else:
                name = (params.get("voice") or current or voice_default).lower()
            blk = blocks.setdefault(name, _VoiceBlock(name))
            if name not in order:
                order.append(name)

            if kind == "pattern":
                report.patterns += 1
                tpl = params.get("template", "alberti_bass")
                if tpl not in PATTERNS:
                    report.errors.append(f"未知织体模板 {tpl}（可选 {', '.join(PATTERNS)}）")
                    continue
                chords = [c for c in params.get("chords", "C").split(",") if c]
                bars = int(params.get("bars", len(chords)) or len(chords))
                octave = int(params.get("octave", 3))
                dyn = params.get("dyn", "")
                slur = params.get("slur", "")
                for bi in range(bars):
                    evs = pattern_events(tpl, chords[bi % len(chords)], beats, octave)
                    parsed = [([p for p in ps], d) for ps, d in evs]
                    barsplit = _split_bars(parsed, beats)
                    for bar in barsplit:
                        lines = _format_bar(bar)
                        if dyn and lines:
                            lines[0] += f" dyn={dyn}"
                        if slur and len(lines) > 1:
                            lines[0] += " slurStart=true"
                            lines[-1] += " slurEnd=true"
                        blk.measures.append(lines)
                    report.barsFromMacros += len(barsplit)
                continue

            if kind == "motif":
                report.motifs += 1
                mid = params.get("id", "m1")
                motifs[mid] = _parse_notes(params.get("notes", ""))
                continue

            if kind == "motif_ref":
                report.refs += 1
                mid = params.get("motif", "m1")
                if mid not in motifs:
                    report.errors.append(f"引用了未定义的动机 {mid}")
                    continue
                seq = list(motifs[mid])
                variation = params.get("variation", "")
                transpose = int(params.get("transpose", 0) or 0)
                times = max(1, int(params.get("times", 1) or 1))
                if variation == "retrograde":
                    seq = list(reversed(seq))
                elif variation == "inversion" and seq:
                    base = _midi(seq[0][0]) or 60
                    seq = [(_name(2 * base - (_midi(p) or base)), d) for p, d in seq]
                elif variation == "diminution":
                    seq = [(p, max(0.125, d / 2)) for p, d in seq]
                elif variation == "augmentation":
                    seq = [(p, d * 2) for p, d in seq]
                elif variation == "ornament" and seq:
                    orn: list[tuple[str, float]] = []
                    for p, d in seq:
                        pm = _midi(p)
                        if d >= 1.0 and pm is not None:
                            orn.append((_name(pm + 2), min(0.25, d / 4)))
                            orn.append((p, d - min(0.25, d / 4)))
                        else:
                            orn.append((p, d))
                    seq = orn
                for rep in range(times):
                    step = transpose + (rep * 2 if variation == "sequence" else 0)
                    shifted = []
                    for p, d in seq:
                        pm = _midi(p)
                        shifted.append((_name(pm + step) if pm is not None else p, d))
                    barsplit = _split_bars(shifted, beats)
                    for bar in barsplit:
                        blk.measures.append(_format_bar(bar))
                    report.barsFromMacros += len(barsplit)
                continue

            if kind == "repeat":
                report.repeats += 1
                rng = params.get("bars", "1-1")
                a, _, b = rng.partition("-")
                start = int(a or 1)
                end = int(b or a or 1)
                times = max(1, int(params.get("times", 2) or 2))
                target = params.get("voice", name).lower()
                repeats.append((start, end, times, target))
                continue

            report.errors.append(f"未知宏指令 %{kind}")
            continue

        name = current or voice_default
        blk = blocks.setdefault(name, _VoiceBlock(name))
        if name not in order:
            order.append(name)
        blk.pending.append(stripped)

    for blk in blocks.values():
        blk.close_measure()

    # repeat：把指定小节段复制若干份，追加在该声部末尾（线性读法）
    for start, end, times, target in repeats:
        names = order if target in ("all", "*") else [target]
        for nm in names:
            blk = blocks.get(nm)
            if not blk:
                continue
            if end > len(blk.measures) or start < 1:
                report.errors.append(
                    f"%repeat bars={start}-{end} 超出 {nm} 的小节数 {len(blk.measures)}")
                continue
            chunk = blk.measures[start - 1:end]
            for _ in range(times - 1):
                blk.measures.extend([list(m) for m in chunk])
            report.barsFromMacros += len(chunk) * (times - 1)

    out: list[str] = list(headers)
    for nm in order:
        blk = blocks[nm]
        if not blk.measures:
            continue
        if had_voice_marker:
            out.append(f"# voice: {nm}")
        for measure in blk.measures:
            out.extend(measure)
            out.append("|")
        report.eventLines += sum(len(m) for m in blk.measures)

    return "\n".join(out) + "\n", report


def expand_bundle(bundle: Any, registry: Any = None) -> tuple[Any, MacroReport]:
    """IR 层的展开视图：返回 (expanded_bundle, report)。

    字面层仍以原始 bundle 为准（宏指令原文逐字保留），这里给渲染与乐理
    提供"展开后"的视图，并在 metadata 里记下双层 sha256。
    """
    from . import engine
    from .model import IRBundle

    data = bundle.to_dict() if hasattr(bundle, "to_dict") else dict(bundle)
    nodes = data.get("nodes") or []
    has_macro = any((n.get("type") or "") in MACRO_TYPES for n in nodes)
    inline = None
    for src in data.get("sources") or []:
        if src.get("inlineText"):
            inline = src["inlineText"]
            break
    if not has_macro or not inline or registry is None:
        return (bundle if hasattr(bundle, "to_dict") else IRBundle.from_dict(data)), MacroReport()

    system = data.get("profile") or (data.get("rule") or {}).get("id") or "cmn"
    rule = registry.get(system)
    beats = 4.0
    for n in nodes:
        if n.get("type") == "header" and str((n.get("analysis") or {}).get("key", "")).lower() == "time":
            m = re.match(r"^(\d+)\s*/\s*(\d+)$", str((n.get("analysis") or {}).get("value", "")))
            if m:
                beats = int(m.group(1)) * 4.0 / int(m.group(2))
    sep = str((rule.decoder.get("stack") or {}).get("separator", "+"))

    text, report = expand_text(inline, beats=beats, sep=sep)
    if report.errors:
        return (bundle if hasattr(bundle, "to_dict") else IRBundle.from_dict(data)), report
    expanded = engine.compile_score(text, system, registry,
                                    source_uri="macro://expanded", title=data.get("metadata", {}).get("title"))
    expanded.metadata["macroExpanded"] = True
    expanded.metadata["surfaceSha256"] = hashlib.sha256(inline.encode("utf-8")).hexdigest()
    expanded.metadata["expandedSha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    expanded.metadata["macroReport"] = report.to_dict()
    return expanded, report


def effective_bundle(bundle: Any, registry: Any = None) -> Any:
    """渲染 / 乐理 / 校验统一入口：有宏就展开，没有就原样返回。"""
    data = bundle.to_dict() if hasattr(bundle, "to_dict") else bundle
    if not isinstance(data, dict):
        return bundle
    if not any((n.get("type") or "") in MACRO_TYPES for n in data.get("nodes") or []):
        return bundle
    out, _ = expand_bundle(bundle, registry)
    return out
