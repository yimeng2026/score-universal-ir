"""《十二月的雨》——一首为钢琴写的三拍子小曲（A 小调）。

这首曲子不是"随机生成"的：调性、曲式、和声进行、旋律动机、左右手织体
全部是明确写下来的音乐决定，脚本只负责两件机械的事：

  1. 把和声符号展开成左手音型（避免手写时值加错）；
  2. 输出 Score Universal IR 的 piano 谱面文本，交给系统编译 / 校验 / 渲染。

曲式：A(1-8) — A'(9-16) — B(17-25, C 大调) — A''(26-33) — Coda(34-36)
和声：Am F C G | Am Dm E Am（A 段）→ C G/B Am Em/G F C/G Dm G E（B 段）

运行：python compositions/december_rain.py
"""

from __future__ import annotations

from pathlib import Path

BEATS_PER_BAR = 3.0

# ---------------------------------------------------------------------------
# 和声：低音 + 柱式和弦 + 八分音符分解音型
# ---------------------------------------------------------------------------

CHORDS = {
    "Am":   {"bass": "A2", "block": ["E3", "A3", "C4"], "arp": ["A2", "E3", "A3", "C4", "E4", "C4"]},
    "F":    {"bass": "F2", "block": ["C3", "F3", "A3"], "arp": ["F2", "C3", "F3", "A3", "C4", "A3"]},
    "C":    {"bass": "C3", "block": ["G3", "C4", "E4"], "arp": ["C3", "G3", "C4", "E4", "G4", "E4"]},
    "G":    {"bass": "G2", "block": ["D3", "G3", "B3"], "arp": ["G2", "D3", "G3", "B3", "D4", "B3"]},
    "Dm":   {"bass": "D3", "block": ["A3", "D4", "F4"], "arp": ["D3", "A3", "D4", "F4", "A4", "F4"]},
    "E":    {"bass": "E2", "block": ["B2", "E3", "G#3"], "arp": ["E2", "B2", "E3", "G#3", "B3", "G#3"]},
    "Em/G": {"bass": "G2", "block": ["B2", "E3", "G3"], "arp": ["G2", "B2", "E3", "G3", "B3", "G3"]},
    "G/B":  {"bass": "B2", "block": ["D3", "G3", "B3"], "arp": ["B2", "D3", "G3", "B3", "D4", "B3"]},
    "C/G":  {"bass": "G2", "block": ["C3", "E3", "G3"], "arp": ["G2", "C3", "E3", "G3", "C4", "E3"]},
    "Am/F": {"bass": "F2", "block": ["A3", "C4", "E4"], "arp": ["F2", "A3", "C4", "E4", "A4", "E4"]},
}

# ---------------------------------------------------------------------------
# 旋律：(音高, 时值) —— 每小节必须正好 3 拍
# ---------------------------------------------------------------------------

A1 = [
    ("E5", 1), ("D5", 1), ("C5", 1),          # 1  Am
    ("C5", 2), ("A4", 1),                     # 2  F
    ("E5", 1), ("G5", 1), ("E5", 1),          # 3  C
    ("D5", 3),                                # 4  G
    ("C5", 1), ("B4", 1), ("A4", 1),          # 5  Am
    ("A4", 1), ("D5", 1), ("F5", 1),          # 6  Dm
    ("E5", 1), ("B4", 1), ("G#4", 1),         # 7  E
    ("A4", 3),                                # 8  Am
]

A2 = [
    ("A5", 1), ("G5", 1), ("E5", 1),          # 9  Am
    ("F5", 2), ("C5", 1),                     # 10 F
    ("G5", 1), ("E5", 1), ("C5", 1),          # 11 C
    ("D5", 2), ("B4", 1),                     # 12 G
    ("C5", 1), ("E5", 1), ("A5", 1),          # 13 Am
    ("F5", 1), ("D5", 1), ("A4", 1),          # 14 Dm
    ("B4", 2), ("G#4", 1),                    # 15 E
    ("A4", 3),                                # 16 Am
]

