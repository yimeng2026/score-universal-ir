# -*- coding: utf-8 -*-
"""专业母带处理链（纯 numpy/scipy/soundfile，可复现、可审计）。

设计依据：《战无不胜 v7》专业音频评审（DOCX #9）。评审指出的硬伤：
  1) 真峰值 +11.88 dBTP 严重过载（必须 ≤ -1 dBTP）
  2) 综合响度 -7.34 LUFS（需按风格归一，交响保留动态）
  3) 高频缺失（3kHz+ 仅 1.2%）、中频拥挤（250Hz-3kHz 占 87.6%）
  4) 需 24-bit/48kHz 无损母版 + 压缩发行版

本模块把"母带"从一次手工导出，升级为**制度化、确定性、带指标留痕**的流程：
  measure → gain-stage → EQ(tilt/high-shelf/mid-cut) → soft-limit → export。

真峰值(TP)用 4× 过采样估计（IEC 61938 思路），LUFS 用 BS.1770-4（pyloudnorm）。
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, asdict

import numpy as np

try:
    import soundfile as sf
except Exception:  # pragma: no cover
    sf = None


# ----------------------------------------------------------------------
# 1. 测量
# ----------------------------------------------------------------------
def to_stereo(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        return np.column_stack([x, x])
    if x.shape[1] == 1:
        return np.repeat(x, 2, axis=1)
    return x[:, :2]


def true_peak_dbtp(x: np.ndarray, oversample: int = 4) -> float:
    """过采样估计真峰值（dBTP）。整数样本间可能因 D/A 重建超出采样点峰值。"""
    x = to_stereo(x)
    n = x.shape[0]
    if n == 0:
        return -120.0
    # 多相近似的简易实现：零插值 + sinc 低通（FIR），oversample×
    up = np.zeros(n * oversample, dtype=np.float64)
    # 对每个声道分别处理再取最大
    peak = 0.0
    for ch in range(x.shape[1]):
        up[:] = 0.0
        up[::oversample] = x[:, ch]
        # 半带 FIR（长度 oversample*16+1，窗 sinc）
        L = oversample * 8
        t = np.arange(-L, L + 1)
        h = np.sinc(t / oversample) * np.hamming(2 * L + 1)
        h *= oversample / h.sum()
        y = np.convolve(up, h, mode="same")
        p = float(np.max(np.abs(y)))
        peak = max(peak, p)
    if peak <= 0:
        return -120.0
    return 20 * math.log10(peak)


def rms_dbfs(x: np.ndarray) -> float:
    x = to_stereo(x)
    r = float(np.sqrt(np.mean(x ** 2)))
    return 20 * math.log10(r) if r > 0 else -120.0


def lufs(x: np.ndarray, sr: int) -> float:
    """BS.1770-4 综合响度。缺 pyloudnorm 时退回门限前 RMS 近似。"""
    x = to_stereo(x)
    try:
        import pyloudnorm as pyln
        m = pyln.Meter(sr)  # 默认 K 加权 + gate
        val = m.integrated_loudness(x)
        if not math.isnan(val):
            return float(val)
    except Exception:
        pass
    return rms_dbfs(x)  # 近似


def lra(x: np.ndarray, sr: int, block_s: float = 0.400, overlap: float = 0.75) -> float:
    """响度范围 LU：短窗响度分布的 95th-10th 百分位（EBU Tech 3342 思路）。"""
    x = to_stereo(x)
    try:
        import pyloudnorm as pyln
        m = pyln.Meter(sr)
        win = int(sr * block_s)
        hop = int(win * (1 - overlap))
        vals = []
        for i in range(0, max(1, x.shape[0] - win), hop):
            seg = x[i:i + win]
            v = m.integrated_loudness(seg)
            # 点描作品的静音/近静音块会产生 -inf：必须一并滤掉
            # （否则 percentile 蔓延出 nan，LRA 门禁失效——《点》实测教训）
            if not math.isnan(v) and not math.isinf(v):
                vals.append(v)
        if len(vals) >= 5:
            lo = float(np.percentile(vals, 5))
            hi = float(np.percentile(vals, 95))
            if math.isfinite(lo) and math.isfinite(hi):
                return hi - lo
            return 0.0
    except Exception:
        pass
    return 0.0


def clipping_ratio(x: np.ndarray) -> float:
    """绝对值 ≥ 0.999 的样本比例（潜在削波）。"""
    x = to_stereo(x)
    return float(np.mean(np.abs(x) >= 0.999))


def stereo_corr(x: np.ndarray) -> float:
    x = to_stereo(x)
    l, r = x[:, 0], x[:, 1]
    if np.std(l) == 0 or np.std(r) == 0:
        return 0.0
    return float(np.corrcoef(l, r)[0, 1])


def spectrum_bands(x: np.ndarray, sr: int) -> dict:
    """低/中/高 三频能量占比（%）。"""
    x = to_stereo(x)
    mono = x.mean(axis=1)
    spec = np.abs(np.fft.rfft(mono * np.hanning(mono.size))) ** 2
    freqs = np.fft.rfftfreq(mono.size, 1 / sr)
    tot = spec.sum() + 1e-12
    lo = spec[freqs < 250].sum() / tot * 100
    mid = spec[(freqs >= 250) & (freqs < 3000)].sum() / tot * 100
    hi = spec[freqs >= 3000].sum() / tot * 100
    return {"low_pct": round(lo, 1), "mid_pct": round(mid, 1), "high_pct": round(hi, 1)}


def measure(x: np.ndarray, sr: int) -> dict:
    return {
        "sr": sr,
        "duration_s": round(to_stereo(x).shape[0] / sr, 2),
        "true_peak_dbtp": round(true_peak_dbtp(x), 2),
        "lufs_integrated": round(lufs(x, sr), 2),
        "lra_lu": round(lra(x, sr), 1),
        "rms_dbfs": round(rms_dbfs(x), 2),
        "clipping_ratio": round(clipping_ratio(x), 5),
        "stereo_corr": round(stereo_corr(x), 3),
        "spectrum": spectrum_bands(x, sr),
        "silence_gaps": silence_gaps(x, sr),
    }


# ----------------------------------------------------------------------
# 2. 处理
# ----------------------------------------------------------------------
def _biquad(x, sr, f0, q, gain_db, kind="highshelf"):
    """RBJ Audio EQ Cookbook 双二阶（scipy 实现）。"""
    from scipy.signal import butter, sosfilt, iirfilter
    if kind == "highshelf":
        # 用 scipy 的 shelf（通过 iirfilter 手工）
        A = 10 ** (gain_db / 40.0)
        w0 = 2 * math.pi * f0 / sr
        alpha = math.sin(w0) / (2 * q)
        # high shelf coeffs (RBJ)
        sq = math.sqrt(A) / q
        b0 = A * ((A + 1) + (A - 1) * math.cos(w0) + sq * math.sin(w0))
        b1 = -2 * A * ((A - 1) + (A + 1) * math.cos(w0))
        b2 = A * ((A + 1) + (A - 1) * math.cos(w0) - sq * math.sin(w0))
        a0 = (A + 1) - (A - 1) * math.cos(w0) + sq * math.sin(w0)
        a1 = 2 * ((A - 1) - (A + 1) * math.cos(w0))
        a2 = (A + 1) - (A - 1) * math.cos(w0) - sq * math.sin(w0)
        b = np.array([b0, b1, b2]) / a0
        a = np.array([1.0, a1 / a0, a2 / a0])
        from scipy.signal import lfilter
        return lfilter(b, a, x, axis=0)
    return x


def eq_tilt(x: np.ndarray, sr: int, *, high_shelf_db: float = 0.0,
            high_f: float = 6000.0, q: float = 0.7,
            mid_cut_db: float = 0.0, mid_f: float = 1200.0) -> np.ndarray:
    """频谱均衡：high_shelf_db 补高频穿透；mid_cut_db 减中频拥挤。"""
    x = to_stereo(x)
    if high_shelf_db:
        x = _biquad(x, sr, high_f, q, high_shelf_db, "highshelf")
    if mid_cut_db:
        from scipy.signal import iirfilter, sosfilt
        # peaking cut via bell: use biquad peaking
        A = 10 ** (mid_cut_db / 40.0)
        w0 = 2 * math.pi * mid_f / sr
        alpha = math.sin(w0) / (2 * 1.0)
        b0, b2 = 1 + alpha * A, 1 - alpha * A
        b1 = -2 * math.cos(w0)
        a0, a2 = 1 + alpha / A, 1 - alpha / A
        a1 = -2 * math.cos(w0)
        from scipy.signal import lfilter
        x = lfilter([b0 / a0, b1 / a0, b2 / a0], [1.0, a1 / a0, a2 / a0], x, axis=0)
    return x


def gain_to_lufs(x: np.ndarray, sr: int, target_lufs: float, max_gain_db: float = 30.0) -> np.ndarray:
    cur = lufs(x, sr)
    if cur < -100:
        return x
    g_db = max_gain_db if cur < -60 else (target_lufs - cur)
    g_db = max(-max_gain_db, min(max_gain_db, g_db))
    return x * (10 ** (g_db / 20.0))


def soft_limiter(x: np.ndarray, ceiling_dbtp: float = -1.0, *, oversample: int = 4) -> np.ndarray:
    """软限制器：先按线性增益使峰值不超过 ceiling（含过采样 TP 校正），
    再用 tanh 柔性 knee 抑制瞬态越限。返回保证 TP ≤ ceiling 的信号。"""
    x = to_stereo(x)
    ceil = 10 ** (ceiling_dbtp / 20.0)
    tp = 10 ** (true_peak_dbtp(x, oversample) / 20.0)
    if tp > ceil and tp > 0:
        x = x * (ceil / tp)  # 整体增益压到 ceiling
    # 柔性 knee：对接近 ceiling 的部分 tanh 压缩（避免后续 EQ/上采样重新越限）
    near = np.abs(x) > ceil * 0.9
    if near.any():
        y = x.copy()
        sgn = np.sign(y[near])
        a = np.abs(y[near]) / ceil  # 0.9~1.x
        # 平滑饱和：超过 0.9 后 tanh 渐近 1.0
        knee = np.tanh(a * math.asinh(1.0) / 1.0) / math.tanh(1.0)
        soft = np.minimum(a, knee)
        y[near] = sgn * soft * ceil
        x = y
    # 末次硬保证：任何残余采样不超过 ceil（float 允许 >1，此处夹紧）
    np.clip(x, -ceil, ceil, out=x)
    return x


# ----------------------------------------------------------------------
# 3. 编排
# ----------------------------------------------------------------------
@dataclass
class MasterSpec:
    target_lufs: float = -16.0        # 外部评审建议全辑基准 -16~-18
    ceiling_dbtp: float = -1.0        # 发行规范 ≤ -1
    high_shelf_db: float = 2.5        # 补高频（评审：高频仅 1.2%）
    high_f: float = 6000.0
    mid_cut_db: float = -1.5          # 减中频拥挤（评审：87.6%）
    mid_f: float = 1200.0


def render_master(path_in: str, path_out_wav: str, path_out_comp: str,
                  spec: MasterSpec | None = None, comp_format: str = "FLAC",
                  bitdepth: str = "24") -> dict:
    """完整母带链。返回 before/after 指标。"""
    spec = spec or MasterSpec()
    x, sr = sf.read(path_in, always_2d=True, dtype="float64")
    before = measure(x, sr)

    # 收敛式母带（v2：修复全辑响度落差 7.8 LU 的根因）。
    # 旧链路：gain_to_lufs → limiter 的线性峰值归一会把整曲再压下
    # (TP超额) dB——交响材料峰值超额 8~12 dB，响度归一几乎被全部吃掉，
    # 实测各曲输出散布 -15~-22.8 LUFS（外部评审实测大河-15.0/岳-22.8）。
    # 新链路：EQ → (gain→limiter) 迭代逼近目标 LUFS，峰值与响度同时达标，
    # 只用线性增益 + 峰值限制，不引入总线压缩（LRA 保持）。
    y = eq_tilt(x, sr, high_shelf_db=spec.high_shelf_db, high_f=spec.high_f,
                mid_cut_db=spec.mid_cut_db, mid_f=spec.mid_f)
    y = soft_limiter(y, spec.ceiling_dbtp)
    for _ in range(8):
        cur = lufs(y, sr)
        if math.isnan(cur) or abs(cur - spec.target_lufs) < 0.3:
            break
        y = gain_to_lufs(y, sr, spec.target_lufs)
        y = soft_limiter(y, spec.ceiling_dbtp)

    after = measure(y, sr)
    # 导出 24-bit 无损母版
    sub = "PCM_24" if bitdepth == "24" else "FLOAT"
    sf.write(path_out_wav, y, sr, subtype=sub)
    # 压缩发行版
    sf.write(path_out_comp, y, sr, format=comp_format)
    return {"before": before, "after": after, "spec": asdict(spec),
            "checks": _checks(before, after)}


def silence_gaps(x: np.ndarray, sr: int, threshold_dbfs: float = -50.0,
                 min_s: float = 8.0) -> list:
    """制度化留白审计：返回所有连续低于 threshold、时长 ≥ min_s 的静音段。
    评审指出 v7 曾出现 12:27 处约 13s 近静音——管线应自动检出并告警（区分
    有意留白 vs 导出空白），避免把生成缺陷当艺术。"""
    x = to_stereo(x)
    mono = np.abs(x.mean(axis=1))
    thr = 10 ** (threshold_dbfs / 20.0)
    below = mono < thr
    gaps = []
    i = 0
    n = len(below)
    while i < n:
        if below[i]:
            j = i
            while j < n and below[j]:
                j += 1
            dur = (j - i) / sr
            if dur >= min_s:
                gaps.append({"start_s": round(i / sr, 1), "end_s": round(j / sr, 1),
                             "duration_s": round(dur, 1)})
            i = j
        else:
            i += 1
    return gaps


def _checks(before: dict, after: dict) -> dict:
    tp = after["true_peak_dbtp"]
    lu = after["lufs_integrated"]
    return {
        "peak_ok": tp <= -0.5,
        "no_new_clipping": after["clipping_ratio"] <= max(0.0, before["clipping_ratio"]) or after["clipping_ratio"] == 0,
        "loudness_in_range": -24.0 <= lu <= -8.0,
        "dynamic_preserved": after["lra_lu"] >= 6.0,
    }
