# -*- coding: utf-8 -*-
"""Echo 段动态提升（编钟·华夏 v2）——文献轮反思的动态修正。

方案（用户听测 + 音频剖面共同确认）：
  * Echo 主体 +2.5 dB，渐进式自动化进出（默认 8s ramp），避免突兀掉音；
  * Echo 窗内的静尾子块（块 RMS 低于窗中位 6dB 以上）额外 +1.25 dB，
    块间线性插值——回声尾音提层次，长尾衰减不拉平；
  * 不做整段压缩、不动总母线——只改预母带 WAV 的时域包络，
    之后重跑 master 链重新验证峰值/LUFS/LRA 门禁。

Echo 窗口定位：逐秒 RMS 剖面找"低于全曲中位 ≥5dB 且连续 ≥40s"的主低谷
（实测 7:30–11:30，均值 -21.8 dB vs 全曲中位 -13.1 dB），与听测一致。
运行：python tools/echo_lift.py [--window 465:695] [--body 2.5] [--tail 1.25]
"""
import argparse
import sys, io
import numpy as np
import soundfile as sf

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

REPO = r"D:\score-universal-ir"
SRC = REPO + r"\artifacts\zhongming\master\score.wav"
DST = REPO + r"\artifacts\zhongming\master\score-echo-lift.wav"


def find_trough(mono, sr, win=1):
    n = len(mono) // (sr * win)
    rms = np.sqrt(np.mean(mono[:n * sr * win].reshape(n, sr * win) ** 2, axis=1))
    rdb = 20 * np.log10(rms + 1e-12)
    med = float(np.median(rdb))
    low = rdb < med - 5.0
    k = np.ones(15) / 15
    sm = np.convolve(low.astype(float), k, mode="same") > 0.4
    segs, i = [], 0
    while i < n:
        if sm[i]:
            j = i
            while j < n and sm[j]:
                j += 1
            if j - i >= 40:
                segs.append((i, j, float(np.mean(rdb[i:j]))))
            i = j
        else:
            i += 1
    return max(segs, key=lambda s: s[1] - s[0]) if segs else None, rdb, med


def build_env(total, sr, w0, w1, body_db, tail_db, ramp_s=8.0, blk_s=5.0):
    """时域增益包络（线性增益系数，逐样本）。"""
    mono = None  # 由调用方传入的剖面函数负责 tail 判定
    env = np.ones(total, dtype=np.float64)
    a, b = w0 * sr, w1 * sr
    ra, rb = int(ramp_s * sr), int(ramp_s * sr)
    body = 10 ** (body_db / 20)
    # 渐进进出（smoothstep，避免线性斜坡的"折角"听感）
    lo, hi = max(0, a - ra), min(total, b + rb)
    t = np.arange(lo, hi)
    up = np.clip((t - (a - ra)) / ra, 0, 1) ** 2 * (3 - 2 * np.clip((t - (a - ra)) / ra, 0, 1))
    down = np.clip((b + rb - t) / rb, 0, 1) ** 2 * (3 - 2 * np.clip((b + rb - t) / rb, 0, 1))
    env[lo:hi] *= body * np.minimum(up, down)
    return env


def tail_boost(mono, sr, w0, w1, tail_db, blk_s=5.0):
    """窗内静尾子块额外增益（块 RMS 判定 + 块间线性插值）。"""
    n = len(mono)
    blk = int(blk_s * sr)
    idx = np.arange(w0 * sr, min(w1 * sr, n), blk)
    prof = np.empty(len(idx))
    for k, s in enumerate(idx):
        e = min(s + blk, n)
        seg = mono[s:e]
        prof[k] = 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-12)
    med = float(np.median(prof))
    gain = np.where(prof < med - 6.0, 10 ** (tail_db / 20), 1.0)
    # 块间线性插值到逐样本，避免台阶
    centers = idx + blk // 2
    xs = np.concatenate(([w0 * sr], centers, [min(w1 * sr, n) - 1]))
    ys = np.concatenate(([1.0], gain, [gain[-1]]))
    t = np.arange(w0 * sr, min(w1 * sr, n))
    return np.interp(t, xs, ys)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--window", default="", help="手动窗口 秒:秒（默认自动低谷）")
    ap.add_argument("--body", type=float, default=2.5)
    ap.add_argument("--tail", type=float, default=1.25)
    ap.add_argument("--ramp", type=float, default=8.0)
    A = ap.parse_args(argv)

    x, sr = sf.read(SRC, dtype="float32")
    mono = x.mean(axis=1)
    dur = len(mono) / sr
    print(f"duration: {dur:.1f}s ({dur/60:.2f} min)")

    if A.window:
        w0, w1 = (float(v) for v in A.window.split(":"))
    else:
        trough, rdb, med = find_trough(mono, sr)
        w0, w1, m = trough
        print(f"auto trough: {w0/60:.0f}:{w0%60:02d}-{w1/60:.0f}:{w1%60:02d} "
              f"({w1-w0}s, mean {m:.1f} dB vs median {med:.1f})")
    print(f"lift window {w0:.0f}-{w1:.0f}s  body +{A.body}dB  tail +{A.tail}dB  ramp {A.ramp}s")

    env = build_env(len(mono), sr, int(w0), int(w1), A.body, A.tail, A.ramp)
    st = int(w0 * sr)
    en = min(int(w1 * sr), len(mono))
    env[st:en] *= tail_boost(mono, sr, int(w0), int(w1), A.tail)

    lifted = (x * env[:, None]).astype(np.float32)
    # 抬升后不越 0dBFS（预母带保险；最终峰值由 master 链限幅收口）
    peak = float(np.abs(lifted).max())
    if peak > 0.999:
        lifted *= 0.999 / peak
        print(f"pre-normalized: peak {peak:.3f} -> 0.999")
    sf.write(DST, lifted, sr, subtype="FLOAT")
    print("written:", DST)


if __name__ == "__main__":
    main()
