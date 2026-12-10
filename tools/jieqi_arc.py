# -*- coding: utf-8 -*-
"""《节气八阕》阕级力度包络（预母带自动化，river_arc 同款）。

MuseScore 忽略逐音 <dynamics>（velocity_probe 实测 velocity 恒 80），
阕级力度面（mp/f/mf/ff/p/mp/pp/mf）必须在母带层落地：
  立春 mp -4 dB / 惊蛰 f -1 / 芒种 mf -2.5 / 大暑 ff 0
  白露 p -5 / 霜降 mp -4 / 大雪 pp -6 / 冬至 mf -2.5
运行：python tools/jieqi_arc.py && python tools/master.py ...
"""
import sys, io
import numpy as np
import soundfile as sf

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

REPO = r"D:\score-universal-ir"
SRC = REPO + r"\artifacts\jieqi\master\score.wav"
DST = REPO + r"\artifacts\jieqi\master\score-arc.wav"

TOTAL_BARS = 1440
MV_STARTS = [  # (阕, start_bar, gain_db)
    ("立春", 0, -4.0), ("惊蛰", 180, -1.0), ("芒种", 360, -2.5),
    ("大暑", 540, 0.0), ("白露", 720, -5.0), ("霜降", 900, -4.0),
    ("大雪", 1080, -6.0), ("冬至", 1260, -2.5),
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
        s = mono[a:min(n, a + int(30 / dur * n) or sr * 30)]
        print(f"  {name}  {db:+.1f} dB  RMS {20*np.log10(np.sqrt(np.mean(s**2))+1e-12):.1f}")
    print("written:", DST)


if __name__ == "__main__":
    main()
