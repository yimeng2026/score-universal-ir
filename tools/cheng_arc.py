# -*- coding: utf-8 -*-
"""《承》五节力度包络（预母带自动化，river_arc/jieqi_arc 同款）。
mf→f→mp→p→ff 的生长弧在母带层落地（MuseScore 忽略 dyn）。
运行：python tools/cheng_arc.py && python tools/master.py ..."""
import sys, io
import numpy as np
import soundfile as sf

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

REPO = r"D:\score-universal-ir"
SRC = REPO + r"\artifacts\cheng\master\score.wav"
DST = REPO + r"\artifacts\cheng\master\score-arc.wav"

TOTAL_BARS = 1800
MV_STARTS = [  # (节, start_bar, gain_db)
    ("缘起", 0, -2.0), ("流播", 400, -1.0), ("凝晶", 800, -4.0),
    ("归简", 1140, -5.0), ("对话", 1500, 0.0),
]
RAMP_S = 4.0


def smoothstep(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def main():
    x, sr = sf.read(SRC, dtype="float32")
    n = len(x)
    dur = n / sr
    env = np.zeros(n)
    for i, (name, bar, db) in enumerate(MV_STARTS):
        a = bar / TOTAL_BARS * dur
        b = (MV_STARTS[i + 1][1] / TOTAL_BARS * dur) if i + 1 < len(MV_STARTS) else dur
        lo, hi = max(0, int((a - RAMP_S) * sr)), min(n, int((b + RAMP_S) * sr))
        t = np.arange(lo, hi)
        up = smoothstep((t / sr - (a - RAMP_S)) / (2 * RAMP_S))
        dn = smoothstep(((b + RAMP_S) - t / sr) / (2 * RAMP_S))
        env[lo:hi] = np.maximum(env[lo:hi], 10 ** (db / 20) * np.minimum(up, dn))
    lifted = (x * env[:, None]).astype(np.float32)
    peak = float(np.abs(lifted).max())
    if peak > 0.999:
        lifted *= 0.999 / peak
    sf.write(DST, lifted, sr, subtype="FLOAT")
    mono = lifted.mean(axis=1)
    for name, bar, db in MV_STARTS:
        a = int(bar / TOTAL_BARS * n)
        s = mono[a:min(n, a + sr * 40)]
        print(f"  {name}  {db:+.1f} dB  RMS {20*np.log10(np.sqrt(np.mean(s**2))+1e-12):.1f}")
    print("written:", DST)


if __name__ == "__main__":
    main()
