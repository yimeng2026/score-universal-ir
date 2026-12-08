"""乐理校验层：结构无损之外的第二件事——"谱子对不对"。

往返逐字相等只能证明"没坏"，证明不了"没写错"。本模块把 IR 还原成音符
时间轴，在垂直切片上做和声识别与声部进行检查。全部是可判定规则，不依赖
任何训练：同一份谱跑多少次，结论都一样。

分三级输出：
  error   —— 确定性问题（声部倒置、时值越界）
  warning —— 风格性可疑（平行五八度、导音不解决、和声无法识别）
  info    —— 事实（调性、每小节级数、终止式位置）
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from typing import Any

from .model import IRBundle

_NAME_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_PC_NAME = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_LETTER_DUR = {
    "w": Fraction(4), "h": Fraction(2), "q": Fraction(1),
    "e": Fraction(1, 2), "s": Fraction(1, 4), "t": Fraction(1, 8),
}

# 音级偏移 → 罗马数字。大调与小调的自然音级不同，故分表。
_MAJOR_OFFSETS = {0: "I", 2: "II", 4: "III", 5: "IV", 7: "V", 9: "VI", 11: "VII"}
_MINOR_OFFSETS = {0: "I", 2: "II", 3: "III", 5: "IV", 7: "V", 8: "VI", 10: "VII"}
_CHROMATIC = ["I", "bII", "II", "bIII", "III", "IV", "#IV",
              "V", "bVI", "VI", "bVII", "VII"]

# 模板按音数降序：七和弦必须先于三和弦匹配，否则 Am7 会被认成 Am。
_TEMPLATES: tuple[tuple[str, tuple[int, ...]], ...] = (
    ("dom7", (0, 4, 7, 10)),
    ("maj7", (0, 4, 7, 11)),
    ("min7", (0, 3, 7, 10)),
    ("hdim7", (0, 3, 6, 10)),
    ("dim7", (0, 3, 6, 9)),
    ("min6", (0, 3, 7, 9)),
    ("maj6", (0, 4, 7, 9)),
    ("dom9", (0, 4, 7, 10, 2)),
    ("maj9", (0, 4, 7, 11, 2)),
    ("min9", (0, 3, 7, 10, 2)),
    ("dom7b9", (0, 4, 7, 10, 1)),
    ("min11", (0, 3, 7, 10, 5)),
    ("dom13", (0, 4, 7, 10, 2, 9)),
    ("add9", (0, 4, 7, 2)),
    ("maj", (0, 4, 7)),
    ("min", (0, 3, 7)),
    ("dim", (0, 3, 6)),
    ("aug", (0, 4, 8)),
    ("sus4", (0, 5, 7)),
    ("sus2", (0, 2, 7)),
)

_LOWER_QUALITY = {"min", "min7", "dim", "dim7", "hdim7", "min6"}
_SUFFIX = {"dom7": "7", "maj7": "maj7", "min7": "7",
           "dim7": "\u00b07", "hdim7": "\u00f87", "dim": "\u00b0", "aug": "+"}


@dataclass(frozen=True)
class Event:
    onset: Fraction
    dur: Fraction
    midis: tuple[int, ...]
    rest: bool = False

    @property
    def midi_max(self) -> int:
        return max(self.midis) if self.midis else -1


# ---------------------------------------------------------------- 基础换算

def _dur_q(value: Any) -> Fraction:
    """时值 → 四分音符数。`d=1/4` 是全音符比例，所以乘 4。"""
    if value is None or value == "":
        return Fraction(1)
    s = str(value).strip()
    if s in _LETTER_DUR:
        return _LETTER_DUR[s]
    if "/" in s:
        try:
            return Fraction(s) * 4
        except (ValueError, ZeroDivisionError):
            pass
    try:
        # 整数是"全音符个数"：d=1 是全音符 4 拍，与 renderer._duration_beats 一致
        return Fraction(int(s)) * 4
    except (TypeError, ValueError):
        return Fraction(1)


def _bar_q(value: Any) -> Fraction:
    """拍号 → 每小节四分音符数。"""
    s = str(value or "4/4")
    m = re.match(r"^\s*(\d+)\s*/\s*(\d+)", s)
    if not m:
        return Fraction(4)
    beats, beat_type = int(m.group(1)), int(m.group(2))
    return Fraction(beats * 4, beat_type)


def _midis(node: Any) -> list[int]:
    a = node.analysis
    out = a.get("midiList")
    if isinstance(out, list) and out:
        return [int(x) for x in out if x is not None]
    if a.get("midi") is not None:
        try:
            return [int(a["midi"])]
        except (TypeError, ValueError):
            return []
    return []


def key_of(value: Any) -> tuple[int, str]:
    """解析 `A minor` / `C Major` / `Bb` 这样的调性标注。"""
    if not value:
        return 0, "major"
    s = str(value).strip()
    m = re.match(r"^([A-Ga-g])([#b]?)\s*(.*)$", s)
    if not m:
        return 0, "major"
    letter, acc, rest = m.group(1), m.group(2), m.group(3).lower()
    pc = _NAME_PC[letter.upper()]
    if acc == "#":
        pc = (pc + 1) % 12
    elif acc == "b":
        pc = (pc - 1) % 12
    if "min" in rest:
        mode = "minor"
    elif "maj" in rest:
        mode = "major"
    else:
        mode = "minor" if letter.islower() else "major"
    return pc, mode


# ---------------------------------------------------------------- 和声识别

def _match_exact(pcs: frozenset[int]) -> dict[str, Any] | None:
    if len(pcs) < 3:
        return None
    for name, ivs in _TEMPLATES:
        # 音数决定候选：三个音只能匹配三和弦。否则 A-C-E 会被"省略五音"
        # 地匹配成 C6（C-E-G-A），整份小调谱都会读成大调。
        if len(ivs) > len(pcs):
            continue
        for root in pcs:
            offsets = {(p - root) % 12 for p in pcs}
            shape = set(ivs)
            if not offsets <= shape:
                continue
            # 特征音必须齐：只有五音可以省，根音、三音、七音、延伸音一个都不能少。
            # 否则 C-E-G 会被"省略七音"地匹配成 C7，整份谱都被读成七和弦；
            # C-E-G-D 也会被读成 dom9（少了七音就不该叫九和弦）。
            need = set(ivs) - {7}
            if not need <= offsets:
                continue
            return {"root": root, "quality": name,
                    "missing": sorted(shape - offsets)}
    return None


@lru_cache(maxsize=4096)
def identify(pcs: frozenset[int]) -> dict[str, Any] | None:
    """把音级集合识别为和弦；允许省略五音，也允许一到两个和弦外音。"""
    if len(pcs) < 3:
        return None
    hit = _match_exact(pcs)
    if hit:
        hit["extras"] = []
        return hit
    if len(pcs) >= 4:
        for drop in sorted(pcs):
            hit = _match_exact(pcs - {drop})
            if hit:
                hit["extras"] = [drop]
                return hit
    if len(pcs) >= 5:
        ordered = sorted(pcs)
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                hit = _match_exact(pcs - {a, b})
                if hit:
                    hit["extras"] = [a, b]
                    return hit
    return None


_MAJOR_SCALE = {0, 2, 4, 5, 7, 9, 11}
_MINOR_SCALE = {0, 2, 3, 5, 7, 8, 10, 11}   # 自然小调 + 导音（和声小调）


def scale_pcs(tonic_pc: int, mode: str) -> set[int]:
    base = _MINOR_SCALE if mode == "minor" else _MAJOR_SCALE
    return {(tonic_pc + x) % 12 for x in base}


_DIATONIC_MAJOR = {0: "maj", 2: "min", 4: "min", 5: "maj", 7: "maj", 9: "min", 11: "dim"}
# 小调按"和声小调"取 V 与 vii°（实际作品里几乎总是这样），其余按自然小调
_DIATONIC_MINOR = {0: "min", 2: "dim", 3: "maj", 5: "min", 7: "maj", 8: "maj", 10: "maj", 11: "dim"}

_FAMILY = {"maj": "maj", "maj7": "maj", "maj9": "maj", "add9": "maj", "maj6": "maj",
           "min": "min", "min7": "min", "min9": "min", "min6": "min", "min11": "min",
           "dim": "dim", "dim7": "dim", "hdim7": "dim",
           "dom7": "dom", "dom9": "dom", "dom7b9": "dom", "dom13": "dom"}


def function_of(root_pc: int, quality: str, tonic_pc: int, mode: str) -> dict[str, Any]:
    """和弦的功能标记：副属、借用、拿波里。

    判据不能只看"根音在不在音阶里"——C 大调里的 E 是 III 级（应为小三和弦），
    出现 E 大三和弦时它其实是 V/vi。所以要比对**该级数应有的和弦性质**。
    """
    off = (root_pc - tonic_pc) % 12
    table = _DIATONIC_MINOR if mode == "minor" else _DIATONIC_MAJOR
    fam = _FAMILY.get(quality, "maj")
    out: dict[str, Any] = {}
    if table.get(off) == fam:
        return out
    # 属七在任何调式里都算调内（小调用和声小调），不该标成借用
    if off == 7 and fam == "dom":
        return out

    scale = scale_pcs(tonic_pc, mode)
    if off == 1 and fam == "maj":
        out["neapolitan"] = "N6"
        return out

    # 副属：根音为某调内级数的上方纯五度，自身是属功能
    if fam in ("dom", "maj"):
        target = (root_pc + 5) % 12
        toff = (target - tonic_pc) % 12
        # 目标就是主音时不叫副属（那就是本调的 V）；其余按目标的应有性质写级数，
        # 否则 V/vi 会被写成 V/VI——差一个大小写，意思完全不同。
        if target in scale and toff != 0:
            deg = roman(target, table.get(toff, "maj"), tonic_pc, mode)
            out["secondary"] = f"V/{deg}"
            return out

    parallel = scale_pcs(tonic_pc, "major" if mode == "minor" else "minor")
    if root_pc in parallel or fam in ("dom",):
        out["borrowed"] = True
    return out


def roman(root_pc: int, quality: str, tonic_pc: int, mode: str) -> str:
    off = (root_pc - tonic_pc) % 12
    table = _MINOR_OFFSETS if mode == "minor" else _MAJOR_OFFSETS
    num = table.get(off) or _CHROMATIC[off]
    core = num.lower() if quality in _LOWER_QUALITY else num
    return core + _SUFFIX.get(quality, "")


# ---------------------------------------------------------------- 时间轴还原

def extract(bundle: IRBundle) -> tuple[dict[str, list[list[Event]]], dict[str, Any]]:
    """按声部还原成"小节 → 事件"的时间轴。"""
    voices: dict[str, list[list[Event]]] = {}
    meta: dict[str, Any] = {"time": Fraction(4), "key": None, "hasDur": False}
    cur = "v1"
    bar: list[Event] = []
    acc = Fraction(0)

    def close() -> None:
        nonlocal bar, acc
        if bar:
            voices.setdefault(cur, []).append(bar)
        bar, acc = [], Fraction(0)

    for node in bundle.nodes:
        if node.type == "header":
            if node.analysis.get("_voiceMarker"):
                close()
                cur = str(node.analysis.get("voice") or "v1")
                continue
            k = str(node.analysis.get("key") or "").lower()
            v = node.analysis.get("value")
            if k == "time" and v:
                meta["time"] = _bar_q(v)
            elif k == "key" and v:
                meta["key"] = v
            continue
        if node.type == "barline":
            close()
            continue
        if node.type not in ("note", "rest", "chord"):
            continue
        if node.analysis.get("d"):
            meta["hasDur"] = True
        dur = _dur_q(node.analysis.get("d"))
        mid = _midis(node)
        bar.append(Event(acc, dur, tuple(mid), rest=node.type == "rest" or not mid))
        acc += dur
    close()
    return {k: [b for b in v if b] for k, v in voices.items() if any(v)}, meta


def _slices(measure: dict[str, list[Event]]) -> list[tuple[Fraction, dict[str, tuple[int, ...]]]]:
    """一个小节内的垂直切片：某一时刻所有"正在响"的音。

    必须按区间取，不能只取 onset 处的音——右手长音会持续三拍，
    期间左手琶音的每个 onset 上都只看到左手自己，切片就不完整了。
    """
    points: set[Fraction] = set()
    for bar in measure.values():
        for e in bar:
            points.add(e.onset)
    out: list[tuple[Fraction, dict[str, tuple[int, ...]]]] = []
    for t in sorted(points):
        parts: dict[str, tuple[int, ...]] = {}
        for v, bar in measure.items():
            sounding = tuple(x for e in bar
                             if e.onset <= t < e.onset + e.dur
                             for x in e.midis)
            if sounding:
                parts[v] = sounding
        if parts:
            out.append((t, parts))
    return out


def _outer(parts: dict[str, tuple[int, ...]]) -> tuple[int, int] | None:
    """外声部对：右手最高音 / 左手最低音。缺任一声部则不判平行进行。"""
    rh, lh = parts.get("rh"), parts.get("lh")
    if not rh or not lh:
        return None
    return max(rh), min(lh)


# ---------------------------------------------------------------- 主入口

def analyze(bundle: IRBundle, strict_bars: bool = False) -> dict[str, Any]:
    """strict_bars=True 时，小节时值超出拍号判为 error。

    导入外部谱（OMR、扫描件）必须严格——超拍几乎一定是识别错；
    读手工整理的民歌改编谱则不能，那里超拍是记谱习惯。
    """
    voices, meta = extract(bundle)
    tonic_pc, mode = key_of(meta.get("key"))
    errors: list[str] = []
    warnings: list[str] = []
    chords: list[dict[str, Any]] = []
    cadences: list[dict[str, Any]] = []
    unrecognized = 0
    melodic = 0
    slices_total = 0
    parallel_hits: list[str] = []
    parallel_count = 0
    hidden: list[str] = []
    resolutions: list[str] = []

    order = [v for v in ("rh", "lh") if v in voices] + [v for v in voices if v not in ("rh", "lh")]
    n_measures = max((len(voices[v]) for v in voices), default=0)

    for m in range(n_measures):
        measure = {v: voices[v][m] for v in order if m < len(voices[v])}
        sl = _slices(measure)

        # 小节时值必须与拍号吻合。OMR 最常见的错误就是这里：多认或少认一个音。
        if meta.get("hasDur"):
            bar_len = meta["time"]
            for v, bar in measure.items():
                total = sum((e.dur for e in bar), Fraction(0))
                if total > bar_len:
                    msg = (f"第 {m + 1} 小节（{v}）：时值 {float(total):g} 个四分音符，"
                           f"超过拍号允许的 {float(bar_len):g}")
                    (errors if strict_bars else warnings).append(msg)
                    break
                if bar_len - total >= 1 and m > 0:
                    warnings.append(f"第 {m + 1} 小节（{v}）：只有 {float(total):g} 拍，"
                                    f"拍号要求 {float(bar_len):g}")
                    break

        # 声部倒置：左手整体高过右手，通常是抄谱时上下弄反了
        for t, parts in sl:
            rh, lh = parts.get("rh"), parts.get("lh")
            if rh and lh and min(lh) > max(rh):
                errors.append(f"第 {m + 1} 小节：左手最低音高于右手最高音，谱表可能颠倒")
                break

        # 平行五八度：只看外声部。同声部内部的平行排列是正常写法，不判。
        for (t1, p1), (t2, p2) in zip(sl, sl[1:]):
            o1, o2 = _outer(p1), _outer(p2)
            if not o1 or not o2:
                continue
            gap1, gap2 = o1[0] - o1[1], o2[0] - o2[1]
            d_hi, d_lo = o2[0] - o1[0], o2[1] - o1[1]
            if d_hi == 0 or d_lo == 0:
                continue
            if (d_hi > 0) != (d_lo > 0):
                continue
            for kind, hit1, hit2 in (("五度", gap1 % 12 == 7, gap2 % 12 == 7),
                                     ("八度", gap1 % 12 == 0 and gap1 != 0,
                                      gap2 % 12 == 0 and gap2 != 0)):
                if hit1 and hit2:
                    parallel_count += 1
                    if len(parallel_hits) < 3:
                        parallel_hits.append(f"第{m + 1}小节 {o1[0]}/{o1[1]}→{o2[0]}/{o2[1]}（{kind}）")
                    break

        # 隐伏五/八度：同向进行进入纯五/八度，且高声部是跳进。
        # 与平行五八度不同，这里两声部并非一直保持五/八度，所以只在跳进时判。
        for (t1, p1), (t2, p2) in zip(sl, sl[1:]):
            o1, o2 = _outer(p1), _outer(p2)
            if not o1 or not o2:
                continue
            d_hi, d_lo = o2[0] - o1[0], o2[1] - o1[1]
            if d_hi == 0 or d_lo == 0 or (d_hi > 0) != (d_lo > 0):
                continue
            if abs(d_hi) <= 2:
                continue                      # 级进进入不算隐伏
            gap2 = o2[0] - o2[1]
            if gap2 > 12:
                continue                      # 超过一个八度的复合音程不算隐伏
            if gap2 % 12 == 7:
                hidden.append(f"第 {m + 1} 小节：隐伏五度（外声部同向跳进到 {o2[0]}/{o2[1]}）")
            elif gap2 % 12 == 0 and gap2 != 0:
                hidden.append(f"第 {m + 1} 小节：隐伏八度（外声部同向跳进到 {o2[0]}/{o2[1]}）")

        # 导音与属七的七音必须按规矩解决：前者上行到主音，后者下行级进。
        # 只看"属功能 → 主功能"这一处，别处半音进行是自由写法。
        for (t1, p1), (t2, p2) in zip(sl, sl[1:]):
            pcs1 = frozenset(x % 12 for ms in p1.values() for x in ms)
            pcs2 = frozenset(x % 12 for ms in p2.values() for x in ms)
            if not pcs1 or not pcs2:
                continue
            lt = (tonic_pc - 1) % 12
            is_dominant = bool(pcs1 & {lt}) and (tonic_pc + 7) % 12 in pcs1
            if not is_dominant or tonic_pc not in pcs2:
                continue
            for v, ms in p1.items():
                if lt not in {x % 12 for x in ms}:
                    continue
                nxt = p2.get(v)
                if not nxt:
                    continue
                vt = min((x for x in ms if x % 12 == lt), key=lambda x: x)
                if all((x - vt) % 12 != 1 for x in nxt):
                    resolutions.append(
                        f"第 {m + 1} 小节（{v}）：导音 {_PC_NAME[lt]} 未上行解决到主音")

        # 每小节取"占时最长且识别成功"的和弦作代表
        last_roman: str | None = None
        for idx, (t, parts) in enumerate(sl):
            slices_total += 1
            notes = [x for ms in parts.values() for x in ms]
            pcs = frozenset(x % 12 for x in notes)
            end = sl[idx + 1][0] if idx + 1 < len(sl) else _bar_end(measure, t)
            span = max(end - t, Fraction(0))
            if len(pcs) < 3:
                # 单旋律谱本来就没有和声，不计入识别失败
                melodic += 1
                continue
            hit = identify(pcs)
            if hit is None:
                unrecognized += 1
                continue
            rn = roman(hit["root"], hit["quality"], tonic_pc, mode)
            if rn == last_roman:
                continue  # 同小节内同一和弦延续，不重复标记
            last_roman = rn
            mark = {
                "measure": m + 1, "onset": float(t), "duration": float(span),
                "root": _PC_NAME[hit["root"]], "rootPc": hit["root"],
                "quality": hit["quality"], "roman": rn,
                "bass": _PC_NAME[min(notes) % 12],
                "extras": [_PC_NAME[x] for x in hit.get("extras", [])],
            }
            mark.update(function_of(hit["root"], hit["quality"], tonic_pc, mode))
            chords.append(mark)

    # 隐伏五/八度与导音解决属于"对位法层面"的观察：两声部的钢琴织体里，
    # 双手同向跳到八度是常规写法，不该报警；三声部以上（真正的对位）才提。
    infos: list[str] = []
    if len(order) >= 3:
        infos.extend(hidden[:5])
    infos.extend(resolutions[:5])

    if parallel_count:
        detail = "；".join(parallel_hits)
        more = f" 等 {parallel_count} 处" if parallel_count > len(parallel_hits) else ""
        warnings.append(f"外声部平行五/八度：{detail}{more}")

    # 终止式：小节代表和弦的相邻关系
    reps = _representatives(chords)
    for prev, cur in zip(reps, reps[1:]):
        if cur["measure"] - prev["measure"] != 1:
            continue
        a, b = prev["roman"], cur["roman"]
        a_key = a.rstrip("7").lower().replace("maj", "").replace("\u00b0", "")
        b_key = b.rstrip("7").lower().replace("maj", "").replace("\u00b0", "")
        kind = None
        if a_key in ("v", "vii") and b_key == "i":
            kind = "正格终止"
        elif a_key == "iv" and b_key == "i":
            kind = "变格终止"
        elif a_key == "v" and b_key in ("vi", "iii"):
            kind = "阻碍终止"
        if kind:
            cadences.append({"measure": cur["measure"], "type": kind,
                             "from": a, "to": b})
    if reps and reps[-1]["roman"].rstrip("7").lower() == "v":
        cadences.append({"measure": reps[-1]["measure"], "type": "半终止（停在属和弦）",
                         "from": reps[-2]["roman"] if len(reps) > 1 else None,
                         "to": reps[-1]["roman"]})

    return {
        "ok": not errors,
        "key": {"tonic": _PC_NAME[tonic_pc], "mode": mode},
        "errors": errors,
        "warnings": warnings,
        "chords": chords,
        "cadences": cadences,
        "stats": {
            "measures": n_measures,
            "voices": order,
            "slices": slices_total,
            "harmonic": slices_total - melodic,
            "melodic": melodic,
            "unrecognized": unrecognized,
            "parallel": parallel_count,
            "hidden": len(hidden),
            "unresolved": len(resolutions),
        },
        "infos": infos,
        "form": analyze_form(bundle, voices, chords, n_measures, tonic_pc, mode),
    }


GOLDEN = 0.618
GOLDEN_WINDOW = (0.55, 0.72)
# 引子类段落不参与"主题再现"判定：它们本来就不该回来
_INTRO_LABELS = ("intro", "introduction", "prelude", "overture", "prologue",
                 "前奏", "引子", "序", "序幕")


def _sections(bundle: IRBundle) -> list[dict[str, Any]]:
    """读曲式图：metadata.form 可以是段落列表，也可以是 "A(8)-B(8)-A'(8)" 文本。"""
    raw = (bundle.metadata or {}).get("form")
    if not raw:
        return []
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, str):
        out: list[dict[str, Any]] = []
        for part in re.split(r"[-–>→,\s]+", raw):
            # 段落名不限于单个字母：Intro / Coda / 尾声 都得认，否则整张曲式表
            # 会被悄悄丢掉，只剩 declared=false 一句话都说不出来。
            m = re.match(r"^([A-Za-z\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff']*)\((\d+)m?\)$",
                         part.strip())
            if m:
                out.append({"label": m.group(1), "measures": int(m.group(2))})
        return out
    return []


def analyze_form(bundle: IRBundle, voices: dict[str, list[list[Event]]],
                 chords: list[dict[str, Any]], n_measures: int,
                 tonic_pc: int, mode: str) -> dict[str, Any]:
    """曲式层：结构是否闭合、调性是否回归、高潮是否落在黄金分割附近。

    这三件事都不是"对错"，而是"像不像一首完整的曲子"，所以只出 warning / info，
    不影响 ok。
    """
    sections = _sections(bundle)
    notes: list[str] = []
    total = max(1, n_measures)

    # 高潮位置：全曲最高音出现在第几小节（按比例）。黄金分割 ≈ 0.618
    peak_measure, peak_midi = 0, -1.0
    for mi, bar in enumerate(range(n_measures)):
        for v in voices:
            if bar >= len(voices[v]):
                continue
            for e in voices[v][bar]:
                if e.midi_max > peak_midi:
                    peak_midi, peak_measure = e.midi_max, bar + 1
    ratio = peak_measure / total if peak_measure else 0.0
    in_window = GOLDEN_WINDOW[0] <= ratio <= GOLDEN_WINDOW[1]
    if peak_measure and not in_window and n_measures >= 8:
        notes.append(f"全曲最高音在第 {peak_measure} 小节（{ratio:.0%}），"
                     f"不在黄金分割区间 {GOLDEN_WINDOW[0]:.0%}–{GOLDEN_WINDOW[1]:.0%} 内")

    if not sections:
        return {"sections": [], "peak": {"measure": peak_measure, "ratio": round(ratio, 3),
                                         "golden": in_window},
                "notes": notes, "declared": False}

    declared = sum(int(x.get("measures") or 0) for x in sections)
    if declared and abs(declared - total) > 2:
        notes.append(f"曲式图声明 {declared} 小节，实际 {total} 小节，两者不符")

    # 调性布局：离开主调后必须回来，否则听起来"没结束"
    keys = [str(x.get("key") or "").lower() for x in sections]
    tonic_name = _PC_NAME[tonic_pc].lower()
    if any(keys) and not any(tonic_name in k for k in keys[-2:]):
        notes.append("曲式图最后两段没有回到主调，终止感会被削弱")

    # 再现：主题段若有再现段，材料应回归（这里只核对标签与位置）。
    # 找"主题段"时要跳过引子——引子本来就不再现，拿它当 A 段必然误报。
    labels = [str(x.get("label") or "") for x in sections]
    norm = [l.strip().rstrip("'").lower() for l in labels]
    body = [i for i, l in enumerate(norm) if l and l not in _INTRO_LABELS]
    if len(body) >= 3:
        i0 = body[0]
        if norm[i0] not in norm[i0 + 1:]:
            notes.append("曲式图里主题段材料没有再现，结构可能不平衡")

    return {"sections": sections, "declared": True,
            "peak": {"measure": peak_measure, "ratio": round(ratio, 3), "golden": in_window},
            "notes": notes}


def _bar_end(measure: dict[str, list[Event]], t: Fraction) -> Fraction:
    longest = t
    for bar in measure.values():
        for e in bar:
            longest = max(longest, e.onset + e.dur)
    return longest


def _representatives(chords: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """每小节取时长最长的一个和弦作为该小节代表，供终止式识别。"""
    best: dict[int, dict[str, Any]] = {}
    for c in chords:
        cur = best.get(c["measure"])
        if cur is None or c["duration"] > cur["duration"]:
            best[c["measure"]] = c
    return [best[m] for m in sorted(best)]


def summary(result: dict[str, Any]) -> str:
    k = result["key"]
    st = result["stats"]
    lines = [f"调性 {k['tonic']} {k['mode']}；{st['measures']} 小节；"
             f"{st['slices']} 个垂直切片，其中 {st['unrecognized']} 个未识别为三和弦以上结构"]
    if result["cadences"]:
        lines.append("终止式：" + "，".join(
            f"第{c['measure']}小节 {c['from']}→{c['to']}（{c['type']}）"
            for c in result["cadences"][-4:]))
    lines.append(f"错误 {len(result['errors'])} 项，警告 {len(result['warnings'])} 项")
    return "\n".join(lines)
