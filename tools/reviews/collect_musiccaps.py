# -*- coding: utf-8 -*-
"""MusicCaps 采集器（CC BY-SA 4.0）。

合规要点
--------
- 数据卡许可经 Kaggle 与 HF 双向核实为 CC-BY-SA-4.0（不是任务书预估的 CC BY 4.0），
  见 reviews/sources.json 的 musiccaps 条。
- 只下载 HF 上的单个 CSV（试点固定版本），不访问 YouTube 音频/视频，不抓任何评论页。
- 记录下载 URL、字节数、sha256、时间到 raw/musiccaps-provenance.json。
- 正文写 artifacts/review-corpus/normalized/musiccaps.jsonl（git 忽略），
  提交进 git 的只有后续 manifest 去正文投影。

用法：
    .venv/bin/python -m tools.reviews.collect_musiccaps --limit 2000
    .venv/bin/python tools/reviews/collect_musiccaps.py --csv /path/musiccaps-public.csv
"""
from __future__ import annotations

import argparse
import ast
import csv
import random
from pathlib import Path
from typing import Any

from .common import (
    COLLECTOR_VERSION, NORMALIZED_DIR, RAW_DIR, ensure_dirs, now_iso,
    review_id, sha256_file, sha256_text, write_json, write_jsonl,
)
from .labels import label_text

DEFAULT_URL = (
    "https://hf-mirror.com/datasets/google/MusicCaps/resolve/main/musiccaps-public.csv"
)
CANONICAL_CARD = "https://huggingface.co/datasets/google/MusicCaps"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
ATTRIBUTION = (
    "Google Research MusicCaps (Agostinelli et al., arXiv:2301.11325), "
    "distributed via Kaggle googleai/musiccaps and HuggingFace google/MusicCaps, "
    "licensed CC BY-SA 4.0."
)
DATASET_VERSION = "google/MusicCaps CSV (HF lastModified 2023-03-08, sha 0a51889b)"


