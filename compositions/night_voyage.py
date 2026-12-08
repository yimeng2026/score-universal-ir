"""《夜航》——f 小调夜曲，92 小节，五页。

为什么不是"把《琉璃夜》写长一点"
--------------------------------
体量不是把段落复制两遍。50 小节变 92 小节，如果只是"再来一次 A 段"，听起来就是
同一句话说四遍。这一稿真正的目标有两个：

  * **体量**：材料要能撑住 92 小节而不空转 —— 靠的是"展开"（模进、减值、碎片、
    转调），不是"堆叠"（复制段落）。
  * **连贯**：全曲只有两个动机，每一个段落都以「呼唤」开始、以「叹息」结束。
    这样即使调性换了、织体换了、力度换了，耳朵认的还是同一个人。

两个动机
--------
  M1「叹息」：长音 + 下行级进（-1 / -2 半音）。夜曲最重要的表情单位，
              意大利歌剧里叫 *sospiro*，肖邦整本夜曲都在用它。
  M2「呼唤」：上行纯四度或纯五度（+5 / +7）。它负责"开口"，M1 负责"落下"。

`motif_report()` 把这两个动机在全曲的出现次数数出来（原型 / 模进 / 倒影 / 碎片），
并统计它们覆盖了多少小节。**连贯性在这里是一个可测的数字**，不是形容词。
数字低，说明我写散了。

调性弧（这是长篇夜曲不散架的骨架）
----------------------------------
    f 小调（主）→ Ab 大调（关系大调，副题）→ Db 大调（下属，发展）
    → c 小调（属方向的阴影，属持续）→ f 小调（再现）→ F 大调（皮卡第三度）

每一次转调都不是硬切，而是靠**共同音**过渡：
  f → Ab：f 小调的 III 级就是 Ab，A' 段最后四小节停在 Ab 上（T 段）；
  Ab → Db：Ab 是 Db 的五音，B' 段从 Ab 起句、落在 Db；
  Db → c：Db 的 III 级 F 就是 c 小调的下属，P 段用 F 作 pivot；
  c → f：属持续 C 上积累到顶点，然后落回 f。

曲式（92 小节）
---------------
    Intro(6) A(12) A'(8) T(4) B(12) B'(10) P(6) P'(6) A''(12) Coda(16)

  段     小节      调          织体        功能
  Intro  1–6      f（F 持续）  hush        动机碎片，只给暗示
  A      7–18     f           nocturne    主题一：呼唤 + 叹息
  A'     19–26    f           nocturne    主题一加厚（八度叠置）
  T      27–30    f → Ab      wide        过渡：靠 III 级转关系大调
  B      31–42    Ab          chorale     副题：明亮但不更响（合唱式）
  B'     43–52    Ab → Db     waves       副题展开：模进上行，越走越远
  P      53–58    Db → c      surge       发展：动机碎片，节奏减值
  P'     59–64    C 属持续     octaves     顶点：F6 在第 61 小节（66%）
  A''    65–76    f           wide        再现：骨架加厚 + 那波里终止
  Coda   77–92    f → F       finale      引子回归，皮卡第三度收束

最高音 F6 在小节 61（66%），落在 0.55–0.72 的黄金窗口里 —— 全曲只有一个顶点，
其余都在为它让路。

运行：python compositions/night_voyage.py
产物：corpus/scores/piano/night-voyage.txt
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from december_rain import render_piano_text  # noqa: E402
from scoreir import motifs  # noqa: E402

BAR = 3.0                      # 3/4 拍，一小节三拍

# ---------------------------------------------------------------------------
# 和声表
# ---------------------------------------------------------------------------
# 每个和弦给三样：低音（左手的最低点）、内声部柱式（chorale / wide 用）、
# 分解音型（nocturne 用，正好六个八分音符 = 三拍）。
#
# 两条音域纪律（都是踩过坑才定下的）：
#   1. 低音不低于 F2 —— 再低每个音都要挂三四条加线；
#   2. 分解音型的顶音不高于 G4 —— 再高就顶进高音谱表，和右手抢同一条线。

CHORDS: dict[str, dict[str, object]] = {
    "Fm":  {"bass": "F2",  "block": ["F3", "Ab3", "C4"],
            "arp": ["F2", "C3", "F3", "Ab3", "C4", "Ab3"]},
    "Db":  {"bass": "Db2", "block": ["F3", "Ab3", "Db4"],
            "arp": ["Db2", "Ab2", "Db3", "F3", "Ab3", "F3"]},
    "Ab":  {"bass": "Ab2", "block": ["Eb3", "Ab3", "C4"],
            "arp": ["Ab2", "Eb3", "Ab3", "C4", "Eb4", "C4"]},
    "Eb":  {"bass": "Eb3", "block": ["G3", "Bb3", "Eb4"],
            "arp": ["Eb3", "Bb3", "Eb4", "G4", "Bb4", "G4"]},
    "Eb7": {"bass": "Eb3", "block": ["G3", "Bb3", "Db4"],
            "arp": ["Eb3", "Bb3", "Db4", "G4", "Bb4", "G4"]},
    "Bbm": {"bass": "Bb2", "block": ["F3", "Bb3", "Db4"],
            "arp": ["Bb2", "F3", "Bb3", "Db4", "F4", "Db4"]},
    "Bb7": {"bass": "Bb2", "block": ["F3", "Ab3", "D4"],
            "arp": ["Bb2", "F3", "Ab3", "D4", "F4", "D4"]},
    "C7":  {"bass": "C3",  "block": ["G3", "Bb3", "E4"],
            "arp": ["C3", "G3", "Bb3", "E4", "G4", "E4"]},
    "Gb":  {"bass": "Gb2", "block": ["Db3", "Gb3", "Bb3"],
            "arp": ["Gb2", "Db3", "Gb3", "Bb3", "Db4", "Bb3"]},
    "Ab7": {"bass": "Ab2", "block": ["Eb3", "Gb3", "C4"],
            "arp": ["Ab2", "Eb3", "Gb3", "C4", "Eb4", "C4"]},
    "Cm":  {"bass": "C3",  "block": ["G3", "C4", "Eb4"],
            "arp": ["C3", "G3", "C4", "Eb4", "G4", "Eb4"]},
    "F":   {"bass": "F2",  "block": ["F3", "A3", "C4"],
            "arp": ["F2", "C3", "F3", "A3", "C4", "A3"]},
}

_NOTE = re.compile(r"^([A-G][#b]?)(\d)$")


def _shift(name: str, octaves: int) -> str:
    m = _NOTE.match(name.strip())
    if not m:
        raise ValueError(f"无法移八度：{name!r}")
    return f"{m.group(1)}{int(m.group(2)) + octaves}"


def _lh(chord: str, texture: str) -> list[tuple[str, float]]:
    """左手织体。每种都必须正好三拍（`render_piano_text` 会复核）。

    八度只往**高**叠：低音往下叠八度，每个音都要多挂一倍的加线，而听感几乎不变。
    """
    ch = CHORDS[chord]
    bass = str(ch["bass"])
    block = [str(n) for n in ch["block"]]          # type: ignore[index]
    tone = "+".join(block)
    top = _shift(block[-1], 1)                     # 柱式顶音的上方八度，给"宽"用

    if texture == "drone":                         # 开头两小节：只有一个持续的低音
        return [(f"{bass}+{_shift(bass, 1)}", 3.0)]
    if texture == "hush":                          # 引子 / 尾声：低音撑满，柱式在后半
        return [(f"{bass}+{_shift(bass, 1)}", 1.5), (tone, 1.5)]
    if texture == "nocturne":                      # 主体：六连八分，像水波一样荡开
        return [(n, 0.5) for n in ch["arp"]]      # type: ignore[index]
    if texture == "wide":                          # 加厚：八度低音 + 两次柱式
        return [(f"{bass}+{_shift(bass, 1)}", 1.0), (tone, 1.0), (tone, 1.0)]
    if texture == "chorale":                       # 副题：三个声部依次进入，像合唱
        return [(bass, 1.0), (f"{block[0]}+{block[1]}", 1.0), (tone, 1.0)]
    if texture == "deep":                          # 再现：八度低音 + 上行分解
        o = f"{bass}+{_shift(bass, 1)}"
        return [(o, 1.0), (block[0], 0.5), (block[1], 0.5), (block[2], 0.5), (block[1], 0.5)]
    if texture == "waves":                         # 副题展开：八度起落，浪头在上面
        line = [bass, _shift(bass, 1), block[0], block[1], block[2], block[1]]
        return [(n, 0.5) for n in line]
    if texture == "surge":                         # 发展段：一层层往上推
        line = [bass, block[0], block[1], block[2], _shift(block[1], 1), block[2]]
        return [(n, 0.5) for n in line]
    if texture == "octaves":                       # 顶点：八度低音领着音型往上走
        o = f"{bass}+{_shift(bass, 1)}"
        return [(o, 0.5), (block[0], 0.5), (block[1], 0.5), (block[2], 0.5),
                (block[2], 0.5), (block[1], 0.5)]
    if texture == "finale":                        # 终止：一小节一次和声，慢而稳
        return [(f"{bass}+{_shift(bass, 1)}", 1.5), (tone, 1.5)]
    raise ValueError(f"未知织体：{texture}")


# ---------------------------------------------------------------------------
# 旋律
# ---------------------------------------------------------------------------

def _bars(name: str, *bars) -> list[tuple[str, float]]:
    """把逐小节的音表拼成一串，并当场校验每小节拍数。

    写错一小节就立刻报出是哪个段落的第几小节、差多少拍 —— 等到排版器报
    「旋律没有落在小节线上」时，你只知道最后差 1 拍，不知道是哪里。
    """
    out: list[tuple[str, float]] = []
    for i, bar in enumerate(bars, 1):
        total = 0.0
        for pitch, dur in bar:
            if dur <= 0:
                raise ValueError(f"{name} 第 {i} 小节有非正时值 {dur}")
            total += float(dur)
        if abs(total - BAR) > 1e-9:
            raise ValueError(f"{name} 第 {i} 小节共 {total} 拍（应为 {BAR}）")
        out.extend((str(p), float(d)) for p, d in bar)
    return out

def _flat(bars: list[list[tuple[str, float]]]) -> list[tuple[str, float]]:
    return [ev for bar in bars for ev in bar]


def _slice_bars(notes: list[tuple[str, float]]) -> list[list[tuple[str, float]]]:
    bars: list[list[tuple[str, float]]] = []
    cur: list[tuple[str, float]] = []
    acc = 0.0
    for pitch, dur in notes:
        cur.append((pitch, float(dur)))
        acc += dur
        if abs(acc - BAR) < 1e-9:
            bars.append(cur)
            cur, acc = [], 0.0
    if cur or acc > 1e-9:
        raise ValueError(f"尾声没有落在小节线上（残留 {acc} 拍）")
    return bars


# —— 引子（6）：只有动机碎片，把调性交给左手去说 ——
INTRO = _bars(
    "Intro",
    [("R", 3.0)],
    [("R", 3.0)],
    [("C5", 1.5), ("F5", 1.5)],                                # M2 首次：C5→F5
    [("G5", 1.5), ("F5", 1.5)],                                # M1 首次：G5→F5
    [("Db5", 1.0), ("F5", 1.0), ("Ab5", 1.0)],
    [("G5", 2.0), ("C5", 1.0)],                                # 停在属音
)

# —— A（12）：主题一。每两小节一个"呼唤—叹息"的回合 ——
A = _bars(
    "A",
    [("C5", 1.0), ("F5", 0.5), ("Ab5", 0.5), ("G5", 0.5), ("F5", 0.5)],   # Fm
    [("Eb5", 1.5), ("Db5", 0.5), ("C5", 1.0)],                            # Db
    [("Ab5", 1.0), ("G5", 0.5), ("F5", 0.5), ("Eb5", 1.0)],               # Ab
    [("F5", 1.5), ("Eb5", 0.5), ("Bb4", 1.0)],                            # Eb
    [("C5", 0.5), ("F5", 0.5), ("Ab5", 1.0), ("C6", 1.0)],                # Fm
    [("Db6", 1.0), ("C6", 0.5), ("Bb5", 1.5)],                            # Bbm
    [("A5", 1.0), ("C6", 0.5), ("Bb5", 0.5), ("G5", 1.0)],                # C7
    [("F5", 2.0), ("Ab5", 0.5), ("C6", 0.5)],                             # Fm
    [("Db6", 1.0), ("C6", 0.5), ("Ab5", 1.5)],                            # Db
    [("Db6", 1.0), ("C6", 0.5), ("Bb5", 0.5), ("F5", 1.0)],               # Bbm
    [("C6", 1.0), ("Bb5", 0.5), ("G5", 0.5), ("E5", 1.0)],                # C7
    [("F5", 2.0), ("C5", 1.0)],                                           # Fm
)

# —— A'（8）：同一个句子，用更重的力气说第二遍（长音叠低八度） ——
A2 = _bars(
    "A'",
    [("C5+C4", 1.0), ("F5", 0.5), ("Ab5+Ab4", 0.5), ("G5", 0.5), ("F5", 0.5)],   # Fm
    [("Eb5+Eb4", 1.5), ("Db5", 0.5), ("C5+C4", 1.0)],                            # Db
    [("Ab5", 1.0), ("G5", 0.5), ("F5", 0.5), ("Eb5+Eb4", 1.0)],                  # Ab
    [("F5+F4", 1.5), ("Eb5", 0.5), ("Bb4", 1.0)],                            # Eb
    [("C5", 0.5), ("F5+F4", 0.5), ("Ab5", 1.0), ("C6+C5", 1.0)],                 # Fm
    [("Db6", 1.0), ("C6", 0.5), ("Bb5+Bb4", 1.5)],                               # Bbm
    [("A5", 1.0), ("C6", 0.5), ("Bb5", 0.5), ("G5+G4", 1.0)],                    # C7
    [("F5+F4", 2.0), ("Ab5", 0.5), ("C6+C5", 0.5)],                              # Fm
)

# —— T（4）：过渡。不硬切，靠 f 小调的 III 级（Ab）转到关系大调 ——
T = _bars(
    "T",
    [("Db6", 1.0), ("Eb6", 0.5), ("Db6", 0.5), ("Ab5", 1.0)],     # Db
    [("C6", 1.0), ("Bb5", 0.5), ("Ab5", 0.5), ("Eb5", 1.0)],      # Ab  共同音落地
    [("Eb6", 1.0), ("D6", 0.5), ("Bb5", 0.5), ("G5", 1.0)],       # Eb7 属七推一把
    [("Ab5", 2.0), ("C6", 1.0)],                                  # Ab  新调确立
)

# —— B（12）：副题。更亮，但不是更响 —— 亮来自音区和织体，不来自力度 ——
B = _bars(
    "B",
    [("Eb5", 1.5), ("Ab5", 1.5)],                                  # Ab
    [("F5", 1.0), ("Ab5", 0.5), ("Db6", 0.5), ("F5", 1.0)],        # Db
    [("C6", 1.5), ("Eb6", 0.5), ("C6", 1.0)],                      # Ab
    [("Bb5", 1.0), ("G5", 0.5), ("Eb5", 1.5)],                     # Eb
    [("Ab5", 1.5), ("C6", 1.5)],                                   # Fm
    [("Db6", 1.0), ("C6", 0.5), ("Ab5", 1.5)],                     # Db
    [("Bb5", 0.5), ("Eb6", 1.0), ("D6", 0.5), ("Eb6", 1.0)],       # Eb
    [("C6", 2.0), ("Bb5", 1.0)],                                   # Ab
    [("Ab5", 1.0), ("Db6", 1.0), ("Eb6", 1.0)],                    # Db  ┐
    [("Db6", 1.0), ("C6", 0.5), ("Bb5", 1.5)],                     # Bbm │ 模进
    [("Bb5", 1.0), ("G5", 0.5), ("Eb5", 0.5), ("Db5", 1.0)],       # Eb7 ┘ 七音是 Db
    [("C6", 2.0), ("Ab5", 1.0)],                                   # Ab
)

# —— B'（10）：副题展开。同一个动机一路往上挪，挪到 Db 上停下 ——
B2 = _bars(
    "B'",
    [("Ab5", 1.0), ("Db6", 1.0), ("Eb6", 1.0)],                   # Db
    [("Bb5", 1.0), ("Db6", 0.5), ("Eb6", 0.5), ("Bb5", 1.0)],     # Gb
    [("Ab5", 1.5), ("Db6", 1.5)],                                 # Db
    [("C6", 1.0), ("Bb5", 0.5), ("Ab5", 0.5), ("Eb5", 1.0)],      # Ab
    [("F5", 1.0), ("Bb5", 1.0), ("Db6", 1.0)],                    # Bbm
    [("Db6", 1.5), ("C6", 1.5)],                                  # Gb
    [("Eb6", 1.0), ("Db6", 0.5), ("C6", 1.5)],                    # Ab7
    [("Db6", 2.0), ("Ab5", 1.0)],                                 # Db  远方的落点
    [("C6", 1.0), ("Bb5", 0.5), ("Gb5", 0.5), ("Eb5", 1.0)],      # Ab7 七音是 Gb
    [("F5", 1.5), ("Db5", 1.5)],                                  # Db
)

# —— P（6）：发展。动机被拆成八分音符的碎片，节奏减值，往属方向走 ——
P = _bars(
    "P",
    [("Ab5", 0.5), ("G5", 0.5), ("F5", 0.5), ("Eb5", 0.5), ("Db5", 0.5), ("Eb5", 0.5)],  # Db
    [("F5", 0.5), ("Eb5", 0.5), ("Db5", 0.5), ("C5", 0.5), ("Db5", 0.5), ("F5", 0.5)],   # Db
    [("G5", 0.5), ("F5", 0.5), ("Eb5", 0.5), ("D5", 0.5), ("Eb5", 0.5), ("G5", 0.5)],    # Cm
    [("C6", 1.0), ("Bb5", 0.5), ("G5", 0.5), ("Eb5", 1.0)],                              # Cm
    [("Ab5", 0.5), ("G5", 0.5), ("F5", 0.5), ("Eb5", 0.5), ("F5", 0.5), ("Ab5", 0.5)],   # Ab
    [("C6", 1.5), ("Bb5", 0.5), ("Ab5", 1.0)],                                           # Ab
)

# —— P'（6）：属持续。六小节全压在 C7 上，力气一点点加上去 ——
P2 = _bars(
    "P'",
    [("Bb5", 0.5), ("A5", 0.5), ("G5", 0.5), ("F5", 0.5), ("E5", 0.5), ("G5", 0.5)],  # C7
    [("C6", 1.0), ("Eb6", 0.5), ("D6", 0.5), ("C6", 1.0)],                            # C7
    [("F6", 1.5), ("E6", 0.5), ("D6", 1.0)],                                           # C7 顶点 66%
    [("C6", 1.0), ("Bb5", 0.5), ("G5", 0.5), ("E5", 1.0)],                            # C7
    [("D6", 1.5), ("Bb5", 1.5)],                                                      # C7
    [("C6", 2.0), ("G5", 1.0)],                                                       # C7 屏息
)

# —— A''（12）：再现。前八小节是 A 的骨架加厚，后四小节换新的终止式 ——
A3 = _bars(
    "A''",
    [("C5+C4", 1.0), ("F5", 0.5), ("Ab5+Ab4", 0.5), ("G5", 0.5), ("F5", 0.5)],   # Fm
    [("Eb5+Eb4", 1.5), ("Db5", 0.5), ("C5+C4", 1.0)],                            # Db
    [("Ab5", 1.0), ("G5", 0.5), ("F5", 0.5), ("Eb5+Eb4", 1.0)],                  # Ab
    [("F5+F4", 1.5), ("Eb5", 0.5), ("Bb4", 1.0)],                            # Eb
    [("C5", 0.5), ("F5+F4", 0.5), ("Ab5", 1.0), ("C6+C5", 1.0)],                 # Fm
    [("Db6", 1.0), ("C6", 0.5), ("Bb5+Bb4", 1.5)],                               # Bbm
    [("A5", 1.0), ("C6", 0.5), ("Bb5", 0.5), ("G5+G4", 1.0)],                    # C7
    [("F5+F4", 2.0), ("Ab5", 0.5), ("C6+C5", 0.5)],                              # Fm
    [("Gb5", 1.0), ("F5", 0.5), ("Db5", 0.5), ("Bb4", 1.0)],                     # Gb 那波里
    [("C6", 1.0), ("Bb5", 0.5), ("G5", 0.5), ("E5", 1.0)],                       # C7
    [("F5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C5", 1.0), ("Bb4", 0.5)],          # C7 下行
    [("F5", 2.0), ("C5", 1.0)],                                                  # Fm
)

# —— 尾声（16）：引子的材料回来了，最后收在同主音大调（皮卡第三度） ——
CODA = _bars(
    "Coda",
    [("C5", 1.5), ("F5", 1.5)],                               # Fm  引子再现
    [("G5", 1.5), ("F5", 1.5)],                               # Fm  叹息
    [("Ab5", 1.5), ("F5", 1.5)],                              # Db
    [("Eb5", 1.5), ("Db5", 1.5)],                             # Db
    [("F5", 1.0), ("Bb5", 1.0), ("Db6", 1.0)],                # Bbm
    [("C6", 2.0), ("Bb5", 1.0)],                              # Bbm
    [("G5", 1.0), ("Bb5", 1.0), ("E5", 1.0)],                 # C7
    [("D5", 2.0), ("C5", 1.0)],                               # C7
    [("F5", 2.0), ("Ab5", 1.0)],                              # Fm
    [("Db6", 1.5), ("C6", 1.5)],                              # Db
    [("Gb5", 1.5), ("F5", 1.5)],                              # Gb  那波里最后一次
    [("E5", 1.5), ("G5", 1.5)],                               # C7
    [("F5", 2.0), ("C5", 1.0)],                               # Fm
    [("Ab5", 1.5), ("G5", 1.5)],                              # Db
    [("F5", 2.0), ("E5", 1.0)],                               # C7 三音是 E
    [("F5+A5+C6", 3.0)],                                      # F   皮卡第三度
)

CODA_CHORDS = ["Fm", "Fm", "Db", "Db", "Bbm", "Bbm", "C7", "C7",
               "Fm", "Db", "Gb", "C7", "Fm", "Db", "C7", "F"]
CODA_TEXTURE = ["hush", "hush", "nocturne", "nocturne",
                "nocturne", "nocturne", "nocturne", "nocturne",
                "wide", "wide", "hush", "hush",
                "finale", "finale", "finale", "finale"]
CODA_DYN = {0: "pp", 8: "p", 11: "pp", 15: "ppp"}

# ---------------------------------------------------------------------------
# 段落表与表情层
# ---------------------------------------------------------------------------

# (段名, 旋律, 和弦, 织体, 圆滑线跨度)
SECTIONS: list[tuple[str, list, list[str], str, int]] = [
    ("Intro", _flat(_slice_bars(INTRO)[:2]), ["Fm", "Fm"], "drone", 2),
    ("Intro'", _flat(_slice_bars(INTRO)[2:]), ["Fm", "Fm", "Db", "C7"], "hush", 2),
    ("A", A, ["Fm", "Db", "Ab", "Eb", "Fm", "Bbm", "C7", "Fm",
              "Db", "Bbm", "C7", "Fm"], "nocturne", 2),
    ("A'", A2, ["Fm", "Db", "Ab", "Eb", "Fm", "Bbm", "C7", "Fm"], "nocturne", 2),
    ("T", T, ["Db", "Ab", "Eb7", "Ab"], "deep", 2),
    ("B", B, ["Ab", "Db", "Ab", "Eb", "Fm", "Db", "Eb", "Ab",
              "Db", "Bbm", "Eb7", "Ab"], "chorale", 3),
    ("B'", B2, ["Db", "Gb", "Db", "Ab", "Bbm", "Gb", "Ab7", "Db",
                "Ab7", "Db"], "waves", 2),
    ("P", P, ["Db", "Db", "Cm", "Cm", "Ab", "Ab"], "surge", 2),
    ("P'", P2, ["C7", "C7", "C7", "C7", "C7", "C7"], "octaves", 2),
    ("A''", A3, ["Fm", "Db", "Ab", "Eb", "Fm", "Bbm", "C7", "Fm",
                 "Gb", "C7", "C7", "Fm"], "deep", 2),
]

# 段落 → (名, 起始小节, 结束小节)，1 起。谱头 form 与表情层共用这一张表。
RANGES = [("Intro", 1, 2), ("Intro'", 3, 6), ("A", 7, 18), ("A'", 19, 26), ("T", 27, 30),
          ("B", 31, 42), ("B'", 43, 52), ("P", 53, 58), ("P'", 59, 64),
          ("A''", 65, 76), ("Coda", 77, 92)]

# 键 0 起（bar N 的力度写在 N-1 上）。
# 全曲的力度是一根弧线：p → mf → ff（顶点）→ pp → ppp。
DYNAMICS = {
    0: "p",      # 1   引子
    2: "pp",     # 3   动机进来，比引子更轻
    6: "p",      # 7   A
    18: "mp",    # 19  A'
    26: "mf",    # 27  T（过渡，开始使劲）
    30: "mp",    # 31  B（更亮但不更响）
    42: "mf",    # 43  B'
    52: "p",     # 53  P（突然收回，留出空间）
    56: "mp",    # 57
    58: "f",     # 59  P'
    60: "ff",    # 61  顶点
    62: "f",     # 63
    64: "mp",    # 65  A''
    72: "p",     # 73  那波里
}

# 渐强 / 渐弱的终点必须落在力度记号上（差一小节以内）。
HAIRPINS = [(53, "cresc", 61), (65, "dim", 72), (85, "dim", 92)]

HEADERS = [
    ("title", "夜航（Nocturne in F minor）"),
    ("composer", "ScoreIR AI"),
    ("key", "F minor"),
    ("time", "3/4"),
    ("tempo", "Largo cantabile  ♩=58"),
    ("voices", "rh,lh"),
    ("form", "Intro(2)-Intro'(4)-A(12)-A'(8)-T(4)-B(12)-B'(10)-P(6)-P'(6)-A''(12)-Coda(16)"),
]


def expression_marks() -> dict[int, dict[str, str]]:
    """圆滑线 / 换气点 / 发卡线。

    三条规则，每一条都对应语义审计真报过的错：

    1. **整小节休止上不连线** —— 给没有音的地方画弧，画得出来，但没有意义；
    2. **圆滑线只在段内** —— 跨过段落边界等于"一句话说到一半换了个人"；
    3. **终止和弦不连线** —— 收束的那一下应该是断的，连上去就听不见终止。
    """
    marks: dict[int, dict[str, str]] = {}

    def add(bar: int, where: str, token: str) -> None:
        slot = marks.setdefault(bar, {})
        slot[where] = (slot.get(where, "") + " " + token).strip()

    silent = {1, 2}          # 引子前两小节：右手全休止
    terminal = {92}          # 终止和弦：不连、不渐
    no_slur = silent | terminal

    spans = {name: span for name, _m, _c, _t, span in SECTIONS}
    spans["Coda"] = 3                      # 尾声收得慢，三小节一口气

    for name, a, b in RANGES:
        for start in range(a, b + 1, spans[name]):
            end = min(start + spans[name] - 1, b)
            live = [x for x in range(start, end + 1) if x not in no_slur]
            if len(live) < 2:
                continue                   # 整组都是休止或终止和弦，跳过
            add(live[0], "head", "slurStart=true")
            add(live[-1], "tail", "slurEnd=true")
        add(b, "tail", "phrase=true")      # 段尾必须呼吸

    # 引子的第 2 小节右手整小节休止，呼吸只能记在左手那个持续的低音上。
    add(2, "ltail", "phrase=true")

    for start, kind, end in HAIRPINS:
        add(start, "head", f"{kind}=true")
        add(end, "tail", "hairpinEnd=true")
    return marks


def build_score() -> str:
    bars = _slice_bars(CODA)
    if len(bars) != len(CODA_CHORDS):
        raise ValueError(f"尾声切成 {len(bars)} 小节，和弦表有 {len(CODA_CHORDS)} 个")
    coda = [(CODA_CHORDS[i], bars[i], _lh(CODA_CHORDS[i], CODA_TEXTURE[i]),
             CODA_DYN.get(i, "")) for i in range(len(bars))]

    return render_piano_text(
        sections=[(name, mel) for name, mel, _c, _t, _s in SECTIONS],
        harmony={name: ch for name, _m, ch, _t, _s in SECTIONS},
        texture={name: tx for name, _m, _c, tx, _s in SECTIONS},
        dynamics=DYNAMICS,
        coda=coda,
        headers=HEADERS,
        marks=expression_marks(),
        lh_fn=_lh,
    )




# ---------------------------------------------------------------------------
# 连贯性：把动机数出来
# ---------------------------------------------------------------------------
# 判据本身在 `scoreir/motifs.py`，这里只是把这首曲子的谱面喂进去。
# 它数的是「sigh（叹息：下行级进）」与「call（呼唤：上行四/五度）」在全曲的
# 原型 / 模进 / 碎片 / 倒影四种形态，以及它们覆盖了多少小节。

def motif_report(text: str | None = None) -> dict:
    return motifs.report(text or build_score())


def main() -> None:
    text = build_score()
    out = (Path(__file__).resolve().parent.parent
           / "corpus" / "scores" / "piano" / "night-voyage.txt")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    bars = sum(1 for line in text.splitlines() if line.strip() == "|") // 2
    rep = motif_report(text)
    print(f"written {out} | bars={bars} | lines={len(text.splitlines())}")
    print(f"motif {motifs.line(rep)}")


if __name__ == "__main__":
    main()
