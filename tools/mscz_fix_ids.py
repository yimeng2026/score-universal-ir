# -*- coding: utf-8 -*-
"""mscz 音色修复：把 MusicXML 导入时回退 grand-piano 的声部直改 MS4 内部 id。

用法：python tools/mscz_fix_ids.py <in.mscz> <out.mscz>
映射表为实证结果（回读验证均被 MS4 接受）：
  eb-clarinet → e-flat-clarinet ; cymbals → crash-cymbals ;
  triangle → triangle ; tam-tam → tam-tam ; tubular-bells → tubular-bells
"""
import sys, io, zipfile, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ID_MAP = {
    "eb-clarinet": "e-flat-clarinet",
    "cymbals": "crash-cymbals",
    "triangle": "triangle",
    "tam-tam": "tam-tam",
    "tubular-bells": "tubular-bells",
}

def fix(src: str, dst: str) -> dict:
    z = zipfile.ZipFile(src)
    name = [n for n in z.namelist() if n.endswith(".mscx")][0]
    x = z.read(name).decode("utf-8", errors="ignore")
    fixed, skipped = [], []
    def repl(m):
        iid, ln = m.group(1), m.group(2)
        new = ID_MAP.get(ln.strip().lower())
        if new and iid == "grand-piano":
            fixed.append((ln, new))
            return m.group(0).replace('id="grand-piano"', f'id="{new}"', 1)
        skipped.append((ln, iid))
        return m.group(0)
    x2 = re.sub(r'<Instrument id="([^"]+)">\s*<longName>([^<]*)</longName>',
                repl, x)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in z.namelist():
            data = x2.encode("utf-8") if n == name else z.read(n)
            zo.writestr(n, data)
    return {"fixed": fixed, "fallback_left": [ln for ln, iid in skipped
                                              if iid == "grand-piano"]}

if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    r = fix(src, dst)
    print("fixed:", r["fixed"])
    print("fallback_left:", r["fallback_left"])
