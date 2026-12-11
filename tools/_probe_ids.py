# -*- coding: utf-8 -*-
"""探测 MS4 内部乐器 id：直接改 mscx 的 Instrument id，回读看哪些被接受。"""
import zipfile, re, io, sys, subprocess, shutil, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

SRC = r"D:\score-universal-ir\artifacts\probe\probe.mscz"
TMP = r"D:\score-universal-ir\artifacts\probe\probe-patch.mscz"
RT  = r"D:\score-universal-ir\artifacts\probe\probe-rt.mscz"

# 候选内部 id（按 MS3/MS4 instruments.xml 常见命名）
CANDS = [
    ("E♭ Clarinet",       "e-flat-clarinet"),
    ("Suspended Cymbal",  "cymbals"),
    ("Suspended Cymbal",  "crash-cymbals"),
    ("Triangle",          "triangle"),
    ("Tam-tam",           "tam-tam"),
    ("Tubular Bells",     "tubular-bells"),
    ("Suspended Cymbal",  "gong"),
    ("Suspended Cymbal",  "bell-tree"),
]

z = zipfile.ZipFile(SRC)
name = [n for n in z.namelist() if n.endswith(".mscx")][0]
x = z.read(name).decode("utf-8", errors="ignore")

# 把各 grand-piano 段按 longName 顺序替换成候选 id
segs = list(re.finditer(r'<Instrument id="grand-piano">\s*<longName>([^<]*)</longName>', x))
print("grand-piano tracks:", [(m.group(1)) for m in segs])
patched = x
for m, (ln, cand) in zip(segs, CANDS):
    old = m.group(0)
    new = old.replace('id="grand-piano"', f'id="{cand}"', 1)
    patched = patched.replace(old, new, 1)

with zipfile.ZipFile(TMP, "w", zipfile.ZIP_DEFLATED) as zo:
    for n in z.namelist():
        data = patched.encode("utf-8") if n == name else z.read(n)
        zo.writestr(n, data)

# 回读：MS4 打开再保存，非法 id 会被重置
subprocess.run([r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe",
                "-o", RT, TMP], timeout=600, capture_output=True)
z2 = zipfile.ZipFile(RT)
name2 = [n for n in z2.namelist() if n.endswith(".mscx")][0]
x2 = z2.read(name2).decode("utf-8", errors="ignore")
for ln, cand in CANDS:
    m = re.search(r'<Instrument id="([^"]+)">\s*<longName>' + re.escape(ln), x2)
    print(f"{ln:20s} cand={cand:16s} kept={m.group(1) if m else '?'}")
