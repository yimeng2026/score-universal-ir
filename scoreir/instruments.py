"""乐队编制的**唯一事实源**：乐器、移调、谱号、音域、总谱次序。

为什么必须是单独一个模块
------------------------
一份交响总谱里，同一个音高事实会被四处读到：

    * 渲染：这件乐器写在哪片谱表、用什么谱号、谱号前画几个升降号、
      分谱里的音要不要移调；
    * 语义审计：写的音在不在音域里、移调之后实音是什么、有没有和别的声部
      撞成交叉关系；
    * 生成：模型提案时必须知道「圆号写 C4 实音是 F3」；
    * 分谱抽取：分谱上的乐器名、缩写、换页时的缩写。

四处各写一套映射，就会得到上一轮 `d=1` 那种病：**字面认 A、渲染认 B、判据认 C**，
三层都不报错，合起来是错的。所以这里只放定义与纯函数，不放判定结论、不放绘制代码。

移调用**音程**表示，不用半音数
------------------------------
只记半音数会丢拼写：降 B 单簧管「实音 = 写谱音 - 大二度」，若只记 -2，
实音 E♭ 会被移成写谱 D♯ 而不是 F。移调必须同时知道**半音数**与**自然音级数**，
才能把 E♭ 正确移成 F。所以每件移调乐器记一对 `(semitones, steps)`：

    降 B 单簧管  (-2, -1)   实音 = 写谱音 - 大二度
    F 调圆号     (-7, -4)   实音 = 写谱音 - 纯五度
    低音单簧管   (-14, -8)  实音 = 写谱音 - 大九度
    低音提琴     (-12, -7)  实音 = 写谱音 - 纯八度
    短笛 / 钢片琴 (+12, +7)  实音 = 写谱音 + 纯八度

谱号与「换谱号」是**记谱事实**，不是推断
--------------------------------------
中提琴用中音谱号、大提琴高音区用次中音谱号——这些由谱面显式写（`# clef:`），
本模块只提供默认值与合法值。**不自动换谱号**：自动换会让已交付的谱面一夜变样，
而演奏者读的是写出来的谱（与 `staff=` 跨谱表同一条纪律）。

音域给两档：舒适区与极限
------------------------
越出舒适区只是「慎用」（警告），越出极限才是「写不出来」（硬缺陷）。
把两档合成一档，要么把低音提琴的 C1 判成缺陷，要么把长笛的 C3 判成合法。

本模块不做判定
--------------
`range_level()` 只回答「在舒适区 / 在边缘 / 出界」，严重度由审计层决定 ——
与 `pedal_ornament.py`、`crossstaff.py` 同一分工。
"""

from __future__ import annotations

import html as _html
import re
import unicodedata as _unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

# --------------------------------------------------------------------------
# 音高换算。这里只用最小的一套；`engine.name_to_midi` 认不了重升降号，
# 而移调之后完全可能出现重升（写谱 G𝄪），所以不复用它。
# --------------------------------------------------------------------------

LETTERS = "CDEFGAB"
LETTER_SEMITONE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# 主音字母 → 大调谱号的五度偏移（C=0, G=1, D=2, A=3, E=4, B=5, F=-1）。
# 用「字母 + 升降」算五度，而不是用音级算：后者会把升 F 大调算成降 G 大调。
_MAJOR_FIFTHS = {"C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F": -1}

# 五度 → (主音字母, 升降号)。大调表；小调取关系大调再退回两个自然音级。
_FIFTHS_TONIC = {
    0: ("C", 0), 1: ("G", 0), 2: ("D", 0), 3: ("A", 0), 4: ("E", 0),
    5: ("B", 0), 6: ("F", 1), 7: ("C", 1),
    -1: ("F", 0), -2: ("B", -1), -3: ("E", -1), -4: ("A", -1),
    -5: ("D", -1), -6: ("G", -1), -7: ("C", -1),
}

CLEFS: tuple[str, ...] = ("treble", "bass", "alto", "tenor", "percussion", "treble-8vb")

# 谱号的中线音级（自然音级 = 八度 * 7 + 字母序）。渲染与审计共用这一份：
# 「这个音在这片谱表上要挂几根加线」必须只有一套算法。
# 底线：高音 E4=30、低音 G2=18、中音 F3=24、次中音 D3=22。
CLEF_BOTTOM_STEP: dict[str, int] = {
    "treble": 30,      # 底线 E4
    "bass": 18,        # 底线 G2
    "alto": 24,        # 底线 F3（中音谱号：C4 在第三线）
    "tenor": 22,       # 底线 D3（次中音谱号：C4 在第四线）
    "treble-8vb": 30,  # 记谱同高音谱表，实音低八度（男高音常用）
    "treble-8va": 30,  # 记谱同高音谱表，实音高八度
    "bass-8vb": 18,    # 记谱同低音谱表，实音低八度（低音提琴 / 低音单簧管常见）
    "bass-8va": 18,    # 记谱同低音谱表，实音高八度
    "percussion": 30,  # 无音高打击乐：五线位置由谱面自定，只用于占位
}

# 家族自上而下的次序。总谱排列与括号分组都按它。
FAMILIES: tuple[str, ...] = (
    "woodwind", "brass", "percussion", "keyboard", "voice", "strings")

FAMILY_LABEL = {
    "woodwind": "木管", "brass": "铜管", "percussion": "打击乐",
    "keyboard": "键盘与竖琴", "voice": "人声", "strings": "弦乐",
}

# 判据代码（真正的登记在 audit_sem.py / audit.py / structure.py，这里只给名字，
# 避免与那些模块循环 import —— 与 crossstaff.py 同一做法）
CODE_RANGE_EDGE = "instrument_range_edge"
CODE_RANGE_OUT = "instrument_range_out"
CODE_TRANSPOSE_MISMATCH = "transpose_mismatch"
CODE_CLEF_MISMATCH = "clef_mismatch"
CODE_UNKNOWN_INSTRUMENT = "unknown_instrument"


