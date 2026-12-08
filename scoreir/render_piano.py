"""大谱表（钢琴）渲染后端。

为什么单独一个模块：五线谱家族里，"单行谱"和"钢琴大谱表 + 双声部 + 和弦"
的排版规则差别太大（时间比例对齐、跨行小节线、连谱号、上下谱表分工），
塞进通用卡片式渲染器会把两边都写坏。这里只负责 rendererKind == "grand"。

规则即数据：谱号、调号、拍号、速度全部来自 bundle 的 header 与规则 render 段，
不针对任何一首曲子写死。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from html import escape as html_escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import crossstaff, expression, pedal_ornament as po, spacing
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
}

MAJOR_FIFTHS = {"C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
                "F": -1, "BB": -2, "EB": -3, "AB": -4, "DB": -5, "GB": -6, "CB": -7,
                "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7}
MINOR_FIFTHS = {"A": 0, "E": 1, "B": 2, "F#": 3, "C#": 4, "G#": 5, "D#": 6, "A#": 7,
                "D": -1, "G": -2, "C": -3, "F": -4, "BB": -5, "Eb": -6, "Ab": -7}


# ---------------------------------------------------------------------------
# 模型
# ---------------------------------------------------------------------------

@dataclass
class PNote:
    letter: str
    acc: str
    octave: int
    midi: Optional[int]
    step: int


@dataclass
class PEvent:
    onset: float
    dur: float
    notes: List[PNote]
    rest: bool = False
    dynamic: str = ""
    text: str = ""
    expr: List[str] = field(default_factory=list)   # slur:open / tie / hairpin:cresc …
    pedal: str = ""                                 # down / up / change；整曲一条时间线
    ornaments: Tuple["po.Ornament", ...] = ()      # 依附本事件的装饰音
    staff: str = ""                                 # "" = 本行谱表；treble / bass = 跨谱表


@dataclass(frozen=True)
class Pos:
    """一个音在画布上的落点：圆滑线、连音线、发卡线都靠它定位。"""

    sys: int
    x: float
    y_top: float
    y_bot: float
    up: bool
    staff_bot: float = 0.0
    staff: str = ""      # 实际画在哪片谱表上（跨谱表时与本行不同）


@dataclass
class PMeasure:
    number: int
    voices: Dict[str, List[PEvent]] = field(default_factory=dict)


@dataclass
class PScore:
    title: str
    composer: str
    fifths: int
    time_sig: str
    tempo: str
    beats: float
    voice_order: List[str]
    measures: List[PMeasure]
    sha: str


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


def parse_key(key: str) -> Tuple[int, str]:
    """返回 (五度数, 主音名)，支持 "A minor" / "C Major" / "Eb"/"c小调"。"""
    raw = str(key or "C").strip()
    low = raw.lower()
    m = re.match(r"^([a-gA-G])([#b]?)\s*(major|minor|大调|小调|maj|min|m)?", raw)
    if not m:
        return 0, "C"
    letter = m.group(1).upper()
    acc = m.group(2) or ""
    mode = (m.group(3) or "major").lower()
    if mode.startswith("小") or mode in ("minor", "min", "m"):
        key = f"{letter}{acc}"
        for k, v in MINOR_FIFTHS.items():
            if k.upper() == key.upper():
                return v, f"{letter}{acc}"
        return 0, key
    key = f"{letter}{acc}"
    for k, v in MAJOR_FIFTHS.items():
        if k.upper() == key.upper():
            return v, key
    return 0, key


def _parse_time(sig: str) -> Tuple[float, int, int]:
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", str(sig or "4/4").strip())
    if not m:
        return 4.0, 4, 4
    num, den = int(m.group(1)), int(m.group(2))
    return num * 4.0 / den, num, den


def _note_from_analysis(a: Dict[str, Any]) -> Optional[PNote]:
    letter = str(a.get("noteName") or "").strip()
    if not letter or letter[0].upper() not in LETTER_STEP:
        return None
    letter = letter[0].upper()
    acc = str(a.get("accidental") or "")
    octave = a.get("octave")
    try:
        octave = int(octave)
    except (TypeError, ValueError):
        octave = 4
    midi = a.get("midi")
    if midi is None:
        midi = (octave + 1) * 12 + LETTER_STEP[letter] + (1 if acc == "#" else -1 if acc == "b" else 0)
    return PNote(letter=letter, acc=acc, octave=octave, midi=int(midi),
                 step=octave * 7 + LETTER_STEP[letter])


def build_pscore(bundle: Any) -> PScore:
    data = bundle.to_dict() if hasattr(bundle, "to_dict") else bundle
    meta: Dict[str, str] = {}
    for node in data.get("nodes", []):
        if (node.get("type") or "") != "header":
            continue
        a = node.get("analysis") or {}
        key = str(a.get("key") or "").strip().lower()
        val = a.get("value")
        if key and val is not None:
            meta[key] = str(val).strip()

    fifths, _ = parse_key(meta.get("key", "C Major"))
    beats, _, _ = _parse_time(meta.get("time", "4/4"))
    declared = [v.strip().lower() for v in str(meta.get("voices", "rh,lh")).split(",") if v.strip()]

    # 每个声部各自分小节（谱面按"左手若干小节 / 右手若干小节"分段书写时，
    # 小节线只对当前声部生效），最后按小节序号合并成大谱表的一行。
    per_voice: Dict[str, List[List[PEvent]]] = {}
    closed: Dict[str, bool] = {}
    onsets: Dict[str, float] = {}
    current = declared[0] if declared else "rh"

    for node in data.get("nodes", []):
        ntype = (node.get("type") or "").lower()
        a = node.get("analysis") or {}
        if ntype == "header":
            key = str(a.get("key") or "").strip().lower()
            if key == "voice" and a.get("value"):
                current = str(a["value"]).strip().lower()
            continue
        if ntype in ("barline", "bar") or (node.get("surface") or "").strip() == "|":
            if per_voice.get(current):
                closed[current] = True
                onsets[current] = 0.0
            continue

        voice = str(a.get("voice") or current).lower()
        dur = _dur_beats(a.get("d", a.get("duration")))
        # 休止符有三种写法：结构化字段 rest、音名 R、字面 R/0。字面是大小写不敏感
        # 的——`R d=3/4` 编译成 type=rest 但 analysis 里不带 rest 字段，只看字段会
        # 把整小节休止当成"没有音符的事件"画成空白，连休止符都不画。
        rest = bool(a.get("rest")) or str(a.get("noteName", "")).lower() in ("r", "rest") \
            or (node.get("surface") or "").strip().upper() in ("R", "0", "REST") \
            or (node.get("type") or "").lower() == "rest"

        notes: List[PNote] = []
        if a.get("stack"):
            for sub in a["stack"]:
                n = _note_from_analysis(sub)
                if n:
                    notes.append(n)
        elif not rest:
            n = _note_from_analysis(a)
            if n:
                notes.append(n)

        bars = per_voice.setdefault(voice, [])
        if not bars or closed.get(voice):
            bars.append([])
            closed[voice] = False
            onsets[voice] = 0.0
        # 拍数溢出时自动换行（谱料没写小节线也能正确排版）
        on = onsets.get(voice, 0.0)
        if on > 0 and on + dur - 1e-6 > beats:
            bars.append([])
            on = 0.0
        pedal, _bad_pedal = po.parse_pedal(a.get("ped"))
        ornaments, _bad_orn = po.parse_ornaments(a.get("orn"))
        staff, _bad_staff = crossstaff.parse_staff(a.get("staff"))
        ev = PEvent(onset=on, dur=dur, notes=notes, rest=rest,
                    dynamic=str(a.get("dynamic") or a.get("dyn") or ""),
                    text=str(a.get("text") or ""),
                    expr=expression.tokens(a),
                    pedal=pedal, ornaments=tuple(ornaments), staff=staff)
        bars[-1].append(ev)
        onsets[voice] = on + dur

    order = [v for v in declared if v in per_voice] + [v for v in per_voice if v not in declared]
    n_measures = max((len(v) for v in per_voice.values()), default=1) or 1
    measures: List[PMeasure] = []
    for i in range(n_measures):
        voices_i = {v: per_voice[v][i] for v in order if i < len(per_voice.get(v, []))}
        measures.append(PMeasure(number=i + 1, voices=voices_i))

    return PScore(
        title=meta.get("title") or "Untitled",
        composer=meta.get("composer") or "",
        fifths=fifths,
        time_sig=meta.get("time", "4/4"),
        tempo=meta.get("tempo", ""),
        beats=beats,
        voice_order=order,
        measures=measures,
        sha=str(data.get("_sha") or ""),
    )


# ---------------------------------------------------------------------------
# SVG 绘制
# ---------------------------------------------------------------------------

class _Pen:
    def __init__(self, style: UnifiedScoreStyle):
        self.st = style
        self.parts: List[str] = []
        self.ink = style.ink_primary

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
            f'stroke="{color or self.st.staff_line_color}" stroke-width="{w}" stroke-linecap="butt"{r}/>')

    def text(self, x, y, s, cls="meta", anchor="start", size=None, color=None, role=""):
        extra = f' style="font-size:{size}px"' if size else ""
        fill = f' fill="{color}"' if color else ""
        r = self._role(role)
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" text-anchor="{anchor}"{extra}{fill}{r}>'
            f'{html_escape(s)}</text>')

    def glyph(self, x, y, s, size=22, anchor="middle", role=""):
        r = self._role(role)
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" class="mus" font-size="{size}" '
            f'text-anchor="{anchor}"{r}>{html_escape(s)}</text>')

    def ellipse(self, cx, cy, rx, ry, filled=True, stroke=1.6, rot=-18.0, role="",
                cross=False):
        fill = self.ink if filled else "none"
        r = self._role(role)
        # data-cross 是给跨谱表用的显式标记：符头画在另一片谱表上时，几何审计
        # 需要知道「这个符头是本行越位过来的」，否则会把它的加线缺失算到别人头上。
        c = ' data-cross="1"' if cross else ""
        self.parts.append(
            f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx}" ry="{ry}" fill="{fill}" '
            f'stroke="{self.ink}" stroke-width="{stroke}" transform="rotate({rot} {cx:.1f} {cy:.1f})"{r}{c}/>')

    def path(self, d, w=1.6, color=None, fill="none", role=""):
        r = self._role(role)
        self.parts.append(
            f'<path d="{d}" fill="{fill}" stroke="{color or self.ink}" stroke-width="{w}" '
            f'stroke-linecap="round" stroke-linejoin="round"{r}/>')

    def rect(self, x, y, w, h, rx=0, fill=None, stroke=None, sw=1.0, role=""):
        f = f' fill="{fill}"' if fill else ' fill="none"'
        s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ''
        r = self._role(role)
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}"{f}{s}{r}/>')


def _rest_glyph(dur: float) -> str:
    if dur >= 4.0:
        return "\U0001D13B"
    if dur >= 2.0:
        return "\U0001D13C"
    if dur >= 1.0:
        return "\U0001D13D"
    if dur >= 0.5:
        return "\U0001D13E"
    return "\U0001D13F"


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


HEAD_W = 13.7  # 一个符头的字宽：错位列之间挪动的距离（= 2 * rx + 0.1，正好让符干落在列缝里）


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
    # 加线只画在"线位"上：线位与底线相差偶数个半格；间位（奇数）不需要线
    if step <= bottom_step - 2:
        k = bottom_step - 2
        while k >= step:
            y = bottom_y - (k - bottom_step) * (lg / 2)
            pen.line(x - half_w, y, x + half_w, y, 1.3)
            k -= 2
    elif step >= bottom_step + 10:
        k = bottom_step + 10
        while k <= step:
            y = bottom_y - (k - bottom_step) * (lg / 2)
            pen.line(x - half_w, y, x + half_w, y, 1.3)
            k += 2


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


def _acc_left(size: float = ACC_SIZE) -> float:
    """临时记号左移多少：让字形右缘离符头中心还有一格缝。"""
    return 8.0 + ACC_INK_W * float(size)


def _acc_dy(kind: str, size: float) -> float:
    """把「视觉中心落在 y」翻译成「基线该写在哪」。"""
    return _ACC_CENTER[kind] * (float(size) / _ACC_REF_SIZE)


def _draw_sharp(pen: _Pen, x: float, y: float, size=None):
    size = ACC_SIZE if size is None else size
    pen.glyph(x, y + _acc_dy("#", size), "\u266f", size=size)


def _draw_flat(pen: _Pen, x: float, y: float, size=None):
    size = ACC_SIZE if size is None else size
    pen.glyph(x, y + _acc_dy("b", size), "\u266d", size=size)


def _draw_natural(pen: _Pen, x: float, y: float, size=None):
    size = ACC_SIZE if size is None else size
    pen.glyph(x, y + _acc_dy("", size), "\u266e", size=size)


def _key_signature(pen: _Pen, x: float, clef: str, fifths: int, bottom_y: float, lg: float) -> float:
    """在 x 处画调号，返回右边界。"""
    if fifths == 0:
        return x
    kind = "sharp" if fifths > 0 else "flat"
    order = SHARP_ORDER if fifths > 0 else FLAT_ORDER
    positions = KEY_POS[clef][kind]
    count = min(7, abs(fifths))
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
        pen.glyph(x, baseline, "\U0001D11E", size=size)
    else:
        size = lg * 7.0
        scale = size / 68.0
        dots_above_baseline = 38.0 * scale
        baseline = (bottom_y - 2 * lg) + dots_above_baseline - 2.0
        pen.glyph(x, baseline, "\U0001D122", size=size)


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


def _draw_brace(pen: _Pen, x: float, top: float, bottom: float):
    mid = (top + bottom) / 2
    d = (f"M {x:.1f} {top:.1f} C {x - 9:.1f} {top + 10:.1f}, {x - 9:.1f} {mid - 12:.1f}, {x + 3:.1f} {mid:.1f} "
         f"C {x - 9:.1f} {mid + 12:.1f}, {x - 9:.1f} {bottom - 10:.1f}, {x:.1f} {bottom:.1f}")
    pen.path(d, 1.4, pen.ink)


def _measure_weights(score: PScore) -> List[float]:
    """每小节的版面权重（时值对数宽度之和），既决定每行几小节，也决定小节宽度。"""
    return [spacing.measure_weight(
        [(e.onset, e.dur) for evs in m.voices.values() for e in evs])
        for m in score.measures]


def _system_plan(score: PScore, style: UnifiedScoreStyle) -> List[List[int]]:
    """按每小节的版面权重决定每行放几小节（2–5 小节，不写死 4 小节）。

    权重来自 spacing.measure_weight：十六分音符多的小节重、全音符多的小节轻。
    这样密集小节不会被挤成一团，稀疏小节也不会空出半个系统。
    """
    weights = _measure_weights(score)
    default = max(2, min(6, int(round(12.0 / max(1.0, score.beats)))))
    budget = default * (sum(weights) / max(1, len(weights))) * 1.15 if weights else 4.0
    # 两声部的大谱表每行最多四小节。左手是连续的八分/十六分音型时，第五小节会把
    # 两组符杠挤到一起 —— 单声部谱没有这个问题，所以上限按声部数分档，不是全局写死。
    voices = len([v for v in score.voice_order if v])
    cap = 4 if voices >= 2 else max(2, min(5, default + 1))
    return spacing.plan_systems(weights, budget, min_measures=2, max_measures=cap)


def _measure_positions(measure: "PMeasure", avail: float) -> Dict[float, float]:
    """一小节内的横向位置：按弹性时值间距算，两个声部共用同一套时间列。

    以前是 onset * (avail / max_onset) 线性缩放，四分音符和十六分音符的
    视觉宽度差 4 倍；现在走 W(d) = W0·(1 + 0.65·log2(d/d_min))，
    长音拿到的额外宽度按对数增长，密集处不再相撞。
    """
    from . import spacing
    spans = [(e.onset, e.dur) for evs in measure.voices.values() for e in evs]
    if not spans:
        return {}
    return spacing.elastic_positions(spans, max(avail, 1.0), min_gap=22.0)


def render_grand_svg(bundle: Any, style: UnifiedScoreStyle, *,
                     systems: Optional[List[List[int]]] = None,
                     page: Any = None, page_index: int = 0,
                     page_count: int = 1) -> str:
    score = build_pscore(bundle)
    st = style
    W = int(page.width) if page is not None else st.canvas_width
    mx = st.margin_x
    usable = W - 2 * mx

    lg = 12.0
    staff_h = 4 * lg
    staff_gap = 78.0
    sys_top_pad = SYS_TOP_PAD      # 小节号写在谱表上方，需给小字留出行距
    sys_h = sys_top_pad + staff_h + staff_gap + staff_h + SYS_BOT_PAD
    n_measures = len(score.measures)
    weights = _measure_weights(score)
    plan_all = _system_plan(score, st)
    systems = plan_all if systems is None else systems
    n_systems = max(1, len(systems))

    # 分页时页眉只在首页占满高度，续页用细页眉
    if page is not None and page_index > 0:
        header_h = int(page.running_header)
    else:
        header_h = st.header_height

    if page is not None:
        total_h = int(page.height)
    else:
        total_h = int(st.margin_top + header_h + n_systems * sys_h
                      + (n_systems - 1) * 40 + 110)


    fam = '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Noto Sans", sans-serif'
    pen = _Pen(st)
    sha = ""
    if hasattr(bundle, "sources") and bundle.sources:
        sha = str(bundle.sources[0].get("sha256") or "")
    version = str(getattr(bundle, "irVersion", "2.0.0"))

    parts: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{total_h}" viewBox="0 0 {W} {total_h}">',
        f'  <metadata><scoreir version="{html_escape(version)}" rule="piano" sha256="{sha}"/></metadata>',
        '  <rect width="100%" height="100%" fill="#FFFFFF"/>',
        '  <style>',
        f'    text {{ font-family: {fam}; }}',
        f'    .title {{ font-size: {st.title_size}px; font-weight: 700; fill: {st.ink_primary}; }}',
        f'    .meta {{ font-size: {st.meta_size}px; fill: {st.ink_secondary}; }}',
        f'    .badge {{ font-size: {st.badge_size}px; font-weight: 700; fill: {st.accent_fg}; }}',
        f'    .mnum {{ font-size: 13px; font-weight: 700; fill: {st.ink_secondary}; }}',
        f'    .mus {{ font-family: "Segoe UI Symbol", "Noto Music", "Bravura", serif; fill: {st.ink_primary}; }}',
        f'    .tsig {{ font-size: 26px; font-weight: 700; fill: {st.ink_primary}; }}',
        f'    .dyn {{ font-size: 19px; font-weight: 700; font-style: italic; fill: {st.ink_primary}; '
        f'font-family: "Times New Roman", serif; }}',
        f'    .ped {{ font-size: 13px; font-style: italic; fill: {st.ink_primary}; '
        f'font-family: "Times New Roman", serif; }}',
        f'    .tempo {{ font-size: 15px; font-style: italic; fill: {st.ink_primary}; '
        f'font-family: "Segoe UI Symbol", "Microsoft YaHei", sans-serif; }}',
        f'    .foot {{ font-size: {st.footer_size}px; fill: {st.ink_secondary}; }}',
        f'    .composer {{ font-size: 15px; fill: {st.ink_secondary}; text-anchor: end; }}',
        '  </style>',
    ]

    # ---- header ----
    y0 = st.margin_top
    badge_w = max(150, len("PIANO · 大谱表") * 14 + 30)
    if page is not None and page_index > 0:
        # 续页：细页眉，只留曲名与页码，把版面让给谱
        parts.append(f'<text x="{mx}" y="{y0 + 18}" class="meta">'
                     f'{html_escape(score.title)}　（续）</text>')
        parts.append(f'<text x="{W - mx}" y="{y0 + 18}" class="composer">'
                     f'{page_index + 1} / {page_count}</text>')
    else:
        parts.append(f'<rect x="{mx}" y="{y0}" width="{badge_w}" height="32" rx="6" fill="{st.accent_bg}" stroke="{st.accent_border}"/>')
        parts.append(f'<text x="{mx + 14}" y="{y0 + 22}" class="badge">PIANO · 大谱表</text>')
        if score.fifths > 0:
            key_txt = f"{score.fifths} 个升号"
        elif score.fifths < 0:
            key_txt = f"{abs(score.fifths)} 个降号"
        else:
            key_txt = "无升降号"
        parts.append(f'<text x="{mx + badge_w + 14}" y="{y0 + 22}" class="meta">'
                     f'{html_escape(score.time_sig)} · {key_txt} · {len(score.voice_order)} 声部</text>')
        if score.composer:
            parts.append(f'<text x="{W - mx}" y="{y0 + 22}" class="composer">{html_escape(score.composer)}</text>')
        parts.append(f'<text x="{W / 2}" y="{y0 + 44}" text-anchor="middle" class="title">{html_escape(score.title)}</text>')
    div_y = y0 + header_h - 12
    parts.append(f'<line x1="{mx}" y1="{div_y}" x2="{W - mx}" y2="{div_y}" stroke="{st.rule_divider_color}" stroke-width="2"/>')

    body_y = y0 + header_h
    time_num, time_den = 4, 4
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", score.time_sig or "4/4")
    if m:
        time_num, time_den = int(m.group(1)), int(m.group(2))

    # 纵向均分：页面给定高度时，把剩余空间平摊到系统之间，
    # 否则整页谱会挤在上半页、下面留一大块空白（单张长图不需要，它本来就贴合）
    bottom_limit = total_h - 96
    avail_v = max(0.0, bottom_limit - body_y)
    sys_step = max(sys_h + 24, avail_v / max(1, n_systems))

    # 表情记号要跨小节/跨系统，位置先攒起来，等所有系统画完再统一描线
    expr_systems: List[Tuple[int, float, float, Dict[Tuple[str, int], "Pos"]]] = []
    sys_pos_all: Dict[Tuple[str, Tuple[int, int]], Pos] = {}
    sys_bounds: Dict[int, Tuple[float, float]] = {}

    # 每个系统里最高的那点墨迹（相对谱表底线，向上为正）。小节号写在谱表上方固定的
    # 高度上，旋律一旦高过它，字和符头就抢同一个位置 —— 字是可以省的，符头不能。
    # 所以先量出每个系统的高音，写到那儿会撞就不写那一个小节号。
    top_ink: Dict[int, float] = {}
    # 每个小节号**画在哪**（横向范围）。弧线只给真正挡在它下面的那个字让路：
    # 一行里只要有一个号就把整行的弧压下去，会把远离所有字的长弧压进符头。
    barnum_x: Dict[int, List[float]] = {}
    # 踏板标记先攒起来：跨小节、跨系统都要连成一条线，不能一个小节画一段
    pedal_marks: Dict[int, List[Tuple[float, float, str]]] = {}
    pedal_carry = False
    for si, idxs in enumerate(systems):
        hi = -1e9
        for mi in idxs:
            if mi >= n_measures:
                continue
            for voice, evs in score.measures[mi].voices.items():
                vclef = _voice_clef(voice, score.voice_order)
                for e in evs:
                    # 跨谱表写进高音谱表的音同样会顶到小节号，必须一并量进来
                    if (e.staff or vclef) != "treble":
                        continue
                    for n in e.notes:
                        if n.step is not None:
                            hi = max(hi, (n.step - 30) * (lg / 2))
        top_ink[si] = hi if hi > -1e8 else 0.0

    for sys_idx, m_idxs in enumerate(systems):
        chunk = [score.measures[i] for i in m_idxs if i < n_measures]
        if not chunk:
            continue
        sy = body_y + sys_idx * sys_step
        treble_top = sy + sys_top_pad
        treble_bot = treble_top + staff_h
        bass_top = treble_bot + staff_gap
        bass_bot = bass_top + staff_h

        n_m = len(chunk)
        # 每行都铺满可用宽度（各系统小节数可以不同）
        sys_w = usable

        # 五线
        for i in range(5):
            pen.line(mx, treble_top + i * lg, mx + sys_w, treble_top + i * lg, 0.9)
            pen.line(mx, bass_top + i * lg, mx + sys_w, bass_top + i * lg, 0.9)

        # 连谱号 + 起始小节线
        _draw_brace(pen, mx - 8, treble_top, bass_bot)
        pen.line(mx - 2, treble_top, mx - 2, bass_bot, 1.6, st.barline_color)
        pen.line(mx, treble_top, mx, bass_bot, 1.2, st.barline_color)

        # 谱号 / 调号 / 拍号（每行重复谱号与调号，拍号仅首行）
        _draw_clef(pen, mx + 18, "treble", treble_bot)
        _draw_clef(pen, mx + 18, "bass", bass_bot)
        kx = mx + 62
        kx1 = _key_signature(pen, kx, "treble", score.fifths, treble_bot, lg)
        kx2 = _key_signature(pen, kx, "bass", score.fifths, bass_bot, lg)
        if sys_idx == 0:
            tx = max(kx1, kx2) + 14
            _draw_time_sig(pen, tx, time_num, time_den, treble_bot, lg)
            _draw_time_sig(pen, tx, time_num, time_den, bass_bot, lg)
            if score.tempo:
                pen.text(mx + 2, treble_top - 32, score.tempo, cls="tempo")

        # 左侧谱号+调号列在所有小节之前统一预留，保证每小节可用宽度一致
        left_col = max(kx1, kx2) + (42 if sys_idx == 0 else 14)
        span = (mx + sys_w) - left_col
        # 小节宽度按内容权重分配：密集小节宽、全音符小节窄，而不是平均切
        sys_weights = [max(0.1, weights[i]) for i in m_idxs if i < n_measures]
        w_sum = sum(sys_weights) or 1.0
        widths = [span * w / w_sum for w in sys_weights]
        sys_pos: Dict[Tuple[str, int], "Pos"] = {}
        cursor = left_col

        for mi, meas in enumerate(chunk):
            m_w = widths[mi] if mi < len(widths) else span / max(1, n_m)
            x0 = cursor
            x1 = x0 + m_w
            cursor = x1
            # 小节号该不该写，要看**本小节**最高的符头会不会顶到字：
            # 符头上沿必须比字基线低，换算到「高出谱表底线多少」就是
            # staff_h + BARNUM_DY - 11，再加 20 的余量（符头半高 6 + 弧线间隙
            # 10 + 弧高下限 4）。
            #
            # 以前这里用整行的最高音，一行里只要有一个 C6，这一行七个小节号就
            # 全被挤掉 —— 一整页翻下来一个小节号都没有，根本没法定位。逐小节量
            # 之后，高音那一个小节让位，其余照写。
            if meas.number > 1:
                row_top = -1e9
                for _v, _evs in meas.voices.items():
                    _vclef = _voice_clef(_v, score.voice_order)
                    for _e in _evs:
                        if (_e.staff or _vclef) != "treble":
                            continue
                        for _n in _e.notes:
                            if _n.step is not None:
                                row_top = max(row_top, (_n.step - 30) * (lg / 2))
                if row_top + 20.0 < staff_h + BARNUM_DY - 2.6:
                    pen.text(x0 + 3, treble_top - BARNUM_DY, str(meas.number), cls="mnum")
                    barnum_x.setdefault(sys_idx, []).extend((x0, x0 + 20.0))
            last_of_score = (sys_idx == n_systems - 1) and (mi == n_m - 1)
            pen.line(x1, treble_top, x1, treble_bot, 1.4, st.barline_color)
            pen.line(x1, bass_top, x1, bass_bot, 1.4, st.barline_color)
            if last_of_score:
                pen.line(x1 + 5, treble_top, x1 + 5, treble_bot, 4.0, st.barline_color)
                pen.line(x1 + 5, bass_top, x1 + 5, bass_bot, 4.0, st.barline_color)

            left = x0 + 13
            avail = m_w - 32
            # 小节内的横向位置：两个声部共用同一套时间列（弹性时值间距）
            pos = _measure_positions(meas, avail)
            snap = sorted(pos)

            def _x_of(onset: float) -> float:
                key = round(float(onset), 6)
                if key in pos:
                    return left + pos[key]
                # 浮点误差兜底：找最近的列
                if not snap:
                    return left
                near = min(snap, key=lambda t: abs(t - float(onset)))
                return left + pos[near]

            for voice, events in meas.voices.items():
                clef = _voice_clef(voice, score.voice_order)
                acc_state: Dict[Tuple[str, int], str] = {}
                # 符杠只在同一片谱表内成组。跨谱表的音若与本行的音连成一条符杠，
                # 符杠会横穿两片谱表之间 78px 的空隙，看着像凭空多出来一根谱线。
                beams = _beam_groups_by_staff(events, clef)
                placed: List[Tuple[int, float, bool, float, float]] = []

                for i, ev in enumerate(events):
                    cx = _x_of(ev.onset)
                    # 跨谱表：本事件按 `staff=` 指定的谱表排版；其余照旧用本行谱表。
                    # 逐事件取 bot / bottom_step，加线、附点、装饰音就都跟着走 ——
                    # 只要有一处忘了换，跨过去的音就会按本行的加线高度画。
                    target = ev.staff or clef
                    cross = target != clef
                    bot = treble_bot if target == "treble" else bass_bot
                    bottom_step = BOTTOM_STEP[target]
                    if ev.rest:
                        pen.glyph(cx + 8, bot - 2 * lg + 8, _rest_glyph(ev.dur), size=27)
                        continue
                    if not ev.notes:
                        continue

                    steps = [n.step for n in ev.notes]
                    # 符干方向：跨谱表时指回本行（归属暗示），否则按"离中线最远的音"判
                    mid = bottom_step + 4
                    up = crossstaff.stem_up_for(steps, clef, target, mid)

                    # 符头列位：二度/同度错开一列，三度及以上同列
                    offsets = _chord_offsets(steps, up)
                    ys = [_y_of(n.step, bottom_step, bot, lg) for n in ev.notes]
                    y_top, y_bot = min(ys), max(ys)

                    # 调号已有的升降不重复标记；同小节内延续上一记号。
                    # 变音记号统一贴着最左那一列，不能压到错位后的符头上
                    acc_x = cx + min(offsets) - _acc_left()
                    for n in ev.notes:
                        key_alter = _key_altered(score.fifths, n.letter)
                        state = acc_state.get((n.letter, n.octave), key_alter)
                        ny = _y_of(n.step, bottom_step, bot, lg)
                        if n.acc != state:
                            if n.acc == "#":
                                _draw_sharp(pen, acc_x, ny)
                            elif n.acc == "b":
                                _draw_flat(pen, acc_x, ny)
                            else:
                                _draw_natural(pen, acc_x, ny)
                            acc_state[(n.letter, n.octave)] = n.acc

                    for n, dx in zip(ev.notes, offsets):
                        _draw_ledger(pen, cx + dx, n.step, bottom_step, bot, lg)
                        _draw_notehead(pen, cx + dx, _y_of(n.step, bottom_step, bot, lg),
                                       ev.dur, cross=cross)
                    ref_step = max(steps) if up else min(steps)
                    if _is_dotted(ev.dur):
                        dot_y = _y_of(ref_step, bottom_step, bot, lg)
                        if (ref_step - bottom_step) % 2 == 0:
                            dot_y -= lg / 2
                        pen.ellipse(cx + max(offsets) + 12, dot_y, 2.2, 2.2, rot=0)
                    placed.append((i, cx, up, y_top, y_bot, ev.dur))
                    # 装饰音依附本事件；踏板按整曲时间收集，稍后统一画在低音谱表下方
                    _draw_ornaments(pen, ev, cx, ys, bottom_step, bot, lg)
                    if ev.pedal:
                        pedal_marks.setdefault(sys_idx, []).append(
                            (m_idxs[mi] * score.beats + ev.onset, cx, ev.pedal))
                    if ev.dynamic:
                        pen.text(cx, bass_bot + 58, ev.dynamic, cls="dyn", anchor="middle")

                # 成组音符统一符干方向
                group_dir: Dict[int, bool] = {}
                for (i, cx, up, y_top, y_bot, dur) in placed:
                    gid = beams.get(i)
                    if gid is not None:
                        group_dir[gid] = group_dir.get(gid, False) or (not up)

                # 符杠斜率：由组内首尾符干端点决定，总落差限制在 ±1.5 线距内。
                # 以前是一条水平线，音高有起伏时符杠会离开符干末端。
                beam_anchor: Dict[int, Tuple[float, float, float]] = {}
                buckets: Dict[int, List[Tuple[float, float, float, float]]] = {}
                for (i, cx, up, y_top, y_bot, dur) in placed:
                    gid = beams.get(i)
                    if gid is None:
                        continue
                    up2 = not group_dir.get(gid, False)
                    base = (y_top - 40.0) if up2 else (y_bot + 40.0)
                    buckets.setdefault(gid, []).append((cx, base, y_top, y_bot))
                for gid, items in buckets.items():
                    items.sort()
                    if len(items) < 2:
                        continue
                    x_a, y_a = items[0][0], items[0][1]
                    x_b, y_b = items[-1][0], items[-1][1]
                    # 刻谱惯例：符杠可以斜，但落差不超过 1.5 线距，也不超过
                    # 两端水平距离的 1/4（大跳时否则会斜成一道楼梯）
                    cap = min(lg * 1.5, max(4.0, abs(x_b - x_a) * 0.25))
                    slope = spacing.beam_slope(x_a, y_a, x_b, y_b, max_dy=cap)
                    beam_anchor[gid] = (x_a, y_a, slope)

                for (i, cx, up, y_top, y_bot, dur) in placed:
                    gid = beams.get(i)
                    if gid is not None and gid in group_dir:
                        up = not group_dir[gid]
                    # 符干要贯穿整个和弦：从"离符干远"的那一端起笔，越过另一端再伸 40
                    start = y_bot if up else y_top
                    length = (y_bot - y_top) + 40.0
                    if gid is not None and gid in beam_anchor:
                        x_a, y_a, slope = beam_anchor[gid]
                        # 符杠是一条直线，符干必须落在线上——不能各自按 40px 拍脑袋
                        end = y_a + slope * (cx - x_a)
                        if abs(end - start) < 26.0:
                            end = start - 26.0 if up else start + 26.0
                        length = abs(end - start)
                    _draw_stem_flags(pen, cx, start, up, dur, lg,
                                     flags=0 if gid is not None else None,
                                     length=length)

                # 符杠：沿斜线连接首尾符干末端
                for gid, (x_a, y_a, slope) in beam_anchor.items():
                    xs = [it[0] for it in buckets[gid]]
                    pen.line(x_a, y_a, max(xs), y_a + slope * (max(xs) - x_a),
                             5.6, pen.ink)

                # 记下每个音的落点：圆滑线/连音线/发卡线要跨小节甚至跨系统
                for (i, cx, up, y_top, y_bot, dur) in placed:
                    sys_pos[(voice, (m_idxs[mi], i))] = Pos(
                        sys_idx, cx, y_top, y_bot, up, bot, target)

        sys_pos_all.update(sys_pos)
        sys_bounds[sys_idx] = (left_col, left_col + span, bass_bot)
        # 踏板线画在低音谱表下方；跨系统时上一行末尾只画横线，本行左端接着画
        marks = sorted(pedal_marks.get(sys_idx, ()), key=lambda z: (z[0], z[1]))
        pedal_carry = _draw_pedals(pen, [(x, a) for _t, x, a in marks],
                                   bass_bot, left_col, mx + sys_w, pedal_carry)

    # ---- 表情层：圆滑线 / 连音线 / 发卡线 ----
    _draw_expression(pen, score, sys_pos_all, sys_bounds, lg, barnum_x)

    fy = total_h - 46
    parts.append(f'<line x1="{mx}" y1="{fy - 16}" x2="{W - mx}" y2="{fy - 16}" stroke="{st.rule_divider_color}" stroke-width="1"/>')
    parts.append(f'<text x="{mx}" y="{fy}" class="foot">Score Universal IR · PIANO · {html_escape(score.time_sig)}</text>')
    tail = f'{n_measures} 小节 · {len(score.voice_order)} 声部'
    if page is not None and page_count > 1:
        tail = f'第 {page_index + 1} / {page_count} 页 · ' + tail
    parts.append(f'<text x="{W - mx}" y="{fy}" text-anchor="end" class="foot">{tail}</text>')

    parts.extend(pen.parts)
    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 踏板与装饰音
#
# 这两类记号都不占拍：踏板是整曲一条时间线（不分声部），装饰音依附单个音符。
# 所有新墨迹都打上 data-role，让几何审计按语义认，而不是按形状猜 —— 踏板线
# 形状上是长横线，装饰音波浪线形状上是 path，不加标记会分别被数成谱表线和弧线。
# ---------------------------------------------------------------------------

_PITCH_RE = re.compile(r"^([A-G])([#b]?)(\d)$")


def _step_of_pitch(pitch: str) -> int:
    m = _PITCH_RE.match(pitch)
    if not m:
        return 30
    return int(m.group(3)) * 7 + LETTER_STEP[m.group(1)]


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


def _mark_side(pa: "Pos", pb: "Pos", prefer_above: bool,
               staff_top: float = 0.0, staff_bot: float = 0.0) -> bool:
    """圆滑线该画在上方还是下方——**放在符干的另一侧**。

    以前判据是 `pa.up or 音高偏高`，等于把弧线放到符干那一侧，为了避开符干
    又整体推到谱表外，整行圆滑线全挤在同一高度；后来改成"优先留在谱表内"，
    结果高音区一律往下画，全扎进两行谱表之间的空隙里，和另一只手的符干缠在
    一起。真正的规矩只有一条：**弧线在符干的另一侧**。同一行里偶尔有上下的
    变化是正常的，那是旋律自己在动。
    """
    # 单行谱的规矩是「弧线在符干另一侧」，但**大谱表上不能照搬**：高音谱表的下方
    # 就是低音谱表，那里永远不空。实测后果是弧线从两行谱表之间的空隙穿过去，
    # 一头扎进左手的和弦（一次交付里三处 arc_runs_into_notehead 全是这个原因）。
    # 所以这里按"朝系统外侧"定：高音声部一律上方，低音声部一律下方。
    return prefer_above


def _mark_y(pa: "Pos", pb: "Pos", seg: Tuple[int, float, float, float, float],
            above: bool, staff_top: float, staff_bot: float, gap: float,
            prefer_above: bool = True, bulge: float = 0.0) -> Tuple[float, float]:
    """一段弧线的**两个端点**各自贴着它自己的音符。

    以前这里只返回一个 y（取两端音符的最小/最大值），于是"高音在句首、低音在
    句尾"的句子会被画成一条两端等高的弧：句尾那一端飘在音符上方二三十像素的
    空中，看着像断开的。音乐里的圆滑线本来就是从一个音**走到**另一个音，两端
    高度本来就不同。

    只有"内侧"（两行谱表之间那一侧）加一道限制：高音谱表的下方不许越过
    `staff_bot + 10`，低音谱表的上方不许越过 `staff_top - 10`；限制不能压到
    音符本身（低音区加线的音本来就在谱表外），所以取"限制点"与"音符外 4px"
    中较远的那个。钳位要算上 bulge——返回的是端点高度，弧线还要再拱起一个
    bulge，只钳端点会让整条弧沉到谱表外一个 bulge 的深度。
    """
    _sys_idx, _xa, _xb, t0, t1 = seg

    def end_y(p: "Pos") -> float:
        # 端点贴着音符，但不许越过"内侧"的谱表边界：
        #   画在上方 → 最低不许低于谱表下沿（否则弧线横到两行谱表之间的空隙里）
        #   画在下方 → 最高不许高于谱表上沿
        # 旋律落到谱表下面时（G4、A4 那一类），弧线就贴着下沿走，而不是跟着
        # 音符一起沉到空隙中央、拉出一条下垂的长蛇。
        if above:
            return min(p.y_top - gap, staff_bot - 4.0)
        return max(p.y_bot + gap, staff_top + 4.0)

    fallback = staff_top - gap - 6.0 if above else staff_bot + gap + 6.0
    ya = end_y(pa) if t0 <= 1e-9 else fallback
    yb = end_y(pb) if t1 >= 1.0 - 1e-9 else fallback
    return ya, yb


def _segments(pa: "Pos", pb: "Pos",
              bounds: Dict[int, Tuple[float, float, float]]
              ) -> List[Tuple[int, float, float, float, float]]:
    """把一个跨系统的跨度切成逐系统的段：(系统号, xa, xb, 起始进度, 结束进度)。

    圆滑线跨行时惯例是"前半句画到行尾、后半句从行首接着画"，发卡线同理。
    以前跨系统直接不画——音符少的段落看不出来，长了就变成"记号凭空消失"。

    进度按**所有段的总长**归一。早先只把首段与尾段算进总长，中间整行当 0，
    于是第三个系统上的进度能算出 1.11、2.56 这种值，发卡线的开口在跨行处
    会突然张开一倍再收回去。
    """
    if pa.sys == pb.sys:
        return [(pa.sys, pa.x, pb.x, 0.0, 1.0)]
    raw: List[Tuple[int, float, float]] = []
    right = bounds.get(pa.sys, (pa.x, pa.x, 0.0))[1]
    raw.append((pa.sys, pa.x, right))
    for mid in range(pa.sys + 1, pb.sys):
        b = bounds.get(mid)
        if b is not None:
            raw.append((mid, b[0], b[1]))
    left = bounds.get(pb.sys, (pb.x, pb.x, 0.0))[0]
    raw.append((pb.sys, left, pb.x))

    total = sum(max(0.0, xb - xa) for _s, xa, xb in raw)
    if total <= 1e-6:
        return [(raw[0][0], raw[0][1], raw[-1][2], 0.0, 1.0)]
    out: List[Tuple[int, float, float, float, float]] = []
    acc = 0.0
    for sys_idx, xa, xb in raw:
        w = max(0.0, xb - xa)
        out.append((sys_idx, xa, xb, acc / total, (acc + w) / total))
        acc += w
    return out


def _draw_expression(pen: _Pen, score: PScore,
                     positions: Dict[Tuple[str, Tuple[int, int]], "Pos"],
                     bounds: Dict[int, Tuple[float, float, float]], lg: float,
                     barnum_x: Optional[Dict[int, List[float]]] = None) -> None:
    """把结构化记号画成符号。规则是"有跨度才画"，没写记号的谱完全不受影响。"""
    for voice in score.voice_order:
        # 高音谱表默认把圆滑线放在上方、低音谱表放下方（朝系统外侧）
        prefer_above = _voice_clef(voice, score.voice_order) != "bass"
        flat: List[Tuple[Tuple[int, int], PEvent]] = []
        for mi, meas in enumerate(score.measures):
            for ei, ev in enumerate(meas.voices.get(voice, [])):
                flat.append(((mi, ei), ev))
        if not flat:
            continue
        events = []
        for key, ev in flat:
            events.append({"id": key, "tokens": ev.expr,
                           "midis": [n.midi for n in ev.notes if n.midi is not None]})
        for span in expression.collect_spans(events):
            ka = events[span.start]["id"]
            kb = events[span.end]["id"]
            pa, pb = positions.get((voice, ka)), positions.get((voice, kb))
            if pa is None or pb is None:
                continue
            # 同一行里的每个系统，谱表位置各不相同；跨系统时必须逐段取自己那行的
            # 谱表高度，否则后半句会按前一行的 y 画到页面外
            base = bounds.get(pa.sys, (0.0, 0.0, pa.staff_bot))
            off = pa.staff_bot - base[2]
            # 跨谱表的音：弧线跟着**它实际所在的谱表**朝外，而不是跟着声部的本行。
            # 左手写进高音谱表却仍把弧线画在下方，弧会落进两片谱表之间的空隙。
            above = _mark_side(pa, pb, pa.staff != "bass" if pa.staff else prefer_above)
            for seg in _segments(pa, pb, bounds):
                sys_idx, xa, xb, t0, t1 = seg
                if abs(xb - xa) < 6:
                    continue
                if span.kind == "hairpin":
                    _hairpin_seg(pen, sys_idx, xa, xb, t0, t1,
                                 span.label or "cresc", bounds, lg)
                    continue
                bot = bounds.get(sys_idx, base)[2] + off
                gap = 6.0 if span.kind == "tie" else 10.0
                if span.kind == "tie":
                    bulge = 4.0
                else:
                    # 弧高随跨度增长但有上限：三度连奏要小拱，两小节的长句
                    # 也不能拱到压住上一行的加线。跨度按 7.5% 取、封顶 34px，
                    # 再小就成了一条几乎水平的直线（1700px 宽的句子上尤其明显）。
                    # 弧高不只跟跨度有关：从低音走到高音的句子，两端差三四十像素，
                    # 只按跨度给拱高会画成一条斜直线（2 倍放大下看得非常明显）。
                    # 落差按 0.35 折算进拱高，长句仍然封顶。
                    dy = abs(pa.y_top - pb.y_top)
                    # 上限也要随落差放宽：八度的跳进两端差 40 多像素，用 38 的硬顶
                    # 会把它压成一条斜直线（"弧线看起来像连字符"）。
                    ceiling = ARC_BULGE_MAX + dy * 0.45
                    bulge = max(ARC_BULGE_MIN,
                                min(ceiling, (xb - xa) * 0.075 + dy * 0.5))
                ya, yb = _mark_y(pa, pb, seg, above, bot - lg * 4, bot, gap,
                                 prefer_above, bulge)
                if span.kind == "slur":
                    # 先绕开中间的高音，再压小节号。顺序不能反：穿过符头是硬缺陷
                    # （权重 10），贴着小节号最多是警告（权重 1）。
                    pts = [(p.x, p.y_top, p.y_bot) for (v, _k), p in positions.items()
                           if v == voice and p.sys == sys_idx]
                    grown = _slur_avoid(bulge, xa, xb, ya, yb, above, pts)
                    if grown > bulge:
                        bulge = grown
                        ya, yb = _mark_y(pa, pb, seg, above, bot - lg * 4, bot, gap,
                                         prefer_above, bulge)
                if span.kind != "tie":
                    # 端点算完才知道弧顶在哪，所以钳位放在这里、再回算一次端点。
                    # 只压 bulge 不回算，端点仍按旧弧高钳在谱表内侧，弧会整体下沉。
                    xs = (barnum_x or {}).get(sys_idx, ())
                    capped = _cap_bulge(bulge, ya, yb, above, bot - lg * 4,
                                        bool(xs), xs, xa, xb)
                    if capped != bulge:
                        bulge = capped
                        ya, yb = _mark_y(pa, pb, seg, above, bot - lg * 4, bot, gap,
                                         prefer_above, bulge)
                _arc_xy(pen, xa, xb, ya, yb, above, bulge,
                        width=2.2 if span.kind == "tie" else 2.0)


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


def _cap_bulge(bulge: float, ya: float, yb: float, above: bool,
               treble_top: float, clear_band: bool = True,
               xs: Sequence[float] = (), xa: float = 0.0, xb: float = 1.0) -> float:
    """弧线在**小节号所在的那几个横坐标上**不许钻进字带。

    小节号与谱表上方的圆滑线争的是同一条水平带：字基线在 `treble_top - BARNUM_DY`，
    长句的弧顶恰好也在那附近 —— 弧线会把小节号切成两半（`audit.barnum_arc_close`
    量这个，改之前实测 0.0px）。

    判据只跟**弧线在字所在的横坐标上的高度**有关，不跟弧顶有关：
    一条横跨整行的长弧，顶点可能在行中间，而小节号在行首 —— 按弧顶压会把整条弧
    压低十几像素，中途的高音符头就被穿过去了（《夜航》实测三处硬缺陷）。
    所以要按每个字的 x 反解 y(t)，只在真的挡路时才压。

    几何：控制点横坐标取两端中点时，x(t) = xa + (xb-xa)·t 是线性的，于是
        t = (bx - xa) / (xb - xa)
        y(t) = (1-t)²·ya + t²·yb + 2t(1-t)·(mid - 2·bulge)
    令 y(t) = limit 即得该字容许的最大 bulge。
    """
    if not above:
        return bulge
    floor = 1.0 if clear_band else 4.0
    # 先压全局上限：弧再高也不能高过上一行的低音（96px 是系统框内的高度预算，
    # 与有没有小节号无关）。少了这一道，避开小节号的弧会直接拱进上一行。
    bulge = _cap_apex(bulge, ya, yb, treble_top - 96.0, 4.0)
    if not clear_band:
        return bulge

    band_bottom = treble_top - BARNUM_DY + 2.6          # 13px 字身的下沿
    limit = band_bottom + ARC_CLEAR

    mid = (ya + yb) / 2.0
    span = xb - xa
    best = bulge
    for bx in (xs or ()):
        if span < 1e-6 or not (xa - 1.0 <= bx <= xb + 1.0):
            continue
        t = min(1.0, max(0.0, (bx - xa) / span))
        w = 2.0 * t * (1.0 - t)
        if w < 1e-6:                      # 端点处：弧本来就贴在那儿，压不出空间
            continue
        base = (1.0 - t) ** 2 * ya + t * t * yb
        if base >= limit:                 # 这个位置上弧线已经在字下方，不用让
            continue
        best = min(best, (mid - (limit - base) / w) / 2.0)

    return max(floor, best)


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


def _slur_avoid(bulge: float, xa: float, xb: float, ya: float, yb: float,
                above: bool, points: List[Tuple[float, float, float]],
                clear: float = 5.0, cap: float = 96.0) -> float:
    """把弧线抬到区间内最高的音符之上，别从符头里穿过去。

    为什么必须做这一步：拱高原先只按「跨度 + 两端落差」给。一句歌唱性的旋律里，
    两端是中音、中间冒出一个高音（这恰恰是长句最动人的地方），弧线就会正好从
    那个高音的符头里穿过 —— `audit.arc_runs_into_notehead` 数出来的就是它。

    几何：`_arc_xy` 画的是二次贝塞尔，实际曲线可写成
        y(t) = lerp(ya, yb, t) - 4·bulge·t(1-t)
    令 y(t) 越过音高边界，解出该点需要的 bulge，取最大值。

    两端 6% 不参与：那里的音符本来就贴着弧线端点，把它们算进来会把拱高推到
    荒谬的高度（t→0 时分母趋零）。
    """
    t_lo, t_hi = 0.06, 0.94
    span = xb - xa
    if span <= 1e-6:
        return bulge
    need = bulge
    for x, y_top, y_bot in points:
        t = (x - xa) / span
        if t < t_lo or t > t_hi:
            continue
        h = 4.0 * t * (1.0 - t)
        lerp = ya + (yb - ya) * t
        req = ((lerp - (y_top - clear)) if above else ((y_bot + clear) - lerp)) / h
        if req > need:
            need = req
    return min(need, cap)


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


# 一个系统上下的留白：上方要放小节号（圆滑线的顶点也会拱到谱表上方 60px 左右），
# 下方要放发卡线（+24）与力度记号（+58）。两处都按"最挤的那一行"给足，
# 否则小节号会被弧线穿过去、力度记号会压到下一行的小节号。
SYS_TOP_PAD = 64
SYS_BOT_PAD = 62
STAFF_GAP = 78

# 弧线与小节号争的是同一条水平带，所以这几个数字必须一起看：
#   BARNUM_DY    小节号基线在谱表上方多少
#   ARC_BULGE_MAX  圆滑线拱高上限（跨度够长时取这个值）
#   ARC_CLEAR    弧顶与小节号字身之间必须留的空隙
# 只调其中一个就会重新撞上：把 BARNUM_DY 调大要同时加大 SYS_TOP_PAD，否则字出系统框；
# 只把 ARC_BULGE_MAX 压小，高音区的句子仍会因为弧的起点本身就高而顶进字身。
BARNUM_DY = 56
ARC_BULGE_MIN = 9
ARC_BULGE_MAX = 38
# 弧顶到小节号下沿要留多少。审计把「< 3px」判为警告（300dpi 下那已经连在一起），
# 所以钳位必须留出比阈值更宽的量：原来给 2，实测弧线一放宽就贴到 1.6px。
ARC_CLEAR = 5


def system_height(lg: float = 12.0) -> float:
    """一个系统（两行谱表 + 连谱号 + 上下留白）的像素高度。"""
    return SYS_TOP_PAD + lg * 4 + STAFF_GAP + lg * 4 + SYS_BOT_PAD


def render_grand_pages(bundle: Any, style: UnifiedScoreStyle,
                       page: Any = None) -> List[str]:
    """出版级分页：按页面预算把系统分到各页，每页一张独立的 SVG。

    单张无限长图在阅读器里会缩成看不清的细条，也无法打印。这里不画新东西，
    只是把同一批系统按 A4 的可用高度切开，并给每页配上页眉页脚与页码。
    """
    from . import paginate

    spec = page or paginate.A4
    systems = _system_plan(build_pscore(bundle), style)
    per_page = spec.systems_per_page(int(system_height()))
    chunks = paginate.plan_pages(len(systems), per_page)
    if not chunks:
        chunks = [(0, 1)]
    pages: List[str] = []
    for pi, (a, b) in enumerate(chunks):
        pages.append(render_grand_svg(
            bundle, style, systems=systems[a:b], page=spec,
            page_index=pi, page_count=len(chunks)))
    return pages


def render_grand_png_pages(bundle: Any, style: UnifiedScoreStyle,
                           out_dir: str | Path, page: Any = None,
                           stem: str = "score", dpi_width: int | None = None,
                           pdf: bool = True) -> dict:
    """输出 PNG 序列 + 多页矢量 PDF。返回 {pages, png[], pdf, verify}。"""
    from . import paginate, pdfmerge
    from .renderer import rasterize_svg

    spec = page or paginate.A4
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    svgs = render_grand_pages(bundle, style, spec)
    width = dpi_width or int(spec.width)
    pngs: List[str] = []
    svg_files: List[str] = []
    for i, svg in enumerate(svgs, start=1):
        svg_path = out / f"{stem}_p{i}.svg"
        svg_path.write_text(svg, encoding="utf-8")
        svg_files.append(str(svg_path))
        png_path = out / f"{stem}_p{i}.png"
        if rasterize_svg(svg_path, png_path, width=width):
            pngs.append(str(png_path))
        else:
            pngs.append(str(svg_path))   # 光栅化不可用时保留矢量件，不假装成功

    pdf_path, check = "", {}
    if pdf:
        # 页面尺寸 px → pt（PDF 用 1/72 英寸）
        box = (0.0, 0.0, spec.width / spec.dpi * 72.0, spec.height / spec.dpi * 72.0)
        res = pdfmerge.merge_svgs(svg_files, out / f"{stem}.pdf",
                                  work_dir=out, media_box=box)
        if res.get("ok"):
            pdf_path, check = res["pdf"], res
    return {"pages": len(svgs), "png": pngs, "pdf": pdf_path,
            "page": spec.name, "size": [spec.width, spec.height],
            "verify": check}


def _y_of(step: int, bottom_step: int, bottom_y: float, lg: float) -> float:
    return bottom_y - (step - bottom_step) * (lg / 2)


def _voice_clef(voice: str, order: List[str]) -> str:
    """声部默认谱表。**定义只有一份**（crossstaff.voice_clef），这里只是转调。

    渲染与语义审计必须认同一个映射：如果渲染认为 `lh` 写低音谱表、审计认为它
    本来就该在高音谱表，那么每个跨谱表音都会被判成「没跨」，或者反过来。
    """
    return crossstaff.voice_clef(voice, order)


def _key_altered(fifths: int, letter: str) -> str:
    if fifths > 0 and letter in SHARP_ORDER[:min(7, fifths)]:
        return "#"
    if fifths < 0 and letter in FLAT_ORDER[:min(7, abs(fifths))]:
        return "b"
    return ""
