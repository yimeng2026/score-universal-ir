"""大谱表（钢琴）渲染后端。

为什么单独一个模块：五线谱家族里，"单行谱"和"钢琴大谱表 + 双声部 + 和弦"
的排版规则差别太大（时间比例对齐、跨行小节线、连谱号、上下谱表分工），
塞进通用卡片式渲染器会把两边都写坏。这里只负责 rendererKind == "grand"。

规则即数据：谱号、调号、拍号、速度全部来自 bundle 的 header 与规则 render 段，
不针对任何一首曲子写死。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import escape as html_escape
from typing import Any, Dict, List, Optional, Tuple

from .visual_spec import UnifiedScoreStyle

LETTER_STEP = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}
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
        rest = bool(a.get("rest")) or str(a.get("noteName", "")).lower() in ("r", "rest") \
            or (node.get("surface") or "").strip() in ("r", "0")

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
        ev = PEvent(onset=on, dur=dur, notes=notes, rest=rest,
                    dynamic=str(a.get("dynamic") or a.get("dyn") or ""),
                    text=str(a.get("text") or ""))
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

    def line(self, x1, y1, x2, y2, w=1.0, color=None):
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{color or self.st.staff_line_color}" stroke-width="{w}" stroke-linecap="butt"/>')

    def text(self, x, y, s, cls="meta", anchor="start", size=None, color=None):
        extra = f' style="font-size:{size}px"' if size else ""
        fill = f' fill="{color}"' if color else ""
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" text-anchor="{anchor}"{extra}{fill}>'
            f'{html_escape(s)}</text>')

    def glyph(self, x, y, s, size=22, anchor="middle"):
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" class="mus" font-size="{size}" '
            f'text-anchor="{anchor}">{html_escape(s)}</text>')

    def ellipse(self, cx, cy, rx, ry, filled=True, stroke=1.6, rot=-18.0):
        fill = self.ink if filled else "none"
        self.parts.append(
            f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx}" ry="{ry}" fill="{fill}" '
            f'stroke="{self.ink}" stroke-width="{stroke}" transform="rotate({rot} {cx:.1f} {cy:.1f})"/>')

    def path(self, d, w=1.6, color=None, fill="none"):
        self.parts.append(
            f'<path d="{d}" fill="{fill}" stroke="{color or self.ink}" stroke-width="{w}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')

    def rect(self, x, y, w, h, rx=0, fill=None, stroke=None, sw=1.0):
        f = f' fill="{fill}"' if fill else ' fill="none"'
        s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ''
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}"{f}{s}/>')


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


def _draw_notehead(pen: _Pen, x: float, y: float, dur: float):
    # 空心符头（二分/全音符）略小于实心——这本身就是刻谱惯例（全音符比二分小一号），
    # 顺带让三度叠置的两圈描边之间留出头发丝缝：擦边相交会连成一串“糖葫芦”。
    hollow = dur >= 2.0
    pen.ellipse(x, y,
                6.6 if hollow else 6.8,
                4.55 if hollow else 4.62,
                filled=not hollow, stroke=1.3)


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


def _draw_sharp(pen: _Pen, x: float, y: float, size=18):
    pen.glyph(x, y + 5, "\u266f", size=size)


def _draw_flat(pen: _Pen, x: float, y: float, size=18):
    pen.glyph(x, y + 5, "\u266d", size=size)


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
        if kind == "sharp":
            _draw_sharp(pen, x + i * 12, y)
        else:
            _draw_flat(pen, x + i * 12, y)
    return x + count * 12 + 6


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


def _draw_brace(pen: _Pen, x: float, top: float, bottom: float):
    mid = (top + bottom) / 2
    d = (f"M {x:.1f} {top:.1f} C {x - 9:.1f} {top + 10:.1f}, {x - 9:.1f} {mid - 12:.1f}, {x + 3:.1f} {mid:.1f} "
         f"C {x - 9:.1f} {mid + 12:.1f}, {x - 9:.1f} {bottom - 10:.1f}, {x:.1f} {bottom:.1f}")
    pen.path(d, 1.4, pen.ink)


def render_grand_svg(bundle: Any, style: UnifiedScoreStyle) -> str:
    score = build_pscore(bundle)
    st = style
    W = st.canvas_width
    mx = st.margin_x
    usable = W - 2 * mx

    lg = 12.0
    staff_h = 4 * lg
    staff_gap = 78.0
    sys_top_pad = 46.0  # 小节号写在谱表上方，需给小字留出行距
    sys_h = sys_top_pad + staff_h + staff_gap + staff_h + 52
    per_system = max(2, min(6, int(round(12.0 / max(1.0, score.beats)))))
    n_measures = len(score.measures)
    n_systems = max(1, (n_measures + per_system - 1) // per_system)

    total_h = int(st.margin_top + st.header_height + n_systems * sys_h + (n_systems - 1) * 40 + 110)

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
        f'    .tempo {{ font-size: 15px; font-style: italic; fill: {st.ink_primary}; '
        f'font-family: "Segoe UI Symbol", "Microsoft YaHei", sans-serif; }}',
        f'    .foot {{ font-size: {st.footer_size}px; fill: {st.ink_secondary}; }}',
        f'    .composer {{ font-size: 15px; fill: {st.ink_secondary}; text-anchor: end; }}',
        '  </style>',
    ]

    # ---- header ----
    y0 = st.margin_top
    badge_w = max(150, len("PIANO · 大谱表") * 14 + 30)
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
    div_y = y0 + st.header_height - 12
    parts.append(f'<line x1="{mx}" y1="{div_y}" x2="{W - mx}" y2="{div_y}" stroke="{st.rule_divider_color}" stroke-width="2"/>')

    body_y = y0 + st.header_height
    time_num, time_den = 4, 4
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", score.time_sig or "4/4")
    if m:
        time_num, time_den = int(m.group(1)), int(m.group(2))

    for sys_idx in range(n_systems):
        chunk = score.measures[sys_idx * per_system:(sys_idx + 1) * per_system]
        sy = body_y + sys_idx * (sys_h + 40)
        treble_top = sy + sys_top_pad
        treble_bot = treble_top + staff_h
        bass_top = treble_bot + staff_gap
        bass_bot = bass_top + staff_h

        n_m = len(chunk)
        # 末行小节数不足时拉伸铺满，避免右侧大片空白
        m_w = usable / n_m if n_m < per_system else usable / per_system
        sys_w = m_w * n_m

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
                pen.text(mx + 2, treble_top - 22, score.tempo, cls="tempo")

        # 左侧谱号+调号列在所有小节之前统一预留，保证每小节可用宽度一致
        left_col = max(kx1, kx2) + (42 if sys_idx == 0 else 14)
        span = (mx + sys_w) - left_col
        m_w = span / n_m if n_m < per_system else span / per_system

        for mi, meas in enumerate(chunk):
            x0 = left_col + mi * m_w
            x1 = x0 + m_w
            if meas.number > 1:
                pen.text(x0 + 3, treble_top - 28, str(meas.number), cls="mnum")
            last_of_score = (sys_idx == n_systems - 1) and (mi == n_m - 1)
            pen.line(x1, treble_top, x1, treble_bot, 1.4, st.barline_color)
            pen.line(x1, bass_top, x1, bass_bot, 1.4, st.barline_color)
            if last_of_score:
                pen.line(x1 + 5, treble_top, x1 + 5, treble_bot, 4.0, st.barline_color)
                pen.line(x1 + 5, bass_top, x1 + 5, bass_bot, 4.0, st.barline_color)

            left = x0 + 13
            avail = m_w - 32
            for voice, events in meas.voices.items():
                clef = _voice_clef(voice, score.voice_order)
                bot = treble_bot if clef == "treble" else bass_bot
                bottom_step = 30 if clef == "treble" else 18
                acc_state: Dict[Tuple[str, int], str] = {}
                beams = _beam_groups(events)
                placed: List[Tuple[int, float, bool, float, float]] = []
                max_on = max((e.onset for e in events), default=0.0)
                x_scale = (avail * 0.9 / max_on) if max_on > 0 else 0.0

                for i, ev in enumerate(events):
                    cx = left + (ev.onset * x_scale if max_on > 0 else 0.0)
                    if ev.rest:
                        pen.glyph(cx + 8, bot - 2 * lg + 8, _rest_glyph(ev.dur), size=27)
                        continue
                    if not ev.notes:
                        continue

                    steps = [n.step for n in ev.notes]
                    # 符干方向由"离中线最远的那个音"决定（和弦也用这条规则）
                    mid = bottom_step + 4
                    up = (max(steps) - mid) <= (mid - min(steps))

                    # 符头列位：二度/同度错开一列，三度及以上同列
                    offsets = _chord_offsets(steps, up)
                    ys = [_y_of(n.step, bottom_step, bot, lg) for n in ev.notes]
                    y_top, y_bot = min(ys), max(ys)

                    # 调号已有的升降不重复标记；同小节内延续上一记号。
                    # 变音记号统一贴着最左那一列，不能压到错位后的符头上
                    acc_x = cx + min(offsets) - 14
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
                                pen.glyph(acc_x, ny + 5, "\u266e", size=15)
                            acc_state[(n.letter, n.octave)] = n.acc

                    for n, dx in zip(ev.notes, offsets):
                        _draw_ledger(pen, cx + dx, n.step, bottom_step, bot, lg)
                        _draw_notehead(pen, cx + dx, _y_of(n.step, bottom_step, bot, lg), ev.dur)
                    ref_step = max(steps) if up else min(steps)
                    if _is_dotted(ev.dur):
                        dot_y = _y_of(ref_step, bottom_step, bot, lg)
                        if (ref_step - bottom_step) % 2 == 0:
                            dot_y -= lg / 2
                        pen.ellipse(cx + max(offsets) + 12, dot_y, 2.2, 2.2, rot=0)
                    placed.append((i, cx, up, y_top, y_bot, ev.dur))
                    if ev.dynamic:
                        pen.text(cx, bass_bot + 46, ev.dynamic, cls="dyn", anchor="middle")

                # 成组音符统一符干方向
                group_dir: Dict[int, bool] = {}
                for (i, cx, up, y_top, y_bot, dur) in placed:
                    gid = beams.get(i)
                    if gid is not None:
                        group_dir[gid] = group_dir.get(gid, False) or (not up)
                for (i, cx, up, y_top, y_bot, dur) in placed:
                    gid = beams.get(i)
                    if gid is not None and gid in group_dir:
                        up = not group_dir[gid]
                    # 符干要贯穿整个和弦：从"离符干远"的那一端起笔，越过另一端再伸 40
                    start = y_bot if up else y_top
                    _draw_stem_flags(pen, cx, start, up, dur, lg,
                                     flags=0 if gid is not None else None,
                                     length=(y_bot - y_top) + 40.0)

                # 符杠：连接同组符干末端
                beam_pts: Dict[int, List[Tuple[float, float]]] = {}
                for (i, cx, up, y_top, y_bot, dur) in placed:
                    gid = beams.get(i)
                    if gid is None:
                        continue
                    up2 = not group_dir.get(gid, False)
                    ex = cx + 6.8 if up2 else cx - 6.8
                    ey = (y_top - 40.0) if up2 else (y_bot + 40.0)
                    beam_pts.setdefault(gid, []).append((ex, ey))
                for gid, pts in beam_pts.items():
                    if len(pts) < 2:
                        continue
                    pts.sort()
                    pen.line(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1], 5.6, pen.ink)

    fy = total_h - 46
    parts.append(f'<line x1="{mx}" y1="{fy - 16}" x2="{W - mx}" y2="{fy - 16}" stroke="{st.rule_divider_color}" stroke-width="1"/>')
    parts.append(f'<text x="{mx}" y="{fy}" class="foot">Score Universal IR · PIANO · {html_escape(score.time_sig)}</text>')
    parts.append(f'<text x="{W - mx}" y="{fy}" text-anchor="end" class="foot">'
                 f'{n_measures} 小节 · {len(score.voice_order)} 声部</text>')

    parts.extend(pen.parts)
    parts.append("</svg>")
    return "\n".join(parts)


def _y_of(step: int, bottom_step: int, bottom_y: float, lg: float) -> float:
    return bottom_y - (step - bottom_step) * (lg / 2)


def _voice_clef(voice: str, order: List[str]) -> str:
    v = str(voice or "").lower()
    if v in ("rh", "right", "treble", "s", "soprano", "1", "r"):
        return "treble"
    if v in ("lh", "left", "bass", "a", "b", "2", "l"):
        return "bass"
    try:
        return "treble" if order.index(voice) == 0 else "bass"
    except ValueError:
        return "treble"


def _key_altered(fifths: int, letter: str) -> str:
    if fifths > 0 and letter in SHARP_ORDER[:min(7, fifths)]:
        return "#"
    if fifths < 0 and letter in FLAT_ORDER[:min(7, abs(fifths))]:
        return "b"
    return ""
