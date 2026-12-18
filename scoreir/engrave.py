"""刻谱图元：**一份实现，钢琴与管弦乐共用**。

为什么抽出来
------------
钢琴大谱表与管弦乐总谱要画的东西 90% 相同：符头、符干、符杠、加线、升降号、
谱号、拍号、休止符、括线、装饰音、踏板、弧线几何。两边各写一份，必然漂移 ——
而且漂移不会报错，只会让「同一个音在钢琴谱和总谱里画得不一样」，审计也查不出来
（它只查单份产物）。

所以这里只放**与版面无关**的图元：全部以「谱号 / 底线音级 / 谱间」为参数，
不假设「上面一行高音、下面一行低音」。钢琴的编排（分系统、表情记号朝向、分页）
仍留在 `render_piano.py`；管弦乐的编排在 `render_orchestra.py`。

硬门禁
------
未写 `staff=` 的既有钢琴谱，渲染输出必须与抽取前**逐字节相同**
（`tools/engrave_gate.py` 用已入库 SVG 判定）。重构如果改变了旧谱，就不是重构，
是回归。
"""

from __future__ import annotations

import math
import re
from html import escape as html_escape

from . import instruments as I
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import crossstaff, expression, pedal_ornament as po
from .crossstaff import BOTTOM_STEP, LETTER_STEP
from .visual_spec import UnifiedScoreStyle

ACC_GLYPH = {"#": "\u266f", "b": "\u266d", "": "\u266e"}


SHARP_ORDER = ["F", "C", "G", "D", "A", "E", "B"]


FLAT_ORDER = ["B", "E", "A", "D", "G", "C", "F"]


# 谱号内调号的纵向位置（以谱表底线为 0 的半格数）
KEY_POS = {
    "treble": {
        "sharp": [8, 5, 9, 6, 3, 7, 4],
        "flat": [4, 7, 3, 6, 2, 5, 1],
    },
    "bass": {
        "sharp": [6, 3, 7, 4, 1, 5, 2],
        "flat": [2, 5, 1, 4, 0, 3, -1],
    },
    # 中音 / 次中音谱号：位置 = 距底线的半格数。相邻两个记号满足「升号 +4、降号 +3
    # （模 7）」，与高低音谱号同一套生成规律，只是起始字母落在哪条线上不同。
    # 这两张表由 tests/test_engrave.py 按该规律反查校验，不靠目测。
    "alto": {
        "sharp": [7, 4, 8, 5, 2, 6, 3],
        "flat": [3, 6, 2, 5, 1, 4, 0],
    },
    "tenor": {
        "sharp": [2, 6, 3, 7, 4, 8, 5],
        "flat": [5, 8, 4, 7, 3, 6, 2],
    },
}

# 八度移调谱号（treble-8vb / treble-8va / bass-8vb / bass-8va）：**记谱位置与
# 本行谱号完全相同**，只是实音差一个八度。所以调号位置表直接复用。
# 第一版漏了 treble-8vb —— 男高音声部一渲染就 KeyError，是靠语料里的
# 谱号八度变化统计才发现的。
for _base in ("treble", "bass"):
    for _oct in ("8vb", "8va"):
        KEY_POS[f"{_base}-{_oct}"] = dict(KEY_POS[_base])
KEY_POS["percussion"] = dict(KEY_POS["treble"])   # 打击乐不画调号，占位用
# 记谱同高音谱表、实音低八度：位置与高音谱号完全一致。
KEY_POS["treble-8vb"] = KEY_POS["treble"]
# 无音高打击乐不写调号。
KEY_POS["percussion"] = {"sharp": [], "flat": []}