B1 = [
    ("G4", 1), ("C5", 1), ("E5", 1),          # 17 C
    ("D5", 2), ("B4", 1),                     # 18 G/B
    ("C5", 1), ("E5", 1), ("A5", 1),          # 19 Am
    ("G5", 2), ("E5", 1),                     # 20 Em/G
    ("F5", 1), ("A5", 1), ("C6", 1),          # 21 F
    ("B5", 2), ("G5", 1),                     # 22 C/G
    ("A5", 1), ("F5", 1), ("D5", 1),          # 23 Dm
    ("B4", 2), ("D5", 1),                     # 24 G
    ("G#5", 1), ("E5", 1), ("B4", 1),         # 25 E（回到 A 的过渡）
]

A3 = [
    ("E5", 1), ("D5", 1), ("C5", 1),          # 26 Am
    ("C5", 2), ("A4", 1),                     # 27 F
    ("E5", 1), ("G5", 1), ("E5", 1),          # 28 C
    ("D5", 2), ("B4", 1),                     # 29 G
    ("A4", 1), ("D5", 1), ("F5", 1),          # 30 Dm
    ("E5", 1), ("B4", 1), ("G#4", 1),         # 31 E
    ("A4", 2), ("C5", 1),                     # 32 Am
    ("E5", 3),                                # 33 Am
]

# 和声：与上面每小节一一对应
HARMONY = {
    "A1": ["Am", "F", "C", "G", "Am", "Dm", "E", "Am"],
    "A2": ["Am", "F", "C", "G", "Am", "Dm", "E", "Am"],
    "B1": ["C", "G/B", "Am", "Em/G", "F", "C/G", "Dm", "G", "E"],
    "A3": ["Am", "F", "C", "G", "Dm", "E", "Am", "Am"],
}

# 织体：waltz=低音+柱式和弦；arp=八分音符分解；wide=八度低音+柱式和弦
TEXTURE = {
    "A1": "waltz", "A2": "waltz", "B1": "arp", "A3": "wide",
}

DYNAMICS = {0: "p", 8: "mp", 16: "mf", 25: "p", 33: "pp"}


def _lh_events(chord_name: str, texture: str) -> list[tuple[str, float]]:
    ch = CHORDS[chord_name]
    if texture == "arp":
        return [(note, 0.5) for note in ch["arp"]]
    if texture == "waltz":
        block = "+".join(ch["block"])
        return [(ch["bass"], 1.0), (block, 1.0), (block, 1.0)]
    if texture == "wide":
        block = "+".join(ch["block"])
        return [(ch["bass"], 1.0), (block, 1.0), (block, 1.0)]
    raise ValueError(texture)


def _fmt_dur(beats: float) -> str:
    mapping = {0.5: "1/8", 1.0: "1/4", 1.5: "3/8", 2.0: "1/2", 3.0: "3/4", 4.0: "1"}
    if beats not in mapping:
        raise ValueError(f"无法表示的时值: {beats}")
    return mapping[beats]


