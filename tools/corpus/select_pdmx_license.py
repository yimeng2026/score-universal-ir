#!/usr/bin/env python
"""直接从 PDMX.csv 筛出「作曲者确属公有领域」的谱，不做全量结构扫描。

为什么绕开扫描
--------------
`scan_pdmx.py` 要把 1.9 GB 的 tar.gz 顺序解压一遍（实测 8.5 分钟，中途还可能被
系统杀掉），而许可判据要的字段 —— `composer_name` / `title` / `license` ——
**PDMX.csv 里全都有**。结构信息（part 名、谱号、乐器）留到导入时从 XML 现读，
那一步本来就要解包，不重复劳动。

更重要的是：许可判据是**主判据**。先按它筛，再谈结构；反过来先扫 25 万份结构
再筛许可，等于把 96% 的时间花在注定要拒的谱上。

用法：
    python tools/corpus/select_pdmx_license.py <PDMX.csv> <out.json> [--min-tracks 4]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import license_gate as G  # noqa: E402


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv_path")
    ap.add_argument("out")
    ap.add_argument("--min-tracks", type=int, default=4)
    ap.add_argument("--year", type=int, default=G.CURRENT_YEAR)
    a = ap.parse_args(argv[1:])

    G.CURRENT_YEAR = a.year
    csv.field_size_limit(10 ** 9)

    keep: list[dict] = []
    why: Counter[str] = Counter()
    n = 0
    with Path(a.csv_path).open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            n += 1
            try:
                tracks = int(row.get("n_tracks") or 0)
            except ValueError:
                tracks = 0
            if tracks < a.min_tracks:
                why["轨数不足"] += 1
                continue
            # CSV 的 path 指向 JSON 元数据（./data/1/11/ID.json），
            # tar 里的 MusicXML 成员名是 mxl/1/11/ID.mxl。
            raw_path = row.get("path") or ""
            mxl_path = raw_path
            if mxl_path.startswith("./data/"):
                mxl_path = "mxl/" + mxl_path[len("./data/"):]
            if mxl_path.endswith(".json"):
                mxl_path = mxl_path[:-len(".json")] + ".mxl"
            # `rights` 必须留空：PDMX.csv 没有 <rights> 列，而它的 `license` 列
            # **已证实不可信** —— 《塞尔达传说》(©1986 Nintendo) 也标 publicdomain。
            # 把 license 喂进 rights 字段，会让所有「作曲者认不出」的谱都靠
            # 「rights 明示公有领域」这条放行（实测从 1531 份暴涨到 12162 份）。
            #
            # 正确做法：license 当**第二重硬约束**（必须声明 PD 且无冲突），
            # 而不是当 rights 声明。许可判据的主判据仍然是作曲者。
            lic = (row.get("license") or "").strip()
            conflict = (row.get("license_conflict") or "").strip().lower()
            if lic not in ("publicdomain", "cc-zero"):
                why[f"license 不是 PD/CC0（{lic or '空'}）"] += 1
                continue
            if conflict in ("true", "1", "yes"):
                why["license_conflict"] += 1
                continue
            rec = {
                "path": mxl_path,
                "meta_path": raw_path,
                "title": (row.get("title") or "").strip(),
                "composer": (row.get("composer_name") or "").strip(),
                "rights": "",
                "license": lic,
                "license_conflict": conflict,
                "collection": "pdmx",
                "score_parts": tracks,
                "measures": int(row.get("song_length.bars") or 0)
                if (row.get("song_length.bars") or "").isdigit() else 0,
                "notes": int(row.get("n_notes") or 0)
                if (row.get("n_notes") or "").isdigit() else 0,
                "license": (row.get("license") or "").strip(),
            }
            v = G.judge(rec)
            if v["verdict"] == "keep":
                rec["_basis"] = v["basis"]
                keep.append(rec)
            else:
                why[v["reasons"][0].split("：")[0].split("（")[0] if v["reasons"] else "?"] += 1

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"CSV 共 {n} 行 → 放行 {len(keep)} 份（≥{a.min_tracks} 轨）")
    print("拒收原因：")
    for k, v in why.most_common(12):
        print(f"   {v:7d}  {k}")
    print(f"→ {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
