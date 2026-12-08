"""跨谱表记谱的可运行证明：《交错》（16 小节，双手越位）。

为什么要有这一首
----------------
跨谱表不是「换个坐标画符头」，它同时要改四件事：加线的基准、符干的方向、
符杠的分组、以及弧线朝哪一侧。任何一处漏改，谱面都不会报错，只会变得读不懂 ——
所以必须有**真曲子**跑一遍三层判据才有意义。

十六小节里把三种情形都用上：

    A  1–4    常规：右手高音谱表，左手低音谱表
    A' 5–8    左手**升进**高音谱表（和弦 E4+G4+C5 写在 treble，本行要挂 4 根加线）
    B  9–12   双手交叉：右手**下探**低音谱表（A3–E3），左手留在高音谱表
    Coda 13–16 回到常规，收在主和弦

判据上，这一首必须是「用了就得对」：
  * 每一处 `staff=` 跨过去都**更省加线**（`crossstaff_excess` 不报）；
  * 跨谱表的符头若落到目标谱表之外，必然挂着加线（`crossstaff_ledger_missing` 不报）；
  * 同时保留踏板与装饰音（同一份谱面里三套新机制并存，互不干扰）。
"""

from __future__ import annotations

from pathlib import Path

from scoreir import crossstaff as xs

OUT = Path(__file__).resolve().parent.parent / "corpus" / "scores" / "piano"
FORM = "A(4)-A'(4)-B(4)-Coda(4)"

# 右手：(音, 时值, 附加属性)。B 段整段写进低音谱表（staff=bass）。
RH: list[list[tuple[str, str, str]]] = [
    # A —— 1–4
    [("C5", "1/4", "ped=down orn=grace:D5"), ("E5", "1/4", ""),
     ("G5", "1/4", ""), ("E5", "1/4", "")],
    [("D5", "1/4", ""), ("F5", "1/4", ""), ("A5", "1/4", ""), ("F5", "1/4", "")],
    [("E5", "1/4", ""), ("G5", "1/4", ""), ("C6", "1/4", "orn=trill"), ("G5", "1/4", "")],
    [("C5", "1/4", ""), ("G5", "1/4", ""), ("E5", "1/4", ""),
     ("C5", "1/4", "ped=up phrase=true")],
    # A' —— 5–8：左手整小节停在和弦上，右手全在它上方，两手不抢同一列
    [("G5", "1/4", "ped=down"), ("A5", "1/4", ""), ("B5", "1/4", ""), ("A5", "1/4", "")],
    [("A5", "1/4", ""), ("C6", "1/4", "orn=turn"), ("A5", "1/4", ""), ("G5", "1/4", "")],
    [("G5", "1/4", ""), ("B5", "1/4", ""), ("D6", "1/4", ""), ("B5", "1/4", "")],
    [("C6", "1/4", ""), ("G5", "1/4", ""), ("E5", "1/4", ""),
     ("C5", "1/4", "ped=up phrase=true")],
    # B —— 9–12：双手交叉，右手整段落到低音谱表
    [("A3", "1/4", "staff=bass ped=down"), ("G3", "1/4", "staff=bass"),
     ("F3", "1/4", "staff=bass"), ("E3", "1/4", "staff=bass")],
    [("F3", "1/4", "staff=bass"), ("E3", "1/4", "staff=bass"),
     ("D3", "1/4", "staff=bass"), ("C3", "1/4", "staff=bass")],
    [("D3", "1/4", "staff=bass"), ("E3", "1/4", "staff=bass"),
     ("F3", "1/4", "staff=bass"), ("G3", "1/4", "staff=bass")],
    [("C3", "1/2", "staff=bass"), ("E3", "1/4", "staff=bass"),
     ("G3", "1/4", "staff=bass ped=up phrase=true")],
    # Coda —— 13–16
    [("C5", "1/4", "ped=down"), ("E5", "1/4", ""), ("G5", "1/4", ""), ("C6", "1/4", "")],
    [("B5", "1/2", ""), ("G5", "1/4", "orn=mordent"), ("E5", "1/4", "")],
    [("A5", "1/4", ""), ("F5", "1/4", ""), ("D5", "1/4", ""), ("F5", "1/4", "")],
    [("C5", "1/2", "orn=grace:B4"), ("E5", "1/4", ""),
     ("G5", "1/4", "ped=up phrase=true")],
]