def render_piano_text(
    *,
    sections: list[tuple[str, list[tuple[str, float]]]],
    harmony: dict[str, list[str]],
    texture: dict[str, str],
    dynamics: dict[int, str],
    coda: list[tuple[str, list[tuple[str, float]], list[tuple[str, float]], str]],
    headers: list[tuple[str, str]],
    marks: dict[int, dict[str, str]] | None = None,
    lh_fn=None,
) -> str:
    """marks: 小节序号（1 起）→ 附加在右手该小节首/末个音上的表情字段。

    例如 {1: {"head": "slurStart=true", "tail": "slurEnd=true"}}。
    表情层与音符层解耦：同一份旋律表，加不加记号是两次不同的排版。

    lh_fn: 可选的左手音型生成器 `lh_fn(chord, texture) -> [(音名, 拍数)]`。
    大型曲目需要比"柱式 / 分解"更细的织体（八度低音、六连八分、整小节和弦），
    调用方可以自带一套，而不必改动这个排版器。
    """
    marks = marks or {}
    """把「旋律表 + 和声 + 织体 + 尾声」排版成 piano 规则的谱面文本。

    这里只是机械劳动：切小节、校验每小节拍数、展开左手音型。
    任何一首曲子都可以调它，函数本身不认任何一首具体的曲子。
    """
    rh_bars: list[list[tuple[str, float, str | None]]] = []
    lh_bars: list[list[tuple[str, float]]] = []
    bar_index = 0

    for name, melody in sections:
        section_harmony = harmony[name]
        section_texture = texture[name]

        chunks: list[list[tuple[str, float]]] = []
        acc = 0.0
        current: list[tuple[str, float]] = []
        for pitch, dur in melody:
            current.append((pitch, float(dur)))
            acc += dur
            if abs(acc - BEATS_PER_BAR) < 1e-9:
                chunks.append(current)
                current, acc = [], 0.0
        if current or acc > 1e-9:
            raise ValueError(f"{name} 的旋律没有落在小节线上（残留 {acc} 拍）")
        if len(chunks) != len(section_harmony):
            raise ValueError(
                f"{name} 旋律 {len(chunks)} 小节，和声 {len(section_harmony)} 小节，不匹配")

        for chunk, chord in zip(chunks, section_harmony):
            dyn = dynamics.get(bar_index)
            rh_bars.append([(p, d, dyn if i == 0 else None) for i, (p, d) in enumerate(chunk)])
            lh_bars.append(lh_fn(chord, section_texture) if lh_fn
                           else _lh_events(chord, section_texture))
            bar_index += 1

    for entry in coda:
        chord, mel, bass = entry[0], entry[1], entry[2]
        dyn = entry[3] if len(entry) > 3 else ""
        rh_bars.append([(p, d, dyn if i == 0 and dyn else None) for i, (p, d) in enumerate(mel)])
        lh_bars.append(bass)

    lines = [f"# {key}: {value}" for key, value in headers]
    lines.append("# voice: rh")
    for bar_no, bar in enumerate(rh_bars, start=1):
        total = 0.0
        mk = marks.get(bar_no, {})
        for idx, (pitch, dur, dyn) in enumerate(bar):
            extra = f" d={_fmt_dur(dur)}"
            if dyn:
                extra += f" dyn={dyn}"
            if idx == 0 and mk.get("head"):
                extra += f" {mk['head']}"
            if idx == len(bar) - 1 and mk.get("tail"):
                extra += f" {mk['tail']}"
            lines.append(f"{pitch}{extra}")
            total += dur
        if abs(total - BEATS_PER_BAR) > 1e-9:
            raise ValueError(f"右手小节拍数 {total} != 3")
        lines.append("|")

    lines.append("# voice: lh")
    for bar_no, bar in enumerate(lh_bars, start=1):
        total = 0.0
        mk = marks.get(bar_no, {})
        for idx, (pitch, dur) in enumerate(bar):
            extra = f" d={_fmt_dur(dur)}"
            # 换气点有时只能落在伴奏上：引子前两小节右手整小节休止，
            # 呼吸只能记在持续的低音后面。只让右手能标换气，这段就永远
            # 被判成「段落结束没有换气」。
            if idx == 0 and mk.get("lhead"):
                extra += f" {mk['lhead']}"
            if idx == len(bar) - 1 and mk.get("ltail"):
                extra += f" {mk['ltail']}"
            lines.append(f"{pitch}{extra}")
            total += dur
        if abs(total - BEATS_PER_BAR) > 1e-9:
            raise ValueError(f"左手小节拍数 {total} != 3")
        lines.append("|")

    return "\n".join(lines) + "\n"


# 谱头与尾声：两稿共用
HEADERS: list[tuple[str, str]] = [
    ("title", "十二月的雨"),
    ("composer", "ScoreIR AI"),
    ("key", "A minor"),
    ("time", "3/4"),
    ("tempo", "Andante cantabile  ♩=72"),
    ("voices", "rh,lh"),
]

# 尾声：F - E - Am，收在加九度的主和弦上
CODA = [
    ("F", [("F5", 2), ("E5", 1)], [("F2+F3+A3+C4", 3)], "pp"),
    ("E", [("G#4", 2), ("B4", 1)], [("E2+B2+E3+G#3", 3)]),
    ("Am", [("A4+C5+E5+A5", 3)], [("A2+E3+A3+C4", 3)]),
]


def build_score() -> str:
    """第一稿（初版）：下行的三音叹息动机。"""
    return render_piano_text(
        sections=[("A1", A1), ("A2", A2), ("B1", B1), ("A3", A3)],
        harmony=HARMONY,
        texture=TEXTURE,
        dynamics=DYNAMICS,
        coda=CODA,
        headers=HEADERS,
    )


def main() -> None:
    text = build_score()
    out = Path(__file__).resolve().parent.parent / "corpus" / "scores" / "piano" / "december-rain.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    bars = text.count("|")
    print(f"written {out} | bars={bars} | lines={len(text.splitlines())}")


if __name__ == "__main__":
    main()
