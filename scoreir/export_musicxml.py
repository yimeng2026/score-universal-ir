"""谱面文本 → MusicXML 4.0（总谱与分谱）。

为什么需要它
------------
`render_orchestra.py` 产的是 SVG/PNG：能看，不能改。40+ 分谱要真正发到乐手
手里、乐手要在打谱软件里排练，唯一的通用交换格式是 MusicXML。所以导出器是
交付链的最后一环，不是可选件。

两条硬约束
----------
1. **移调只有一份事实源**。分谱上的写谱音必须走 `render_orchestra._display_notes`
   —— 与 SVG 渲染、与 `audit_orch` 的移调往返判据是**同一条代码路径**。
   导出器自己再实现一遍 `midi - semitones`，总谱就会和分谱对不上，而这种错
   在谱面上完全看不出来（每个音都合法）。

2. **不静默降级**。表示不了的东西（连音时值、怪异拍号、认不出的谱号）一律
   记进 `errors` 返回，绝不悄悄写成最接近的合法值。悄悄降级的谱面在打谱
   软件里能打开、能播放，只是错的 —— 那比报错坏得多。

谱面文本一律实音
----------------
输入的谱面文本**永远是实音**（这是全项目的约定）。`transposed=True` 时导出
分谱：音高走 `_display_notes`，调号走 `instruments.written_fifths`，并在
`<attributes>` 里写 `<transpose>`。`transposed=False` 时导出总谱：实音，不写
`<transpose>`。

`<transpose>` 的方向
--------------------
MusicXML 规定 `<transpose>` 是「写谱音 + 它 = 实音」。乐器表的
`semitones` / `steps` 正是这个方向（`to_sounding` 是 `midi + semitones`），
所以原样写出，不取负。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from xml.sax.saxutils import escape, quoteattr

from . import instruments as I
from . import audit_orch
from .audit_orch import OEvent, OPartScore, OScoreDoc

# MusicXML 的 divisions 是「每个四分音符的 tick 数」。
# 谱面时值单位是**拍**（四分音符 = 1），所以 duration = dur * divisions。
# divisions **按谱自适应**（见 `_divisions_of`）：固定 480 会让 1/64 拍（7.5 tick）
# 直接除不尽，而「除不尽就取整」是最坏的一类静默降级 —— 谱能打开，时值全错。
_DIVISIONS_MIN = 1
_DIVISIONS_MAX = 100_000        # 超过就报错，不截断

_TYPES: list[tuple[Fraction, str]] = [
    (Fraction(8), "breve"),
    (Fraction(4), "whole"),
    (Fraction(2), "half"),
    (Fraction(1), "quarter"),
    (Fraction(1, 2), "eighth"),
    (Fraction(1, 4), "16th"),
    (Fraction(1, 8), "32nd"),
    (Fraction(1, 16), "64th"),
    (Fraction(1, 32), "128th"),
    (Fraction(1, 64), "256th"),
]

_CLEF_SIGN = {
    "treble": ("G", "2", 0),
    "bass": ("F", "4", 0),
    "alto": ("C", "3", 0),
    "tenor": ("C", "4", 0),
    "treble-8vb": ("G", "2", -1),
    "treble-8va": ("G", "2", 1),
    "bass-8vb": ("F", "4", -1),
    "bass-8va": ("F", "4", 1),
    "percussion": ("percussion", None, 0),
}

_ACC_ALTER = {"": 0, "#": 1, "b": -1, "##": 2, "bb": -2, "x": 2, "n": 0,
              "s": 0.5, "f": -0.5}
_ACCIDENTAL_NAME = {"s": "quarter-sharp", "f": "quarter-flat"}

_PITCH_RE = re.compile(r"^([A-G])(##|bb|x|#|b|n|s|f)?(-?\d)$")


@dataclass
class ExportResult:
    xml: str = ""
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _divisions_of(doc: OScoreDoc) -> tuple[int, list[str]]:
    """这份谱该用的 divisions：所有时值分母的最小公倍数。

    取 lcm 而不是「够大就行」：divisions 偏大只是浪费字节，偏小则会让某些
    时值除不尽 —— 而除不尽的处理方式是报错，不是取整。
    """
    import math
    errors: list[str] = []
    lcm = 1
    for p in doc.parts:
        for e in p.events:
            if e.dur:
                lcm = math.lcm(lcm, e.dur.denominator)
    if lcm > _DIVISIONS_MAX:
        errors.append(f"时值分母的最小公倍数是 {lcm}，超过上限 {_DIVISIONS_MAX}；"
                      f"这份谱里有极不常规的时值，需要人工确认而不是自动取整")
        return _DIVISIONS_MAX, errors
    return max(_DIVISIONS_MIN, lcm), errors


def _duration_xml(dur: Fraction, divisions: int, out: list[str],
                  errors: list[str], where: str) -> None:
    """写出 `<duration>` / `<type>` / `<dot/>` / `<time-modification>`。

    表示不了的时值**不猜**：记进 errors。宁可整份谱导出失败，也不能给出一份
    「能打开但时值是错的」谱。
    """
    ticks = dur * divisions
    if ticks.denominator != 1:
        errors.append(f"{where}: 时值 {dur} 拍在 divisions={divisions} 下不是整数 tick")
        out.append(f"<duration>{round(float(ticks))}</duration>")
        return
    out.append(f"<duration>{int(ticks)}</duration>")

    # 1. 标准时值 + 附点
    for base, name in _TYPES:
        for dots, mult in ((0, Fraction(1)), (1, Fraction(3, 2)), (2, Fraction(7, 4))):
            if dur == base * mult:
                out.append(f"<type>{name}</type>")
                for _ in range(dots):
                    out.append("<dot/>")
                return

    # 2. 连音：dur = base * normal/actual。
    # `<time-modification>` 的语义是「actual 个音符占据 normal 个同类音符的时值」，
    # 所以单个音符的时值 = base * normal / actual，即 normal/actual = dur/base。
    # 候选里取 |ratio - 1| 最小的 —— 连音比越接近 1 越像真实记谱；
    # 1/48 拍写成「128th 的三连音」（2/3）比写成「256th 的 60 连音」可信得多。
    best: tuple[float, Fraction, str] | None = None
    for base, name in _TYPES:
        ratio = dur / base
        if ratio.denominator == 1 and ratio.numerator == 1:
            continue
        if ratio <= 0 or ratio >= 8:
            continue
        score = abs(float(ratio) - 1.0)
        if best is None or score < best[0]:
            best = (score, ratio, name)
    if best is not None:
        _, ratio, name = best
        out.append(f"<type>{name}</type>")
        out.append("<time-modification>")
        out.append(f"<actual-notes>{ratio.denominator}</actual-notes>")
        out.append(f"<normal-notes>{ratio.numerator}</normal-notes>")
        out.append("</time-modification>")
        return
    errors.append(f"{where}: 时值 {dur} 拍没有对应的音符类型")


def _pitch_xml(name: str, out: list[str], errors: list[str], where: str) -> bool:
    m = _PITCH_RE.match(name)
    if not m:
        errors.append(f"{where}: 认不出音名 {name!r}")
        return False
    letter, acc, octave = m.group(1), m.group(2) or "", m.group(3)
    alter = _ACC_ALTER.get(acc)
    if alter is None:
        errors.append(f"{where}: 认不出升降号 {acc!r}（{name!r}）")
        return False
    out.append("<pitch>")
    out.append(f"<step>{letter}</step>")
    if alter:
        out.append(f"<alter>{alter}</alter>")
    out.append(f"<octave>{octave}</octave>")
    out.append("</pitch>")
    if acc in _ACCIDENTAL_NAME:
        # 微分音显示记号（MS4 渲染四分之一升降箭头）
        out.append("<accidental>" + _ACCIDENTAL_NAME[acc] + "</accidental>")
    return True


def _hairpin_xml(ev: OEvent, out: list[str]) -> None:
    """渐强/渐弱线。谱面事件键 `hairpin=cresc|dim`（长度取事件时值）。

    MS4 播放**认 hairpin**（逐音 dynamics 不认，见实证）——段落间的
    力度桥必须用渐强渐弱线写，这是"气口工程"的播放层落地。
    """
    hp = (ev.keys.get("hairpin") or "").strip().lower()
    if hp not in ("cresc", "crescendo", "dim", "diminuendo", "poco",
                  "rit", "accel", "stop"):
        return
    if hp == "stop":
        out.append("<direction>")
        out.append("<direction-type><wedge type=\"stop\" number=\"1\"/></direction-type>")
        out.append("</direction>")
        return
    if hp in ("rit", "accel"):
        out.append("<direction>")
        out.append("<sound tempo=\"{}\"/>".format(
            "84" if hp == "accel" else "54"))
        out.append("</direction>")
        return
    kind = "crescendo" if hp.startswith("cre") else "diminuendo"
    try:
        length = float(ev.dur) if ev.dur else 1.0
    except (TypeError, ValueError):
        length = 1.0
    out.append("<direction placement=\"below\">")
    out.append(f"<direction-type><wedge type=\"{kind}\" number=\"1\"/></direction-type>")
    out.append("</direction>")


def _lyric_xml(ev: OEvent, out: list[str]) -> None:
    """合唱歌词。谱面用 `lyric=词` + 可选 `syll=单|起|连|止`。

    合唱终曲是硬要求（`forms` 档位里 `chorus_forces` 判据要读到歌词），
    所以导出必须带上，否则分谱发下去没法唱。
    """
    text = (ev.keys.get("lyric") or "").strip()
    if not text:
        return
    syll = (ev.keys.get("syll") or "").strip()
    out.append("<lyric>")
    if syll in ("single", "begin", "middle", "end"):
        out.append(f"<syllabic>{syll}</syllabic>")
    else:
        out.append("<syllabic>single</syllabic>")
    out.append(f"<text>{escape(text)}</text>")
    out.append("</lyric>")


def _ornament_xml(ev: OEvent, out: list[str]) -> None:
    """装饰音记号。谱面 `orn=tr` 这类值直接映射到 MusicXML 的 `<ornaments>`。"""
    orn = (ev.keys.get("orn") or "").strip()
    if not orn:
        return
    tag = {
        "tr": "trill-mark", "trill": "trill-mark",
        "mord": "mordent", "mordent": "mordent",
        "inv-mord": "inverted-mordent", "inverted-mordent": "inverted-mordent",
        "turn": "turn", "trem": "tremolo",
    }.get(orn)
    if tag is None:
        return
    out.append("<notations><ornaments>")
    out.append(f"<{tag}/>")
    out.append("</ornaments></notations>")


def _artic_xml(ev: OEvent, out: list[str]) -> None:
    """演奏法记号。谱面 `artic=staccato|accent|tenuto|marcato` → <articulations>。"""
    art = (ev.keys.get("artic") or "").strip().lower()
    tag = {
        "staccato": "staccato", "stacc.": "staccato", "stacc": "staccato",
        "staccatissimo": "staccatissimo",
        "accent": "accent", ">": "accent",
        "tenuto": "tenuto", "ten": "tenuto",
        "marcato": "strong-accent", "strong-accent": "strong-accent", "^": "strong-accent",
    }.get(art)
    if tag is None:
        return
    out.append(f"<notations><articulations><{tag}/></articulations></notations>")


def _dynamics_xml(ev: OEvent, out: list[str]) -> None:
    """力度记号。谱面 `dyn=f` 这类值直接映射到 MusicXML 的 <dynamics>。

    只认标准力度记号，拼错/未知的一律忽略（不静默塞进谱面误导演奏者）。
    渲染器读的是同一套 dyn 值，两者一致。
    """
    dyn = (ev.keys.get("dyn") or "").strip()
    tag = {
        "ppp": "ppp", "pp": "pp", "p": "p", "mp": "mp", "mf": "mf",
        "f": "f", "ff": "ff", "fff": "fff",
        "sfz": "sfz", "sf": "sf", "rfz": "rfz", "sffz": "sffz",
        "fp": "fp",
    }.get(dyn)
    if tag is None:
        return
    out.append("<direction placement=\"below\"><direction-type>")
    out.append(f"<dynamics><{tag}/></dynamics>")
    out.append("</direction-type></direction>")


def _time_xml(time_sig: str, out: list[str], errors: list[str], where: str) -> None:
    m = re.match(r"^(\d+)/(\d+)$", (time_sig or "").strip())
    if not m:
        errors.append(f"{where}: 认不出拍号 {time_sig!r}")
        return
    out.append("<time>")
    out.append(f"<beats>{m.group(1)}</beats>")
    out.append(f"<beat-type>{m.group(2)}</beat-type>")
    out.append("</time>")


def _clef_xml(clef: str, out: list[str], errors: list[str], where: str) -> None:
    spec = _CLEF_SIGN.get(clef)
    if spec is None:
        errors.append(f"{where}: 认不出谱号 {clef!r}")
        return
    sign, line, octave_change = spec
    out.append("<clef>")
    out.append(f"<sign>{sign}</sign>")
    if line:
        out.append(f"<line>{line}</line>")
    if octave_change:
        out.append(f"<clef-octave-change>{octave_change}</clef-octave-change>")
    out.append("</clef>")


def _attributes_xml(part: OPartScore, doc: OScoreDoc, *, transposed: bool,
                    divisions: int, out: list[str], errors: list[str],
                    key_txt: str | None = None, time_txt: str | None = None) -> None:
    where = f"part {part.id}"
    out.append("<attributes>")
    out.append(f"<divisions>{divisions}</divisions>")

    # —— 调号：总谱用音乐会调号；分谱用写谱调号（同一个移调事实源）——
    # 首乐章若给了 key_txt（来自 # movements:）就用它，否则退回全局 headers["key"]。
    key_txt = (key_txt or doc.headers.get("key") or "").strip()
    fifths, tonic, minor = 0, "C", False
    if key_txt:
        try:
            from . import engrave
            fifths, tonic, minor = engrave.parse_key_full(key_txt)
        except Exception as exc:                      # noqa: BLE001
            errors.append(f"{where}: 认不出调号 {key_txt!r}（{exc}）")
    semi, steps = audit_orch._transpose_of(part)
    if transposed and (semi or steps):
        try:
            fifths = I.written_fifths(fifths, minor, semitones=semi, steps=steps)
        except Exception as exc:                      # noqa: BLE001
            errors.append(f"{where}: 写谱调号算不出来（{exc}）")
    out.append("<key>")
    out.append(f"<fifths>{fifths}</fifths>")
    out.append(f"<mode>{'minor' if minor else 'major'}</mode>")
    out.append("</key>")

    _time_xml(time_txt or doc.headers.get("time", ""), out, errors, where)

    inst = part.inst
    staves = inst.staves if inst else 1
    if staves > 1:
        out.append(f"<staves>{staves}</staves>")
    _clef_xml(part.clef, out, errors, where)
    if staves > 1:
        # 第二行谱表：钢琴/竖琴这类双行谱表，第二行固定低音谱号。
        # 这是**写死的事实**（乐器表 staves=2 的乐器第二行都是低音谱号），
        # 不是推断；乐器表里没有 per-staff 谱号字段，所以这里只能按家族定。
        _clef_xml("bass", out, errors, where)
        # 第二个 clef 要带 number="2"
        for i in range(len(out) - 1, -1, -1):
            if out[i] == "<clef>":
                out[i] = '<clef number="2">'
                break

    if transposed and (semi or steps):
        out.append("<transpose>")
        out.append(f"<diatonic>{steps}</diatonic>")
        out.append(f"<chromatic>{semi}</chromatic>")
        out.append("</transpose>")

    out.append("</attributes>")


def _note_xml(ev: OEvent, part: OPartScore, *, transposed: bool, divisions: int,
              out: list[str], errors: list[str]) -> None:
    where = f"part {part.id} 小节 {ev.measure + 1} 事件 {ev.index}"
    staff = ev.staff
    inst = part.inst

    if ev.is_rest:
        out.append("<note>")
        out.append("<rest/>")
        _duration_xml(ev.dur, divisions, out, errors, where)
        if staff:
            out.append(f"<staff>{staff}</staff>")
        out.append("</note>")
        return

    # —— 音高：实音 →（分谱）写谱音，走渲染器同一条路径 ——
    shown = _written_pitches(ev, part, transposed=transposed, errors=errors, where=where)
    if not shown:
        return
    for i, (letter, acc, octave) in enumerate(shown):
        out.append("<note>")
        if i:
            out.append("<chord/>")
        _pitch_xml(f"{letter}{acc}{octave}", out, errors, where)
        _duration_xml(ev.dur, divisions, out, errors, where)
        if staff:
            out.append(f"<staff>{staff}</staff>")
        if i == 0:
            _lyric_xml(ev, out)
            _ornament_xml(ev, out)
            _artic_xml(ev, out)
            _dynamics_xml(ev, out)
            _hairpin_xml(ev, out)
        out.append("</note>")


def _written_pitches(ev: OEvent, part: OPartScore, *, transposed: bool,
                     errors: list[str], where: str) -> list[tuple[str, str, int]]:
    """这个事件在导出的谱上写的音高（字母, 升降号文本, 八度）。

    `transposed=False`（总谱）→ 实音原样。
    `transposed=True`（分谱）→ 走 `render_orchestra._display_notes`。
    """
    from . import render_orchestra as R

    probes = []
    for name in ev.pitches:
        m = _PITCH_RE.match(name)
        if not m:
            errors.append(f"{where}: 认不出音名 {name!r}")
            continue
        letter, acc, octave = m.group(1), m.group(2) or "", int(m.group(3))
        midi = I.name_to_midi(name)
        if midi is None:
            errors.append(f"{where}: 算不出 MIDI（{name!r}）")
            continue
        probes.append(audit_orch._ProbeNote(name))

    if not probes:
        return []
    if not transposed:
        return [(p.letter, p.acc, p.octave) for p in probes]

    semi, steps = audit_orch._transpose_of(part)
    if not (semi or steps):
        return [(p.letter, p.acc, p.octave) for p in probes]

    inst = part.inst
    out = []
    for p in probes:
        shown = R._display_notes([p], inst, transposed=True,
                                 override=(semi, steps), override_set=True)
        if not shown:
            errors.append(f"{where}: 渲染器没给出写谱音（{p.letter}{p.acc}{p.octave}）")
            continue
        d = shown[0]
        out.append((d.letter, audit_orch._acc_text(d.acc), d.octave))
    return out


def _part_list_xml(parts: list[OPartScore], out: list[str]) -> None:
    out.append("<part-list>")
    for p in parts:
        inst = p.inst
        out.append(f'<score-part id={quoteattr(p.id)}>')

        display = (p.headers.get("name") or (inst.name if inst else p.id)).strip()
        abbrev = (p.headers.get("abbrev") or (inst.abbrev if inst else "")).strip()

        # `<part-name>` 必须写**本项目自己认得回来**的名字。
        #
        # 导入器认乐器靠 `match_name(part-name) or match_name(instrument-name)`，
        # 而乐器表的中文名（「长笛」）和法语名（「2 Flûtes」）不一定在词表里。
        # 第一版直接写显示名，结果导出的谱回到本项目时整份报
        # 「没有任何 part 能认出乐器」—— 交付物自己审计不了，等于没交付。
        #
        # 所以：显示名若能被正确认出就原样保留（保真），认不出就把 `<part-name>`
        # 换成乐器 key，原显示名挪进 `<part-name-display>`（打谱软件照样显示）。
        machine = display
        if inst is not None:
            hit = I.match_name(display)
            if hit.key != inst.key:
                machine = inst.key
                out.append(f"<part-name-display>{escape(display)}</part-name-display>")
        out.append(f"<part-name>{escape(machine)}</part-name>")
        if abbrev:
            out.append(f"<part-abbreviation>{escape(abbrev)}</part-abbreviation>")
        if inst is not None:
            out.append(f'<score-instrument id={quoteattr(p.id + "-I1")}>')
            out.append(f"<instrument-name>{escape(inst.xml_name or inst.key)}</instrument-name>")
            out.append("</score-instrument>")
        out.append("</score-part>")
    out.append("</part-list>")


def _parse_movements(headers: dict) -> dict[int, dict]:
    """解析 `# movements:` → {start_bar: {key,time,tempo}}。缺省空。"""
    raw = (headers.get("movements") or "").strip()
    out: dict[int, dict] = {}
    for row in raw.split(";"):
        cols = row.split("|")
        if len(cols) >= 6:
            mi, label, key, time, tempo, start = cols[:6]
            try:
                out[int(start)] = {"key": key.strip(), "time": time.strip(),
                                   "tempo": tempo.strip(), "label": label.strip()}
            except ValueError:
                continue
    return out


def _emit_key(key_txt: str, part: OPartScore, transposed: bool,
              out: list[str], errors: list[str], where: str) -> None:
    """在乐谱中途写一次 `<key>`（换调号）。与首小节 _attributes_xml 同一事实源。"""
    from . import engrave
    fifths, _tonic, minor = 0, "C", False
    if key_txt:
        try:
            fifths, _tonic, minor = engrave.parse_key_full(key_txt)
        except Exception as exc:                      # noqa: BLE001
            errors.append(f"{where}: 换调认不出 {key_txt!r}（{exc}）")
            return
    semi, steps = audit_orch._transpose_of(part)
    if transposed and (semi or steps):
        try:
            fifths = I.written_fifths(fifths, minor, semitones=semi, steps=steps)
        except Exception as exc:                      # noqa: BLE001
            errors.append(f"{where}: 换调写谱调号算不出（{exc}）")
    out.append("<key>")
    out.append(f"<fifths>{fifths}</fifths>")
    out.append(f"<mode>{'minor' if minor else 'major'}</mode>")
    out.append("</key>")


def _tempo_direction_xml(tempo: str, out: list[str]) -> None:
    """速度术语 + 节拍器：`<direction>` 带 `<words>` 与 `<sound tempo>`。"""
    if not tempo:
        return
    num = re.search(r"(\d+)", tempo)
    out.append("<direction>")
    out.append(f"<direction-type><words>{escape(tempo)}</words></direction-type>")
    if num:
        out.append(f"<sound tempo=\"{num.group(1)}\"/>")
    out.append("</direction>")


def export(doc: OScoreDoc, *, transposed: bool = False,
           part_ids: list[str] | None = None,
           title: str = "", composer: str = "") -> ExportResult:
    """`OScoreDoc` → MusicXML。

    `transposed=False` 总谱（实音）；`transposed=True` 分谱（写谱音 + `<transpose>`）。
    `part_ids` 限定导出的分谱（None = 全部）。
    """
    errors: list[str] = []
    divisions, div_errors = _divisions_of(doc)
    errors.extend(div_errors)
    out: list[str] = ['<?xml version="1.0" encoding="UTF-8"?>',
                      '<!DOCTYPE score-partwise PUBLIC '
                      '"-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
                      '"http://www.musicxml.org/dtds/partwise.dtd">',
                      '<score-partwise version="4.0">']

    t = title or doc.headers.get("title", "")
    c = composer or doc.headers.get("composer", "")
    if t or c:
        out.append("<work>")
        if t:
            out.append(f"<work-title>{escape(t)}</work-title>")
        out.append("</work>")
    if c:
        out.append("<identification>")
        out.append(f'<creator type="composer">{escape(c)}</creator>')
        out.append("</identification>")

    parts = [p for p in doc.parts if part_ids is None or p.id in part_ids]
    if part_ids is not None:
        missing = [pid for pid in part_ids if doc.part(pid) is None]
        for pid in missing:
            errors.append(f"指定的 part {pid!r} 在谱里不存在")
    if not parts:
        errors.append("没有可导出的 part")

    _part_list_xml(parts, out)

    bars = doc.bars
    mv_by_start = _parse_movements(doc.headers)
    mv_starts = sorted(mv_by_start)

    def _cur_mv(bar: int) -> dict:
        best: dict = {}
        for s in mv_starts:
            if s <= bar:
                best = mv_by_start[s]
            else:
                break
        return best

    for p in parts:
        out.append(f'<part id={quoteattr(p.id)}>')
        by_bar: dict[int, list[OEvent]] = {}
        for e in p.events:
            by_bar.setdefault(e.measure, []).append(e)
        # 小节号从 1 起；没有事件的小节写一个整小节休止，**不跳过** ——
        # 跳过一个空小节会让后面所有小节号错位，而小节号是排练的坐标。
        for b in range(max(bars, p.bars)):
            out.append(f'<measure number="{b + 1}">')
            mv = mv_by_start.get(b)
            if b == 0:
                first = mv_by_start.get(0) or {}
                _attributes_xml(p, doc, transposed=transposed, divisions=divisions,
                                 out=out, errors=errors,
                                 key_txt=first.get("key"), time_txt=first.get("time"))
                _tempo_direction_xml(first.get("tempo") or doc.headers.get("tempo", ""), out)
            elif mv is not None:
                # 乐章交界：换调号 + 换拍号 + 标新速度（治"全谱一个调号、无速度、拍号也不换"）。
                out.append("<attributes>")
                _emit_key(mv["key"], p, transposed, out, errors, f"part {p.id} 小节{b+1}")
                _time_xml(mv["time"], out, errors, f"part {p.id} 小节{b+1}")
                out.append("</attributes>")
                _tempo_direction_xml(mv.get("tempo", ""), out)
            evs = by_bar.get(b, [])
            if not evs:
                beat = _beats_of(_cur_mv(b).get("time") or doc.headers.get("time", "4/4"))
                out.append("<note><rest measure=\"yes\"/>")
                out.append(f"<duration>{int(beat * divisions)}</duration>")
                out.append("</note>")
            else:
                for e in evs:
                    _note_xml(e, p, transposed=transposed, divisions=divisions,
                                   out=out, errors=errors)
            out.append("</measure>")
        out.append("</part>")

    out.append("</score-partwise>")
    return ExportResult(xml="\n".join(out) + "\n", errors=errors)


def _beats_of(time_sig: str) -> Fraction:
    m = re.match(r"^(\d+)/(\d+)$", (time_sig or "").strip())
    if not m:
        return Fraction(4)
    return Fraction(int(m.group(1)) * 4, int(m.group(2)))


def export_file(text: str, path, *, transposed: bool = False,
                part_ids: list[str] | None = None) -> ExportResult:
    """谱面文本 → 写盘。"""
    doc = audit_orch.parse(text)
    res = export(doc, transposed=transposed, part_ids=part_ids,
                 title=doc.headers.get("title", ""),
                 composer=doc.headers.get("composer", ""))
    if res.ok:
        from pathlib import Path
        Path(path).write_text(res.xml, encoding="utf-8")
    return res
