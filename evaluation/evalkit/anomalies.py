# -*- coding: utf-8 -*-
"""异常评分检测：直线作答、与共识低一致、稳健离群单元、过快作答。

所有标记都是**复核线索而非作弊结论**：样本很小时（试点 1-3 位评分者）
阈值会不稳定，报告必须连同样本量一起呈现。
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

import numpy as np


def _rankdata(x: list[float]) -> np.ndarray:
    """平均秩（处理并列），零 scipy 依赖。"""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    sx = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and sx[j + 1] == sx[i]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        ranks[order[i:j + 1]] = avg
        i = j + 1
    return ranks


def spearman(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3:
        return None
    rx, ry = _rankdata(x), _rankdata(y)
    if np.std(rx) == 0 or np.std(ry) == 0:
        return None
    return float(np.corrcoef(rx, ry)[0, 1])


def _parse_ts(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def detect_anomalies(records: list[dict],
                     low_corr_threshold: float = 0.2,
                     outlier_z: float = 3.5,
                     min_seconds_per_rating: float = 2.0) -> list[dict]:
    """records: 已解析的长表记录（score 为 int 或 None）。仅分析已评分行。"""
    rated = [r for r in records if r.get("score") is not None]
    flags: list[dict] = []

    by_rater: dict[str, list[dict]] = defaultdict(list)
    for r in rated:
        by_rater[r["rater_id"]].append(r)

    # 1) 直线作答（同一评分者所有已填分数完全相同，且 >=8 个评分单元）
    for rater, rows in by_rater.items():
        scores = [int(r["score"]) for r in rows]
        if len(scores) >= 8 and len(set(scores)) == 1:
            flags.append({
                "rater_id": rater, "clip_id": None, "dimension": None,
                "code": "constant_ratings", "severity": "warning",
                "detail": f"{len(scores)} 个评分全部为 {scores[0]}，疑似直线作答或样本确实无差异",
            })

    # 2) 每个 (clip, dimension) 用其他评分者中位数做留一共识，稳健 z 找离群
    cell: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rated:
        cell[(r["clip_id"], r["dimension"])].append(r)
    for (clip, dim), rows in cell.items():
        if len(rows) < 3:
            continue  # 没有参考共识，不做离群判定
        vals = np.array([int(r["score"]) for r in rows], dtype=float)
        med = float(np.median(vals))
        mad = float(np.median(np.abs(vals - med)))
        if mad == 0:
            # 多数完全一致时，用非零偏差的 1.4826*MAD 退化估计；仍为 0 则按 ±2 分粗判
            for r in rows:
                dev = int(r["score"]) - med
                if abs(dev) >= 2 and (vals == med).sum() >= len(vals) - 1:
                    flags.append({
                        "rater_id": r["rater_id"], "clip_id": clip, "dimension": dim,
                        "code": "isolated_extreme", "severity": "info",
                        "detail": f"评分 {r['score']} 与其余评分者中位数 {med:g} 相差 ≥2（MAD=0，粗规则）",
                    })
            continue
        scale = 1.4826 * mad
        for r in rows:
            z = 0.6745 * (int(r["score"]) - med) / mad  # 等价 (x-med)/scale
            if abs(z) >= outlier_z:
                flags.append({
                    "rater_id": r["rater_id"], "clip_id": clip, "dimension": dim,
                    "code": "statistical_outlier", "severity": "info",
                    "detail": f"评分 {r['score']} 相对中位数 {med:g} 的稳健 z={z:.2f}（阈值 ±{outlier_z}）",
                })

    # 3) 评分者 × 共识的 Spearman 相关（跨全部 clip×dimension 配对）
    # 共识 = 同一 (clip,dim) 其他评分者中位数
    consensus = {}
    for key, rows in cell.items():
        others_med = {}
        for i, r in enumerate(rows):
            other = [int(x["score"]) for j, x in enumerate(rows) if j != i]
            others_med[r["rater_id"]] = float(np.median(other)) if other else None
        consensus[key] = others_med
    for rater, rows in by_rater.items():
        x, y = [], []
        for r in rows:
            ref = consensus[(r["clip_id"], r["dimension"])].get(rater)
            if ref is not None:
                x.append(int(r["score"]))
                y.append(ref)
        rho = spearman(x, y)
        if rho is not None and len(x) >= 8 and rho < low_corr_threshold:
            flags.append({
                "rater_id": rater, "clip_id": None, "dimension": None,
                "code": "low_consensus_agreement", "severity": "warning",
                "detail": f"与留一共识的 Spearman ρ={rho:.2f}（n={len(x)}，阈值 {low_corr_threshold}）；可能是独特品味、误读锚点或乱评",
            })

    # 4) 过快作答（若表单填了时间戳；按该评分者每条评分的平均耗时）
    for rater, rows in by_rater.items():
        durations = []
        for r in rows:
            t0, t1 = _parse_ts(r.get("started_at")), _parse_ts(r.get("finished_at"))
            if t0 and t1 and t1 >= t0:
                durations.append((t1 - t0).total_seconds())
        if len(durations) >= 8:
            med_dt = float(np.median(durations))
            if med_dt < min_seconds_per_rating:
                flags.append({
                    "rater_id": rater, "clip_id": None, "dimension": None,
                    "code": "too_fast", "severity": "info",
                    "detail": f"每条评分中位耗时 {med_dt:.1f}s < {min_seconds_per_rating:.0f}s，且时间戳可能是补填的",
                })

    return flags