# 左手：时值数字即拍数。5–12 小节整段升进高音谱表。
LH: list[list[tuple[str, int, str]]] = [
    [("C3", 2, ""), ("G3", 2, "")], [("F2", 2, ""), ("C3", 2, "")],
    [("E3", 2, ""), ("G3", 2, "")], [("C3", 4, "")],
    # 5–8：整小节一个和弦，写进高音谱表（本行要挂 2–4 根加线）
    [("E4+G4+C5", 4, "staff=treble")], [("F4+A4+C5", 4, "staff=treble")],
    [("E4+G4+B4", 4, "staff=treble")], [("C4+E4+G4", 4, "staff=treble")],
    # 9–12：双手交叉时左手留在高音谱表
    [("E4+G4+C5", 4, "staff=treble")], [("C4+E4+G4", 4, "staff=treble")],
    [("D4+F4+A4", 4, "staff=treble")], [("C4+E4+G4", 4, "staff=treble")],
    [("C3", 2, ""), ("G3", 2, "")], [("E3", 2, ""), ("G3", 2, "")],
    [("F2", 2, ""), ("C3", 2, "")], [("C3", 4, "")],
]


def _dur(beats: int) -> str:
    return "d=1" if beats == 4 else ("d=1/2" if beats == 2 else "d=1/4")


def _step(pitch: str) -> int:
    letter = pitch[0].upper()
    octave = int(pitch[-1])
    return octave * 7 + xs.LETTER_STEP[letter]


def _check_cross(attrs: str, pitches: list[str], home: str) -> None:
    """生成时自检：每一处跨谱表都必须**更省加线**，否则这首曲子本身就在教错。

    这是把语义判据 `crossstaff_excess` 提到写谱端先跑一遍。等渲染完再发现，
    改起来要重排整段音乐；写作时就知道，改的是那一个音。
    """
    value = ""
    for item in attrs.split():
        key, _, val = item.partition("=")
        if key == "staff":
            value = val
    staff, err = xs.parse_staff(value)
    if not staff:
        return
    if err:
        raise SystemExit(err)
    if staff == home:
        raise SystemExit(f"{home} 声部写了 staff={staff}：这一跨没有产生任何变化")
    need_target = max(xs.ledger_count(_step(p), staff) for p in pitches)
    need_home = max(xs.ledger_count(_step(p), home) for p in pitches)
    if need_target > need_home:
        raise SystemExit(
            f"{'+'.join(pitches)} 跨到 {staff} 要 {need_target} 根加线，"
            f"留在 {home} 只要 {need_home} 根 —— 越跨越远")


def build() -> str:
    lines = [
        "# title: 交错（双手越位）",
        "# key: C Major",
        "# time: 4/4",
        "# tempo: Andante  ♩=76",
        "# voices: rh,lh",
        "# form-spec: romantic-miniature",
        f"# form: {FORM}",
        "# style: romantic",
        "# medium: grand-staff",
        "# voice: rh",
    ]
    for notes in RH:
        for pitch, dur, attrs in notes:
            pitches = pitch.split("+")
            _check_cross(attrs, pitches, "treble")
            lines.append(" ".join(x for x in (pitch, f"d={dur}", attrs) if x))
        lines.append("|")
    lines.append("# voice: lh")
    for notes in LH:
        for pitch, beats, attrs in notes:
            pitches = pitch.split("+")
            _check_cross(attrs, pitches, "bass")
            lines.append(" ".join(x for x in (pitch, _dur(beats), attrs) if x))
        lines.append("|")
    return "\n".join(lines) + "\n"


def main() -> None:
    python_src = build()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "cross-staff.txt").write_text(python_src, encoding="utf-8")
    n_bars = python_src.count("|")
    n_cross = python_src.count("staff=")
    print(f"cross-staff.txt: {len(python_src.splitlines())} 行 / {n_bars} 小节线 / "
          f"{n_cross} 处跨谱表")


if __name__ == "__main__":
    main()
