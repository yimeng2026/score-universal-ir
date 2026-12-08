"""三首结构完全不同的短谱：同一套引擎，三种「长什么样」与三把尺子。

v2.9 之前四部自创作品全是「3/4、rh/lh、小调夜曲」，于是所有结构判据都是为
夜曲写的。这三首是 `scoreir/forms.py` 的**可运行证明**：

    invention-c     短篇 / 对位 / 巴洛克 / 双声部
                    主题—答题—间插—密接；靠主题进入次数成结构，不承诺单顶点
    blues-12        微型 / 爵士布鲁斯 / 大谱表
                    I-I-I-I / IV-IV-I-I / V-IV-I-I；和声方格就是结构，蓝调音不是交叉关系
    etude-ostinato  微型 / 练习曲 / 共性写作 / 大谱表
                    一个节奏型贯穿；**动机覆盖率判据必须关**，否则上行音阶能刷满分

三首都没有 `slur` / `hairpin` / `tie`：不是偷懒，是为了让「结构」这一层单独
可判。表情层的规矩在《长庚》里已经验过，混进来只会让这一层的断言失去焦点。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "corpus" / "scores" / "piano"

Measure = tuple[list[str], list[str]]          # (右手事件行, 左手事件行)
Section = tuple[str, list[Measure]]            # (段名, 小节列表)


def _n(pitch: str, dur: str, *flags: str) -> str:
    return " ".join([pitch, f"d={dur}", *flags])


def _q(pitch: str, *flags: str) -> str:
    return _n(pitch, "1/4", *flags)


def _e(pitch: str, *flags: str) -> str:
    return _n(pitch, "1/8", *flags)


def _h(pitch: str, *flags: str) -> str:
    return _n(pitch, "1/2", *flags)


def _w(pitch: str, *flags: str) -> str:
    return _n(pitch, "1", *flags)


def _bar(rh: list[str], lh: list[str]) -> Measure:
    return (rh, lh)


def _mark_last(bar: Measure) -> Measure:
    """把换气点打在段末小节右手最后一个事件上。"""
    rh, lh = bar
    if not rh:
        return bar
    head, tail = rh[:-1], rh[-1]
    return (head + [tail + " phrase=true"], lh)


def _sections_with_phrases(sections: list[Section]) -> list[Section]:
    out = []
    for name, bars in sections:
        bs = list(bars)
        bs[-1] = _mark_last(bs[-1])
        out.append((name, bs))
    return out


def _render(title: str, spec: str, key: str, time: str, tempo: str,
            sections: list[Section], *, note: str = "") -> str:
    sections = _sections_with_phrases(sections)
    form = "-".join(f"{name}({len(bars)})" for name, bars in sections)
    head = [
        f"# title: {title}",
        "# composer: ScoreIR AI",
        f"# key: {key}",
        f"# time: {time}",
        f"# tempo: {tempo}",
        "# voices: rh,lh",
        f"# form-spec: {spec}",
        f"# form: {form}",
    ]
    if note:
        head.append(f"# note: {note}")
    lines = list(head)
    for voice in ("rh", "lh"):
        lines.append(f"# voice: {voice}")
        for _name, bars in sections:
            for bar in bars:
                lines.extend(bar[0] if voice == "rh" else bar[1])
                lines.append("|")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 二部创意曲

# C 大调主题：起音 C5；答题起音 G4（下方纯四度 = -5 半音），两声部全白键。
_SUBJECT: list[list[str]] = [
    ["C5", "E5", "G5", "E5"],
    ["A5", "F5", "D5", "F5"],
    ["C5", "D5", "E5", "G5"],
    ["F5", "E5", "D5", "C5"],
]
_ANSWER: list[list[str]] = [
    ["G4", "B4", "D5", "B4"],
    ["E5", "C5", "A4", "C5"],
    ["G4", "A4", "B4", "D5"],
    ["C5", "B4", "A4", "G4"],
]
_EPISODE1: list[list[str]] = [
    ["D5", "C5", "B4", "A4"], ["G4", "A4", "B4", "C5"],
    ["D5", "E5", "F5", "E5"], ["D5", "C5", "B4", "C5"],
]
_EPISODE2: list[list[str]] = [
    ["A4", "B4", "C5", "D5"], ["E5", "F5", "G5", "F5"],
    ["E5", "D5", "C5", "B4"], ["A4", "G4", "F4", "C5"],
]
_STRETTO: list[list[str]] = [
    ["C5", "G4", "C5", "E5"], ["D5", "B4", "C5", "C5"],
]
_CODA_INV: list[list[str]] = [
    ["G4", "F5", "E5", "D5"], ["C5", "G4", "C5", "C5"],
]
_BASS_INV: tuple[tuple[str, str], ...] = (
    ("C3", "G2"), ("F3", "C3"), ("C3", "E3"), ("G2", "C3"),
    ("G2", "D3"), ("C3", "G2"), ("G2", "B2"), ("C3", "G2"),
    ("D3", "A2"), ("G2", "D3"), ("E3", "C3"), ("D3", "G2"),
    ("G2", "D3"), ("E3", "C3"), ("F3", "D3"), ("G2", "C3"),
    ("A2", "E3"), ("D3", "A2"), ("G2", "B2"), ("C3", "G2"),
    ("F3", "C3"), ("G2", "D3"), ("G2", "B2"), ("C3", "C3"),
)


def _inv_bars(groups: list[list[list[str]]]) -> list[Section]:
    """把若干「四小节一组的旋律」拼成蓝图段落，配上固定低音线。"""
    out: list[Section] = []
    k = 0
    for name, rows in groups:
        bars: list[Measure] = []
        for row in rows:
            lo, hi = _BASS_INV[k % len(_BASS_INV)]
            k += 1
            bars.append(_bar([_q(p) for p in row], [_h(lo), _h(hi)]))
        out.append((name, bars))
    return out


def build_invention() -> str:
    sections = _inv_bars([
        ("Exposition", _SUBJECT),
        ("Answer", _ANSWER),
        ("Episode1", _EPISODE1),
        ("Statement", _SUBJECT),       # 主题在属方向再次进入
        ("Episode2", _EPISODE2),
        ("Stretto", _STRETTO),
        ("Coda", _CODA_INV),
    ])
    # 第一小节给一个力度，其余不写，避免 dynamic_repeat
    rh0, lh0 = sections[0][1][0]
    sections[0][1][0] = ([rh0[0] + " dyn=mf", *rh0[1:]], lh0)
    return _render(
        "二部创意曲（C 大调 · 结构示例）", "invention", "C Major", "4/4",
        "Allegro moderato  ♩=96", sections,
        note="主题 C5 起、答题 G4 起（下方纯四度）；对位曲靠主题进入次数成结构，不设单顶点。",
    )


# ---------------------------------------------------------------- 12 小节布鲁斯

_BLUES_GRID = ("C7", "C7", "C7", "C7", "F7", "F7", "C7", "C7",
               "G7", "F7", "C7", "C7")
_CHORD = {
    "C7": "C3+E3+G3+Bb3",
    "F7": "F3+A3+C4+Eb4",
    "G7": "G3+B3+D4+F4",
}
_BLUES_RH: list[list[str]] = [
    ["C5", "Eb5", "E5", "G5"], ["Bb4", "G5", "E5", "Eb5"],
    ["C5", "E5", "G5", "Bb5"], ["G5", "E5", "Eb5", "C5"],
    ["F5", "Ab5", "A5", "C6"], ["Eb5", "C5", "A5", "Ab5"],
    ["C5", "Eb5", "E5", "G5"], ["E5", "Eb5", "C5", "C5"],
    ["G5", "F5", "D5", "B4"], ["F5", "Eb5", "C5", "A4"],
    ["C5", "E5", "G5", "Bb5"], ["G5", "E5", "Eb5", "C5"],
]


def build_blues() -> str:
    bars: list[Measure] = [
        _bar([_q(p) for p in row], [_w(_CHORD[ch])])
        for row, ch in zip(_BLUES_RH, _BLUES_GRID)
    ]
    sections: list[Section] = [
        ("Strain1", bars[0:4]), ("Strain2", bars[4:8]),
        ("Turnaround", bars[8:12]),
    ]
    rh0, lh0 = sections[0][1][0]
    sections[0][1][0] = ([rh0[0] + " dyn=f", *rh0[1:]], lh0)
    return _render(
        "十二小节布鲁斯（C · 结构示例）", "blues-12", "C Major", "4/4",
        "Shuffle  ♩=108", sections,
        note="I-I-I-I / IV-IV-I-I / V-IV-I-I；♭3 与 ♮3 同响是蓝调音，交叉关系判据在此关闭。",
    )


# ---------------------------------------------------------------- 固定音型练习曲

_ETUDE_RH: list[list[str]] = [
    ["C5", "D5", "E5", "F5"], ["G5", "F5", "E5", "D5"],
    ["C5", "D5", "E5", "G5"], ["F5", "E5", "D5", "C5"],
    ["G4", "A4", "B4", "C5"], ["D5", "C5", "B4", "A4"],
    ["G4", "A4", "B4", "D5"], ["C5", "B4", "A4", "G4"],
    ["E5", "D5", "C5", "B4"], ["A4", "B4", "C5", "D5"],
    ["E5", "F5", "G5", "A5"], ["G5", "F5", "E5", "C5"],
    ["C5", "D5", "E5", "F5"], ["G5", "F5", "E5", "D5"],
]
_ETUDE_BASS = ("C3", "G2", "C3", "C3", "G2", "D3", "G2", "C3",
               "E3", "A2", "E3", "C3", "C3", "G2", "C3")


def build_etude() -> str:
    bars: list[Measure] = []
    for i, row in enumerate(_ETUDE_RH):
        bars.append(_bar([_e(p) for p in row], [_h(_ETUDE_BASS[i])]))
    # 末两小节收束：节奏型改变，正好把「主导节奏型覆盖率」压到 14/16 = 87.5%
    bars.append(_bar([_q("C5"), _q("G4")], [_h("C3")]))
    bars.append(_bar([_h("C5")], [_h("C3")]))
    sections: list[Section] = [
        ("Figure1", bars[0:4]), ("Figure2", bars[4:8]),
        ("Figure3", bars[8:12]), ("Coda", bars[12:16]),
    ]
    rh0, lh0 = sections[0][1][0]
    sections[0][1][0] = ([rh0[0] + " dyn=p", *rh0[1:]], lh0)
    return _render(
        "固定音型练习曲（C 大调 · 结构示例）", "etude-figure", "C Major", "2/4",
        "Moderato  ♩=72", sections,
        note="同一节奏型贯穿 14/16 小节；动机覆盖率在此关闭，上行音阶不该靠它刷分。",
    )


BUILDS = {
    "invention-c.txt": build_invention,
    "blues-12.txt": build_blues,
    "etude-ostinato.txt": build_etude,
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in BUILDS.items():
        text = fn()
        (OUT / name).write_text(text, encoding="utf-8")
        print(f"{name}: {len(text.splitlines())} 行")


if __name__ == "__main__":
    main()
