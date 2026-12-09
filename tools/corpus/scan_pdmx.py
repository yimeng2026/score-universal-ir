#!/usr/bin/env python
"""扫描 PDMX 全量 mxl.tar.gz，产出与 Klangwelt 扫描同构的 JSONL。

为什么需要它
------------
Klangwelt 只收了 PDMX 里 `subset:deduplicated` 的 74,896 份；PDMX 全量是
254,077 行。两者**不重叠的部分**正是我们要补的语料 —— 而补语料的第一步
仍然是「只看结构」，不做音乐学判断（那是 `select.py` 的活）。

结构摘要的字段与 `scan.py` **完全一致**，这样 `select.py` 不用改一行就能吃
两份扫描结果。字段不一致的代价是「筛选规则要写两遍」，而两遍规则一定会漂。

为什么不复用 scan.py 直接读 tar
-------------------------------
`scan.py` 用 `zipfile` 随机读（外层 zip 支持按名读）。tar.gz 只能顺序读，
`tarfile` 的随机访问要靠 `extractfile` + 偏移，25 万份会退化成反复解压。
这里改成**单进程顺序流式**读一遍：一次解压，扫完即弃。

用法：
    python tools/corpus/scan_pdmx.py <mxl.tar.gz> <out.jsonl> [--min-parts 8]
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tarfile
import time
import zipfile
from pathlib import Path

# —— 与 klangwelt/scan.py 逐字相同的正则 ——
# 复制而不是 import：那份脚本在仓库外的语料目录里，而这份在仓库内。
# 两份要保持一致，靠的是 `tests/test_corpus_scan_parity.py` 拿同一份样本
# 比对两份扫描器的输出，而不是靠「我记得它们一样」。
_RE_SCORE_PART = re.compile(rb"<score-part\b")
_RE_PART_ID = re.compile(rb'<score-part\s+id="([^"]+)"')
_RE_PART_NAME = re.compile(rb"<part-name[^>]*>(.*?)</part-name>", re.S)
_RE_PART_ABBR = re.compile(rb"<part-abbreviation[^>]*>(.*?)</part-abbreviation>", re.S)
_RE_INSTRUMENT = re.compile(rb"<instrument-name[^>]*>(.*?)</instrument-name>", re.S)
_RE_MEASURE = re.compile(rb"<measure\b")
_RE_NOTE = re.compile(rb"<note\b")
_RE_PITCH = re.compile(rb"<pitch\b")
_RE_VOICE = re.compile(rb"<voice>(.*?)</voice>", re.S)
_RE_STAFF = re.compile(rb"<staff>(.*?)</staff>", re.S)
_RE_CLEF = re.compile(rb'<clef[^>]*>\s*<sign>(.*?)</sign>', re.S)
_RE_CLEF_LINE = re.compile(rb"<line>(.*?)</line>", re.S)
_RE_TRANSPOSE = re.compile(rb"<transpose\b(.*?)</transpose>", re.S)
_RE_CHROMATIC = re.compile(rb"<chromatic>(-?\d+)</chromatic>")
_RE_DIATONIC = re.compile(rb"<diatonic>(-?\d+)</diatonic>")
_RE_OCTAVE_CHANGE = re.compile(rb"<octave-change>(-?\d+)</octave-change>")
_RE_TITLE = re.compile(rb"<work-title[^>]*>(.*?)</work-title>", re.S)
_RE_MOVEMENT = re.compile(rb"<movement-title[^>]*>(.*?)</movement-title>", re.S)
_RE_CREATOR = re.compile(rb'<creator[^>]*type="composer"[^>]*>(.*?)</creator>', re.S)
_RE_CREATOR2 = re.compile(rb"<creator[^>]*>(.*?)</creator>", re.S)
_RE_RIGHTS = re.compile(rb"<rights[^>]*>(.*?)</rights>", re.S)
_RE_TAG = re.compile(rb"<[^>]+>")


def _txt(m) -> str:
    if not m:
        return ""
    return _RE_TAG.sub(b"", m.group(1)).decode("utf-8", "replace").strip()


def _txts(pattern, blob, limit=64):
    return [_txt(m) for m in pattern.finditer(blob)][:limit]


def scan_one(name: str, raw: bytes) -> dict:
    """一份谱的结构摘要。字段与 klangwelt/scan.py 的 scan_one 完全一致。"""
    try:
        inner = zipfile.ZipFile(io.BytesIO(raw))
    except Exception as exc:
        return {"path": name, "error": f"inner-zip: {type(exc).__name__}"}
    names = inner.namelist()
    root = None
    if "META-INF/container.xml" in names:
        c = inner.read("META-INF/container.xml")
        m = re.search(rb'full-path="([^"]+)"', c)
        if m:
            root = m.group(1).decode("utf-8", "replace")
    if root is None or root not in names:
        cand = [n for n in names if n.lower().endswith((".xml", ".musicxml"))
                and not n.startswith("META-INF")]
        if not cand:
            return {"path": name, "error": "no-rootfile"}
        root = cand[0]
    try:
        blob = inner.read(root)
    except Exception as exc:
        return {"path": name, "error": f"read: {type(exc).__name__}"}

    clefs = []
    for m in _RE_CLEF.finditer(blob):
        sign = _txt(m)
        line = ""
        seg = blob[m.start():m.start() + 200]
        lm = _RE_CLEF_LINE.search(seg)
        if lm:
            line = _txt(lm)
        clefs.append(f"{sign}{line}")
    transposes = []
    for m in _RE_TRANSPOSE.finditer(blob):
        seg = m.group(1)
        ch = _RE_CHROMATIC.search(seg)
        di = _RE_DIATONIC.search(seg)
        oc = _RE_OCTAVE_CHANGE.search(seg)
        transposes.append({
            "chromatic": int(ch.group(1)) if ch else 0,
            "diatonic": int(di.group(1)) if di else 0,
            "octave": int(oc.group(1)) if oc else 0,
        })

    return {
        "path": name,
        "collection": "pdmx",
        "title": _txt(_RE_TITLE.search(blob)) or _txt(_RE_MOVEMENT.search(blob)),
        "composer": _txt(_RE_CREATOR.search(blob)) or _txt(_RE_CREATOR2.search(blob)),
        "rights": _txt(_RE_RIGHTS.search(blob)),
        "bytes": len(raw),
        "xml_bytes": len(blob),
        "score_parts": len(_RE_SCORE_PART.findall(blob)),
        "part_ids": [m.group(1).decode("utf-8", "replace")
                     for m in _RE_PART_ID.finditer(blob)][:64],
        "part_names": _txts(_RE_PART_NAME, blob, 64),
        "part_abbrs": _txts(_RE_PART_ABBR, blob, 64),
        "instruments": _txts(_RE_INSTRUMENT, blob, 64),
        "measures": len(_RE_MEASURE.findall(blob)),
        "notes": len(_RE_NOTE.findall(blob)),
        "pitched_notes": len(_RE_PITCH.findall(blob)),
        "voices": sorted(set(_txts(_RE_VOICE, blob, 400))),
        "staves": sorted(set(_txts(_RE_STAFF, blob, 400))),
        "clefs": sorted(set(clefs)),
        "transposes": transposes[:16],
        "has_percussion_clef": b"<sign>percussion</sign>" in blob,
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tar")
    ap.add_argument("out")
    ap.add_argument("--min-parts", type=int, default=8,
                    help="低于这个 part 数的谱连结构摘要都不必留（select.py 本来就跳过）")
    args = ap.parse_args(argv[1:])

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    n_seen = n_kept = n_err = 0

    with tarfile.open(args.tar, "r:gz") as tf, out.open("w", encoding="utf-8") as fh:
        for member in tf:
            if not member.isfile() or not member.name.lower().endswith(".mxl"):
                continue
            n_seen += 1
            f = tf.extractfile(member)
            if f is None:
                continue
            try:
                raw = f.read()
            except Exception as exc:
                fh.write(json.dumps({"path": member.name,
                                     "error": f"read: {type(exc).__name__}"},
                                    ensure_ascii=False) + "\n")
                n_err += 1
                continue
            rec = scan_one(member.name, raw)
            # 低于阈值的谱不留摘要：select.py 第一行就会跳过它们，
            # 留着只是让 25 万行 JSONL 变成 25 万行里 90% 没人读。
            if rec.get("score_parts", 0) >= args.min_parts or "error" in rec:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n_kept += 1
            if "error" in rec:
                n_err += 1
            if n_seen % 20000 == 0:
                el = time.time() - t0
                print(f"  {n_seen:7d} 份  {el:7.1f}s  {n_seen / max(el, 1e-6):6.0f} 份/秒"
                      f"  留 {n_kept}", flush=True)

    el = time.time() - t0
    print(f"扫描 {n_seen} 份，留 {n_kept} 份（parts>={args.min_parts}），"
          f"坏包 {n_err}，用时 {el:.1f}s → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
