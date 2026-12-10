"""多视图共识引擎（Route A→C 的核心：生成→规范化→投票→独立验证）。

外部研究给的推理侧架构是一条流水线：多视图生成 → 规范化 → 共识投票 → 独立验证 →
反馈闭环。本模块把它落在**起草阶段**，作为现有 `gen_orch` 管线的一个替身 drafter：

  draft(块, 声部) = 取路由器的 K 个"真正多样"的适配器视图 → 各自过 conform 拉回时值网格
                  → 用 `verifier` 打分并规范化成可比特征 → 加权共识投票 →
                  取最优；若一致性低或质量低于门槛，标记 escalate 交给
                  已有的 repair 环（`gen_orch.repair`）与 LLM 视图兜底。

为什么"复用现有 drafter + 换参数"而不是"另写一个生成器"
------------------------------------------------------
`gen_orch` 的铁律是：跨 part 时值对齐与合法性由 `conform` + 审计保证，模型/规则只"写"
不"判"。若我另起炉灶造候选，就得重证所有全局判据；而让**同一个已审计的
`subject_drafter` 吃不同的主题细胞/密度/七声开关**，产出的候选天然满足既有不变量
（还过 `conform`），共识只是在若干合法解里挑更好的那个。这正是论文"共享主干 + 轻量
条件旁路"的忠实搬运。

诚实边界（论文"核心否定性边界"，本项目尤其要记）
------------------------------------------------
确定性视图共享同一套启发式，错误高度相关 → 纯投票会"一致地平庸"。所以本模块的真
正杠杆是：(1) 路由器让视图**跨主题/跨处理**而非重复采样；(2) **独立验证器**（verifier）
才是质量信号；(3) 一致性 C 与分歧度 D 只当**不确定性预警**——高 D 不去相信多数票，
而是 escalate。`weighted_vote` 的权重来自验证器分数，不是来自"几票"。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from . import adapters as A
from . import gen_orch as G
from . import router as RT
from . import verifier as V
from . import instruments as I
from . import work_plan as W


# ---------------------------------------------------------------- 视图生成

_SUPPORT = {"bass", "harmony", "pad", "color"}

_PITCH_RE = V._PITCH_RE


def _shift_octave(token: str, octs: int) -> str:
    """把 'C#5' 整体上/下 octs 个八度，带内才动。"""
    m = _PITCH_RE.match(token)
    if not m:
        return token
    midi = V._midi(token)
    if midi is None:
        return token
    return f"{token[0]}{token[1] if token[1] in '#b' else ''}{int(m.group(3)) + octs}"


def _next_scale_pcs(key: str) -> dict[int, int]:
    """五声音级 → 该级上方最近的五声音级的半音差（用于不撞的纵向叠置）。"""
    pcs = sorted(V.scale_pcs(key))
    nxt: dict[int, int] = {}
    for i, p in enumerate(pcs):
        q = pcs[(i + 1) % len(pcs)]
        nxt[p] = (q - p) % 12 or 12          # 绕回时给 +12（八度上再叠）
    return nxt


def broaden(raw: str, band: tuple[int, int], key: str, *,
            widen: bool = True, voice: bool = True) -> str:
    """把旋律草稿**张开音域 + 五声叠置**：攻 range_util / vertical 两个生成侧固有短板。

    * widen：块内后三分之一小节的旋律线整体抬高一个八度（register 阶梯）——
      既抬音域利用率，又给出评审要的"音域铺开/疏密层次"，且是昂扬递进的武德气质。
    * voice：每小节首个发声事件叠一个**上方五声音级**（五声相邻级差无半音 → 不撞、
      且正合五声语汇），抬和声种类。
    全部受乐器带约束：越界就不叠/不抬，宁可少改也不造非法音。
    """
    lo, hi = band
    lines = raw.splitlines()
    # 统计非空小节数，用来定"后三分之一"起点
    bar_idx = -1
    bar_count = sum(1 for l in lines if l.strip() == "|") or 8
    widen_from = (2 * bar_count) // 3
    nxt = _next_scale_pcs(key)
    out: list[str] = []
    voiced_this_bar = False
    for line in lines:
        s = line.strip()
        if s == "|":
            bar_idx += 1
            voiced_this_bar = False
            out.append(line)
            continue
        if not s or s.startswith("#"):
            out.append(line)
            continue
        head = s.split()[0]
        rest = s[len(head):]
        m = _PITCH_RE.match(head)
        if not m or head[0] in "Rr":
            out.append(line)
            continue
        octs = 0
        if widen and bar_idx >= widen_from:
            up = _shift_octave(head, +1)
            um = V._midi(up)
            if um is not None and um <= hi:
                octs = 1
                head = up
        # 叠置：本小节第一个发声事件
        newhead = head
        if voice and not voiced_this_bar:
            midi = V._midi(head)
            if midi is not None:
                step = nxt.get(midi % 12, 4)
                cand = f"{head[:-1]}{int(head[-1])}"   # strip octave digit
                third_midi = midi + step
                # 同八度不够带内就放到上方八度
                t3 = third_midi
                t_oct = int(head[-1])
                if t3 > hi:
                    t3 = third_midi
                if lo <= t3 <= hi:
                    from . import engine
                    newhead = f"{head}+{engine.midi_to_name(t3)}"
                    voiced_this_bar = True
        out.append(newhead + rest)
    return "\n".join(out) + "\n"


def _band_for(part) -> tuple[int, int]:
    inst = I.BY_KEY.get(part.instrument) or I.resolve(part.instrument)
    if inst is None:
        return (60, 84)
    from . import figure as F
    try:
        lo, hi = F._band(inst)
        return (int(lo), int(hi))
    except Exception:                                   # noqa: BLE000
        return (int(inst.low), int(inst.high))


def _dyn_list(block, bars: int) -> list[str]:
    out: list[str] = []
    for b in range(bars):
        out.append(W.dynamics_for(block, b) or "")
    return out


def view_texts(block, part, grid, adapter_name: str, *, lead: bool) -> str | None:
    """用某个适配器的偏置，驱动**真实**的确定性起草器产出一份（未 conform 的）候选。

    旋律/和声/色彩走 `subject.subject_drafter`（换主题细胞 + 七声开关）；
    低音/铺底/打击走 `pedal_drafter` 的和声根音/持续变体。适配器只改**输入旋钮**，
    不改生成核 —— 与"低秩旁路"同理。
    """
    ad = A.get(adapter_name)
    if ad is None:
        return None
    if part.role in ("bass",) or (not lead and part.role in _SUPPORT):
        return G.pedal_drafter(block, part, grid)

    from . import subject as S
    saved_cells = dict(W._MOTIF_CELLS)
    saved_map = dict(S._CELL_BY_SECTION)
    try:
        if ad.motif is not None:
            W._MOTIF_CELLS["_v_" + adapter_name] = tuple(ad.motif)
            S._CELL_BY_SECTION[block.section] = "_v_" + adapter_name
        # 难度/推进高的适配器允许七声，制造纵向与经过音的差异
        if ad.push >= 1 and hasattr(S, "_HEPTA_ON"):
            S._HEPTA_ON = True
        return S.subject_drafter(block, part, grid)
    except Exception:                                   # noqa: BLE000
        return G.pedal_drafter(block, part, grid)
    finally:
        W._MOTIF_CELLS.clear()
        W._MOTIF_CELLS.update(saved_cells)
        S._CELL_BY_SECTION.clear()
        S._CELL_BY_SECTION.update(saved_map)
        if hasattr(S, "_HEPTA_ON"):
            S._HEPTA_ON = False


# ---------------------------------------------------------------- 共识投票

@dataclass
class View:
    adapter: str
    text: str
    features: V.BlockFeatures
    quality: float
    lead: bool


@dataclass
class Consensus:
    chosen: str
    adapter: str
    quality: float
    consistency: float          # C ∈ [0,1]，越高越"视图趋同"
    divergence: float           # D ∈ [0,1]，越高越"各说各话"（幻觉/平庸预警）
    escalated: bool = False
    views: list = field(default_factory=list, repr=False)

    def to_dict(self) -> dict:
        return {"adapter": self.adapter, "quality": round(self.quality, 3),
                "C": round(self.consistency, 3), "D": round(self.divergence, 3),
                "escalated": self.escalated,
                "scores": {v.adapter: round(v.quality, 3) for v in self.views}}


def _divergence(feats: list[V.BlockFeatures]) -> float:
    """把各视图的特征归一到 [0,1] 向量，用平均两两距离近似"分歧度 D"。"""
    def vec(f: V.BlockFeatures) -> tuple:
        return (min(1.0, f.rhythm_patterns / 6), min(1.0, f.vertical_sets / 4),
                min(1.0, V.range_util(f)), f.distinct_bar_ratio, f.scale_fit)
    vs = [vec(f) for f in feats]
    if len(vs) < 2:
        return 0.0
    n = len(vs)
    tot = 0.0
    for i in range(n):
        for j in range(i + 1, n):
            tot += sum(abs(a - b) for a, b in zip(vs[i], vs[j])) / len(vs[i])
    return tot / (n * (n - 1) / 2)


def consensus_select(block, part, grid, views: list[View], *,
                     policy: RT.RoutePolicy, lead: bool,
                     gate: float | None = None) -> Consensus:
    if not views:
        base = view_texts(block, part, grid, "herald", lead=lead) or ""
        return Consensus(base, "fallback", 0.0, 0.0, 0.0, escalated=True)
    gate = policy.gate(block) if gate is None else gate
    feats = [v.features for v in views]
    D = _divergence(feats)
    best = max(views, key=lambda v: v.quality)
    spread = max(v.quality for v in views) - min(v.quality for v in views)
    C = max(0.0, 1.0 - spread)                          # 分数越集中=越一致
    escalated = (best.quality < gate) or (D > 0.5 and C < 0.5)
    return Consensus(chosen=best.text, adapter=best.adapter, quality=best.quality,
                     consistency=C, divergence=D, escalated=escalated, views=views)


# ---------------------------------------------------------------- 替身 drafter

def consensus_drafter(block, part, grid, *, policy: RT.RoutePolicy | None = None,
                      ledger: list | None = None, k: int = 3,
                      use_broaden: bool = True) -> str:
    """签名与 `subject_drafter` 一致的**可插拔 drafter**：产出共识选优后的候选文本。

    `ledger` 若给（一个 list），会 append 一条 `(section, difficulty, 角色, 各视图分数,
    选定, 是否 escalate)`，供 `evolve.py` 做组相对统计更新与路由重标定 —— 反馈闭环。
    """
    policy = policy or RT.DEFAULT
    lead = RT.role_hint(part) in ("melody", "brass", "choir")
    band = _band_for(part)
    names = policy.views(block, part, lead=lead, k=k)
    views: list[View] = []
    for nm in names:
        raw = view_texts(block, part, grid, nm, lead=lead)
        if raw is None:
            continue
        # 基础视图
        scored = G.conform(raw, grid, block.bars, part.id)
        f = V.block_features(scored, block.key, band)
        views.append(View(nm, raw, f, V.quality(f, lead=lead), lead))
        # 生成侧变体：张开音域 / 五声叠置（主奏才有意义；bass/pad 保持稳）
        if lead and use_broaden:
            for knob, (w, v_) in (("widen", (True, False)),
                                  ("widen+voice", (True, True))):
                br = broaden(raw, band, block.key, widen=w, voice=v_)
                scored2 = G.conform(br, grid, block.bars, part.id)
                f2 = V.block_features(scored2, block.key, band)
                views.append(View(nm + "+" + knob, br, f2, V.quality(f2, lead=lead), lead))
    cs = consensus_select(block, part, grid, views, policy=policy, lead=lead)
    if ledger is not None:
        ledger.append({"index": block.index, "section": block.section,
                       "movement": block.movement,
                       "difficulty": RT.difficulty(block), "role": RT.role_hint(part),
                       "lead": lead, "consensus": cs.to_dict()})
    return cs.chosen


def make_drafter(*, policy: RT.RoutePolicy | None = None,
                 ledger: list | None = None, k: int = 3, broaden: bool = True):
    """把 `consensus_drafter` 封成管线要的 `draft(block, part, grid)->str`。"""
    def draft(block, part, grid):
        return consensus_drafter(block, part, grid, policy=policy, ledger=ledger,
                                 k=k, use_broaden=broaden)
    return draft

