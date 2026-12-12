"""曲类档位：不同篇幅 / 内容 / 风格 / 种类的乐谱，各有各的结构与尺子。

为什么需要这一层
----------------
到 v2.9 为止，语料有 11 种谱式，但**结构只有一套**：四部自创作品全是 3/4、
rh/lh、小调夜曲，全部拿「调性弧 + 黄金分割单顶点 + 动机覆盖率 ≥90% + 密度 ≥1.5
+ 交叉关系」这一把尺子量。这把尺子量夜曲是对的，量别的就是前几轮反复踩的坑
——**判据算错对象，比判据算错数更危险**：

  * 音阶练习曲靠「下行二度」能把动机覆盖率刷到满分；
  * 赋格有多个高点、主题在属调反复进入，按「单顶点」判全是缺陷；
  * 布鲁斯的 ♭3 与 ♮3 同时响是蓝调音，不是交叉关系；
  * 纽姆谱没有小节，「密度 ≥1.5 处/小节」这句话本身没有意义。

所以这里不做「一个更通用的判据」，而是把**结构契约**显式写下来：一个档位声明
它是什么（四维）、长什么样（段落蓝图）、以及**用它自己的哪几条判据**。

两条纪律
--------
1. **判据默认全关。** 档位必须逐条显式启用，没有「继承夜曲默认值」这回事。
   这样新增一种乐谱时，不写 checks 就不会被旧尺子偷偷量一遍。
2. **蓝图是配方，不是描述。** 只有谱面自己声明 `# form-spec:` 时才严格核对段落；
   靠自动推断认出来的谱面只跑通用判据，并明确说出「未声明，跳过蓝图核对」。
   不声明就不该被配方审判 —— 这和「没有密钥不许静默降级」是同一条规矩。

四维
----
    Scale   篇幅    miniature ≤16 / short 17–48 / medium 49–120 / long 121–240 / cyclic >240
    Genre   内容    夜曲 / 创意曲 / 赋格 / 变奏曲 / 练习曲 / 布鲁斯 / 众赞歌 / 圣咏 / 曲牌 / 套曲 …
    Style   风格    共性写作 / 巴洛克 / 浪漫 / 爵士蓝调 / 五声 / 中古调式 / 图形谱 …
    Medium  种类    大谱表 / 单谱表 / 多声部 / 通奏低音 / TAB / 简谱 / 工尺 / 纽姆 / 锣鼓经 / 图形 …
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

# ---------------------------------------------------------------- 四维词表

SCALE_RANGES: dict[str, tuple[int, int]] = {
    "miniature": (1, 16),
    "short": (17, 48),
    "medium": (49, 120),
    "long": (121, 240),
    "cyclic": (241, 100_000),
}

GENRES: frozenset[str] = frozenset({
    "character-piece", "invention", "fugue", "variation", "etude",
    "blues", "chorale", "plainchant", "qupai", "suite", "symphony",
    "generic",
})
STYLES: frozenset[str] = frozenset({
    "common-practice", "baroque", "romantic", "jazz-blues",
    "pentatonic", "modal", "modern-graphic", "generic",
})
MEDIA: frozenset[str] = frozenset({
    "grand-staff", "single-staff", "polyphonic", "figured-bass",
    "tab", "jianpu", "gongche", "gonggu", "neume", "graphic",
    "orchestral", "choral-orchestral", "generic",
})

# 结构判据全集。**默认全关**，档位只写自己要开的那几条。
# 具体判定在 structure.py；这张表是「测量覆盖」的分母，写死，不从结果推。
CHECK_CODES: tuple[str, ...] = (
    "semantic",            # 语义审计 12 条（可按 code 单独关掉）
    "scale_in_range",      # 小节数落在本档篇幅区间
    "blueprint",           # 段落序列与蓝图配方逐段相符
    "voices_match",        # 声部配置与本档编制相符
    "density",             # 事件密度 ≥ 阈值
    "single_climax",       # 全曲最高音只出现一次且落在黄金窗口
    "tonal_arc",           # 转调段之间必须有共同音，不许硬切
    "motif_coverage",      # 动机覆盖率 ≥ 阈值（练习曲 / 圣咏 / 布鲁斯关闭）
    "theme_entries",       # 主题进入次数 + 答题在属调
    "variation_bass",      # 各变奏段低音骨架与主题一致
    "harmonic_grid",       # 逐小节和声方格固定
    "figure_persistence",  # 同一节奏型贯穿（练习曲）
    "text_phrase",         # 换气点落在歌词句读
    "cross_relation",      # 交叉关系（爵士 / 五声 / 中古调式关闭）
    "register_range",      # 音域符合编制
    "cadence",             # 段落末尾落主和弦
    "pedal_phrase",        # 踏板按乐句换、不跨段落边界（只在写了踏板时判）
    "ornament_style",      # 装饰音种类符合体裁；用了就得对，没用不扣分
    # ---- 管弦乐 / 交响曲（判定在 structure_orch.py）----
    "orchestral_forces",   # 编制下限：分谱数与各家族件数
    "movement_forces",     # 每乐章实际发声声部下限（小编制套曲档口）
    "movement_tonal_arc",  # 乐章级调性弧：四个乐章不能同调，末乐章回主调
    "movement_balance",    # 乐章篇幅比例
    "chorus_forces",       # 合唱终曲必须有合唱声部与歌词
    # ---- 作品级质量判据（quality.py；v5→v7 创作评审教训的制度化）----
    "quality.silence_streak",       # 连续全休止超限（留白须显式声明）
    "quality.dynamics_variety",     # 力度记号种类过少（机械动力学）
    "quality.register_utilization", # 声部音域利用过低（块状同度）
    "quality.register_collision",   # 跨族音区遮蔽（Piston 听觉遮蔽）
    "quality.timbre_stagnation",    # 主导音色停滞（Rimsky 音色轮换）
    "quality.parallel_fifths_octaves", # 平行五八度（对位第一戒）
    "quality.phrase_continuation",     # 乐句接续（重启率：接缝 vs 气口）
)


def _checks(**kw) -> dict[str, dict]:
    """把「只写要开的那几条」展开成完整判据表，其余一律 off。"""
    # quality.* 判据默认 warn（v5→v7 创作评审教训制度化）；档位可显式覆盖。
    # 其余判据维持旧行为：默认 off，由档位显式启用。
    out: dict[str, dict] = {
        c: {"level": ("warn" if c.startswith("quality.") else "off")}
        for c in CHECK_CODES}

    for code, cfg in kw.items():
        if code not in out:
            raise KeyError(f"未知结构判据：{code}")
        out[code] = {"level": cfg} if isinstance(cfg, str) else dict(cfg)
        out[code].setdefault("level", "hard")
    return out


# ---------------------------------------------------------------- 蓝图

@dataclass(frozen=True)
class Blueprint:
    """一段配方。weight 是相对权重，不是固定小节数 —— 同一档位可以写 24 小节也可以写 212。

    role           结构角色（theme / answer / episode / variation / figure / text / coda …）
    key_relation   相对主调的关系，非空表示「这里要转调」，tonal_arc 只查这些边界
    texture        织体提示，给人看也给生成器用
    """

    label: str
    weight: float
    role: str = "statement"
    key_relation: str = ""
    texture: str = ""


def _bp(*rows: tuple) -> tuple[Blueprint, ...]:
    return tuple(Blueprint(*r) for r in rows)


@dataclass(frozen=True)
class Planned:
    """按总小节数摊出来的实际段落。start / end 是 0 起闭区间。"""

    label: str
    bars: int
    start: int
    end: int
    role: str
    key_relation: str
    texture: str

    def as_dict(self) -> dict:
        return {"label": self.label, "bars": self.bars, "start": self.start,
                "end": self.end, "role": self.role,
                "keyRelation": self.key_relation, "texture": self.texture}


# ---------------------------------------------------------------- 档位契约

@dataclass(frozen=True)
class FormSpec:
    key: str
    name: str
    scale: str
    genre: str
    style: str
    medium: str
    blueprint: tuple[Blueprint, ...]
    checks: dict[str, dict]
    voices: tuple[str, ...] = ("rh", "lh")
    time: str = "3/4"
    description: str = ""
    movements: tuple[str, ...] = ()       # 套曲：各乐章引用的档位 key
    note: str = ""                        # 为什么这套判据，写给人看

    @property
    def bar_range(self) -> tuple[int, int]:
        return SCALE_RANGES[self.scale]

    @property
    def weight(self) -> float:
        return sum(b.weight for b in self.blueprint)

    def enabled(self) -> list[str]:
        return [c for c in CHECK_CODES if self.checks[c]["level"] != "off"]

    def level(self, code: str) -> str:
        if code in self.checks:
            return self.checks[code]["level"]
        # 作品级质量判据（quality.*）默认开启为 warn：这是 v5→v7 创作评审
        # 教训的制度化——任何档位不显式关闭即受审计；需要豁免时在档位
        # checks 里显式写 {"level": "off"}（例如已声明留白的档位）。
        if code.startswith("quality."):
            return "warn"
        return "off"

    def param(self, code: str, key: str, default=None):
        return self.checks.get(code, {}).get(key, default)

    def sections(self, total_bars: int) -> list[Planned]:
        """按权重把 total_bars 摊到各段，用最大余数法保证总和精确。

        余数补给权重最大的段（长段多一两小节听不出来，短段多两小节会变形）。
        这一步是纯确定性的，同一档位 + 同一总长永远得到同一张配方。
        """
        if not self.blueprint or total_bars < len(self.blueprint):
            return []
        w = self.weight
        raw = [total_bars * b.weight / w for b in self.blueprint]
        base = [int(x) for x in raw]
        out = [max(1, n) for n in base]
        # 先把「至少一小节」的补足扣回来，再按小数部分从大到小派发余数
        while sum(out) > total_bars:
            # **只能从还有余量的段里扣**。第一版直接 `argmax(out[j] - raw[j])`：
            # 超出最多的是权重最小的段（out=1 而 raw=0.27，差 0.73），一扣就归零 ——
            # 9 段蓝图配 9 小节，于是有一段的 bars 是 0。
            cands = [j for j in range(len(out)) if out[j] > 1]
            if not cands:
                break               # 段数比小节数还多：无解，交给 blueprint 判据报
            i = max(cands, key=lambda j: out[j] - raw[j])
            out[i] -= 1
        rest = total_bars - sum(out)
        order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - int(raw[i])), -raw[i]))
        for i in order[:rest]:
            out[i] += 1
        sections: list[Planned] = []
        cur = 0
        for b, n in zip(self.blueprint, out):
            sections.append(Planned(b.label, n, cur, cur + n - 1,
                                    b.role, b.key_relation, b.texture))
            cur += n
        return sections

    def as_dict(self) -> dict:
        return {"key": self.key, "name": self.name, "scale": self.scale,
                "genre": self.genre, "style": self.style, "medium": self.medium,
                "barRange": list(self.bar_range), "voices": list(self.voices),
                "time": self.time, "enabledChecks": self.enabled(),
                "blueprint": [{"label": b.label, "weight": b.weight,
                               "role": b.role, "keyRelation": b.key_relation,
                               "texture": b.texture} for b in self.blueprint],
                "movements": list(self.movements),
                "description": self.description, "note": self.note}


# ---------------------------------------------------------------- 内置档位

NOCTURNE_LONG = FormSpec(
    key="nocturne-long", name="长篇夜曲 / 特性小品",
    scale="long", genre="character-piece", style="romantic", medium="grand-staff",
    blueprint=_bp(
        ("Prelude", 4, "intro", "tonic", "drone"),
        ("Prelude'", 10, "intro", "tonic", "hush"),
        ("A", 20, "statement", "tonic", "nocturne"),
        ("A'", 16, "statement", "tonic", "wide"),
        ("T", 8, "transition", "relative", "deep"),
        ("B", 20, "statement", "relative", "chorale"),
        ("B'", 14, "development", "subdominant", "waves"),
        ("E", 14, "episode", "", "bell"),
        ("D1", 24, "development", "dominant-pedal", "surge"),
        ("D2", 18, "development", "dominant-pedal", "octaves"),
        ("A''", 20, "recap", "tonic", "deep"),
        ("B''", 14, "recap", "parallel", "chorale"),
        ("Coda", 8, "coda", "tonic", "hush"),
        ("Coda'", 8, "coda", "tonic", "bell"),
        ("Coda''", 8, "coda", "tonic", "nocturne"),
        ("Coda'''", 6, "coda", "parallel", "finale"),
    ),
    checks=_checks(
        semantic="hard",
        scale_in_range="hard", blueprint="hard", voices_match="hard",
        density={"level": "hard", "min": 1.5},
        single_climax={"level": "hard", "window": (0.55, 0.72), "max_events": 4},
        tonal_arc="warn", motif_coverage={"level": "hard", "min": 0.90},
        cross_relation="hard", register_range={"level": "warn", "lo": 28, "hi": 96},
        pedal_phrase="hard",
        ornament_style={"level": "hard", "allowed": (
            "grace", "app", "trill", "tr", "mordent", "mordent-lower",
            "turn", "arpeggio")},
    ),
    description="《长庚》212 小节的配方：十六段、调性弧、唯一顶点落在 66%。",
    note="单顶点只对「一条旋律线拱起来」的主题性长篇成立；赋格与布鲁斯不适用。",
)

NOCTURNE_MEDIUM = FormSpec(
    key="nocturne-medium", name="中型夜曲 / 特性小品",
    scale="medium", genre="character-piece", style="romantic", medium="grand-staff",
    blueprint=_bp(
        ("Intro", 2, "intro", "tonic"), ("Intro'", 4, "intro", "tonic"),
        ("A", 12, "statement", "tonic"), ("A'", 8, "statement", "tonic"),
        ("T", 4, "transition", "relative"), ("B", 12, "statement", "relative"),
        ("B'", 10, "development", "subdominant"), ("P", 6, "episode", ""),
        ("P'", 6, "episode", ""), ("A''", 12, "recap", "tonic"),
        ("Coda", 16, "coda", "parallel"),
    ),
    checks=_checks(
        semantic="hard", scale_in_range="hard", blueprint="hard", voices_match="hard",
        density={"level": "hard", "min": 1.5},
        single_climax={"level": "hard", "window": (0.55, 0.72), "max_events": 4},
        motif_coverage={"level": "hard", "min": 0.90},
        cross_relation="hard", register_range={"level": "warn", "lo": 28, "hi": 96},
        pedal_phrase="hard",
        ornament_style={"level": "hard", "allowed": (
            "grace", "app", "trill", "tr", "mordent", "mordent-lower",
            "turn", "arpeggio")},
    ),
    description="《夜航》92 小节的配方；同档位也覆盖 50 / 77 小节的《琉璃夜》《十二月的雨》。",
    note="未声明 form-spec 的旧谱靠自动推断落到这一档，只跑通用判据，不核对蓝图。",
)

INVENTION = FormSpec(
    key="invention", name="二部创意曲",
    scale="short", genre="invention", style="baroque", medium="polyphonic",
    time="4/4",
    blueprint=_bp(
        ("Exposition", 4, "theme", "tonic", "subject"),
        ("Answer", 4, "answer", "dominant", "subject"),
        ("Episode1", 4, "episode", "", "sequence"),
        ("Statement", 4, "theme", "dominant", "subject"),
        ("Episode2", 4, "episode", "", "sequence"),
        ("Stretto", 2, "stretto", "tonic", "overlap"),
        ("Coda", 2, "coda", "tonic", "cadence"),
    ),
    checks=_checks(
        semantic="hard", scale_in_range="hard", blueprint="hard", voices_match="hard",
        density={"level": "warn", "min": 2.0},
        theme_entries={"level": "hard", "min": 2, "answer_interval": 7},
        tonal_arc="warn", cadence="warn", cross_relation="hard",
        register_range={"level": "warn", "lo": 40, "hi": 84},
        ornament_style={"level": "hard", "allowed": (
            "grace", "app", "trill", "tr", "mordent", "mordent-lower", "turn"),
            "disallow_pedal": True},
    ),
    description="主题在主调、答题在属调，间插段用模进，密接和应收束。",
    note="**不开 single_climax、不开 motif_coverage**：对位曲靠主题进入次数成结构，"
         "多个高点与下行二度模进都是常态，拿夜曲的尺子量会把正确写法判成缺陷。",
)

FUGUE = FormSpec(
    key="fugue", name="赋格",
    scale="medium", genre="fugue", style="baroque", medium="polyphonic",
    time="4/4", voices=("s", "a", "t", "b"),
    blueprint=_bp(
        ("Exposition", 12, "theme", "tonic"),
        ("CounterExposition", 8, "answer", "dominant"),
        ("Episode1", 8, "episode", ""),
        ("MiddleEntry", 8, "theme", "subdominant"),
        ("Episode2", 8, "episode", ""),
        ("Stretto", 8, "stretto", "tonic"),
        ("Pedal", 4, "pedal", "dominant-pedal"),
        ("Coda", 4, "coda", "tonic"),
    ),
    checks=_checks(
        semantic="hard", scale_in_range="hard", blueprint="hard", voices_match="hard",
        theme_entries={"level": "hard", "min": 3, "answer_interval": 7},
        tonal_arc="warn", cadence="warn", cross_relation="hard",
    ),
    description="四声部呈示—对呈示—间插—中段进入—密接—属持续—尾声。",
    note="主题进入 ≥3 次才是赋格；单顶点判据在这里没有意义。",
)

VARIATION = FormSpec(
    key="variation", name="主题与变奏",
    scale="medium", genre="variation", style="common-practice", medium="grand-staff",
    time="4/4",
    blueprint=_bp(
        ("Theme", 8, "statement", "tonic"),
        ("Var1", 8, "variation", "tonic"), ("Var2", 8, "variation", "tonic"),
        ("Var3", 8, "variation", "parallel"), ("Var4", 8, "variation", "tonic"),
        ("Var5", 8, "variation", "tonic"), ("Coda", 8, "coda", "tonic"),
    ),
    checks=_checks(
        semantic="hard", scale_in_range="hard", blueprint="hard", voices_match="hard",
        variation_bass={"level": "hard", "min_ratio": 0.75},
        motif_coverage={"level": "warn", "min": 0.70}, cross_relation="hard",
        register_range={"level": "warn", "lo": 28, "hi": 96},
    ),
    description="变的是织体，不变的是低音骨架。",
    note="**不开 single_climax**：每个变奏可以有自己的高点，全曲唯一顶点反而是缺陷。",
)

ETUDE_FIGURE = FormSpec(
    key="etude-figure", name="固定音型练习曲",
    scale="miniature", genre="etude", style="common-practice", medium="grand-staff",
    time="2/4",
    blueprint=_bp(
        ("Figure1", 4, "figure", "tonic"), ("Figure2", 4, "figure", "dominant"),
        ("Figure3", 4, "figure", "subdominant"), ("Coda", 4, "coda", "tonic"),
    ),
    checks=_checks(
        semantic="hard", scale_in_range="hard", blueprint="hard", voices_match="hard",
        figure_persistence={"level": "hard", "min_ratio": 0.75},
        register_range={"level": "warn", "lo": 40, "hi": 88},
        cadence="warn",
    ),
    description="同一个节奏型贯穿全曲，音高按调性移位。",
    note="**motif_coverage 必须关**：一串上行级进能把覆盖率刷到满分，"
         "《长庚》初稿倒影 194 就是这个坑。练习曲的结构是音型一致性，不是动机展开。",
)

BLUES_12 = FormSpec(
    key="blues-12", name="十二小节布鲁斯",
    scale="miniature", genre="blues", style="jazz-blues", medium="grand-staff",
    time="4/4",
    blueprint=_bp(
        ("Strain1", 4, "strain", "tonic"),
        ("Strain2", 4, "strain", "subdominant"),
        ("Turnaround", 4, "strain", "dominant"),
    ),
    checks=_checks(
        semantic="hard",
        scale_in_range="hard", blueprint="hard", voices_match="hard",
        harmonic_grid={"level": "hard", "grid": (
            "C7", "C7", "C7", "C7", "F7", "F7", "C7", "C7",
            "G7", "F7", "C7", "G7")},
        cadence="warn", register_range={"level": "warn", "lo": 36, "hi": 84},
    ),
    description="I-I-I-I / IV-IV-I-I / V-IV-I-V，和声方格就是结构。",
    note="**cross_relation 关**：♭3 与 ♮3（蓝调音）同时响是风格，不是 E♮/E♯ 那种"
         "读谱矛盾；**single_climax / motif_coverage 也关**：即兴旋律不承诺单顶点。",
)

CHORALE = FormSpec(
    key="chorale", name="众赞歌 / 带词歌曲",
    scale="short", genre="chorale", style="baroque", medium="polyphonic",
    time="4/4", voices=("s", "a", "t", "b"),
    blueprint=_bp(
        ("Stollen1", 4, "text", "tonic"),
        ("Stollen2", 4, "text", "tonic"),
        ("Abgesang", 8, "text", "dominant"),
    ),
    checks=_checks(
        semantic="hard", scale_in_range="hard", blueprint="hard", voices_match="hard",
        text_phrase={"level": "hard"}, cadence={"level": "hard"},
        cross_relation="hard", register_range={"level": "hard", "lo": 48, "hi": 79},
    ),
    description="A-A-B 的巴歌体，乐句跟歌词句读走。",
    note="换气点由文本决定，不是由小节数决定；音域按人声四声部收窄。",
)

PLAINCHANT = FormSpec(
    key="plainchant", name="单声圣咏（纽姆）",
    scale="short", genre="plainchant", style="modal", medium="neume",
    time="0", voices=("vox",),
    blueprint=_bp(
        ("Verse1", 4, "text", ""), ("Verse2", 4, "text", ""),
        ("Doxology", 4, "text", ""),
    ),
    checks=_checks(
        semantic={"level": "warn", "disabled": ("phrase_missing", "dynamic_repeat")},
        text_phrase={"level": "hard"},
        register_range={"level": "hard", "lo": 55, "hi": 79},
    ),
    description="无小节、无拍号，乐句由经文的句读划分。",
    note="**密度 / 覆盖率 / 调性弧全部关**：这里没有小节，也没有功能和声。"
         "「每小节 ≥1.5 个事件」这类句子对无小节谱是范畴错误。",
)

QUPAI = FormSpec(
    key="qupai", name="中国曲牌（工尺）",
    scale="short", genre="qupai", style="pentatonic", medium="gongche",
    time="0", voices=("vox",),
    blueprint=_bp(
        ("Tou", 4, "text", ""), ("Cheng1", 8, "text", ""),
        ("Cheng2", 8, "text", ""), ("Wei", 4, "text", ""),
    ),
    checks=_checks(
        semantic={"level": "warn", "disabled": ("phrase_missing",)},
        text_phrase={"level": "hard"},
        register_range={"level": "warn", "lo": 55, "hi": 81},
    ),
    description="头—承—承—尾，板眼与字位定结构，不是小节堆叠。",
    note="五声体系没有导音，交叉关系判据不适用；动机覆盖率里的半音程表也不适用。",
)

SUITE = FormSpec(
    key="suite", name="多乐章套曲",
    scale="cyclic", genre="suite", style="baroque", medium="grand-staff",
    time="4/4",
    blueprint=_bp(
        ("I.Prelude", 48, "movement", "tonic"),
        ("II.Allemande", 64, "movement", "relative"),
        ("III.Sarabande", 48, "movement", "subdominant"),
        ("IV.Gigue", 80, "movement", "tonic"),
    ),
    movements=("nocturne-medium", "invention", "variation", "etude-figure"),
    checks=_checks(
        scale_in_range="hard", blueprint="hard", voices_match="hard",
    ),
    description="四个乐章各有各的档位，套曲只管乐章布局与调性回归。",
    note="乐章内部的结构判据交给各乐章自己的档位，**不拿套曲的尺子量乐章**——"
         "这是「判据算错对象」在宏观层面的同一条防线。",
)

ROMANTIC_MINIATURE = FormSpec(
    key="romantic-miniature", name="浪漫特性小品（踏板）",
    scale="miniature", genre="character-piece", style="romantic", medium="grand-staff",
    time="4/4",
    blueprint=_bp(
        ("A", 4, "statement", "tonic"),
        ("A'", 4, "variation", "tonic"),
        ("B", 4, "statement", "relative"),
        ("Coda", 4, "coda", "tonic"),
    ),
    checks=_checks(
        semantic="hard", scale_in_range="hard", blueprint="hard", voices_match="hard",
        pedal_phrase={"level": "hard", "require": True},
        ornament_style={"level": "hard", "allowed": (
            "grace", "app", "trill", "tr", "mordent", "mordent-lower",
            "turn", "arpeggio")},
        cadence="warn", cross_relation="hard",
    ),
    description="十六小节：踏板按乐句换，装饰音用浪漫派写法（倚音 / 颤音 / 回音）。",
    note="**不开 single_climax / motif_coverage / density**：十六小节的小品不承诺单一顶点。"
         "踏板与装饰音都是「用了就得对、没用不扣分」，新尺子绝不把四部旧作品判红。",
)

BAROQUE_MINIATURE = FormSpec(
    key="baroque-miniature", name="巴洛克装饰音小品",
    scale="miniature", genre="invention", style="baroque", medium="grand-staff",
    time="4/4",
    blueprint=_bp(
        ("A", 4, "statement", "tonic"),
        ("A'", 4, "variation", "dominant"),
        ("B", 4, "episode", ""),
        ("Coda", 4, "coda", "tonic"),
    ),
    checks=_checks(
        semantic="hard", scale_in_range="hard", blueprint="hard", voices_match="hard",
        ornament_style={"level": "hard", "allowed": (
            "grace", "app", "trill", "tr", "mordent", "mordent-lower", "turn"),
            "disallow_pedal": True, "min_kinds": 2},
        cadence="warn", cross_relation="hard",
    ),
    description="同样十六小节，同样有装饰音，但**禁止踏板**、限制种类并要求至少两种。",
    note="与 romantic-miniature 篇幅 / 编制 / 蓝图全同，只有风格与判据集不同 —— "
         "「不同风格不同尺子」必须能跑成断言，不能只是文档里的一句话。",
)

# ---------------------------------------------------------------- 交响曲
#
# 五个档位：四个乐章各一个，加一个只管乐章布局的顶层。
# 乐章内部的结构判据交给各乐章自己的档位，**顶层不拿自己的尺子量乐章** ——
# 与 SUITE 同一原则（「判据算错对象」在宏观层面的防线）。
#
# `voices=()`：管弦乐的分谱数由编制决定，不是固定的两个声部。
# `density` 的阈值是**在语料上实测出来的**：Klangwelt 474 份通过全部检查的
# 管弦乐谱，每小节事件数 min 11.8 / p10 24.4 / 中位 45.1 / p90 79.8。
# 快板取 28（p25 下方），慢板取 18。钢琴档位的 1.5 对 40 个分谱形同虚设 ——
# 语料里最稀的一份也有 11.8。实测函数：structure_orch.calibrate_density()。

SYMPHONY_SONATA = FormSpec(
    key="symphony-sonata", name="交响曲第一乐章（奏鸣曲式）",
    scale="cyclic", genre="symphony", style="romantic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("Intro", 6, "intro", "tonic"),
        ("Expo.P", 22, "theme", "tonic"),
        ("Expo.TR", 10, "transition", "dominant"),
        ("Expo.S", 20, "theme", "dominant"),
        ("Expo.C", 8, "closing", "dominant"),
        ("Dev", 60, "development", "chromatic"),
        ("Recap.P", 20, "theme", "tonic"),
        ("Recap.S", 22, "theme", "tonic"),
        ("Coda", 32, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 400},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 28.0},
        register_range="hard", cross_relation="warn",
        tonal_arc="warn",
    ),
    description="四管编制、奏鸣曲式：呈示部主副题对比、展开部充分展开、再现部副题回主调。",
    note="**不开 single_climax / motif_coverage**：交响曲第一乐章不承诺单一顶点，"
         "主题在展开部会被拆碎重组，按动机覆盖率量会得出一个漂亮的假数。"
         "tonal_arc 只 warn —— 展开部本来就允许半音游走。",
)

SYMPHONY_SLOW = FormSpec(
    key="symphony-slow", name="交响曲第二乐章（慢板）",
    scale="cyclic", genre="symphony", style="romantic", medium="orchestral",
    time="3/4",
    blueprint=_bp(
        ("A", 30, "theme", "tonic"),
        ("A'", 26, "variation", "tonic"),
        ("B", 44, "episode", "relative"),
        ("A''", 30, "variation", "tonic"),
        ("Coda", 20, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 400},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 18.0},
        register_range="hard", cross_relation="warn",
        cadence="warn",
    ),
    description="慢乐章：主题呈示、两次变奏、中段转关系调、尾声回主调。",
    note="**不开 theme_entries**：慢乐章的「主题进入」不是赋格式的答题，"
         "按属调答题去量会把变奏段全判成缺陷。",
)

SYMPHONY_SCHERZO = FormSpec(
    key="symphony-scherzo", name="交响曲第三乐章（谐谑曲）",
    scale="cyclic", genre="symphony", style="romantic", medium="orchestral",
    time="3/4",
    blueprint=_bp(
        ("A", 40, "scherzo", "tonic"),
        ("B", 24, "trio", "relative"),
        ("A'", 40, "scherzo", "tonic"),
        ("Coda", 16, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 400},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 28.0},
        register_range="hard", cross_relation="warn",
        figure_persistence="warn",
    ),
    description="复三部谐谑曲：两端谐谑段夹一个三声中部。",
    note="figure_persistence 只 warn：谐谑段的节奏型贯穿是风格特征，"
         "但三声中部换织体是常规写法，不该硬判。",
)

SYMPHONY_FINALE_CHORAL = FormSpec(
    key="symphony-finale-choral", name="交响曲第四乐章（合唱终曲）",
    scale="cyclic", genre="symphony", style="romantic",
    medium="choral-orchestral",
    time="4/4",
    blueprint=_bp(
        ("Intro", 30, "intro", "tonic"),
        ("Chorale", 44, "theme", "tonic"),
        ("Fugato", 70, "fugato", "dominant"),
        ("Solo", 40, "episode", "relative"),
        ("Chorale'", 60, "theme", "tonic"),
        ("Fugue", 90, "fugue", "tonic"),
        ("Coda", 66, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 400},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        chorus_forces={"level": "hard", "min_sections": 4, "require_text": True},
        density={"level": "hard", "min": 28.0},
        register_range="hard", cross_relation="warn",
        text_phrase="warn",
    ),
    description="马勒式终曲：合唱与乐队交替，赋格段推到全曲高点。",
    note="chorus_forces 要求 SATB 四声部齐全且带歌词 —— 「合唱终曲」不是把乐队谱"
         "加个声部名就算的。text_phrase 只 warn：换气点落在句读是期望，"
         "但声乐作品的句读本身有弹性。",
)

SYMPHONY = FormSpec(
    key="symphony", name="四乐章交响曲（顶层布局）",
    scale="cyclic", genre="symphony", style="romantic",
    medium="choral-orchestral",
    time="4/4",
    blueprint=_bp(
        ("I.Sonata", 200, "movement", "tonic"),
        ("II.Slow", 150, "movement", "subdominant"),
        ("III.Scherzo", 120, "movement", "relative"),
        ("IV.Finale", 400, "movement", "tonic"),
    ),
    movements=("symphony-sonata", "symphony-slow", "symphony-scherzo",
               "symphony-finale-choral"),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 1600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        movement_tonal_arc={"level": "hard", "require_return": True,
                            "max_same_key": 2},
        movement_balance={"level": "hard", "finale_is_longest": True},
        chorus_forces={"level": "hard", "min_sections": 4, "require_text": True},
    ),
    description="顶层只管乐章布局：篇幅、调性弧、编制、合唱。",
    note="与 SUITE 同一原则：乐章内部交给各乐章的档位。**末乐章最长**是马勒式"
         "终曲的形态要求；`max_same_key` 限制四个乐章里最多两个同调 —— "
         "四个乐章同调不是交响曲，是把一个乐章拉长四遍。",
)

SYMPHONY_GUOFENG = FormSpec(
    key="symphony-guofeng", name="国风四乐章交响曲（终曲重平衡）",
    scale="cyclic", genre="symphony", style="pentatonic",
    medium="choral-orchestral",
    time="4/4",
    blueprint=_bp(
        ("I.Sonata", 290, "movement", "tonic"),
        ("II.Slow", 210, "movement", "subdominant"),
        ("III.Scherzo", 150, "movement", "relative"),
        ("IV.Finale", 350, "movement", "tonic"),
    ),
    movements=("symphony-sonata", "symphony-slow", "symphony-scherzo",
               "symphony-finale-choral"),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 1600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        movement_tonal_arc={"level": "hard", "require_return": True,
                            "max_same_key": 2},
        movement_balance={"level": "hard", "finale_is_longest": True},
        chorus_forces={"level": "hard", "min_sections": 4, "require_text": True},
    ),
    description="国风《战无不胜》顶层布局：明亮调性、终曲重平衡到 35%。",
    note="与 SUITE 同原则：乐章内部交给各乐章档位。**篇幅比例是作曲决策，不是判据**；"
         "换比例=换档位，不改 symphony 的旧尺子。",
)

# ---------------------------------------------------------------- v7：终曲功能非均匀
#
# 审查指出 v6 终曲是"等比 ×0.61 钝刀"：重复性段落和对位段一起缩。v7 改**按功能加权**——
# 加重 Fugato/Fugue 的相对占比（发展/对位是交响成熟度的核心），削减 Intro/Solo/Chorale′
# 这些偏重复或铺垫的段落。判据集与 v6 终曲完全相同，只动权重。
SYMPHONY_FINALE_CHORAL_V7 = FormSpec(
    key="symphony-finale-choral-v7", name="终曲（合唱，v7 功能非均匀）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="choral-orchestral",
    time="4/4",
    blueprint=_bp(
        ("Intro", 24, "intro", "tonic"),
        ("Chorale", 40, "theme", "tonic"),
        ("Fugato", 82, "fugato", "dominant"),       # 对位发展：加重
        ("Solo", 32, "episode", "relative"),
        ("Chorale'", 44, "theme", "tonic"),          # 再现：削减
        ("Fugue", 100, "fugue", "tonic"),            # 赋格高潮：加重
        ("Coda", 64, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 400},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        chorus_forces={"level": "hard", "min_sections": 4, "require_text": True},
        density={"level": "hard", "min": 28.0},
        register_range="hard", cross_relation="warn",
        text_phrase="warn",
    ),
    description="v7 终曲：重复段多砍、对位段多留。",
    note="与 symphony-finale-choral 同判据，仅重排内部权重。",
)

SYMPHONY_GUOFENG_V7 = FormSpec(
    key="symphony-guofeng-v7", name="国风四乐章交响曲（v7）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="choral-orchestral",
    time="4/4",
    blueprint=_bp(
        ("I.Sonata", 290, "movement", "tonic"),
        ("II.Slow", 210, "movement", "subdominant"),
        ("III.Scherzo", 150, "movement", "relative"),
        ("IV.Finale", 350, "movement", "tonic"),
    ),
    movements=("symphony-sonata", "symphony-slow", "symphony-scherzo",
               "symphony-finale-choral-v7"),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 1600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        movement_tonal_arc={"level": "hard", "require_return": True, "max_same_key": 2},
        movement_balance={"level": "hard", "finale_is_longest": True},
        chorus_forces={"level": "hard", "min_sections": 4, "require_text": True},
    ),
    description="v7 顶层：明亮国风 + 终曲功能非均匀。",
    note="乐章内部交给各档；终曲用 v7 非均匀权重。",
)

# v7 深谷（24 小节低音 drone）+ 分层进入（8 小节）为**有意留白**，
# 显式声明豁免 quality.silence_streak 告警（制度化：留白须声明，见 quality.py）。
SYMPHONY_GUOFENG_V7.checks["quality.silence_streak"] = {"level": "warn", "allowed": 32}

# ---------------------------------------------------------------- 编钟·华夏（E）
#
# 文献轮 v2 提案的新候选曲：双乐章制式。I 铸钟（庄严五声簇块状和声——横向音列
# 纵向投影，曾侯乙编钟音响致敬）；II 鸣钟（音列流转化对位 + 琵琶和弦叠置）。
# **progressive tonality**（Mahler 式方向性调性）：I=D 宫 → II=A 徵，不回主调
# ——钟声余韵向上五度开放，属方向收束。顶层 require_return 显式为 False。
ZHONGMING_BELLS = FormSpec(
    key="symphony-zhongming-bells", name="编钟第一乐章（铸钟，五声簇块状）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("Intro", 30, "intro", "tonic"),
        ("Cluster", 120, "theme", "tonic"),        # 五声簇主块：块状投影
        ("Echo", 90, "variation", "dominant"),     # 钟声回响：簇的移位变奏
        ("Coda", 60, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 260},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 16.0},
        register_range="hard", cross_relation="warn",
    ),
    description="编钟 I：横向音列纵向投影成簇，钟磬音响原型。",
    note="簇是音块语汇：不按三度功能叠置，判据只管音域/密度/编制，"
         "不用功能和声的尺子。密度下限低于常规乐章——钟声需要呼吸。",
)

ZHONGMING_FLOW = FormSpec(
    key="symphony-zhongming-flow", name="编钟第二乐章（鸣钟，流转化）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("Bell", 60, "intro", "tonic"),
        ("Stream", 120, "theme", "tonic"),         # 音列流水：五声化对位
        ("Pipa", 80, "episode", "relative"),       # 琵琶和弦段落
        ("Stream'", 100, "variation", "tonic"),
        ("Coda", 40, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 360},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 22.0},
        register_range="hard", cross_relation="warn",
    ),
    description="编钟 II：音列流转化对位，琵琶和弦点染。",
    note="流段是线形语汇；Pipa 段为色彩叠置段落。判据与 I 同族。",
)

ZHONGMING_BELLS.checks["quality.timbre_stagnation"] = {"level": "warn",
                                                       "max_run": 120}
ZHONGMING_FLOW.checks["quality.timbre_stagnation"] = {"level": "warn",
                                                      "max_run": 120}

SYMPHONY_ZHONGMING = FormSpec(
    key="symphony-zhongming", name="编钟·华夏（双乐章顶层布局）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("I.Bells", 300, "movement", "tonic"),
        ("II.Ming", 400, "movement", "dominant"),  # 终章最长 + 上五度开放
    ),
    movements=("symphony-zhongming-bells", "symphony-zhongming-flow"),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 700},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        # progressive tonality：终章不回主调（Mahler 式方向性调性）——显式关闭
        movement_tonal_arc={"level": "hard", "require_return": False,
                            "max_same_key": 1},
        movement_balance={"level": "hard", "finale_is_longest": True},
    ),
    description="编钟双乐章：D 宫 → A 徵方向性调性，终章最长。",
    note="progressive tonality 的制度化首秀：require_return=False 是**显式**"
         "作曲决策，不是漏配。无合唱，无 chorus_forces。",
)

# ---------------------------------------------------------------- 山河四季（A）
#
# 提案 v1 §A：四季 = 一个调性弧（D→A→G→D），织体即季节——每乐章主导音色
# 不同（春木管群/夏铜管+敲击/秋弦乐+竖琴/冬合唱色彩），色偏由作品级后处理
# 做（zhongming 同款），判据沿用四乐章档位（guofeng-v7 权重档案）。
# 各乐章档位 min_bars=400 是已发布契约 → 实际规模 1640（410/400/400/430）。
SYMPHONY_SHANHE = FormSpec(
    key="symphony-shanhe", name="山河四季（四乐章顶层布局）",
    scale="cyclic", genre="symphony", style="pentatonic",
    medium="choral-orchestral",
    time="4/4",
    blueprint=_bp(
        ("I.Spring", 410, "movement", "tonic"),
        ("II.Summer", 400, "movement", "dominant"),
        ("III.Autumn", 400, "movement", "subdominant"),
        ("IV.Winter", 430, "movement", "tonic"),
    ),
    movements=("symphony-sonata", "symphony-scherzo", "symphony-slow",
               "symphony-finale-choral-v7"),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 1600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        movement_tonal_arc={"level": "hard", "require_return": True,
                            "max_same_key": 2},
        movement_balance={"level": "hard", "finale_is_longest": True},
        chorus_forces={"level": "hard", "min_sections": 4, "require_text": True},
    ),
    description="山河四季：五声式转调 D→A→G→D，终章合唱最长。",
    note="色偏（织体即季节）由作品级后处理实现；引擎层只管乐章布局与编制。",
)

# 季节色偏 = 整乐章单色主导（秋=弦乐+竖琴等）是有意设计，显式声明容忍
# 家族主导停滞到 180 小节（制度化：有意决策须声明，编钟 max_run=120 同款）。
SYMPHONY_SHANHE.checks["quality.timbre_stagnation"] = {"level": "warn",
                                                       "max_run": 180}

# ---------------------------------------------------------------- 丝路行（B）
#
# 提案 v1 §B：5 乐章混合拍号（4/4 庄重 / 6/8 龟兹乐舞 / 7/8 大漠驼铃 /
# 3/2 敦煌壁画 / 12/8 帕米尔风暴），异域色彩走同均三宫（五声五种调式
# 变宫位），密度阈值按拍号放宽（7/8 每小节先天少一拍）。无合唱。
_SILK_CHECKS = dict(
    semantic="hard", blueprint="hard",
    orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    register_range="hard", cross_relation="warn",
)

SILK_OVERTURE = FormSpec(
    key="silk-overture", name="丝路第一乐章（启程，4/4）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("Intro", 40, "intro", "tonic"),
        ("March", 100, "theme", "tonic"),
        ("Pass", 70, "transition", "dominant"),
        ("Vista", 60, "episode", "dominant"),
        ("Coda", 30, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(semantic="hard", blueprint="hard",
                   scale_in_range={"level": "hard", "min_bars": 260},
                   orchestral_forces={"level": "hard", "min_parts": 40,
                                      "quadruple": True},
                   density={"level": "hard", "min": 22.0},
                   register_range="hard", cross_relation="warn"),
    description="丝路 I：驼队启程的庄重进行曲。",
)

SILK_KUCHA = FormSpec(
    key="silk-kucha", name="丝路第二乐章（龟兹乐舞，6/8）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="6/8",
    blueprint=_bp(
        ("Drum", 50, "intro", "tonic"),
        ("Dance", 110, "theme", "tonic"),          # 琵琶和弦点染的乐舞
        ("Whirl", 70, "episode", "dominant"),      # 旋转段落
        ("Dance'", 40, "variation", "tonic"),
        ("Coda", 20, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(semantic="hard", blueprint="hard",
                   scale_in_range={"level": "hard", "min_bars": 260},
                   orchestral_forces={"level": "hard", "min_parts": 40,
                                      "quadruple": True},
                   density={"level": "hard", "min": 20.0},
                   register_range="hard", cross_relation="warn"),
    description="丝路 II：龟兹乐舞，6/8 复拍舞曲，琵琶和弦点染。",
    note="6/8 每小节 6 个八分音符，密度阈值放宽到 20。",
)

SILK_DESERT = FormSpec(
    key="silk-desert", name="丝路第三乐章（大漠驼铃，7/8）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="7/8",
    blueprint=_bp(
        ("Dunes", 60, "intro", "tonic"),
        ("Caravan", 100, "theme", "tonic"),
        ("Mirage", 60, "episode", "relative"),
        ("Star", 50, "variation", "tonic"),
        ("Coda", 20, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(semantic="hard", blueprint="hard",
                   scale_in_range={"level": "hard", "min_bars": 260},
                   orchestral_forces={"level": "hard", "min_parts": 40,
                                      "quadruple": True},
                   density={"level": "hard", "min": 18.0},
                   register_range="hard", cross_relation="warn"),
    description="丝路 III：7/8 不对称拍——驼铃与海市蜃楼。",
    note="7/8 每小节 7 个八分音符，密度阈值放宽到 18（拍号先天少一拍）。",
)

SILK_DUNHUANG = FormSpec(
    key="silk-dunhuang", name="丝路第四乐章（敦煌壁画，3/2）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="3/2",
    blueprint=_bp(
        ("Cave", 50, "intro", "tonic"),
        ("Mural", 110, "theme", "tonic"),          # 五声簇块状：壁画的矿物色块
        ("Fly", 70, "episode", "dominant"),        # 飞天：流转化对位
        ("Mural'", 50, "variation", "tonic"),
        ("Coda", 20, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(semantic="hard", blueprint="hard",
                   scale_in_range={"level": "hard", "min_bars": 260},
                   orchestral_forces={"level": "hard", "min_parts": 40,
                                      "quadruple": True},
                   density={"level": "hard", "min": 20.0},
                   register_range="hard", cross_relation="warn"),
    description="丝路 IV：3/2 慢拍，五声簇块状和声（矿物色块）。",
)

SILK_PAMIR = FormSpec(
    key="silk-pamir", name="丝路第五乐章（帕米尔风暴，12/8）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="12/8",
    blueprint=_bp(
        ("Gale", 60, "intro", "tonic"),
        ("Passes", 110, "theme", "tonic"),
        ("Summit", 90, "development", "dominant"),
        ("Descent", 50, "variation", "tonic"),
        ("Coda", 30, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(semantic="hard", blueprint="hard",
                   scale_in_range={"level": "hard", "min_bars": 300},
                   orchestral_forces={"level": "hard", "min_parts": 40,
                                      "quadruple": True},
                   density={"level": "hard", "min": 24.0},
                   register_range="hard", cross_relation="warn"),
    description="丝路 V：12/8 大风暴，翻越达坂，终回主调。",
)

SYMPHONY_SILKROAD = FormSpec(
    key="symphony-silkroad", name="丝路行（五乐章顶层布局）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("I.Overture", 300, "movement", "tonic"),
        ("II.Kucha", 290, "movement", "dominant"),
        ("III.Desert", 290, "movement", "relative"),
        ("IV.Dunhuang", 290, "movement", "subdominant"),
        ("V.Pamir", 330, "movement", "tonic"),
    ),
    movements=("silk-overture", "silk-kucha", "silk-desert",
               "silk-dunhuang", "silk-pamir"),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 1400},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        movement_tonal_arc={"level": "hard", "require_return": True,
                            "max_same_key": 2},
        movement_balance={"level": "hard", "finale_is_longest": True},
    ),
    description="丝路行：D 宫 → A 羽 → F# 徵 → E 角 → D 宫，五乐章混合拍号。",
    note="「一路换马不换缰」：五乐章五种调式宫位、五种拍号，终回主调。无合唱。",
)

# ---------------------------------------------------------------- 大河（F）
#
# 提案 v2 §F：单乐章 genesis 交响诗（Hepokoski teleological genesis——
# Strauss《死与净化》/Sibelius 增长式结构）：涓滴动机在全曲中不断聚合变形，
# 到 Estuary（入海口）才以完整形态爆发。**单乐章方向性调性**：A 商 → D 宫
# （同源五声，只差 G↔F# 一个 pc，tonal_arc 天然平滑）——Mahler 式 progressive
# tonality 在单乐章内的落地。
POEM_GENESIS = FormSpec(
    key="poem-genesis", name="大河（单乐章 genesis 交响诗）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("Source", 50, "intro", "tonic"),          # 源头：涓滴动机碎片
        ("Rill", 90, "theme", "tonic"),            # 溪流：动机初次成形（不全貌）
        ("Tributary", 80, "episode", "tonic"),     # 支流汇入：动机加厚
        ("Stream", 80, "variation", "tonic"),      # 河身：织体轮转
        ("Rapids", 90, "development", "dominant"), # 急滩：展开部
        ("Gorge", 70, "transition", "dominant"),   # 峡谷：收窄蓄力
        ("Estuary", 100, "theme", "tonic"),        # 入海口：完整形态爆发（genesis）
        ("Delta", 60, "coda", "tonic"),            # 三角洲：余韵入海
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 20.0},
        register_range="hard", cross_relation="warn",
        # genesis：全曲一个顶点（Estuary 爆发）——先 warn 观察落点再决定是否转 hard
        single_climax="warn",
    ),
    description="大河：涓滴→入海口的 genesis 结构，A 商→D 宫方向性调性。",
    note="genesis 的语义契约：主题在 Estuary 前只以碎片/加厚形态出现，"
         "全貌一次给足——single_climax 是这个结构的形态要求，不是审查偏好。",
)

# 单乐章作品的顶层包装：build_plan 是两级结构（顶层蓝图=乐章布局），
# 单乐章交响诗在这里声明为「一个乐章=全曲」，乐章内部交给 poem-genesis。
SYMPHONY_RIVER = FormSpec(
    key="symphony-river", name="大河（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("River", 620, "movement", "tonic")),
    movements=("poem-genesis",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="大河顶层：一个乐章，无乐章间判据。",
)

# ---------------------------------------------------------------- 节气八阕（C）
#
# 提案 v1 §C：从二十四节气选八阕，每阕一个"动机"+ **小编制**（12–20 声部，
# 每阕不同——orchestration._TIERS_MV 注册小声部组），规模实验：8 阕 × 180 小节
# = 1440。一均八阕：D 均五调式轮转（D宫→E商→F#角→A徵→B羽→…→冬至回 D 宫）。
# 编制契约用 movement_forces（每乐章实际发声声部 ≥12）——orchestral_forces
# 只看全曲声明，对"整阕静音一半编制"毫无约束力，这是 C 需要的新钩子。
_JIEQI_ROWS: tuple[tuple, ...] = (
    # (tag, 名, 调式主音, mode, 拍号, 声部组, 力度底色)
    ("li",     "立春", "D",  "gong",  "4/4",  ("ww_main", "str_solo", "mallet"),        "mp"),
    ("jing",   "惊蛰", "E",  "shang", "6/8",  ("ww_solo", "brass_light", "rhythm", "timp"), "f"),
    ("mang",   "芒种", "F#", "jue",   "2/4",  ("str_light", "ww_main", "timp"),            "mf"),
    ("shu",    "大暑", "A",  "zhi",   "3/4",  ("brass_all", "rhythm", "timp"),             "ff"),
    ("lu",     "白露", "B",  "yu",    "12/8", ("ww_solo", "str_light", "mallet"),          "p"),
    ("shuang", "霜降", "A",  "zhi",   "3/4",  ("ww_main", "str_solo", "timp"),             "mp"),
    ("xue",    "大雪", "B",  "yu",    "4/4",  ("str_solo", "ww_solo", "mallet", "timp"),   "pp"),
    ("gui",    "冬至", "D",  "gong",  "6/8",  ("ww_all", "str_light", "brass_light", "timp"), "mf"),
)
_JIEQI_TEMPOS = ("♩=66", "♩=132", "♩=138", "♩=152", "♩=48", "♩=60", "♩=54", "♩=76")

JIEQI_SPECS: list[FormSpec] = []
for _i, (_tag, _name, _tonic, _mode, _time, _choirs, _dyn) in enumerate(_JIEQI_ROWS):
    JIEQI_SPECS.append(FormSpec(
        key=f"jieqi-{_tag}", name=f"节气{_i + 1}·{_name}（{_time}）",
        scale="cyclic", genre="suite", style="pentatonic", medium="orchestral",
        time=_time,
        blueprint=_bp(
            (f"{_tag}.a", 40, "theme", "tonic"),
            (f"{_tag}.b", 60, "variation", "tonic"),
            (f"{_tag}.c", 40, "episode", "dominant"),
            (f"{_tag}.d", 40, "coda", "tonic"),
        ),
        voices=(),
        checks=_checks(
            semantic="hard", blueprint="hard",
            scale_in_range={"level": "hard", "min_bars": 170},
            movement_forces={"level": "hard", "min": 12},
            density={"level": "hard", "min": 14.0},
            register_range="hard", cross_relation="warn",
        ),
        description=f"节气{_i + 1}·{_name}：每阕一动机一小编制。",
        note=f"编制 = {'/'.join(_choirs)}（节气套曲的阕级契约）。",
    ))

SYMPHONY_JIEQI = FormSpec(
    key="symphony-jieqi", name="节气八阕（八乐章顶层布局）",
    scale="cyclic", genre="suite", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(*[(f"{name}", 180, "movement", "tonic")
                    for i, (_tag, name, _t, _m, _tm, _c, _d)
                    in enumerate(_JIEQI_ROWS)]),
    movements=tuple(s.key for s in JIEQI_SPECS),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 1400},
        movement_tonal_arc={"level": "hard", "require_return": True,
                            "max_same_key": 3},
    ),
    description="节气八阕：一均八阕（D 均五调式轮转），每阕一小编制。",
    note="一均八阕：宫商角徵羽轮转 + D 宫首尾回环；乐章内部交给各阕档位。",
)

# ---------------------------------------------------------------- 协奏曲岳（D）
#
# 提案 v1 §D：独奏小提琴 × 乐队的单乐章对话体。对话体契约：
#   * Dialogue 段独奏与乐队按 4 小节轮替（对话不是齐奏）；
#   * Cadenza 段独奏独白（乐队休止）——density 豁免段（新钩子：
#     density.exempt_sections，独奏华彩本来就该稀疏）；
#   * Return 段乐队重新进入，Climax 达成"对话一致"。
CONCERTO_YUE = FormSpec(
    key="concerto-yue", name="岳（单乐章对话体协奏曲）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("TuttiIntro", 60, "intro", "tonic"),
        ("SoloEntry", 90, "theme", "tonic"),
        ("Dialogue", 140, "episode", "tonic"),     # 对话体核心
        ("Cadenza", 50, "cadenza", "tonic"),       # 独奏独白（density 豁免）
        ("Return", 120, "variation", "dominant"),
        ("Climax", 100, "development", "tonic"),
        ("Coda", 60, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 22.0,
                 "exempt_sections": ("Cadenza",)},
        register_range="hard", cross_relation="warn",
    ),
    description="岳：独奏与乐队的对话体——轮替、独白、一致。",
    note="cadenza 钩子：density.exempt_sections 让华彩段免于全曲密度阈值"
         "——独奏一人说话不是缺陷，是体裁。",
)

# 单乐章顶层包装（build_plan 两级结构，同 symphony-river）
SYMPHONY_YUE = FormSpec(
    key="symphony-yue", name="岳（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Yue", 620, "movement", "tonic")),
    movements=("concerto-yue",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="岳顶层：一个乐章。",
)

# ---------------------------------------------------------------- 衍（VIII）
#
# 帕萨卡利亚/恰空式变奏交响诗——范式采样的缺型（变奏周期），且引擎的
# variation_bass 判据（各变奏段低音骨架与主题一致）从未被真作品执行过。
# 结构：8 小节五声低音主题 × 八次变奏，轮转式配器加厚（Hepokoski
# rotational form 的落地，Rimsky 音色轮换同时受 timbre_stagnation 审计）。
POEM_CHACONNE = FormSpec(
    key="poem-chaconne", name="衍（单乐章恰空交响诗）",
    scale="cyclic", genre="variation", style="pentatonic", medium="orchestral",
    time="3/4",
    blueprint=_bp(
        ("Theme", 80, "theme", "tonic"),
        ("Var1", 80, "variation", "tonic"),
        ("Var2", 80, "variation", "tonic"),
        ("Var3", 80, "variation", "tonic"),
        ("Var4", 80, "variation", "tonic"),
        ("Var5", 80, "variation", "tonic"),
        ("Var6", 80, "variation", "dominant"),
        ("Var7", 80, "variation", "tonic"),
        ("Var8", 100, "development", "tonic"),
        ("Finale", 100, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 800},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        variation_bass="hard",        # 本部的可证伪核心：低音骨架必须逐变奏保持
        density={"level": "hard", "min": 18.0},
        register_range="hard", cross_relation="warn",
        figure_persistence="warn",
    ),
    description="衍：八小节低音 × 八变奏，轮转加厚，恰空范式采样。",
    note="variation_bass 首次实战：恰空的契约就是低音不变——判据与体裁"
         "在这里互证。3/4 拍帕萨卡利亚步速。",
)

# 单乐章顶层包装（build_plan 两级结构）
SYMPHONY_YAN = FormSpec(
    key="symphony-yan", name="衍（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="3/4",
    blueprint=_bp(("Yan", 820, "movement", "tonic")),
    movements=("poem-chaconne",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 800},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="衍顶层：一个乐章。",
)

# ---------------------------------------------------------------- 回（IX）
#
# 赋格中心型交响诗——范式采样的另一缺型。theme_entries hard 判据首次
# 实战：主题/答题段计数 + 每个答题段 vn1 首音 = 主题首音 +7/-5（属答）。
# 声部累积配器：独奏 → 二部 → 四部 → 全奏（赋格的声部进入史）。
POEM_FUGUE = FormSpec(
    key="poem-fugue", name="回（单乐章赋格交响诗）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("Subject", 60, "theme", "tonic"),         # 主题呈示（独奏）
        ("Answer", 60, "answer", "dominant"),      # 属答（二部）
        ("CounterExp", 80, "theme", "tonic"),      # 对呈示（四部）
        ("Episode1", 60, "episode", "tonic"),      # 插部
        ("MidEntries", 100, "theme", "dominant"),  # 中间进入
        ("Stretto1", 70, "answer", "dominant"),    # 紧接 1
        ("Episode2", 60, "episode", "tonic"),
        ("DoubleFugue", 120, "theme", "tonic"),    # 双重赋格
        ("StrettoFinale", 90, "answer", "dominant"),  # 终部紧接
        ("HuiCoda", 60, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 700},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        theme_entries={"level": "hard", "min": 4, "answer_interval": 7},
        density={"level": "hard", "min": 18.0},
        register_range="hard", cross_relation="warn",
    ),
    description="回：赋格的声部进入史——独奏到全奏，答题在属。",
    note="theme_entries 首次实战：答题段首音 +7 半音（属答）由作品层"
         "强制保证，判据做独立核验。",
)

SYMPHONY_HUI = FormSpec(
    key="symphony-hui", name="回（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Hui", 750, "movement", "tonic")),
    movements=("poem-fugue",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 700},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="回顶层：一个乐章。",
)

# ---------------------------------------------------------------- 点（X）
#
# 音色旋律/点描（Klangfarbenmelodie）——范式采样的最后一块：勋伯格
# 1911 预言的"音色即结构"。一条旋律线在乐器间接力（音高不动、音色
# 承担旋律职能），点描稀疏段与偶发簇块对比。
# 判据面：这是 masking/collision/organization 三个判据的"负空间"测试——
# 点描作品的组织面应极高、碰撞应趋零。
POEM_KLANG = FormSpec(
    key="poem-klang", name="点（单乐章音色旋律交响诗）",
    scale="cyclic", genre="character-piece", style="pentatonic",
    medium="orchestral", time="4/4",
    blueprint=_bp(
        ("Relay1", 90, "theme", "tonic"),          # 接力 I：旋律线乐器轮转
        ("Cluster1", 50, "episode", "tonic"),      # 偶发簇块对撞
        ("Relay2", 90, "variation", "tonic"),      # 接力 II：音区翻转
        ("Line", 70, "theme", "tonic"),            # 线：齐奏一条线（点归于线）
        ("Relay3", 80, "variation", "dominant"),
        ("Cluster2", 50, "development", "tonic"),
        ("DianCoda", 60, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 450},
        # 点描作品：编制本身是表现参数（1-40 声部波动），forces 判据不适用
        density={"level": "hard", "min": 3.0},
        register_range="hard", cross_relation="warn",
    ),
    description="点：一条旋律在乐器间接力——音色旋律的范式采样。",
    note="接力段的稀疏是体裁本体（density 阈值降到 3）；组织面预期极高、"
         "遮蔽碰撞预期趋零——这是三面度量的负空间验证作品。",
)

SYMPHONY_DIAN = FormSpec(
    key="symphony-dian", name="点（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Dian", 490, "movement", "tonic")),
    movements=("poem-klang",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 450},
    ),
    description="点顶层：一个乐章。",
)

# ---------------------------------------------------------------- 衡（XI）
#
# 拱形对称结构（arch form，Bartók 签名范式）——范式采样缺型。
# 五段回文 A-B-C-B'-A'：B'/A' 的内容是 B/A 的**真实镜像复用**（条反转 +
# 力度对称），中心段反拱（最小编制在核心——拱的支点是空的）。
# 度量诚实性测试：内容面低是声明对称的必然结果，不是缺陷。
POEM_ARCH = FormSpec(
    key="poem-arch", name="衡（单乐章拱形对称交响诗）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("HengA", 120, "theme", "tonic"),
        ("HengB", 100, "episode", "dominant"),
        ("HengC", 140, "development", "tonic"),      # 中心：反拱最小编制
        ("HengB2", 100, "episode", "dominant"),
        ("HengA2", 120, "theme", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 550},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 16.0},
        register_range="hard", cross_relation="warn",
    ),
    description="衡：五段回文拱形——对称即结构，支点悬空。",
    note="B'/A' 内容镜像由作品层保证；内容面低是回文的必然，度量"
         "读数应诚实反映而非惩罚对称。",
)

SYMPHONY_HENG = FormSpec(
    key="symphony-heng", name="衡（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Heng", 580, "movement", "tonic")),
    movements=("poem-arch",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 550},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="衡顶层：一个乐章。",
)

# ---------------------------------------------------------------- 流（XII）
#
# 相位极简/过程音乐（Reich phasing）——范式采样的最后一块过程型拼图。
# 一个 12 八分音符的五声细胞在声部间逐轮错一拍（12 轮=18 小节完成一次
# 相位回归）；E 段转 5/8 让相位在不对称拍号中自然加速。
# figure_persistence hard 首次实战：节奏型贯穿就是体裁本体。
POEM_PHASE = FormSpec(
    key="poem-phase", name="流（单乐章相位极简交响诗）",
    scale="cyclic", genre="etude", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("LiuA", 60, "intro", "tonic"),              # 细胞呈示（齐拍）
        ("LiuB", 120, "figure", "tonic"),            # 相位 I：vn1×vn2
        ("LiuC", 120, "figure", "tonic"),            # 相位 II：+marimba 三重错位
        ("LiuD", 80, "theme", "tonic"),              # 齐拍回归（相位重合）
        ("LiuE", 120, "figure", "dominant"),         # 相位加速
        ("LiuF", 100, "coda", "tonic"),              # 细胞拆解收束
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 550},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        figure_persistence="hard",     # 过程音乐本体：节奏型必须贯穿
        density={"level": "hard", "min": 16.0},
        register_range="hard", cross_relation="warn",
    ),
    description="流：十二八分细胞逐轮错一拍——相位过程即结构。",
    note="figure_persistence 首次 hard：过程音乐的契约是节奏型贯穿，"
         "判据与体裁互证（恰空之于 variation_bass 同款关系）。",
)

SYMPHONY_LIU = FormSpec(
    key="symphony-liu", name="流（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Liu", 600, "movement", "tonic")),
    movements=("poem-phase",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 550},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="流顶层：一个乐章。",
)

# ---------------------------------------------------------------- 辩（XIII）
#
# 双协奏曲（sinfonia concertante / double concerto）——两个独奏主体
# （vn1 与 vc）对乐队：竞（各说各话）、对（一问一答）、和（齐奏合题）。
# 与《岳》单独奏对话体的区别：戏剧冲突在两个独奏者之间，乐队是裁判。
CONCERTO_DUE = FormSpec(
    key="concerto-due", name="辩（单乐章双协奏曲）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("Rit0", 50, "intro", "tonic"),            # 乐队呈示（ritornello）
        ("SoloA", 80, "theme", "tonic"),           # 甲说（vn1 主导）
        ("SoloB", 80, "theme", "dominant"),        # 乙说（vc 主导）
        ("Duel", 120, "development", "tonic"),     # 竞：逐 4 小节接龙
        ("Rit1", 50, "episode", "dominant"),       # 乐队插句
        ("Debate", 120, "variation", "tonic"),     # 对：一问一答加密
        ("Union", 90, "theme", "tonic"),           # 和：双独奏齐奏合题
        ("CodaDue", 60, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 20.0},
        register_range="hard", cross_relation="warn",
    ),
    description="辩：vn1×vc 双独奏——竞、对、和三段式主体戏剧。",
    note="双协奏的契约是两个独奏者都必须是'主角'：SoloA/SoloB 段"
         "各自近场特写，Duel 段逐 4 小节接龙。",
)

SYMPHONY_BIAN = FormSpec(
    key="symphony-bian", name="辩（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Bian", 650, "movement", "tonic")),
    movements=("concerto-due",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 600},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="辩顶层：一个乐章。",
)

# ---------------------------------------------------------------- 电（XIV）
#
# 电子乐器与交响乐的 fusion（70 年代 Canterbury/爵士摇滚协奏范式）。
# 诚实前提：MS4 捆绑音源实证无合成器音色（Synth Pad/Lead 均回退
# grand-piano），故《电》用**真实电声乐器**——Electric Piano / Electric
# Guitar / Electric Bass / Reed Organ / Toy Piano（全部经 mscz 反查确认
# 命中）——电子感由律动与织体承担（groove ostinato + 反拍 comping +
# 风琴垫音），不假装有 synth。
POEM_ELECTRO = FormSpec(
    key="poem-electro", name="电（单乐章电子乐器交响诗）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("PlugIn", 60, "intro", "tonic"),          # 通电：乐队呈示 riff
        ("ThemeE", 120, "theme", "tonic"),         # 电子主题（eg 主唱）
        ("AnswerE", 100, "theme", "dominant"),     # 管弦应答
        ("Groove", 120, "variation", "tonic"),     # 齐动：双乐队律动
        ("Noise", 80, "development", "tonic"),     # 噪音峰：簇块竞奏
        ("Off", 70, "episode", "tonic"),           # 断电：ep/tqp 独白
        ("RepriseE", 50, "coda", "tonic"),         # 合题全奏
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 550},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 18.0},
        register_range="hard", cross_relation="warn",
        figure_persistence="warn",
    ),
    description="电：电声组×交响乐队的 fusion 协奏——律动即结构。",
    note="电子感来自真实电声乐器的 groove 语言（eb 脉冲/ep 反拍/ro 垫音），"
         "不依赖合成器音色——MS4 音源实证无 synth，立意随证据调整。",
)

SYMPHONY_ELECTRO = FormSpec(
    key="symphony-electro", name="电（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Electro", 600, "movement", "tonic")),
    movements=("poem-electro",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 550},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="电顶层：一个乐章。",
)

# ---------------------------------------------------------------- 微（XV）
#
# 微分音交响诗——范式采样终点：四分之一音空间。
# 诚实前提（实证）：MS4.7.8 + 捆绑音源不播放 quarter-sharp（基频实测
# 量化回落到原音），故音频由**自研加法合成**直接生成（微分音体裁本就
# 是音色性的——纯谐波合成是这类作品的正统音色），谱面记号照常导出。
POEM_MICRO = FormSpec(
    key="poem-micro", name="微（单乐章微分音交响诗）",
    scale="cyclic", genre="character-piece", style="pentatonic",
    medium="orchestral", time="4/4",
    blueprint=_bp(
        ("Field", 110, "intro", "tonic"),          # 微场：分部长音+微差拍
        ("Melody", 120, "theme", "tonic"),         # 微旋律：四分之一音级进
        ("Interference", 130, "development", "tonic"),  # 干涉场：50音分对峙
        ("Return", 110, "variation", "tonic"),     # 回归：微音程消散
        ("MicroCoda", 60, "coda", "tonic"),
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 500},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 10.0},
        register_range="hard", cross_relation="warn",
    ),
    description="微：四分之一音场——五声语法向音程内部的延伸。",
    note="微分音在谱面记 quarter-sharp/quarter-flat（五声基因的五度间"
         "四分倾斜），音频为自研加法合成（MS4 不支持微分音播放，实证）。",
)

SYMPHONY_WEI = FormSpec(
    key="symphony-wei", name="微（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Wei", 520, "movement", "tonic")),
    movements=("poem-micro",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 500},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="微顶层：一个乐章。",
)

# ---------------------------------------------------------------- 息（XVI）
#
# 对"断断续续"批评的作品级回答：无缝旋律（melodic continuity）范式。
# 一条五声长线贯穿 600 小节——乐句跨块生长（phrase_continuation 判据
# 自证），交接处后进声部以**同音重叠**接过线条（接缝消失），沉默全部
# 是声明过的气口（句尾渐弱收束 + 长度与句法对齐），hairpin 渐强渐弱
# 线作为力度呼吸桥（MS4 播放认 hairpin——实证）。
POEM_BREATH = FormSpec(
    key="poem-breath", name="息（单乐章无缝旋律交响诗）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(
        ("Breath1", 160, "theme", "tonic"),        # 长线：8 小节句+气口
        ("Breath2", 160, "variation", "tonic"),    # 加速交接（4 小节换声部）
        ("Breath3", 160, "development", "dominant"),  # 气口成为音乐（留白加长）
        ("Breath4", 120, "theme", "tonic"),        # 全奏齐线（线归一体）
    ),
    voices=(),
    checks=_checks(
        semantic="hard", blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 550},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        density={"level": "hard", "min": 12.0},
        register_range="hard", cross_relation="warn",
        # 本部自证：重启率必须低（气口工程生效的判据证据）
    ),
    description="息：一条线呼吸到底——无缝旋律范式采样。",
    note="对'断断续续'批评的正面回答：接缝（生成痕迹）与气口（结构功能）"
         "的区分，由 phrase_continuation 判据量化并在此作品上自证。",
)

SYMPHONY_XI = FormSpec(
    key="symphony-xi", name="息（单乐章顶层包装）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(("Xi", 600, "movement", "tonic")),
    movements=("poem-breath",),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 550},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
    ),
    description="息顶层：一个乐章。",
)

# ---------------------------------------------------------------- 承（第七部）
#
# PARADIGM-OF-NATURAL-GROWTH.md §五的契约：单部作品，五节依次经历五个
# 范式阶段——一部作品内的音乐史。调性螺旋：D宫→G徵→E角→B羽→D宫
# （与开头同名而音色世界全然不同：螺旋闭合）。可证伪验证点：五节的
# 判据告警分布应各不相同，否则"范式可判定"失败。
_CHENG_ROWS: tuple[tuple, ...] = (
    # (tag, 名, tonic, mode, bars, time, tempo, density, 最小节数)
    ("yuan",  "缘起", "D",  "gong", 400, "4/4",  "♩=72",  "normal",  390),  # 共性写作：回环范式
    ("liubo", "流播", "G",  "zhi",  400, "4/4",  "♩=88",  "normal",  390),  # 民族乐派：宫位轮换+色偏
    ("ning",  "凝晶", "E",  "jue",  340, "3/2",  "♩=46",  "sparse",  330),  # 音色音响：五声簇+方向悬置
    ("guijian", "归简", "B", "yu",  360, "6/8",  "♩=58",  "sparse",  350),  # 套曲节制：五段小编制
    ("duihua", "对话", "D",  "gong", 300, "4/4",  "♩=80",  "normal",  290),  # 对话体：轮替达成一致
)

CHENG_SPECS: list[FormSpec] = []
for _tag, _name, _tonic, _mode, _bars, _time, _tempo, _dens, _min in _CHENG_ROWS:
    CHENG_SPECS.append(FormSpec(
        key=f"cheng-{_tag}", name=f"承·{_name}（{_time}）",
        scale="cyclic", genre="symphony", style="pentatonic",
        medium="orchestral", time=_time,
        blueprint=_bp(
            (f"{_tag}.a", _bars // 4, "theme", "tonic"),
            (f"{_tag}.b", _bars // 3, "variation", "tonic"),
            (f"{_tag}.c", _bars // 5, "development", "dominant"),
            (f"{_tag}.d", _bars - _bars // 4 - _bars // 3 - _bars // 5,
             "coda", "tonic"),
        ),
        voices=(),
        checks=_checks(
            semantic="hard", blueprint="hard",
            scale_in_range={"level": "hard", "min_bars": _min},
            orchestral_forces={"level": "hard", "min_parts": 40,
                               "quadruple": True},
            movement_forces={"level": "hard", "min": 12},
            density={"level": "hard", "min": 16.0},
            register_range="hard", cross_relation="warn",
            single_climax="warn",
        ),
        description=f"承·{_name}：范式阶段内节。",
        note="五节各为一范式阶段；判据分布差异是本部的可证伪验证点。",
    ))

SYMPHONY_CHENG = FormSpec(
    key="symphony-cheng", name="承（五节顶层布局）",
    scale="cyclic", genre="symphony", style="pentatonic", medium="orchestral",
    time="4/4",
    blueprint=_bp(*[(f"{name}", bars, "movement", "tonic")
                    for _tag, name, _t, _m, bars, _tm, _tp, _dn, _mn
                    in _CHENG_ROWS]),
    movements=tuple(s.key for s in CHENG_SPECS),
    voices=(),
    checks=_checks(
        blueprint="hard",
        scale_in_range={"level": "hard", "min_bars": 1800},
        orchestral_forces={"level": "hard", "min_parts": 40, "quadruple": True},
        movement_tonal_arc={"level": "hard", "require_return": True,
                            "max_same_key": 2},
        movement_balance={"level": "hard", "finale_is_longest": False},
    ),
    description="承：五节=五个范式阶段，一部作品内的音乐史。",
    note="调性螺旋：D宫→G徵→E角→B羽→D宫——同名而音色世界全然不同。",
)

GENERIC = FormSpec(
    key="generic", name="未声明 / 通用",
    scale="short", genre="generic", style="generic", medium="generic",
    blueprint=(), checks=_checks(semantic="hard",
                                 density={"level": "warn", "min": 0.5}),
    voices=(), time="",
    description="没有声明 form-spec、也推断不出档位时只跑最通用的两条。",
    note="**绝不静默套用夜曲判据**。宁可少判，不可错判："
         "一把量错对象的尺子比没有尺子更危险，因为它会给出漂亮的零缺陷。",
)

ALL: tuple[FormSpec, ...] = (
    NOCTURNE_LONG, NOCTURNE_MEDIUM, INVENTION, FUGUE, VARIATION,
    ETUDE_FIGURE, BLUES_12, CHORALE, PLAINCHANT, QUPAI, SUITE,
    ROMANTIC_MINIATURE, BAROQUE_MINIATURE,
    SYMPHONY_SONATA, SYMPHONY_SLOW, SYMPHONY_SCHERZO,
    SYMPHONY_FINALE_CHORAL, SYMPHONY, SYMPHONY_GUOFENG,
    SYMPHONY_FINALE_CHORAL_V7, SYMPHONY_GUOFENG_V7,
    ZHONGMING_BELLS, ZHONGMING_FLOW, SYMPHONY_ZHONGMING,
    SYMPHONY_SHANHE,
    SILK_OVERTURE, SILK_KUCHA, SILK_DESERT, SILK_DUNHUANG, SILK_PAMIR,
    SYMPHONY_SILKROAD,
    POEM_GENESIS,
    SYMPHONY_RIVER,
    *JIEQI_SPECS, SYMPHONY_JIEQI,
    CONCERTO_YUE, SYMPHONY_YUE,
    *CHENG_SPECS, SYMPHONY_CHENG,
    POEM_CHACONNE, SYMPHONY_YAN,
    POEM_FUGUE, SYMPHONY_HUI,
    POEM_KLANG, SYMPHONY_DIAN,
    POEM_ARCH, SYMPHONY_HENG,
    POEM_PHASE, SYMPHONY_LIU,
    CONCERTO_DUE, SYMPHONY_BIAN,
    POEM_ELECTRO, SYMPHONY_ELECTRO,
    POEM_MICRO, SYMPHONY_WEI,
    POEM_BREATH, SYMPHONY_XI,
    GENERIC,
)
_BY_KEY = {s.key: s for s in ALL}


def get(key: str) -> FormSpec:
    try:
        return _BY_KEY[key]
    except KeyError:
        raise KeyError(f"没有这个曲类档位：{key}（可选：{'、'.join(_BY_KEY)}）") from None


# ---------------------------------------------------------------- 推断 / 解析

@dataclass(frozen=True)
class Resolution:
    spec: FormSpec
    explicit: bool
    reasons: tuple[str, ...] = ()

    @property
    def strict(self) -> bool:
        """是否核对蓝图。只有谱面自己声明档位时才严格。"""
        return self.explicit and self.spec.key != "generic"


def scale_of(bars: int) -> str:
    for name, (lo, hi) in SCALE_RANGES.items():
        if lo <= bars <= hi:
            return name
    return "cyclic" if bars > 240 else "miniature"


def infer(*, headers: Mapping[str, str] | None = None,
          bars: int | None = None,
          voices: Sequence[str] | None = None) -> Resolution:
    """从谱面事实推断档位。推断是**建议**，不是判决：分数不够就退回 generic。"""
    h = dict(headers or {})
    vs = tuple(voices or ())
    asked = {k: h.get(k) for k in ("genre", "style", "medium", "scale")}
    form = h.get("form") or ""
    import re
    labels = re.findall(r"([A-Za-z\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff']*)\s*\(", form)
    reasons: list[str] = []
    # 三小节以内的片段没有足够事实判断体裁：光凭「小节数落在 1–16」+「rh,lh」
    # 就能凑够分数，把两小节探针判成十二小节布鲁斯。片段就是片段，退回 generic。
    if bars is not None and bars < 4:
        return Resolution(GENERIC, False, (
            f"只有 {bars} 小节，篇幅不足以推断曲类档位",
            "退回 generic：短片段不套用任何体裁阈值",
        ))

    scored: list[tuple[int, FormSpec]] = []
    for spec in ALL:
        if spec.key == "generic":
            continue
        s = 0
        if bars is not None:
            lo, hi = spec.bar_range
            if lo <= bars <= hi:
                s += 4
                reasons.append(f"小节数 {bars} 落在 {spec.scale} 区间")
            else:
                s -= 3
        if asked["scale"] and asked["scale"] == spec.scale:
            s += 4
        if asked["style"] and asked["style"] == spec.style:
            s += 5
        if asked["medium"] and asked["medium"] == spec.medium:
            s += 5
        if asked["genre"] and asked["genre"] == spec.genre:
            s += 5
        if vs and vs == spec.voices:
            s += 2
        if labels and labels == [b.label for b in spec.blueprint]:
            s += 8
            reasons.append("段落名与蓝图逐段吻合")
        scored.append((s, spec))

    scored.sort(key=lambda t: (-t[0], t[1].key))
    best, spec = scored[0]
    # 光靠「小节数落在某区间」只有 4 分，不能据此把一小节的无头片段判成
    # 十二小节布鲁斯。至少要两类证据（篇幅 + 声部/风格/编制/段落名）才认。
    if best < 6:
        return Resolution(GENERIC, False, (
            "没有声明 # form-spec，谱面事实也不足以推断档位",
            "退回 generic：只跑语义审计与最低密度，不核对蓝图、不套用任何体裁判据",
        ))
    return Resolution(spec, False, (
        f"未声明 # form-spec，按谱面事实推断为 {spec.name}（匹配分 {best}）",
        "推断档位只跑通用判据；要严格核对段落配方请显式写 # form-spec: " + spec.key,
        *dict.fromkeys(reasons),
    ))


def resolve(name: str | None = None, *, headers: Mapping[str, str] | None = None,
            bars: int | None = None,
            voices: Sequence[str] | None = None) -> Resolution:
    """显式声明优先；写错的档位直接报错，不静默降级。"""
    h = dict(headers or {})
    key = name or h.get("form-spec") or h.get("formSpec")
    if key:
        spec = get(key.strip())
        return Resolution(spec, True, (f"谱面显式声明 # form-spec: {spec.key}",))
    return infer(headers=h, bars=bars, voices=voices)


def describe() -> str:
    lines = ["曲类档位（四维：篇幅 / 内容 / 风格 / 种类）", ""]
    for s in ALL:
        lines.append(f"[{s.key:16s}] {s.name}")
        lines.append(f"    {s.scale:10s} / {s.genre:16s} / {s.style:16s} / {s.medium}")
        lines.append(f"    {s.bar_range[0]}–{s.bar_range[1]} 小节 · "
                     f"{len(s.blueprint)} 段 · 声部 {','.join(s.voices) or '不限'}")
        lines.append(f"    启用判据：{'、'.join(s.enabled()) or '无'}")
        lines.append("")
    lines.append("判据默认全关；只有显式声明 # form-spec 才核对蓝图。")
    return "\n".join(lines)
