"""时值的两个坐标系，以及它们之间唯一一处换算。

为什么需要这个模块
------------------
谱面里的 `d=` 写的是**音符时值**（全音符 = 1，四分音符 = 1/4），这是唯一
能被 tokenizer、审计、MusicXML 导出、渲染器共同理解的口径 —— 它们都按
「`d=1/4` 就是四分音符」来读，`render_orchestra._dur_beats` 还明确乘 4 换回拍。

而内部网格（`gen_orch.grid_for`）按**拍**（四分音符 = 1）算，因为拍号算术
（`beats_of`、比较小节是否填满）在拍上做最直观。

两套口径并存本身没问题，问题是它们在 `conform` 里被**直接对接**了：网格给
`Fraction(1, 2)`（半拍 = 八分音符）被原样写成 `d=1/2`（二分音符）。于是全谱
每个音都比谱面声明长四倍，2000 小节被解析器切成 7103 个假小节 —— 版面每行
只剩一两小节、分谱渲染报错，而所有判据都"通过"，因为错得均匀。

所以换算只许写在这里一处，别处一律调它。
"""

from __future__ import annotations

from fractions import Fraction

#: 一拍（四分音符）是全音符的几分之几。4/4 拍号的分母是 4，所以恒为 1/4。
BEATS_PER_WHOLE = Fraction(1, 4)


def to_note_value(beats: Fraction | int) -> Fraction:
    """拍 → 音符时值（全音符 = 1）。"""
    return Fraction(beats) * BEATS_PER_WHOLE


def to_beats(note_value: Fraction | int) -> Fraction:
    """音符时值 → 拍。`d=1/2` 的二分音符 = 2 拍。"""
    return Fraction(note_value) / BEATS_PER_WHOLE


def fmt(d: Fraction) -> str:
    """`d=` 的取值：整数不带分母，其余写成 `a/b`。"""
    d = Fraction(d)
    return f"{d.numerator}" if d.denominator == 1 else f"{d.numerator}/{d.denominator}"


def parse(token: str) -> Fraction | None:
    """`d=` 后面的取值 → 音符时值；不是合法分数则返回 None。"""
    try:
        return Fraction(str(token).strip())
    except (ValueError, ZeroDivisionError):
        return None
