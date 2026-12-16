# -*- coding: utf-8 -*-
"""Krippendorff's alpha（ordinal 距离），原生支持缺失评分与不等数评分者。

实现遵循 Krippendorff《Content Analysis》的重合矩阵（coincidence matrix）口径：
对每个单元（片段）内 m 个评分，枚举所有有序评分对并各赋权 1/(m-1)；
ordinal 度量使用类别边际频数计算的累积距离平方。
"""
from __future__ import annotations

import numpy as np


def krippendorff_alpha_ordinal(units: list[list[float]]) -> float | None:
    """units: 每个片段一个评分列表（长度可不同，可为空）。

    返回 alpha ∈ [-1, 1]；有效评分不足（<2 个可配对单元或期望不一致为 0）时返回 None。
    """
    units = [list(u) for u in units if len(u) > 0]
    if not units:
        return None
    values = sorted({float(v) for u in units for v in u})
    if len(values) < 2:
        # 所有评分同一类别：观测不一致为 0；若存在多个评分则完全一致
        return 1.0 if any(len(u) >= 2 for u in units) else None
    idx = {v: i for i, v in enumerate(values)}
    q = len(values)
    o = np.zeros((q, q), dtype=float)
    for u in units:
        m = len(u)
        if m < 2:
            continue  # 单评分单元无法构成重合对，按标准口径不计入重合矩阵/边际
        for a in u:
            ia = idx[float(a)]
            for b in u:
                o[ia, idx[float(b)]] += 1.0 / (m - 1)

    n_total = float(o.sum())
    if n_total < 2:
        return None
    marginals = o.sum(axis=1)

    delta = np.zeros((q, q), dtype=float)
    for i in range(q):
        for j in range(i + 1, q):
            between = float(marginals[i:j + 1].sum())
            d = between - (marginals[i] + marginals[j]) / 2.0
            delta[i, j] = delta[j, i] = d * d

    d_observed = float((o * delta).sum())
    if n_total <= 1:
        return None
    d_expected = float((np.outer(marginals, marginals) * delta).sum() / (n_total - 1))
    if d_expected == 0:
        return 1.0 if d_observed == 0 else None
    alpha = 1.0 - d_observed / d_expected
    return max(-1.0, min(1.0, float(alpha)))
