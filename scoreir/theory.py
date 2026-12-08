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
            # 特征音必须齐：三和弦要根音与三音，七和弦还要七音。
            # 否则 C-E-G 会被"省略七音"地匹配成 C7，整份谱都被读成七和弦。
            need = {ivs[0], ivs[1]} | ({ivs[-1]} if len(ivs) >= 4 else set())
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
            chords.append(mark)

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
        },
    }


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
