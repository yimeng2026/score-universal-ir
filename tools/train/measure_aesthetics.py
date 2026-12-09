"""在真实语料上实测美学指标的基线分布。

阈值不写死在代码里 —— 这个脚本产出 corpus-baseline.json，供生成器对照。
判据若有变化，重跑本脚本即可重新标定，不必改代码。

用法：
  python tools/train/measure_aesthetics.py \\
      D:/score-corpus-raw/imported D:/score-corpus-raw/imported-pdmx \\
      D:/score-corpus-raw/imported-pd \\
      --out D:/score-corpus-raw/aesthetics-baseline.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scoreir import audit_orch, aesthetics as A  # noqa: E402


def quantile(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    return sorted(xs)[min(len(xs) - 1, int(len(xs) * q))]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("corpora", nargs="+", help="*/*.txt 所在的导入目录")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sample", type=int, default=300)
    ap.add_argument("--min-bars", type=int, default=32)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv[1:])

    files: list[str] = []
    for d in a.corpora:
        files += sorted(str(p) for p in Path(d).glob("*/*.txt"))
    rng = random.Random(a.seed)
    if a.sample and len(files) > a.sample:
        files = rng.sample(files, a.sample)

    docs = []
    bad = 0
    for f in files:
        try:
            docs.append(audit_orch.parse(Path(f).read_text(encoding="utf-8")))
        except Exception:
            bad += 1
    docs = [d for d in docs if d.bars >= a.min_bars]
    print(f"解析 {len(docs)} 份（>{a.min_bars} 小节），失败 {bad} 份", flush=True)
    if not docs:
        return 2

    model = A.fit_ngram(docs)
    S: dict[str, list[float]] = {k: [] for k in (
        "surprisal", "peakPosition", "dynamicRange", "breathSlope",
        "cv1", "cv8", "cv32", "crowdingMean", "crowdingP90")}
    for doc in docs:
        r = A.analyze(doc, model)
        sc = r["breath"]["scales"]
        S["surprisal"].append(r["surprisal"]["mean"])
        S["peakPosition"].append(r["tension"]["peakPosition"])
        S["dynamicRange"].append(r["tension"]["dynamicRange"])
        S["breathSlope"].append(r["breath"]["slope"])
        S["cv1"].append(sc.get("1", {}).get("cv", 0.0))
        S["cv8"].append(sc.get("8", {}).get("cv", 0.0))
        S["cv32"].append(sc.get("32", {}).get("cv", 0.0))
        S["crowdingMean"].append(r["crowding"]["mean"])
        S["crowdingP90"].append(r["crowding"]["p90"])

    baseline = {
        "n": len(docs),
        "minBars": a.min_bars,
        "seed": a.seed,
        "sources": a.corpora,
        "metrics": {k: {"p10": quantile(v, 0.1),
                        "median": statistics.median(v),
                        "p90": quantile(v, 0.9)}
                    for k, v in S.items()},
        "ngram": {
            "total": model.total,
            "counts": [[prev if prev is not None else -1, cur, n]
                       for (prev, cur), n in model.counts.items()],
        },
    }
    Path(a.out).write_text(
        json.dumps(baseline, ensure_ascii=False), encoding="utf-8")
    for k, v in baseline["metrics"].items():
        print(f"  {k:14s} p10={v['p10']:8.3f}  med={v['median']:8.3f}"
              f"  p90={v['p90']:8.3f}")
    print(f"→ {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