MAJOR_FIFTHS = {"C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
                "F": -1, "BB": -2, "EB": -3, "AB": -4, "DB": -5, "GB": -6, "CB": -7,
                "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7}


MINOR_FIFTHS = {"A": 0, "E": 1, "B": 2, "F#": 3, "C#": 4, "G#": 5, "D#": 6, "A#": 7,
                "D": -1, "G": -2, "C": -3, "F": -4, "BB": -5, "Eb": -6, "Ab": -7}


HEAD_W = 13.7  # 一个符头的字宽：错位列之间挪动的距离（= 2 * rx + 0.1，正好让符干落在列缝里）


# 符号字形的视觉中心**不在**同一条线上，一个 +5 糊不了三个字形。
# 实测（Segoe UI Symbol 18px，墨迹包围盒 12.25px 高，基线为 0）：
#   ♯ ♮ 上下对称，墨迹中心在基线上方 6.4px；
#   ♭ 的圆腹（最宽带）只占下半截，腹部中心在基线上方 3.2px，符干向上探到 12.4px。
# 调号与临时记号都要「让该响的那一格正好落在符头中心」，所以按字形分别给偏移。
# 共用一个数会让升号偏高 1.4px、降号偏低 1.8px —— 半个格的 1/4，放大图上看得出来。
_ACC_CENTER = {"#": 6.4, "b": 3.2, "": 6.4}     # 基线上方多少 px 是视觉中心


_ACC_REF_SIZE = 18.0


# 字号 18 时 ♯ 的墨迹只有 12.25px 高 —— 正好一个谱间，和符号本身一样高。
# 刻谱惯例里 ♯ 要跨两个谱间（两条横杠之间隔一个间，上下各再探出半个），
# 也就是比符头高出一倍多。所以字号按谱间定，而不是沿用文本字号。
ACC_SIZE = 26.0          # ≈ 1.5 个谱间；谱间 12px 时墨迹高 17.7px


ACC_INK_W = 0.372        # 实测：墨迹宽 / 字号（18px → 6.7px）


ACC_ADV = 0.70           # 调号里相邻两个记号的横向步进 / 字号


_PITCH_RE = re.compile(r"^([A-G])([#b]?)(\d)$")


class _Pen:
    def __init__(self, style: UnifiedScoreStyle, part: str = ""):
        self.st = style
        self.parts: List[str] = []
        self.ink = style.ink_primary
        # 当前正在画的 part。管弦乐渲染器在每个 part 的绘制循环里设置它，
        # 几何审计靠 `data-part` 判断「这个加线/符头属于哪片谱表」——
        # 管弦乐谱表间距只有 30px，一个音挂 3 根加线就伸进相邻声部的谱表区，
        # 靠「最近的那片谱表」猜归属会猜错。钢琴渲染器不设它，输出逐字节不变。
        self.part = part

    def _tag(self) -> str:
        return f' data-part="{self.part}"' if self.part else ""

    @staticmethod
    def _role(role: str) -> str:
        """给新记号打上显式 data-role，让几何审计按语义分类而不是按形状猜。

        踏板线是一条长横线，形状上和谱表线没有区别；装饰音波浪线是 path，
        形状上和圆滑线没有区别。不加这个标记，审计会把踏板线数成第六根谱表线、
        把颤音线当成圆滑线去判「扎进符头」—— 判据算错对象，比算错数更糟。
        """
        return f' data-role="{role}"' if role else ""

    def line(self, x1, y1, x2, y2, w=1.0, color=None, role=""):
        r = self._role(role)
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{color or self.st.staff_line_color}" stroke-width="{w}" stroke-linecap="butt"{r}{self._tag()}/>')

    def text(self, x, y, s, cls="meta", anchor="start", size=None, color=None, role=""):
        extra = f' style="font-size:{size}px"' if size else ""
        fill = f' fill="{color}"' if color else ""
        r = self._role(role)
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" text-anchor="{anchor}"{extra}{fill}{r}{self._tag()}>'
            f'{html_escape(s)}</text>')

    def glyph(self, x, y, s, size=22, anchor="middle", role="", cls="mus"):
        # 谱号/变音记号走 `.smufl`（Bravura 优先），数字与 tr 仍走 `.mus`：
        # Bravura 不含 ASCII 数字，混用会把 4/4 拍号渲染成缺字方块。
        r = self._role(role)
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}" '
            f'text-anchor="{anchor}"{r}{self._tag()}>{html_escape(s)}</text>')

    def ellipse(self, cx, cy, rx, ry, filled=True, stroke=1.6, rot=-18.0, role="",
                cross=False):
        fill = self.ink if filled else "none"
        r = self._role(role)
        # data-cross 是给跨谱表用的显式标记：符头画在另一片谱表上时，几何审计
        # 需要知道「这个符头是本行越位过来的」，否则会把它的加线缺失算到别人头上。
        c = ' data-cross="1"' if cross else ""
        self.parts.append(
            f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx}" ry="{ry}" fill="{fill}" '
            f'stroke="{self.ink}" stroke-width="{stroke}" transform="rotate({rot} {cx:.1f} {cy:.1f})"{r}{c}{self._tag()}/>')

    def path(self, d, w=1.6, color=None, fill="none", role=""):
        r = self._role(role)
        self.parts.append(
            f'<path d="{d}" fill="{fill}" stroke="{color or self.ink}" stroke-width="{w}" '
            f'stroke-linecap="round" stroke-linejoin="round"{r}{self._tag()}/>')

    def rect(self, x, y, w, h, rx=0, fill=None, stroke=None, sw=1.0, role=""):
        f = f' fill="{fill}"' if fill else ' fill="none"'
        s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ''
        r = self._role(role)
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}"{f}{s}{r}{self._tag()}/>')


def _dur_beats(value: Any) -> float:
    if value is None:
        return 1.0
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().lower()
    if "/" in s:
        try:
            num, den = s.split("/", 1)
            return float(num) / float(den) * 4.0
        except (ValueError, ZeroDivisionError):
            return 1.0
    # 无斜杠的数字与分数是**同一套单位**：全音符比例。`d=1` 是整全音符（4 拍），
    # 不是 1 拍。原来它落进下面的字母表查不到、默认 1.0，柱式和弦谱每小节就只画
    # 出一拍，剩下三拍凭空消失 —— 字面、语义层、渲染层必须同一套换算。
    try:
        return float(s) * 4.0
    except ValueError:
        pass
    return {"w": 4.0, "h": 2.0, "q": 1.0, "e": 0.5, "s": 0.25,
            "whole": 4.0, "half": 2.0, "quarter": 1.0, "eighth": 0.5}.get(s, 1.0)


