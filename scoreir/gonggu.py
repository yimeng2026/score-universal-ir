"""锣鼓经节奏模板 —— 打击乐声部的唯一节奏来源。

为什么要有这个模块
------------------
《战无不胜》与《金蛇狂舞》同源在**锣鼓气概**。中国锣鼓经（急急风、四击头、
水底鱼等）是一套有名字、有传承的节奏型，不是随便敲。计划层文档写了要用它们，
但生成管线里打击乐一直和其他声部一样由 LLM 写裸音高 —— 那是"有鼓的声音"
而非"有锣鼓经"。这里把锣鼓经变成代码模板，直接落到时值网格上：

* 每个模板是一串布尔位（击 / 休），长度按小节网格自适应伸缩；
* 段落决定用哪个模板（呈示用水底鱼、展开用急急风、收束用四击头）；
* 时值由网格给（唯一事实源），所以天然对齐，不依赖模型。

素材全部原创：这些是通用锣鼓经的**节奏骨架**（长短、疏密、重位），不是任何
现成旋律；落到音高时只用当前调性的主/属音（定音鼓）或固定打击位（无音高乐器），
不引用任何作品的主题。

唯一事实源
----------
`PATTERNS` 是节奏模板的唯一定义；段落→模板映射走 `pattern_for`。生成与审计
都从这里读，不各写一套。
"""

from __future__ import annotations

from fractions import Fraction

# 锣鼓经模板：每项是「击(1)/休(0)」的骨架，按网格长度循环取样。
# 骨架刻意做成 8 位（对应常见 4/4 八分网格），可伸缩到任意网格长度。
PATTERNS: dict[str, tuple[int, ...]] = {
    # 水底鱼：中速、疏密相间，一三拍重、二四拍轻 —— 呈示与行进段落。
    "水底鱼": (1, 0, 1, 1, 1, 0, 1, 0),
    # 急急风：密集连击、层层紧逼 —— 展开/鏖战/紧逼段落（螺丝结顶）。
    "急急风": (1, 1, 1, 1, 1, 1, 1, 1),
    # 四击头：四个重击、干净收束 —— 收束/再现/终止段落。
    "四击头": (1, 0, 0, 1, 0, 0, 1, 1),
    # 慢长锤：长音间隔、庄重 —— 慢板/誓师段落。
    "慢长锤": (1, 0, 0, 0, 1, 0, 0, 0),
    # 凤点头：切分、轻巧 —— 谐谑/灵动段落。
    "凤点头": (1, 0, 1, 0, 0, 1, 0, 1),
}

# 段落 → 模板。键是 work_plan 的 section 名（与 _motif_line 同源）。
_SECTION_PATTERN: dict[str, str] = {
    "Intro": "慢长锤",
    "Expo.P": "水底鱼", "Expo.TR": "急急风", "Expo.S": "水底鱼",
    "Expo.C": "急急风",
    "Dev": "急急风", "Fugato": "急急风", "Fugue": "急急风",
    "Recap.P": "水底鱼", "Recap.S": "四击头",
    "B": "凤点头", "A": "水底鱼", "A'": "凤点头", "A''": "急急风",
    "Solo": "凤点头",
    "Chorale": "慢长锤", "Chorale'": "水底鱼",
    "Coda": "四击头",
    # 慢板乐章的段落名（symphony-slow 用 B/A' 等，上面已覆盖）
}

_DEFAULT_PATTERN = "水底鱼"


def pattern_for(section: str) -> str:
    """段落名 → 锣鼓经模板名。查不到用默认值，不抛错（生成不能因命名中断）。"""
    return _SECTION_PATTERN.get(section, _DEFAULT_PATTERN)


def hits_for(section: str, slots: int) -> list[bool]:
    """取一段落在一个小节内的击/休序列，长度 = slots（按模板循环取样）。"""
    pat = PATTERNS[pattern_for(section)]
    n = len(pat)
    return [bool(pat[i % n]) for i in range(slots)]


def gonggu_drafter(block, part, grid: list[Fraction], *, pitch: str = "C4",
                   pitches: list[str] | None = None) -> str:
    """返回一段打击乐的谱面文本（每小节 = 网格上的击/休 + 小节线）。

    `pitch` 是无音高乐器的击打位标记；对**有音高**的打击乐（定音鼓、钟琴、木琴、
    管钟、颤音琴、马林巴）调用方应传 `pitches`（每小节一个音，来自当前和弦）——
    第一版统一塞 C4，于是钟琴在 A 大调和弦上敲出 C♮，跨声部判据当场报「同一个 C
    给了两个升降」。有音高的乐器敲什么音是它自己的事，不能由「无音高乐器」的默认值决定。
    时值一律来自 `grid`，不引入任何新时值 —— 与 conform 的对齐前提一致。
    """
    from .gen_orch import _fmt

    slots = len(grid)
    out: list[str] = []
    for b in range(block.bars):
        # 每小节用第 b 个模板相位错位，避免整段机械重复（锣鼓的"加花"）
        pat = PATTERNS[pattern_for(block.section)]
        phase = b % len(pat)
        head = pitch
        if pitches:
            head = pitches[b] if b < len(pitches) and pitches[b] else pitch
        for i, d in enumerate(grid):
            hit = bool(pat[(phase + i) % len(pat)])
            out.append(f"{head if hit else 'R'} d={_fmt(d)}")
        out.append("|")
    return "\n".join(out) + "\n"