def download_csv(url: str, dest: Path) -> dict[str, Any]:
    """流式下载并边写边算 sha256。"""
    import hashlib
    from .common import make_session

    dest.parent.mkdir(parents=True, exist_ok=True)
    sess = make_session()
    with sess.get(url, timeout=120, stream=True) as r:
        if r.status_code != 200:
            raise SystemExit(f"下载失败 HTTP {r.status_code}: {url}\n{r.text[:300]}")
        h = hashlib.sha256()
        n = 0
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        with tmp.open("wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 16):
                if chunk:
                    f.write(chunk)
                    h.update(chunk)
                    n += len(chunk)
        tmp.replace(dest)
    return {"url": url, "dest": str(dest), "bytes": n, "sha256": h.hexdigest(),
            "downloaded_at": now_iso()}


def parse_aspect_list(raw: str) -> list[str]:
    """CSV 里 aspect_list 是 Python list 的字符串形式（也可能是普通逗号串）。"""
    raw = (raw or "").strip()
    if not raw:
        return []
    try:
        val = ast.literal_eval(raw)
        if isinstance(val, (list, tuple)):
            return [str(x).strip() for x in val if str(x).strip()]
    except (ValueError, SyntaxError):
        pass
    return [p.strip() for p in raw.strip("[]").split(",") if p.strip()]


def build_records(csv_path: Path, *, limit: int, seed: int,
                  retrieved_at: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    stats = {"rows_total": 0, "empty_caption": 0, "too_short": 0,
             "no_aspect": 0, "duplicate": 0, "eligible": 0, "selected": 0}
    seen_excerpt: set[str] = set()
    eligible: list[dict[str, Any]] = []

    with csv_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader):
            stats["rows_total"] += 1
            caption = " ".join((row.get("caption") or "").split())
            if not caption:
                stats["empty_caption"] += 1
                continue
            if len(caption) < 20 or len(caption) > 800:
                stats["too_short"] += 1
                continue
            official = parse_aspect_list(row.get("aspect_list", ""))
            lab = label_text(caption, extra_phrases=official)
            if not lab["aspect"]:
                stats["no_aspect"] += 1
                continue
            digest = sha256_text(caption)
            if digest in seen_excerpt:
                stats["duplicate"] += 1
                continue
            seen_excerpt.add(digest)

            ytid = (row.get("ytid") or "").strip()
            rec = {
                "review_id": review_id("musiccaps", ytid, row.get("start_s"), row.get("end_s")),
                "source": "musiccaps",
                "source_item_id": ytid or None,
                "url": CANONICAL_CARD,
                "item_url": f"https://www.youtube.com/watch?v={ytid}" if ytid else None,
                "license": "CC-BY-SA-4.0",
                "license_evidence_url": LICENSE_URL,
                "attribution": ATTRIBUTION,
                "retrieved_at": retrieved_at,
                "dataset_version": DATASET_VERSION,
                "artist": None,  # MusicCaps 刻意不含艺人元数据
                "album": None,
                "aspect": lab["aspect"],
                "label_method": lab["label_method"],
                "polarity": lab["polarity"],
                "polarity_method": lab["polarity_method"],
                "excerpt": caption,
                "language": "en",
                "excerpt_sha256": digest,
                "provenance": {
                    "collector": COLLECTOR_VERSION,
                    "csv_row_index": idx,
                    "start_s": row.get("start_s"),
                    "end_s": row.get("end_s"),
                    "official_aspect_list": official,
                    "is_balanced_subset": row.get("is_balanced_subset"),
                    "is_audioset_eval": row.get("is_audioset_eval"),
                    "label_evidence": lab["evidence"],
                },
            }
            eligible.append(rec)

    stats["eligible"] = len(eligible)
    rng = random.Random(seed)
    if limit and len(eligible) > limit:
        selected = rng.sample(eligible, limit)
    else:
        selected = eligible
    # 抽样后按 review_id 排序，保证输出文件确定性（sample 本身已定集合）。
    selected.sort(key=lambda r: r["review_id"])
    stats["selected"] = len(selected)
    return selected, stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", type=Path, default=None, help="使用本地 musiccaps-public.csv")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--limit", type=int, default=2000, help="确定性抽样上限；0=全部合格行")
    ap.add_argument("--seed", type=int, default=20261216)
    ap.add_argument("--out", type=Path, default=NORMALIZED_DIR / "musiccaps.jsonl")
    args = ap.parse_args(argv)

    ensure_dirs()
    retrieved_at = now_iso()

    if args.csv:
        csv_path = args.csv
        if not csv_path.exists():
            raise SystemExit(f"指定的 CSV 不存在: {csv_path}")
        prov = {"source": "local", "path": str(csv_path),
                "sha256": sha256_file(csv_path), "bytes": csv_path.stat().st_size,
                "used_at": retrieved_at}
    else:
        csv_path = RAW_DIR / "musiccaps-public.csv"
        if csv_path.exists() and csv_path.stat().st_size > 1_000_000:
            prov = {"source": "cache", "url": args.url, "path": str(csv_path),
                    "sha256": sha256_file(csv_path), "bytes": csv_path.stat().st_size,
                    "used_at": retrieved_at}
        else:
            prov = download_csv(args.url, csv_path)
        write_json(RAW_DIR / "musiccaps-provenance.json", prov)

    print(f"CSV: {csv_path} ({prov['bytes']} bytes, sha256={prov['sha256'][:16]}…)")
    records, stats = build_records(csv_path, limit=args.limit, seed=args.seed,
                                   retrieved_at=retrieved_at)
    n = write_jsonl(args.out, records)
    write_json(args.out.with_suffix(".stats.json"),
               {"source": "musiccaps", "generated_at": retrieved_at, "seed": args.seed,
                "limit": args.limit, **stats})
    print(f"行统计: {stats}")
    print(f"→ 写入 {n} 条: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