@dataclass(frozen=True)
class Instrument:
    """一件乐器（不是一位演奏者）。`fl1` / `fl2` 共用同一件乐器定义。"""

    key: str                       # 唯一 id，如 "clarinet"
    name: str                      # 中文全名（总谱首行用）
    abbrev: str                    # 缩写（换系统后用）
    family: str
    clef: str = "treble"           # 默认记谱谱号
    # 移调：实音 = 写谱音 + (semitones, steps)。steps 是自然音级数。
    semitones: int = 0
    steps: int = 0
    low: int = 60                  # 舒适音域（**实音** MIDI，与移调无关）
    high: int = 84
    abs_low: int = 55              # 极限音域（**实音** MIDI）
    abs_high: int = 88
    staves: int = 1                # 该乐器占几行谱表（钢琴 / 管风琴 = 2）
    unpitched: bool = False        # 无音高打击乐
    order: int = 0                 # 总谱自上而下的次序
    aliases: tuple[str, ...] = ()  # 分谱 id 前缀 → 这件乐器
    doubling: tuple[str, ...] = () # 该演奏者常兼奏的乐器（生成时可用）
    note: str = ""

    xml_name: str = ""             # MusicXML <instrument-name> 覆盖（MS4 按显示名匹配）

    # -- 移调 -------------------------------------------------------------
    @property
    def transposing(self) -> bool:
        return self.semitones != 0 or self.steps != 0

    def to_written(self, midi: int, step: int) -> tuple[int, int]:
        """实音 → 写谱音（返回 (midi, 自然音级)）。"""
        return midi - self.semitones, step - self.steps

    def to_sounding(self, midi: int, step: int) -> tuple[int, int]:
        """写谱音 → 实音。审计与分谱对照用。"""
        return midi + self.semitones, step + self.steps

    # -- 音域 -------------------------------------------------------------
    def range_level(self, midi: int) -> str:
        """返回 "ok" / "edge" / "out"。**只回答事实，不给严重度。**"""
        if midi < self.abs_low or midi > self.abs_high:
            return "out"
        if midi < self.low or midi > self.high:
            return "edge"
        return "ok"

    def range_text(self) -> str:
        return f"{midi_name(self.low)}–{midi_name(self.high)}（极限 " \
               f"{midi_name(self.abs_low)}–{midi_name(self.abs_high)}）"


def midi_name(midi: int) -> str:
    """MIDI → 音名（升号拼写；只用于人类可读的消息）。"""
    names = ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")
    return f"{names[midi % 12]}{midi // 12 - 1}"


_ACC_SEMITONE = {"": 0, "#": 1, "b": -1, "##": 2, "bb": -2, "x": 2,
                 "s": 0.5, "f": -0.5}   # s/f = 四分之一升/降（XV《微》）


def name_to_midi(name: str) -> int | None:
    """音名 → MIDI（**整半音近似**）。

    `engine.name_to_midi` 只匹配 `[#b]?`，四分之一音（`Cs5` = 四分之一升、
    `Cf5` = 四分之一降）会返回 None；微分音在审计层取最近半音近似，
    精确音高由 `name_to_alter` 提供给 MusicXML 导出（alter=±0.5）。
    """
    m = re.match(r"^([A-G])(##|bb|x|#|b|s|f)?(-?\d)$", str(name or "").strip())
    if not m:
        return None
    letter, acc, octave = m.groups()
    # 可选组不匹配时是 **None** 而不是空串（`None not in _ACC_SEMITONE` 为
    # 真，曾把带空白记号的全部声部静默转成零半音——这类证据会污染上下游）
    acc = acc or ""
    if acc not in _ACC_SEMITONE:
        return None
    return (int(octave) + 1) * 12 + LETTER_SEMITONE[letter] + int(_ACC_SEMITONE[acc])


def name_to_alter(name: str):
    """音名 → (step 字母, alter 浮点, octave) 或 None。

    微分音精确通道：`Cs5` → ('C', 0.5, 5)。MusicXML `<alter>0.5</alter>`
    + `<accidental>quarter-sharp</accidental>` 由此生成。
    """
    m = re.match(r"^([A-G])(##|bb|x|#|b|s|f|n)?(-?\d)$", str(name or "").strip())
    if not m:
        return None
    letter, acc, octave = m.groups()
    acc = acc or ""
    alter = _ACC_SEMITONE.get(acc)
    if alter is None:
        return None
    return letter, float(alter), int(octave)


def step_of(letter: str, octave: int) -> int:
    """字母 + 八度 → 自然音级（八度 * 7 + 字母序）。"""
    return int(octave) * 7 + LETTERS.index(letter.upper())


def letter_of(step: int) -> tuple[str, int]:
    """自然音级 → (字母, 八度)。"""
    return LETTERS[step % 7], step // 7


# 第一根加线相对五线**底线**的自然音级偏移。上方第一间（底线+9）不需要加线，
# 第一根加线在线位上，所以是 +10；下方同理是 -2。
# `engrave._draw_ledger` 与 `ledger_lines()` 共用这两个数 —— 一套算「画到哪」，
# 一套算「画几根」，边界一旦各写各的，审计就会报出谱面上不存在的加线。
LEDGER_BELOW = -2
LEDGER_ABOVE = 10


def ledger_lines(clef: str, step: int) -> int:
    """这个音在指定谱号下要挂几根加线。

    五线谱五条线占据 `bottom .. bottom+8`（每条线隔一个音级）。

    文本层（`audit_orch`）与渲染层（`engrave`）必须用同一个数 —— 两套算法就会
    出现「审计说这个音挂 2 根、谱面画了 3 根」这种查不出来的错。几何层的
    `audit.System.ledger_steps` 量的是**像素**，判的是产物，不能替代这一条。
    """
    bottom = CLEF_BOTTOM_STEP.get(clef)
    if bottom is None:
        return 0
    if step >= bottom + LEDGER_ABOVE:
        return (step - bottom - LEDGER_ABOVE) // 2 + 1
    if step <= bottom + LEDGER_BELOW:
        return (bottom + LEDGER_BELOW - step) // 2 + 1
    return 0


def staff_span(clef: str) -> tuple[int, int]:
    """该谱号五线谱覆盖的自然音级区间（闭区间）。"""
    bottom = CLEF_BOTTOM_STEP.get(clef, 30)
    return bottom, bottom + 8


def accidental_for(step: int, midi: int) -> int:
    """给定自然音级与目标 MIDI，求出需要写几个升降号（可为 ±2）。"""
    letter, octave = letter_of(step)
    natural = (octave + 1) * 12 + LETTER_SEMITONE[letter]
    return midi - natural


