#!/usr/bin/env python
"""从扫描结果里挑出**真正的管弦乐总谱**。

为什么不用 facets 里的 `ensemble` 字段：那是 Klangwelt 用启发式分析算出来的，
而我们要的是「这份谱真的由弦乐 + 木管/铜管组成」。启发式可以当交叉校验，
不能当筛选依据 —— 拿推断当审判，这个项目已经栽过好几次。

筛选规则写在 `classify()` 里，每条都对应一个可复核的事实；被拒的谱连同原因
一起写进 `rejected.jsonl`，**不静默丢弃**。

用法：
    python tools/corpus/select.py <scan.jsonl> <out_dir>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scoreir import instruments as I  # noqa: E402

# 我们刻谱图元认得的谱号（engrave.KEY_POS / instruments.CLEF_BOTTOM_STEP）
SUPPORTED_CLEFS = {"G2", "F4", "C3", "C4", "percussion2", "percussion", "G2-8vb"}

# 有歧义的名字里，能靠上下文安全定下来的
_VOICE_LETTER = {"s": "soprano", "a": "alto", "t": "tenor", "b": "bass-voice"}


def _resolve_ambiguous(m: I.NameMatch, keys: set[str]) -> str:
    """歧义名 → 乐器 key；定不下来返回空串（导入器会丢掉这个 part）。"""
    a = m.ambiguous
    if a == "voice-letter":
        return _VOICE_LETTER.get(m.normalized.strip()[:1], "")
    if a in ("bass", "basso"):
        choral = bool(keys & {"soprano", "alto", "tenor"})
        if choral and "contrabass" not in keys:
            return "bass-voice"
        return "contrabass" if "contrabass" not in keys else ""
    if a == "baritone":
        return "bass-voice" if (keys & {"soprano", "alto", "tenor"}) else ""
    return ""                       # voice / chorus / strings / tutti / continuo / section


def classify(rec: dict) -> dict:
    names = rec.get("part_names") or []
    matches = [I.match_name(n) for n in names]
    keys = {m.key for m in matches if m.key}
    families = {I.BY_KEY[k].family for k in keys if k in I.BY_KEY}
    non_orch = [m.non_orchestral for m in matches if m.non_orchestral]
    unresolved = [m.raw for m in matches
                  if not m.key and not m.non_orchestral and not m.ambiguous]
    dropped = [m.raw for m in matches if m.ambiguous and not _resolve_ambiguous(m, keys)]

    n_parts = max(1, len(names))
    bars = rec.get("measures", 0) // max(1, rec.get("score_parts", 1))
    clefs = set(rec.get("clefs") or [])
    bad_clefs = sorted(clefs - SUPPORTED_CLEFS)

    reasons: list[str] = []
    if non_orch:
        reasons.append(f"含非管弦乐乐器 {sorted(set(non_orch))}")
    if "strings" not in families:
        reasons.append("没有弦乐")
    winds = families & {"woodwind", "brass"}
    if len(winds) < 2:
        reasons.append(f"木管与铜管不齐（只有 {sorted(winds) or '无'}）")
    if rec.get("score_parts", 0) < 8:
        reasons.append(f"part 数 {rec.get('score_parts')} < 8")
    if bars < 16:
        reasons.append(f"只有 {bars} 小节")
    if bad_clefs:
        reasons.append(f"含不支持的谱号 {bad_clefs}")
    if len(unresolved) + len(dropped) > n_parts * 0.25:
        reasons.append(f"{len(unresolved) + len(dropped)}/{n_parts} 个 part 认不出或定不下来")

    verdict = "orchestra" if not reasons else "reject"
    scale = "symphony" if (verdict == "orchestra" and bars >= 128
                           and rec.get("score_parts", 0) >= 12) else "short"
    return {
        "path": rec["path"],
        "collection": rec.get("collection", ""),
        "title": rec.get("title", ""),
        "composer": rec.get("composer", ""),
        "rights": rec.get("rights", ""),
        "parts": rec.get("score_parts", 0),
        "bars": bars,
        "notes": rec.get("notes", 0),
        "pitched_notes": rec.get("pitched_notes", 0),
        "families": sorted(families),
        "keys": sorted(keys),
        "has_transpose": bool(rec.get("transposes")),
        "unresolved": unresolved[:20],
        "dropped": dropped[:20],
        "bad_clefs": bad_clefs,
        "verdict": verdict,
        "scale": scale,
        "reasons": reasons,
    }


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    scan = Path(argv[1])
    out_dir = Path(argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    total = 0
    keep: list[dict] = []
    rej: list[dict] = []
    for line in scan.open(encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        if rec.get("score_parts", 0) < 8:
            continue                     # 连候选都不算，不必记原因
        total += 1
        c = classify(rec)
        (keep if c["verdict"] == "orchestra" else rej).append(c)

    keep.sort(key=lambda c: (-c["bars"], c["path"]))
    (out_dir / "selected.json").write_text(
        json.dumps(keep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    with (out_dir / "rejected.jsonl").open("w", encoding="utf-8") as fh:
        for c in rej:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")

    sym = [c for c in keep if c["scale"] == "symphony"]
    print(f"候选（parts>=8）{total} 份")
    print(f"  通过 {len(keep)} 份，其中交响规模（≥128 小节且 ≥12 part）{len(sym)} 份")
    print(f"  拒绝 {len(rej)} 份")
    from collections import Counter
    why = Counter()
    for c in rej:
        for r in c["reasons"]:
            why[r.split("（")[0].split(" ")[0]] += 1
    print("  拒绝原因：")
    for k, v in why.most_common(10):
        print(f"    {v:5d}  {k}")
    if keep:
        print(f"  通过谱的小节数：中位 {sorted(c['bars'] for c in keep)[len(keep) // 2]}"
              f"，最大 {max(c['bars'] for c in keep)}")
        print(f"  音符数合计 {sum(c['notes'] for c in keep):,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
