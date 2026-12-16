# -*- coding: utf-8 -*-
"""合并各采集器的 normalized JSONL → 校验 → corpus.jsonl + 去正文 manifest。

产物
----
- artifacts/review-corpus/corpus.jsonl     全量记录（含 excerpt；git 忽略）
- reviews/manifest/review_manifest.csv     去正文清单（提交 git）
- reviews/manifest/summary.json            条数/分布/哈希摘要（提交 git）

manifest 保留 schema 中除 excerpt 外的全部字段，aspect 以分号连接，
provenance 以 JSON 字符串保存；每行带 excerpt_sha256 与字符数，
任何人拿到合规语料包都能核对清单一致性，但仓库本身不分发正文。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .common import (
    ASPECTS, COMMITTED_MANIFEST_DIR, CORPUS_JSONL, LANGUAGES, MANIFEST_CSV,
    NORMALIZED_DIR, POLARITIES, SUMMARY_JSON, ensure_dirs, now_iso,
    sha256_file, sha256_text, write_json, write_jsonl,
)

_REVIEW_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{5,96}$")
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_SOURCES = ("musiccaps", "wikipedia-zh", "wikipedia-en", "song-describer")

MANIFEST_FIELDS = [
    "review_id", "source", "source_item_id", "url", "item_url", "license",
    "license_evidence_url", "attribution", "retrieved_at", "dataset_version",
    "artist", "album", "language", "aspect", "polarity", "label_method",
    "polarity_method", "excerpt_chars", "excerpt_sha256", "provenance_json",
]


def validate_record(rec: dict[str, Any]) -> list[str]:
    """轻量 schema 校验（无第三方依赖），返回错误列表；空列表=通过。"""
    errs: list[str] = []
    required = ["review_id", "source", "url", "license", "retrieved_at",
                "artist", "album", "aspect", "polarity", "excerpt", "language"]
    for k in required:
        if k not in rec:
            errs.append(f"缺少字段 {k}")
    if errs:
        return errs  # 后续检查无意义

    if not _REVIEW_ID_RE.match(rec["review_id"]):
        errs.append("review_id 不符合命名规则")
    if rec["source"] not in _SOURCES:
        errs.append(f"source 未注册: {rec['source']}")
    if not str(rec["url"]).startswith(("http://", "https://")):
        errs.append("url 必须是 http(s) URI")
    if not _TS_RE.match(rec["retrieved_at"]):
        errs.append("retrieved_at 必须是 YYYY-MM-DDTHH:MM:SSZ")
    if rec["language"] not in LANGUAGES:
        errs.append(f"language 非法: {rec['language']}")
    if rec["polarity"] not in POLARITIES:
        errs.append(f"polarity 非法: {rec['polarity']}")
    asp = rec["aspect"]
    if not isinstance(asp, list) or not asp:
        errs.append("aspect 必须是非空数组")
    else:
        if len(set(asp)) != len(asp):
            errs.append("aspect 有重复值")
        bad = [a for a in asp if a not in ASPECTS]
        if bad:
            errs.append(f"aspect 含非法值: {bad}")
    ex = rec["excerpt"]
    if not isinstance(ex, str) or not ex.strip():
        errs.append("excerpt 必须是非空字符串")
    elif rec.get("excerpt_sha256") and rec["excerpt_sha256"] != sha256_text(ex):
        errs.append("excerpt_sha256 与正文不一致")
    if rec.get("excerpt_sha256") and not _SHA_RE.match(rec["excerpt_sha256"]):
        errs.append("excerpt_sha256 格式错误")
    for nullable in ("artist", "album", "source_item_id", "item_url",
                     "dataset_version", "license_evidence_url", "attribution"):
        v = rec.get(nullable)
        if v is not None and not isinstance(v, str):
            errs.append(f"{nullable} 必须是 string 或 null")
    return errs


def merge_inputs(inputs: list[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    merged: dict[str, dict[str, Any]] = {}
    for path in inputs:
        if not path.exists():
            errors.append(f"输入不存在: {path}")
            continue
        with path.open(encoding="utf-8") as f:
            for ln, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as e:
                    errors.append(f"{path.name}:{ln} JSON 解析失败: {e}")
                    continue
                verrs = validate_record(rec)
                if verrs:
                    errors.append(f"{path.name}:{ln} {rec.get('review_id', '?')} -> {'; '.join(verrs)}")
                    continue
                rid = rec["review_id"]
                if rid in merged:
                    # 跨源同一 review_id 只允许内容完全一致
                    if merged[rid].get("excerpt_sha256") != rec.get("excerpt_sha256"):
                        errors.append(f"review_id 冲突且摘要不同: {rid}")
                    continue
                merged[rid] = rec
    return list(merged.values()), errors


def records_to_manifest_rows(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for r in records:
        rows.append({
            "review_id": r["review_id"],
            "source": r["source"],
            "source_item_id": r.get("source_item_id") or "",
            "url": r["url"],
            "item_url": r.get("item_url") or "",
            "license": r["license"],
            "license_evidence_url": r.get("license_evidence_url") or "",
            "attribution": r.get("attribution") or "",
            "retrieved_at": r["retrieved_at"],
            "dataset_version": r.get("dataset_version") or "",
            "artist": r.get("artist") or "",
            "album": r.get("album") or "",
            "language": r["language"],
            "aspect": ";".join(r["aspect"]),
            "polarity": r["polarity"],
            "label_method": r.get("label_method", ""),
            "polarity_method": r.get("polarity_method", ""),
            "excerpt_chars": len(r["excerpt"]),
            "excerpt_sha256": r["excerpt_sha256"],
            "provenance_json": json.dumps(r.get("provenance", {}), ensure_ascii=False,
                                          sort_keys=True),
        })
    return rows


def compute_summary(records: list[dict[str, Any]], corpus_path: Path,
                    inputs: list[Path]) -> dict[str, Any]:
    by_source = Counter(r["source"] for r in records)
    by_lang = Counter(r["language"] for r in records)
    by_pol = Counter(r["polarity"] for r in records)
    aspect_total = Counter(a for r in records for a in r["aspect"])
    aspect_by_source: dict[str, Counter] = {}
    for r in records:
        c = aspect_by_source.setdefault(r["source"], Counter())
        for a in r["aspect"]:
            c[a] += 1
    by_source_lang = Counter((r["source"], r["language"]) for r in records)
    dates = sorted(r["retrieved_at"] for r in records)
    return {
        "generated_at": now_iso(),
        "schema": "reviews/schema/review.schema.json",
        "total_records": len(records),
        "date_range": {"min": dates[0] if dates else None, "max": dates[-1] if dates else None},
        "corpus_jsonl": str(corpus_path.relative_to(Path.cwd()))
        if corpus_path.is_relative_to(Path.cwd()) else str(corpus_path),
        "corpus_sha256": sha256_file(corpus_path) if corpus_path.exists() else None,
        "corpus_note": "正文文件在 git 之外（artifacts/ 已忽略）；manifest 只存 sha256 与字符数。",
        "inputs": [str(p) for p in inputs],
        "by_source": dict(sorted(by_source.items())),
        "by_language": dict(sorted(by_lang.items())),
        "by_source_language": {f"{s}/{l}": n for (s, l), n in sorted(by_source_lang.items())},
        "by_polarity": dict(sorted(by_pol.items())),
        "aspect_counts": {a: aspect_total.get(a, 0) for a in ASPECTS},
        "aspect_by_source": {
            s: {a: c.get(a, 0) for a in ASPECTS} for s, c in sorted(aspect_by_source.items())
        },
        "license_counts": dict(Counter(r["license"] for r in records)),
        "unique_albums_with_name": len({r["album"] for r in records if r.get("album")}),
        "unique_artists_with_name": len({r["artist"] for r in records if r.get("artist")}),
        "label_methods": dict(Counter(r.get("label_method", "") for r in records)),
        "manifest_fields": MANIFEST_FIELDS,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, nargs="*",
                    default=sorted(NORMALIZED_DIR.glob("*.jsonl")))
    ap.add_argument("--corpus-out", type=Path, default=CORPUS_JSONL)
    ap.add_argument("--manifest", type=Path, default=MANIFEST_CSV)
    ap.add_argument("--summary", type=Path, default=SUMMARY_JSON)
    args = ap.parse_args(argv)

    ensure_dirs()
    inputs = [p for p in args.input if not p.name.endswith(".stats.json")]
    records, errors = merge_inputs(inputs)
    if errors:
        print("校验/合并错误：")
        for e in errors[:50]:
            print("  -", e)
        print(f"共 {len(errors)} 个错误；已中止，未写 manifest。")
        return 2

    # 稳定排序：source -> review_id
    records.sort(key=lambda r: (r["source"], r["review_id"]))
    n_corpus = write_jsonl(args.corpus_out, records)

    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    rows = records_to_manifest_rows(records)
    with args.manifest.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        w.writerows(rows)

    summary = compute_summary(records, args.corpus_out, inputs)
    write_json(args.summary, summary)
    print(f"合并 {len(inputs)} 个输入 → {n_corpus} 条")
    print("by_source:", summary["by_source"])
    print("by_language:", summary["by_language"])
    print("by_polarity:", summary["by_polarity"])
    print("aspect_counts:", summary["aspect_counts"])
    print(f"→ corpus   {args.corpus_out}")
    print(f"→ manifest {args.manifest} ({args.manifest.stat().st_size} bytes)")
    print(f"→ summary  {args.summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
