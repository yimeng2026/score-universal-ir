"""管弦乐语义审计：判的是「总谱写出来之后，演奏者能不能照着演」。

为什么单独一层
--------------
`audit_sem.py` 判的是**单个声部内部**的自相矛盾（连音线跨休止、渐强没有落点）。
`audit.py` 判的是**产物几何**（符头咬在一起、弧线穿过小节号）。

管弦乐总谱有第三类错，两层都判不了：

  * 长笛写了 C2 —— 几何上画得出来（挂一堆加线），声部内部也自洽，但没有人
    吹得出来。
  * 圆号的移调写反了 —— 谱面每个音都合法，只是分谱发下去之后，演奏者照着吹
    出来的不是总谱写的音。
  * 总谱把大提琴排在小提琴上面 —— 每片谱表都对，合起来不是总谱。

这些错的共同点：**要查乐器表**。而乐器表（`instruments.py`）是唯一事实源，
渲染、分谱、生成、审计四处都读它，所以这一层的判据只做「读事实 + 下判定」，
绝不自己再存一份音域或移调。

设计约束
--------
1. **只读谱面文本**，不读渲染结果。语义的真相在数据里，不在像素里。
2. **不判好不好听**。叠置是否平衡、旋律走向如何，这里一律不判 —— 没有判定器
   的判断硬凑成代理指标，只会让系统学会刷分。
3. **每条判据都要有能触发它的样本**（tests/test_audit_orch.py）。没有样本的
   判据等于没有判据：它永远报零，看起来像「没问题」。
4. **谱面文本一律实音**。移调只在显示时做，所以音域判据直接用谱面音高；
   移调正确性要靠「总谱 → 分谱」的往返来判（见 `transposition` 一节）。
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path

from . import instruments as I

SERIOUS = "serious"
WARN = "warn"
WEIGHT = {SERIOUS: 10, WARN: 1}

# 审计能报出的**全部**缺陷类型，含严重度。
#
# 这张表是「测量覆盖」的分母，写死，不从运行结果里推。某个代码长期零命中，
# 不代表「这类问题不存在」，只代表「这类问题还没被造出来过」。
CODES: dict[str, str] = {
    "unknown_instrument": SERIOUS,      # part 认不出是什么乐器
    "parts_header_mismatch": SERIOUS,   # # parts: 列的 id 与实际 # part: 块不一致
    "transpose_header_invalid": SERIOUS,  # # transpose: 格式不对，退回乐器表默认值
    "transpose_missing": WARN,       # 移调乐器没写 # transpose:，实音未知
    "instrument_range_out": SERIOUS,    # 实音越出极限音域：写不出来
    "instrument_range_edge": WARN,      # 实音在舒适区外但写得出来：慎用
    "clef_mismatch": WARN,              # 谱号与实际音域不配，大片音符挂一堆加线
    "order_mismatch": WARN,             # 编制次序不符合总谱惯例
    "cross_part_relation": WARN,        # 两 part 对同一音级给了两个答案（E♮ 与 E♯ 同时响）
    "transpose_roundtrip": SERIOUS,     # 分谱写谱音按乐器移调后回不到总谱实音
    "transpose_spelling": SERIOUS,      # 写谱音的字母与升降号不自洽
    "key_signature_roundtrip": SERIOUS, # 分谱调号的主音不是音乐会主音移调后的结果
    "key_header_invalid": SERIOUS,      # # key: 认不出，或两份调号事实源不一致
}

_NOTE = re.compile(r"^[A-G](?:##|bb|x|#|b)?-?\d$")
_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)$")


@dataclass
class OEvent:
    """一个时间点上的所有音（和弦算一个事件）。"""

    pitches: list[str] = field(default_factory=list)
    dur: Fraction = Fraction(0)
    keys: dict[str, str] = field(default_factory=dict)
    measure: int = 0                   # 0 起
    part: str = ""
    index: int = 0                     # 该 part 内的全局下标

    @property
    def is_rest(self) -> bool:
        return not self.pitches

    @property
    def staff(self) -> str:
        return str(self.keys.get("staff") or "")

    def midis(self) -> list[int]:
        out = []
        for p in self.pitches:
            m = I.name_to_midi(p)
            if m is not None:
                out.append(m)
        return out

    def flag(self, *names: str) -> bool:
        """`phrase=true` / `ped=down` 这类标记。

        直接复用 `audit_sem._truthy`，不复制语义 —— 结构层的判据
        （`text_phrase` / `pedal_phrase` / `ornament_style`）靠它读标记，
        两套真值表会让同一个 `phrase=0` 在两层判出不同结果。
        """
        from . import audit_sem
        return audit_sem._truthy(self.keys, *names)

    @property
    def dyn(self) -> str:
        return str(self.keys.get("dyn") or "").strip()

    def steps(self) -> list[int]:
        out = []
        for p in self.pitches:
            letter, octave = p[0], int(p[-1])
            out.append(I.step_of(letter, octave))
        return out

    def __str__(self) -> str:
        base = "+".join(self.pitches) if self.pitches else "R"
        return f"{self.part}#{self.index}(m{self.measure + 1}) {base}"


@dataclass
class OPartScore:
    id: str
    headers: dict[str, str] = field(default_factory=dict)
    events: list[OEvent] = field(default_factory=list)
    bars: int = 0

    @property
    def inst(self) -> I.Instrument | None:
        return I.resolve(self.id, self.headers.get("instrument", ""))

    @property
    def clef(self) -> str:
        """谱面写的谱号优先；没写就用乐器表默认值（**不自动换谱号**）。"""
        c = (self.headers.get("clef") or "").strip()
        if c:
            return c
        inst = self.inst
        return inst.clef if inst else "treble"

    @property
    def unpitched(self) -> bool:
        if (self.headers.get("unpitched") or "").strip() not in ("", "0", "false"):
            return True
        inst = self.inst
        return bool(inst and inst.unpitched)

    def notes(self) -> list[OEvent]:
        return [e for e in self.events if not e.is_rest]


@dataclass
class OScoreDoc:
    headers: dict[str, str] = field(default_factory=dict)
    parts: list[OPartScore] = field(default_factory=list)

    @property
    def bars(self) -> int:
        return max((p.bars for p in self.parts), default=0)

    def part(self, pid: str) -> OPartScore | None:
        for p in self.parts:
            if p.id == pid:
                return p
        return None


def parse(text: str) -> OScoreDoc:
    """管弦乐谱面文本 → 每 part 一串事件 + 每个 part 的谱头。

    刻意不复用 `audit_sem.parse`：那一层认 `# voice:`，把谱头全塞进一个全局
    字典 —— 而管弦乐每个 part 有**自己的** instrument / clef / transpose，
    塞进全局字典会让第二个 part 的头覆盖第一个。
    """
    doc = OScoreDoc()
    cur: OPartScore | None = None
    bar = 0
    counter = 0

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            body = line.lstrip("#").strip()
            if ":" not in body:
                continue
            k, v = body.split(":", 1)
            k, v = k.strip(), v.strip()
            if k == "part":
                cur = OPartScore(id=v)
                doc.parts.append(cur)
                bar = 0
                counter = 0
            elif cur is None:
                doc.headers[k] = v
            else:
                cur.headers[k] = v
            continue
        if cur is None:
            continue
        if line == "|":
            bar += 1
            cur.bars = bar
            continue

        pitches: list[str] = []
        keys: dict[str, str] = {}
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if _KEY.match(k.strip()):
                    keys[k.strip()] = v.strip()
            elif _NOTE.match(tok):
                pitches.append(tok)
            else:
                stack = tok.split("+")
                if len(stack) > 1 and all(_NOTE.match(p) for p in stack):
                    pitches.extend(stack)
        d = keys.get("d") or ""
        dur = Fraction(0)
        if d:
            try:
                dur = Fraction(d)
            except (ValueError, ZeroDivisionError):
                dur = Fraction(0)
        cur.events.append(OEvent(pitches=pitches, dur=dur, keys=keys,
                                 measure=bar, part=cur.id, index=counter))
        counter += 1
    return doc


def load(path: str | Path) -> OScoreDoc:
    return parse(Path(path).read_text(encoding="utf-8"))


def _defect(code: str, sev: str, where: str, detail: str,
            bar: int | None = None) -> dict:
    return {"code": code, "severity": sev, "where": where,
            "detail": detail, "bar": bar}


_TRANSPOSE_RE = re.compile(r"^[+-]?\d+\s*[,;]\s*[+-]?\d+$")


def _transpose_of(part: OPartScore) -> tuple[int, int]:
    """本 part 的移调 (半音, 音级)：**显式 `# transpose:` 头优先**，否则查乐器表。

    与 `render_orchestra._transpose_of` 同一规则 —— 两处各判一次「头写了没有」，
    就会出现「审计按乐器表算、渲染按头算」的错位。头写了 `0,0`（C 调小号）
    也算写了，不能被乐器表的默认值顶替。

    `I.parse_transpose` 对写坏的头返回 `(0, 0)`，与「显式写了 C 调」无法区分，
    所以这里先自己验格式：格式不对就不采用，让 `_transpose_header` 报出来。
    """
    raw = (part.headers.get("transpose") or "").strip()
    if raw and _TRANSPOSE_RE.match(raw):
        return I.parse_transpose(raw)
    inst = part.inst
    return (inst.semitones, inst.steps) if inst else (0, 0)


def _transpose_header(doc: OScoreDoc) -> list[dict]:
    """`# transpose:` 头格式不对。

    写坏的头会被当成 `(0, 0)`（不移调）—— 圆号写错一个字符就变成不移调，
    分谱发下去演奏者照着吹会整体差纯五度。这种错在谱面上完全看不出来。
    """
    out: list[dict] = []
    for p in doc.parts:
        raw = (p.headers.get("transpose") or "").strip()
        if raw and not _TRANSPOSE_RE.match(raw):
            out.append(_defect(
                "transpose_header_invalid", SERIOUS, p.id,
                f"# transpose: {raw!r} 格式不对（应为 `<半音>,<音级>` 两个整数），"
                f"已退回乐器表默认值；写坏的移调头会让分谱整体错一个音程"))
    return out


# ---------------------------------------------------------------------------
# 编制：# parts: 与实际块是否一致、次序是否符合惯例
# ---------------------------------------------------------------------------

def _parts_header(doc: OScoreDoc) -> list[dict]:
    """`# parts:` 是「这份谱有哪些 part」的声明，实际块是事实。两者不一致时
    渲染器与分谱抽取会各按各的走 —— 总谱少一行、分谱多一份。"""
    declared = [p.strip() for p in (doc.headers.get("parts") or "").split(",")
                if p.strip()]
    actual = [p.id for p in doc.parts]
    if not declared:
        return []
    out: list[dict] = []
    if declared != actual:
        only_declared = [p for p in declared if p not in actual]
        only_actual = [p for p in actual if p not in declared]
        bits = []
        if only_declared:
            bits.append(f"声明了但没有块：{','.join(only_declared)}")
        if only_actual:
            bits.append(f"有块但没声明：{','.join(only_actual)}")
        if not bits:
            bits.append("次序不同")
        out.append(_defect("parts_header_mismatch", SERIOUS, "# parts:",
                           "；".join(bits)))
    return out


def _order(doc: OScoreDoc) -> list[dict]:
    """编制次序是否符合总谱惯例。

    按**家族块**判，不是按 part 对判：一份 19 个 part 的谱里，弦乐与木管次序
    反了会牵涉几十个 part 对，每对报一次就是几十条噪音。按家族块报，每个逆序
    的家族对只报一次。

    同家族同乐器的多个 part（fl1 / fl2）相对次序任意 —— 那些没有惯例。
    """
    fams: list[str] = []
    for p in doc.parts:
        inst = p.inst
        if inst is None:
            continue
        if not fams or fams[-1] != inst.family:
            fams.append(inst.family)
    if len(fams) < 2:
        return []
    rank = {f: n for n, f in enumerate(I.FAMILIES)}
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for i in range(len(fams)):
        for j in range(i + 1, len(fams)):
            a, b = fams[i], fams[j]
            if a == b or (a, b) in seen:
                continue
            if rank.get(a, 99) > rank.get(b, 99):
                seen.add((a, b))
                out.append(_defect(
                    "order_mismatch", WARN, f"{a} / {b}",
                    f"{I.FAMILY_LABEL.get(a, a)}排在{I.FAMILY_LABEL.get(b, b)}之上，"
                    f"总谱惯例是{'、'.join(I.FAMILY_LABEL.get(f, f) for f in I.FAMILIES)}"))
    return out


# ---------------------------------------------------------------------------
# 乐器与音域
# ---------------------------------------------------------------------------

def _instruments(doc: OScoreDoc) -> list[dict]:
    out: list[dict] = []
    for p in doc.parts:
        if p.inst is None:
            hint = p.headers.get("instrument") or p.headers.get("name") or p.id
            out.append(_defect(
                "unknown_instrument", SERIOUS, p.id,
                f"认不出这是什么乐器（instrument={p.headers.get('instrument', '')!r}，"
                f"id={p.id!r}，name={hint!r}）：音域、移调、谱号都无从判断"))
    return out


def _transpose_missing(doc: OScoreDoc) -> list[dict]:
    """移调乐器没写 `# transpose:` 头。

    谱面文本一律实音，而实音 = 写谱 + 移调。头缺失时**实音未知**，音域判据
    无从判断 —— 语料里 379 条低音提琴「越界」就是这么来的：源谱没给移调信息，
    导入器按不移调导入，写谱 E2 就成了实音 E2。

    所以这里不猜，只把「这个 part 的实音未知」记下来，音域判据跳过它。
    头显式写了 `0,0`（C 调小号 / C 调单簧管）不算缺失 —— 那是事实。
    """
    out: list[dict] = []
    for p in doc.parts:
        inst = p.inst
        if inst is None or not inst.transposing:
            continue
        if (p.headers.get("transpose") or "").strip():
            continue
        out.append(_defect(
            "transpose_missing", WARN, p.id,
            f"{inst.name}是移调乐器（{inst.semitones:+d} 半音 / "
            f"{inst.steps:+d} 音级），但这份谱没写 # transpose: 头 —— "
            f"实音未知，音域与移调判据对它不适用"))
    return out


def _ranges(doc: OScoreDoc, skip: set[str] | None = None) -> list[dict]:
    """实音音域。谱面文本一律实音，所以直接拿谱面音高去比乐器表。

    **同一 part 同一音高只报一次**并带上次数 —— 否则一段 400 小节的谱里
    一个越界音会报 400 次，缺陷列表变成噪音，真正的问题反而被淹没。

    `skip` 是实音未知的 part（见 `_transpose_missing`），对它们不做判断。
    """
    skip = skip or set()
    out: list[dict] = []
    for p in doc.parts:
        inst = p.inst
        if inst is None or p.unpitched or p.id in skip:
            continue
        seen: dict[tuple[str, str], tuple[int, int]] = {}
        for ev in p.notes():
            for name in ev.pitches:
                midi = I.name_to_midi(name)
                if midi is None:
                    continue
                level = inst.range_level(midi)
                if level == "ok":
                    continue
                key = (level, name)
                if key in seen:
                    n, first = seen[key]
                    seen[key] = (n + 1, first)
                else:
                    seen[key] = (1, ev.measure)
        for (level, name), (count, first_bar) in sorted(seen.items()):
            midi = I.name_to_midi(name)
            code = "instrument_range_out" if level == "out" else "instrument_range_edge"
            out.append(_defect(
                code, CODES[code], p.id,
                f"{name}（实音 {I.midi_name(midi)}）"
                f"{'越出极限音域' if level == 'out' else '在舒适区之外'}，"
                f"{inst.name}的音域是 {inst.range_text()}；共 {count} 次，"
                f"首次出现在第 {first_bar + 1} 小节",
                bar=first_bar))
    return out


def _clefs(doc: OScoreDoc, *, limit: int = 4,
           share: Fraction = Fraction(1, 4),
           min_notes: int = 8) -> list[dict]:
    """谱号与实际音域是否相配。

    判据：某个 part 有超过 `share` 比例的音符要挂 ≥ `limit` 根加线。
    单个高音挂加线是正常的（长笛的高音区），**大片**音符挂加线说明该换谱号
    （中提琴用中音谱号、大提琴高音区用次中音谱号）。

    **必须用写谱音级算加线，不是实音**。谱面文本一律实音，而谱号决定的是音符
    画在五线上的位置 —— 短笛 `# clef: treble` + `# transpose: 12,7` 时，实音
    G6 画在 G5 的位置（上加一间，0 根加线）；拿实音 G6 去算会报 5 根加线，
    于是短笛的每一个正常音都被判成「该换谱号」。

    给建议时用同一套 `ledger_lines()` 试每个候选谱号，选加线总数最少的那个。
    `min_notes` 是最小样本量：一个 part 只写了两个音时，比例没有意义。
    """
    out: list[dict] = []
    for p in doc.parts:
        if p.unpitched:
            continue
        notes = p.notes()
        if len(notes) < min_notes:
            continue
        clef = p.clef
        if clef not in I.CLEF_BOTTOM_STEP:
            out.append(_defect(
                "clef_mismatch", WARN, p.id,
                f"谱号 {clef!r} 不在支持的谱号里（{'、'.join(sorted(I.CLEF_BOTTOM_STEP))}）"))
            continue
        semi, steps = _transpose_of(p)
        written = [s - steps for ev in notes for s in ev.steps()]
        if not written:
            continue
        led = [I.ledger_lines(clef, s) for s in written]
        heavy = sum(1 for n in led if n >= limit)
        if Fraction(heavy, len(led)) <= share:
            continue
        total = sum(led)
        best, best_total = clef, total
        for cand in ("treble", "bass", "alto", "tenor"):
            if cand == clef:
                continue
            t = sum(I.ledger_lines(cand, s) for s in written)
            if t < best_total:
                best, best_total = cand, t
        suggest = (f"；换成 {best} 谱号可把加线总数从 {total} 降到 {best_total}"
                   if best != clef else "")
        out.append(_defect(
            "clef_mismatch", WARN, p.id,
            f"{clef} 谱号下 {heavy}/{len(led)} 个音要挂 ≥{limit} 根加线"
            f"（加线总数 {total}）{suggest}"))
    return out


def _timeline(part: OPartScore) -> list[tuple[Fraction, Fraction, OEvent]]:
    """part 内每个事件的 [起, 止) 绝对时间（单位全音符）。

    **不能用小节号对齐**：管弦乐各 part 的小节数可能不同（导入时某个 part 少了
    几小节，或者合唱只在部分小节有词）。`audit_sem` 那层按 `ev.measure` 相等
    才比，在管弦乐上会漏掉跨 part 的错位比较。
    """
    t = Fraction(0)
    out: list[tuple[Fraction, Fraction, OEvent]] = []
    for ev in part.events:
        out.append((t, t + ev.dur, ev))
        t += ev.dur
    return out


_ACC_RE = re.compile(r"^([A-G])(##|bb|x|#|b)?")


def _acc_of(name: str) -> str:
    """音名里的升降号（没有就是空串）。"""
    m = _ACC_RE.match(name)
    return (m.group(2) or "") if m else ""


def _cross_part_relation(doc: OScoreDoc) -> list[dict]:
    """同一时刻，两个 part 对同一个音级给了两个答案（E♮ 与 E♯ 同时响）。

    谱面上它完全合法 —— 每个音单独看都对，所以几何审计抓不到它。钢琴上还是
    同一个键，所以靠耳朵也听不出来，只能靠读谱。

    只判**同时发声**：先 E♯ 后 E♮ 是半音进行，合法。同时响才是矛盾。

    比较的是**升降号**，不是整个音名：第一版写成「音名不同就报」，于是 vn1 的
    F5 与 vn2 的 F4（八度不同、升降号都是天然音）也报了出来 —— 语料里一报
    70 万条，判据直接失去意义。

    还要求**同一八度**：单簧管 F♯5 与大管 F3 相隔两个八度，是再正常不过的
    半音和声；只有同八度里的 E♮ 与 E♯ 才是「读谱的人无从分辨该按哪个」。

    按字母分桶 + 时间滑动窗口，而不是两两 part 全量比对 —— 19 个 part 各两千
    个事件时，全量比对是 6 亿次比较。
    """
    buckets: dict[str, list[tuple[Fraction, Fraction, str, str, int]]] = {}
    for p in doc.parts:
        if p.unpitched:
            continue
        for start, end, ev in _timeline(p):
            if ev.is_rest:
                continue
            for name in ev.pitches:
                buckets.setdefault(name[0] + name[-1], []).append(
                    (start, end, p.id, name, ev.measure))

    out: list[dict] = []
    seen: set[tuple[str, str, str, str]] = set()
    for letter, items in buckets.items():
        items.sort(key=lambda t: (t[0], t[2]))
        for i, (s1, e1, p1, n1, m1) in enumerate(items):
            for j in range(i + 1, len(items)):
                s2, e2, p2, n2, m2 = items[j]
                if s2 >= e1:
                    break                      # 之后都不会重叠了
                if p1 == p2 or _acc_of(n1) == _acc_of(n2):
                    continue
                if min(e1, e2) - max(s1, s2) <= 0:
                    continue
                if I.name_to_midi(n1) == I.name_to_midi(n2):
                    continue                   # 同音异名（E♯ = F），不是矛盾
                key = tuple(sorted((p1, n1, p2, n2)))
                if key in seen:
                    continue
                seen.add(key)
                out.append(_defect(
                    "cross_part_relation", WARN, f"{p1} / {p2}",
                    f"{p1} 的 {n1} 与 {p2} 的 {n2} 同时发声："
                    f"同一个 {letter[0]} 给了两个升降",
                    bar=m1))
    return out


def _unison_stats(doc: OScoreDoc) -> dict:
    """同度撞车统计 —— **只给事实，不报缺陷**。

    长笛与小提琴齐奏是再正常不过的配器，写成缺陷就成了噪音。但生成与训练需要
    知道「有多少个 part 在同一时刻奏同一个音」—— 全曲都是同度叠置说明配器
    单调，这个判断交给读统计的人，不在这里下结论。
    """
    hits: dict[tuple[Fraction, int], list[str]] = {}
    total = 0
    for p in doc.parts:
        if p.unpitched:
            continue
        for start, end, ev in _timeline(p):
            for name in ev.pitches:
                midi = I.name_to_midi(name)
                if midi is None:
                    continue
                total += 1
                hits.setdefault((start, midi), []).append(p.id)
    doubled = {k: v for k, v in hits.items() if len(v) > 1}
    worst = max((len(v) for v in doubled.values()), default=0)
    return {
        "pitchedNotes": total,
        "unisonMoments": len(doubled),
        "unisonShare": float(Fraction(len(doubled), total)) if total else 0.0,
        "maxPartsOnOnePitch": worst,
    }


# ---------------------------------------------------------------------------
# 移调正确性：端到端往返
# ---------------------------------------------------------------------------
#
# 审计层**不实现移调**。移调的事实源是 `instruments.to_sounding` / `to_written`，
# 渲染的事实源是 `render_orchestra._display_notes` —— 审计层要判的是这两条路径
# 合起来对不对：
#
#   总谱实音 n  →  渲染器画在分谱上的写谱音 d  →  演奏者按乐器移调吹出的 s
#                 （_display_notes）              （to_sounding）
#
# 要求 s 回到 n。`to_sounding` 是 `midi + semitones, step + steps`，
# `_display_notes` 走的是 `transpose(letter, octave, midi, -semi, -steps)` +
# `accidental_for` —— 两条不同的代码路径，所以方向写反、拼写丢失都会被这条
# 往返抓到，而审计层自己不需要存第二份移调表。

class _ProbeNote:
    """喂给 `_display_notes` 的最小音符（它只读这五个字段）。"""

    __slots__ = ("letter", "octave", "midi", "step", "acc")

    def __init__(self, name: str):
        m = _ACC_RE.match(name)
        if not m:
            raise ValueError(name)
        self.letter = m.group(1)
        self.acc = m.group(2) or ""
        self.octave = int(name[-1])
        self.step = I.step_of(self.letter, self.octave)
        self.midi = I.name_to_midi(name)
        if self.midi is None:
            raise ValueError(name)


def _acc_text(acc: int) -> str:
    return {0: "", 1: "#", -1: "b", 2: "##", -2: "bb"}.get(acc, str(acc))


def _written_notes(part: OPartScore) -> list[tuple[_ProbeNote, object]]:
    """这个 part 在**分谱**上实际画的写谱音。

    走渲染器自己的 `_display_notes`，不另写一套 —— 审计要验的正是它。
    """
    from . import render_orchestra as R

    semi, steps = _transpose_of(part)
    inst = part.inst
    pairs: list[tuple[_ProbeNote, object]] = []
    for ev in part.notes():
        for name in ev.pitches:
            try:
                probe = _ProbeNote(name)
            except ValueError:
                continue
            shown = R._display_notes([probe], inst, transposed=True,
                                     override=(semi, steps), override_set=True)
            if shown:
                pairs.append((probe, shown[0]))
    return pairs


def _transposition(doc: OScoreDoc) -> list[dict]:
    out: list[dict] = []
    for p in doc.parts:
        inst = p.inst
        if inst is None or p.unpitched:
            continue
        semi, steps = _transpose_of(p)
        if semi == 0 and steps == 0:
            continue
        # 逆运算必须用**这个 part 自己的**移调：圆号有 F 调 / 降 B 调 / 降 E 调
        # 多种变体，拿乐器表的 -7,-4 去反算写谱音，会把降 B 调圆号的每一个音
        # 都判成「回不到实音」。
        probe_inst = replace(inst, semitones=semi, steps=steps)
        bad_round: list[str] = []
        bad_spell: list[str] = []
        for probe, shown in _written_notes(p):
            # 1. 往返：演奏者按乐器移调吹出来的必须就是总谱写的那个音
            back_midi, back_step = probe_inst.to_sounding(shown.midi, shown.step)
            if (back_midi, back_step) != (probe.midi, probe.step):
                bad_round.append(
                    f"实音 {probe.letter}{probe.acc}{probe.octave} → 写谱 "
                    f"{shown.letter}{_acc_text(shown.acc)}{shown.octave}"
                    f" → 吹出来 {I.midi_name(back_midi)}")
                continue
            # 2. 拼写：写谱音的字母与升降号必须自洽
            want_acc = I.accidental_for(shown.step, shown.midi)
            if want_acc != shown.acc:
                bad_spell.append(
                    f"实音 {probe.letter}{probe.acc}{probe.octave} → 写谱 "
                    f"{shown.letter}{_acc_text(shown.acc)}{shown.octave}"
                    f"（应为 {shown.letter}{_acc_text(want_acc)}{shown.octave}）")
        if bad_round:
            out.append(_defect(
                "transpose_roundtrip", SERIOUS, p.id,
                f"{inst.name}分谱上的写谱音按乐器移调后回不到总谱实音"
                f"（移调 {semi:+d} 半音 / {steps:+d} 音级）；"
                f"共 {len(bad_round)} 处，例如 {bad_round[0]}"))
        if bad_spell:
            out.append(_defect(
                "transpose_spelling", SERIOUS, p.id,
                f"{inst.name}分谱上写谱音的字母与升降号不自洽"
                f"（{semi:+d} 半音 / {steps:+d} 音级）；"
                f"共 {len(bad_spell)} 处，例如 {bad_spell[0]}"))
    return out


def _key_signatures(doc: OScoreDoc) -> list[dict]:
    """分谱调号往返：写谱调号的主音必须是音乐会主音按同一音程移调的结果。

    分谱上画错调号，演奏者会按错误的调号理解音符 —— 而音符本身是对的，
    所以这条错在谱面上完全看不出来。`fifths_of` 第一版写成 `base + acc`，
    只对自然音主音成立：降 G 大调算成 C 大调，升 F 大调也算成 C 大调。

    调号有**两份事实源**：`engrave.MAJOR/MINOR_FIFTHS` 表与
    `instruments.fifths_of` 公式。这里两个都算一遍并互相比对 —— 表里查不到
    主音时 `parse_key` 会静默返回 0（C 大调），单看它的返回值发现不了。
    """
    from . import engrave

    fifths_raw = (doc.headers.get("key") or "").strip()
    if not fifths_raw:
        return []
    if not re.match(r"^[a-gA-G][#b]?", fifths_raw):
        return [_defect(
            "key_header_invalid", SERIOUS, "score",
            f"# key: {fifths_raw!r} 不是主音名 + 调式（会被当成 C 大调）")]
    concert_fifths, tonic, minor = engrave.parse_key_full(fifths_raw)
    acc = {"#": 1, "b": -1}.get(tonic[1:], 0)
    indep = I.fifths_of(tonic[0], acc, minor)
    if indep != concert_fifths:
        return [_defect(
            "key_header_invalid", SERIOUS, "score",
            f"# key: {fifths_raw!r} 解析成 {tonic}{'小调' if minor else '大调'}"
            f"（五度 {concert_fifths}），但按 instruments.fifths_of 独立算"
            f"是 {indep} —— 两份事实源不一致，或这个主音不在表里")]
    c_letter, c_acc = I.tonic_of(concert_fifths, minor)
    # `transpose()` 用 midi 推算八度进位，所以传进去的 midi 必须与 octave 自洽：
    # 第一版写成 `transpose(c_letter, 4, 0, ...)`（C4 的 midi 却是 0），
    # 判据激活后第一件事就是报出「主音应是 C-72」。
    c_midi = (4 + 1) * 12 + I.LETTER_SEMITONE[c_letter] + c_acc
    out: list[dict] = []
    for p in doc.parts:
        inst = p.inst
        if inst is None or p.unpitched:
            continue
        semi, steps = _transpose_of(p)
        if semi == 0 and steps == 0:
            continue
        w_letter, w_acc = I.tonic_of(
            I.written_fifths(concert_fifths, minor, semitones=semi, steps=steps),
            minor)
        want_letter, want_oct, want_midi = I.transpose(
            c_letter, 4, c_midi, -semi, -steps)
        # `accidental_for(step, midi)` 拿 midi 减该音级的自然音高来求升降号 ——
        # 传 0 会算出 -72 这种不可能的升降号。
        want_acc = I.accidental_for(I.step_of(want_letter, want_oct), want_midi)
        # 比**音高**而不是字母：移调结果可能超出五度圈（升 F 大调经降 B 调单簧管
        # 得 G♯ 大调），刻谱惯例是改写等音调号（降 A 大调）。按字母比会把正确的
        # 等音写法判成错。
        want_pc = (I.LETTER_SEMITONE[want_letter] + want_acc) % 12
        got_pc = (I.LETTER_SEMITONE[w_letter] + w_acc) % 12
        if want_pc != got_pc:
            out.append(_defect(
                "key_signature_roundtrip", SERIOUS, p.id,
                f"{inst.name}分谱调号的主音是 {w_letter}{_acc_text(w_acc)}，"
                f"但音乐会主音 {c_letter}{_acc_text(c_acc)} 按 {semi:+d} 半音 / "
                f"{steps:+d} 音级移调后应是 {want_letter}{_acc_text(want_acc)}"
                f"（或其等音）"))
    return out


def audit(text_or_doc: str | OScoreDoc, *, check_order: bool = True) -> dict:
    """`check_order=False` 用于审计**导入语料**：那里的排列是源谱事实，
    改它等于篡改；判「我们生成的谱有没有按惯例排」才需要它。"""
    doc = text_or_doc if isinstance(text_or_doc, OScoreDoc) else parse(text_or_doc)
    defects: list[dict] = []
    defects += _parts_header(doc)
    defects += _instruments(doc)
    defects += _transpose_header(doc)
    missing = _transpose_missing(doc)
    defects += missing
    defects += _ranges(doc, skip={d["where"] for d in missing})
    defects += _clefs(doc)
    defects += _cross_part_relation(doc)
    defects += _transposition(doc)
    defects += _key_signatures(doc)
    if check_order:
        defects += _order(doc)

    counts = {c: 0 for c in CODES}
    for d in defects:
        counts[d["code"]] = counts.get(d["code"], 0) + 1
    score = sum(WEIGHT[d["severity"]] for d in defects)
    return {
        "parts": len(doc.parts),
        "bars": doc.bars,
        "events": sum(len(p.events) for p in doc.parts),
        "defects": defects,
        "counts": counts,
        "score": score,
        "coverage": len(CODES),
        "stats": {"unison": _unison_stats(doc)},
    }


def audit_file(path: str | Path, **kw) -> dict:
    rep = audit(load(path), **kw)
    rep["file"] = str(path)
    return rep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="管弦乐语义审计")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-order", action="store_true",
                    help="不判编制次序（审计导入语料时用）")
    args = ap.parse_args(argv)

    reports = [audit_file(p, check_order=not args.no_order)
               for p in args.paths]
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
        return 0
    for rep in reports:
        print(f"{rep.get('file', '')}  part {rep['parts']}  小节 {rep['bars']}  "
              f"事件 {rep['events']}  缺陷 {len(rep['defects'])}  "
              f"扣分 {rep['score']}")
        for d in rep["defects"][:40]:
            where = f" [{d['where']}]" if d["where"] else ""
            print(f"   {d['severity']:8s} {d['code']}{where}  {d['detail']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
