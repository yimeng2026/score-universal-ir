"""《焰轮》—— 133 小节 C 小调 4/4 华丽小品（♩≈88，约 6′03″）。

三次推进且**一次比一次宽**：Intro/A（L1–L2）→ 爆发一（L3）→ A♭ 大调间奏 →
爆发二（L4）→ 低音八度留白 → 爆发三（L4 + 上行模进）→ 尾声转 C 大调。

材料 M1「轮」：**根—♭7—五—三**（0–6–4–2）下行旋转，与《长明》的
上行四音 M1 方向相反，也与前两首的 0–2–4–6 / 0–4–2–7 不同。

用法：python compositions/yanlun.py
"""

from __future__ import annotations

import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from compositions._grand import KEYS, assemble, check, finish, flat, ramp, render  # noqa: E402

KEY = KEYS["c_minor"]
MOTIF = (0, 6, 4, 2)
BASE_RH = 72          # C5
BASE_LH = 36          # C2

PLAN = [
    ("Intro", flat([0, 5, 3, 6], 14, 1, ("dyn=pp",))),
    ("A", flat([0, 5, 3, 6], 22, 2, ("dyn=mp",))),
    ("Build1", ramp([0, 5, 3, 6], 14, 2, 3, ("cresc=true",))),
    ("Climax1", flat([0, 5, 6, 0], 10, 3, ("hairpinEnd=true", "dyn=f"))),
    ("Interlude", flat([3, 6, 0, 5], 8, 1, ("dyn=p",))),
    ("Interlude2", flat([3, 6, 0, 5], 8, 2, ("dyn=mp",))),
    ("Build2", ramp([0, 6, 4, 0], 14, 2, 4, ("cresc=true",))),
    ("Climax2", flat([0, 6, 4, 0], 12, 4, ("hairpinEnd=true", "dyn=ff"))),
    ("Retreat", flat([0, 5], 8, 1, ("dyn=p",))),
    ("Build3", ramp([0, 6, 3, 0], 12, 2, 4, ("cresc=true",))),
    ("Coda", flat([0, 6, 5, 0], 14, 4, ("hairpinEnd=true", "dyn=fff"))),
]


def build() -> str:
    sections, total = assemble(KEY, PLAN, MOTIF, BASE_RH, BASE_LH)
    finish(sections, ["C5", "E5", "G5", "C6"])
    check(sections, Fraction(1))
    head = [
        "# title: 焰轮（C 小调 → C 大调 · {total} 小节华丽小品）",
        "# composer: ScoreIR AI",
        "# key: C Minor",
        "# time: 4/4",
        "# tempo: Andante  ♩=88（演奏用 tempo map 见 corpus/performance/yanlun-tempo.json）",
        "# voices: rh,lh",
        "# form: {form}",
        "# note: {total} 小节；三次推进，间奏转 A♭ 大调；第三次全奏用低音八度 + 高音三音和弦，"
        "音区拉到 C1–C7，踏板每小节一换防止糊。",
    ]
    return render(head, sections, total)


BUILDS = {"yanlun.txt": build}


def main() -> None:
    out = ROOT / "corpus" / "scores" / "piano"
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in BUILDS.items():
        text = fn()
        (out / name).write_text(text, encoding="utf-8")
        print(f"{name}: {len(text.splitlines())} 行")


if __name__ == "__main__":
    main()
