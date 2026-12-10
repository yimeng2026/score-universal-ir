# -*- coding: utf-8 -*-
"""最小 MIDI 读取：分段平均 note-on velocity（验证 MusicXML dynamics 是否传导）。"""
import sys, io, struct

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

path = sys.argv[1] if len(sys.argv) > 1 else r"D:\score-universal-ir\artifacts\river\master\score.midi"
data = open(path, "rb").read()

# 粗解：跳过头块，遍历所有 track 的 MIDI 事件，收集 (绝对tick, note_on velocity)
pos = 0
def read_varlen(d, p):
    v = 0
    while True:
        b = d[p]; p += 1
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            return v, p

assert data[:4] == b"MThd"
hlen = struct.unpack(">I", data[4:8])[0]
pos = 8 + hlen
nticks_per_qn = 480
vel_events = []  # (abs_tick, vel)
while pos < len(data):
    if data[pos:pos+4] == b"MTrk":
        tlen = struct.unpack(">I", data[pos+4:pos+8])[0]
        end = pos + 8 + tlen
        p = pos + 8
        tick = 0
        while p < end:
            dt, p = read_varlen(data, p)
            tick += dt
            status = data[p]
            if status & 0x80:
                p += 1
            hi = status & 0xF0
            if hi == 0x90:
                note, vel = data[p], data[p+1]
                p += 2
                if vel > 0:
                    vel_events.append((tick, vel))
            elif hi in (0x80, 0xA0, 0xB0, 0xE0):
                p += 2
            elif hi in (0xC0, 0xD0):
                p += 1
            elif status == 0xFF:
                p += 1
                mlen, p = read_varlen(data, p)
                p += mlen
            elif status in (0xF0, 0xF7):
                mlen, p = read_varlen(data, p)
                p += mlen
            else:
                p += 1
        pos = end
    else:
        break

if not vel_events:
    print("no note-ons found")
    sys.exit(0)
total = max(t for t, _ in vel_events)
seg = total // 5
print("note-ons:", len(vel_events), "total ticks:", total)
for i in range(5):
    lo, hi = i * seg, (i + 1) * seg
    vs = [v for t, v in vel_events if lo <= t < hi]
    if vs:
        print(f"  segment {i+1}/5 ({i*20}-{(i+1)*20}%): mean velocity {sum(vs)/len(vs):.1f} n={len(vs)}")
