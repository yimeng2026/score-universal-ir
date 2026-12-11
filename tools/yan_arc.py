# -*- coding: utf-8 -*-
"""《衍》恰空能量弧包络（river_arc/jieqi_arc 同款）。
pp→fff 生长 + Var7 骤减回归 pp（轮转戏剧）在母带层落地。
运行：python tools/yan_arc.py && python tools/master.py ..."""
import sys, io
import numpy as np
import soundfile as sf

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

REPO = r"D:\score-universal-ir"
SRC = REPO + r"\artifacts\yan\master\score.wav"
DST = REPO + r"\artifacts\yan\master\score-arc.wav"

TOTAL_BARS = 820
SEC_STARTS = [  # (段, start_bar, gain_db)
    ("Theme", 0, -6.0), ("Var1", 80, -5.0), ("Var2", 160, -3.5),
    ("Var3", 240, -3.0), ("Var4", 320, -1.5), ("Var5", 400, 0.0),
    ("Var6", 480, 1.0), ("Var7", 560, -7.0), ("Var8", 640, 0.0),
    ("Finale", 720, -0.5),
]
RAMP_S = 3.0


def smoothstep(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def main():
    x, sr = sf.read(SRC, dtype="float32")
    n = len(x)
    dur = n / sr
    env = np.zeros(n)
    for i, (name, bar, db) in enumerate(SEC_STARTS):
        a = bar / TOTAL_BARS * dur
        b = (SEC_STARTS[i + 1][1] / TOTAL_BARS * dur) if i + 1 < len(SEC_STARTS) else dur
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
    for name, bar, db in SEC_STARTS:
        a = int(bar / TOTAL_BARS * n)
        s = mono[a:min(n, a + sr * 30)]
        print(f"  {name:6s} {db:+.1f} dB  RMS {20*np.log10(np.sqrt(np.mean(s**2))+1e-12):.1f}")
    print("written:", DST)


if __name__ == "__main__":
    main()
