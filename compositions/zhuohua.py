"""《灼华》—— 129 小节 D 小调 4/4 华丽小品（♩≈92，约 5′36″）。

学《长明》的骨架（4/4、十六分织体、奏鸣式段落），但把**推进做成三次**：
呈示（L2）→ 第一爆发（L3，第 49 小节）→ 中段退到 F 大调（L1/L2）→
第二爆发（L4，第 89 小节）→ 短暂退潮 → 第三次全奏（L4 + 高潮音区）→ 尾声转 D 大调。

材料 M1「灼」：**根—三—五—♭7**（0–2–4–6），每拍头音；与《长明》的
F–A♭–C–B♭（0–2–4–3）只差末音，但落点不同（♭7 悬而未决）。

织体四级见 `compositions/_grand.py`：L1 单线、L2 加三度与十六分填隙、
L3 三音和弦、L4 高低八度——**靠音区拉宽**而不是堆音，避免糊。

用法：python compositions/zhuohua.py
"""

from __future__ import annotations

import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from compositions._grand import KEYS, assemble, check, finish, flat, ramp, render  # noqa: E402

KEY = KEYS["d_minor"]
MAJOR = KEYS["d_major"]
MOTIF = (0, 2, 4, 6)
BASE_RH = 74          # D5
BASE_LH = 38          # D2

PLAN = [
    ("Intro", flat([0, 5, 0, 6], 12, 1, ("dyn=pp",))),
    ("A", flat([0, 5, 2, 6], 24, 2, ("dyn=mp",))),
    ("Build1", ramp([0, 5, 2, 6], 12, 2, 3, ("cresc=true",))),
    ("Climax1", flat([0, 5, 6, 0], 8, 3, ("hairpinEnd=true", "dyn=f"))),
    ("Interlude", flat([2, 5, 0, 4], 8, 1, ("dyn=p",))),
    ("Interlude2", flat([2, 5, 0, 4], 8, 2, ("dyn=mp",))),
    ("Build2", ramp([0, 6, 5, 0], 12, 2, 3, ("cresc=true",))),
    ("Climax2", flat([0, 6, 5, 0], 12, 4, ("hairpinEnd=true", "dyn=ff"))),
    ("Retreat", flat([0, 5], 8, 1, ("dyn=p",))),
    ("Build3", ramp([0, 6, 2, 0], 12, 2, 4, ("cresc=true",))),
    ("Coda", flat([0, 6, 5, 0], 13, 4, ("hairpinEnd=true", "dyn=fff"))),
]


def build() -> str:
    sections, total = assemble(KEY, PLAN, MOTIF, BASE_RH, BASE_LH)
    final = ["D5", "F#5", "A5", "D6"]
    finish(sections, final)
    check(sections, Fraction(1))
    head = [
        "# title: 灼华（D 小调 → D 大调 · {total} 小节华丽小品）",
        "# composer: ScoreIR AI",
        "# key: D Minor",
        "# time: 4/4",
        "# tempo: Andante con moto  ♩=92（演奏用 tempo map 见 corpus/performance/zhuohua-tempo.json）",
        "# voices: rh,lh",
        "# form: {form}",
        "# note: {total} 小节；三次推进（Climax1 L3 → Climax2 L4 → Coda L4），中段转 F 大调；"
        "最高音 D7 只在第三次全奏出现一次；织体加密靠音区与八度，不靠堆音。",
    ]
    return render(head, sections, total)


BUILDS = {"zhuohua.txt": build}


def main() -> None:
    out = ROOT / "corpus" / "scores" / "piano"
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in BUILDS.items():
        text = fn()
        (out / name).write_text(text, encoding="utf-8")
        print(f"{name}: {len(text.splitlines())} 行")


if __name__ == "__main__":
    main()
