"""配器层：声部疏密与主题接力（唯一事实源）。

问题
----
此前 `Block.active` 几乎是恒定的全集 —— 55 个声部每个块都响。结果谱面
"豪华"但听起来糊成一团：没有「弦乐独白 → 木管对答 → 全奏爆发」的层次，
也没有主题在声部组之间的接力。真正的交响乐配器是**有呼吸的**：不同段落
用不同规模的乐队，主题在不同音色的声部组之间传递。

本模块做两件事
--------------
1. **疏密（active）**：按曲式段落决定这一块哪些声部组在响。慢板去掉铜管、
   谐谑加入锣鼓、合唱段收薄乐队（否则人声被淹没）、展开部逐步加厚。
2. **接力（lead_choir / is_lead）**：按段落决定这一块哪个声部组承担主题，
   主题据此在弦乐→木管→铜管→全奏之间传递，而不是每个声部各写各的。

唯一事实源
----------
`_TIERS`（段落→声部组）与 `_LEAD`（段落→领奏组）是唯一定义；生成
（work_plan.build_plan、llm_drafter.build_prompt）都从这里读，不各写一套。

只依赖 `instruments`，不依赖 work_plan —— 从而被 work_plan 与 llm_drafter
共用而不产生循环 import。
"""

from __future__ import annotations

# 声部组的成员：按 part id 显式列（比按 family 更精确，能挑出"主奏"与"色彩"）
RHYTHM = ("sd", "bd", "cym", "tri", "tam")          # 无音高节奏打击
MALLET = ("glock", "xylo", "tb", "vib", "mar")       # 有音高色彩打击
KEYS = ("hp", "cel")                                # 竖琴、钢片琴
WW_MAIN = ("pic1", "fl1", "fl2", "ob1", "ob2",
           "cl1", "cl2", "fg1", "fg2")              # 木管主体（每族一对）
STR_LIGHT = ("vn1", "va", "vc", "cb")               # 轻弦乐（去第二小提琴）
BRASS_LIGHT = ("hn1", "hn2", "hn3", "hn4", "tba")   # 圆号铺底 + 大号低音


def _by_family(parts, fam: str) -> list[str]:
    return [p.id for p in parts if p.family == fam]


def _choir_ids(choir: str, parts) -> list[str]:
    """把一个声部组名解析成 part id 列表（只保留编制里真有的）。"""
    have = {p.id for p in parts}
    if choir == "ww_all":
        return _by_family(parts, "woodwind")
    if choir == "ww_main":
        return [x for x in WW_MAIN if x in have]
    if choir == "str_all":
        return _by_family(parts, "strings")
    if choir == "str_light":
        return [x for x in STR_LIGHT if x in have]
    if choir == "brass_all":
        return _by_family(parts, "brass")
    if choir == "brass_light":
        return [x for x in BRASS_LIGHT if x in have]
    if choir == "rhythm":
        return [x for x in RHYTHM if x in have]
    if choir == "mallet":
        return [x for x in MALLET + KEYS if x in have]
    if choir == "timp":
        return ["timp"] if "timp" in have else []
    if choir == "voice":
        return _by_family(parts, "voice")
    return []


# 段落 → 声部组层级。刻意让不同段落规模不同，形成配器呼吸。
_TIERS: dict[str, tuple[str, ...]] = {
    "Intro":    ("str_light", "timp", "mallet"),
    "Expo.P":   ("str_all", "ww_main", "timp", "rhythm"),
    "Expo.TR":  ("ww_main", "str_all", "timp"),
    "Expo.S":   ("ww_all", "str_light", "mallet"),
    "Expo.C":   ("str_all", "ww_all", "brass_all", "rhythm", "timp"),
    "Dev":      ("str_all", "ww_all", "brass_light", "timp", "rhythm"),
    "Fugue":    ("ww_main", "str_all", "timp"),
    "Fugato":   ("ww_main", "str_all", "brass_light"),
    "Recap.P":  ("str_all", "ww_all", "brass_all", "rhythm", "timp"),
    "Recap.S":  ("ww_all", "str_all", "brass_light"),
    "Coda":     ("str_all", "ww_all", "brass_all", "rhythm", "mallet", "timp"),
    "A":        ("str_all", "ww_main", "mallet"),
    "A'":       ("str_all", "ww_all", "brass_light"),
    "A''":      ("str_all", "ww_all", "brass_all", "timp"),
    "B":        ("ww_all", "str_light", "mallet"),
    "Solo":     ("str_light", "mallet"),
    "Chorale":  ("voice", "str_all", "ww_main", "brass_light"),
    "Chorale'": ("voice", "str_all", "ww_all", "brass_light"),
}

