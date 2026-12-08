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
    low: int = 60                  # 舒适音域（实音 MIDI）
    high: int = 84
    abs_low: int = 55              # 极限音域（实音 MIDI）
    abs_high: int = 88
    staves: int = 1                # 该乐器占几行谱表（钢琴 / 管风琴 = 2）
    unpitched: bool = False        # 无音高打击乐
    order: int = 0                 # 总谱自上而下的次序
    aliases: tuple[str, ...] = ()  # 分谱 id 前缀 → 这件乐器
    doubling: tuple[str, ...] = () # 该演奏者常兼奏的乐器（生成时可用）
    note: str = ""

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


def step_of(letter: str, octave: int) -> int:
    """字母 + 八度 → 自然音级（八度 * 7 + 字母序）。"""
    return int(octave) * 7 + LETTERS.index(letter.upper())


def letter_of(step: int) -> tuple[str, int]:
    """自然音级 → (字母, 八度)。"""
    return LETTERS[step % 7], step // 7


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
    rel_midi = (4 + 1) * 12 + LETTER_SEMITONE[letter] + acc
    m_letter = LETTERS[(LETTERS.index(letter) - 2) % 7]
    return m_letter, accidental_for(step_of(m_letter, 4), rel_midi - 3)


def fifths_of(letter: str, acc: int, minor: bool) -> int:
    """主音字母 + 升降号 → 调号五度。"""
    base = _MAJOR_FIFTHS[letter.strip()]
    return base + int(acc) - (3 if minor else 0)


def written_fifths(concert_fifths: int, minor: bool, inst: Instrument) -> int:
    """音乐会调号 → 该乐器的写谱调号。

    例：降 B 单簧管，音乐会降 E 大调（-3）→ 写谱 F 大调（-1）。
    超出 ±7 的结果按刻谱惯例夹到 ±7（真实总谱会改用等音调号，这里只保证不出界）。
    """
    if not inst.transposing:
        return int(concert_fifths)
    letter, acc = tonic_of(concert_fifths, minor)
    octave = 4
    midi = (octave + 1) * 12 + LETTER_SEMITONE[letter] + acc
    wl, wo, wm = transpose(letter, octave, midi, -inst.semitones, -inst.steps)
    f = fifths_of(wl, accidental_for(step_of(wl, wo), wm), minor)
    return max(-7, min(7, f))


# --------------------------------------------------------------------------
# 编制表。总谱自上而下按 order 排列。
# --------------------------------------------------------------------------

def _i(key, name, abbrev, family, order, **kw) -> Instrument:
    return Instrument(key=key, name=name, abbrev=abbrev, family=family,
                      order=order, **kw)


INSTRUMENTS: tuple[Instrument, ...] = (
    # ---- 木管 ----
    _i("piccolo", "短笛", "Picc.", "woodwind", 10,
       semitones=12, steps=7, low=62, high=96, abs_low=58, abs_high=100,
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
    _i("clarinet", "单簧管", "Cl.", "woodwind", 14,
       semitones=-2, steps=-1, low=50, high=85, abs_low=46, abs_high=88,
       aliases=("cl", "clarinet"), note="降 B 调（可改 A 调）"),
    _i("bass-clarinet", "低音单簧管", "B. Cl.", "woodwind", 15,
       semitones=-14, steps=-8, low=34, high=75, abs_low=30, abs_high=79,
       aliases=("bcl", "bass-clarinet"), note="降 B 调，实音比记谱低大九度"),
    _i("bassoon", "大管", "Bn.", "woodwind", 16, clef="bass",
       low=34, high=75, abs_low=30, abs_high=79,
       aliases=("fg", "bn", "bassoon")),
    _i("contrabassoon", "低音大管", "C. Bn.", "woodwind", 17, clef="bass",
       low=22, high=60, abs_low=18, abs_high=64,
       aliases=("cfg", "cbn", "contrabassoon")),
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
    _i("tuba", "大号", "Tuba", "brass", 24, clef="bass",
       low=24, high=55, abs_low=21, abs_high=60,
       aliases=("tba", "tuba")),
    # ---- 打击乐 ----
    _i("timpani", "定音鼓", "Timp.", "percussion", 30, clef="bass",
       low=38, high=60, abs_low=34, abs_high=63,
       aliases=("timp", "timpani"), note="有音高；换音需留出调音时间"),
    _i("snare", "小军鼓", "S. D.", "percussion", 31, clef="percussion",
       unpitched=True, low=0, high=127, abs_low=0, abs_high=127,
       aliases=("sn", "snare", "sd")),
    _i("bass-drum", "大鼓", "B. D.", "percussion", 32, clef="percussion",
       unpitched=True, low=0, high=127, abs_low=0, abs_high=127,
       aliases=("bd", "bass-drum")),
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
       semitones=24, steps=14, low=67, high=103, abs_low=64, abs_high=106,
       aliases=("glock", "glockenspiel"), note="实音比记谱高两个八度"),
    _i("xylophone", "木琴", "Xyl.", "percussion", 37,
       semitones=12, steps=7, low=60, high=96, abs_low=57, abs_high=99,
       aliases=("xyl", "xylophone")),
    _i("tubular-bells", "管钟", "T. B.", "percussion", 38,
       low=48, high=84, abs_low=45, abs_high=87,
       aliases=("tbells", "tubular-bells")),
    # ---- 键盘与竖琴 ----
    _i("harp", "竖琴", "Hp.", "keyboard", 40,
       low=24, high=103, abs_low=21, abs_high=106,
       aliases=("hp", "harp")),
    _i("celesta", "钢片琴", "Cel.", "keyboard", 41,
       semitones=12, steps=7, low=60, high=96, abs_low=57, abs_high=99,
       aliases=("cel", "celesta")),
    _i("piano", "钢琴", "Pno.", "keyboard", 42, staves=2,
       low=21, high=108, abs_low=21, abs_high=108,
       aliases=("pf", "pno", "piano")),
    _i("organ", "管风琴", "Org.", "keyboard", 43, staves=2,
       low=21, high=108, abs_low=21, abs_high=108,
       aliases=("org", "organ")),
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
    "tonic_of", "fifths_of", "written_fifths", "describe",
    "CODE_RANGE_EDGE", "CODE_RANGE_OUT", "CODE_TRANSPOSE_MISMATCH",
    "CODE_CLEF_MISMATCH", "CODE_UNKNOWN_INSTRUMENT",
]
