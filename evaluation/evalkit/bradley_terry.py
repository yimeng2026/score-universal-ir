# -*- coding: utf-8 -*-
"""Bradley-Terry 排名（MM/Hunter 迭代），输入成对偏好。

平局按双方各 0.5 胜处理（MM 近似；不是带 tie 参数的完整 BT 模型），
在报告中显式说明。比较图必须连通，否则不同分量间无法排名。
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np


def bradley_terry(pairs: list[tuple[str, str, str]],
                  max_iter: int = 2000, tol: float = 1e-10) -> dict:
    """pairs: [(clip_a, clip_b, choice)]，choice ∈ {'A','B','tie'}。

    返回 {"strength": {id: w}, "rank": [ids...], "wins":..., "comparisons":...,
    "iterations": n, "converged": bool}。
    """
    wins = defaultdict(float)
    comparisons = defaultdict(lambda: defaultdict(int))
    ids: set[str] = set()
    n_comparisons = 0
    for a, b, choice in pairs:
        if a == b:
            raise ValueError(f"成对比较的两个片段不能相同：{a}")
        ids.update((a, b))
        comparisons[a][b] += 1
        comparisons[b][a] += 1
        n_comparisons += 1
        if choice == "A":
            wins[a] += 1.0
        elif choice == "B":
            wins[b] += 1.0
        elif choice == "tie":
            wins[a] += 0.5
            wins[b] += 0.5
        else:
            raise ValueError(f"非法 choice={choice!r}（应为 A/B/tie）")

    if not ids:
        return {"strength": {}, "rank": [], "pairs": 0, "converged": False,
                "reason": "没有成对比较数据"}

    # 连通性检查（无向图 BFS）
    nodes = sorted(ids)
    seen = {nodes[0]}
    stack = [nodes[0]]
    while stack:
        u = stack.pop()
        for v in comparisons[u]:
            if v not in seen:
                seen.add(v)
                stack.append(v)
    if len(seen) != len(nodes):
        disconnected = sorted(set(nodes) - seen)
        raise ValueError(
            "成对比较图不连通：以下片段与主分量无比较路径，无法联合排名："
            + ", ".join(disconnected))

    idx = {c: i for i, c in enumerate(nodes)}
    w = np.ones(len(nodes)) / len(nodes)
    W = np.array([wins[c] for c in nodes], dtype=float)
    n_ij = np.zeros((len(nodes), len(nodes)))
    for a in nodes:
        for b, cnt in comparisons[a].items():
            n_ij[idx[a], idx[b]] = cnt

    converged = False
    it = 0
    for it in range(1, max_iter + 1):
        w_old = w.copy()
        w_new = np.zeros_like(w)
        for i in range(len(nodes)):
            denom = 0.0
            for j in range(len(nodes)):
                if i != j and n_ij[i, j] > 0:
                    denom += n_ij[i, j] / (w_old[i] + w_old[j])
            w_new[i] = W[i] / denom if denom > 0 else w_old[i]
        # 归一（sum=1）固定尺度
        w = w_new / w_new.sum()
        if np.max(np.abs(w - w_old) / np.maximum(w_old, 1e-12)) < tol:
            converged = True
            break

    order = sorted(nodes, key=lambda c: w[idx[c]], reverse=True)
    return {
        "strength": {c: round(float(w[idx[c]]), 6) for c in nodes},
        "rank": order,
        "wins_half_points": {c: wins[c] for c in nodes},
        "comparisons": {c: int(sum(comparisons[c].values())) for c in nodes},
        "pairs": n_comparisons,
        "iterations": it,
        "converged": converged,
        "tie_handling": "tie 按双方各 0.5 胜（MM 近似，非显式 tie-BT）",
    }
