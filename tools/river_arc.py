# -*- coding: utf-8 -*-
"""《大河》genesis 力度弧自动化 —— 渲染层缺口的母带级补偿。

根因（tools/_tmp_vel.py 实测）：MuseScore4 的 MusicXML 导入忽略逐音
<dynamics>，全曲 velocity 恒 80 —— 谱面的 pp→fff 力度弧到不了音频。
此前 v7 的"动态"其实是织体驱动的（深谷=静音），不是力度驱动。

解法：按段落进度条做预母带时域包络（smoothstep 渐变，不压不限）：
  Source/Rill/Tributary/Stream  -6 dB（涓滴远景）
  Rapids                        -2 dB
  Gorge                         -1 dB（蓄力）
  Estuary                        0 dB（爆发基准）
  Delta                         -1.5 dB（余韵）
之后重跑 master 链重新验证峰值/LUFS/LRA。
运行：python tools/river_arc.py
"""
import sys, io
import numpy as np
import soundfile as sf

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

REPO = r"D:\score-universal-ir"
SRC = REPO + r"\artifacts\river\master\score.wav"
DST = REPO + r"\artifacts\river\master\score-arc.wav"

TOTAL_BARS = 620
SECTION_STARTS = [  # (section, start_bar, gain_db)
    ("Source", 0, -6.0), ("Rill", 50, -6.0), ("Tributary", 140, -6.0),
    ("Stream", 220, -6.0), ("Rapids", 300, -2.0), ("Gorge", 390, -1.0),
    ("Estuary", 460, 0.0), ("Delta", 560, -1.5),
]
RAMP_S = 4.0


def smoothstep(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def main():
    x, sr = sf.read(SRC, dtype="float32")
    n = len(x)
    dur = n / sr
    print(f"duration {dur:.1f}s")

    # 逐段增益的包络：段边界处 smoothstep 过渡
    env = np.zeros(n)
    for i, (name, bar, db) in enumerate(SECTION_STARTS):
        a = bar / TOTAL_BARS * dur
        b = (SECTION_STARTS[i + 1][1] / TOTAL_BARS * dur) if i + 1 < len(SECTION_STARTS) else dur
        lo, hi = max(0, int((a - RAMP_S) * sr)), min(n, int((b + RAMP_S) * sr))
        t = np.arange(lo, hi)
        up = smoothstep((t / sr - (a - RAMP_S)) / (2 * RAMP_S))
        dn = smoothstep(((b + RAMP_S) - t / sr) / (2 * RAMP_S))
        env[lo:hi] = np.maximum(env[lo:hi], 10 ** (db / 20) * np.minimum(up, dn))
    lifted = (x * env[:, None]).astype(np.float32)
    peak = float(np.abs(lifted).max())
    if peak > 0.999:
        lifted *= 0.999 / peak
        print(f"pre-normalized: {peak:.3f} -> 0.999")
    sf.write(DST, lifted, sr, subtype="FLOAT")
    # 验证分段 RMS
    mono = lifted.mean(axis=1)
    for name, bar, db in SECTION_STARTS:
        a = int(bar / TOTAL_BARS * n)
        b = int(min(1, (bar + 40) / TOTAL_BARS) * n)
        s = mono[a:b]
        print(f"  {name:9s} gain {db:+.1f} dB  RMS {20*np.log10(np.sqrt(np.mean(s**2))+1e-12):.1f} dB")
    print("written:", DST)


if __name__ == "__main__":
    main()
