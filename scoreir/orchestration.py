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
ELECTRIC = ("ep", "eg", "eb", "ro", "tqp")          # 电子组（XIV《电》）
WW_MAIN = ("pic1", "fl1", "fl2", "ob1", "ob2",
           "cl1", "cl2", "fg1", "fg2")              # 木管主体（每族一对）
STR_LIGHT = ("vn1", "va", "vc", "cb")               # 轻弦乐（去第二小提琴）
BRASS_LIGHT = ("hn1", "hn2", "hn3", "hn4", "tba")   # 圆号铺底 + 大号低音
# 独奏组：慢板的真正底色。誓师不是全乐队齐奏，是几件乐器贴着说话。
STR_SOLO = ("vn1", "va", "vc")
WW_SOLO = ("fl1", "ob1", "cl1", "fg1")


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
    if choir == "str_solo":
        return [x for x in STR_SOLO if x in have]
    if choir == "ww_solo":
        return [x for x in WW_SOLO if x in have]
    if choir == "brass_all":
        return _by_family(parts, "brass")
    if choir == "brass_light":
        return [x for x in BRASS_LIGHT if x in have]
    if choir == "rhythm":
        return [x for x in RHYTHM if x in have]
    if choir == "mallet":
        return [x for x in MALLET + KEYS if x in have]
    if choir == "elec":
        return [x for x in ELECTRIC if x in have]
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
    "Dev":      ("str_light", "ww_main", "brass_light", "timp"),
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
    # —— 编钟·华夏（双乐章，文献轮 v2 新增段名）——
    "Cluster":  ("str_all", "ww_all", "brass_light", "mallet", "timp"),
    "Echo":     ("ww_all", "str_light", "mallet", "timp"),
    "Bell":     ("str_light", "mallet", "timp"),
    "Stream":   ("str_all", "ww_all", "brass_light", "timp"),
    "Pipa":     ("str_light", "ww_main", "mallet"),
}

# ---------------------------------------------------------------------------
# 乐章专属层级：慢板必须是**低谷**
# ---------------------------------------------------------------------------
# `_TIERS` 只按段落定层级，四个乐章共用一套 —— 于是慢板也用了 21~39 个声部，
# 力度实测 0.54~0.57，和鏖战、终曲几乎一样。结果全曲的张力弧是一条平线：
# 峰值落在第 451 小节（22% 处），一条 55 分钟的交响曲从头到尾强度相同。
#
# 慢板（第二乐章 · 誓师）在戏剧上是**战前的静**：几件乐器贴着说话，音区低、
# 声部少、留白多。所以这里给它一套专属层级，键是 (乐章号, 段落名)，优先于
# `_TIERS`。这不是"减配"，是把张弛对比做出来 —— 没有低谷，高潮就不算高潮。
_TIERS_MV: dict[tuple[int, str], tuple[str, ...]] = {}

