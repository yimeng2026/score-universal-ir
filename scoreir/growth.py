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
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction

from . import instruments as I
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
    pcs: frozenset          # 声明调式（movement-keys）
    real_pcs: frozenset     # v2：实际演奏的 pc 集合（内容，不是声明）
    register: float         # 0-1
    parts_ratio: float      # 发声声部 / 总声部
    dyn: float              # 0-1
    work: float             # 事件/声部/小节（log 压缩 0-1）
    fam_vec: tuple          # v2：家族参与向量（voice/keyboard/perc 除外）
    disso: float            # v2：近距不协和率（0-1）
    rhythm: tuple           # v2：时值剖面（log 计数，归一化）


_FAMS = ("woodwind", "brass", "strings")
_DUR_BINS = (Fraction(4), Fraction(2), Fraction(1),
             Fraction(1, 2), Fraction(1, 4), Fraction(1, 8))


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
    from fractions import Fraction
    midis: list[int] = []
    parts: set[str] = set()
    dyns: list[float] = []
    events = 0
    fam_count: Counter = Counter()
    real_pcs: Counter = Counter()
    dis_pairs = 0
    dur_hist = [0] * len(_DUR_BINS)
    for p in doc.parts:
        fam = (I.resolve(p.id).family if I.resolve(p.id) is not None else "")
        for e in p.events:
            if e.is_rest or not (a <= e.measure <= b):
                continue
            parts.add(p.id)
            ms = e.midis()
            events += len(ms)
            midis.extend(ms)
            for m in ms:
                real_pcs[m % 12] += 1
            if fam in _FAMS:
                fam_count[fam] += 1
            d = (getattr(e, "dyn", "") or "").lower()
            if d in _DYN_ORDER:
                dyns.append(_DYN_ORDER.index(d) / (len(_DYN_ORDER) - 1))
            dur = e.dur or Fraction(0)
            for k, bin_ in enumerate(_DUR_BINS):
                if dur >= bin_:
                    dur_hist[k] += 1
                    break
    # 近距不协和：十二半音内音对（1/6/11/13 半音），与 aesthetics 同口径
    uniq = sorted(set(midis))
    for i, x in enumerate(uniq):
        for y in uniq[i + 1:]:
            d = y - x
            if d > 12:
                break
            if d in (1, 6, 11, 13):
                dis_pairs += 1
    bars = max(1, b - a + 1)
    register = min(1.0, max(0.0,
                   (sum(midis) / len(midis) - 36) / 60)) if midis else 0.5
    per_part = events / max(1, len(parts))
    # 家族参与向量：各家族事件占比（v1 时代这个维度是盲的——编钟簇块
    # 与流水两节在 v1 里几乎同分，因为声明的调式/拍号相同）
    tot_fam = sum(fam_count.values()) or 1
    fam_vec = tuple(fam_count[f] / tot_fam for f in _FAMS)
    rp_tot = sum(dur_hist) or 1
    # 按小节数归一（不能用节内 max 自归一化——那会把不同节的长短音
    # 剖面抹成同一形状，节奏差异全部丢失；v2.1 实测教训）
    scale_log = math.log1p(bars)
    rhythm = tuple(math.log1p(c) / scale_log for c in dur_hist)
    return MovementFeatures(
        label=label, bars=bars, meter=meter,
        pcs=_pcs_of(tonic, mode),
        real_pcs=frozenset(pc for pc, c in real_pcs.items() if c > 0),
        register=register,
        parts_ratio=len(parts) / max(1, len(doc.parts)),
        dyn=sum(dyns) / len(dyns) if dyns else 0.5,
        work=min(1.0, math.log1p(per_part) / math.log1p(8)),
        fam_vec=fam_vec,
        disso=min(1.0, dis_pairs / 8),
        rhythm=rhythm,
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


def _feat_out(f: MovementFeatures) -> dict:
    return {**vars(f), "pcs": sorted(f.pcs), "real_pcs": sorted(f.real_pcs),
            "fam_vec": list(f.fam_vec), "rhythm": list(f.rhythm)}


# v3：多元指数——不同的取，不同的舍（单一总分是伪多元）。
# 每个指数声明自己**取**哪些特征、**舍**哪些维度，观察面互不替代：
#   phenotype 表型：你在总谱表面"看到/听到"的多样性（声明调式/拍号/音区/力度/节奏）
#   content   内容：实际演奏出来的音高与时值内容（不看编制、不看组织）
#   organization 组织：力如何被组织（编制铺开/音色参与/织体密度——不看音高）
INDICES: dict[str, tuple[str, ...]] = {
    "phenotype": ("meter", "pcs", "register", "dyn", "rhythm"),
    "content": ("real_pcs", "rhythm", "disso", "register"),
    "organization": ("parts_ratio", "fam_vec", "work", "disso"),
}


def _feat_dist(name: str, a: MovementFeatures, b: MovementFeatures) -> float:
    if name == "meter":
        return 1.0 if a.meter != b.meter else 0.0
    if name == "pcs":
        union = a.pcs | b.pcs
        return (1 - len(a.pcs & b.pcs) / len(union)) if union else 0.0
    if name == "real_pcs":
        union = a.real_pcs | b.real_pcs
        return (1 - len(a.real_pcs & b.real_pcs) / len(union)) if union else 0.0
    if name == "register":
        return abs(a.register - b.register)
    if name == "parts_ratio":
        return abs(a.parts_ratio - b.parts_ratio)
    if name == "dyn":
        return abs(a.dyn - b.dyn)
    if name == "work":
        return abs(a.work - b.work)
    if name == "fam_vec":
        va, vb = a.fam_vec, b.fam_vec
        dot = sum(x * y for x, y in zip(va, vb))
        na = math.sqrt(sum(x * x for x in va)) or 1.0
        nb = math.sqrt(sum(y * y for y in vb)) or 1.0
        return 1 - dot / (na * nb)
    if name == "disso":
        return abs(a.disso - b.disso)
    if name == "rhythm":
        return sum(abs(x - y) for x, y in zip(a.rhythm, b.rhythm)) \
            / max(1, len(_DUR_BINS))
    raise KeyError(f"未知特征：{name}")


def growth_index(doc: OScoreDoc) -> dict:
    """多元生长指数：每个观察面一个数，不做合成总分。

    返回 {"indices": {名: 指数}, "pairs": {名: {节对: 距离}}, "features": [...]}。
    指数 ∈ [0,1]，越高 = 该观察面上的节间表型差越大。
    """
    ranges = _movement_ranges(doc)
    feats: list[MovementFeatures] = []
    for label, a, b, tonic, mode, meter in ranges:
        feats.append(_movement_features(doc, label, a, b, tonic, mode, meter))
    out_feats = [_feat_out(f) for f in feats]
    if len(feats) < 2:
        return {"growth_index": 0.0, "movements": len(feats),
                "indices": {k: 0.0 for k in INDICES},
                "pairs": {k: {} for k in INDICES},
                "features": out_feats,
                "note": "少于两个乐章，无生长可言"}
    totals = {k: 0.0 for k in INDICES}
    pairs = {k: {} for k in INDICES}
    npairs = 0
    for i in range(len(feats)):
        for j in range(i + 1, len(feats)):
            a_, b_ = feats[i], feats[j]
            npairs += 1
            for k, feat_names in INDICES.items():
                d = sum(_feat_dist(n, a_, b_) for n in feat_names) / len(feat_names)
                pairs[k][f"{a_.label}~{b_.label}"] = round(d, 4)
                totals[k] += d
    indices = {k: round(v / npairs, 4) for k, v in totals.items()}
    return {"growth_index": round(sum(indices.values()) / len(indices), 4),
            "movements": len(feats), "indices": indices,
            "pairs": pairs, "features": out_feats}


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
        idx = " ".join(f"{k}={v:.4f}" for k, v in r["indices"].items())
        print(f"{s}: {idx} (avg={r['growth_index']:.4f}, {r['movements']} mvts)")
    return 0


if __name__ == "__main__":
    main()