def parse_key_full(key: str) -> Tuple[int, str, bool]:
    """返回 (五度数, 主音名, 是否小调)，支持 "A minor" / "C Major" / "Eb"/"c小调"。

    `parse_key` 是它的二元投影 —— 调式**必须**能拿到：大小调共用同一个五度
    （关系大小调同号），丢了调式，A 小调就会被当成 C 大调来算移调后的调号。
    """
    raw = str(key or "C").strip()
    m = re.match(r"^([a-gA-G])([#b]?)\s*(major|minor|大调|小调|maj|min|m)?", raw)
    if not m:
        return 0, "C", False
    letter = m.group(1).upper()
    acc = m.group(2) or ""
    mode = (m.group(3) or "major").lower()
    minor = mode.startswith("小") or mode in ("minor", "min", "m")
    name = f"{letter}{acc}"
    table = MINOR_FIFTHS if minor else MAJOR_FIFTHS
    for k, v in table.items():
        if k.upper() == name.upper():
            return v, name, minor
    return 0, name, minor


def parse_key(key: str) -> Tuple[int, str]:
    """返回 (五度数, 主音名)，支持 "A minor" / "C Major" / "Eb"/"c小调"。"""
    fifths, name, _minor = parse_key_full(key)
    return fifths, name


def _parse_time(sig: str) -> Tuple[float, int, int]:
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", str(sig or "4/4").strip())
    if not m:
        return 4.0, 4, 4
    num, den = int(m.group(1)), int(m.group(2))
    return num * 4.0 / den, num, den


def _y_of(step: int, bottom_step: int, bottom_y: float, lg: float) -> float:
    return bottom_y - (step - bottom_step) * (lg / 2)


def _step_of_pitch(pitch: str) -> int:
    m = _PITCH_RE.match(pitch)
    if not m:
        return 30
    return int(m.group(3)) * 7 + LETTER_STEP[m.group(1)]


def _rest_glyph(dur: float) -> str:
    """保留字符映射（导出/测试仍可能要看），渲染请用 `draw_rest` 画矢量。"""
    if dur >= 4.0:
        return "\U0001D13B"
    if dur >= 2.0:
        return "\U0001D13C"
    if dur >= 1.0:
        return "\U0001D13D"
    if dur >= 0.5:
        return "\U0001D13E"
    return "\U0001D13F"


def draw_rest(pen, cx: float, bot: float, dur: float, lg: float = 12.0) -> None:
    """把休止符画成**矢量**，不用字体字符。

    为什么必须矢量：`\\U0001D13B` 这些是 SMuFL 私用区的音乐符号，机器上没装
    Bravura/Noto Music 时，浏览器与 SVG 光栅化器都只能吐豆腐块或乱码 ——
    一张总谱里几百个休止符全变成「饾鈾」小字，整页看起来像坏掉的空谱。
    符头一直是矢量椭圆的，休止符没道理依赖字体。
    """
    if dur >= 4.0:                                  # 全休止：挂在第四线上
        y = bot - 3.0 * lg
        pen.rect(cx - 7.0, y, 14.0, lg * 0.92, fill=pen.ink)
        return
    if dur >= 2.0:                                  # 二分休止：坐在第三线上
        h = lg * 0.92
        pen.rect(cx - 7.0, bot - 2.0 * lg - h, 14.0, h, fill=pen.ink)
        return
    if dur >= 1.0:                                  # 四分休止：一道折线
        d = (f"M {cx - 1.2:.1f} {bot - 3.5 * lg:.1f} "
             f"C {cx + 5.2:.1f} {bot - 2.9 * lg:.1f}, "
             f"{cx - 5.6:.1f} {bot - 2.0 * lg:.1f}, "
             f"{cx + 1.4:.1f} {bot - 1.3 * lg:.1f} "
             f"C {cx + 5.6:.1f} {bot - 0.9 * lg:.1f}, "
             f"{cx - 2.6:.1f} {bot - 0.6 * lg:.1f}, "
             f"{cx + 2.2:.1f} {bot - 0.25 * lg:.1f}")
        pen.path(d, 2.6, pen.ink)
        return
    # 八分及更短：符干 + 勾（勾数按 1/2/3）
    x0 = cx - 1.0
    pen.line(x0, bot - 3.4 * lg, x0 + 2.6, bot - 0.7 * lg, 2.2, pen.ink)
    hooks = 1 if dur >= 0.5 else (2 if dur >= 0.25 else 3)
    for i in range(hooks):
        pen.ellipse(x0 + 3.2, bot - 3.4 * lg + 2.0 + i * 7.0, 3.4, 2.2,
                    filled=True, rot=0.0)


