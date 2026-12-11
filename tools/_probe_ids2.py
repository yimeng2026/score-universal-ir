# -*- coding: utf-8 -*-
import zipfile, re, io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
z = zipfile.ZipFile(sys.argv[1] if len(sys.argv) > 1
                    else r"D:\score-universal-ir\artifacts\probe\probe-rt.mscz")
name = [n for n in z.namelist() if n.endswith(".mscx")][0]
x = z.read(name).decode("utf-8", errors="ignore")
pairs = re.findall(r'<Instrument id="([^"]+)">\s*<longName>([^<]*)</longName>', x)
bad = [(ln, iid) for iid, ln in pairs if iid == "grand-piano"]
print("instruments:", len(pairs), "| grand-piano fallback:", len(bad))
for ln, iid in bad:
    print("  FALLBACK:", ln)
