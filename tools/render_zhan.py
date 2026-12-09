#!/usr/bin/env python
"""把已生成好的谱面文本分册渲染成纯净 PNG/SVG 谱页 + 矢量 PDF。

为什么要和 compose.py 分开
--------------------------
全量 2000 小节 × 55 分谱，一次性 compile 整份总谱会撑爆内存（55 行谱表 ×
420 小节就爆过一次）。compose.py 的 render_pdfs 已经是「按乐章分册 + 每 part
单独渲染」，这里直接复用它，并把入口独立出来，好处：

* 谱面生成与渲染解耦 —— 渲染失败可单独重跑，不必重算乐谱；
* 支持 `--resume` 断点续渲（自动识别已完成分册/分谱，剔除半截 `*_p*.pdf` 残页）；
* 支持 `--workers N` 多进程并行渲染（隔离 `INKSCAPE_PROFILE_DIR` 防配置目录互锁）；
* 支持 `--verify` 自动对每份成品 PDF 执行 `pdfmerge.verify()` 结构校验。

用法
----
    python tools/render_zhan.py --score artifacts/zhan_v4/score.txt \
        --out artifacts/zhan_v4 --all --resume --workers 4 --verify

    # 只抽查：第一乐章总谱 + 几份分谱
    python tools/render_zhan.py --score artifacts/zhan_v4/score.txt \
        --out artifacts/zhan_v4 --movements 1 --parts fl1,cl1,vn1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scoreir import work_plan as W                       # noqa: E402
from scoreir import paginate                             # noqa: E402
from scoreir import pdfmerge                             # noqa: E402
from tools.compose import render_pdfs                    # noqa: E402


def is_score_done(out: Path, mv: int) -> bool:
    """判定某乐章总谱 PDF 是否已完整生成（存在成品 PDF 且无半截单页 *_p*.pdf）。"""
    mv_dir = out / f"score-mv{mv}"
    if not mv_dir.is_dir():
        return False
    pdfs = list(mv_dir.glob("score-*.pdf"))
    partials = list(mv_dir.glob("*_p*.pdf"))
    return any(p.stat().st_size > 0 for p in pdfs) and not partials


def is_part_done(out: Path, pid: str) -> bool:
    """判定某分谱 PDF 是否已完整生成（存在 part-<pid>.pdf 且无 part-<pid>_p*.pdf）。"""
    p_dir = out / "parts-pdf" / pid
    if not p_dir.is_dir():
        return False
    pdfs = list(p_dir.glob("part-*.pdf"))
    partials = list(p_dir.glob("part-*_p*.pdf"))
    return any(p.stat().st_size > 0 for p in pdfs) and not partials


def _render_worker(task: tuple[str, str, int | None, str | None, str]) -> dict:
    """多进程渲染单任务：隔离 Inkscape 配置目录避免 ~/.config 互锁。"""
    score_path, out_dir, mv, pid, profile_dir = task
    os.makedirs(profile_dir, exist_ok=True)
    os.environ["INKSCAPE_PROFILE_DIR"] = profile_dir
    os.environ["XDG_CONFIG_HOME"] = profile_dir
    score = Path(score_path).read_text(encoding="utf-8")
    plan = W.build_plan()
    if mv is not None:
        return render_pdfs(
            score, plan, Path(out_dir),
            movements=[mv], parts=[],
            score_pdf=True, part_pdf=False,
            score_page=paginate.SCORE_A2,
        )
    return render_pdfs(
        score, plan, Path(out_dir),
        movements=[], parts=[pid] if pid else [],
        score_pdf=False, part_pdf=True,
        score_page=paginate.SCORE_A2,
    )


def _verify_ledger(led: dict) -> dict:
    """对 ledger 中每份已生成的 PDF 运行 pdfmerge.verify() 并汇总。"""
    ok_count = 0
    total = 0
    for item in led.get("score", []) + led.get("parts", []):
        pdf = item.get("pdf")
        if pdf and Path(pdf).exists():
            total += 1
            v = pdfmerge.verify(pdf)
            item["verify"] = v
            if v.get("ok"):
                ok_count += 1
    return {"verified": ok_count, "total": total}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--score", default="artifacts/zhan/score.txt")
    ap.add_argument("--out", default="artifacts/zhan")
    ap.add_argument("--movements", default="", help="只渲染这些乐章，逗号分隔；空=全部")
    ap.add_argument("--parts", default="", help="只渲染这些分谱，逗号分隔；空=全部")
    ap.add_argument("--no-score", action="store_true")
    ap.add_argument("--no-parts", action="store_true")
    ap.add_argument("--all", action="store_true", help="显式渲染全部（等价默认）")
    ap.add_argument("--resume", action="store_true",
                    help="断点续渲：跳过已完成且无残留 *_p*.pdf 的总谱/分谱")
    ap.add_argument("--workers", type=int, default=1,
                    help="并行进程数（默认 1；>1 时隔离各进程 Inkscape 配置目录）")
    ap.add_argument("--verify", action="store_true",
                    help="渲染后逐份执行 pdfmerge.verify() 并写入 render-ledger.json")
    a = ap.parse_args(argv[1:])

    sp = Path(a.score)
    if not sp.exists():
        print(f"** 找不到谱面 {sp} **", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    plan = W.build_plan()
    mvs = ([int(x) for x in a.movements.split(",") if x.strip()]
           or sorted({b.movement for b in plan.blocks}))
    parts = ([x.strip() for x in a.parts.split(",") if x.strip()]
             or [p.id for p in plan.parts])

    if a.resume:
        orig_mvs, orig_parts = len(mvs), len(parts)
        if not a.no_score:
            mvs = [m for m in mvs if not is_score_done(out, m)]
        if not a.no_parts:
            parts = [p for p in parts if not is_part_done(out, p)]
        print(f"断点续渲：总谱待渲 {len(mvs)}/{orig_mvs} 册，"
              f"分谱待渲 {len(parts)}/{orig_parts} 份", flush=True)

    t0 = time.time()
    print(f"渲染：总谱 {0 if a.no_score else len(mvs)} 册 / "
          f"分谱 {0 if a.no_parts else len(parts)} 份（workers={a.workers}）", flush=True)

    if a.workers <= 1:
        score = sp.read_text(encoding="utf-8")
        led = render_pdfs(score, plan, out, movements=mvs, parts=parts,
                          score_pdf=not a.no_score, part_pdf=not a.no_parts,
                          score_page=paginate.SCORE_A2)
    else:
        led = {"score": [], "parts": []}
        tasks: list[tuple[str, str, int | None, str | None, str]] = []
        prof_root = out / ".inkscape-profiles"
        idx = 0
        if not a.no_score:
            for m in mvs:
                tasks.append((str(sp), str(out), m, None, str(prof_root / f"w{idx % a.workers}")))
                idx += 1
        if not a.no_parts:
            for pid in parts:
                tasks.append((str(sp), str(out), None, pid, str(prof_root / f"w{idx % a.workers}")))
                idx += 1
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            futs = [ex.submit(_render_worker, t) for t in tasks]
            for fut in as_completed(futs):
                res = fut.result()
                led["score"].extend(res.get("score", []))
                led["parts"].extend(res.get("parts", []))

    if a.verify:
        v_sum = _verify_ledger(led)
        led["verifySummary"] = v_sum
        print(f"PDF 校验：{v_sum['verified']}/{v_sum['total']} 份通过")

    (out / "render-ledger.json").write_text(
        json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")

    n_score = sum(1 for x in led["score"] if x.get("pdf"))
    n_parts = sum(1 for x in led["parts"] if x.get("pdf"))
    n_png = sum(x.get("pages", 0) for x in led["score"] + led["parts"])
    print(f"完成：总谱 PDF {n_score}/{len(led['score'])}，"
          f"分谱 PDF {n_parts}/{len(led['parts'])}，共 {n_png} 页谱图，"
          f"用时 {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