def _is_dotted(dur: float) -> bool:
    return any(abs(dur - v) < 1e-6 for v in (3.0, 1.5, 0.75, 6.0))


def _flags(dur: float) -> int:
    if dur >= 1.0:
        return 0
    if dur >= 0.5:
        return 1
    if dur >= 0.25:
        return 2
    return 3


def _draw_notehead(pen: _Pen, x: float, y: float, dur: float, cross: bool = False):
    # 空心符头（二分/全音符）略小于实心——这本身就是刻谱惯例（全音符比二分小一号），
    # 顺带让三度叠置的两圈描边之间留出头发丝缝：擦边相交会连成一串“糖葫芦”。
    hollow = dur >= 2.0
    pen.ellipse(x, y,
                6.6 if hollow else 6.8,
                4.55 if hollow else 4.62,
                filled=not hollow, stroke=1.3, cross=cross)


def _chord_offsets(steps: List[int], up: bool) -> List[float]:
    """和弦里每个音的横向错位量（与传入顺序一一对应）。

    刻谱惯例：同一列画符头，遇到二度（含同度）必须错开一列，否则两个符头
    纵向只差半格，会直接叠死。方向按符干走——符干朝上时较高的那个音让到
    符干右侧，符干朝下时较低的那个音让到左侧，这样符干正好落在两列之间。
    三度及以上同列：谱面上本来就该上下相贴，靠符头收窄留出发丝缝即可。
    """
    n = len(steps)
    if n < 2:
        return [0.0] * n
    col = [0] * n
    # 先处理"贴着符干"的那一端（朝上从最低音起，朝下从最高音起），再逐级向外
    order = sorted(range(n), key=lambda k: steps[k], reverse=not up)
    prev: int | None = None
    for idx in order:
        if prev is not None and abs(steps[prev] - steps[idx]) <= 1:
            col[idx] = 1 - col[prev]
        prev = idx
    sign = 1.0 if up else -1.0
    return [sign * HEAD_W * c for c in col]


def _draw_ledger(pen: _Pen, x: float, step: int, bottom_step: int, bottom_y: float, lg: float, half_w=11):
    lo = min(step, bottom_step)
    hi = max(step, bottom_step + 8)
    # 加线只画在"线位"上：线位与底线相差偶数个半格；间位（奇数）不需要线。
    # 边界常量来自 instruments —— `ledger_lines()` 用同一套数算「画几根」，
    # 这里算「画到哪」；两处各写各的，审计就会报出谱面上不存在的加线。
    if step <= bottom_step + I.LEDGER_BELOW:
        k = bottom_step + I.LEDGER_BELOW
        while k >= step:
            y = bottom_y - (k - bottom_step) * (lg / 2)
            pen.line(x - half_w, y, x + half_w, y, 1.3)
            k -= 2
    elif step >= bottom_step + I.LEDGER_ABOVE:
        k = bottom_step + I.LEDGER_ABOVE
        while k <= step:
            y = bottom_y - (k - bottom_step) * (lg / 2)
            pen.line(x - half_w, y, x + half_w, y, 1.3)
            k += 2


def _acc_left(size: float = ACC_SIZE) -> float:
    """临时记号左移多少：让字形右缘离符头中心还有一格缝。"""
    return 8.0 + ACC_INK_W * float(size)


def _acc_dy(kind: str, size: float) -> float:
    """把「视觉中心落在 y」翻译成「基线该写在哪」。"""
    return _ACC_CENTER[kind] * (float(size) / _ACC_REF_SIZE)


def _draw_sharp(pen: _Pen, x: float, y: float, size=None):
    size = ACC_SIZE if size is None else size
    pen.glyph(x, y + _acc_dy("#", size), "\u266f", size=size, cls="smufl")


def _draw_flat(pen: _Pen, x: float, y: float, size=None):
    size = ACC_SIZE if size is None else size
    pen.glyph(x, y + _acc_dy("b", size), "\u266d", size=size, cls="smufl")


def _draw_natural(pen: _Pen, x: float, y: float, size=None):
    size = ACC_SIZE if size is None else size
    pen.glyph(x, y + _acc_dy("", size), "\u266e", size=size, cls="smufl")


def _key_signature(pen: _Pen, x: float, clef: str, fifths: int, bottom_y: float, lg: float) -> float:
    """在 x 处画调号，返回右边界。"""
    if fifths == 0:
        return x
    kind = "sharp" if fifths > 0 else "flat"
    order = SHARP_ORDER if fifths > 0 else FLAT_ORDER
    positions = KEY_POS.get(clef, KEY_POS["treble"])[kind]
    count = min(len(positions), abs(fifths))      # 打击乐的位置表是空的
    for i in range(count):
        y = bottom_y - positions[i] * (lg / 2)
        dx = x + i * ACC_ADV * ACC_SIZE
        if kind == "sharp":
            _draw_sharp(pen, dx, y)
        else:
            _draw_flat(pen, dx, y)
    return x + count * ACC_ADV * ACC_SIZE + 6