def transpose(letter: str, octave: int, midi: int, semitones: int,
              steps: int) -> tuple[str, int, int]:
    """按**音程**移调，返回 (字母, 八度, midi)。

    音级与半音一起移动，升降号由结果重新求出 —— 这正是「E♭ 上移大二度得到 F
    而不是 D♯」的关键。只移半音会丢拼写。
    """
    step = step_of(letter, octave) + steps
    new_letter, new_octave = letter_of(step)
    return new_letter, new_octave, midi + semitones


# --------------------------------------------------------------------------
# 调号移调：写谱调号 = 音乐会调号按同一音程移调
# --------------------------------------------------------------------------

def tonic_of(fifths: int, minor: bool) -> tuple[str, int]:
    """五度 + 大小调 → (主音字母, 升降号)。

    大小调**共用同一个五度**（关系大小调同号），所以先查关系大调主音，
    小调再退回两个自然音级并**重算升降号** —— 直接沿用大调的升降号是错的：
    降 B 大调的关系小调是 G 小调，不是降 G 小调。
    """
    f = max(-7, min(7, int(fifths)))
    letter, acc = _FIFTHS_TONIC[f]                 # 关系大调主音
    if not minor:
        return letter, acc
    # 小调主音 = 关系大调主音**下移小三度**。必须让 transpose() 自己算八度：
    # 手写「字母退两格 + midi 减 3」会把 A 小调算成降 A（八度没对齐，
    # accidental_for 拿 A4 的音级去比 A3 的 midi，差出 12 个半音）。
    rel_midi = (4 + 1) * 12 + LETTER_SEMITONE[letter] + acc
    m_letter, m_octave, m_midi = transpose(letter, 4, rel_midi, -3, -2)
    return m_letter, accidental_for(step_of(m_letter, m_octave), m_midi)


def fifths_of(letter: str, acc: int, minor: bool, *, clamp: bool = True) -> int:
    """主音字母 + 升降号 → 调号五度。

    主音加一个升号 = 沿五度圈**上七格**，加一个降号 = 下七格。
    写成 `base + acc` 只对自然音主音成立：降 G 大调会被算成 1-1 = 0（C 大调），
    升 F 大调被算成 -1+1 = 0。移调乐器分谱的调号正是从这条公式来的，
    所以只要音乐会调号移调后带升降号，画出来的调号就是错的。

    `clamp=False` 返回**未折叠**的值（G♯ 大调 = 8）。移调后的调号要先拿到真值
    再等音折叠；直接夹到 7 会把 G♯ 变成 C♯，差一个增四度。
    """
    base = _MAJOR_FIFTHS[letter.strip()]
    f = base + 7 * int(acc) - (3 if minor else 0)
    return max(-7, min(7, f)) if clamp else f


def written_fifths(concert_fifths: int, minor: bool,
                   inst: Instrument | None = None, *,
                   semitones: int | None = None, steps: int | None = None) -> int:
    """音乐会调号 → 该乐器的写谱调号。

    例：降 B 单簧管，音乐会降 E 大调（-3）→ 写谱 F 大调（-1）。

    超出 ±7 的结果**按等音折叠**，不是夹到边界：升 F 大调（6）经降 B 调单簧管
    上移大二度得 G♯ 大调（五度 8），真实总谱写降 A 大调（-4）。
    第一版写成 `max(-7, min(7, f))` —— 8 被夹成 7（G♯ 变成 C♯，差一个增四度），
    降 B 调单簧管在升 F 大调里的分谱调号整个画错，而音符本身是对的。

    `semitones` / `steps` 用来覆盖乐器表里的固定移调：同一件乐器在真实总谱里
    有 A 调 / 降 B 调 / C 调多种变体，导入器从文件的 `<transpose>` 读到的是
    **那一份谱实际用的**移调，不能拿表里的默认值顶替。
    """
    if semitones is None:
        semitones = inst.semitones if inst is not None else 0
    if steps is None:
        steps = inst.steps if inst is not None else 0
    if semitones == 0 and steps == 0:
        return int(concert_fifths)
    letter, acc = tonic_of(concert_fifths, minor)
    octave = 4
    midi = (octave + 1) * 12 + LETTER_SEMITONE[letter] + acc
    wl, wo, wm = transpose(letter, octave, midi, -semitones, -steps)
    f = fifths_of(wl, accidental_for(step_of(wl, wo), wm), minor, clamp=False)
    if f > 7:
        f -= 12
    elif f < -7:
        f += 12
    return f


def parse_transpose(value: str) -> tuple[int, int]:
    """`# transpose: <半音>,<音级>` → (semitones, steps)。写错返回 (0, 0)。

    约定与 Instrument 一致：**实音 = 写谱音 + (semitones, steps)**。
    """
    raw = str(value or "").strip()
    if not raw:
        return 0, 0
    parts = [t.strip() for t in raw.replace(";", ",").split(",") if t.strip()]
    try:
        semi = int(parts[0])
        step = int(parts[1]) if len(parts) > 1 else 0
    except (ValueError, IndexError):
        return 0, 0
    return semi, step


# --------------------------------------------------------------------------
# 编制表。总谱自上而下按 order 排列。
# --------------------------------------------------------------------------

def _i(key, name, abbrev, family, order, **kw) -> Instrument:
    return Instrument(key=key, name=name, abbrev=abbrev, family=family,
                      order=order, **kw)


