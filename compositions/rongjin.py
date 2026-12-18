"""《熔金》—— 131 小节 G 小调 4/4 华丽小品（♩≈88，约 5′58″）。

三次推进，第一次最克制、第三次最满：Intro/A（L1–L2）→ 爆发一（L3，第 50 小节）→
B♭ 大调间奏 → 爆发二（L4，第 88 小节）→ 六小节低音持续 → 爆发三（L4，第 106 小节）→
尾声转 G 大调。

材料 M1「熔」：**根—♭7—♭6—五**（0–6–5–4）半音下行的"熔滴"，
与《焰轮》的 0–6–4–2 相比中段更窄，和其余四首都不重合。

用法：python compositions/rongjin.py
"""

from __future__ import annotations

import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from compositions._grand import KEYS, assemble, check, finish, flat, ramp, render  # noqa: E402

KEY = KEYS["g_minor"]
MOTIF = (0, 6, 5, 4)
BASE_RH = 74          # D5
BASE_LH = 43          # G2

PLAN = [
    ("Intro", flat([0, 5, 3, 6], 12, 1, ("dyn=pp",))),
    ("A", flat([0, 5, 3, 6], 24, 2, ("dyn=mp",))),
    ("Build1", ramp([0, 5, 3, 6], 14, 2, 3, ("cresc=true",))),
    ("Climax1", flat([0, 5, 6, 0], 10, 3, ("hairpinEnd=true", "dyn=f"))),
    ("Interlude", flat([3, 6, 0, 5], 8, 1, ("dyn=p",))),
    ("Interlude2", flat([3, 6, 0, 5], 8, 2, ("dyn=mp",))),
    ("Build2", ramp([0, 6, 5, 0], 12, 2, 4, ("cresc=true",))),
    ("Climax2", flat([0, 6, 5, 0], 12, 4, ("hairpinEnd=true", "dyn=ff"))),
    ("Retreat", flat([0, 5], 6, 1, ("dyn=p",))),
    ("Build3", ramp([0, 6, 3, 0], 12, 2, 4, ("cresc=true",))),
    ("Coda", flat([0, 6, 5, 0], 13, 4, ("hairpinEnd=true", "dyn=fff"))),
]


def build() -> str:
    sections, total = assemble(KEY, PLAN, MOTIF, BASE_RH, BASE_LH)
    finish(sections, ["G5", "B5", "D6", "G6"])
    check(sections, Fraction(1))
    head = [
        "# title: 熔金（G 小调 → G 大调 · {total} 小节华丽小品）",
        "# composer: ScoreIR AI",
        "# key: G Minor",
        "# time: 4/4",
        "# tempo: Andante  ♩=88（演奏用 tempo map 见 corpus/performance/rongjin-tempo.json）",
        "# voices: rh,lh",
        "# form: {form}",
        "# note: {total} 小节；三次推进，间奏转 B♭ 大调；第三次全奏以低音八度承托高音三音和弦，"
        "半音下行动机只在每拍头音出现，避免糊。",
    ]
    return render(head, sections, total)


BUILDS = {"rongjin.txt": build}


def main() -> None:
    out = ROOT / "corpus" / "scores" / "piano"
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in BUILDS.items():
        text = fn()
        (out / name).write_text(text, encoding="utf-8")
        print(f"{name}: {len(text.splitlines())} 行")


if __name__ == "__main__":
    main()
