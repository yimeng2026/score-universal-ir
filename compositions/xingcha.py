"""《星槎》—— 123 小节 B 小调 4/4 华丽小品（♩≈100，约 4′55″）。

三次推进：A（L2）→ 第一爆发（L3，第 45 小节）→ 中段 D 大调退潮（L1/L2）→
第二爆发（L4，第 83 小节）→ 八小节留白 → 第三次全奏（L4，第 103 小节）→ 尾声转 B 大调。

材料 M1「槎」：**根—五—三—八**（0–4–2–7），先跳后收再冲顶，像船头破浪；
与《灼华》的 0–2–4–6（级进加♭7）走向相反。

用法：python compositions/xingcha.py
"""

from __future__ import annotations

import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from compositions._grand import KEYS, assemble, check, finish, flat, ramp, render  # noqa: E402

KEY = KEYS["b_minor"]
MOTIF = (0, 4, 2, 7)
BASE_RH = 71          # B4
BASE_LH = 47          # B2

PLAN = [
    ("Intro", flat([0, 6, 0, 5], 10, 1, ("dyn=pp",))),
    ("A", flat([0, 5, 2, 6], 22, 2, ("dyn=mp",))),
    ("Build1", ramp([0, 5, 2, 6], 12, 2, 3, ("cresc=true",))),
    ("Climax1", flat([0, 5, 6, 0], 8, 3, ("hairpinEnd=true", "dyn=f"))),
    ("Interlude", flat([2, 5, 0, 6], 7, 1, ("dyn=p",))),
    ("Interlude2", flat([2, 5, 0, 6], 7, 2, ("dyn=mp",))),
    ("Build2", ramp([0, 6, 5, 0], 12, 2, 3, ("cresc=true",))),
    ("Climax2", flat([0, 6, 5, 0], 12, 4, ("hairpinEnd=true", "dyn=ff"))),
    ("Retreat", flat([0, 5], 8, 1, ("dyn=p",))),
    ("Build3", ramp([0, 6, 2, 0], 12, 2, 4, ("cresc=true",))),
    ("Coda", flat([0, 6, 5, 0], 13, 4, ("hairpinEnd=true", "dyn=fff"))),
]


def build() -> str:
    sections, total = assemble(KEY, PLAN, MOTIF, BASE_RH, BASE_LH)
    finish(sections, ["B5", "D#6", "F#6", "B6"])
    check(sections, Fraction(1))
    head = [
        "# title: 星槎（B 小调 → B 大调 · {total} 小节华丽小品）",
        "# composer: ScoreIR AI",
        "# key: B Minor",
        "# time: 4/4",
        "# tempo: Allegro  ♩=100（演奏用 tempo map 见 corpus/performance/xingcha-tempo.json）",
        "# voices: rh,lh",
        "# form: {form}",
        "# note: {total} 小节；三次推进，中段 D 大调；卡农式低音八度只在两次全奏出现，"
        "其余段左手留白，避免一直很满。",
    ]
    return render(head, sections, total)


BUILDS = {"xingcha.txt": build}


def main() -> None:
    out = ROOT / "corpus" / "scores" / "piano"
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in BUILDS.items():
        text = fn()
        (out / name).write_text(text, encoding="utf-8")
        print(f"{name}: {len(text.splitlines())} 行")


if __name__ == "__main__":
    main()