INSTRUMENTS: tuple[Instrument, ...] = (
    # ---- 木管 ----
    _i("piccolo", "短笛", "Picc.", "woodwind", 10,
       semitones=12, steps=7, low=74, high=108, abs_low=70, abs_high=112,
       aliases=("pic", "picc"), note="实音比记谱高八度"),
    _i("flute", "长笛", "Fl.", "woodwind", 11,
       low=60, high=89, abs_low=55, abs_high=93,
       aliases=("fl", "flute"), doubling=("piccolo",)),
    _i("oboe", "双簧管", "Ob.", "woodwind", 12,
       low=58, high=88, abs_low=55, abs_high=91,
       aliases=("ob", "oboe")),
    _i("english-horn", "英国管", "E. Hn.", "woodwind", 13,
       semitones=-7, steps=-4, low=55, high=82, abs_low=52, abs_high=85,
       aliases=("eh", "english-horn", "cor"), note="F 调，实音比记谱低纯五度"),
    _i("eb-clarinet", "降E调单簧管", "E♭ Cl.", "woodwind", 14,
       semitones=3, steps=2, low=55, high=91, abs_low=52, abs_high=94,
       aliases=("ebcl", "eb-clarinet"),
       note="四管编制必备；实音比记谱高小三度"),
    _i("clarinet", "单簧管", "Cl.", "woodwind", 15,
       semitones=-2, steps=-1, low=50, high=85, abs_low=46, abs_high=88,
       aliases=("cl", "clarinet"), note="降 B 调（可改 A 调）"),
    _i("bass-clarinet", "低音单簧管", "B. Cl.", "woodwind", 16,
       semitones=-14, steps=-8, low=34, high=75, abs_low=30, abs_high=79,
       aliases=("bcl", "bass-clarinet"), note="降 B 调，实音比记谱低大九度"),
    _i("bassoon", "大管", "Bn.", "woodwind", 17, clef="bass",
       low=34, high=75, abs_low=30, abs_high=79,
       aliases=("fg", "bn", "bassoon"), xml_name="Bassoon"),
    _i("contrabassoon", "低音大管", "C. Bn.", "woodwind", 18, clef="bass",
       low=22, high=60, abs_low=18, abs_high=64,
       aliases=("cfg", "cbn", "contrabassoon"), xml_name="Contrabassoon"),
    # ---- 铜管 ----
    _i("horn", "圆号", "Hn.", "brass", 20,
       semitones=-7, steps=-4, low=41, high=77, abs_low=38, abs_high=81,
       aliases=("hn", "horn"), note="F 调，实音比记谱低纯五度"),
    _i("trumpet", "小号", "Tpt.", "brass", 21,
       semitones=-2, steps=-1, low=55, high=82, abs_low=52, abs_high=85,
       aliases=("tp", "tpt", "trumpet"), note="降 B 调（可改 C 调）"),
    _i("trombone", "长号", "Tbn.", "brass", 22, clef="bass",
       low=40, high=70, abs_low=36, abs_high=74,
       aliases=("tbn", "trombone")),
    _i("bass-trombone", "低音长号", "B. Tbn.", "brass", 23, clef="bass",
       low=34, high=65, abs_low=30, abs_high=69,
       aliases=("btbn", "bass-trombone")),
    _i("cimbasso", "辛巴索", "Cimb.", "brass", 23,
       clef="bass", low=28, high=60, abs_low=24, abs_high=64,
       aliases=("cimb", "cimbasso"),
       note="威尔第等用的低音铜管；现代总谱常由大号或低音长号兼任"),
    _i("ophicleide", "奥菲克莱德", "Oph.", "brass", 24, clef="bass",
       low=28, high=65, abs_low=24, abs_high=68,
       aliases=("oph", "ophicleide"),
       note="历史乐器；浪漫派早期总谱里代替大号"),
    _i("tuba", "大号", "Tuba", "brass", 24, clef="bass",
       low=24, high=55, abs_low=21, abs_high=60,
       aliases=("tba", "tuba")),
    # ---- 打击乐 ----
    _i("timpani", "定音鼓", "Timp.", "percussion", 30, clef="bass",
       low=38, high=60, abs_low=34, abs_high=63,
       aliases=("timp", "timpani"), note="有音高；换音需留出调音时间"),
    _i("snare", "小军鼓", "S. D.", "percussion", 31, clef="percussion",
       unpitched=True, low=0, high=127, abs_low=0, abs_high=127,
       aliases=("sn", "snare", "sd"), xml_name="Snare Drum"),
    _i("bass-drum", "大鼓", "B. D.", "percussion", 32, clef="percussion",
       unpitched=True, low=0, high=127, abs_low=0, abs_high=127,
       aliases=("bd", "bass-drum"), xml_name="Bass Drum"),
    _i("cymbals", "钹", "Cym.", "percussion", 33, clef="percussion",
       unpitched=True, low=0, high=127, abs_low=0, abs_high=127,
       aliases=("cym", "cymbals")),
    _i("triangle", "三角铁", "Tri.", "percussion", 34, clef="percussion",
       unpitched=True, low=0, high=127, abs_low=0, abs_high=127,
       aliases=("tri", "triangle")),
    _i("tam-tam", "锣", "Tam-t.", "percussion", 35, clef="percussion",
       unpitched=True, low=0, high=127, abs_low=0, abs_high=127,
       aliases=("tam", "tam-tam")),
    _i("glockenspiel", "钟琴", "Glock.", "percussion", 36,
       semitones=24, steps=14, low=91, high=127, abs_low=88, abs_high=130,
       aliases=("glock", "glockenspiel"), note="实音比记谱高两个八度"),
    _i("xylophone", "木琴", "Xyl.", "percussion", 37,
       semitones=12, steps=7, low=72, high=108, abs_low=69, abs_high=111,
       aliases=("xyl", "xylophone")),
    _i("tubular-bells", "管钟", "T. B.", "percussion", 38,
       low=48, high=84, abs_low=45, abs_high=87,
       aliases=("tbells", "tubular-bells")),
    _i("vibraphone", "颤音琴", "Vib.", "percussion", 39,
       low=53, high=89, abs_low=50, abs_high=92,
       aliases=("vib", "vibraphone")),
    _i("marimba", "马林巴", "Mar.", "percussion", 40,
       low=45, high=96, abs_low=40, abs_high=100,
       aliases=("mar", "marimba"), xml_name="Marimba"),
    _i("crotales", "响板", "Crot.", "percussion", 41,
       low=72, high=103, abs_low=69, abs_high=106,
       aliases=("crot", "crotales"), note="古钹；有音高"),
    _i("tambourine", "铃鼓", "Tamb.", "percussion", 42, clef="percussion",
       unpitched=True, low=0, high=127, abs_low=0, abs_high=127,
       aliases=("tamb", "tambourine")),
    _i("castanets", "响板", "Cast.", "percussion", 42,
       clef="percussion", unpitched=True, low=0, high=127,
       abs_low=0, abs_high=127, aliases=("cast", "castanets")),
    _i("percussion", "打击乐（合）", "Perc.", "percussion", 43,
       clef="percussion", unpitched=True, low=0, high=127,
       abs_low=0, abs_high=127, aliases=("perc", "percussion"),
       note="一位演奏者兼奏多件打击乐的合谱；导入时无法拆成单件乐器"),
    # ---- 键盘与竖琴 ----
    _i("harp", "竖琴", "Hp.", "keyboard", 44,
       low=24, high=103, abs_low=21, abs_high=106,
       aliases=("hp", "harp"), xml_name="Harp"),
    _i("celesta", "钢片琴", "Cel.", "keyboard", 45,
       semitones=12, steps=7, low=72, high=108, abs_low=69, abs_high=111,
       aliases=("cel", "celesta")),
    # ---- 电子乐器族（XIV《电》fusion 采样；name 为 MuseScore4 实证命中名）----
    _i("electric-piano", "Electric Piano", "E.Pno.", "keyboard", 45,
       low=36, high=96, abs_low=33, abs_high=100, staves=2,
       xml_name="Electric Piano",
       aliases=("ep", "electric-piano", "rhodes")),
    _i("electric-guitar", "Electric Guitar", "E.Git.", "keyboard", 46,
       low=52, high=96, abs_low=48, abs_high=100,
       xml_name="Electric Guitar",
       aliases=("eg", "electric-guitar")),
    _i("electric-bass", "Electric Bass", "E.Bass", "keyboard", 47,
       low=28, high=60, abs_low=24, abs_high=64,
       xml_name="Electric Bass",
       aliases=("eb", "electric-bass")),
    _i("reed-organ", "Reed Organ", "R.Org.", "keyboard", 48, staves=2,
       low=36, high=96, abs_low=33, abs_high=100,
       xml_name="Reed Organ",
       aliases=("ro", "reed-organ")),
    _i("toy-piano", "Toy Piano", "T.Pno.", "keyboard", 49,
       low=72, high=108, abs_low=69, abs_high=111,
       xml_name="Toy Piano",
       aliases=("tqp", "toy-piano")),
    _i("piano", "钢琴", "Pno.", "keyboard", 45, staves=2,
       low=21, high=108, abs_low=21, abs_high=108,
       aliases=("pf", "pno", "piano")),
    _i("organ", "管风琴", "Org.", "keyboard", 46, staves=2,
       low=21, high=108, abs_low=21, abs_high=108,
       aliases=("org", "organ")),
    _i("harpsichord", "羽管键琴", "Hpd.", "keyboard", 47, staves=2,
       low=21, high=108, abs_low=21, abs_high=108,
       aliases=("hpd", "harpsichord", "cembalo"),
       note="巴洛克总谱的通奏低音；不属现代交响编制，但导入时不能丢"),
    # ---- 人声 ----
    _i("soprano", "女高音", "S.", "voice", 50,
       low=60, high=84, abs_low=57, abs_high=88,
       aliases=("sop", "soprano", "s")),
    _i("alto", "女低音", "A.", "voice", 51,
       low=53, high=77, abs_low=50, abs_high=81,
       aliases=("alt", "alto", "a")),
    _i("tenor", "男高音", "T.", "voice", 52, clef="treble-8vb",
       low=48, high=69, abs_low=45, abs_high=72,
       aliases=("ten", "tenor", "t"), note="高音谱表记谱，实音低八度"),
    _i("bass-voice", "男低音", "B.", "voice", 53, clef="bass",
       low=40, high=62, abs_low=36, abs_high=66,
       aliases=("bs", "bass-voice", "basso")),
    # ---- 弦乐 ----
    _i("violin", "小提琴", "Vln.", "strings", 60,
       low=55, high=96, abs_low=55, abs_high=100,
       aliases=("vn", "vln", "violin")),
    _i("viola", "中提琴", "Vla.", "strings", 61, clef="alto",
       low=48, high=88, abs_low=48, abs_high=92,
       aliases=("va", "vla", "viola")),
    _i("cello", "大提琴", "Vc.", "strings", 62, clef="bass",
       low=36, high=84, abs_low=36, abs_high=88,
       aliases=("vc", "vlc", "cello")),
    _i("contrabass", "低音提琴", "Cb.", "strings", 63, clef="bass",
       semitones=-12, steps=-7, low=28, high=67, abs_low=24, abs_high=70,
       aliases=("cb", "db", "contrabass"), note="实音比记谱低八度"),
)

