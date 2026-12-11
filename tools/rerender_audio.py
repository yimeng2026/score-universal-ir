# -*- coding: utf-8 -*-
"""全作品音频重渲驱动：musicxml → mscz → 音色修复 → 回读归一 → wav → (arc) → master。
用法：python tools/_rerender_all.py <work> [<work> ...]
"""
import sys, io, os, subprocess
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

REPO = r"D:\score-universal-ir"
MS = r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe"
PY = r"D:\AiRevitRefactored\.venv311\Scripts\python.exe"

ARC = {"jieqi": "jieqi_arc", "river": "river_arc", "cheng": "cheng_arc",
       "zhongming": None, "yan": "yan_arc"}   # zhongming 用 echo_lift 单独处理

def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    out = (r.stdout or "") + (r.stderr or "")
    tail = [ln for ln in out.splitlines()
            if any(k in ln for k in ("AFTER", "AUDIT", "written:", "fixed:", "fallback"))]
    for ln in tail[-4:]:
        print("   ", ln.strip()[:110])
    return r.returncode

def work(key):
    d = os.path.join(REPO, "artifacts", key, "master")
    os.makedirs(d, exist_ok=True)
    xml = os.path.join(d, "..", "score.musicxml")
    # 渲染前修补 instrument-name（xml_name 覆盖：MS4 按显示名匹配）
    import re
    sys.path.insert(0, REPO)
    from scoreir import instruments as I
    xtext = open(xml, encoding="utf-8").read()
    n_fix = 0
    def sub_name(m):
        nonlocal n_fix
        inst = I.BY_KEY.get(m.group(1))
        if inst is not None and inst.xml_name:
            n_fix += 1
            return f"<instrument-name>{inst.xml_name}</instrument-name>"
        return m.group(0)
    xtext = re.sub(r"<instrument-name>([^<]+)</instrument-name>", sub_name, xtext)
    xml_p = os.path.join(d, "score-patched.musicxml")
    open(xml_p, "w", encoding="utf-8").write(xtext)
    print(f"[{key}] xml_name 修补 {n_fix} 处")
    xml = xml_p
    mscz = os.path.join(d, "score.mscz")
    fixed = os.path.join(d, "score-fixed.mscz")
    wav = os.path.join(d, "score.wav")
    print(f"[{key}] mscz…")
    run([MS, "-o", mscz, xml], timeout=1800)
    run([PY, os.path.join(REPO, "tools", "mscz_fix_ids.py"), mscz, fixed])
    print(f"[{key}] 回读归一…")
    run([MS, "-o", os.path.join(d, "score-norm.mscz"), fixed], timeout=1800)
    print(f"[{key}] wav…")
    run([MS, "-o", wav, os.path.join(d, "score-norm.mscz")], timeout=3600)
    print(f"[{key}] arc…")
    if key in ARC and ARC[key]:
        run([PY, os.path.join(REPO, "tools", ARC[key] + ".py")], timeout=1800)
    if key == "zhongming":
        run([PY, os.path.join(REPO, "tools", "echo_lift.py"), "--window", "465:695"],
            timeout=1800)
        src = os.path.join(d, "score-echo-lift.wav")
    elif key in ARC:
        src = os.path.join(d, "score-arc.wav")
    else:
        src = wav
    print(f"[{key}] master…")
    run([PY, os.path.join(REPO, "tools", "master.py"), src, d,
         "--lufs", "-16", "--ceiling", "-1"])
    # 顺带导出 MIDI
    run([MS, "-o", os.path.join(d, "score.midi"), xml], timeout=1800)

if __name__ == "__main__":
    for k in sys.argv[1:]:
        work(k)