def _draw_clef(pen: _Pen, x: float, clef: str, bottom_y: float, lg: float = 12.0):
    """谱号按"旋涡/两点对准哪条线"来定位，而不是拍脑袋写死基线。

    字形包围盒实测（Segoe UI Symbol, 68px）：G 谱号 32x70，旋涡中心约在
    基线上方 11px；F 谱号 41x43，两点约在基线上方 38px。
    """
    if clef == "treble":
        size = lg * 5.8
        scale = size / 68.0
        # 旋涡中心在基线上方 ~21px（68px 字号实测），且谱号整体略偏上
        spiral_above_baseline = 21.0 * scale
        baseline = (bottom_y - 2 * lg) + spiral_above_baseline + 2.0
        pen.glyph(x, baseline, "\U0001D11E", size=size, cls="smufl")
    elif clef in ("treble-8vb", "treble-8va", "bass-8vb", "bass-8va"):
        # 记谱与本行谱号相同，只在下方（8vb）或上方（8va）加一个小 8。
        base = "treble" if clef.startswith("treble") else "bass"
        _draw_clef(pen, x, base, bottom_y, lg)
        if clef.endswith("8vb"):
            pen.text(x + lg * 1.1, bottom_y + lg * 1.5, "8", cls="clef8",
                     anchor="middle", size=max(10, int(lg * 1.3)))
        else:
            pen.text(x + lg * 1.1, bottom_y - 4 * lg - lg * 0.6, "8", cls="clef8",
                     anchor="middle", size=max(10, int(lg * 1.3)))
    elif clef in ("alto", "tenor"):
        # C 谱号：字形的"缺口"必须对准 C4 所在的那条线 —— 中音谱号在第三线
        # （距底线 2 个谱间），次中音谱号在第四线（距底线 3 个谱间）。
        # 字形视觉中心约在基线上方 0.25 字号处（与 G/F 谱号同一量级的估算），
        # 位置由 tests/test_engrave.py 的渲染复核把关。
        size = lg * 5.6
        ref_y = bottom_y - (2.0 if clef == "alto" else 3.0) * lg
        pen.glyph(x, ref_y + 0.25 * size, "\U0001D121", size=size, cls="smufl")
    elif clef == "percussion":
        # 打击乐谱号不依赖字体：两根竖杠（粗 + 细）跨满五线。
        top = bottom_y - 4 * lg
        pen.rect(x + lg * 0.35, top, lg * 0.55, 4 * lg, fill=pen.ink, role="clef")
        pen.rect(x + lg * 1.25, top, lg * 0.18, 4 * lg, fill=pen.ink, role="clef")
    else:
        size = lg * 7.0
        scale = size / 68.0
        dots_above_baseline = 38.0 * scale
        baseline = (bottom_y - 2 * lg) + dots_above_baseline - 2.0
        pen.glyph(x, baseline, "\U0001D122", size=size, cls="smufl")


def _draw_time_sig(pen: _Pen, x: float, num: int, den: int, bottom_y: float, lg: float):
    # 4/4 这类"两个数字"的常见写法：分子占第三、四线之间，分母占第一、二线之间
    size = lg * 1.75
    pen.glyph(x, bottom_y - 2 * lg + 2, str(num), size=size)
    pen.glyph(x, bottom_y - 8, str(den), size=size)


def _draw_stem_flags(pen: _Pen, x: float, y: float, up: bool, dur: float, lg: float,
                     flags: Optional[int] = None, length: float = 40.0):
    if dur >= 4.0:
        return
    sx = x + 6.8 if up else x - 6.8
    ex = sx
    ey = y - length if up else y + length
    pen.line(sx, y, ex, ey, 1.7, pen.ink)
    n = _flags(dur) if flags is None else flags
    direction = 1 if up else -1
    for i in range(n):
        fy = ey + direction * i * 8
        # 符尾必须是"填充的实心镰刀"：外缘一条弧、内缘一条弧，闭合后填墨。
        # 早先用一条 2.4 宽的描边画弧，放大后是一个空心钩子，不像谱。
        if up:
            d = (f"M {ex:.1f} {fy:.1f} "
                 f"C {ex + 10.5:.1f} {fy + 4.0:.1f}, {ex + 13.0:.1f} {fy + 13.0:.1f}, "
                 f"{ex + 5.6:.1f} {fy + 19.5:.1f} "
                 f"C {ex + 8.6:.1f} {fy + 12.5:.1f}, {ex + 6.2:.1f} {fy + 7.5:.1f}, "
                 f"{ex + 0.4:.1f} {fy + 2.6:.1f} Z")
        else:
            d = (f"M {ex:.1f} {fy:.1f} "
                 f"C {ex - 10.5:.1f} {fy - 4.0:.1f}, {ex - 13.0:.1f} {fy - 13.0:.1f}, "
                 f"{ex - 5.6:.1f} {fy - 19.5:.1f} "
                 f"C {ex - 8.6:.1f} {fy - 12.5:.1f}, {ex - 6.2:.1f} {fy - 7.5:.1f}, "
                 f"{ex - 0.4:.1f} {fy - 2.6:.1f} Z")
        pen.path(d, 1.0, pen.ink, fill=pen.ink)


