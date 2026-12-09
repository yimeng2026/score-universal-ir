"""主题起草器：领奏声部的确定性写法（动机驱动的唯一事实源）。

为什么主题也要能算
------------------
第一版把每个「块-part」都丢给 LLM。这么做有两个致命处：

1. **额度是外部硬约束**。四管编制一次全量 7992 次调用，实测 15 把密钥在 35 分钟后
   有 10 把被 403「quota is not enough」封掉，回退率一路涨到七成 —— 这不是调优能解决的。
2. **单声部 8 小节孤立续写，写不出结构**。模型看不到前一块写了什么、后一块要接什么，
   于是每块各自"合理"，连起来却没有呈示—展开—回归。主题之所以是主题，靠的是
   同一个细胞被反复认出来，而不是八小节一段各自好听。

而这件事本来就有解：`work_plan._MOTIF_CELLS` 已经定义了原创复合动机（α 出征问句
0-3-4-3、β 决胜答句 4-3-1-0，两者共享徵-羽核心），曲式层也已经给了段落与和弦。
于是主题可以由「细胞 × 变形 × 音级阶梯 × 和弦骨架 × 段落节奏」算出来：

* 细胞：α / β，按段落分配（呈示用 α、对比与再现用 β、展开用两细胞交替）；
* 变形：原形 / 模进 / 倒影 / 逆行 / 裁截 —— 对应 8 小节里的起承转合；
* 阶梯：调式音级铺成该乐器音域内的绝对音高梯子，级数在梯子上走；
* 骨架：强拍对齐当前小节和弦音（`block.chords`），弱拍自由；
* 节奏：段落决定起音密度（问句前紧后空、答句前空后紧、展开全驱动、合唱长音）。

结果可复现、可审计、零额度，而且**动机在全曲真的能听出来**。
LLM 不是被否定，而是降级成"有额度时的增强"（`--lead llm`）。
"""

from __future__ import annotations

from . import figure as F
from . import gen_orch as G
from . import instruments as I
from . import work_plan as W

# 段落 → 用哪个细胞（与 llm_drafter._motif_line 的分配同一套曲式逻辑）
_CELL_BY_SECTION: dict[str, str] = {
    "Intro": "alpha",
    "Expo.P": "alpha",
    "Expo.TR": "alpha",
    "Expo.C": "alpha",
    "Recap.P": "alpha",
    "Expo.S": "beta",
    "Recap.S": "beta",
    "B": "beta",
    "A": "beta",
    "A'": "beta",
    "A''": "beta",
    "Chorale": "beta",
    "Chorale'": "beta",
    "Dev": "alpha",
    "Fugue": "alpha",
    "Fugato": "alpha",
    "Coda": "alpha",
    "Solo": "beta",
}

# 段落 → 起音密度（每小节起音数上限）。「激越」靠密集的强奏推进，
# 但密度必须和配器层级配套：展开/尾声最密，合唱与慢板留白。
_DENSITY: dict[str, int] = {
    "Intro": 2, "Expo.P": 6, "Expo.TR": 8, "Expo.S": 5, "Expo.C": 8,
    "Dev": 8, "Fugue": 8, "Fugato": 8, "Recap.P": 6, "Recap.S": 5,
    "Coda": 8, "A": 6, "A'": 7, "A''": 8, "B": 5, "Solo": 2,
    "Chorale": 2, "Chorale'": 2,
}

# 变形序列：8 小节一块内的「起承转合」。每项是 (变形名, 参数)
_FORM_PLAN: tuple[tuple[str, int], ...] = (
    ("id", 0),        # 起：原形呈示
    ("seq", 1),       # 承：上行一度模进（螺丝结顶的第一步）
    ("seq", -1),      # 承：下行一度回应
    ("inv", 0),       # 转：倒影（同一细胞换个方向说）
    ("seq", 2),       # 转：更远的模进
    ("retro", 0),     # 转：逆行
    ("trunc", 0),     # 合：裁截成三音，留白
    ("cad", 0),       # 合：收束到主音
)