BY_KEY: dict[str, Instrument] = {i.key: i for i in INSTRUMENTS}

# 分谱 id 前缀 → 乐器。`fl1` / `fl2` 去掉尾部数字后查这张表。
_ALIAS: dict[str, str] = {}
for _inst in INSTRUMENTS:
    _ALIAS[_inst.key] = _inst.key
    for _a in _inst.aliases:
        _ALIAS[_a] = _inst.key


def get(key: str) -> Instrument | None:
    """按 id 取乐器。**也认别名**：`get("vn")` 与 `get("violin")` 必须返回同一件，
    否则调用方各自写「先查 id 再查别名」就会漏掉一半。"""
    k = str(key or "").strip().lower()
    return BY_KEY.get(k) or BY_KEY.get(_ALIAS.get(k, ""), None)


def resolve(part_id: str, instrument_header: str = "") -> Instrument | None:
    """分谱 id → 乐器。**显式 `# instrument:` 优先**，否则按 id 前缀推断。

    推断只是默认：写谱的人可以给 `fl1` 标 `# instrument: piccolo`（兼奏）。
    认不出来返回 None，由语义层报 `unknown_instrument`，不静默当成钢琴。
    """
    explicit = str(instrument_header or "").strip().lower()
    if explicit:
        return get(explicit) or BY_KEY.get(_ALIAS.get(explicit, ""))
    pid = str(part_id or "").strip().lower()
    if not pid:
        return None
    if pid in _ALIAS:
        return BY_KEY[_ALIAS[pid]]
    base = pid.rstrip("0123456789")
    return BY_KEY.get(_ALIAS.get(base, ""), None) or get(base)


def score_order(insts: Iterable[Instrument]) -> list[Instrument]:
    """按总谱惯例自上而下排序：家族次序 → 家族内 order。"""
    fam = {f: n for n, f in enumerate(FAMILIES)}
    return sorted(insts, key=lambda i: (fam.get(i.family, 99), i.order, i.key))


def families_of(insts: Sequence[Instrument]) -> list[tuple[str, list[Instrument]]]:
    """按家族分组（保持总谱次序），供渲染画方括号 / 审计判编制。"""
    out: list[tuple[str, list[Instrument]]] = []
    for inst in score_order(insts):
        if out and out[-1][0] == inst.family:
            out[-1][1].append(inst)
        else:
            out.append((inst.family, [inst]))
    return out