# 乐章专属层级的多 profile 作用域（v3 组织面读数的引擎修正）：
# zhan 的慢乐章低谷键 (2,"A") 曾与山河四季的第二乐章（夏·谐谑）冲突——
# 两部作品共用 (movement, section) 键位，后注册者覆盖先注册者。
# 解法：profile 按作品作用域，work_plan.build_plan(orch_profile=...) 切换。
_MV_PROFILES: dict[str, dict[tuple[int, str], tuple[str, ...]]] = {
    "default": {
        # 战无不胜：慢乐章低谷
        (2, "A"):   ("str_solo", "ww_solo", "mallet"),
        (2, "A'"):  ("str_light", "ww_solo", "mallet"),
        (2, "B"):   ("ww_solo", "str_solo"),
        (2, "A''"): ("str_all", "ww_main", "brass_light", "timp"),
        (2, "Coda"): ("str_all", "ww_all", "brass_light", "timp"),
        # 节气八阕：每阕一小编制
        (1, "li.a"): ("ww_main", "str_solo", "mallet"),
        (1, "li.b"): ("ww_main", "str_solo", "mallet"),
        (1, "li.c"): ("ww_main", "str_solo", "mallet", "timp"),
        (1, "li.d"): ("ww_main", "str_solo", "mallet"),
        (2, "jing.a"): ("ww_solo", "brass_light", "rhythm", "timp"),
        (2, "jing.b"): ("ww_solo", "brass_light", "rhythm", "timp"),
        (2, "jing.c"): ("ww_solo", "brass_light", "rhythm", "timp"),
        (2, "jing.d"): ("ww_solo", "brass_light", "timp"),
        (3, "mang.a"): ("str_light", "ww_main", "timp"),
        (3, "mang.b"): ("str_light", "ww_main", "timp"),
        (3, "mang.c"): ("str_light", "ww_main", "timp"),
        (3, "mang.d"): ("str_light", "ww_main", "timp"),
        (4, "shu.a"): ("brass_all", "rhythm", "timp"),
        (4, "shu.b"): ("brass_all", "rhythm", "timp"),
        (4, "shu.c"): ("brass_all", "rhythm", "timp"),
        (4, "shu.d"): ("brass_light", "rhythm", "timp"),
        (5, "lu.a"): ("ww_solo", "str_light", "mallet"),
        (5, "lu.b"): ("ww_solo", "str_light", "mallet"),
        (5, "lu.c"): ("ww_solo", "str_light", "mallet"),
        (5, "lu.d"): ("ww_solo", "str_light", "mallet"),
        (6, "shuang.a"): ("ww_main", "str_solo", "timp"),
        (6, "shuang.b"): ("ww_main", "str_solo", "timp"),
        (6, "shuang.c"): ("ww_main", "str_solo", "timp"),
        (6, "shuang.d"): ("ww_main", "str_solo", "timp"),
        (7, "xue.a"): ("str_solo", "ww_solo", "mallet", "timp"),
        (7, "xue.b"): ("str_solo", "ww_solo", "mallet"),
        (7, "xue.c"): ("str_solo", "ww_solo", "mallet", "timp"),
        (7, "xue.d"): ("str_solo", "ww_solo", "mallet"),
        (8, "gui.a"): ("ww_all", "str_light", "brass_light", "timp"),
        (8, "gui.b"): ("ww_all", "str_light", "brass_light", "timp"),
        (8, "gui.c"): ("ww_all", "str_light", "brass_light", "timp"),
        (8, "gui.d"): ("ww_all", "str_light", "brass_light", "timp"),
        # 承：五节范式专属层级
        (4, "guijian.a"): ("ww_solo", "str_solo", "mallet"),
        (4, "guijian.b"): ("brass_light", "rhythm", "timp"),
        (4, "guijian.c"): ("str_light", "ww_main", "timp"),
        (4, "guijian.d"): ("ww_solo", "str_solo", "mallet"),
        (1, "yuan.a"): ("str_all", "ww_main", "brass_light", "timp"),
        (1, "yuan.b"): ("str_all", "ww_main", "brass_light", "timp"),
        (1, "yuan.c"): ("str_all", "ww_main", "brass_light", "rhythm", "timp"),
        (1, "yuan.d"): ("str_all", "ww_main", "brass_light", "timp"),
        (2, "liubo.a"): ("ww_all", "str_all", "mallet", "timp"),
        (2, "liubo.b"): ("ww_all", "str_all", "brass_light", "mallet", "timp"),
        (2, "liubo.c"): ("ww_all", "str_all", "brass_light", "rhythm", "timp"),
        (2, "liubo.d"): ("ww_all", "str_all", "mallet", "timp"),
        (3, "ning.a"): ("str_light", "ww_main", "brass_light", "mallet", "timp"),
        (3, "ning.b"): ("str_light", "ww_main", "brass_light", "mallet", "timp"),
        (3, "ning.c"): ("ww_solo", "brass_light", "mallet", "timp"),
        (3, "ning.d"): ("str_light", "ww_main", "brass_light", "mallet", "timp"),
        (5, "duihua.a"): ("str_all", "ww_all", "brass_all", "timp"),
        (5, "duihua.b"): ("str_all", "ww_all", "brass_all", "rhythm", "timp"),
        (5, "duihua.c"): ("str_all", "ww_all", "brass_all", "timp"),
        (5, "duihua.d"): ("str_all", "ww_all", "brass_all", "mallet", "timp"),
        # 衍：恰空轮转式加厚（R4）
        (1, "Theme"): ("str_solo", "timp"),
        (1, "Var1"): ("str_solo", "ww_solo"),
        (1, "Var2"): ("str_light", "ww_solo", "mallet"),
        (1, "Var3"): ("str_light", "ww_main", "mallet"),
        (1, "Var4"): ("str_all", "ww_main", "brass_light", "mallet"),
        (1, "Var5"): ("str_all", "ww_all", "brass_light", "mallet", "timp"),
        (1, "Var6"): ("str_all", "ww_all", "brass_all", "rhythm", "timp"),
        (1, "Var7"): ("str_light", "ww_solo", "mallet", "timp"),
        (1, "Var8"): ("str_all", "ww_all", "brass_all", "rhythm", "mallet", "timp"),
        (1, "Finale"): ("str_all", "ww_all", "brass_all", "rhythm", "mallet", "timp"),
        # 回：赋格声部进入史
        (1, "Subject"): ("str_solo",),
        (1, "Answer"): ("str_solo",),
        (1, "CounterExp"): ("str_light", "ww_solo"),
        (1, "Episode1"): ("ww_solo", "mallet"),
        (1, "MidEntries"): ("str_all", "ww_main", "timp"),
        (1, "Stretto1"): ("str_all", "ww_main", "brass_light", "timp"),
        (1, "Episode2"): ("ww_solo", "mallet", "timp"),
        (1, "DoubleFugue"): ("str_all", "ww_all", "brass_light", "mallet", "timp"),
        (1, "StrettoFinale"): ("str_all", "ww_all", "brass_all", "rhythm", "mallet", "timp"),
        (1, "HuiCoda"): ("str_all", "ww_all", "brass_all", "rhythm", "mallet", "timp"),
        # 衡：反拱（外厚内空）
        (1, "HengA"): ("str_all", "ww_main", "brass_light", "mallet", "timp"),
        (1, "HengB"): ("ww_all", "str_light", "mallet", "timp"),
        (1, "HengC"): ("str_solo", "ww_solo"),
        (1, "HengB2"): ("ww_all", "str_light", "mallet", "timp"),
        (1, "HengA2"): ("str_all", "ww_main", "brass_light", "mallet", "timp"),
        # 点：音色旋律接力
        (1, "Relay1"): ("ww_solo", "str_solo", "mallet"),
        (1, "Cluster1"): ("str_all", "ww_main", "brass_light", "timp"),
        (1, "Relay2"): ("ww_solo", "str_solo", "mallet"),
        (1, "Line"): ("str_all", "ww_all", "brass_all", "timp"),
        (1, "Relay3"): ("ww_solo", "str_solo", "mallet"),
        (1, "Cluster2"): ("str_all", "ww_all", "brass_light", "rhythm", "timp"),
        (1, "DianCoda"): ("str_solo", "mallet"),
        # 流：相位过程（mallet 族是相位声部本体）
        (1, "LiuA"): ("str_solo", "ww_solo", "mallet", "timp"),
        (1, "LiuB"): ("str_solo", "ww_solo", "mallet", "timp"),
        (1, "LiuC"): ("str_light", "ww_solo", "mallet", "timp"),
        (1, "LiuD"): ("str_all", "ww_main", "brass_light", "mallet", "timp"),
        (1, "LiuE"): ("ww_solo", "str_solo", "mallet", "timp"),
        (1, "LiuF"): ("str_solo", "mallet", "timp"),
        # —— 辩：双协奏（独奏近场/竞奏留地基/合题全奏）——
        (1, "Rit0"): ("str_all", "ww_main", "brass_light", "timp"),
        (1, "SoloA"): ("str_solo", "ww_solo", "mallet"),
        (1, "SoloB"): ("str_solo", "ww_solo", "mallet"),
        (1, "Duel"): ("str_solo", "brass_light", "timp"),
        (1, "Rit1"): ("str_all", "ww_main", "brass_light", "timp"),
        (1, "Debate"): ("str_light", "ww_solo", "timp"),
        (1, "Union"): ("str_all", "ww_all", "brass_all", "mallet", "timp"),
        (1, "CodaDue"): ("str_all", "ww_main", "brass_light", "timp"),
        # —— 电：电子组与乐队的对话（fusion 编制）——
        (1, "PlugIn"): ("str_all", "ww_main", "brass_light", "timp", "elec"),
        (1, "ThemeE"): ("elec", "str_solo", "timp"),
        (1, "AnswerE"): ("str_all", "ww_all", "brass_light", "timp"),
        (1, "Groove"): ("elec", "str_light", "ww_main", "rhythm", "timp"),
        (1, "Noise"): ("brass_all", "str_all", "elec", "rhythm", "timp"),
        (1, "Off"): ("elec", "mallet"),
        (1, "RepriseE"): ("str_all", "ww_all", "brass_all", "elec", "timp"),
    },
    # 山河四季：四季层级（织体即季节，与 zhan 慢乐章键解耦）
    "shanhe": {
        (1, "Intro"): ("ww_main", "str_solo", "mallet", "timp"),
        (1, "Expo.P"): ("ww_all", "str_solo", "mallet"),
        (1, "Expo.TR"): ("ww_all", "str_light", "timp"),
        (1, "Expo.S"): ("ww_main", "str_solo", "mallet", "timp"),
        (1, "Dev"): ("ww_main", "str_solo", "brass_light", "timp"),
        (1, "Recap.S"): ("ww_all", "str_light", "mallet"),
        (1, "Expo.C"): ("str_all", "ww_all", "brass_light", "mallet", "timp"),
        (1, "Recap.P"): ("str_all", "ww_all", "brass_light", "timp"),
        (1, "Coda"): ("str_all", "ww_all", "brass_light", "mallet", "timp"),
        (2, "A"): ("brass_all", "rhythm", "timp"),
        (2, "B"): ("brass_light", "ww_solo", "timp"),
        (2, "A'"): ("brass_all", "rhythm", "timp"),
        (2, "Coda"): ("brass_all", "rhythm", "timp"),
        (3, "A"): ("str_light", "ww_solo", "mallet"),
        (3, "A'"): ("str_all", "ww_main", "mallet"),
        (3, "B"): ("str_solo", "mallet"),
        (3, "A''"): ("str_all", "ww_main", "brass_light", "timp"),
        (3, "Coda"): ("str_all", "ww_main", "mallet", "timp"),
        (4, "Intro"): ("mallet", "str_light", "ww_solo", "timp"),
        (4, "Chorale"): ("mallet", "str_light", "ww_solo", "timp"),
        (4, "Fugato"): ("str_all", "ww_main", "brass_light", "mallet", "timp"),
        (4, "Solo"): ("mallet", "ww_solo", "timp"),
        (4, "Chorale'"): ("str_light", "ww_all", "mallet", "timp"),
        (4, "Fugue"): ("str_all", "ww_all", "brass_light", "mallet", "timp"),
        (4, "Coda"): ("str_all", "ww_all", "brass_light", "rhythm", "timp"),
    },
}
ACTIVE_MV_PROFILE = "default"


