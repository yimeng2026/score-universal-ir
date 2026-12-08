"""《十二月的雨》第四稿——把 36 小节扩成 77 小节的完整钢琴曲。

前三稿是"一幅小品"：A-A'-B-A''-Coda，36 小节，一页 A4 就装得下。第四稿要做的是
把它变成一首**能翻页**的曲子，同时不丢掉那个三音动机（A-C-E 的上行探问）。

新增的五件事，各自解决一个具体的音乐问题：

  1. 引子（8 小节）：左手先独自弹两小节分解和弦，旋律从第 3 小节才进来。
     一开口就唱，听众没有"进门"的时间；先让雨声铺开，动机再浮出来。
  2. 发展段 C（16 小节）：把动机做三次模进，从 C 大调经 a 小调、F 大调推到
     D 小调，第 45、48 小节冲到 D6——全曲最高音落在 62% 处，正好是黄金分割。
  3. 再现加厚（A'''）：同一个旋律，左手改成八度低音加满和弦，右手高音再加一层
     低八度重复。再现不是"再弹一遍"，是"用更多力气说同一句话"。
  4. 尾声扩到 12 小节：F - Dm - E7 - Am 的下行终止走两遍，最后收在 Am(add9)。
  5. 表情层按段落规划：圆滑线每两小节一句、句尾换气；渐强从第 41 小节一路推到
     第 48 小节的 ff，渐弱从第 50 小节开始收，尾声再收一次到 pp。

结构的代价：77 小节在一页 A4 上只能压成 19 行细线，读不清也印不了。所以这一稿
的产物不是"一张图"，而是**三页 A4（300 DPI PNG + 矢量 PDF）**。

运行：python compositions/december_rain_v4.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from december_rain import (  # noqa: E402
    CHORDS as BASE_CHORDS,
    HEADERS as BASE_HEADERS,
    render_piano_text,
)
from december_rain_v2 import A1, A2, A3, B1  # noqa: E402  前三稿的旋律表，直接复用

# ---------------------------------------------------------------------------
# 和声：在第二稿的表上补发展段要用的和弦
# ---------------------------------------------------------------------------

CHORDS = dict(BASE_CHORDS)
CHORDS.update({
    # 增补：斜杠低音、属七、大七、七和弦
    "Am/G":  {"bass": "G2", "block": ["A3", "C4", "E4"], "arp": ["G2", "A3", "C4", "E4", "A4", "E4"]},
    "Em":    {"bass": "E2", "block": ["B2", "E3", "G3"], "arp": ["E2", "B2", "E3", "G3", "B3", "G3"]},
    "G7":    {"bass": "G2", "block": ["B2", "D3", "F3"], "arp": ["G2", "B2", "D3", "F3", "B3", "F3"]},
    "E7":    {"bass": "E2", "block": ["B2", "D3", "G#3"], "arp": ["E2", "B2", "D3", "G#3", "B3", "G#3"]},
    "Fmaj7": {"bass": "F2", "block": ["C3", "E3", "A3"], "arp": ["F2", "C3", "E3", "A3", "C4", "A3"]},
    "Dm7":   {"bass": "D3", "block": ["A3", "C4", "F4"], "arp": ["D3", "A3", "C4", "F4", "A4", "F4"]},
})

# ---------------------------------------------------------------------------
# 旋律：每小节必须正好 3 拍。A1 / A2 / B1 / A3 沿用第二稿，只写新增段落。
# ---------------------------------------------------------------------------

# 引子前两小节：右手完全休止，让左手独自把雨声铺开
INTRO_1 = [
    ("R", 3),                                      # 1  Am
    ("R", 3),                                      # 2  F
]

INTRO_2 = [
    ("E5", 1.5), ("G5", 1.5),                      # 3  C   动机的上行三度
    ("D5", 2), ("B4", 1),                          # 4  G   落回
    ("C5", 1), ("E5", 1), ("A5", 1),               # 5  Am  完整动机第一次出现
    ("A5", 1.5), ("G5", 1.5),                      # 6  F
    ("G#5", 1.5), ("E5", 1.5),                     # 7  E   导音悬着
    ("A4", 3),                                     # 8  Am  落回主音，进 A 段
]

# 发展段：动机模进 → 离调到 d 小调 → 第 45/48 小节到 D6（全曲最高音）
DEV = [
    ("E5", 0.5), ("G5", 0.5), ("C6", 1), ("B5", 1),        # 34 C    动机上移五度
    ("A5", 1.5), ("G5", 0.5), ("E5", 1),                   # 35 Am
    ("F5", 0.5), ("A5", 0.5), ("C6", 1), ("A5", 1),        # 36 F
    ("B5", 2), ("G5", 1),                                  # 37 G
    ("C6", 1.5), ("B5", 1.5),                              # 38 C    第二句：再抬一次
    ("B5", 1), ("A5", 0.5), ("G5", 1.5),                   # 39 Em
    ("A5", 0.5), ("C6", 0.5), ("A5", 1), ("F5", 1),        # 40 F
    ("G5", 1.5), ("B5", 1.5),                              # 41 G7   渐强从这里起
    ("C6", 1), ("B5", 0.5), ("A5", 1.5),                   # 42 Am   第三句：顶到 C6
    ("E5", 0.5), ("A5", 0.5), ("C6", 1), ("B5", 1),        # 43 Am/G
    ("A5", 1.5), ("C6", 1.5),                              # 44 F
    ("D6", 1), ("C6", 1), ("A5", 1),                       # 45 Dm   最高音出现（58.4%）
    ("B5", 1.5), ("G#5", 1.5),                             # 46 E7   导音，不解决
    ("A5", 1), ("E5", 0.5), ("C5", 1.5),                   # 47 Am   落下来
    ("D6", 1.5), ("B5", 1.5),                              # 48 E7   ff 的顶点（62.3%）
    ("G#5", 3),                                            # 49 E    属持续，pp 前的屏息
]

A4 = [  # 再现：A2 的旋律，高音区加一层低八度，让"同一句话"说得更重
    ("C5+C4", 1), ("E5+E4", 1), ("A5+A4", 1),                   # 58 Am
    ("A5+A4", 1.5), ("G5", 1.5),                                # 59 F
    ("G5+G4", 0.5), ("E5", 0.5), ("C5", 1), ("E5+E4", 1),       # 60 C
    ("D5", 2), ("G5+G4", 1),                                    # 61 G
    ("E5+E4", 1), ("C5", 0.5), ("A4", 1.5),                     # 62 Am
    ("F5+F4", 1), ("A5+A4", 1), ("F5+F4", 1),                   # 63 Dm
    ("E5+E4", 1.5), ("G#5+G#4", 1.5),                           # 64 E
    ("A4", 3),                                                  # 65 Am   最后一次落地
]

CODA_MELODY = [
    ("E5", 1.5), ("D5", 1.5),                      # 66 Am
    ("C5", 1.5), ("A4", 1.5),                      # 67 F
    ("D5", 1), ("F5", 1), ("A4", 1),               # 68 Dm
    ("B4", 1.5), ("G#4", 1.5),                     # 69 E7
    ("A4", 1), ("C5", 1), ("E5", 1),               # 70 Am   终止走第一遍
    ("F5", 2), ("E5", 1),                          # 71 F
    ("D5", 2), ("B4", 1),                          # 72 Dm
    ("G#4", 2), ("B4", 1),                         # 73 E
    ("A4", 3),                                     # 74 Am   终止走第二遍，pp
    ("F5", 1.5), ("E5", 1.5),                      # 75 Fmaj7
    ("G#4", 2), ("B4", 1),                         # 76 E7
    ("A4+C5+E5+A5", 3),                            # 77 Am(add9) 收束
]
CODA_CHORDS = ["Am", "F", "Dm", "E7", "Am", "F", "Dm", "E", "Am", "Fmaj7", "E7", "Am"]

# ---------------------------------------------------------------------------
# 曲式：段落 → (和弦, 织体)。段落边界同时是表情层的规划单位。
# ---------------------------------------------------------------------------

SECTIONS: list[tuple[str, list, list[str], str]] = [
    ("Intro",   INTRO_1,      ["Am", "F"], "quiet"),
    ("Intro2",  INTRO_2,      ["C", "G", "Am", "F", "E", "Am"], "arp"),
    ("A1",      A1,           ["Am", "F", "C", "G", "Am", "Dm", "E", "Am"], "waltz"),
    ("A2",      A2,           ["Am", "F", "C", "G", "Am", "Dm", "E", "Am"], "arp"),
    ("B1",      B1,           ["C", "G/B", "Am", "Em/G", "F", "C/G", "Dm", "G", "E"], "wide"),
    ("C",       DEV,          ["C", "Am", "F", "G", "C", "Em", "F", "G7",
                               "Am", "Am/G", "F", "Dm", "E7", "Am", "E7", "E"], "drive"),
    ("A3",      A3,           ["Am", "F", "C", "G", "Dm", "E", "Am", "Am"], "waltz"),
    ("A4",      A4,           ["Am", "F", "C", "G", "Am", "Dm", "E", "Am"], "octave"),
]

# 段落 → (起始小节, 结束小节)。表情层与文档共用这张表。
RANGES = [("Intro", 1, 8), ("A", 9, 16), ("A'", 17, 24), ("B", 25, 33),
          ("C", 34, 49), ("A''", 50, 57), ("A'''", 58, 65), ("Coda", 66, 77)]

# ---------------------------------------------------------------------------
# 左手织体：比前几稿多三种（八度低音、六连八分、整小节和弦）
# ---------------------------------------------------------------------------

_NOTE = re.compile(r"^([A-G][#b]?)(\d)$")


def _shift(name: str, octaves: int) -> str:
    m = _NOTE.match(name.strip())
    if not m:
        raise ValueError(f"无法移八度：{name!r}")
    return f"{m.group(1)}{int(m.group(2)) + octaves}"


def _lh(chord: str, texture: str) -> list[tuple[str, float]]:
    ch = CHORDS[chord]
    bass, block = ch["bass"], list(ch["block"])
    chord_tone = "+".join(block)
    if texture == "quiet":
        # 引子：低音撑住一小节，和弦轻轻补在后面两拍
        return [(bass, 1.0), (chord_tone, 2.0)]
    if texture == "arp":
        return [(n, 0.5) for n in ch["arp"]]
    if texture == "waltz":
        return [(bass, 1.0), (chord_tone, 1.0), (chord_tone, 1.0)]
    if texture == "wide":
        # B 段雨势最大：低音叠高八度撑住底，柱式和弦落在二、三拍。
        # 不往下叠低八度（A1/F1 会拖三四条加线），也不把和弦顶音抬八度
        # （C5 会顶进高音谱表，和旋律抢位置）。
        return [(f"{bass}+{_shift(bass, 1)}", 1.0), (chord_tone, 1.0), (chord_tone, 1.0)]
    if texture == "drive":
        # 六连八分：低音 → 和弦三个音 → 顶到高八度再落回来，推着走
        line = [bass, block[0], block[1], block[2],
                _shift(block[1], 1), block[2]]
        return [(n, 0.5) for n in line]
    if texture == "octave":
        # 再现：低音叠高八度 + 满和弦，一小节只换一次和声。同样不往高音区叠，
        # 免得和旋律撞在同一行里。
        return [(f"{bass}+{_shift(bass, 1)}", 1.5), (chord_tone, 1.5)]
    raise ValueError(f"未知织体：{texture}")


# ---------------------------------------------------------------------------
# 力度与表情
# ---------------------------------------------------------------------------

# 键是 0 起的小节下标：bar N 的力度写在 N-1 上
DYNAMICS = {
    0: "p",      # 1   引子
    2: "pp",     # 3   旋律刚进来
    4: "p",      # 5
    8: "mp",     # 9   A
    16: "mf",    # 17  A'
    24: "f",     # 25  B
    33: "mf",    # 34  C
    40: "f",     # 41  渐强起点
    44: "ff",    # 45  最高音
    47: "ff",    # 48  顶点
    49: "p",     # 50  A'' 回来
    56: "pp",    # 57  A'' 收干净，第 58 小节再 subito 起 f
    57: "f",     # 58  A''' 加厚再现
    65: "mp",    # 66  尾声
}

# 50 小节起 p，57 小节必须收到 pp —— 原来是 mp，于是「渐弱」从 p 收到 mp，越收越响。
# 这是语义审计（audit_sem）抓出来的：几何上那条线画得完全正常。
HAIRPINS = [(41, "cresc", 48), (50, "dim", 57), (66, "dim", 74)]


def expression_marks(span: int = 2) -> dict[int, dict[str, str]]:
    """按段落规划表情层：段内每 `span` 小节一条圆滑线，段尾标换气。

    与第三稿的区别：第三稿是"从头到尾每两小节一刀切"，段落边界处会跨过终止式
    连一条线；这里先按 `RANGES` 分段，句子只在自己的段落内部连。
    """
    marks: dict[int, dict[str, str]] = {}

    def add(bar: int, where: str, token: str) -> None:
        slot = marks.setdefault(bar, {})
        slot[where] = (slot.get(where, "") + " " + token).strip()

    # 引子前两小节是整小节休止（左手独自铺底）。在这里画圆滑线是给「没有音的地方」
    # 连线 —— 几何上完全合法，语义上毫无意义，语义审计会把它记成硬缺陷。
    silent = {1, 2}

    for _label, a, b in RANGES:
        for start in range(a, b + 1, span):
            end = min(start + span - 1, b)
            if all(x in silent for x in range(start, end + 1)):
                continue
            start = max(start, min(x for x in range(start, end + 1) if x not in silent))
            add(start, "head", "slurStart=true")
            add(end, "tail", "slurEnd=true")
        add(b, "tail", "phrase=true")

    for start, kind, end in HAIRPINS:
        add(start, "head", f"{kind}=true")
        add(end, "tail", "hairpinEnd=true")
    return marks


HEADERS_V4 = [
    ("title", "十二月的雨（第四稿·三页）"),
    ("composer", "ScoreIR AI"),
    ("key", "A minor"),
    ("time", "3/4"),
    ("tempo", "Andante cantabile  ♩=72"),
    ("voices", "rh,lh"),
    ("form", "Intro(8)-A(8)-A'(8)-B(9)-C(16)-A''(8)-A'''(8)-Coda(12)"),
]


def build_score() -> str:
    # CODA_MELODY 是平铺列表，按小节切成一声部
    per_bar: list[list[tuple[str, float]]] = [[] for _ in CODA_CHORDS]
    acc, bar = 0.0, 0
    for pitch, dur in CODA_MELODY:
        per_bar[bar].append((pitch, float(dur)))
        acc += dur
        if abs(acc - 3.0) < 1e-9:
            bar, acc = bar + 1, 0.0
    if acc > 1e-9 or bar != len(CODA_CHORDS):
        raise ValueError(f"尾声没有落在小节线上（切出 {bar} 小节，残留 {acc} 拍）")
    coda = [(CODA_CHORDS[i], per_bar[i], _lh(CODA_CHORDS[i], "quiet"),
             "mp" if i == 0 else ("pp" if i == 8 else ""))
            for i in range(len(CODA_CHORDS))]

    return render_piano_text(
        sections=[(name, mel) for name, mel, _ch, _tx in SECTIONS],
        harmony={name: ch for name, _m, ch, _t in SECTIONS},
        texture={name: tx for name, _m, _c, tx in SECTIONS},
        dynamics=DYNAMICS,
        coda=coda,
        headers=HEADERS_V4,
        marks=expression_marks(),
        lh_fn=_lh,
    )


def main() -> None:
    text = build_score()
    out = (Path(__file__).resolve().parent.parent
           / "corpus" / "scores" / "piano" / "december-rain-v4.txt")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    bars = sum(1 for line in text.splitlines() if line.strip() == "|") // 2
    print(f"written {out} | bars={bars} | lines={len(text.splitlines())}")


if __name__ == "__main__":
    main()
