"""风格适配器组（Language-Conditioned Adapters × M 的音乐等价物）。

外部研究（多语共识推理）的路线 C 主张：在**冻结的共享主干**上挂若干**低秩旁路
适配器**，各捕获一种"视角"的偏置，而不改主干的共享推理。本仓库的"主干"是
`work_plan`（结构/和声计划）+ `gen_orch`（按块按声部填事件）这套确定性生成核。
它不能被"训练"，但可以被**参数化偏置**塑形 —— 一个适配器就是**一组加性的小改动**
（旋律轮廓、节奏词表、和声推进、配器分层、力度弧线、五声/七声、难度定位），
叠到主干上就得到一个不同"视角"的生成配置。这与 LoRA 的"共享权重 + 轻量条件旁路"
是同一个思想，只是搬到了没有梯度的组合式生成上。

诚实边界（这条直接来自论文的"核心否定性边界"）：
> 若所有适配器都叠在同一套确定性主干上，它们共享同一批失败模式。多视图投票的
> 方差缩减增益因此**低于**"独立模型集成"的理论上限。真正拉开差异的是**难度路由**
> （不同块用不同适配器）与**独立验证器**（`verifier.py`），而不是"多挂几个适配器"。

主题素材（用户确认）：**完全原创**，不引任何现成旋律。以下三条是《战无不胜》v6 的
主题细胞，用五声音级表示（0=宫 1=商 2=角 3=徵 4=羽，与 `work_plan` 同一约定），
配"武德充沛、武运昌隆、国风昂扬"的立意 —— 明亮、铿锵、可哼，不走小调悲情。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Adapter:
    """一种"视角" = 叠到主干上的一组参数化偏置。

    motif        主题细胞（五声音级下标序列，可正可负表八度），None = 不自带主题
    contour_bias 旋律走向偏置：+1 扬（上行多）/-1 抑/0 拱形（先扬后收）
    rhythm       节奏词表：起音格（每格 = 一小节内各拍的时值骨架），供起草器轮换
    push         和声推进力度：0 稳（主-属交替）/1 加副属·离调/2 半音经过·拿波里
    hepta        是否放开七声（清角/变宫），治"只用五声的单调"
    layers       配器分层提示：foreground/midground/background 各自的处理
    dyn          力度弧线：'arch' 拱形/'rise' 渐强/'surge' 冲击/'flat' 稳
    difficulty   难度定位（供步骤级路由）：'hard' 结构步/'mid'/'soft' 表述步
    role_fit     该适配器适合的角色（melody/harmony/bass/pad/color/brass/choir）
    """

    name: str
    motif: tuple[int, ...] | None = None
    contour_bias: int = 0
    rhythm: tuple[tuple[str, ...], ...] = ()
    push: int = 0
    hepta: bool = False
    layers: tuple[str, str, str] = ("", "", "")
    dyn: str = "flat"
    difficulty: str = "mid"
    role_fit: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


# ---------------------------------------------------------------------------
# 主题细胞（原创）—— 五声音级序列
# ---------------------------------------------------------------------------

# ① 战斗动机「擂鼓」：宫-徵-羽-宫（高八度）的铿锵号角式四音，短-短-短-长，
#    开放在徵、回落到主。武德充沛的"进"。
_MARTIAL = (0, 3, 4, 0, 5)          # 末位 5 = 宫音上方纯四度处的强收（可越出五声取角）

# ② 号角动机「聚义」：属→主纯四上行 + 附点，铜管宣告，可移调、可倒影展开。
_HERALD = (3, 4, 3, 0)              # 徵-羽-徵-宫：向上聚拢，落在主音

# ③ 凯歌主题「凯旋」：五声回环的宽长旋律（宫-商-角-徵-羽-徵-角-宫），
#    拱形、可去掉伴奏仍能哼 —— 治"记不住"。
_VICTORY = (0, 1, 2, 3, 4, 3, 2, 0)

# 对位细胞「千军」：战斗动机的四度扩展 + 模仿进入，专供赋格段（难度步）。
_FUGUE = (0, 3, 4, 0, 3, 4, -1, 0)  # -1 = 主音下小二度倚音回宫（七声色彩）


ADAPTERS: dict[str, Adapter] = {}


def _reg(*ad: Adapter) -> None:
    for a in ad:
        ADAPTERS[a.name] = a


_reg(
    # —— 主题（melody），武德昂扬，明亮 ——
    Adapter("martial", motif=_MARTIAL, contour_bias=+1,
            rhythm=(("x  x  x  x-",), ("x-  x  x  x",), ("x  x  x  x  x-",)),
            push=1, hepta=True, dyn="surge", difficulty="mid",
            role_fit=("melody",), layers=("melody", "rhythm", "bass")),
    Adapter("herald", motif=_HERALD, contour_bias=+1,
            rhythm=(("x-.. x  x  x",), ("x  x  x-.. x",)),
            push=0, dyn="rise", difficulty="soft",
            role_fit=("melody", "brass"), layers=("melody", "harmony", "")),
    Adapter("victory", motif=_VICTORY, contour_bias=0,
            rhythm=(("x-  x-  x  x  x-",), ("x  x-  x-  x  x",)),
            push=1, hepta=True, dyn="arch", difficulty="soft",
            role_fit=("melody",), layers=("melody", "counter", "bass")),

    # —— 难度结构步：对位、离调、和声推进 ——
    Adapter("fugato", motif=_FUGUE, contour_bias=0,
            rhythm=(("x  x  x  x",),), push=2, hepta=True,
            dyn="rise", difficulty="hard", role_fit=("melody", "harmony"),
            layers=("subject", "answer", "bass")),
    Adapter("modulate", motif=None, contour_bias=+1, push=2, hepta=True,
            rhythm=(("x  x  x  x",), ("x-  x  x  x",)),
            dyn="surge", difficulty="hard", role_fit=("harmony", "color"),
            layers=("line", "chroma", "bass")),

    # —— 支撑步：低音、和声垫、固定音型背景（稳定优先，range/dyn 阈值更宽）——
    Adapter("bassline", motif=None, contour_bias=0, push=0,
            rhythm=(("x     x    ",), ("x   x   x   ",)),
            dyn="flat", difficulty="soft", role_fit=("bass",),
            layers=("", "", "bass")),
    Adapter("pad", motif=None, contour_bias=0, push=1, hepta=False,
            rhythm=(("x-      x-   ",),), dyn="arch", difficulty="soft",
            role_fit=("harmony", "pad"), layers=("", "harmony", "")),
    Adapter("ostinato", motif=(0, 0, 3, 3), contour_bias=0, push=0,
            rhythm=(("x x x x x x x x",), ("x x x- x x x-",)),
            dyn="flat", difficulty="soft", role_fit=("color", "harmony"),
            layers=("", "figure", "")),
    Adapter("brass", motif=_HERALD, contour_bias=+1, push=1,
            rhythm=(("x-.. x-  x  x",),), dyn="surge", difficulty="mid",
            role_fit=("brass", "harmony"), layers=("fanfare", "chorale", "bass")),
    Adapter("percussion", motif=None, contour_bias=0, push=0,
            rhythm=(("x x x x x x x x",), ("x   x-  x   x",), ("x x x-  x x x-",)),
            dyn="surge", difficulty="soft", role_fit=("color", "bass"),
            layers=("", "", "rhythm")),
    Adapter("choir", motif=_VICTORY, contour_bias=+1, push=1, hepta=True,
            rhythm=(("x  x  x  x  x-",), ("x-  x  x  x  x",)),
            dyn="rise", difficulty="hard", role_fit=("melody",),
            layers=("soprano", "alto", "tenor-bass")),
)


def get(name: str) -> Adapter | None:
    return ADAPTERS.get(name)


def for_role(role: str) -> list[str]:
    return [a.name for a in ADAPTERS.values() if role in a.role_fit]


def by_difficulty(level: str) -> list[str]:
    return [a.name for a in ADAPTERS.values() if a.difficulty == level]


def scale_motif(motif: tuple[int, ...], key: str) -> list[str]:
    """把五声音级细胞按本调翻成音名序列（供起草器铺旋律/供人核对主题可记性）。"""
    from . import work_plan as W
    degs = W.scale_of(key.split()[0], key.split()[-1], hepta=False)
    n = len(degs)
    out = []
    for d in motif:
        octv, idx = divmod(d, n)
        out.append(f"{degs[idx]}{'+'*octv if octv>0 else ''}"
                   f"{'-'*(-octv) if octv<0 else ''}")
    return out