def set_mv_profile(name: str) -> None:
    """切换乐章层级 profile（build_plan 按作品调用）。"""
    global ACTIVE_MV_PROFILE, _TIERS_MV
    if name not in _MV_PROFILES:
        raise KeyError(f"没有这个编排 profile：{name}（可选：{'、'.join(_MV_PROFILES)}）")
    ACTIVE_MV_PROFILE = name
    _TIERS_MV = _MV_PROFILES[name]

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
    # 编钟：铸钟由铜管承担簇块（庄严），回响交木管，鸣钟流水交木管
    "Cluster":  "brass",
    "Echo":     "woodwind",
    "Bell":     "strings",
    "Stream":   "woodwind",
    "Pipa":     "strings",
}


# ---------------------------------------------------------------------------
# 段落**内部**的加厚曲线
# ---------------------------------------------------------------------------
# `_TIERS` 只给「这个段落用哪几组」，粒度是整段。但一个段落动辄 100~200 小节
# （`Fugue` 207、`Coda` 151、`Dev` 138），整段一个配器 = 一百多小节同一批人在
# 响。实测就是这样：`Fugue` 全程 15 个声部、`Coda` 全程 55 个声部 —— 前者
# 薄得像室内乐，后者连续六分钟全奏，耳朵很快就钝了。
#
# 真实的配器是**在段落内部呼吸**的：随位置逐渐加层（或先撤后堆）。所以这里再
# 加一层以「段内相对位置 p∈[0,1]」为自变量的曲线，阈值是唯一的定义处。
_RAMP: dict[str, tuple[tuple[float, str], ...]] = {
    # 段落后半段才进来的组：(p 阈值, 声部组)
    "Intro":    ((0.35, "mallet"), (0.78, "timp")),
    "Expo.P":   ((0.30, "mallet"), (0.55, "timp"), (0.80, "brass_light")),
    "Expo.C":   ((0.55, "mallet"), (0.80, "rhythm")),
    "Dev":      ((0.15, "mallet"), (0.30, "rhythm"), (0.55, "ww_all"), (0.80, "brass_all")),
    "Fugato":   ((0.25, "brass_light"), (0.55, "rhythm"), (0.80, "brass_all")),
    "Fugue":    ((0.20, "brass_light"), (0.45, "rhythm"),
                 (0.70, "brass_all"), (0.88, "mallet")),
    "Recap.S":  ((0.50, "brass_all"), (0.80, "rhythm")),
    "A'":       ((0.40, "brass_all"), (0.75, "timp")),
    "A''":      ((0.50, "ww_all"), (0.80, "rhythm")),
    "B":        ((0.45, "brass_light"),),
    "Chorale":  ((0.55, "brass_light"),),
    "Chorale'": ((0.30, "brass_all"), (0.65, "rhythm"), (0.85, "timp")),
    # —— 编钟·华夏：簇块后段进 timp，回响/琵琶段不加层（呼吸）——
    "Cluster":  ((0.55, "timp"),),
    "Echo":     (),
    "Bell":     (),
    "Stream":   ((0.50, "brass_light"),),
    "Pipa":     (),
}

