"""《长明》式华丽小品的共用织体工具。

三个函数把"和声—织体—力度"拆开：
* `deg_midi/deg_name`：按调内拼写给音（避免同音级两种拼写触发交叉关系）；
* `rh_bar/lh_bar`：四级织体（L1 单线琶音 → L4 八度和弦），每小节固定 16 个十六分；
* `assemble`：按段落计划拼装，统一踏板（每小节一换）与力度记号。

四级织体刻意把"加密"做成可听出来的层级：L1 只有一条线，L2 加三度与十六分填隙，
L3 上三音和弦，L4 高低音区同时加八度——**靠音区拉开而不是堆音符**，避免糊成一片。
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
MAJOR = (0, 2, 4, 5, 7, 9, 11)
MINOR = (0, 2, 3, 5, 7, 8, 10)


@dataclass(frozen=True)
class Key:
    tonic: int
    scale: tuple[int, ...]
    spell: dict[int, str]
    label: str

    def name(self, midi: int) -> str:
        return f"{self.spell.get(midi % 12, NAMES[midi % 12])}{midi // 12 - 1}"

    def deg(self, degree: int, base: int) -> int:
        return base + self.scale[degree % 7] + 12 * (degree // 7)

    def note(self, degree: int, base: int) -> str:
        return self.name(self.deg(degree, base))


KEYS = {
    "d_minor": Key(62, MINOR, {10: "Bb"}, "D Minor"),
    "c_minor": Key(60, MINOR, {3: "Eb", 8: "Ab", 10: "Bb"}, "C Minor"),
    "g_minor": Key(67, MINOR, {3: "Eb", 10: "Bb"}, "G Minor"),
    "b_minor": Key(59, MINOR, {}, "B Minor"),
    "e_minor": Key(64, MINOR, {}, "E Minor"),
    "d_major": Key(62, MAJOR, {10: "Bb"}, "D Major"),
    "c_major": Key(60, MAJOR, {3: "Eb", 8: "Ab", 10: "Bb"}, "C Major"),
    "g_major": Key(67, MAJOR, {3: "Eb", 10: "Bb"}, "G Major"),
    "b_major": Key(59, MAJOR, {}, "B Major"),
    "e_major": Key(64, MAJOR, {}, "E Major"),
}


def _e(pitch: str, dur: str, *flags: str) -> str:
    return " ".join([pitch, f"d={dur}", *flags])


def _s(pitch: str, *flags: str) -> str:
    return _e(pitch, "1/16", *flags)


def rh_bar(k: Key, degree: int, level: int, base: int, motif: tuple[int, ...]) -> list[str]:
    """右手一小节：16 个十六分，随 level 加密。"""
    out: list[str] = []
    for beat in range(4):
        top = k.note(degree + motif[beat % len(motif)], base)
        octave = k.note(degree + motif[beat % len(motif)] + 7, base)
        if level == 1:
            out.append(_s(top))
            for i in range(3):
                out.append(_s(k.note(degree + (0, 2, 4, 2)[i], base - 12)))
        elif level == 2:
            out.append(_e(top, "1/8"))
            out.append(_s(k.note(degree + 2, base)))
            out.append(_s(k.note(degree + 4, base)))
        elif level == 3:
            out.append(_e("+".join((k.note(degree, base), k.note(degree + 2, base),
                                    k.note(degree + 4, base + 12))), "1/8"))
            out.append(_s(k.note(degree + 4, base)))
            out.append(_s(k.note(degree + 7, base)))
        else:
            out.append(_e("+".join((k.note(degree, base), octave,
                                    k.note(degree + 2, base + 12))), "1/8"))
            out.append(_s(k.note(degree + 4, base + 12)))
            out.append(_s(k.note(degree + 2, base + 12)))
    return out


def lh_bar(k: Key, degree: int, level: int, base: int) -> list[str]:
    """左手一小节：从全音符根音到八度八分。"""
    if level == 1:
        return [_e(k.note(degree, base), "1")]
    if level == 2:
        return [_e(k.note(degree, base), "1/2"), _e(k.note(degree + 4, base), "1/2")]
    if level == 3:
        return [_e(k.note(degree, base), "1/4"), _e(k.note(degree, base + 12), "1/4"),
                _e(k.note(degree + 4, base), "1/4"), _e(k.note(degree, base + 12), "1/4")]
    return [_e(k.note(degree if i % 2 == 0 else degree + 4, base + (12 if i % 2 else 0)), "1/8")
            for i in range(8)]


def _attach(bars: list[tuple[list[str], list[str]]], flags: tuple[str, ...],
            first: bool, last: bool) -> list[tuple[list[str], list[str]]]:
    out = []
    for i, (rh, lh) in enumerate(bars):
        ped = "ped=down" if (i == 0 and first) else "ped=change"
        dyn = flags if i == 0 else ()
        rh = [rh[0] + f" {ped}" + ((" " + " ".join(dyn)) if dyn else "")] + rh[1:]
        out.append((rh, lh))
    if last:
        rh, lh = out[-1]
        out[-1] = ([*rh[:-1], rh[-1] + " ped=up"], lh)
    return out


def assemble(k: Key, plan, motif, base_rh: int, base_lh: int) -> tuple[list[tuple[str, list]], int]:
    """plan: [(段名, [(和弦级数, level, flags), ...]), ...]"""
    sections = []
    total = 0
    for idx, (name, bars) in enumerate(plan):
        built = []
        for degree, level, _flags in bars:
            built.append((rh_bar(k, degree, level, base_rh, motif), lh_bar(k, degree, level, base_lh)))
        flags = bars[0][2] if bars else ()
        sections.append((name, _attach(built, flags, first=(idx == 0), last=False)))
        total += len(built)
    return sections, total


def finish(sections: list[tuple[str, list]], final_pitches: list[str]) -> list[tuple[str, list]]:
    """给最后一小节加终止和弦并抬踏板。"""
    rh, lh = sections[-1][1][-1]
    sections[-1][1][-1] = ([_e("+".join(final_pitches), "1", "ped=up")],
                           [_e(lh[0].split()[0], "1")])
    return sections


def render(head: list[str], sections, total: int) -> str:
    form = "-".join(f"{name}({len(bars)})" for name, bars in sections)
    lines = [h.format(form=form, total=total) if "{" in h else h for h in head]
    for voice in ("rh", "lh"):
        lines.append(f"# voice: {voice}")
        for _name, bars in sections:
            for rh, lh in bars:
                lines.extend(rh if voice == "rh" else lh)
                lines.append("|")
    return "\n".join(lines) + "\n"


def check(sections, whole: Fraction = Fraction(1)) -> None:
    for name, bars in sections:
        for rh, lh in bars:
            for voice, evs in (("rh", rh), ("lh", lh)):
                total = sum((Fraction(e.split("d=")[1].split()[0]) for e in evs), Fraction(0))
                if total != whole:
                    raise ValueError(f"{name} {voice} 小节时值 {total} != {whole}: {evs}")


def flat(prog: list[int], bars: int, level: int, flags: tuple[str, ...] = ()):
    return [(prog[i % len(prog)], level, flags) for i in range(bars)]


def ramp(prog: list[int], bars: int, start: int, end: int, flags: tuple[str, ...] = ()):
    out = []
    for i in range(bars):
        t = i / (bars - 1) if bars > 1 else 1.0
        out.append((prog[i % len(prog)], round(start + (end - start) * t), flags))
    return out