def _ladder(inst: I.Instrument, scale_pcs: list[int]) -> list[int]:
    """把调式音级在该乐器音域内铺成绝对音高阶梯（升序 MIDI）。

    主题在阶梯上按**音级**走，而不是按半音：这样移位一个音级是"模进"，
    移一个半音在五声里会走出调外，听起来像跑调而不是发展。
    """
    out = [m for m in range(inst.low, inst.high + 1) if m % 12 in scale_pcs]
    return out


def _center_index(ladder: list[int], target: float) -> int:
    if not ladder:
        return 0
    best, bd = 0, 1e9
    for i, m in enumerate(ladder):
        d = abs(m - target)
        if d < bd:
            best, bd = i, d
    return best


def _snap_chord_tone(ladder: list[int], idx: int, chord_pcs: set[int]) -> int:
    """把强拍音吸到最近的和弦音上（±3 个音级内找，找不到就地不动）。"""
    if not ladder or not chord_pcs:
        return idx
    idx = max(0, min(len(ladder) - 1, idx))
    if ladder[idx] % 12 in chord_pcs:
        return idx
    for d in (1, -1, 2, -2, 3, -3):
        j = idx + d
        if 0 <= j < len(ladder) and ladder[j] % 12 in chord_pcs:
            return j
    return idx


def _transform(cell: tuple[int, ...], kind: str, amount: int,
               center: int = 0) -> tuple[int, ...]:
    """细胞变形。全部在音级上做，保证不跑出调式。"""
    if kind == "id" or kind == "cad":
        return tuple(cell)
    if kind == "seq":
        return tuple(d + amount for d in cell)
    if kind == "inv":
        # 以细胞自身中心做倒影：α(0,3,4,3) → (0,-3,-4,-3)
        c = center or cell[0]
        return tuple(2 * c - d for d in cell)
    if kind == "retro":
        return tuple(reversed(cell))
    if kind == "trunc":
        return tuple(cell[:3])
    return tuple(cell)


_ANSWER_SECTIONS = ("Expo.S", "Recap.S", "B", "Solo", "Chorale", "Chorale'")


def _onsets(slots: int, density: int, *, section: str) -> list[bool]:
    """每小节的起音位（长度 = slots）。

    密度不等于「从头铺满 N 个音」：那样 2 个音会挤在第 1、2 格，后半小节空着，
    听起来像抢拍。这里把起音**均分**到小节里，2 个音就是两个二分音符的骨架。
    答句段落整体推到后半（先听问句，再回答），全驱动段落才逐格发声。
    """
    out = [False] * slots
    if slots <= 0:
        return out
    if density >= slots:                       # 全驱动（展开/赋格/尾声）
        return [True] * slots
    d = max(1, density)
    answer = section in _ANSWER_SECTIONS and d * 2 <= slots
    start = slots // 2 if answer else 0
    span = slots - start
    for i in range(d):
        pos = start + int(i * span / d)
        out[min(slots - 1, pos)] = True
    if not answer and slots > 1:
        out[-1] = False                        # 问句末格留气口
    return out


