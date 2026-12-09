#!/usr/bin/env python
"""把已生成好的谱面文本分册渲染成纯净 PNG 谱页 + PDF。

为什么要和 compose.py 分开
--------------------------
全量 2000 小节 × 55 分谱，一次性 compile 整份总谱会撑爆内存（55 行谱表 ×
420 小节就爆过一次）。compose.py 的 render_pdfs 已经是「按乐章分册 + 每 part
单独渲染」，这里直接复用它，并把入口独立出来，好处：

* 谱面生成（数小时）与渲染（数十分钟）解耦 —— 渲染失败可单独重跑，
  不必重算几千次 LLM 调用；
* 可以只渲染指定乐章 / 指定分谱做抽查。

用法
----
    python tools/render_zhan.py --score artifacts/zhan/score.txt \
        --out artifacts/zhan --all

    # 只抽查：第一乐章总谱 + 几份分谱
    python tools/render_zhan.py --score artifacts/zhan/score.txt \
        --out artifacts/zhan --movements 1 --parts fl1,cl1,vn1
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scoreir import work_plan as W                       # noqa: E402
from scoreir import paginate                             # noqa: E402
from tools.compose import render_pdfs                    # noqa: E402


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--score", default="artifacts/zhan/score.txt")
    ap.add_argument("--out", default="artifacts/zhan")
    ap.add_argument("--movements", default="", help="只渲染这些乐章，逗号分隔；空=全部")
    ap.add_argument("--parts", default="", help="只渲染这些分谱，逗号分隔；空=全部")
    ap.add_argument("--no-score", action="store_true")
    ap.add_argument("--no-parts", action="store_true")
    ap.add_argument("--all", action="store_true", help="显式渲染全部（等价默认）")
    a = ap.parse_args(argv[1:])

    sp = Path(a.score)
    if not sp.exists():
        print(f"** 找不到谱面 {sp} **", file=sys.stderr)
        return 2
    score = sp.read_text(encoding="utf-8")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    plan = W.build_plan()
    mvs = ([int(x) for x in a.movements.split(",") if x.strip()]
           or sorted({b.movement for b in plan.blocks}))
    parts = ([x.strip() for x in a.parts.split(",") if x.strip()]
             or [p.id for p in plan.parts])

    t0 = time.time()
    print(f"渲染：总谱 {len(mvs)} 册 / 分谱 {len(parts)} 份", flush=True)
    led = render_pdfs(score, plan, out, movements=mvs, parts=parts,
                      score_pdf=not a.no_score, part_pdf=not a.no_parts,
                      score_page=paginate.SCORE_A3_TALL)   # 55 分谱全编制需要更大开本
    (out / "render-ledger.json").write_text(
        json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")

    n_score = sum(1 for x in led["score"] if x["pdf"])
    n_parts = sum(1 for x in led["parts"] if x["pdf"])
    n_png = sum(x["pages"] for x in led["score"] + led["parts"])
    print(f"完成：总谱 PDF {n_score}/{len(led['score'])}，"
          f"分谱 PDF {n_parts}/{len(led['parts'])}，共 {n_png} 页谱图，"
          f"用时 {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
