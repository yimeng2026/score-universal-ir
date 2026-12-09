#!/usr/bin/env python
"""把 PDMX 全量 mxl.tar.gz 里选中的谱导入成本项目的字面谱文本。

为什么不直接复用 `build.py`
----------------------------
`build.py` 从**外层 zip** 按名随机读（`zipfile` 支持 seek）。tar.gz 只能顺序
读，按名随机读要反复解压。所以这里改成单趟顺序流式：读一遍 tar，只解选中
的那些，其余跳过 —— 与 `scan_pdmx.py` 同一思路。

导入逻辑本身（`oi.convert_orchestra` + 往返自检 + manifest 字段）**逐字照搬**
`build.py`：两处各写一套导入，迟早会在「拒收口径」上漂。唯一的事实源是
`scoreir.omr.orchestra_import`。

用法：
    python tools/corpus/build_pdmx.py <mxl.tar.gz> <selected.json> <out_dir>

产物与 `build.py` 完全同构：
    <out_dir>/<slug>/<slug>__s<段号>.txt
    <out_dir>/manifest.jsonl
    <out_dir>/rejected.jsonl
"""

from __future__ import annotations

import io
import json
import sys
import tarfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scoreir import engine                      # noqa: E402
from scoreir.omr import orchestra_import as oi  # noqa: E402

# 与 build.py 同一张表 —— 许可与归属只登记一次（corpus/sources.json 是权威）
COLLECTION_LICENSE = {
    "pdmx": "Public Domain / CC0（逐份见 PDMX.csv 的 license 列）",
    "openscore-lieder": "CC0-1.0",
    "openscore-quartets": "CC0-1.0",
}
ATTRIBUTION = {
    "pdmx": ("Long, P., Novack, Z., McAuley, J., Berg-Kirkpatrick, T. (2025). "
             "PDMX: A Large-Scale Public Domain MusicXML Dataset for Symbolic "
             "Music Processing. Zenodo. https://doi.org/10.5281/zenodo.15571083"),
    "openscore-lieder": "OpenScore Lieder Corpus, OpenScore / MuseScore volunteers, CC0 1.0",
    "openscore-quartets": "OpenScore String Quartets Corpus, OpenScore / MuseScore volunteers, CC0 1.0",
}


def slug_of(path: str, title: str, composer: str) -> str:
    """与 `build.slug_of` 逐字相同，保证同一份谱在两批产物里 slug 一致。"""
    import hashlib
    import re
    h = hashlib.sha1(path.encode("utf-8")).hexdigest()[:8]
    name = re.sub(r"[^A-Za-z0-9]+", "-", f"{composer}-{title}").strip("-").lower()
    name = re.sub(r"-{2,}", "-", name)[:48].strip("-")
    return f"{name or 'untitled'}-{h}"


def _inner_xml(raw: bytes) -> str | None:
    """mxl（zip）→ 里面的 MusicXML 文本；不是 zip 就当裸 XML。"""
    if raw[:2] != b"PK":
        return raw.decode("utf-8", "replace")
    try:
        inner = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        return None
    names = [n for n in inner.namelist()
             if n.lower().endswith((".xml", ".musicxml"))
             and not n.startswith("META-INF")]
    if not names:
        return None
    return inner.read(names[0]).decode("utf-8", "replace")


def main(argv: list[str]) -> int:
    if len(argv) < 4:
        print(__doc__)
        return 2
    tar_path, sel_path, out_dir = Path(argv[1]), Path(argv[2]), Path(argv[3])
    out_dir.mkdir(parents=True, exist_ok=True)

    sel = json.loads(sel_path.read_text(encoding="utf-8"))
    want = {r["path"]: r for r in sel}
    R = engine.RuleRegistry(Path("rules"))

    manifest = (out_dir / "manifest.jsonl").open("w", encoding="utf-8")
    n_scores = n_segments = n_bytes = 0
    rejected: list[dict] = []
    seen: set[str] = set()
    t0 = time.time()
    n_scanned = 0

    with tarfile.open(tar_path, "r:gz") as tf:
        for member in tf:
            if not member.isfile():
                continue
            n_scanned += 1
            if n_scanned % 20000 == 0:
                print(f"  扫过 {n_scanned:>7} 份  命中 {len(seen)}/{len(want)}  "
                      f"{time.time() - t0:6.1f}s", flush=True)
            rec = want.get(member.name)
            if rec is None:
                continue
            f = tf.extractfile(member)
            if f is None:
                rejected.append({"path": member.name, "reason": "tar 里读不出内容"})
                continue
            blob = _inner_xml(f.read())
            seen.add(member.name)
            if blob is None:
                rejected.append({"path": member.name, "reason": "压缩包里没有 MusicXML"})
                continue

            segs = oi.convert_orchestra(blob)
            if not segs:
                doc = oi.parse_orchestra(blob)
                rejected.append({"path": member.name,
                                 "title": rec.get("title", ""),
                                 "reason": doc.report.rejected or "没有有效段"})
                continue

            slug = slug_of(member.name, rec.get("title", ""), rec.get("composer", ""))
            d = out_dir / slug
            d.mkdir(parents=True, exist_ok=True)
            coll = rec.get("collection") or "pdmx"

            written = []
            for seg in segs:
                # 往返自检：导入的文本必须能被引擎无损吃回去
                rt = engine.roundtrip(seg.text, "orchestra", R)
                if not rt["ok"]:
                    rejected.append({"path": member.name,
                                     "title": rec.get("title", ""),
                                     "reason": f"第 {seg.index} 段往返失败"})
                    continue
                fp = d / f"{slug}__s{seg.index}.txt"
                fp.write_text(seg.text, encoding="utf-8")
                n_bytes += len(seg.text.encode("utf-8"))
                written.append({
                    "file": str(fp.relative_to(out_dir)).replace("\\", "/"),
                    "segment": seg.index,
                    "bars": [seg.start, seg.end],
                    "time": seg.time,
                    "fifths": seg.fifths,
                    "minor": seg.minor,
                    "report": seg.report.as_dict() if seg.report else {},
                })
                n_segments += 1

            if not written:
                continue
            n_scores += 1
            manifest.write(json.dumps({
                "slug": slug,
                "source": member.name,
                "collection": coll,
                "license": COLLECTION_LICENSE.get(coll, ""),
                "attribution": ATTRIBUTION.get(coll, ""),
                "rights": rec.get("rights", ""),
                "title": rec.get("title", ""),
                "composer": rec.get("composer", ""),
                "segments": written,
            }, ensure_ascii=False) + "\n")

    manifest.close()
    (out_dir / "rejected.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rejected),
        encoding="utf-8")

    missing = sorted(set(want) - seen)
    print(f"导入 {n_scores} 份谱 / {n_segments} 段 / {n_bytes / 1e6:.1f} MB")
    print(f"拒收 {len(rejected)} 份 → {out_dir / 'rejected.jsonl'}")
    if missing:
        print(f"** tar 里找不到 {len(missing)} 份选中谱 **（不静默丢）：")
        for m in missing[:20]:
            print("   ", m)
    print(f"用时 {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