def brackets_of(insts: Sequence[Instrument]) -> list[tuple[int, int]]:
    """哪些相邻谱表要用方括号连起来（返回 (起, 止) 下标，闭区间）。

    规则：同家族的相邻乐器连成一组；**人声与弦乐各自成组**，
    钢琴 / 管风琴两行谱表之间用花括号（由渲染器按 `staves` 处理）。
    """
    order = score_order(insts)
    spans: list[tuple[int, int]] = []
    for fam, group in families_of(order):
        idxs = [order.index(i) for i in group]
        if not idxs:
            continue
        spans.append((min(idxs), max(idxs)))
    return spans


# ---------------------------------------------------------------------------
# 分谱名 → 乐器（导入层用）
# ---------------------------------------------------------------------------
#
# 为什么单独一节而不复用 `resolve`：resolve 认的是**我们自己写的**分谱 id
# （fl1 / vn2 / hn3），而导入器拿到的是别人乐谱里的 part 名 —— 英文、德文、
# 意大利文、复数、带调性变体、带序号，还带导出瑕疵。两者不是同一类输入，
# 混在一个函数里迟早会互相污染。
#
# 匹配只回答「这个名字说的是哪件乐器、第几把手、什么调」，**不下判断**：
# 认不出来就返回 None，由导入器决定是跳过还是报错，不静默当成钢琴。

# 非管弦乐乐器：认得出来，但不该进交响乐语料。用来**排除**而不是导入。
# 这些名字里含 'drums'，但说的是交响打击乐，必须先于非管弦乐表命中。
_ORCHESTRAL_OVERRIDES: tuple[tuple[str, str], ...] = (
    ("bass drum", "bass-drum"), ("snare drum", "snare"), ("side drum", "snare"),
)

_NON_ORCHESTRAL: tuple[tuple[str, str], ...] = (
    # —— 吉他 / 合成器 / 流行 ——
    ("electric guitar", "electric-guitar"), ("guitare electrique", "electric-guitar"),
    ("elektrische gitarre", "electric-guitar"), ("electric bass", "electric-bass"),
    ("bass guitar", "electric-bass"), ("baixo eletrico", "electric-bass"), ("acoustic guitar", "guitar"),
    ("classical guitar", "guitar"), ("guitar", "guitar"), ("gitarre", "guitar"),
    ("guitarra", "guitar"), ("chitarra", "guitar"),
    ("guitare", "guitar"), ("banjo", "banjo"), ("mandolin", "mandolin"),
    ("ukulele", "ukulele"), ("accordion", "accordion"), ("harmonica", "harmonica"),
    ("synthesizer", "synthesizer"), ("synth", "synthesizer"),
    ("steel drum", "steel-drum"), ("tab", "tablature"), ("tablature", "tablature"),
    # —— 鼓组与拉丁打击乐（一位演奏者一套，不是交响乐编制）——
    ("drumset", "drumset"), ("drum set", "drumset"), ("drum kit", "drumset"),
    ("tenor drum", "drumset"), ("drums", "drumset"),
    ("batterie", "drumset"), ("batteria", "drumset"), ("schlagzeug", "drumset"),
    ("bateria", "drumset"),
    ("set de percusion", "drumset"), ("hand clap", "drumset"),
    ("pedal hi hat", "drumset"), ("hi hat", "drumset"), ("bongos", "drumset"),
    ("congas", "drumset"), ("claves", "drumset"), ("maracas", "drumset"),
    ("wood blocks", "drumset"), ("wood block", "drumset"), ("cowbell", "drumset"),
    ("mdl rail", "drumset"),
    # —— 管乐团 / 爵士大乐队 ——
    ("saxophone", "saxophone"), ("sax", "saxophone"),
    ("saxophon", "saxophone"), ("sassofono", "saxophone"),
    ("saxofon", "saxophone"), ("altsaxophon", "saxophone"),
    ("tenorsaxophon", "saxophone"), ("baritonsaxophon", "saxophone"),
    ("saxofono", "saxophone"),
    ("euphonium", "euphonium"), ("bombardino", "euphonium"),
    ("mellophone", "mellophone"), ("sousaphone", "sousaphone"),
    ("baritone horn", "baritone-horn"), ("cornet", "cornet"),
    ("flugelhorn", "flugelhorn"),
)

# 名字里的调性变体。**只记录，不改乐器** —— 变体决定移调，而移调由文件里的
# `<transpose>` 给出；这里只是让导入报告能说出「这是 A 调单簧管」。
_VARIANTS: tuple[str, ...] = ("bb", "eb", "ab", "db", "gb", "b", "a", "c",
                             "d", "e", "f", "g")

