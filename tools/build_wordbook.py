#!/usr/bin/env python
"""把 render_pdfs 产出的谱页装进 Word 乐谱册。

输入目录布局（tools/compose.py --pdf 的产物）：
    <work>/score-mv1/score-mv1_p1.png ...
    <work>/parts-pdf/<pid>/part-<pid>_p1.png ...

输出：
    <work>/总谱.docx
    <work>/分谱.docx

排序不在这里发明：乐章取 work_plan.MOVEMENTS 的次序；分谱取
instruments.BY_KEY[key].order（与审计的 order_mismatch 同一份事实源）。

用法：
    python tools/build_wordbook.py --work artifacts/work
    python tools/build_wordbook.py --work artifacts/work --only score
    python tools/build_wordbook.py --work artifacts/work --parts cl1,fl1
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scoreir import instruments as I                # noqa: E402
from scoreir import work_plan as W                  # noqa: E402
from scoreir import wordbook as WB                  # noqa: E402

_PAGES = re.compile(r"_p0*(\d+)\.png$", re.I)


def _pages(directory: Path, stem: str) -> list[Path]:
    """按页码数字排，不按文件名字符串排（p10 不能排在 p2 前面）。"""
    out: list[tuple[int, Path]] = []
    for f in directory.glob(f"{stem}_p*.png"):
        m = _PAGES.search(f.name)
        if m:
            out.append((int(m.group(1)), f))
    return [p for _, p in sorted(out)]


def collect_score(work: Path) -> list[WB.Section]:
    sections: list[WB.Section] = []
    title_by_no = {m.index: m.title for m in W.MOVEMENTS}
    sub_by_no = {m.index: f"{m.tonic} {m.mode} · {m.time} · {m.tempo} · {m.bars} 小节"
                 for m in W.MOVEMENTS}
    for d in sorted(work.glob("score-mv*")):
        m = re.search(r"score-mv(\d+)$", d.name)
        if not m or not d.is_dir():
            continue
        no = int(m.group(1))
        pages = _pages(d, f"score-mv{no}")
        if not pages:
            continue
        sections.append(WB.Section(title=title_by_no.get(no, f"第 {no} 乐章"),
                                   subtitle=sub_by_no.get(no, ""),
                                   pages=tuple(WB.Page(p) for p in pages)))
    sections.sort(key=lambda s: next(
        (m.index for m in W.MOVEMENTS if m.title == s.title), 10**6))
    return sections


def collect_parts(work: Path, only: set[str] | None = None) -> list[WB.Section]:
    root = work / "parts-pdf"
    order: dict[str, int] = {}
    titles: dict[str, str] = {}
    for pid, key, _role in W.FORCES:
        order[pid] = I.BY_KEY[key].order
        titles[pid] = f"{pid} · {I.BY_KEY[key].name}"
    ids = [d.name for d in root.iterdir() if d.is_dir()] if root.exists() else []
    if only is not None:
        ids = [p for p in ids if p in only]
    ids = WB.order_sections(ids, order, titles)
    out: list[WB.Section] = []
    for pid in ids:
        pages = _pages(root / pid, f"part-{pid}")
        if not pages:
            continue
        out.append(WB.Section(title=titles.get(pid, pid),
                              subtitle=f"分谱 · {pid}",
                              pages=tuple(WB.Page(p) for p in pages)))
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", default="artifacts/work")
    ap.add_argument("--out-dir", default="", help="输出目录，默认与 --work 相同")
    ap.add_argument("--only", choices=["score", "parts"], default="")
    ap.add_argument("--parts", default="", help="只装订这些分谱（逗号分隔）")
    ap.add_argument("--title", default="金蛇姊妹篇 · 万灯")
    ap.add_argument("--composer", default="ScoreIR")
    ap.add_argument("--subtitle", default="四乐章交响曲 · 合唱终曲")
    ap.add_argument("--date", default="")
    ap.add_argument("--no-score", action="store_true")
    ap.add_argument("--no-parts", action="store_true")
    args = ap.parse_args(argv[1:])

    work = Path(args.work)
    out_dir = Path(args.out_dir) if args.out_dir else work
    out_dir.mkdir(parents=True, exist_ok=True)
    only = {x.strip() for x in args.parts.split(",") if x.strip()} or None
    ledger: dict = {"work": str(work), "books": []}

    if args.only != "parts" and not args.no_score:
        secs = collect_score(work)
        if secs:
            r = WB.build(WB.BookSpec(
                title=args.title, composer=args.composer, subtitle=args.subtitle,
                date=args.date, kind="score", sections=secs),
                out_dir / "总谱.docx")
            ledger["books"].append(r)
            print(f"总谱册：{len(secs)} 乐章 / {r['images']} 图 → {r['out']}")
        else:
            print("未找到 score-mv* 谱页，跳过总谱册")

    if args.only != "score" and not args.no_parts:
        secs = collect_parts(work, only)
        if secs:
            r = WB.build(WB.BookSpec(
                title=args.title, composer=args.composer, subtitle=args.subtitle,
                date=args.date, kind="parts", sections=secs),
                out_dir / "分谱.docx")
            ledger["books"].append(r)
            print(f"分谱册：{len(secs)} 分谱 / {r['images']} 图 → {r['out']}")
        else:
            print("未找到 parts-pdf 谱页，跳过分谱册")

    (out_dir / "wordbook-ledger.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