# 需要**留白**的段落：(起, 止, 撤掉的组)。尾声与再现主部若一路全奏到底，
# 强的段落就不再是"高潮"而是"背景"。中段撤掉重炮，末段再堆回来。
_ARCH: dict[str, tuple[float, float, str]] = {
    "Coda":    (0.28, 0.55, "brass_all"),
    "Recap.P": (0.40, 0.65, "brass_all"),
}

# 色彩轮换：薄段落里那几件色彩乐器不该整段同时响，按块换人。
# `Solo` 92 小节若始终是同一组马林巴+钟琴，色彩就退化成音色背景。
_ROTATE_COLOR: frozenset[str] = frozenset({"Intro", "B", "Solo", "Chorale"})


def _color_rotation(start_bar: int, parts) -> list[str]:
    """薄段落的色彩乐器：每 8 小节换一对（滑动窗口，不是随机）。"""
    have = {p.id for p in parts}
    pool = [x for x in MALLET + KEYS if x in have]
    if len(pool) <= 2:
        return pool
    k = (start_bar // 8) % len(pool)
    return [pool[k], pool[(k + 1) % len(pool)]]


def _first_role(parts, role: str, have: set[str]) -> str | None:
    for p in parts:
        if p.role == role and p.id not in have:
            return p.id
    return None


def active_ids(section: str, movement: int, start_bar: int, parts, *,
               has_chorus: bool = False,
               span: tuple[int, int] | None = None) -> list[str]:
    """这一块有哪些声部在响。

    * 段落层级决定声部组；谐谑乐章加锣鼓与定音鼓。
    * 合唱段的 Coda 补人声（合唱在终曲的尾声要唱）。
    * `span=(段起, 段止)` 给出段落的绝对小节范围时，再叠加**段内加厚曲线**：
      位置越靠后进来的组越多（`_RAMP`），或中段撤掉重炮（`_ARCH`）；
      不传 `span` 则退化为整段一个配器（旧行为，供旧调用方使用）。
    * 保证至少一个旋律声部和一个低音声部（否则这一块没有主题也没有地基）。
    """
    choirs = list(_TIERS_MV.get((movement, section))
                  or _TIERS.get(section, ("str_all", "ww_all", "timp")))
    if movement == 3:
        # 谐谑（鏖战）：锣鼓与定音鼓推动律动
        for c in ("rhythm", "timp"):
            if c not in choirs:
                choirs.append(c)
    if has_chorus and section in ("Chorale", "Chorale'", "Coda"):
        if "voice" not in choirs:
            choirs.append("voice")

    # —— 段内曲线：p 是这一块在段落里的相对位置 ——
    if span is not None:
        lo, hi = span
        p = (start_bar - lo) / max(1, hi - lo)
        p = 0.0 if p < 0 else 1.0 if p > 1 else p
        for thresh, c in _RAMP.get(section, ()):
            if p >= thresh and c not in choirs:
                choirs.append(c)
        arch = _ARCH.get(section)
        if arch and arch[0] <= p <= arch[1]:
            choirs = [c for c in choirs if c != arch[2]]
            # 撤掉重炮时也要撤掉锣鼓，否则留白留不住
            choirs = [c for c in choirs if c != "rhythm"]
        # 保底：撤到没有低音组时把铜管低位或低音弦补回来
        if not choirs:
            choirs = ["str_all"]

    out: list[str] = []
    seen: set[str] = set()
    for c in choirs:
        if c == "mallet" and section in _ROTATE_COLOR and span is not None:
            ids = _color_rotation(start_bar, parts)
        else:
            ids = _choir_ids(c, parts)
        for pid in ids:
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