def subject_drafter(block: G.Block, part: G.PartPlan, grid) -> str:
    """确定性主题起草器：签名与 `pedal_drafter` 完全一致。"""
    slots = max(1, len(grid))
    inst = I.BY_KEY.get(part.instrument) or I.resolve(part.id)
    if inst is None:
        return G.pedal_drafter(block, part, grid)

    parts = block.key.replace("-", " ").split()
    tonic = parts[0] if parts else "D"
    mode = parts[1] if len(parts) > 1 else "gong"
    scale_pcs = []
    for name in W.scale_of(tonic, mode):
        m = I.name_to_midi(f"{name}4")
        if m is not None:
            scale_pcs.append(m % 12)
    scale_pcs = sorted(set(scale_pcs)) or [0, 2, 4, 7, 9]

    band = F._band(inst)                       # 只在这条可读带里铺阶梯
    ladder = [m for m in _ladder(inst, scale_pcs) if band[0] <= m <= band[1]]
    if len(ladder) < 5:                        # 带内音太少：退回整段音域
        ladder = _ladder(inst, scale_pcs)
    if len(ladder) < 5:
        ladder = [m for m in range(inst.low, inst.high + 1)]
    bias = F._BIAS.get(part.role, 0.55)
    base = _center_index(ladder, band[0] + (band[1] - band[0]) * bias)

    cell_name = _CELL_BY_SECTION.get(block.section, "alpha")
    cell = W._MOTIF_CELLS.get(cell_name, (0, 3, 4, 3))
    density = _DENSITY.get(block.section, 4)

    out: list[str] = []
    for b in range(block.bars):
        chord = block.chords[b] if b < len(block.chords) else ""
        root = F.chord_root_pc(chord)
        chord_pcs = {(root + s) % 12 for s in F.chord_pcs(chord)} if root is not None else set()
        # 强拍只吸**调内**的和弦音：和弦的三音是照十二平均律补的，在五声里可能
        # 落在调外（B♭ 宫上的 F 大三和弦带 A♮），吸上去就等于主题自己跑调。
        snap_pcs = (chord_pcs & set(scale_pcs)) or chord_pcs

        # 块内第 b 小节 → 起承转合里的哪一步。8 小节一块 = 一个乐句，
        # 变奏来自和声（每块和弦不同）与配器接力，而不是把同一个细胞换个花样重复。
        kind, amt = _FORM_PLAN[b % len(_FORM_PLAN)]
        notes = _transform(cell, kind, amt)

        # 展开段的偶数块改用 β 做对答（α 问、β 答），不是整块一个细胞到底
        if block.section in ("Dev", "Fugue", "Fugato", "Coda") and (b % 4) >= 2:
            notes = _transform(W._MOTIF_CELLS["beta"], kind, amt)

        onsets = _onsets(slots, density, section=block.section)
        # 乐句尾（每 4 小节一次、以及块末小节）收束成一条长音，给呼吸与终止感
        phrase_end = (b % 4 == 3) or (b == block.bars - 1)
        if phrase_end:
            onsets = [False] * slots
            if slots:
                onsets[0] = True

        per_oct = max(1, len(scale_pcs))
        heads: list[str] = []
        k = 0
        for i in range(slots):
            if not onsets[i]:
                heads.append("R")
                continue
            deg = notes[k % len(notes)]
            k += 1
            j = _wrap(base + deg, len(ladder), per_oct)
            # 强拍（正拍与中点拍）吸到和弦音，弱拍留在调式阶梯上
            if i in (0, slots // 2) and snap_pcs:
                j = _snap_chord_tone(ladder, j, snap_pcs)
            if phrase_end and i == 0:
                # 收束音回主音（宫），不落在色彩音上
                j = _snap_chord_tone(ladder, base, {_pc(tonic)} | snap_pcs)
            heads.append(F._ascii_name(ladder[max(0, min(len(ladder) - 1, j))]))

        # 稀疏段落把音**按住**：`~` 延到下一个起音。不写延音的话，所有慢速段落
        # 都会变成一串八分音符点，律动对了、气息全丢。
        if density <= 2 or phrase_end:
            for i in range(slots - 1):
                if heads[i] not in ("R", G.HOLD) and heads[i + 1] == "R":
                    heads[i + 1] = G.HOLD

        for head, d in zip(heads, grid):
            out.append(f"{head} d={G._fmt(d)}")
        out.append("|")
    return "\n".join(out) + "\n"


def _wrap(idx: int, total: int, per_octave: int) -> int:
    """把音级下标折回阶梯内：越界就整八度搬移。

    直接 clamp 到端点会让「继续上行」变成同音反复 —— 展开段最需要爬升的地方
    反而变成敲一个音，听感上是卡住而不是推进。
    """
    if total <= 0:
        return 0
    step = max(1, per_octave)
    while idx < 0:
        idx += step
    while idx >= total:
        idx -= step
    return max(0, min(total - 1, idx))


def _pc(name: str) -> int:
    m = I.name_to_midi(f"{name}4")
    return 0 if m is None else m % 12