# 关键词表：**先具体后笼统**。顺序就是优先级，改顺序会改结果。
_NAME_STEMS: tuple[tuple[str, str], ...] = (
    # —— 复合名必须在单词之前 ——
    ("english horn", "english-horn"), ("cor anglais", "english-horn"),
    ("corno inglese", "english-horn"), ("englisches horn", "english-horn"),
    ("bass clarinet", "bass-clarinet"), ("basklarinette", "bass-clarinet"),
    ("contrabass clarinet", "bass-clarinet"),
    ("eb clarinet", "eb-clarinet"), ("e flat clarinet", "eb-clarinet"),
    ("es klarinette", "eb-clarinet"),
    ("contrabassoon", "contrabassoon"), ("contra bassoon", "contrabassoon"),
    ("contrebasson", "contrabassoon"), ("contrafagot", "contrabassoon"),
    ("kontrafagott", "contrabassoon"), ("fagotto contrabasso", "contrabassoon"),
    ("bass trombone", "bass-trombone"), ("bassposaune", "bass-trombone"),
    ("bass drum", "bass-drum"), ("gran cassa", "bass-drum"),
    ("grosse trommel", "bass-drum"), ("concert bass drum", "bass-drum"),
    ("snare drum", "snare"), ("side drum", "snare"),
    ("concert snare", "snare"), ("klein trommel", "snare"),
    ("military drum", "snare"), ("field drum", "snare"),
    ("caisse claire", "snare"), ("tambour", "snare"),
    ("crash cymbal", "cymbals"), ("suspended cymbal", "cymbals"),
    ("tubular bells", "tubular-bells"), ("tubular bell", "tubular-bells"),
    ("glocken", "tubular-bells"), ("chimes", "tubular-bells"),
    ("campane", "tubular-bells"), ("tam tam", "tam-tam"),
    ("tamtam", "tam-tam"), ("gong", "tam-tam"),
    ("double bass", "contrabass"), ("contrabass", "contrabass"),
    ("kontrabass", "contrabass"), ("contrebasse", "contrabass"),
    ("contrabajo", "contrabass"), ("contrabbasso", "contrabass"),
    ("violoncello", "cello"), ("violoncell", "cello"), ("cello", "cello"),
    ("violoncelle", "cello"), ("violonchelo", "cello"),
    ("violoncello", "cello"), ("celli", "cello"), ("violoncelo", "cello"),
    ("violoncelli", "cello"),
    ("harmonium", "organ"),
    # —— 单件乐器 ——
    ("piccolo", "piccolo"), ("flautino", "piccolo"), ("kleine flote", "piccolo"),
    ("piccoloflote", "piccolo"),
    ("flute", "flute"), ("flauto", "flute"), ("flote", "flute"),
    ("flöte", "flute"), ("flauta", "flute"),
    ("oboe", "oboe"), ("hoboe", "oboe"), ("hautbois", "oboe"),
    ("clarinet", "clarinet"), ("klarinette", "clarinet"),
    ("clarinetto", "clarinet"), ("clarinette", "clarinet"),
    ("clarinete", "clarinet"),
    ("bassoon", "bassoon"), ("fagott", "bassoon"), ("fagotto", "bassoon"),
    ("basson", "bassoon"), ("fagotti", "bassoon"), ("fagot", "bassoon"),
    ("horn", "horn"), ("corno", "horn"), ("waldhorn", "horn"),
    ("cor", "horn"), ("trompa", "horn"),
    ("trumpet", "trumpet"), ("trompete", "trumpet"), ("tromba", "trumpet"),
    ("trompet", "trumpet"), ("trompette", "trumpet"),
    ("trompeta", "trumpet"),
    ("trombone", "trombone"), ("posaune", "trombone"),
    ("trombon", "trombone"),
    ("tuba", "tuba"), ("cimbasso", "cimbasso"),
    ("ophicleide", "ophicleide"),
    ("timpani", "timpani"), ("pauken", "timpani"), ("pauke", "timpani"),
    ("timbales", "timpani"), ("timp", "timpani"), ("timbal", "timpani"),
    ("cymbal", "cymbals"), ("becken", "cymbals"), ("piatti", "cymbals"),
    ("cymbale", "cymbals"), ("cimbalo", "cymbals"),
    ("triangle", "triangle"), ("triangel", "triangle"),
    ("triangulo", "triangle"),
    ("glockenspiel", "glockenspiel"), ("campanelli", "glockenspiel"),
    ("crotales", "crotales"), ("antique cymbal", "crotales"),
    ("xylophone", "xylophone"), ("xilofono", "xylophone"),
    ("vibraphone", "vibraphone"), ("marimba", "marimba"),
    ("tambourine", "tambourine"), ("tamburin", "tambourine"),
    ("tambourin", "tambourine"),
    ("harp", "harp"), ("harfe", "harp"), ("arpa", "harp"),
    ("harpe", "harp"),
    ("celesta", "celesta"), ("celeste", "celesta"),
    ("piano", "piano"), ("klavier", "piano"), ("pianoforte", "piano"),
    ("clavecin", "piano"), ("grand piano", "piano"),
    ("harpsichord", "harpsichord"), ("cembalo", "harpsichord"),
    ("klavecimbel", "harpsichord"),
    ("organ", "organ"), ("orgel", "organ"), ("organo", "organ"),
    ("violino", "violin"), ("violin", "violin"), ("violine", "violin"),
    ("geige", "violin"), ("violini", "violin"), ("violon", "violin"),
    ("violinen", "violin"),
    ("viola", "viola"), ("bratsche", "viola"), ("viole", "viola"),
    ("bratsj", "viola"), ("bratschen", "viola"),
    ("percussion", "percussion"), ("perkussion", "percussion"),
    ("concert toms", "percussion"), ("tom toms", "percussion"),
    ("toms", "percussion"), ("castanets", "castanets"),
    ("castagnettes", "castanets"),
    # —— 人声 ——
    ("soprano", "soprano"), ("sopran", "soprano"),
    ("contralto", "alto"), ("alto", "alto"), ("alt", "alto"),
    ("tenor", "tenor"), ("tenore", "tenor"), ("altus", "alto"),
    ("bassus", "bass"), ("discantus", "soprano"),
)

# 真正有歧义的名字：单看名字判不出来，必须由导入器带上下文决定。
_AMBIGUOUS: tuple[tuple[str, str], ...] = (
    ("basso continuo", "continuo"), ("continuo", "continuo"),
    ("basso", "basso"), ("bass", "bass"), ("basse", "bass"),
    ("voice", "voice"), ("voce", "voice"), ("bariton", "baritone"),
    ("voices", "voice"), ("chorus", "chorus"), ("choir", "chorus"),
    ("strings", "strings"), ("tutti", "tutti"), ("solo", "solo"),
    ("cantus", "voice"), ("men", "chorus"), ("women", "chorus"),
    ("coro", "chorus"), ("chor", "chorus"),
    ("brass", "section"), ("baritone", "baritone"),
    ("s", "voice-letter"), ("a", "voice-letter"), ("t", "voice-letter"),
    ("b", "voice-letter"),
)

_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7}


@dataclass(frozen=True)
class NameMatch:
    """一个 part 名匹配到什么。**只给事实，不给结论。**"""

    raw: str
    key: str = ""                 # 乐器 key；认不出为空
    index: int | None = None      # 第几把手（1 起）；名字里没写就是 None
    players: tuple[int, ...] = ()  # 一份谱覆盖多位演奏者时（"Horn 1 & 3"）
    variant: str = ""             # 调性变体，如 "bb" / "a" / "f"
    non_orchestral: str = ""      # 认得出但不属于管弦乐（用于排除）
    ambiguous: str = ""           # 有歧义，需上下文
    normalized: str = ""

    @property
    def instrument(self) -> Instrument | None:
        return BY_KEY.get(self.key) if self.key else None

    @property
    def resolved(self) -> bool:
        return bool(self.key)


