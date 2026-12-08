"""刻谱重构的字节级门禁：既有钢琴谱渲染结果必须与已入库 SVG 完全一致。

为什么需要它
------------
把图元从 `render_piano.py` 搬到 `engrave.py` 是纯内部重构。重构的正确性没有别的
判据可用 —— 测试全绿只说明「没崩」，而搬运时最容易出的错是**少搬一个常量**，
后果不是异常，是某个音的加线少画一根、某条弧线矮 2px。唯一能抓住它的，是把
已入库的 SVG 当作基准逐字节比对。

用已入库 SVG 而不是重新生成一份基准：那些文件是**对外承诺过**的产物，
基准若由被测代码自己生成，就等于让被告当法官。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scoreir import engine, paginate                      # noqa: E402
from scoreir.render_piano import render_grand_pages        # noqa: E402
from scoreir.visual_spec import UnifiedScoreStyle          # noqa: E402

# 覆盖不同机制：普通夜曲 / 踏板装饰音 / 巴洛克装饰音 / 交叉关系 / 跨谱表 / 长篇
SCORES = ("glazed-night", "pedal-nocturne", "baroque-ornaments",
          "night-voyage", "evening-star", "cross-staff")


def main() -> int:
    reg = engine.RuleRegistry(ROOT / "rules")
    bad = 0
    for name in SCORES:
        src = ROOT / "corpus" / "scores" / "piano" / f"{name}.txt"
        if not src.exists():
            print(f"[跳过] {name}: 无谱料")
            continue
        bundle = engine.compile_score(src.read_text(encoding="utf-8"), "piano", reg)
        pages = render_grand_pages(bundle, UnifiedScoreStyle(), paginate.A4)
        committed = sorted((ROOT / "examples" / "rendered_scores" / name)
                           .glob(f"{name}_p*.svg"))
        if not committed:
            print(f"[跳过] {name}: 无已入库 SVG")
            continue
        if len(pages) != len(committed):
            print(f"[失败] {name}: 页数 {len(pages)} != 已入库 {len(committed)}")
            bad += 1
            continue
        diff_pages = 0
        first_diff = ""
        for i, path in enumerate(committed):
            old = path.read_text(encoding="utf-8").strip()
            new = pages[i].strip()
            if old != new:
                diff_pages += 1
                if not first_diff:
                    a, b = old.splitlines(), new.splitlines()
                    for ln, (x, y) in enumerate(zip(a, b), 1):
                        if x != y:
                            first_diff = f"  第 {i + 1} 页第 {ln} 行\n    旧: {x[:120]}\n    新: {y[:120]}"
                            break
                    else:
                        first_diff = f"  第 {i + 1} 页行数不同（{len(a)} vs {len(b)}）"
        if diff_pages:
            print(f"[失败] {name}: {diff_pages}/{len(committed)} 页有差异")
            print(first_diff)
            bad += 1
        else:
            print(f"[一致] {name}: {len(committed)} 页逐字节相同")
    print("门禁：" + ("通过" if not bad else f"失败 {bad} 部"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
