#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""人类评分分析 CLI：信度（ICC(2,k)、Krippendorff α）、Bradley-Terry 排名、异常检测。

用法：
  python -m evaluation.analyze validate --ratings evaluation/pilot-pack/ratings_R1_blank.csv
  python -m evaluation.analyze analyze  --ratings ratings.csv [--pairs pairs.csv] \
                                        --out evaluation/pilot-pack/analysis

设计原则：试点包初始没有任何人类评分，此时 analyze 必须成功返回一个
status=awaiting_data 的报告，而不是崩溃或编造指标。
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from evaluation.evalkit.loaders import (
    load_dimensions, dimension_ids, load_ratings_csv, load_pairs_csv,
)
from evaluation.evalkit.icc import icc_two_way
from evaluation.evalkit.krippendorff import krippendorff_alpha_ordinal
from evaluation.evalkit.bradley_terry import bradley_terry
from evaluation.evalkit.anomalies import detect_anomalies


def analyze_ratings(records: list[dict]) -> dict:
    dims_meta = {d["id"]: d for d in load_dimensions()["dimensions"]}
    rated = [r for r in records if r.get("score") is not None]
    by_dim: dict[str, list[dict]] = defaultdict(list)
    for r in rated:
        by_dim[r["dimension"]].append(r)

    dim_results = {}
    for dim in dimension_ids():
        rows = by_dim.get(dim, [])
        clips = sorted({r["clip_id"] for r in rows})
        raters = sorted({r["rater_id"] for r in rows if r["rater_id"]})
        # alpha：每个片段一个评分列表（允许缺失/不等人数）
        units = []
        for c in clips:
            units.append([int(r["score"]) for r in rows if r["clip_id"] == c])
        alpha = krippendorff_alpha_ordinal(units)

        # ICC：仅保留所有评分者都评了的完整片段，构造 n×k
        icc_info = None
        complete_clips = []
        if len(raters) >= 2:
            matrix = []
            for c in clips:
                by_rater = {r["rater_id"]: int(r["score"])
                            for r in rows if r["clip_id"] == c}
                if all(rt in by_rater for rt in raters):
                    matrix.append([by_rater[rt] for rt in raters])
                    complete_clips.append(c)
            if len(complete_clips) >= 2:
                icc_info = icc_two_way(np.array(matrix, dtype=float))
            else:
                icc_info = {"icc_2k": None,
                            "reason": f"完整片段 n={len(complete_clips)}<2（需所有 {len(raters)} 位评分者都评过）"}
        elif rows:
            icc_info = {"icc_2k": None, "reason": "只有 1 位评分者，无法估计评分者间信度"}

        clip_means = {}
        for c in clips:
            vals = [int(r["score"]) for r in rows if r["clip_id"] == c]
            clip_means[c] = {"mean": round(float(np.mean(vals)), 3),
                             "n": len(vals), "sd": round(float(np.std(vals, ddof=1)), 3) if len(vals) > 1 else 0.0}
        all_scores = [int(r["score"]) for r in rows]
        dim_results[dim] = {
            "zh": dims_meta[dim]["zh"],
            "n_ratings": len(rows),
            "n_clips_rated": len(clips),
            "n_raters": len(raters),
            "raters": raters,
            "mean": round(float(np.mean(all_scores)), 3) if all_scores else None,
            "krippendorff_alpha_ordinal": round(alpha, 4) if alpha is not None else None,
            "icc": icc_info,
            "clip_means": clip_means,
        }

    anomalies = detect_anomalies(records)
    return {
        "status": "ok" if rated else "awaiting_data",
        "n_records": len(records),
        "n_rated": len(rated),
        "dimensions": dim_results,
        "anomalies": anomalies,
        "interpretation_guide": {
            "icc_2k": "ICC(2,k) 平均测量绝对一致；<0.5 信度不足，0.5-0.75 中等，0.75-0.9 良好，>0.9 优秀（样本少时置信区间宽）",
            "alpha": "Krippendorff α（ordinal）；探索性研究建议 ≥0.667，常规结论建议 ≥0.80；低于阈值应扩评分者/校准锚点",
            "anomalies": "异常标记是复核线索而非作弊结论；n<3 位评分者时大多数检测不会触发",
        },
    }


