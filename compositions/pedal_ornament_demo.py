"""踏板与装饰音的两首可运行证明。

两首都是 16 小节 / 4/4 / rh,lh / 四段蓝图，**只有风格与判据集不同**：

    pedal-nocturne.txt     romantic-miniature：踏板按乐句换，允许琶音
    baroque-ornaments.txt  baroque-miniature：禁止踏板，只允许倚音/颤音/波音/回音
                           且至少用两种

这是「不同风格不同尺子」必须能跑成断言的意思：把同一份谱面声明成另一档，
就要报错；而两首各自声明自己的档位时，语义 / 结构 / 几何全部零缺陷。
"""

from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "corpus" / "scores" / "piano"

FORM = "A(4)-A'(4)-B(4)-Coda(4)"

# 16 小节右手旋律，每行 4 个四分音符（4/4 正好一小节）
RH = [
    ["C5", "E5", "G5", "E5"], ["D5", "F5", "A5", "F5"],
    ["E5", "G5", "B5", "G5"], ["C5", "G5", "E5", "C5"],
    ["C5", "E5", "G5", "C6"], ["B5", "G5", "E5", "G5"],
    ["A5", "F5", "D5", "F5"], ["G5", "E5", "D5", "C5"],
    ["E5", "G5", "C6", "G5"], ["F5", "A5", "D6", "A5"],
    ["G5", "B5", "D6", "B5"], ["C6", "G5", "E5", "C5"],
    ["G5", "E5", "C5", "E5"], ["A5", "F5", "D5", "F5"],
    ["B5", "G5", "F5", "G5"], ["C5", "E5", "G5", "C5"],
]

# 左手：每小节两个二分音符；段落末小节收在主音 C 上
LH = [
    [("C3", 2), ("G3", 2)], [("F2", 2), ("C3", 2)],
    [("E3", 2), ("G3", 2)], [("C3", 4)],
    [("C3", 2), ("G3", 2)], [("G2", 2), ("D3", 2)],
    [("F2", 2), ("C3", 2)], [("C3", 4)],
    [("C3", 2), ("G3", 2)], [("F2", 2), ("C3", 2)],
    [("G2", 2), ("D3", 2)], [("C3", 4)],
    [("E3", 2), ("C3", 2)], [("F2", 2), ("C3", 2)],
    [("G2", 2), ("B2", 2)], [("C3", 4)],
]

# 踏板：每组 down / change / up 都落在同一个段落内（第 1–4 / 5–8 / 9–12 / 13–16 小节）
# 键是 (小节索引, 该小节内第几个事件)
PEDAL_MARKS: dict[tuple[int, int], str] = {
    (0, 0): "down", (1, 3): "up",
    (2, 0): "down", (2, 2): "change", (3, 3): "up",
    (4, 0): "down", (5, 3): "up",
    (6, 0): "down", (7, 3): "up",
    (8, 0): "down", (9, 3): "up",
    (10, 0): "down", (11, 3): "up",
    (12, 0): "down", (13, 3): "up",
    (14, 0): "down", (15, 3): "up",
}

ROMANTIC_ORN: dict[tuple[int, int], str] = {
    (0, 0): "grace:D5", (2, 2): "trill", (4, 0): "turn",
    (6, 2): "mordent", (8, 0): "app:D5", (10, 2): "trill",
    (12, 0): "grace:B4", (14, 2): "turn",
}
BAROQUE_ORN: dict[tuple[int, int], str] = {
    (0, 0): "grace:D5", (2, 2): "mordent", (4, 0): "trill",
    (6, 2): "turn", (8, 0): "grace:B4", (10, 2): "mordent-lower",
    (12, 0): "trill", (14, 2): "turn",
}


def _attrs(bar: int, idx: int, *, pedal: bool, ornaments: dict) -> str:
    out: list[str] = []
    if pedal and (bar, idx) in PEDAL_MARKS:
        out.append(f"ped={PEDAL_MARKS[(bar, idx)]}")
    if (bar, idx) in ornaments:
        out.append(f"orn={ornaments[(bar, idx)]}")
    # 每段末小节的最后一个音是换气点
    if bar in (3, 7, 11, 15) and idx == 3:
        out.append("phrase=true")
    return (" " + " ".join(out)) if out else ""


def _rh_lines(bar: int, *, pedal: bool, ornaments: dict) -> list[str]:
    return [f"{p} d=1/4{_attrs(bar, i, pedal=pedal, ornaments=ornaments)}"
            for i, p in enumerate(RH[bar])]


def _lh_lines(bar: int) -> list[str]:
    out = []
    for pitch, beats in LH[bar]:
        out.append(f"{pitch} d=1" if beats == 4 else f"{pitch} d=1/2")
    return out


def build(title: str, spec: str, *, pedal: bool, ornaments: dict) -> str:
    head = [
        f"# title: {title}",
        "# key: C Major",
        "# time: 4/4",
        "# tempo: Andante  ♩=72",
        "# voices: rh,lh",
        f"# form-spec: {spec}",
        f"# form: {FORM}",
        "# style: " + ("romantic" if spec == "romantic-miniature" else "baroque"),
        "# medium: grand-staff",
    ]
    lines = head + ["# voice: rh"]
    for bar in range(16):
        lines += _rh_lines(bar, pedal=pedal, ornaments=ornaments)
        lines.append("|")
    lines.append("# voice: lh")
    for bar in range(16):
        lines += _lh_lines(bar)
        lines.append("|")
    return "\n".join(lines) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    items = [
        ("pedal-nocturne.txt", "踏板与装饰音（浪漫特性小品）",
         "romantic-miniature", True, ROMANTIC_ORN),
        ("baroque-ornaments.txt", "巴洛克装饰音小品",
         "baroque-miniature", False, BAROQUE_ORN),
    ]
    for name, title, spec, pedal, orn in items:
        text = build(title, spec, pedal=pedal, ornaments=orn)
        (OUT / name).write_text(text, encoding="utf-8")
        print(f"{name}: {len(text.splitlines())} 行 / {text.count('|')} 小节线")


if __name__ == "__main__":
    main()
