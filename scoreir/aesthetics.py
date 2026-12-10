"""可测量的音乐美学不变量 —— 不做「好听评分」。

为什么不做评分
--------------
「黄金比例」「神圣和声」这类说法几乎都是**事后描述**：先有好听的作品，
量一量发现高潮落在 0.618，再倒过来说把它放在 0.618 就好听。这是把相关
当因果。按黄金比例摆高潮的作品照样可能难听。

本模块只做四件能被物理量定义、能在语料上实测分布、能用故障注入证明会
触发的事：

1. 期待带宽（surprisal）—— 完全可预测 = 无聊，完全不可预测 = 噪音。
   中间那段「意料之外、情理之中」可以用 -log p 量化。
2. 张力弧（tension）—— 全局起伏与峰值位置。黄金比例若真有用，也只会在
   这里作为一个**统计倾向**出现，而不是魔法数。
3. 跨尺度呼吸（breath）—— 从音型到乐章的事件密度是否自相似。
4. 频谱拥挤（crowding）—— 不同声部同时挤在半音内的程度。55 个声部时
   人工算不清，这正是工具能做到的「极致」。

硬约束
------
* 不输出 0–100 的「优美分」。分数无法证伪，也不指导修复。
* 阈值不写死在代码里，必须来自语料实测（见 tools/train/measure_aesthetics.py）。
* 每项指标都必须能用故障注入证明会变化，否则它可能根本没在测。
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .audit_orch import OScoreDoc


# --------------------------------------------------------------------------
# 基础：按小节归组事件
# --------------------------------------------------------------------------

def sounding_by_bar(doc: OScoreDoc) -> dict[int, list[tuple[str, list[int]]]]:
    """小节号 → [(part_id, midis)]。只收真正发声的事件，休止符不计。

    按 part 成对保留，频谱拥挤判据需要知道「两个音是不是不同声部的」。
    """
    out: dict[int, list[tuple[str, list[int]]]] = defaultdict(list)
    for p in doc.parts:
        for e in p.events:
            if e.is_rest:
                continue
            ms = e.midis()
            if ms:
                out[e.measure].append((p.id, ms))
    return out


def _smooth(xs: list[float], window: int) -> list[float]:
    """滑动平均。window<=1 时原样返回。"""
    if window <= 1 or not xs:
        return list(xs)
    half = window // 2
    out = []
    for i in range(len(xs)):
        lo, hi = max(0, i - half), min(len(xs), i + half + 1)
        out.append(sum(xs[lo:hi]) / (hi - lo))
    return out


# --------------------------------------------------------------------------
# 1. 期待带宽
# --------------------------------------------------------------------------

@dataclass
class NgramModel:
    """音级转移统计。key 是 (前一个音级, 当前音级)，value 是出现次数。"""
    counts: Counter = field(default_factory=Counter)
    total: int = 0

    def prob(self, prev: int | None, cur: int) -> float:
        if self.total == 0:
            return 1 / 12
        num = self.counts.get((prev, cur), 0)
        den = sum(v for (a, _), v in self.counts.items() if a == prev)
        if den == 0:
            return 1 / 12
        # 加一平滑：没见过的转移不能是 0 概率（那会让 surprisal 无穷大，
        # 一个创新音就把整段判成异常）。
        return (num + 1) / (den + 12)

    def surprisal(self, prev: int | None, cur: int) -> float:
        return -math.log2(self.prob(prev, cur))


def fit_ngram(docs: list[OScoreDoc]) -> NgramModel:
    """从语料统计音级转移。**同一个函数也用于自测**，判定逻辑只有一份。"""
    m = NgramModel()
    for doc in docs:
        for p in doc.parts:
            prev: int | None = None
            for e in p.events:
                if e.is_rest:
                    # 休止不清 prev：休止之后的音仍与休止前的音有调性联系
                    continue
                for midi in e.midis():
                    cur = midi % 12
                    m.counts[(prev, cur)] += 1
                    m.total += 1
                    prev = cur
    return m


def surprisal_band(doc: OScoreDoc, model: NgramModel | None = None,
                   window: int = 16) -> dict:
    """逐音的意外度分布与曲线。

    `model` 为 None 时用**该谱自身**统计 —— 只能测「内部一致性」，
    不能测「是否符合风格」。要测风格必须传入从语料 fit 的模型。
    """
    m = model or fit_ngram([doc])
    by = sounding_by_bar(doc)
    raw: list[float] = []
    for b in range(doc.bars):
        vals: list[float] = []
        prev: int | None = None
        for _pid, midis in by.get(b, []):
            for midi in midis:
                cur = midi % 12
                vals.append(m.surprisal(prev, cur))
                prev = cur
        raw.append(statistics.mean(vals) if vals else 0.0)
    curve = _smooth(raw, window)
    nz = sorted(x for x in raw if x > 0)
    if not nz:
        return {"mean": 0.0, "p10": 0.0, "p50": 0.0, "p90": 0.0,
                "curve": curve, "source": "self" if model is None else "corpus"}
    return {
        "mean": statistics.mean(nz),
        "p10": nz[len(nz) * 1 // 10],
        "p50": nz[len(nz) // 2],
        "p90": nz[min(len(nz) - 1, len(nz) * 9 // 10)],
        "curve": curve,
        "source": "self" if model is None else "corpus",
    }


# --------------------------------------------------------------------------
# 2. 张力弧
# --------------------------------------------------------------------------

def _dyn_curve(doc: OScoreDoc) -> list[float]:
    """逐小节平均力度（0-1，ppp=0 … fff=1；无记号 = 0.5 中性）。

    v3 口径：张力代理加入力度分量——genesis/留白结构的戏剧性主要写在
    力度弧里（大河 pp→fff），纯音区+密度口径把这类结构压成平线（实测
    dynRange 0.047，与听感相悖）。
    """
    order = ("ppp", "pp", "p", "mp", "mf", "f", "ff", "fff")
    rank = {d: i / (len(order) - 1) for i, d in enumerate(order)}
    by: dict[int, list[float]] = defaultdict(list)
    for p in doc.parts:
        for e in p.events:
            if e.is_rest:
                continue
            d = (getattr(e, "dyn", "") or "").lower()
            by[e.measure].append(rank.get(d, 0.5))
    n = max(by) + 1 if by else 0
    return [sum(by[b]) / len(by[b]) if by.get(b) else 0.5 for b in range(n)]


def tension_arc(doc: OScoreDoc, window: int = 16) -> dict:
    """逐小节张力曲线与峰值位置。

    张力代理 v3 = 音区高度 30% + 事件密度 30% + 局部不协和 20% + 力度 20%。
    四个分量各自归一化到 [0,1]，因此结果也在 [0,1]。

    这不是「张力本身」—— 张力没有物理定义。它是**可复现的代理量**：
    同一段谱永远得到同一组数，改动确实会改变它，阈值来自语料实测。
    v3 加入力度分量的原因：genesis/留白结构的戏剧性写在力度弧里
    （大河 pp→fff），纯音区+密度口径把这类结构压成平线（实测教训）。
    """
    by = sounding_by_bar(doc)
    dyn = _dyn_curve(doc)
    raw: list[float] = []
    for b in range(doc.bars):
        evs = by.get(b, [])
        if not evs:
            raw.append(0.0)
            continue
        midis = [m for _, ms in evs for m in ms]
        # 音区：全曲 0–127 归一化会压得太低，改用 36–96 的常见管弦乐范围
        register = min(1.0, max(0.0, (statistics.mean(midis) - 36) / 60))
        # 密度必须做成**与编制规模无关**的量。旧写法 min(1, 事件数/16) 在 55
        # 声部乐队上恒等于 1 —— 实测 96.4% 的小节饱和，密度项彻底失去分辨力，
        # 张力退化成「只看平均音区」，峰值落在哪就是音区偶然最高那一处。
        # 病根是常数 16 的口径：钢琴谱一小节 16 个音确实算密，管弦乐全奏一小节
        # 109 个音是常态，同一个常数不可能同时是两者的「密」。
        # 拆成两个各自有界的量：
        #   fill = 本小节发声声部数 / 全曲声部数 —— 编制的铺开程度
        #   work = 每个发声声部的音数（log 压缩，8 音/声部/小节到顶）
        sounding = len({pid for pid, _ in evs})
        total_parts = len(doc.parts) or 1
        fill = min(1.0, sounding / total_parts)
        per_part = len(midis) / max(1, sounding)
        work = min(1.0, math.log1p(per_part) / math.log1p(8))
        density = 0.5 * fill + 0.5 * work
        # 不协和：只看十二半音内的音对，跳过同音与八度
        uniq = sorted(set(midis))
        dis = 0
        for i, a in enumerate(uniq):
            for c in uniq[i + 1:]:
                d = c - a
                if d > 12:
                    break
                if d in (1, 6, 11, 13):
                    dis += 1
        disso = min(1.0, dis / 8)
        dv = dyn[b] if b < len(dyn) else 0.5
        raw.append(0.30 * register + 0.30 * density + 0.20 * disso + 0.20 * dv)
    curve = _smooth(raw, window)
    peak = max(range(len(curve)), key=lambda i: curve[i]) if curve else 0
    lo = min(curve) if curve else 0.0
    hi = max(curve) if curve else 0.0
    return {
        "curve": curve,
        "peakBar": peak,
        "peakPosition": peak / max(1, len(curve) - 1),
        "min": lo,
        "max": hi,
        "dynamicRange": hi - lo,
    }


# --------------------------------------------------------------------------
# 3. 跨尺度呼吸
# --------------------------------------------------------------------------

def breath(doc: OScoreDoc, scales: tuple[int, ...] = (1, 2, 4, 8, 16, 32)) -> dict:
    """各时间尺度上密度起伏的衰减方式。

    第一版测的是「每个尺度的平均密度」，那是错的：任何尺度下的平均密度
    都约等于 总事件数/总小节数，数学上必然相同，指标根本不会动。

    真正能区分的是**变异系数**（分块密度的标准差 / 均值）：
    * 大尺度 cv 仍高 → 有段落级的呼吸（快板段 vs 慢板段）
    * 只有小尺度 cv 高 → 只有音符级的抖动，没有乐句呼吸
    * 各尺度 cv 都很低 → 机器打点式的均匀

    `slope` 是 log(cv) 对 log(scale) 的斜率：越接近 0，呼吸越能跨尺度
    保持（自相似）；负得越厉害，起伏越集中在小尺度。
    """
    by = sounding_by_bar(doc)
    counts = [len(by.get(b, [])) for b in range(doc.bars)]
    detail: dict[str, dict[str, float]] = {}
    pts: list[tuple[float, float]] = []
    for s in scales:
        if s <= 0 or s > len(counts):
            continue
        chunks = [sum(counts[i:i + s]) / s for i in range(0, len(counts), s)]
        mean = statistics.mean(chunks)
        cv = statistics.pstdev(chunks) / mean if mean > 0 else 0.0
        detail[str(s)] = {"mean": mean, "cv": cv}
        if cv > 0:
            pts.append((math.log(s), math.log(cv)))
    slope = 0.0
    if len(pts) >= 2:
        mx = statistics.mean(x for x, _ in pts)
        my = statistics.mean(y for _, y in pts)
        num = sum((x - mx) * (y - my) for x, y in pts)
        den = sum((x - mx) ** 2 for x, _ in pts)
        if den:
            slope = num / den
    return {"scales": detail, "slope": slope}


# --------------------------------------------------------------------------
# 4. 频谱拥挤
# --------------------------------------------------------------------------

def spectral_crowding(doc: OScoreDoc) -> dict:
    """同时发声、且落在不同声部的半音内音对数量。

    人耳会把频率接近的音合成一个流；55 个声部里这种冲突人工算不清。
    这里只数「同八度或相邻八度的半音碰撞」，与审计层的
    cross_part_relation 用同一个判据来源（音高实值 + 半音距离）。
    """
    by = sounding_by_bar(doc)
    per_bar: dict[int, int] = {}
    total = 0
    for b, evs in by.items():
        n = 0
        for i, (pa, mas) in enumerate(evs):
            for pb, mbs in evs[i + 1:]:
                if pa == pb:
                    continue                 # 同一声部的和弦不算拥挤
                for a in mas:
                    for c in mbs:
                        if abs(a - c) == 1:
                            n += 1
        per_bar[b] = n
        total += n
    vals = sorted(per_bar.values())
    return {
        "total": total,
        "perBar": per_bar,
        "mean": statistics.mean(vals) if vals else 0.0,
        "p90": vals[len(vals) * 9 // 10] if vals else 0,
        "max": vals[-1] if vals else 0,
    }


# --------------------------------------------------------------------------
# 汇总
# --------------------------------------------------------------------------

def analyze(doc: OScoreDoc, model: NgramModel | None = None) -> dict:
    """四项全测。返回值可直接 JSON 序列化（曲线是数字数组）。"""
    return {
        "bars": doc.bars,
        "parts": len(doc.parts),
        "surprisal": surprisal_band(doc, model),
        "tension": tension_arc(doc),
        "breath": breath(doc),
        "crowding": spectral_crowding(doc),
    }
