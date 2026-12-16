# -*- coding: utf-8 -*-
"""ICC(2,k)：两因素随机、绝对一致、平均测量的组内相关系数。

采用 Shrout & Fleiss / McGraw & Wong 的方差分析口径：

    ICC(A,k) = (MS_R - MS_E) / (MS_R + (MS_C - MS_E) / n)

其中 n=被评对象（片段）数，k=评分者数；R=片段行效应，C=评分者列效应，
E=残差。同时返回一致性口径 ICC(C,k) = (MS_R-MS_E)/MS_R 供参考。

输入必须是完整 n×k 矩阵（某维度上所有评分者都评过的片段）；缺失数据由
调用方按片段剔除非完整单元，或先用 Krippendorff α（原生支持缺失）。
"""
from __future__ import annotations

import numpy as np


def icc_two_way(Y) -> dict:
    """计算 ICC(2,1)/ICC(2,k) 的绝对一致与一致性口径。

    返回 dict：icc_2k（主指标）、icc_21、icc_ck、icc_c1、ms_r/ms_c/ms_e、n/k。
    退化情形（n<2、k<2、零方差）返回对应 None 与 reason，不抛异常。
    """
    Y = np.asarray(Y, dtype=float)
    if Y.ndim != 2:
        raise ValueError("Y 必须是 n(片段) x k(评分者) 二维矩阵")
    n, k = Y.shape
    if n < 2:
        return {"icc_2k": None, "reason": f"完整片段数 n={n}<2，无法估计 ICC"}
    if k < 2:
        return {"icc_2k": None, "reason": f"评分者数 k={k}<2，ICC 需要至少 2 位评分者"}
    if np.isnan(Y).any():
        raise ValueError("ICC 要求完整矩阵；请先剔除非完整片段或改用 krippendorff_alpha_ordinal")

    grand = float(Y.mean())
    row_means = Y.mean(axis=1)
    col_means = Y.mean(axis=0)
    ss_r = float(k * np.sum((row_means - grand) ** 2))
    ss_c = float(n * np.sum((col_means - grand) ** 2))
    ss_t = float(np.sum((Y - grand) ** 2))
    ss_e = max(0.0, ss_t - ss_r - ss_c)  # 浮点误差保护

    df_r, df_c, df_e = n - 1, k - 1, (n - 1) * (k - 1)
    ms_r = ss_r / df_r
    ms_c = ss_c / df_c
    ms_e = ss_e / df_e if df_e > 0 else 0.0

    out = {"n_clips": n, "k_raters": k, "ms_r": ms_r, "ms_c": ms_c, "ms_e": ms_e}

    denom_a1 = ms_r + (k - 1) * ms_e + k * (ms_c - ms_e) / n
    denom_ak = ms_r + (ms_c - ms_e) / n
    out["icc_21"] = float((ms_r - ms_e) / denom_a1) if denom_a1 != 0 else None
    out["icc_2k"] = float((ms_r - ms_e) / denom_ak) if denom_ak != 0 else None
    out["icc_c1"] = float((ms_r - ms_e) / ms_r) if ms_r != 0 else None
    out["icc_ck"] = float((ms_r - ms_e) / ms_r) if ms_r != 0 else None
    # 数值上 ICC 可能因浮点轻微越界；夹到 [-1, 1] 仅用于展示
    for key in ("icc_21", "icc_2k", "icc_c1", "icc_ck"):
        if out[key] is not None:
            out[key] = max(-1.0, min(1.0, out[key]))
    if ms_r == 0 and ms_c == 0 and ms_e == 0:
        out["reason"] = "所有评分完全相同（零方差），ICC 退化为定义问题；完全一致可直接报告"
        out["icc_2k"] = 1.0
    return out
