# -*- coding: utf-8 -*-
"""生长性度量（growth index）—— 判据候选 #6（PARADIGM §五承诺）。

问题
----
"自然生长"目前的证据是叙事性的（范式文档的对照表）。要让它可判定：
**同一套语法（五声集合）在不同段落产生不同表型的多样性**，应该是
一个数——单范式的作品低，多范式的作品高。

定义
----
按乐章（顶层蓝图段）切分，每节提取六个表型特征：
  1. 拍号（离散：不同=1 同=0）
  2. 调式音集（五声 pc 集合的 Jaccard 距离）
  3. 平均音区（36–96 归一化的绝对差）
  4. 发声声部数占比（绝对差）
  5. 力度中位（ppp..fff 映射 0–1 的绝对差）
  6. 织体事件/声部/小节（log 压缩后绝对差）
生长指数 = 所有小节对特征距离的均值（各特征等权，落在 [0,1]）。

可证伪锚点（测试钉住）：
  * 同构乐章重复的作品 → 指数 ≈ 0；
  * 五节五范式的作品 → 指数显著高于同构作品；
  * 《战无不胜》（单范式 1600 小节）应低于《承》（五范式 1800 小节）。
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass

from .audit_orch import OScoreDoc, parse

_PENTA = (0, 2, 4, 7, 9)
_MODE_ROOT = {"gong": 0, "shang": 2, "jue": 4, "zhi": 7, "yu": 9}
_DYN_ORDER = ("ppp", "pp", "p", "mp", "mf", "f", "ff", "fff")
_PC_NAME = {0: "C", 1: "C#", 2: "D", 3: "Eb", 4: "E", 5: "F",
            6: "F#", 7: "G", 8: "Ab", 9: "A", 10: "Bb", 11: "B"}


@dataclass
class MovementFeatures:
    label: str
    bars: int
    meter: str
    pcs: frozenset          # 调式 pc 集合（movement-keys 或内容推断）
    register: float         # 0-1
    parts_ratio: float      # 发声声部 / 总声部
    dyn: float              # 0-1
    work: float             # 事件/声部/小节（log 压缩 0-1）


def _movement_ranges(doc: OScoreDoc) -> list[tuple[str, int, int, str, str, str]]:
    """`# movements:` 头 → [(label, start, end, tonic, mode, meter)]。

    头格式（render_score 写出）：`1|缘起|D gong|4/4|♩=72|0;2|...|1500`。
    缺头时回退 `# form:`（调式/拍号用全局头，度量退化为表型子集）。
    """
    raw = (doc.headers.get("movements") or "").strip()
    out: list[tuple[str, int, int, str, str, str]] = []
    if raw:
        entries = []
        for item in raw.split(";"):
            f = item.split("|")
            if len(f) >= 6:
                entries.append((int(f[5]), f[1], f[2], f[3]))
        entries.sort()
        for i, (start, label, key, meter) in enumerate(entries):
            end = (entries[i + 1][0] - 1) if i + 1 < len(entries) else doc.bars - 1
            km = re.match(r"^(\S+)\s+(gong|shang|jue|zhi|yu)$", key.strip(),
                          re.IGNORECASE)
            tonic, mode = (km.group(1), km.group(2).lower()) if km else ("C", "gong")
            out.append((label, start, end, tonic, mode, meter))
        return out
    # 回退：# form + 全局 key/time
    raw = (doc.headers.get("form") or "").strip()
    cur = 0
    tonic_mode = (doc.headers.get("key") or "C gong").strip()
    meter = (doc.headers.get("time") or "4/4").strip()
    km = re.match(r"^(\S+)\s+(gong|shang|jue|zhi|yu)$", tonic_mode, re.IGNORECASE)
    tonic, mode = (km.group(1), km.group(2).lower()) if km else ("C", "gong")
    for name, count in re.findall(
            r"([A-Za-z\u4e00-\u9fff][A-Za-z0-9.\u4e00-\u9fff']*)\s*\(\s*(\d+)\s*\)",
            raw):
        out.append((name, cur, cur + int(count) - 1, tonic, mode, meter))
        cur += int(count)
    return out


def _pcs_of(tonic: str, mode: str) -> frozenset:
    m = re.match(r"^([A-Ga-g])([#b]?)", tonic.strip())
    if not m:
        return frozenset()
    base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m.group(1).upper()]
    root = (base + {"#": 1, "b": -1}.get(m.group(2), 0)) % 12
    gong = (root - _MODE_ROOT.get(mode, 0)) % 12
    return frozenset((gong + s) % 12 for s in _PENTA)


def _movement_features(doc: OScoreDoc, label: str, a: int, b: int,
                       tonic: str, mode: str, meter: str) -> MovementFeatures:
    midis: list[int] = []
    parts: set[str] = set()
    dyns: list[float] = []
    events = 0
    for p in doc.parts:
        for e in p.events:
            if e.is_rest or not (a <= e.measure <= b):
                continue
            parts.add(p.id)
            ms = e.midis()
            events += len(ms)
            midis.extend(ms)
            d = (getattr(e, "dyn", "") or "").lower()
            if d in _DYN_ORDER:
                dyns.append(_DYN_ORDER.index(d) / (len(_DYN_ORDER) - 1))
    bars = max(1, b - a + 1)
    register = min(1.0, max(0.0,
                   (sum(midis) / len(midis) - 36) / 60)) if midis else 0.5
    per_part = events / max(1, len(parts))
    return MovementFeatures(
        label=label, bars=bars, meter=meter,
        pcs=_pcs_of(tonic, mode),
        register=register,
        parts_ratio=len(parts) / max(1, len(doc.parts)),
        dyn=sum(dyns) / len(dyns) if dyns else 0.5,
        work=min(1.0, math.log1p(per_part) / math.log1p(8)),
    )


def movement_keys(doc: OScoreDoc) -> dict[int, tuple[str, str, str]]:
    """movement-keys 头 → {序号: (tonic, mode, meter)}；缺 = {}。"""
    raw = (doc.headers.get("movement-keys") or "")
    keys = {}
    meter = (doc.headers.get("time") or "4/4").strip()
    for item in re.split(r"[,;]", raw):
        m = re.match(r"\s*([^=:]+)[=:]\s*(.+?)\s*$", item)
        if not m:
            continue
        tonic_mode = m.group(2)
        mm = re.match(r"^([A-G][#b]?)\s+(gong|shang|jue|zhi|yu)\b", tonic_mode,
                      re.IGNORECASE)
        if mm:
            keys[len(keys)] = (mm.group(1), mm.group(2).lower(), meter)
    return keys


def growth_index(doc: OScoreDoc) -> dict:
    """生长指数 + 分节特征表。指数 ∈ [0,1]，越高 = 表型越多样。"""
    ranges = _movement_ranges(doc)
    feats: list[MovementFeatures] = []
    for label, a, b, tonic, mode, meter in ranges:
        feats.append(_movement_features(doc, label, a, b, tonic, mode, meter))
    if len(feats) < 2:
        return {"growth_index": 0.0, "movements": len(feats),
                "features": [vars(f) | {"pcs": sorted(f.pcs)} for f in feats],
                "note": "少于两个乐章，无生长可言"}
    total = 0.0
    pairs = 0
    for i in range(len(feats)):
        for j in range(i + 1, len(feats)):
            a_, b_ = feats[i], feats[j]
            d = 0.0
            d += 1.0 if a_.meter != b_.meter else 0.0
            union = a_.pcs | b_.pcs
            d += (1 - len(a_.pcs & b_.pcs) / len(union)) if union else 0.0
            d += abs(a_.register - b_.register)
            d += abs(a_.parts_ratio - b_.parts_ratio)
            d += abs(a_.dyn - b_.dyn)
            d += abs(a_.work - b_.work)
            total += d / 6.0
            pairs += 1
    return {"growth_index": round(total / pairs, 4), "movements": len(feats),
            "features": [{**vars(f), "pcs": sorted(f.pcs)} for f in feats]}


def measure(path: str) -> dict:
    """文件级入口：读谱 → 指数。"""
    text = open(path, encoding="utf-8").read()
    doc = parse(text)
    return growth_index(doc)


def main(argv=None) -> int:
    import argparse, json, sys, io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scores", nargs="+")
    A = ap.parse_args(argv)
    for s in A.scores:
        r = measure(s)
        print(f"{s}: growth={r['growth_index']:.4f} over {r['movements']} movements")
    return 0


if __name__ == "__main__":
    main()
