#!/usr/bin/env python
"""校验导入语料：每 part 每小节的时值总和是否等于拍号。

为什么需要这一条：几何审计查得出「谱面画得对不对」，查不出「音乐导入得对不对」。
`backup`/`forward` 处理错、连音线合并错、整段音符丢失，谱面照样整齐好看。
时值守恒是导入层唯一**不依赖渲染**的硬检查。

用法：
    python tools/corpus/validate.py <imported_dir> [manifest.jsonl]
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scoreir import engine                      # noqa: E402
from scoreir import instruments as I            # noqa: E402

_DUR = re.compile(r"\bd=(\d+(?:/\d+)?)")
_STAFF = re.compile(r"\bstaff=(\S+)")


def _beats(time_sig: str) -> Fraction:
    try:
        num, den = str(time_sig).split("/", 1)
        return Fraction(int(num)) * 4 / int(den)
    except (ValueError, ZeroDivisionError):
        return Fraction(4)


def check_file(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    time_sig = "4/4"
    for line in text.splitlines():
        if line.startswith("# time:"):
            time_sig = line.split(":", 1)[1].strip()
            break
    want = _beats(time_sig)

    problems: list[str] = []
    parts = 0
    measures = 0
    cur = None
    # 两行谱表（钢琴、竖琴）在一个 part 里有两条独立时间线，靠 `staff=` 区分。
    # 混着累加会把左右手各 4 拍算成 8 拍 —— 时值守恒必须**按时间线**查。
    acc: dict[str, Fraction] = {}
    bar = 0
    n_bars_by_part: dict[str, int] = {}

    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# part:"):
            if cur is not None:
                n_bars_by_part[cur] = bar
            cur = s.split(":", 1)[1].strip()
            parts += 1
            bar = 0
            acc = {}
            continue
        if not cur or not s or s.startswith("#"):
            continue
        if s == "|":
            measures += 1
            bar += 1
            # 允许弱起（不足）与连音线跨小节造成的溢出，但偏差要记账
            for lane, total in sorted(acc.items()):
                if total != want:
                    delta = total - want
                    kind = "短" if delta < 0 else "长"
                    suffix = f" [{lane}]" if lane != "-" else ""
                    problems.append(f"{cur} 第 {bar} 小节时值{kind} "
                                    f"{abs(delta)}（{total} vs {want}）{suffix}")
            acc = {}
            continue
        m = _DUR.search(s)
        if m:
            # `d=` 是**全音符**比例：d=1/4 是一个四分音符（1 拍），d=1 是 4 拍。
            # 第一版把分数当四分音符数直接累加，于是 d=3/4 被算成 0.75 拍，
            # 1172 份全部「不合格」—— 校验器自己写错了单位。
            raw = m.group(1)
            lane = _STAFF.search(s)
            key = lane.group(1) if lane else "-"
            acc[key] = acc.get(key, Fraction(0)) + Fraction(raw) * 4

    if cur is not None:
        n_bars_by_part[cur] = bar

    if len(set(n_bars_by_part.values())) > 1:
        problems.append(f"各 part 小节数不一致：{sorted(set(n_bars_by_part.values()))}")

    return {"file": str(path), "parts": parts, "measures": measures,
            "problems": problems}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    root = Path(argv[1])
    # 默认只校验 manifest 里登记的段：`build.py` 不清空输出目录，重跑后目录里
    # 会残留上一轮被拒收的段；扫目录会把它们当成「问题文件」。
    manifest = Path(argv[2]) if len(argv) > 2 else root / "manifest.jsonl"
    if manifest.exists():
        files = []
        for line in manifest.open(encoding="utf-8"):
            rec = json.loads(line)
            for seg in rec.get("segments", []):
                files.append(root / seg["file"])
        files = sorted(set(files))
        missing = [f for f in files if not f.exists()]
        if missing:
            print(f"manifest 登记了 {len(missing)} 个不存在的文件，例如 "
                  f"{missing[0].name}")
            return 1
        print(f"按 manifest 校验 {len(files)} 份")
    else:
        files = sorted(root.rglob("*.txt"))
        print(f"没有 manifest，扫目录 {len(files)} 份")

    bad = 0
    kinds = Counter()
    total_measures = 0
    for fp in files:
        rep = check_file(fp)
        total_measures += rep["measures"]
        if rep["problems"]:
            bad += 1
            for p in rep["problems"][:3]:
                kinds[p.split("小节")[1].strip()[:24]] += 1
            if bad <= 5:
                print(f"  {fp.name}")
                for p in rep["problems"][:3]:
                    print("     ", p)

    print(f"\n有问题的文件 {bad}/{len(files)}；小节总数 {total_measures:,}")
    if kinds:
        print("问题种类：")
        for k, v in kinds.most_common(10):
            print(f"  {v:5d}  {k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