def analyze_pairs(pair_rows: list[dict]) -> dict:
    pref = [(p["a"], p["b"], p["choice"]) for p in pair_rows
            if p.get("trial_type", "pairwise_preference") == "pairwise_preference"
            and p["choice"] in ("A", "B", "tie")]
    abx = [p for p in pair_rows if p.get("trial_type") == "abx" and p["choice"] in ("X", "Y")]
    out = {"pairwise_trials": len(pref), "abx_trials": len(abx)}
    if len(pref) >= 2:
        try:
            out["bradley_terry"] = bradley_terry(pref)
        except ValueError as e:
            out["bradley_terry"] = {"rank": [], "error": str(e)}
    else:
        out["bradley_terry"] = {"rank": [], "reason": f"有效成对比较仅 {len(pref)} 条，至少需要 2 条"}
    if abx:
        # ABX 正误需要密封试验键（unknown 对应 A/B）；表单 CSV 不含键时只计数
        out["abx_note"] = "ABX 正确率需结合生成时的密封试验键计算；当前仅回收原始选择"
    return out


def render_markdown(result: dict, pair_result: dict | None, source_name: str) -> str:
    L = ["# 人类听觉评分分析报告（自动生成）\n",
         f"- 数据源：`{source_name}`",
         f"- 状态：`{result['status']}`；记录 {result['n_records']} 行，已评分 {result['n_rated']} 行。",
         "- 本报告是**对已回收评分的统计**；在评分回收前不包含任何人耳结论。\n"]
    if result["status"] == "awaiting_data":
        L += ["## 当前没有任何已填写评分\n",
              "请按 `evaluation/pilot-pack/README_评分说明.md` 完成盲听并填写 CSV，然后重新运行：\n",
              "```bash",
              "python -m evaluation.analyze analyze --ratings <填写后的 ratings.csv> \\",
              "    --pairs <填写后的 pairwise.csv> --out evaluation/pilot-pack/analysis",
              "```\n"]
        return "\n".join(L)

    L.append("## 维度信度与均值\n")
    L.append("| 维度 | n 评分 | 评分者 | 片段 | 均值 | Krippendorff α(ordinal) | ICC(2,k) | ICC 说明 |")
    L.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
    for dim, d in result["dimensions"].items():
        icc = d.get("icc") or {}
        icc_v = icc.get("icc_2k")
        L.append("| {zh} `{id}` | {n} | {nr} | {nc} | {mean} | {a} | {icc} | {reason} |".format(
            zh=d["zh"], id=dim, n=d["n_ratings"], nr=d["n_raters"], nc=d["n_clips_rated"],
            mean=d["mean"] if d["mean"] is not None else "—",
            a=d["krippendorff_alpha_ordinal"] if d["krippendorff_alpha_ordinal"] is not None else "—",
            icc=round(icc_v, 4) if isinstance(icc_v, (int, float)) else "—",
            reason=icc.get("reason", "")))
    L.append("")

    L.append("## 各片段维度均值（盲听编号）\n")
    for dim, d in result["dimensions"].items():
        if not d["clip_means"]:
            continue
        cells = "；".join(f"{c}={v['mean']}(n={v['n']}"
                         + (f",sd={v['sd']}" if v["n"] > 1 else "") + ")"
                         for c, v in sorted(d["clip_means"].items()))
        L.append(f"- **{d['zh']} `{dim}`**：{cells}")
    L.append("")

    if pair_result:
        bt = pair_result.get("bradley_terry", {})
        L.append("## Bradley-Terry 成对排名\n")
        L.append(f"- 成对试验 {pair_result['pairwise_trials']} 条；ABX 试验 {pair_result['abx_trials']} 条。")
        if bt.get("rank"):
            L.append("- 排名（强→弱）：" + " > ".join(bt["rank"]))
            L.append("- 强度：" + "，".join(f"{k}={v}" for k, v in bt["strength"].items()))
            L.append(f"- 迭代 {bt['iterations']} 次，收敛={bt['converged']}；{bt.get('tie_handling','')}")
        else:
            L.append("- " + bt.get("reason") or bt.get("error", "数据不足"))
        L.append("")

    L.append("## 异常评分标记（复核线索，非结论）\n")
    if not result["anomalies"]:
        L.append("未触发检测（样本量小或无异常模式）。\n")
    else:
        L.append("| 评分者 | 片段 | 维度 | 代码 | 级别 | 说明 |")
        L.append("| --- | --- | --- | --- | --- | --- |")
        for a in result["anomalies"]:
            L.append(f"| {a['rater_id']} | {a['clip_id'] or '—'} | {a['dimension'] or '—'} "
                     f"| {a['code']} | {a['severity']} | {a['detail']} |")
        L.append("")

    L.append("## 信度不足时怎么办\n")
    L.append("1. 先看是哪个维度低：`timbral_comfort/harmonic_direction` 等需要统一校准——用 "
             "`evaluation/pilot-pack/校准锚点.md` 的 1/3/5 锚点组织一次 15 分钟校准试听。")
    L.append("2. 增加评分者：试点最低 3 人；信度不足时扩到 5–8 人（ICC/α 随 k 变化，报告按实际 k 重算）。")
    L.append("3. 检查片段与流程：是否每段 ≥30 秒、响度是否统一（-16 LUFS）、是否有顺序/疲劳效应；"
             "必要时增加 ABX/成对比较样本（每对建议 ≥3 个判断/人）。")
    L.append("4. 异常标记先与评分者本人核对（误读锚点/设备问题），不要直接删数据；剔除须留痕并在报告说明。\n")
    return "\n".join(L)


