# -*- coding: utf-8 -*-
"""《息》气口包络：每 8 小节乐句的句尾气口处电平下沉、歌唱段抬起。

立意即呼吸——母带层用 smoothstep 把"吸气—呼气—停顿"做成真实的电平弧线，
既服务无缝旋律的美学，又把 LRA 拉过门限。运行：python tools/xi_arc.py
"""
import sys, io
import numpy as np
import soundfile as sf

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

REPO = r"D:\score-universal-ir"
SRC = REPO + r"\artifacts\xi\master\score.wav"
DST = REPO + r"\artifacts\xi\master\score-arc.wav"

TOTAL_BARS = 600
PHRASE = 8                 # 7 歌唱 + 1 气口
# 每小节目标增益（dB）：歌唱段渐起到 +1.5，气口段沉到 -4.5
SING_DB = 1.5
BREATH_DB = -4.5
SR_FADE = 0.35             # 气口进出淡入淡出（秒）


def main():
    x, sr = sf.read(SRC, dtype="float32")
    n = len(x)
    dur = n / sr
    # 每小节秒数（从时长反推，避免依赖 tempo 解析）
    bar_s = dur / TOTAL_BARS
    env = np.ones(n)
    t = np.arange(n) / sr
    bar_idx = np.minimum((t / bar_s).astype(int), TOTAL_BARS - 1)
    pos_in_phrase = bar_idx % PHRASE
    is_breath = pos_in_phrase == PHRASE - 1
    # 歌唱段：句内线性渐起（0→SING_DB）；气口段：BREATH_DB
    frac = (pos_in_phrase % PHRASE) / float(PHRASE - 1)
    sing_g = SING_DB * frac
    target_db = np.where(is_breath, BREATH_DB, sing_g)
    # 平滑（一阶低通，模拟自然呼吸）
    alpha = 0.0008
    sm = np.copy(target_db)
    for i in range(1, len(sm)):
        sm[i] = alpha * target_db[i] + (1 - alpha) * sm[i - 1]
    env = 10 ** (sm / 20.0)
    lifted = (x * env[:, None]).astype(np.float32)
    peak = float(np.abs(lifted).max())
    if peak > 0.999:
        lifted *= 0.999 / peak
    sf.write(DST, lifted, sr, subtype="FLOAT")
    mono = lifted.mean(axis=1)
    print(f"bar≈{bar_s:.2f}s  breath@每{PHRASE}句尾 {BREATH_DB}dB  sing→{SING_DB}dB")
    print("written:", DST)


if __name__ == "__main__":
    main()