def _norm_part_name(name: str) -> str:
    """part 名归一：解转义（可能双重）、修导出瑕疵、去标点、压空白。"""
    s = str(name or "")
    for _ in range(4):                       # '&amp;amp;' 要解两次以上
        t = _html.unescape(s)
        if t == s:
            break
        s = t
    s = s.lower()
    # 去变音符：'flöte' → 'flote'。不做这一步，'kleine flöte'（短笛）会被认成长笛。
    s = "".join(c for c in _unicodedata.normalize("NFKD", s)
                   if not _unicodedata.combining(c))
    # MuseScore / PDMX 导出把 ♭ 写成了字面文本：'B♭ Trumpet' → 'baccidentalflat trumpet'
    s = s.replace("accidentalflat", "b").replace("accidentalsharp", "#")
    s = s.replace("\u266d", "b").replace("\u266f", "#").replace("\u266e", "")
    s = s.replace("&", " and ")
    s = re.sub(r"[.,:;()\[\]{}/\\|'\"]+", " ", s)
    s = re.sub(r"[-\u2013\u2014]+", " ", s)   # 'tam-tam' / 'double-bass'
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _split_index(s: str) -> tuple[int | None, str, tuple[int, ...]]:
    """从名字里摘出序号（尾随数字 / 罗马数字 / 序数词 / 前导数字）。

    返回 (index, 剩余名字, players)。'Horn 1 & 3' 这种一份谱两位演奏者的写法
    记进 players —— 拆不成两份谱，但不能悄悄当成第 3 把。
    """
    m = re.search(r"(?:^|\s)(\d+)\s+and\s+(\d+)\s*$", s)
    if m:
        return int(m.group(1)), s[:m.start()].strip(), \
            (int(m.group(1)), int(m.group(2)))
    m = re.search(r"(?:^|\s)(\d+)(?:st|nd|rd|th)?\s*$", s)
    if m:
        return int(m.group(1)), s[:m.start()].strip(), ()
    m = re.search(r"(?:^|\s)(vii|vi|iv|v|iii|ii|i)\s*$", s)
    if m:
        return _ROMAN[m.group(1)], s[:m.start()].strip(), ()
    m = re.match(r"^(\d+)(?:st|nd|rd|th)?\s+", s)
    if m:
        return int(m.group(1)), s[m.end():].strip(), ()
    return None, s, ()


def _split_variant(s: str) -> tuple[str, str]:
    """摘出调性变体：'bb clarinet' / 'clarinet in bb' / 'f horn'。"""
    m = re.match(r"^(bb|eb|ab|db|gb|b|a|c|d|e|f|g)\s+(?=\w)", s)
    if m:
        return m.group(1), s[m.end():].strip()
    m = re.search(r"\bin\s+(bb|eb|ab|db|gb|b|a|c|d|e|f|g)\s*$", s)
    if m:
        return m.group(1), s[:m.start()].strip()
    return "", s


def _stem_hit(stem: str, text: str) -> bool:
    """整词匹配，允许复数后缀。

    为什么不能用 `stem in text`：短词会误命中 —— 'violon'（法语小提琴）会命中
    'violoncello'，'cor'（法语圆号）会命中 'coro'（西语合唱）。整词匹配同时
    解决复数：'violas' / 'bassoons' / 'bass drums' 靠可选后缀命中。
    """
    return re.search(rf"(?:^|\s){re.escape(stem)}(?:es|s)?(?:$|\s)", text) is not None


def match_name(name: str) -> NameMatch:
    """part 名 → NameMatch。**认不出就是认不出**，不猜。

    判定次序：非管弦乐 → 具体乐器 → 歧义。具体词表必须排在歧义词表**之前**，
    否则 'Double Bass' / 'Bass Trombone' / 'Concert Bass Drum' 会被笼统的
    'bass' 吞掉 —— 第一版就是这么错的。
    """
    raw = str(name or "")
    norm = _norm_part_name(raw)
    if not norm:
        return NameMatch(raw=raw, normalized=norm)

    idx, rest, players = _split_index(norm)
    variant, rest = _split_variant(rest)

    for stem, key in _ORCHESTRAL_OVERRIDES:
        if _stem_hit(stem, rest):
            return NameMatch(raw=raw, key=key, index=idx, players=players,
                             variant=variant, normalized=norm)

    for stem, key in _NON_ORCHESTRAL:
        if _stem_hit(stem, rest):
            return NameMatch(raw=raw, index=idx, players=players, variant=variant,
                             non_orchestral=key, normalized=norm)

    for stem, key in _NAME_STEMS:
        if _stem_hit(stem, rest):
            # 变体改写乐器：'E♭ Clarinet' 说的是降 E 调单簧管，不是普通单簧管
            if key == "clarinet" and variant in ("eb", "e"):
                key = "eb-clarinet"
            return NameMatch(raw=raw, key=key, index=idx, players=players,
                             variant=variant, normalized=norm)

    for stem, key in _AMBIGUOUS:
        # 整词匹配：'bass' 不能命中 'bassoon'，'alt' 不能命中 'alto'
        if _stem_hit(stem, rest):
            return NameMatch(raw=raw, index=idx, players=players, variant=variant,
                             ambiguous=key, normalized=norm)

    return NameMatch(raw=raw, index=idx, players=players, variant=variant,
                     normalized=norm)


def describe() -> str:
    """人类可读的编制表（文档与 CLI 用）。"""
    lines = ["乐队编制（唯一事实源：scoreir/instruments.py）", ""]
    for fam, group in families_of(list(INSTRUMENTS)):
        lines.append(f"【{FAMILY_LABEL.get(fam, fam)}】")
        for i in group:
            tr = ""
            if i.transposing:
                tr = f" · 移调 {i.semitones:+d} 半音 / {i.steps:+d} 音级"
            lines.append(f"  {i.key:16s} {i.name:6s} {i.abbrev:8s} "
                         f"谱号 {i.clef:10s} {i.range_text()}{tr}")
        lines.append("")
    return "\n".join(lines)


__all__ = [
    "Instrument", "INSTRUMENTS", "BY_KEY", "CLEFS", "CLEF_BOTTOM_STEP",
    "FAMILIES", "FAMILY_LABEL", "LETTERS", "LETTER_SEMITONE",
    "get", "resolve", "score_order", "families_of", "brackets_of",
    "midi_name", "step_of", "letter_of", "accidental_for", "transpose",
    "tonic_of", "fifths_of", "written_fifths", "parse_transpose",
    "describe",
    "NameMatch", "match_name",
    "CODE_RANGE_EDGE", "CODE_RANGE_OUT", "CODE_TRANSPOSE_MISMATCH",
    "CODE_CLEF_MISMATCH", "CODE_UNKNOWN_INSTRUMENT",
]
