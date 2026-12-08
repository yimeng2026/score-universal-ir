"""《琉璃夜》——一首 c 小调的夜曲，为语义审计写的第一首新曲。

为什么是夜曲
------------
前三稿（《十二月的雨》）的写法是"旋律 + 柱式和弦"，宏亮但直白。要"豪华且优雅"，
需要的不是更多的音，是**层次**：低音要有深度、内声部要会流动、高音要有光。夜曲这
个体裁恰好把这三件事都摆在明面上：

  * 左手不再是"一拍一个和弦"，而是八分音符的分解音型，一小节六个音像水波一样荡开；
  * 右手的旋律线用**弱起 + 拖腔**：长音之后接两个十六分音符的回音，这是歌剧式的
    装饰，也是"优雅"最具体的来源；
  * 和声用九度、大七、斜杠低音把它撑厚，而不是靠加大音量。

曲式（50 小节，三页 A4）
------------------------
    Intro(4)  A(8)  A'(8)  B(12)  A''(8)  Coda(10)

最高音 Eb6 第一次出现在第 28 小节（56%），在第 29 小节延续 —— 落在 0.55–0.72 的
黄金分割窗口里。再现段（A''）不重复 A，而是把 A 的骨架加厚：旋律叠低八度、左手
换成八度低音，同一个句子用更重的力气说第二遍。

这一稿和前几稿最大的不同：表情层不是"画上去的装饰"，而是**先被语义审计约束过**。

  * 圆滑线只在乐句内部连，句子在换气点上结束（不越过换气点）；
  * 每一条渐强/渐弱都落到一个小节之内的力度记号上，且方向与记号一致；
  * 引子前两小节是整小节休止，那里不画圆滑线（画了就是"给没有音的地方连线"）。

运行：python compositions/glazed_night.py
产物：corpus/scores/piano/glazed-night.txt
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from december_rain import render_piano_text  # noqa: E402

# ---------------------------------------------------------------------------
# 和声表：每个和弦给三样东西 —— 低音、内声部柱式、分解音型
# ---------------------------------------------------------------------------

CHORDS: dict[str, dict[str, object]] = {
    "Cm":   {"bass": "C3",  "block": ["G3", "C4", "Eb4"],
             "arp": ["C3", "G3", "C4", "Eb4", "G4", "Eb4"]},
    "Ab":   {"bass": "Ab2", "block": ["C4", "Eb4", "Ab4"],
             "arp": ["Ab2", "Eb3", "Ab3", "C4", "Eb4", "C4"]},
    "Eb":   {"bass": "Eb3", "block": ["Bb3", "Eb4", "G4"],
             "arp": ["Eb3", "Bb3", "Eb4", "G4", "Bb4", "G4"]},
    "Bb":   {"bass": "Bb2", "block": ["D4", "F4", "Bb4"],
             "arp": ["Bb2", "F3", "Bb3", "D4", "F4", "D4"]},
    "Fm":   {"bass": "F2",  "block": ["C4", "F4", "Ab4"],
             "arp": ["F2", "C3", "F3", "Ab3", "C4", "Ab3"]},
    "G7":   {"bass": "G2",  "block": ["B3", "D4", "F4"],
             "arp": ["G2", "D3", "G3", "B3", "D4", "B3"]},
    "Db":   {"bass": "Db3", "block": ["Ab3", "Db4", "F4"],
             "arp": ["Db3", "Ab3", "Db4", "F4", "Ab4", "F4"]},
    "Cm9":  {"bass": "C3",  "block": ["G3", "C4", "Eb4"],
             "arp": ["C3", "G3", "C4", "Eb4", "G4", "Eb4"]},
}

_NOTE = re.compile(r"^([A-G][#b]?)(\d)$")


def _shift(name: str, octaves: int) -> str:
    m = _NOTE.match(name.strip())
    if not m:
        raise ValueError(f"无法移八度：{name!r}")
    return f"{m.group(1)}{int(m.group(2)) + octaves}"


def _lh(chord: str, texture: str) -> list[tuple[str, float]]:
    """左手音型。四种织体，一小节都是 3 拍。

    注意两处踩过的坑：八度只往**高**叠（往低叠会让低音拖出三四条加线），
    分解音型的顶音不超过 G4（再高就顶进高音谱表，和旋律抢同一行）。
    """
    ch = CHORDS[chord]
    bass = str(ch["bass"])
    block = [str(n) for n in ch["block"]]          # type: ignore[index]
    tone = "+".join(block)

    if texture == "hush":                          # 引子：低音撑满，和弦在后两拍轻轻补
        return [(f"{bass}+{_shift(bass, 1)}", 1.0), (tone, 2.0)]
    if texture == "nocturne":                      # 夜曲主体：六连八分，水波一样荡开
        return [(n, 0.5) for n in ch["arp"]]      # type: ignore[index]
    if texture == "wide":                          # 加厚：八度低音 + 两次柱式和弦
        return [(f"{bass}+{_shift(bass, 1)}", 1.0), (tone, 1.0), (tone, 1.0)]
    if texture == "surge":                         # 发展段：六连音往上推，顶到内声部高音
        line = [bass, block[0], block[1], block[2], _shift(block[1], 1), block[2]]
        return [(n, 0.5) for n in line]
    if texture == "finale":                        # 尾声：一小节一次和声，慢、稳、留白
        return [(f"{bass}+{_shift(bass, 1)}", 1.5), (tone, 1.5)]
    raise ValueError(f"未知织体：{texture}")


# ---------------------------------------------------------------------------
# 旋律：每小节正好 3 拍。A 段是第一句，A' 是第一句加厚，B 段是发展。
# ---------------------------------------------------------------------------

# 第一句（8 小节）：弱起 → 拖腔 → 落回主音。
# 每小节结尾那两个十六分音符是回音，夜曲最典型的装饰，也是"优雅"的落点。
A = [
    ("Eb5", 1.0), ("G5", 0.5), ("Ab5", 0.5), ("G5", 0.5), ("Eb5", 0.5),   # 5  Cm
    ("F5", 1.0), ("Eb5", 0.5), ("C5", 1.5),                                # 6  Ab
    ("Eb5", 0.5), ("G5", 0.5), ("Bb5", 1.0), ("G5", 1.0),                  # 7  Eb
    ("F5", 1.5), ("D5", 1.5),                                              # 8  Bb
    ("Eb5", 1.0), ("G5", 0.5), ("C6", 1.0), ("Bb5", 0.5),                  # 9  Cm
    ("Ab5", 1.0), ("G5", 0.5), ("F5", 0.5), ("Eb5", 1.0),                  # 10 Fm
    ("D5", 1.0), ("F5", 0.5), ("G5", 0.5), ("B4", 1.0),                    # 11 G7
    ("C5", 2.0), ("Eb5", 0.5), ("G5", 0.5),                                # 12 Cm
]

# 第二句：同一个轮廓，高音声部加一层低八度 —— "同一句话用更重的力气说"
A2 = [
    ("Eb5+Eb4", 1.0), ("G5", 0.5), ("Ab5+Ab4", 0.5), ("G5", 0.5), ("Eb5", 0.5),   # 13
    ("F5+F4", 1.0), ("Eb5", 0.5), ("C5+C4", 1.5),                                 # 14
    ("Eb5+Eb4", 0.5), ("G5", 0.5), ("Bb5+Bb4", 1.0), ("G5+G4", 1.0),              # 15
    ("F5+F4", 1.5), ("D5+D4", 1.5),                                               # 16
    ("Eb5+Eb4", 1.0), ("G5", 0.5), ("C6+C5", 1.0), ("Bb5", 0.5),                  # 17
    ("Ab5+Ab4", 1.0), ("G5", 0.5), ("F5", 0.5), ("Eb5+Eb4", 1.0),                 # 18
    ("D5+D4", 1.0), ("F5", 0.5), ("Ab5", 0.5), ("B4", 1.0),                       # 19
    ("C5+C4", 2.0), ("Eb5", 0.5), ("G5", 0.5),                                    # 20
]

# 发展段（12 小节）：Ab → Db → Eb 的连续上行，第 28–29 小节冲到 Eb6。
# 这一段是全曲唯一"离开主调"的地方：bVI - bII - bIII，再经 Fm 回到属和弦。
B = [
    ("C6", 1.0), ("Bb5", 0.5), ("Ab5", 0.5), ("Eb5", 1.0),                # 21 Ab
    ("Ab5", 1.5), ("G5", 0.5), ("F5", 1.0),                                # 22 Db
    ("Bb5", 1.0), ("G5", 0.5), ("Eb5", 0.5), ("Bb4", 1.0),                 # 23 Eb
    ("Eb5", 1.0), ("G5", 1.0), ("Bb5", 1.0),                               # 24 Eb
    ("C6", 1.5), ("Bb5", 0.5), ("Ab5", 1.0),                               # 25 Ab
    ("F5", 1.0), ("Ab5", 0.5), ("C6", 0.5), ("F5", 1.0),                   # 26 Db
    ("G5", 1.0), ("Bb5", 0.5), ("G5", 1.5),                                # 27 Eb
    ("Eb5", 1.0), ("G5", 0.5), ("Bb5", 0.5), ("Eb6", 1.0),                 # 28 Eb  56%
    ("Eb6", 1.0), ("C6", 0.5), ("Ab5", 0.5), ("F5", 1.0),                  # 29 Fm  58%
    ("Db6", 1.0), ("C6", 0.5), ("Ab5", 1.5),                               # 30 Db
    ("B5", 1.0), ("D6", 0.5), ("G5", 0.5), ("F5", 1.0),                    # 31 G7
    ("D5", 2.0), ("B4", 1.0),                                              # 32 G7  属持续，屏息
]

# 再现（8 小节）：A 的骨架加厚，但不再叠满八度 —— 叠满了会变成"喊"
A3 = [
    ("Eb5+Eb4", 1.0), ("G5", 0.5), ("Ab5", 0.5), ("G5", 0.5), ("Eb5+Eb4", 0.5),   # 33
    ("F5+F4", 1.0), ("Eb5", 0.5), ("C5", 1.5),                                     # 34
    ("Eb5", 0.5), ("G5+G4", 0.5), ("Bb5+Bb4", 1.0), ("G5", 1.0),                   # 35
    ("F5", 1.5), ("D5+D4", 1.5),                                                   # 36
    ("Eb5+Eb4", 1.0), ("G5", 0.5), ("C6", 1.0), ("Bb5+Bb4", 0.5),                  # 37
    ("Ab5+Ab4", 1.0), ("G5", 0.5), ("F5", 0.5), ("Eb5", 1.0),                      # 38
    ("D5", 1.0), ("F5+F4", 0.5), ("G5", 0.5), ("B4", 1.0),                         # 39
    ("C5+C4", 2.0), ("Eb5", 0.5), ("G5+G4", 0.5),                                  # 40
]

CODA_MELODY = [
    ("Ab5", 1.5), ("G5", 1.5),                        # 41 Fm
    ("F5", 1.5), ("Eb5", 1.5),                        # 42 Ab
    ("G5", 1.0), ("Eb5", 1.0), ("Bb4", 1.0),          # 43 Eb
    ("C5", 2.0), ("Eb5", 1.0),                        # 44 Cm
    ("F5", 1.5), ("Ab5", 1.5),                        # 45 Fm
    ("G5", 1.0), ("D5", 1.0), ("B4", 1.0),            # 46 G7
    ("C5", 1.0), ("Eb5", 1.0), ("G5", 1.0),           # 47 Cm
    ("Ab5", 2.0), ("G5", 1.0),                        # 48 Ab
    ("G5", 1.5), ("D5", 1.5),                         # 49 G7
    ("C5+Eb5+G5+D6", 3.0),                            # 50 Cm(add9)
]
CODA_CHORDS = ["Fm", "Ab", "Eb", "Cm", "Fm", "G7", "Cm", "Ab", "G7", "Cm9"]
CODA_TEXTURE = ["nocturne", "nocturne", "wide", "finale",
                "nocturne", "nocturne", "wide", "hush", "hush", "finale"]

# ---------------------------------------------------------------------------
# 曲式与表情层
# ---------------------------------------------------------------------------

# 段落 → (旋律, 和弦, 织体)
SECTIONS: list[tuple[str, list, list[str], str]] = [
    ("Intro", [("R", 3.0), ("R", 3.0)], ["Cm", "Ab"], "hush"),
    # 第 3–4 小节：旋律以弱起进来，先只给两个音，把调性交给左手去说
    ("Intro2", [("G4", 1.5), ("C5", 1.5), ("B4", 1.5), ("D5", 1.5)],
     ["Eb", "G7"], "hush"),
    ("A", A, ["Cm", "Ab", "Eb", "Bb", "Cm", "Fm", "G7", "Cm"], "nocturne"),
    ("A2", A2, ["Cm", "Ab", "Eb", "Bb", "Cm", "Fm", "G7", "Cm"], "wide"),
    ("B", B, ["Ab", "Db", "Eb", "Eb", "Ab", "Db", "Eb", "Eb",
              "Fm", "Db", "G7", "G7"], "surge"),
    ("A3", A3, ["Cm", "Ab", "Eb", "Bb", "Cm", "Fm", "G7", "Cm"], "nocturne"),
]

# 段落 → (名, 起始小节, 结束小节)，1 起。表情层与文档共用这张表。
RANGES = [("Intro", 1, 4), ("A", 5, 12), ("A'", 13, 20), ("B", 21, 32),
          ("A''", 33, 40), ("Coda", 41, 50)]

# 键是 0 起的小节下标（bar N 的力度写在 N-1 上）
DYNAMICS = {
    0: "p",      # 1   引子：一滴水
    2: "pp",     # 3   旋律进来，比引子还轻
    4: "p",      # 5   A 段
    12: "mp",    # 13  A' 加厚
    20: "mf",    # 21  B 段起步
    27: "f",     # 28  冲向 Eb6
    29: "ff",    # 30  顶点
    31: "f",     # 32  属持续
    32: "p",     # 33  再现，突然收回
    39: "pp",    # 40  再现收到最轻 —— 渐弱的落点必须是它，不能是下一段的 mp
    47: "p",     # 48
    49: "ppp",   # 50  最后一下
}

# 渐强的终点必须落在一个力度记号上（差一小节以内），渐弱同理。
# 这不是"排版讲究"，是语义审计的硬性要求：推到最后没有落点的发卡线，
# 演奏者只能猜。
HAIRPINS = [(21, "cresc", 29), (33, "dim", 40), (44, "dim", 49)]


def expression_marks(span: int = 2) -> dict[int, dict[str, str]]:
    """按段落规划圆滑线与换气点。

    三条规则，全部来自语义审计报过的错：

    1. **引子前两小节不画圆滑线** —— 那里是整小节休止，给休止连线没有意义；
    2. **句子只在段内连**，绝不跨过段落边界（跨过去等于"一句话说到一半换了个调"）；
    3. **段尾必须标换气** —— 有换气记号却漏标段尾，等于让演奏者一路憋到底。
    """
    marks: dict[int, dict[str, str]] = {}

    def add(bar: int, where: str, token: str) -> None:
        slot = marks.setdefault(bar, {})
        slot[where] = (slot.get(where, "") + " " + token).strip()

    silent = {1, 2}                       # 引子前两小节：右手全休止

    for _label, a, b in RANGES:
        for start in range(a, b + 1, span):
            end = min(start + span - 1, b)
            live = [x for x in range(start, end + 1) if x not in silent]
            if not live:
                continue                  # 整段都是休止，跳过
            add(live[0], "head", "slurStart=true")
            add(live[-1], "tail", "slurEnd=true")
        add(b, "tail", "phrase=true")

    for start, kind, end in HAIRPINS:
        add(start, "head", f"{kind}=true")
        add(end, "tail", "hairpinEnd=true")
    return marks


HEADERS = [
    ("title", "琉璃夜（Nocturne in C minor）"),
    ("composer", "ScoreIR AI"),
    ("key", "C minor"),
    ("time", "3/4"),
    ("tempo", "Larghetto cantabile  ♩=66"),
    ("voices", "rh,lh"),
    ("form", "Intro(4)-A(8)-A'(8)-B(12)-A''(8)-Coda(10)"),
]


def build_score() -> str:
    per_bar: list[list[tuple[str, float]]] = [[] for _ in CODA_CHORDS]
    acc, bar = 0.0, 0
    for pitch, dur in CODA_MELODY:
        per_bar[bar].append((pitch, float(dur)))
        acc += dur
        if abs(acc - 3.0) < 1e-9:
            bar, acc = bar + 1, 0.0
    if acc > 1e-9 or bar != len(CODA_CHORDS):
        raise ValueError(f"尾声没有落在小节线上（切出 {bar} 小节，残留 {acc} 拍）")

    coda = [(CODA_CHORDS[i], per_bar[i], _lh(CODA_CHORDS[i], CODA_TEXTURE[i]),
             "mp" if i == 0 else ("p" if i == 7 else ("ppp" if i == len(CODA_CHORDS) - 1 else "")))
            for i in range(len(CODA_CHORDS))]

    return render_piano_text(
        sections=[(name, mel) for name, mel, _ch, _tx in SECTIONS],
        harmony={name: ch for name, _m, ch, _t in SECTIONS},
        texture={name: tx for name, _m, _c, tx in SECTIONS},
        dynamics=DYNAMICS,
        coda=coda,
        headers=HEADERS,
        marks=expression_marks(),
        lh_fn=_lh,
    )


def main() -> None:
    text = build_score()
    out = (Path(__file__).resolve().parent.parent
           / "corpus" / "scores" / "piano" / "glazed-night.txt")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    bars = sum(1 for line in text.splitlines() if line.strip() == "|") // 2
    print(f"written {out} | bars={bars} | lines={len(text.splitlines())}")


if __name__ == "__main__":
    main()