def cmd_validate(args) -> int:
    ok = True
    records, errors = load_ratings_csv(args.ratings)
    print(f"ratings: {len(records)} rows, {len([r for r in records if r['score'] is not None])} scored, "
          f"{len(errors)} errors")
    for e in errors:
        print("ERROR:", e)
        ok = False
    if args.pairs:
        pairs, perrors = load_pairs_csv(args.pairs)
        print(f"pairs: {len(pairs)} filled trials, {len(perrors)} errors")
        for e in perrors:
            print("ERROR:", e)
            ok = False
    return 0 if ok else 2


def cmd_analyze(args) -> int:
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    records, errors = load_ratings_csv(args.ratings)
    if errors:
        for e in errors:
            print("ERROR:", e)
        return 2
    result = analyze_ratings(records)

    pair_result = None
    if args.pairs and Path(args.pairs).exists():
        pair_rows, perrors = load_pairs_csv(args.pairs)
        if perrors:
            for e in perrors:
                print("PAIR ERROR:", e)
            return 2
        pair_result = analyze_pairs(pair_rows)

    (out_dir / "reliability.json").write_text(
        json.dumps({"ratings": result, "pairs": pair_result}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    (out_dir / "reliability.md").write_text(
        render_markdown(result, pair_result, args.ratings), encoding="utf-8")
    with (out_dir / "anomalies.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["rater_id", "clip_id", "dimension", "code", "severity", "detail"], lineterminator="\n")
        w.writeheader()
        for a in result["anomalies"]:
            w.writerow(a)
    print(f"status={result['status']} rated={result['n_rated']} anomalies={len(result['anomalies'])}")
    print(f"-> {out_dir / 'reliability.md'}")
    print(f"-> {out_dir / 'reliability.json'}")
    print(f"-> {out_dir / 'anomalies.csv'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="校验评分 CSV 结构/枚举/范围")
    v.add_argument("--ratings", required=True)
    v.add_argument("--pairs")
    v.set_defaults(func=cmd_validate)

    a = sub.add_parser("analyze", help="计算信度、BT 排名与异常检测并写报告")
    a.add_argument("--ratings", required=True)
    a.add_argument("--pairs")
    a.add_argument("--out", required=True)
    a.set_defaults(func=cmd_analyze)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
