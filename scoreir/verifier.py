"""块级独立判定器（Verifier）：共识引擎的地基。

为什么要有这个模块
------------------
`loop.py` 的作者当年把音乐侧参数**排除在优化之外**，理由是"音乐侧没有判定器，
放进来就是让搜索去优化代理指标"。这句话是对的 —— 错的只是没有把判定器造出来。
外部研究（多语共识推理）给的方法论正是：**生成式的产出必须由一个非生成的、独立
的验证器来判**，共识度只当不确定性预警、不当真理。本模块就是这个"非生成的独立
验证器"的块级形态。

它只看**一块 + 一个声部**的文本事件，产出一份可比较的特征向量 `BlockFeatures`
和一个标量质量分。它**不认识任何 drafter、不读任何生成参数**，所以 drafter 与
它是解耦的两套逻辑 —— 这正是"独立"的含义：drafter 骗不了它，因为它不共用 drafter
的内部表示，只从最终字面事件反推客观量。

它判的是评审报告里那些**数得出来**的硬指标（单调性/可变性），不是"听起来像不像"：

* 音域利用：用到的不同音高数 / 该乐器可读带（治"块状同度重复"）
* 节奏型数：块内不同的起音网格（治"八分/十六分贯穿整页"）
* 和声种类：不同的纵向音集（治"每两小节一个块状和弦"）
* 不同小节比：主声部里互不相同的小节（治"4/8 小节机械循环"）
* 语汇契合：落在本调五声/七声上的音占比（国风可判定化）
* 半音撞：同拍出现小二度相邻（伴奏一按就撞的实测来源）
* 力度层次：出现了几级力度、换了几次（治"通段一个力度"）

阈值即 v6 的量化目标，写成可判定的数，供共识层投票、进化环优化、审计复用。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import instruments as I

# ---------------------------------------------------------------- 音名解析

_PITCH_RE = re.compile(r"^([A-G])([#b]?)(-?\d)$")
_NOTE_HEAD = re.compile(r"^([A-G][#b]?-?\d)")
_BARSPLIT = "|"

# 五声音级（相对宫音的半音数）：宫商角徵羽。
_PENTA = (0, 2, 4, 7, 9)
# 七声（清乐）：加清角（5）与变宫（11）。
_HEPTA = (0, 2, 4, 5, 7, 9, 11)
_MODE_ROOT = {"gong": 0, "shang": 2, "jue": 4, "zhi": 7, "yu": 9}
_LETTER = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def scale_pcs(key: str, hepta: bool = False) -> set[int]:
    """`"D gong"` / `"A zhi"` → 该调式的音级集合（pitch class）。

    宫音 = 主音 − 调式偏移（与 `work_plan.scale_of` 同一约定：偏移要减不要加）。
    """
    m = re.match(r"^([A-Ga-g])([#b]?)", (key or "C").strip())
    if not m:
        return set(range(12))
    base = _LETTER.get(m.group(1).upper(), 0) + {"#": 1, "b": -1}.get(m.group(2), 0)
    mode = (key or "").strip().split()[-1].lower() if (key or "").strip() else "gong"
    gong = (base - _MODE_ROOT.get(mode, 0)) % 12
    return {(gong + s) % 12 for s in (_HEPTA if hepta else _PENTA)}


def _midi(tok: str) -> int | None:
    m = _PITCH_RE.match(tok)
    if not m:
        return None
    letter, acc, octv = m.group(1), m.group(2), int(m.group(3))
    return (octv + 1) * 12 + _LETTER[letter] + {"#": 1, "b": -1}.get(acc, 0)


# ---------------------------------------------------------------- 事件解析

@dataclass
class Bar:
    """一小节：若干纵向事件（onset），每个事件是一组同时发响的音。"""

    onsets: list[set[int]] = field(default_factory=list)  # 每个 onset 的 midi 集合
    durations: list[str] = field(default_factory=list)
    dyns: list[str] = field(default_factory=list)


def parse_part_events(text: str) -> list[Bar]:
    """把一段（单声部）谱面文本解析成 Bar 序列。

    认得：休止 `R ...`、音高 `C#5 d=1/2 dyn=f`、和弦 `C4+E4+G4 d=...`、
    小节线 `|`。认不出音高的行忽略（装饰、纯文本行等）。
    """
    bars: list[Bar] = []
    cur = Bar()
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s == _BARSPLIT:
            bars.append(cur)
            cur = Bar()
            continue
        # 小节可能写成 "1|2" 之类；先按竖线再切
        for piece in s.split(_BARSPLIT):
            piece = piece.strip()
            if not piece:
                bars.append(cur)
                cur = Bar()
                continue
            if piece == _BARSPLIT:
                bars.append(cur)
                cur = Bar()
                continue
            head = piece.split()[0]
            toks = head.split("+")
            if toks[0] in ("R", "r"):
                cur.onsets.append(set())
            else:
                midis = {m for m in (_midi(t) for t in toks) if m is not None}
                if midis:
                    cur.onsets.append(midis)
                else:
                    continue
            dm = re.search(r"d=(\S+)", piece)
            cur.durations.append(dm.group(1) if dm else "")
            nm = re.search(r"dyn=(\S+)", piece)
            cur.dyns.append(nm.group(1) if nm else "")
    if cur.onsets or cur.durations:
        bars.append(cur)
    return bars


# ---------------------------------------------------------------- 特征

@dataclass
class BlockFeatures:
    bars: int = 0
    events: int = 0
    pitches_used: int = 0            # 块内不同 midi 数
    pitch_classes: int = 0
    distinct_bar_ratio: float = 0.0  # 互不相同的（非全休止）小节占比
    rhythm_patterns: int = 0         # 不同起音网格数
    vertical_sets: int = 0           # 不同纵向音集数（和声/织体多样性）
    scale_fit: float = 0.0           # 落在本调音阶上的音占比
    clash_events: int = 0            # 同 onset 出现小二度相邻的次数
    dyn_levels: int = 0
    dyn_changes: int = 0
    density: float = 0.0             # 每小节事件数
    band_lo: int = 0
    band_hi: int = 0

    def to_dict(self) -> dict:
        return {k: round(v, 4) if isinstance(v, float) else v
                for k, v in self.__dict__.items()}


def _dyn_levels(bars: list[Bar]) -> list[str]:
    seq = [d for b in bars for d in b.dyns if d]
    return seq


def block_features(text: str, key: str, band: tuple[int, int]) -> BlockFeatures:
    """一块 + 一个声部 → 特征向量。band 为该乐器可读音域（low, high）。"""
    bars = parse_part_events(text)
    f = BlockFeatures(bars=len(bars), band_lo=band[0], band_hi=band[1])
    pcs = scale_pcs(key)
    all_midi: set[int] = set()
    all_pc: set[int] = set()
    bar_sig: list[tuple] = []
    rhythms: set[tuple] = set()
    verticals: set[tuple] = set()
    in_scale = 0
    total_notes = 0
    clash = 0
    for b in bars:
        onsets = [tuple(sorted(o)) for o in b.onsets if o]
        if onsets:
            bar_sig.append((tuple(b.durations), tuple(onsets)))
            rhythms.add(tuple(len(o) for o in onsets))
        for o in b.onsets:
            for m in o:
                all_midi.add(m)
                all_pc.add(m % 12)
                total_notes += 1
                in_scale += 1 if (m % 12) in pcs else 0
            if len(o) >= 2:
                s = sorted(o)
                for a, c in zip(s, s[1:]):
                    if (c - a) == 1 or (c - a) == 11:
                        clash += 1
                        break
                verticals.add(tuple(x % 12 for x in o))
        f.events += len(b.onsets)
    nonempty = [s for s in bar_sig]
    f.pitches_used = len(all_midi)
    f.pitch_classes = len(all_pc)
    f.vertical_sets = len(verticals)
    f.rhythm_patterns = len(rhythms) + len({tuple(d) for s in bar_sig for d in s}) // 2
    f.distinct_bar_ratio = (len(set(bar_sig)) / len(bar_sig)) if bar_sig else 0.0
    f.scale_fit = (in_scale / total_notes) if total_notes else 1.0
    f.clash_events = clash
    f.density = (f.events / f.bars) if f.bars else 0.0
    seq = _dyn_levels(bars)
    f.dyn_levels = len(set(seq))
    f.dyn_changes = sum(1 for a, c in zip(seq, seq[1:]) if a != c)
    return f


# ---------------------------------------------------------------- 判分

# 阈值 = v6 量化目标（对应外部评审"如果只做五件事"里可演奏/可听的最低线）。
# 主声部（旋律）与非主声部（pad/bass）分档：给 bass/pad 留"稳定"的余地。
_THRESH = {
    "lead":   dict(range_util=0.40, rhythm=3, vertical=3, distinct=0.30,
                   scale_fit=0.80, clash=0, density_lo=1.5, dyn=2),
    "support": dict(range_util=0.18, rhythm=2, vertical=2, distinct=0.15,
                    scale_fit=0.80, clash=0, density_lo=0.5, dyn=1),
}


def range_util(f: BlockFeatures) -> float:
    band = max(1, f.band_hi - f.band_lo + 1)
    return min(1.0, f.pitches_used / band)


def local_defects(f: BlockFeatures, *, lead: bool) -> list[str]:
    """块级独立判定：返回缺陷清单（空 = 这一块达标）。与生成逻辑解耦。"""
    th = _THRESH["lead" if lead else "support"]
    out: list[str] = []
    if f.bars == 0:
        return out
    if lead and range_util(f) < th["range_util"]:
        out.append(f"range_util={range_util(f):.2f}<{th['range_util']}")
    if f.rhythm_patterns < th["rhythm"]:
        out.append(f"rhythm_patterns={f.rhythm_patterns}<{th['rhythm']}")
    if f.vertical_sets < th["vertical"]:
        out.append(f"vertical={f.vertical_sets}<{th['vertical']}")
    if lead and f.distinct_bar_ratio < th["distinct"]:
        out.append(f"distinct_bar={f.distinct_bar_ratio:.2f}<{th['distinct']}")
    if f.scale_fit < th["scale_fit"]:
        out.append(f"scale_fit={f.scale_fit:.2f}<{th['scale_fit']}")
    if f.clash_events > th["clash"]:
        out.append(f"clash={f.clash_events}>{th['clash']}")
    if f.density < th["density_lo"]:
        out.append(f"density={f.density:.1f}<{th['density_lo']}")
    if lead and f.dyn_levels < th["dyn"]:
        out.append(f"dyn_levels={f.dyn_levels}<{th['dyn']}")
    return out


def quality(f: BlockFeatures, *, lead: bool) -> float:
    """把块级特征压成 [0,1] 标量（进化环/共识投票的 R_correct 局部代理）。

    缺陷按权重扣分，不是 0/1 —— 让共识层能对"多个都不错的候选"分出高下，
    而不是非黑即白。上限 1.0。
    """
    if f.bars == 0:
        return 1.0
    th = _THRESH["lead" if lead else "support"]
    score = 1.0
    def gap(x, lo):
        return max(0.0, (lo - x) / lo) if lo else 0.0
    if lead:
        score -= 0.20 * gap(range_util(f), th["range_util"])
        score -= 0.20 * gap(f.distinct_bar_ratio, th["distinct"])
    score -= 0.15 * gap(f.rhythm_patterns, th["rhythm"])
    score -= 0.15 * gap(f.vertical_sets, th["vertical"])
    score -= 0.15 * gap(f.scale_fit, th["scale_fit"])
    score -= 0.20 * min(1.0, f.clash_events / max(1, f.events))
    if lead:
        score -= 0.10 * gap(f.dyn_levels, th["dyn"])
    return max(0.0, min(1.0, score))
