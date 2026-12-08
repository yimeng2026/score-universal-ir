"""两档方案：普通用户 / 改造后用户。

要求是「同一个项目，两种人用，各有各的方案」，所以这里不是开关两个功能，而是两份
**契约**：谁用、要什么依赖、能保证什么、花多少钱。写死成数据，是因为这些差异一旦
藏在 if 里，文档就会和代码走散 —— 用户看到的"支持"和实际跑的路径会是两回事。

两条路共用一个判定器（`audit` + 测试），这是刻意的：
增量能力可以叠加，判据不能分叉。否则「进阶模式」跑出来的东西只好看，不好验。
"""

from __future__ import annotations

from dataclasses import dataclass

from . import llm


@dataclass(frozen=True)
class Profile:
    key: str
    name: str
    who: str
    needs: str
    determinism: str
    proposer: str
    fill: str
    gates: tuple[str, ...]
    cost: str

    def as_dict(self) -> dict:
        return {"key": self.key, "name": self.name, "who": self.who,
                "needs": self.needs, "determinism": self.determinism,
                "proposer": self.proposer, "fill": self.fill,
                "gates": list(self.gates), "cost": self.cost}


PLAIN = Profile(
    key="plain",
    name="普通用户",
    who="只想把谱子做出来、不想申请任何账号的人",
    needs="Python 3.10+；零第三方依赖、零网络、零密钥",
    determinism="字节级可复现：同一份输入永远得到同一份 SVG/PDF，可进 CI 做断言",
    proposer="demo（确定性占位提案，用来跑通链路）",
    fill="确定性填充 / 人工提供块",
    gates=("281 项测试", "audit 零硬缺陷", "PDF 对象图自检", "页数与分页承诺不变"),
    cost="0 元，离线可用",
)

ENHANCED = Profile(
    key="enhanced",
    name="改造后用户",
    who="愿意接一个 OpenAI 兼容端点（自带密钥）的人",
    needs="一份密钥：~/.scoreir/keys.json 或 SCOREIR_LLM_KEYS；需要出网",
    determinism="不保证逐字节复现；保证**可判** —— 每次产出都过同一套 audit 与测试，不达标即回滚",
    proposer="llm（模型提案 + 强制预言，审计判决）",
    fill="llm（骨架块并行填充，块间独立所以能真并行）",
    gates=("plain 的全部闸门", "预言命中率统计", "越界/贴边/重复/边际四道提案闸",
           "密钥失效即降级，不空转"),
    cost="按 token 计费；轮数、token、超时都有硬上限",
)

ALL: tuple[Profile, ...] = (PLAIN, ENHANCED)


def get(name: str) -> Profile:
    for p in ALL:
        if p.key == name:
            return p
    raise KeyError(f"没有这个方案：{name}（可选：{'、'.join(p.key for p in ALL)}）")


def resolve(name: str, *, cfg: llm.Config | None = None) -> tuple[Profile, list[str]]:
    """把「用户想要哪档」变成「实际能跑哪档」，并把降级原因说清楚。

    返回第二条是为了让调用方必须处理它 —— 静默降级是最坏的一种：
    用户以为在用模型，其实在跑占位提案，两边都以为自己没问题。
    """
    want = get(name)
    notes: list[str] = []
    if want.key == "enhanced":
        cfg = cfg or llm.load_config()
        if not cfg.ready:
            return PLAIN, [
                "要的是进阶方案，但找不到密钥（~/.scoreir/keys.json 或 SCOREIR_LLM_KEYS）",
                "已降级为普通方案：所有产出仍然过同一套判定器，只是提案来自确定性占位器",
            ]
        notes.append(f"密钥 {len(cfg.keys)} 把 · 端点 {cfg.base_url} · 模型 {cfg.model}")
    return want, notes


def describe() -> str:
    """给 CLI 用的一张对照表。"""
    lines = []
    for p in ALL:
        lines.append(f"[{p.key}] {p.name} —— {p.who}")
        for label, value in (("依赖", p.needs), ("可复现", p.determinism),
                             ("提案", p.proposer), ("填充", p.fill),
                             ("闸门", " / ".join(p.gates)), ("成本", p.cost)):
            lines.append(f"    {label}：{value}")
        lines.append("")
    lines.append("两条路共用同一个判定器（audit + 测试）。增量能力可以叠加，判据不能分叉。")
    return "\n".join(lines)
