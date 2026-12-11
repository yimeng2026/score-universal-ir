"""作品计划：《战无不胜》—— 四乐章 + 合唱终曲，四管大型编制 + 色彩乐器 + SATB。

中心思想「激越」。与《金蛇狂舞》同源在锣鼓气概与昂扬精神，不共用任何素材。

这份计划是 #32 的**全局层**。它决定：多少乐章、每乐章多少小节、每个段落什么
调性、每个 part 在哪一段出现。音符由 `gen_orch` 的填充器写，这里一个音都不写。

为什么计划要落在代码里而不是散文里
----------------------------------
「马勒级篇幅」「四管编制」「中国语汇」这些说法在散文里不可执行。判据
`orchestral_forces` 要 ≥40 个分谱且四管齐全，`chorus_forces` 要 SATB 四部
带歌词，`scale_in_range` 要终曲 ≥400 小节 —— 这些都是**数得出来的数**。
计划里的每一个数字都必须能直接喂给判据，否则「按最豪华规格」这句话永远
无法验收。

中国语汇怎么落到可执行的东西上
------------------------------
「中国语汇」不是一个可以靠感觉验收的属性，所以这里把它拆成**可判定的成分**：

* **音阶**：五声（宫商角徵羽）为主，七声只在展开部与合唱高潮出现。
  判据是 `scale_pcs` 与实际音高集合的重合度，不是「听起来像不像」。
* **板式**：慢板用「一板三眼」（4/4）、谐谑曲用「一板一眼」（2/4）、
  终曲用「有板无眼」加速段。板式是**拍号与速度**的组合，可判定。
* **锣鼓经**：打击乐声部的节奏型取自「急急风」「四击头」「水底鱼」等
  锣鼓经的典型节奏，落在时值网格上 —— 网格是代码给的，所以它们天然对齐。
* **主题原创**：所有旋律动机在本文件里由代码生成，**不引用任何现成旋律**。
  与《金蛇狂舞》的关系是同源气质（锣鼓、昂扬），不是同素材。
* **中心思想「激越」**：体现在板式速度（出征 132 / 鏖战 160）、锣鼓经密度、
  以及终曲歌词的金鼓意象上；慢板（誓师）作为张弛对比存在，不改整体气质。

主题素材的来源约束（用户确认）：完全原创，不引任何现成旋律。
篇幅约束（用户确认）：比普通交响乐大 —— 四乐章 1880 小节，四管全编制。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from fractions import Fraction

from . import gen_orch as G
from . import instruments as I

# ---------------------------------------------------------------------------
# 编制：四管 + 色彩乐器 + SATB
# ---------------------------------------------------------------------------

# 每个条目是 (part id, 乐器 key, 角色)。角色决定填充时用哪种起草器。
# 顺序按乐器表的 order 排（审计的 order_mismatch 判的就是这个次序），
# 所以这里**不手工排序**，交给 `sorted(by=I.BY_KEY[key].order)`。
FORCES: tuple[tuple[str, str, str], ...] = (
    # —— 木管（四管：长笛 4、双簧管 4、单簧管 4、大管 4，变体计入）——
    ("pic1", "piccolo", "color"),
    ("fl1", "flute", "melody"),
    ("fl2", "flute", "melody"),
    ("fl3", "flute", "harmony"),
    ("fl4", "flute", "harmony"),
    ("ob1", "oboe", "melody"),
    ("ob2", "oboe", "melody"),
    ("ob3", "oboe", "harmony"),
    ("ob4", "oboe", "harmony"),
    ("eh", "english-horn", "color"),
    ("cl1", "clarinet", "melody"),
    ("cl2", "clarinet", "melody"),
    ("cl3", "clarinet", "harmony"),
    ("cl4", "clarinet", "harmony"),
    ("ebcl", "eb-clarinet", "color"),
    ("bcl", "bass-clarinet", "harmony"),
    ("fg1", "bassoon", "harmony"),
    ("fg2", "bassoon", "harmony"),
    ("fg3", "bassoon", "harmony"),
    ("fg4", "bassoon", "bass"),
    ("cfg", "contrabassoon", "bass"),
    # —— 铜管（圆号 4、小号 4、长号 3、大号）——
    ("hn1", "horn", "harmony"),
    ("hn2", "horn", "harmony"),
    ("hn3", "horn", "harmony"),
    ("hn4", "horn", "harmony"),
    ("tp1", "trumpet", "melody"),
    ("tp2", "trumpet", "melody"),
    ("tp3", "trumpet", "harmony"),
    ("tp4", "trumpet", "harmony"),
    ("tbn1", "trombone", "harmony"),
    ("tbn2", "trombone", "harmony"),
    ("tbn3", "trombone", "harmony"),
    ("tba", "tuba", "bass"),
    # —— 打击乐与色彩乐器 ——
    ("timp", "timpani", "bass"),
    ("sd", "snare", "color"),
    ("bd", "bass-drum", "color"),
    ("cym", "cymbals", "color"),
    ("tri", "triangle", "color"),
    ("tam", "tam-tam", "color"),
    ("glock", "glockenspiel", "color"),
    ("xylo", "xylophone", "color"),
    ("tb", "tubular-bells", "color"),
    ("vib", "vibraphone", "color"),
    ("mar", "marimba", "color"),
    ("hp", "harp", "color"),
    ("cel", "celesta", "color"),
    # —— 电子组（XIV《电》：电子乐器与交响乐的 fusion 协奏）——
    ("ep", "electric-piano", "harmony"),
    ("eg", "electric-guitar", "melody"),
    ("eb", "electric-bass", "bass"),
    ("ro", "reed-organ", "harmony"),
    ("tqp", "toy-piano", "color"),
    # —— 弦乐 ——
    ("vn1", "violin", "melody"),
    ("vn2", "violin", "melody"),
    ("va", "viola", "harmony"),
    ("vc", "cello", "harmony"),
    ("cb", "contrabass", "bass"),
    # —— 合唱（SATB）——
    ("sop", "soprano", "melody"),
    ("alt", "alto", "harmony"),
    ("ten", "tenor", "harmony"),
    ("bs", "bass-voice", "bass"),
)


def part_plans() -> list[G.PartPlan]:
    """编制 → PartPlan 列表，按乐器表次序排。"""
    rows = [(I.BY_KEY[k].order, pid, k, role) for pid, k, role in FORCES]
    rows.sort()
    return [G.PartPlan(id=pid, instrument=k, family=I.BY_KEY[k].family, role=role)
            for _, pid, k, role in rows]


# ---------------------------------------------------------------------------
# 乐章
# ---------------------------------------------------------------------------

@dataclass
class Movement:
    index: int
    form: str                 # forms.py 的档位 key
    title: str
    tonic: str                # 主音，如 "D"
    mode: str                 # "gong"（宫调式）/ "yu"（羽调式）/ "shang" / "zhi" / "jue"
    bars: int
    time: str
    tempo: str
    density: str = "normal"
    texture: str = "normal"
    has_chorus: bool = False

    def to_dict(self) -> dict:
        return self.__dict__.copy()


# 四乐章 + 合唱终曲。篇幅按 `forms` 档位的 `scale_in_range` 下限定：
# 终曲 ≥400 小节；前三乐章按马勒的比例给足，总长远超一般交响曲。
MOVEMENTS: tuple[Movement, ...] = (
    # bars 字段是文档值，实际分配由 _movement_bars(total_bars) 按蓝图权重算。
    Movement(1, "symphony-sonata", "第一乐章 · 出征",
             "D", "gong", 460, "4/4", "♩=132", density="normal", texture="normal"),
    Movement(2, "symphony-slow", "第二乐章 · 誓师",
             "G", "yu", 345, "3/4", "♩=58", density="sparse", texture="sparse"),
    Movement(3, "symphony-scherzo", "第三乐章 · 鏖战",
             "A", "shang", 276, "2/4", "♩=160", density="dense", texture="dense"),
    Movement(4, "symphony-finale-choral", "第四乐章 · 战无不胜",
             "D", "gong", 919, "4/4", "♩=96", density="normal", texture="normal",
             has_chorus=True),
)


# ---------------------------------------------------------------------------
# 五声与七声
# ---------------------------------------------------------------------------

# 五声音阶的五个音级（相对主音的半音数）。宫商角徵羽 = 0 2 4 7 9。
_PENTA = (0, 2, 4, 7, 9)
# 七声（清乐）：加清角（5）与变宫（11）。
_HEPTA = (0, 2, 4, 5, 7, 9, 11)
# 羽调式：把宫的 0 当作羽，实际主音是 9。
_MODE_ROOT = {"gong": 0, "shang": 2, "jue": 4, "zhi": 7, "yu": 9}

_PC_NAME = {0: "C", 1: "C#", 2: "D", 3: "Eb", 4: "E", 5: "F",
            6: "F#", 7: "G", 8: "Ab", 9: "A", 10: "Bb", 11: "B"}


def scale_of(tonic: str, mode: str, hepta: bool = False) -> list[str]:
    """调式 → 音名列表（不含八度），**按宫-商-角-徵-羽的音级顺序**返回。

    五声/七声的差别是**可判定的**：`hepta=False` 时结果恰好 5 个音，
    `hepta=True` 时恰好 7 个。测试断言这一点，而不是断言「听起来像中国」。

    这里有两个曾经都错、现在必须钉住的地方：

    1. **偏移要减不要加**。`tonic` 是这个调式的**主音**（比如「A 商」的主音是 A，
       也就是商音落在 A 上）。宫音在商音**下方**大二度，所以 宫 = 主音 − 偏移。
       第一版写成 `root + off`，于是「A 商」被算成以 B 为宫的五声（B C# D# F# G#），
       「G 羽」被算成以 E 为宫 —— 三四乐章的和弦整套不是本调，只是自洽地错着。
    2. **返回要按音级顺序，不能按音级编号排序**。`_PROGRESSIONS` 里的级数是
       「0=宫 1=商 2=角 3=徵 4=羽」，`chord_for` 直接拿 `pcs[deg]` 取根音；
       若返回按 pc 排序的集合，降号调（如 B♭ 宫 = C D F G B♭）的级数就全错位。
    """
    base = I.name_to_midi(f"{tonic}4")
    if base is None:
        base = 62
    root = base % 12
    steps = _HEPTA if hepta else _PENTA
    off = _MODE_ROOT.get(mode, 0)
    gong = (root - off) % 12                      # 宫音 = 主音 − 调式偏移
    return [_PC_NAME[(gong + s) % 12] for s in steps]


# ---------------------------------------------------------------------------
# 和声骨架
# ---------------------------------------------------------------------------

# 每个段落的和声进行（相对调式的级数，用五声内的音）。
# 这些进行是**原创**的：按「起-承-转-合」的四句结构排，不取自任何现成作品。
_PROGRESSIONS: dict[str, tuple[tuple[int, int], ...]] = {
    # (五声音级下标, 音程类型) —— 0=宫 1=商 2=角 3=徵 4=羽
    "theme": ((0, 0), (3, 0), (4, 1), (0, 0), (1, 0), (3, 0), (4, 1), (0, 0)),
    "transition": ((0, 0), (1, 0), (2, 0), (3, 0), (4, 1), (3, 0), (1, 0), (3, 0)),
    "development": ((4, 1), (1, 0), (3, 0), (2, 0), (4, 1), (0, 0), (3, 0), (1, 0)),
    "closing": ((3, 0), (0, 0), (3, 0), (0, 0), (4, 1), (3, 0), (0, 0), (0, 0)),
    "coda": ((0, 0), (3, 0), (0, 0), (3, 0), (0, 0), (0, 0), (0, 0), (0, 0)),
    "intro": ((0, 0), (0, 0), (3, 0), (0, 0), (4, 1), (0, 0), (3, 0), (0, 0)),
    "fugato": ((0, 0), (3, 0), (4, 1), (1, 0), (3, 0), (0, 0), (4, 1), (3, 0)),
    "fugue": ((0, 0), (4, 1), (3, 0), (0, 0), (1, 0), (3, 0), (4, 1), (0, 0)),
    "episode": ((2, 0), (3, 0), (4, 1), (2, 0), (1, 0), (3, 0), (2, 0), (1, 0)),
    "variation": ((0, 0), (1, 0), (3, 0), (4, 1), (0, 0), (3, 0), (4, 1), (0, 0)),
    "scherzo": ((0, 0), (3, 0), (0, 0), (4, 1), (0, 0), (3, 0), (4, 1), (0, 0)),
    "trio": ((2, 0), (3, 0), (2, 0), (4, 1), (2, 0), (3, 0), (4, 1), (2, 0)),
}


# 复合动机：两个对比细胞构成「对答呼应」（同源《金蛇狂舞》的技法，音高轮廓完全原创）。
# 下标是五声音级 0=宫 1=商 2=角 3=徵 4=羽。
#   α 出征问句：宫-徵-羽-徵，停在属音「徵」——开放、悬而未决
#   β 决胜答句：羽-徵-商-宫，停在主音「宫」——收束、落定
# 两细胞共享「徵-羽」核心（下标 3、4），同源而对比，合起来是完整的问答乐句。
_MOTIF_CELLS: dict[str, tuple[int, ...]] = {
    "alpha": (0, 3, 4, 3),
    "beta": (4, 3, 1, 0),
}


def chord_for(tonic: str, mode: str, role: str, bar_in_section: int, *,
              seq: int = 0, cadence: int | None = None,
              hepta: bool = False) -> str:
    """某段第 n 小节的和弦名。

    `seq` 是整句的级数位移（模进），`cadence` 非空时强制作终止级数
    （0=宫 全终止，3=徵 半终止）。两者都由 `harmony_for_section` 按句法给，
    缺省 0/None 时行为与旧版完全一致。

    和弦**按五声音级叠置**（根音 + 隔一个音级 + 再隔一个音级），而不是照十二
    平均律补大三/小三度。理由是可判定的：G 五声（G A B D E）上按三度叠置的
    「B 大三和弦」= B D# F#，三个音里两个在调外 —— 伴奏一按，旋律里的 D 就与
    D# 撞半音（实测这种冲突一次报 26 条）。按音级叠置得到 B D E / G B E 这类
    和音，全部在调内，也正是五声语汇本来的写法（四度、五度叠置的开放和音）。

    性质名由**实际音程**回推（`_INTERVALS` 里查得到就写清楚），所以下游
    `figure.chord_tones` 拿到的和弦骨架与谱面听到的完全一致。
    """
    prog = _PROGRESSIONS.get(role, _PROGRESSIONS["theme"])
    deg, qual = prog[bar_in_section % len(prog)]
    if cadence is not None:
        deg = cadence
    elif seq:
        deg = (deg + seq) % 5
    sc = scale_of(tonic, mode, hepta)
    n = len(sc)
    if n < 3:                                   # 防御：调式表异常时退回旧行为
        name = sc[deg % n]
        return f"{name}-{'min' if qual else 'maj'}"
    root = sc[deg % n]
    third = sc[(deg + 2) % n]
    fifth = sc[(deg + 4) % n]

    def _pc(name: str) -> int | None:
        m = I.name_to_midi(f"{name}4")
        return None if m is None else m % 12

    r, t, f = _pc(root), _pc(third), _pc(fifth)
    if r is None or t is None or f is None:
        return f"{root}-{'min' if qual else 'maj'}"
    key = ((t - r) % 12, (f - r) % 12)
    return f"{root}-{_QUALITY_BY_INTERVALS.get(key, 'maj')}"


# 音程对 → 性质名。与 `figure._INTERVALS` 一一对应；查不到的性质按大三处理。
_QUALITY_BY_INTERVALS: dict[tuple[int, int], str] = {
    (4, 7): "maj",
    (3, 7): "min",
    (5, 7): "sus",
    (2, 7): "sus2",
    (4, 9): "6",
    (3, 9): "m6",
    (5, 9): "sus6",
    (5, 10): "q4",
    (4, 6): "dim",
    (3, 6): "dim",
    (4, 8): "aug",
}


# ---------------------------------------------------------------------------
# 段落内的和声句法：模进 + 终止
# ---------------------------------------------------------------------------
# 只有一张 `_PROGRESSIONS` 是不够的。它是 8 小节的**一句**，而段落动辄 70~207
# 小节 —— 直接按 `% 8` 取，一个段落里同一串 8 小节和弦要原样走十几遍，配器又
# 整段不变，于是谱面成了「8 小节循环 × N」。实测终曲 1490–1820 共 330 小节里
# 全奏签名只有 24 种，其中一个小节原样出现 44 次：这不是音乐，是复制粘贴。
#
# 补的是把一句抬成一段的**句法**，两级位移，都是确定的整数运算：
#
# * **句级模进**（每 8 小节一层）：`_SEQ_PHRASE = (0,1,2,1)`，起-承-转-合。
#   第 3 句上移两级（转，离调感最强），第 4 句回落一级准备终止。
# * **句组级模进**（每 32 小节一层）：`_SEQ_UNIT = (0,1,2,1,3,2,1,0)`，
#   一条跨 256 小节的拱形 —— 中段推到最高点，末段逐级回落到原位。
#   两级相加再 mod 5，所以相邻句不同、整段又不离开主调。
# * **句组交替**：奇数句组换用对比进行（主题组↔连接组、展开组↔收束组），
#   段落内部因此有「陈述—对比—收束」的小型曲式，而不是一条进行到底。
# * **终止**：句组第 2 句末落徵（半终止），第 4 句末落宫（全终止）；
#   段落最后一小节强制落主音，给段落一个真正的收束点。
_SEQ_PHRASE: tuple[int, ...] = (0, 1, 2, 1)
_SEQ_UNIT: tuple[int, ...] = (0, 1, 2, 1, 3, 2, 1, 0)
_CADENCE_AT: dict[int, int] = {1: 3, 3: 0}          # 句组内句序 → 终止级数

# 句组交替：奇数句组用对比进行。键与值都必须在 `_PROGRESSIONS` 里。
_CONTRAST: dict[str, str] = {
    "theme": "transition", "transition": "theme",
    "development": "closing", "closing": "development",
    "intro": "theme", "coda": "theme",
    "fugato": "fugue", "fugue": "fugato",
    "episode": "development", "variation": "theme",
    "scherzo": "trio", "trio": "scherzo",
}


def harmony_for_section(tonic: str, mode: str, role: str, n_bars: int) -> list[str]:
    """一个段落的完整和弦序列（逐小节），长度恰为 `n_bars`。

    生成与审计共用这一条路径：谱面里的 `# chords:`、伴奏的音级、主题的强拍
    都从这里取，不存在「计划一套、谱面另一套」。
    """
    prog = _PROGRESSIONS.get(role, _PROGRESSIONS["theme"])
    phrase = len(prog) or 8
    out: list[str] = []
    for i in range(n_bars):
        k = i // phrase                 # 句号
        u, ki = k // 4, k % 4           # 句组号 / 句组内句序
        seq = (_SEQ_UNIT[u % len(_SEQ_UNIT)] + _SEQ_PHRASE[ki]) % 5
        sec = role if u % 2 == 0 else _CONTRAST.get(role, role)
        cadence = None
        if i % phrase == phrase - 1:    # 句末才有终止，句中是半终止/全终止交替
            cadence = _CADENCE_AT.get(ki)
        if i == n_bars - 1:             # 段落末：落主音
            cadence = 0
        out.append(chord_for(tonic, mode, sec, i, seq=seq, cadence=cadence))
    return out


# ---------------------------------------------------------------------------
# 计划
# ---------------------------------------------------------------------------

BLOCK_BARS = 8
# 总小节数：顶层 `symphony` 档位 `scale_in_range.min_bars` 是 1600（硬判据），
# 取 1600 正好压线。改这个数之前先看 forms.get("symphony").checks。
TOTAL_BARS = 2000


def _movement_bars(total_bars: int, spec_key: str = "symphony") -> list[int]:
    """按顶层档位（默认 `symphony`）的蓝图权重把总小节数摊到四个乐章。

    `spec_key` 可指向别的顶层布局档位（如 v6 的 `symphony-guofeng`，终曲重平衡到
    35%）——只要该档 `# form:` 与判据同源，`_blueprint` 就会用**同一份蓝图**核对，
    不会误报。默认 `"symphony"` 时与旧版逐字一致，v5 行为不变。

    为什么不写死每乐章多少小节：`structure_orch._blueprint` 是硬判据，它拿
    谱面声明的 `# form:` 段落小节数与**档位蓝图按比例算出的**小节数逐段比对。
    写死的比例（MOVEMENTS 里的 bars 字段只是文档值）与蓝图（200:150:120:400）
    不一致，判据必报。

    「计划与判据用同一份蓝图」是这一层的设计前提 —— 所以计划的小节分配必须
    从蓝图算，而不是从作曲家的直觉写。TOTAL_BARS=2000 时分配到四乐章约
    460/345/276/919，终曲近 920 小节，篇幅远超一般交响曲。
    """
    from . import forms
    bp = forms.get(spec_key).blueprint
    total_w = sum(b.weight for b in bp) or 1
    exact = [total_bars * b.weight / total_w for b in bp]
    base = [int(x) for x in exact]
    left = total_bars - sum(base)
    order = sorted(range(len(exact)), key=lambda i: -(exact[i] - base[i]))
    for i in order[:left]:
        base[i] += 1
    return base


def build_plan(*, movements: tuple[Movement, ...] = MOVEMENTS,
               block_bars: int = BLOCK_BARS,
               total_bars: int = TOTAL_BARS,
               form_spec: str = "symphony",
               orch_profile: str = "default") -> G.Plan:
    """全局层：四乐章 → 段落 → 8 小节块。

    `form_spec` 选**顶层布局档位**（默认 `symphony`；v6 用 `symphony-guofeng` 改比例）。
    乐章小节数由该档蓝图权重决定（见 `_movement_bars`），乐章内的段落按各自
    档位的蓝图摊到该乐章的小节数上 —— 两级都读 `forms`，所以计划不会写出一个
    判据不认的曲式。`orch_profile` 切换编排作用域（ orchestration.set_mv_profile），
    让同键位 (movement, section) 的作品互不覆盖。
    """
    from . import forms
    from . import orchestration as ORCH
    ORCH.set_mv_profile(orch_profile)

    plan = G.Plan(title="战无不胜", composer="ScoreIR")
    plan.parts = part_plans()
    plan.form_spec = form_spec
    idx = 0
    bar_cursor = 0
    bars_by_mv = _movement_bars(total_bars, form_spec)
    plan.form_sections = list(zip(
        [b.label for b in forms.get(form_spec).blueprint], bars_by_mv))
    for (label, _bars), mv, mv_bars in zip(plan.form_sections, movements, bars_by_mv):
        plan.movement_meta.append(
            (mv.index, label, bar_cursor, f"{mv.tonic} {mv.mode}", mv.time, mv.tempo))
        spec = forms.get(mv.form)
        total_w = sum(b.weight for b in spec.blueprint) or 1
        # 最大余数法：先给整数部分，再把余数从大到小各补 1
        exact = [mv_bars * b.weight / total_w for b in spec.blueprint]
        base = [int(x) for x in exact]
        left = mv_bars - sum(base)
        order = sorted(range(len(exact)), key=lambda i: -(exact[i] - base[i]))
        for i in order[:left]:
            base[i] += 1
        sec_start = 0
        for bp, n in zip(spec.blueprint, base):
            # 整段一次算好和声（含句级/句组级模进与终止），块只是切片。
            harm = harmony_for_section(mv.tonic, mv.mode, bp.role, n)
            span = (bar_cursor + sec_start, bar_cursor + sec_start + n)
            for lo in range(0, n, block_bars):
                take = min(block_bars, n - lo)
                if take <= 0:
                    continue
                idx += 1
                chords = harm[lo:lo + take]
                # 配器疏密走唯一事实源（orchestration 模块）：按段落给声部组层级，
                # 并在段落内部按相对位置加厚/留白（span 传入段落范围）。
                from . import orchestration as ORCH
                active = ORCH.active_ids(bp.label, mv.index, span[0] + lo,
                                         plan.parts, has_chorus=mv.has_chorus,
                                         span=span)
                plan.blocks.append(G.Block(
                    index=idx, movement=mv.index, section=bp.label,
                    start_bar=bar_cursor + sec_start + lo,
                    end_bar=bar_cursor + sec_start + lo + take,
                    key=f"{mv.tonic} {mv.mode}", time=mv.time,
                    chords=chords, texture=mv.texture, active=active,
                    section_bars=n, section_offset=lo))
            sec_start += n
        bar_cursor += mv_bars
    return plan


def densities(plan: G.Plan) -> dict[int, str]:
    """每块用哪种时值网格。慢板稀疏、谐谑曲密集、终曲正常。"""
    by_mv = {m.index: m.density for m in MOVEMENTS}
    return {b.index: by_mv.get(b.movement, "normal") for b in plan.blocks}


# 力度轮廓：段落 → 基础力度（唯一事实源，生成与导出共用）。
# 值取 MusicXML 标准力度记号，渲染器与导出器都认这一套。
_DYNAMIC_BY_SECTION: dict[str, str] = {
    "Intro": "mp",
    "Expo.P": "f", "Expo.TR": "ff", "Expo.S": "f", "Expo.C": "ff",
    "Dev": "ff", "Fugato": "ff", "Fugue": "sfz",
    "Recap.P": "f", "Recap.S": "ff",
    "B": "mp", "A": "mf", "A'": "f", "A''": "ff",
    "Solo": "p",
    "Chorale": "mf", "Chorale'": "f",
    "Coda": "ff",
    # —— 编钟·华夏 ——
    "Cluster": "f", "Echo": "mf", "Bell": "mp",
    "Stream": "mf", "Pipa": "p",
}

# 乐章层面的力度底色：慢板乐章整体偏弱，终曲整体强。
_MOVEMENT_DYNAMIC_FLOOR: dict[int, str] = {1: "f", 2: "p", 3: "f", 4: "f"}
_DYNAMIC_ORDER = ("ppp", "pp", "p", "mp", "mf", "f", "ff", "fff")


def _dyn_rank(d: str) -> int:
    base = d.lstrip("sfz") or d
    return _DYNAMIC_ORDER.index(base) if base in _DYNAMIC_ORDER else 4


def dynamics_for(block, bar_in_block: int = 0) -> str:
    """这一块（及块内位置）的力度记号。

    激越不是全程一个 f —— 交响乐的力度必须有落差：呈示 f、展开 ff、高潮 sfz、
    慢板 p/mp、收束 ff。段落决定基础力度，乐章定底色（慢板不超过 mf），
    块内首小节标出、其余留空（力度记号写在变化点，不每小节重复）。

    这是代码算的唯一事实源：起草、conform、导出都从这里取，不让 LLM 自由发挥。
    """
    base = _DYNAMIC_BY_SECTION.get(block.section, "f")
    floor = _MOVEMENT_DYNAMIC_FLOOR.get(block.movement, "f")
    # 终曲尾声：151 小节一路 ff 就等于没有力度。按段内位置分三级往上顶，
    # 最后三分之一到 fff —— 这是全曲唯一的 fff，收束才真的落地。
    if block.section == "Coda":
        p = block.progress
        base = "f" if p < 0.28 else ("ff" if p < 0.62 else "fff")
    # 慢板乐章（底色 p）压低：把 f/ff 降到 mf，保持 p/mp 原样。
    # 这条必须放在 Coda 曲线**之后**：慢板也有尾声，不能因为尾声要顶上去就把
    # 慢板的底色破了（判据 `slow_movement_damped` 就是这么量的）。
    if _dyn_rank(floor) <= _dyn_rank("p") and _dyn_rank(base) > _dyn_rank("mf"):
        base = "mf"
    # 展开部与赋格的块首给一次强击（sfz），块内其余回到基础力度
    if bar_in_block == 0 and block.section in ("Fugue", "Dev", "Expo.C"):
        return "sfz"
    return base if bar_in_block == 0 else ""


def expression_for(block, part) -> dict:
    """这一块这个声部的句法/演奏法/发卡线（唯一事实源，conform 据此附加）。

    * 跳音：鏖战（谐谑乐章）短促锋利，全声部跳音。
    * 重音：激越段（小结尾/展开/再现主部/尾声）每小节首拍重音，慢板不加。
    * 连音线：抒情歌唱段（副部/慢板变奏/合唱/独奏）给**领奏**旋律声部按 2 小节分句。
    * 发卡线：推向高潮的段落 cresc、收束段落 dim。
    """
    from . import orchestration as ORCH

    sec = block.section
    mv = block.movement
    staccato = (mv == 3)
    accent = mv != 2 and sec in ("Expo.C", "Dev", "Recap.P", "Coda")
    lead = ORCH.is_lead(sec, mv, block.start_bar, part)
    slur_bars = 2 if (lead and sec in (
        "Expo.S", "Recap.S", "A", "B", "Chorale", "Chorale'", "Solo")) else 0
    if sec in ("Expo.TR", "Dev", "Expo.C", "A''"):
        hairpin = "cresc"
    elif sec == "Coda":
        # 尾声不再是"一路渐弱"：中段收（留白），末段再推上去。
        p = block.progress
        hairpin = "cresc" if p >= 0.60 else ("dim" if 0.28 <= p < 0.55 else "")
    elif sec in ("Chorale'",):
        hairpin = "cresc"
    else:
        hairpin = ""
    return {"slur_bars": slur_bars, "accent": accent,
            "staccato": staccato, "hairpin": hairpin}


def summary(plan: G.Plan) -> dict:
    by_mv: dict[int, int] = {}
    for b in plan.blocks:
        by_mv[b.movement] = by_mv.get(b.movement, 0) + b.bars
    return {
        "title": plan.title,
        "parts": len(plan.parts),
        "blocks": len(plan.blocks),
        "bars": plan.bars,
        "barsByMovement": by_mv,
        "movements": [m.to_dict() for m in MOVEMENTS],
        "families": sorted({p.family for p in plan.parts}),
        "vocalParts": [p.id for p in plan.parts if p.family == "voice"],
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    from pathlib import Path
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default="artifacts/plan.json")
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args(argv)
    plan = build_plan()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    print(json.dumps(summary(plan), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
