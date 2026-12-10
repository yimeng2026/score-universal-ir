"""步骤级难度路由（Step-Level Switching Head 的音乐等价物）。

论文的"核心创新"是一颗**步骤级语言切换头**：在每个推理步的边界，读当前隐状态，
预测"下一步该用哪种视角思考"——难步走低熵的严格路径，表述步走语汇化路径，
而不是把同一套流程套在所有步上。本项目的"步"= 一个 `Block`（8 小节一块）。
它把这条思想落成一个**读块特征、输出适配器视图组合**的路由器：

* 难步（展开、赋格、再现、尾声、高潮、合唱进入）→ 严格/对位/离调类适配器，
  并把验证门槛 `strictness` 调高（宁可多触发共识/修复，也不放过"一致地平庸"）。
* 表述步（主题、独奏、慢板、三声中部）→ 语汇化、歌唱类适配器。
* 连接步（引子、过渡、收束）→ 支撑/固定音型类适配器。

诚实边界（论文）：路由的价值在**让视图真正多样**——若所有候选同出一辙，投票只是
自我确认。所以 `views()` 刻意跨"不同主题细胞 / 不同力度策略 / 不同和声推进"取样，
并留 `policy` 表给 `evolve.py` 依实测重标定（论文："语言路由表具有时效性，需随基座
版本定期重标定"——这里随审计语料/适配器变化重标定）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import adapters as A


# ---------------------------------------------------------------- 难度分类

# 蓝图段名 → 难度类。判定的是**结构风险**：这些位置要么需要可验证的对位/调性推进，
# 要么是记忆的落点（主题/合唱进入），错了最显眼。
_HARD: frozenset[str] = frozenset({
    "Dev", "Development", "Fugato", "Fugue", "Recap.P", "Recap.S", "Recap", "Coda",
})
# 连接/支撑步：稳定优先，允许同节奏、允许不铺满。
_CONNECTIVE: frozenset[str] = frozenset({
    "Intro", "Expo.TR", "Transition", "Expo.C", "Closing", "Retrans",
})


def difficulty(block) -> str:
    sec = getattr(block, "section", "") or ""
    if sec in _HARD:
        return "hard"
    if sec in _CONNECTIVE:
        return "connective"
    # 慢板乐章（index 2）的抒情段更软；其余按 mid
    if getattr(block, "movement", 0) == 2:
        return "soft"
    return "mid"


def role_hint(part, *, lead: bool = False) -> str:
    """PartPlan → 适配器词汇表里的角色标签（与 `adapters.role_fit` 对齐）。"""
    fam = (getattr(part, "family", "") or "").lower()
    role = (getattr(part, "role", "") or "").lower()
    if "voice" in fam or role == "choir":
        return "choir"
    if "brass" in fam:
        return "brass"
    if role == "bass" or "bass" in fam:
        return "bass"
    if fam in ("percussion", "keyboard") or role == "color":
        return "color"
    if role in ("harmony", "pad"):
        return "harmony"
    if role == "melody" or lead:
        return "melody"
    return role or "melody"


# ---------------------------------------------------------------- 策略表
# (difficulty, role_hint) → 候选适配器名（按优先级排；views() 会截断到 K 并去重）。
# 每一行内部保证"跨主题/跨处理"的多样性。留空的角色用同难度的通用行兜底。

_POOL: dict[tuple[str, str], list[str]] = {
    # —— 难步 ——
    ("hard", "melody"): ["fugato", "victory", "martial"],
    ("hard", "brass"):  ["brass", "modulate", "herald"],
    ("hard", "harmony"): ["modulate", "pad", "fugato"],
    ("hard", "bass"):   ["bassline", "ostinato", "percussion"],
    ("hard", "color"):  ["modulate", "ostinato", "percussion"],
    ("hard", "choir"):  ["choir", "victory", "herald"],
    # —— 中步：主题呈示、谐谑、圣咏 ——
    ("mid", "melody"):  ["martial", "victory", "herald"],
    ("mid", "brass"):   ["brass", "herald", "martial"],
    ("mid", "harmony"): ["pad", "ostinato", "modulate"],
    ("mid", "bass"):    ["bassline", "ostinato", "pad"],
    ("mid", "color"):   ["ostinato", "percussion", "pad"],
    ("mid", "choir"):   ["choir", "victory", "pad"],
    # —— 表述步（慢板）——
    ("soft", "melody"): ["victory", "herald", "martial"],
    ("soft", "brass"):  ["herald", "pad", "brass"],
    ("soft", "harmony"): ["pad", "bassline", "ostinato"],
    ("soft", "bass"):   ["bassline", "pad", "ostinato"],
    ("soft", "color"):  ["ostinato", "pad", "percussion"],
    ("soft", "choir"):  ["choir", "victory", "pad"],
    # —— 连接步：低音/固定音型/垫，稳定 ——
    ("connective", "melody"): ["herald", "victory", "pad"],
    ("connective", "harmony"): ["pad", "ostinato", "bassline"],
    ("connective", "color"):  ["ostinato", "percussion", "pad"],
}


@dataclass
class RoutePolicy:
    """可重标定的路由表。`weights` 让 `evolve.py` 记录"某路由实测涨不涨分"，
    在候选排序时加权；缺省全 1.0（纯 `policy` 表）。"""

    pool: dict[tuple[str, str], list[str]] = field(default_factory=lambda: dict(_POOL))
    weights: dict[str, float] = field(default_factory=dict)   # key="diff|role|adapter"
    k: int = 3
    strictness: dict[str, float] = field(default_factory=lambda: {
        "hard": 0.72, "mid": 0.60, "soft": 0.50, "connective": 0.45})

    def views(self, block, part, *, lead: bool = False, k: int | None = None) -> list[str]:
        d = difficulty(block)
        r = role_hint(part, lead=lead)
        names = self.pool.get((d, r)) or self.pool.get(("mid", r)) \
            or _POOL[("mid", "melody")]
        # 依 evolve 学到的权重排序（默认顺序不变）
        scored = sorted(
            enumerate(names),
            key=lambda t: -self.weights.get(f"{d}|{r}|{t[1]}", 1.0))
        return [nm for _, nm in scored][: (k or self.k)]

    def gate(self, block) -> float:
        return self.strictness.get(difficulty(block), 0.60)

    def observe(self, block, part, adapter: str, reward: float, *,
                lead: bool = False, lr: float = 0.1) -> None:
        """把一次"用某适配器产出拿到某分数"写回权重（策略统计更新）。"""
        key = f"{difficulty(block)}|{role_hint(part, lead=lead)}|{adapter}"
        prev = self.weights.get(key, 1.0)
        self.weights[key] = round(prev + lr * (reward - prev), 4)

    def to_dict(self) -> dict:
        return {"k": self.k, "strictness": self.strictness,
                "weights": self.weights,
                "pool": {f"{d}|{r}": v for (d, r), v in self.pool.items()}}

    @classmethod
    def from_dict(cls, data: dict) -> "RoutePolicy":
        p = cls(k=data.get("k", 3),
                strictness=data.get("strictness", dict(cls().strictness)),
                weights=data.get("weights", {}))
        if "pool" in data:
            p.pool = {}
            for kstr, v in data["pool"].items():
                d, r = kstr.split("|", 1)
                p.pool[(d, r)] = v
        return p


DEFAULT = RoutePolicy()