# 段落 → 领奏组（主题由谁承担）。"tutti" 表示所有旋律声部齐奏主题。
_LEAD: dict[str, str] = {
    "Intro":    "strings",
    "Expo.P":   "strings",
    "Expo.TR":  "woodwind",
    "Expo.S":   "woodwind",
    "Expo.C":   "brass",
    "Fugue":    "woodwind",
    "Fugato":   "woodwind",
    "Recap.P":  "tutti",
    "Recap.S":  "woodwind",
    "Coda":     "tutti",
    "A":        "strings",
    "A'":       "woodwind",
    "A''":      "tutti",
    "B":        "woodwind",
    "Solo":     "strings",
    "Chorale":  "voice",
    "Chorale'": "voice",
}


def _first_role(parts, role: str, have: set[str]) -> str | None:
    for p in parts:
        if p.role == role and p.id not in have:
            return p.id
    return None


def active_ids(section: str, movement: int, start_bar: int, parts, *,
               has_chorus: bool = False) -> list[str]:
    """这一块有哪些声部在响。

    * 段落层级决定声部组；谐谑乐章加锣鼓与定音鼓。
    * 合唱段的 Coda 补人声（合唱在终曲的尾声要唱）。
    * 保证至少一个旋律声部和一个低音声部（否则这一块没有主题也没有地基）。
    """
    choirs = list(_TIERS.get(section, ("str_all", "ww_all", "timp")))
    if movement == 3:
        # 谐谑（鏖战）：锣鼓与定音鼓推动律动
        for c in ("rhythm", "timp"):
            if c not in choirs:
                choirs.append(c)
    if has_chorus and section in ("Chorale", "Chorale'", "Coda"):
        if "voice" not in choirs:
            choirs.append("voice")

    out: list[str] = []
    seen: set[str] = set()
    for c in choirs:
        for pid in _choir_ids(c, parts):
            if pid not in seen:
                seen.add(pid)
                out.append(pid)

    # 保底：旋律 + 低音。缺了就从编制里补一个（只补，不删）。
    if not any(p.id in seen and p.role in ("melody", "tutti") for p in parts):
        add = _first_role(parts, "melody", seen)
        if add:
            out.append(add)
            seen.add(add)
    if not any(p.id in seen and p.role == "bass" for p in parts):
        add = _first_role(parts, "bass", seen)
        if add:
            out.append(add)
            seen.add(add)
    return out


def lead_choir(section: str, movement: int, start_bar: int) -> str:
    """这一块的主题由哪个声部组承担。展开部按块轮转（弦乐→木管→铜管）。"""
    if section == "Dev":
        return ("strings", "woodwind", "brass")[(start_bar // 8) % 3]
    return _LEAD.get(section, "tutti")


def _family_of(part) -> str:
    """声部组的 family；PartPlan.family 为空时从乐器表兜底解析。"""
    fam = getattr(part, "family", "") or ""
    if fam:
        return fam
    from . import instruments as I
    inst = I.BY_KEY.get(getattr(part, "instrument", ""))
    return inst.family if inst else ""


def is_lead(section: str, movement: int, start_bar: int, part) -> bool:
    """这个声部在这一块是否承担主题（决定动机与领奏/伴奏指令）。"""
    if part.role not in ("melody", "tutti"):
        return False
    lead = lead_choir(section, movement, start_bar)
    if lead == "tutti":
        return True
    if lead == "voice":
        return _family_of(part) == "voice"
    return _family_of(part) == lead
