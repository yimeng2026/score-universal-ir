"""《朱明》—— 127 小节 E 小调 4/4 华丽小品（♩≈96，约 5′17″）。

三次推进，第三次最亮：A（L2）→ 爆发一（L3，第 47 小节）→ G 大调间奏 →
爆发二（L4，第 85 小节）→ 四小节留白 → 爆发三（L4，第 101 小节，右手抬高一八度）→
尾声转 E 大调。

材料 M1「明」：**根—三—八—三**（0–4–7–4），大跳后回落，像日光在窗棂上折返；
与《星槎》的 0–4–2–7 相比第二个音就分开。

用法：python compositions/zhuming.py
"""

from __future__ import annotations

import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from compositions._grand import KEYS, assemble, check, finish, flat, ramp, render  # noqa: E402

KEY = KEYS["e_minor"]
MOTIF = (0, 4, 7, 4)
BASE_RH = 76          # E5
BASE_LH = 40          # E2

PLAN = [
    ("Intro", flat([0, 5, 2, 6], 12, 1, ("dyn=pp",))),
    ("A", flat([0, 5, 2, 6], 22, 2, ("dyn=mp",))),
    ("Build1", ramp([0, 5, 2, 6], 13, 2, 3, ("cresc=true",))),
    ("Climax1", flat([0, 5, 6, 0], 10, 3, ("hairpinEnd=true", "dyn=f"))),
    ("Interlude", flat([2, 5, 0, 6], 8, 1, ("dyn=p",))),
    ("Interlude2", flat([2, 5, 0, 6], 8, 2, ("dyn=mp",))),
    ("Build2", ramp([0, 6, 2, 0], 12, 2, 3, ("cresc=true",))),
    ("Climax2", flat([0, 6, 5, 0], 12, 4, ("hairpinEnd=true", "dyn=ff"))),
    ("Retreat", flat([0, 5], 4, 1, ("dyn=p",))),
    ("Build3", ramp([0, 6, 5, 2], 12, 2, 4, ("cresc=true",))),
    ("Coda", flat([0, 5, 6, 0], 14, 4, ("hairpinEnd=true", "dyn=fff"))),
]


def build() -> str:
    sections, total = assemble(KEY, PLAN, MOTIF, BASE_RH, BASE_LH)
    finish(sections, ["E5", "G#5", "B5", "E6"])
    check(sections, Fraction(1))
    head = [
        "# title: 朱明（E 小调 → E 大调 · {total} 小节华丽小品）",
        "# composer: ScoreIR AI",
        "# key: E Minor",
        "# time: 4/4",
        "# tempo: Allegro moderato  ♩=96（演奏用 tempo map 见 corpus/performance/zhuming-tempo.json）",
        "# voices: rh,lh",
        "# form: {form}",
        "# note: {total} 小节；三次推进，间奏转 G 大调；尾声前保留四小节留白，"
        "让第三次全奏有落差；织体四级，不叠加装饰音。",
    ]
    return render(head, sections, total)


BUILDS = {"zhuming.txt": build}


def main() -> None:
    out = ROOT / "corpus" / "scores" / "piano"
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in BUILDS.items():
        text = fn()
        (out / name).write_text(text, encoding="utf-8")
        print(f"{name}: {len(text.splitlines())} 行")


if __name__ == "__main__":
    main()