def _draw_brace(pen: _Pen, x: float, top: float, bottom: float):
    mid = (top + bottom) / 2
    d = (f"M {x:.1f} {top:.1f} C {x - 9:.1f} {top + 10:.1f}, {x - 9:.1f} {mid - 12:.1f}, {x + 3:.1f} {mid:.1f} "
         f"C {x - 9:.1f} {mid + 12:.1f}, {x - 9:.1f} {bottom - 10:.1f}, {x:.1f} {bottom:.1f}")
    pen.path(d, 1.4, pen.ink)


def _beam_groups(events: List["PEvent"]) -> Dict[int, int]:
    """把同一拍内连续的八分/十六分音符分成符杠组（返回 事件下标 -> 组号）。"""
    groups: Dict[int, int] = {}
    i = 0
    gid = 0
    while i < len(events):
        ev = events[i]
        if ev.rest or ev.dur > 0.5 or not ev.notes:
            i += 1
            continue
        beat = int(ev.onset // 1.0 + 1e-9)
        j = i + 1
        while j < len(events):
            nxt = events[j]
            if nxt.rest or nxt.dur > 0.5 or not nxt.notes:
                break
            if int(nxt.onset // 1.0 + 1e-9) != beat:
                break
            j += 1
        if j - i >= 2:
            for k in range(i, j):
                groups[k] = gid
            gid += 1
        i = j
    return groups


def _beam_groups_by_staff(events: List["PEvent"], clef: str) -> Dict[int, int]:
    """按「实际画在哪片谱表」分组符杠，返回 原下标 -> 组号。

    同一拍的八个八分音符里若有一个被 `staff=` 跨到另一片谱表，它必须自己成组
    （或与同样跨过去的音成组）：符杠是一根直线，跨不过 78px 的谱表间隙，
    硬连会画出一条横在两个谱表之间的假谱线。没有跨谱表时结果与 `_beam_groups` 完全相同。
    """
    buckets: Dict[str, List[int]] = {}
    for i, ev in enumerate(events):
        buckets.setdefault(ev.staff or clef, []).append(i)
    if len(buckets) == 1:
        return _beam_groups(events)

    out: Dict[int, int] = {}
    gid = 0
    for key in sorted(buckets):
        idxs = buckets[key]
        sub = _beam_groups([events[i] for i in idxs])
        for j, g in sub.items():
            out[idxs[j]] = g + gid
        gid += (max(sub.values()) + 1) if sub else 0
    return out


def _wavy_path(x0: float, x1: float, y: float, amp: float = 3.0,
               cycles: int = 4) -> str:
    """一段短波浪线。用 Q 而不是长直线，避免被审计当成弧线或谱表线。"""
    if x1 - x0 < 4:
        return ""
    step = (x1 - x0) / cycles
    out = [f"M {x0:.1f} {y:.1f}"]
    for i in range(cycles):
        a = x0 + i * step
        b = a + step
        out.append(f"Q {(a + b) / 2:.1f} {y - amp * 2:.1f} {b:.1f} {y:.1f}")
    return " ".join(out)


def _draw_ornaments(pen: _Pen, ev: "PEvent", cx: float, ys: List[float],
                    bottom_step: int, bot: float, lg: float) -> None:
    """在符头上方画 tr / 波音 / 回音，在左侧画倚音小符头。"""
    if not ev.ornaments or not ys:
        return
    staff_top = bot - 4 * lg
    y_top = min(ys)
    # 高出谱表太多时把符号拉回来；该小节的高音本来就会让小节号自动让位
    base_y = max(y_top - 22.0, staff_top - 44.0)
    layer = 0
    for o in ev.ornaments:
        if o.is_grace:
            gx = cx - 24.0
            gy = _y_of(_step_of_pitch(o.pitch), bottom_step, bot, lg)
            pen.ellipse(gx, gy, 4.3, 3.2, filled=True, stroke=1.2,
                        rot=-18.0, role="gracenote")
            pen.line(gx + 4.0, gy - 1.0, gx + 4.0, gy - 25.0,
                     1.1, color=pen.ink, role="ornament")
            if o.slash:
                # 短倚音的斜线；长倚音（app）没有
                pen.line(gx + 1.0, gy - 17.0, gx + 12.0, gy - 27.0,
                         1.3, color=pen.ink, role="ornament")
            continue
        y = base_y - layer * 13.0
        layer += 1
        if o.kind in ("trill", "tr"):
            pen.text(cx, y - 9.0, "tr", cls="mus", anchor="middle",
                     size=15, role="ornament")
            d = _wavy_path(cx - 13.0, cx + 13.0, y + 3.0, amp=2.0, cycles=4)
            if d:
                pen.path(d, w=1.2, role="ornament")
        elif o.kind == "turn":
            pen.path(f"M {cx - 10:.1f} {y:.1f} Q {cx - 5:.1f} {y - 8:.1f} {cx:.1f} {y:.1f} "
                     f"Q {cx + 5:.1f} {y + 8:.1f} {cx + 10:.1f} {y:.1f}",
                     w=1.5, role="ornament")
        elif o.kind == "arpeggio":
            top, bottom = min(ys) - 4.0, max(ys) + 4.0
            pen.path(f"M {cx - 17:.1f} {bottom:.1f} "
                     f"Q {cx - 23:.1f} {(top + bottom) / 2:.1f} {cx - 17:.1f} {top:.1f} "
                     f"Q {cx - 11:.1f} {(top + bottom) / 2:.1f} {cx - 17:.1f} {bottom:.1f}",
                     w=1.3, role="ornament")
        elif o.kind == "mordent-lower":
            pen.path(f"M {cx - 10:.1f} {y:.1f} L {cx - 5:.1f} {y + 8:.1f} "
                     f"L {cx:.1f} {y:.1f} L {cx + 5:.1f} {y + 8:.1f} "
                     f"L {cx + 10:.1f} {y:.1f} M {cx:.1f} {y - 8:.1f} L {cx:.1f} {y + 8:.1f}",
                     w=1.4, role="ornament")
        else:                                   # mordent（上波音）
            pen.path(f"M {cx - 10:.1f} {y:.1f} L {cx - 5:.1f} {y - 8:.1f} "
                     f"L {cx:.1f} {y:.1f} L {cx + 5:.1f} {y - 8:.1f} "
                     f"L {cx + 10:.1f} {y:.1f} M {cx:.1f} {y - 8:.1f} L {cx:.1f} {y + 8:.1f}",
                     w=1.4, role="ornament")


def _draw_articulation(pen: _Pen, artic: str, cx: float, y: float, up: bool) -> None:
    """在符头上/下方画演奏法记号：跳音点、重音「>」、保持音横线、强重音「^」。

    位置：符干朝上时记号在下方，朝下时在上方 —— 永远让开符干。
    `y` 是符头（和弦取靠记号一侧的音）的纵坐标。
    """
    if not artic:
        return
    a = artic.strip().lower()
    yy = y + 16.0 if up else y - 16.0
    if a in ("staccato", "stacc.", "stacc"):
        pen.ellipse(cx, yy, 2.3, 2.3, filled=True, stroke=0.0, role="artic")
    elif a in ("tenuto", "ten"):
        pen.line(cx - 7.0, yy, cx + 7.0, yy, 1.6, role="artic")
    elif a in ("marcato", "strong-accent", "^"):
        # 强重音：∧/∨ 尖顶朝外的高楔形
        if up:
            pen.path(f"M {cx - 7:.1f} {yy - 3:.1f} L {cx:.1f} {yy + 4:.1f} "
                     f"L {cx + 7:.1f} {yy - 3:.1f}", w=1.7, role="artic")
        else:
            pen.path(f"M {cx - 7:.1f} {yy + 3:.1f} L {cx:.1f} {yy - 4:.1f} "
                     f"L {cx + 7:.1f} {yy + 3:.1f}", w=1.7, role="artic")
    else:
        # 重音：水平「>」楔形（与强重音的 ∧ 明显不同）
        pen.path(f"M {cx - 6:.1f} {yy - 4:.1f} L {cx + 6:.1f} {yy:.1f} "
                 f"L {cx - 6:.1f} {yy + 4:.1f}", w=1.7, role="artic")


def _pedal_close(pen: _Pen, x0: float, x1: float, y: float, ty: float) -> None:
    """踏板段收尾：水平线 + 末端直角 + 抬起的 `*`。"""
    if x1 - x0 < 3.0:
        x1 = x0 + 3.0
    pen.path(f"M {x0:.1f} {y:.1f} L {x1:.1f} {y:.1f} L {x1:.1f} {y + 7:.1f}",
             w=1.3, role="pedal")
    # 星号留在断口**右侧**：与直角同点会叠成一团看不出的墨疙瘩
    pen.text(x1 + 8.0, ty, "*", cls="ped", anchor="middle", size=16, role="pedal")


def _draw_pedals(pen: _Pen, marks: List[Tuple[float, str]], bass_bot: float,
                 left_x: float, right_x: float, carry_open: bool) -> bool:
    """画一行的踏板线，返回「本行结束时踏板是否仍踩着」（跨系统切段用）。

    标准记法是 `Ped. ───── *`：踩下处写 Ped.，抬起处写星号，中间一条带直角的横线。
    `change` 是同一位置上先收再起的半踏板换。`carry_open` 表示上一行延续过来的
    踏板，本行左端不重复写 Ped.。
    """
    y = bass_bot + 20.0
    ty = bass_bot + 34.0
    down_x: float | None = left_x if carry_open else None
    for x, action in marks:
        if action == "down":
            if down_x is not None:
                _pedal_close(pen, down_x, x - 6.0, y, ty)
            pen.text(x, ty, "Ped.", cls="ped", anchor="start", size=13, role="pedal")
            down_x = x + 27.0
        elif action == "up":
            if down_x is None:
                pen.text(x, ty, "*", cls="ped", anchor="middle", size=16, role="pedal")
            else:
                _pedal_close(pen, down_x, x, y, ty)
                down_x = None
        elif action == "change":
            if down_x is not None:
                # 星号会落在 x-14+8 = x-6，正好给 x+4 的 Ped. 让出位置
                _pedal_close(pen, down_x, x - 14.0, y, ty)
            pen.text(x + 4.0, ty, "Ped.", cls="ped", anchor="start",
                     size=13, role="pedal")
            down_x = x + 31.0
    if down_x is not None:
        # 延续到行末：只画横线，不写星号（还没抬起）
        pen.path(f"M {down_x:.1f} {y:.1f} L {right_x:.1f} {y:.1f}",
                 w=1.3, role="pedal")
    return down_x is not None


def _arc_xy(pen: _Pen, xa: float, xb: float, ya: float, yb: float, above: bool,
            bulge: float, width: float = 2.0) -> None:
    """`bulge` 是**真实最高点**相对两端中点的距离。

    二次贝塞尔在 t=1/2 处的高度是 (ya + yb)/4 + cy/2 + (ya + yb)/4，也就是
    两端中点与 `cy` 的平均值——所以控制点要放到两倍远，否则画出来的弧只有
    设定值的一半高，两小节长的圆滑线会压成一条几乎水平的直线。

    两端可以不同高：句子从高音走到低音时，弧线跟着走，而不是悬在半空。
    """
    mid = (ya + yb) / 2.0
    cy = mid - bulge * 2.0 if above else mid + bulge * 2.0
    pen.path(f"M {xa:.1f} {ya:.1f} Q {(xa + xb) / 2:.1f} {cy:.1f} {xb:.1f} {yb:.1f}",
             width, pen.ink, fill="none")


def _cap_apex(bulge: float, ya: float, yb: float, limit: float, floor: float) -> float:
    """按**真实顶点**压弧高：两端不等高时，二次贝塞尔的顶点比 mid-bulge 更高。

        y(t) = (1-t)²·ya + 2t(1-t)·cy + t²·yb,  cy = mid - 2·bulge
        min y = (ya·yb - cy²) / (ya + yb - 2·cy)

    两端差 48px、bulge 56px 时，真实顶点比 mid-56 高 3.4px —— 正好把小节号预留的
    5px 间隙吃掉一半。令 min y = limit 得 bulge² - H·bulge + d²/4 = 0，取较大根。
    """
    mid = (ya + yb) / 2.0
    d = abs(ya - yb) / 2.0
    h = mid - limit
    if h <= 0 or d >= h:
        return floor                       # 端点已在限位之上，怎么拱都会碰
    return max(floor, min(bulge, (h + math.sqrt(h * h - d * d)) / 2.0))


def _hairpin_seg(pen: _Pen, sys_idx: int, xa: float, xb: float, t0: float, t1: float,
                 label: str, bounds: Dict[int, Tuple[float, float, float]], lg: float) -> None:
    """发卡线的一段：开口宽度随整体进度插值，跨系统时两边接得上。"""
    staff_bot = bounds.get(sys_idx, (0.0, 0.0, 0.0))[2]
    # 发卡线贴着谱表（+14…+36），力度记号排在它下面（基线 +58）：反过来会让
    # 楔形开口压住 p/mf/f 的字身
    y = staff_bot + 24
    # 开口半宽 15px：11px 在 300dpi 下只有 1 毫米，跨系统时每段只走一小截锥度，
    # 看上去就跟谱表线一样是两条平行横线。
    span = 15.0
    if label == "dim":
        left, right = span * (1.0 - t0), span * (1.0 - t1)
    else:
        left, right = span * t0, span * t1
    # 一段里只走一小截锥度时（一个 8 小节的渐强被切成四行，每行只摊到 25%），
    # 画出来就是两条平行横线，看着像多画了一条谱表线。这里强制每段至少收/放
    # 6px：跨行处本来就要断开重起，断开处的宽度不连续比"看不见锥度"好。
    if label == "dim" and left - right < 6.0:
        right = left - 6.0
    elif label != "dim" and right - left < 6.0:
        right = left + 6.0
    left, right = max(0.6, left), max(0.6, right)
    pen.line(xa, y - left, xa, y + left, 1.6, pen.ink)
    pen.line(xa, y - left, xb, y - right, 1.6, pen.ink)
    pen.line(xa, y + left, xb, y + right, 1.6, pen.ink)
