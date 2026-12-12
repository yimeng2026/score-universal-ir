# -*- coding: utf-8 -*-
"""《微》自研加法合成：谱面事件 → 精确微音程音频（绕开 MS4 量化）。

音色预设按家族：弦乐=8 谐波锯齿状衰减，木管=正弦+2/3 次谐波，
铜管=10 谐波，键盘=近正弦。每事件独立包络（attack/release）。
输出 float32 立体声 → master.py 归一。
用法：python tools/wei_synth.py   （读 artifacts/wei/score.txt）
"""
import sys, io, os, re, math
from fractions import Fraction

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = r"D:\score-universal-ir"
sys.path.insert(0, REPO)

from scoreir import instruments as I
import numpy as np
import soundfile as sf

SR = 44100
BPM = 66.0
QSEC = 60.0 / BPM                    # 四分音符秒数
TXT = REPO + r"\artifacts\wei\score.txt"
OUT = REPO + r"\artifacts\wei\master\wei-synth.wav"

FAMILY_TIMBRE = {
    "strings": dict(harm=8, decay=1.5, attack=0.12),
    "woodwind": dict(harm=3, decay=2.0, attack=0.03),
    "brass": dict(harm=10, decay=2.2, attack=0.06),
    "keyboard": dict(harm=2, decay=3.0, attack=0.01),
}
GAIN = {"strings": 0.16, "woodwind": 0.14, "brass": 0.12, "keyboard": 0.10}


def hz_of(name: str):
    a = I.name_to_alter(name)
    if a is None:
        return None
    letter, alter, octave = a
    midi_f = 12 * (octave + 1) + I.LETTER_SEMITONE[letter] + alter
    return 440.0 * 2 ** ((midi_f - 69) / 12.0)


def synth_event(buf, start_s, dur_s, freq, timbre, amp):
    n = int(dur_s * SR)
    if n < 64 or freq <= 0 or freq > 12000:
        return
    s0 = int(round(start_s * SR))
    if s0 >= len(buf):
        return
    n = min(n, len(buf) - s0)
    if n < 64:
        return
    t = np.arange(n) / SR
    w = np.zeros(n)
    for k in range(1, timbre["harm"] + 1):
        if freq * k > SR / 2:
            break
        w += (1.0 / k ** timbre["decay"]) * np.sin(2 * np.pi * freq * k * t)
    # 包络：attack → sustain → release
    at = min(int(timbre["attack"] * SR), n // 3)
    rl = min(int(0.08 * SR), n // 3)
    env = np.ones(n)
    if at:
        env[:at] = np.linspace(0, 1, at)
    if rl:
        env[n - rl:] *= np.linspace(1, 0, rl)
    seg = w * env * amp
    e = s0 + n
    buf[s0:e] += seg


def main():
    lines = open(TXT, encoding="utf-8").read().splitlines()
    # 第一遍：收集事件 + 真实最大小节（| 行按分谱重复，不能直接数）
    events = []
    max_bar = 0
    cur = None
    bar = -1
    pos = 0.0
    pidx = 0
    for ln in lines:
        if ln.startswith("# part:"):
            cur = ln.split(":")[1].strip()
            bar = -1
            pos = 0.0
            pidx += 1
            continue
        if ln.strip() == "|":
            bar += 1
            max_bar = max(max_bar, bar)
            pos = 0.0
            continue
        if cur is None or not ln.strip() or ln.startswith("#"):
            continue
        if ln.strip().startswith("R"):
            m = re.search(r"d=([\d/\.]+)", ln)
            if m:
                try:
                    pos += float(Fraction(m.group(1)))
                except Exception:
                    pos += 1
            continue
        inst = I.resolve(cur)
        fam = inst.family if inst else "strings"
        timbre = FAMILY_TIMBRE.get(fam, FAMILY_TIMBRE["strings"])
        amp = GAIN.get(fam, 0.12)
        toks = ln.strip().split()
        pitches = toks[0].split("+")
        dm = re.search(r"d=([\d/\.]+)", ln)
        dur_q = 1.0
        if dm:
            try:
                dur_q = float(Fraction(dm.group(1)))
            except Exception:
                pass
        dyn = 0.7
        dm2 = re.search(r"dyn=(\w+)", ln)
        if dm2:
            ladder = ("ppp", "pp", "p", "mp", "mf", "f", "ff", "fff")
            if dm2.group(1) in ladder:
                dyn = 0.35 + 0.65 * ladder.index(dm2.group(1)) / 7
        events.append((pidx, fam, timbre, amp, bar, pos, dur_q, pitches, dyn))
        pos += dur_q
    print("events:", len(events), "max_bar:", max_bar)

    dur_total = (max_bar + 8) * 4 * QSEC
    buf = np.zeros(int(dur_total * SR), dtype=np.float64)
    print(f"audio ≈ {dur_total/60:.1f} min")

    pan_n = pidx or 1
    ev_count = 0
    last_end = 0.0
    for (pidx, fam, timbre, amp, bar, pos, dur_q, pitches, dyn) in events:
        timbre = FAMILY_TIMBRE.get(fam, FAMILY_TIMBRE["strings"])
        amp = GAIN.get(fam, 0.12)
        pan = (pidx % 12) / 11 * 2 - 1
        gl, gr = (1 - pan) / 2, (1 + pan) / 2
        start_s = (bar * 4 + pos) * QSEC
        dur_s = dur_q * QSEC
        last_end = max(last_end, start_s + dur_s)
        for pt in pitches:
            f = hz_of(pt)
            if f:
                synth_event(buf, start_s, dur_s, f, timbre, amp * dyn)
                ev_count += 1
    print("events synthesized:", ev_count)
    # 裁掉缓冲尾部空白（保留 3s 余韵）——母带长静音门禁不误报
    trim = int(min(len(buf), last_end * SR + 3 * SR))
    buf = buf[:trim]
    stereo = np.stack([buf * 0.9, buf * 0.9], axis=1)
    peak = float(np.abs(stereo).max())
    if peak > 0.5:
        stereo *= 0.5 / peak
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    sf.write(OUT, stereo.astype(np.float32), SR, subtype="FLOAT")
    print("written:", OUT, round(len(stereo) / SR / 60, 1), "min")


if __name__ == "__main__":
    main()
