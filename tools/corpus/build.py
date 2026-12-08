#!/usr/bin/env python
"""把选中的管弦乐总谱从 Klangwelt 压缩包导入成本项目的字面谱文本。

原始语料与导入产物都放在**仓库之外**（默认 `D:/score-corpus-raw/imported/`）：
76k 份谱进 git 会让仓库不可审阅，而 `tools/ship.py` 本来就有单文件体积门禁。
仓库里只留许可登记（`corpus/sources.json`）与少量样本。

用法：
    python tools/corpus/build.py <klangwelt-scores.zip> <selected.json> <out_dir>

产物：
    <out_dir>/<slug>/<slug>__s<段号>.txt     每段一份谱
    <out_dir>/manifest.jsonl                 一行一份谱：来源、许可、账
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scoreir import engine                      # noqa: E402
from scoreir.omr import orchestra_import as oi  # noqa: E402

# Klangwelt 的许可链（README + manifest.json 核实过）：
#   包本身 CC BY 4.0；谱面本身 PD / CC0。
#   PDMX 只取 license ∈ {publicdomain, cc-zero}、license_conflict 非真、已去重的子集。
#   OpenScore Lieder / StringQuartets 为 CC0-1.0。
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
    """可读 + 唯一。路径哈希保证唯一，标题保证人能认出来。"""
    h = hashlib.sha1(path.encode("utf-8")).hexdigest()[:8]
    name = re.sub(r"[^A-Za-z0-9]+", "-", f"{composer}-{title}").strip("-").lower()
    name = re.sub(r"-{2,}", "-", name)[:48].strip("-")
    return f"{name or 'untitled'}-{h}"


def main(argv: list[str]) -> int:
    if len(argv) < 4:
        print(__doc__)
        return 2
    zip_path, sel_path, out_dir = Path(argv[1]), Path(argv[2]), Path(argv[3])
    out_dir.mkdir(parents=True, exist_ok=True)

    sel = json.loads(sel_path.read_text(encoding="utf-8"))
    z = zipfile.ZipFile(zip_path)
    R = engine.RuleRegistry(Path("rules"))

    manifest = (out_dir / "manifest.jsonl").open("w", encoding="utf-8")
    n_scores = n_segments = n_bytes = 0
    rejected: list[dict] = []

    for rec in sel:
        raw = z.read(rec["path"])
        inner = zipfile.ZipFile(io.BytesIO(raw))
        names = [n for n in inner.namelist()
                 if n.lower().endswith((".xml", ".musicxml"))
                 and not n.startswith("META-INF")]
        if not names:
            rejected.append({"path": rec["path"], "reason": "压缩包里没有 MusicXML"})
            continue
        blob = inner.read(names[0]).decode("utf-8", "replace")

        segs = oi.convert_orchestra(blob)
        if not segs:
            doc = oi.parse_orchestra(blob)
            rejected.append({"path": rec["path"], "title": rec.get("title", ""),
                             "reason": doc.report.rejected or "没有有效段"})
            continue

        slug = slug_of(rec["path"], rec.get("title", ""), rec.get("composer", ""))
        d = out_dir / slug
        d.mkdir(parents=True, exist_ok=True)
        coll = rec["path"].split("/", 1)[0]

        written = []
        for seg in segs:
            # 往返自检：导入的文本必须能被引擎无损吃回去
            rt = engine.roundtrip(seg.text, "orchestra", R)
            if not rt["ok"]:
                rejected.append({"path": rec["path"], "title": rec.get("title", ""),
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
            "source": rec["path"],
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

    print(f"导入 {n_scores} 份谱 / {n_segments} 段 / {n_bytes / 1e6:.1f} MB")
    print(f"拒收 {len(rejected)} 份 → {out_dir / 'rejected.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
