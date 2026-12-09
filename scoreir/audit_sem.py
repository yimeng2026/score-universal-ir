"""语义审计：判的是**乐谱的意思**，不是像素。

为什么必须有这一层
------------------
`audit.py` 只看交付的 SVG，能数出「两个符头咬在一起」「弧线穿过小节号」这类几何
缺陷。但它判不了下面这些，因为它们根本不是几何问题：

  * 一条圆滑线跨过了换气点 —— 你在同一个位置同时要求「呼吸」和「不许断」。
  * 连音线的两端之间隔着一个休止 —— 连音线要求声音不断，休止要求声音断。
  * 渐强线推到最后没有落点 —— 强弱变化必须落到一个记号上，否则演奏者只能猜。
  * 同一个小节写了两次同样的力度 —— 不是错，但谱面噪音。

这些错都能渲染出**完全合法**的 SVG：每个乐句、每条弧线的坐标都没问题，只是含义
自相矛盾。几何判据给它们全部零分，所以提模型来改也没有意义 —— 模型说什么都对，
判定器验不了。这一层就是补那个判定器。

设计约束
--------
1. **只读谱面文本**，不读渲染结果。语义的真相在数据里，不在像素里。
2. **判据必须能从文本里客观判定**，不能引入「好不好听」。所以这里没有一条检查
   涉及和声色彩或旋律走向 —— 那些没有判定器，硬凑代理指标只会让系统学会刷分。
3. **每条判据都要有能触发它的样本**（tests/test_audit_sem.py 的 FIXTURES）。
   没有样本的判据等于没有判据：它永远报零，看起来像「没问题」。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import crossstaff, pedal_ornament as po

SERIOUS = "serious"
WARN = "warn"
WEIGHT = {SERIOUS: 10, WARN: 1}

# 语义判据全集。和 audit.CODES 一样，这张表是「测量覆盖」的分母，写死，不从结果推。
CODES: dict[str, str] = {
    "tie_across_rest": SERIOUS,      # 连音线中间隔着休止
    "tie_wrong_pitch": SERIOUS,      # 连音线两端不是同一个音高
    "tie_dangling": SERIOUS,         # 连音线找不到另一端（写了 tie 却没人接）
    "slur_single_note": SERIOUS,     # 圆滑线只盖住一个音
    "slur_on_rest": SERIOUS,         # 圆滑线两端落在休止上（画得出来，但没有意义）
    "slur_across_phrase": WARN,      # 圆滑线跨过换气点
    "slur_across_section": WARN,     # 圆滑线跨过段落边界
    "hairpin_without_target": WARN,  # 渐强/渐弱没有落点
    "hairpin_inverted": WARN,        # 渐强却以降得更低收尾（方向与记号相反）
    "dynamic_repeat": WARN,          # 连续两次写同样的力度
    "phrase_missing": WARN,          # 段落结束处没有换气点
    "cross_relation": WARN,          # 两声部对同一个音级给了两个答案（E♮ 与 E♯ 同时响）
    "pedal_invalid": SERIOUS,        # 未知的踏板动作（down / up / change 之外）
    "pedal_unmatched": SERIOUS,      # 抬踏板 / 换踏板时并没有踩着
    "pedal_dangling": SERIOUS,       # 全曲结束踏板还踩着，演奏者不知道何时松
    "pedal_repeat": WARN,            # 连着两次踩下，中间没有抬起
    "ornament_unknown": SERIOUS,     # 未知装饰音 / 倚音缺音高 / 写了不该有的音高
    "ornament_on_rest": SERIOUS,     # 装饰音挂在休止上，没有可依附的主音
    "grace_same_pitch": WARN,        # 倚音与主音同名，没有产生新的音级
    "staff_invalid": SERIOUS,        # staff= 写了 treble / bass 之外的值
    "crossstaff_redundant": WARN,    # staff= 指向本行谱表，跨了个寂寞
    "crossstaff_excess": SERIOUS,    # 跨过去要挂更多加线：越跨越远
}

_FALSE = {"0", "false", "no", "off", "none", "-"}
_NOTE = re.compile(r"^[A-G][#b]?\d$")
_DYN_ORDER = {"ppp": 0, "pp": 1, "p": 2, "mp": 3, "mf": 4, "f": 5, "ff": 6, "fff": 7}


def _flag(value) -> bool:
    if value is None:
        return True
    return str(value).strip().lower() not in _FALSE


def _truthy(analysis: dict, *keys: str) -> bool:
    return any(k in analysis and _flag(analysis.get(k)) for k in keys)


@dataclass
class Event:
    """一个时间点上的所有音（和弦算一个事件）。"""

    pitches: list[str] = field(default_factory=list)
    dur: float = 0.0
    keys: dict[str, str] = field(default_factory=dict)
    measure: int = 0
    voice: str = ""
    index: int = 0                 # 该声部内的全局下标

    @property
    def is_rest(self) -> bool:
        return not self.pitches

    def flag(self, *names: str) -> bool:
        return _truthy(self.keys, *names)

    @property
    def dyn(self) -> str:
        return str(self.keys.get("dyn") or "").strip()

    def __str__(self) -> str:
        base = "+".join(self.pitches) if self.pitches else "R"
        return f"{self.voice}#{self.index}(m{self.measure + 1}) {base}"


@dataclass
class Score:
    headers: dict[str, str]
    voices: dict[str, list[Event]]
    bars: int

    @property
    def form(self) -> list[tuple[str, int, int]]:
        """曲式 → [(段名, 起始小节 0 起, 结束小节 0 起)]。

        例：`Intro(8)-A(8)-Coda(12)` → [("Intro",0,7),("A",8,15),("Coda",16,27)]。
        拼不出来就返回空表，依赖它的判据自动跳过 —— 不能因为曲式没写就乱报。
        """
        raw = (self.headers.get("form") or "").strip()
        if not raw:
            return []
        out: list[tuple[str, int, int]] = []
        cur = 0
        # 段名里允许数字（D1 / D2 / Dev2 都是正常写法）。原来的 `[A-Za-z]+` 遇到
        # `D1(24)` 匹配不上就整段跳过，于是它后面每个段落的起止小节全部前移 42 小节
        # ——「A'' 在第 126 小节结束」这种报错，判据没错，是解析器把谱面读错了。
        # `theory.py` 的解析器一直允许数字，两边用的是同一个字符串，必须同一套规则。
        # 段名还要允许 `.`：顶层交响曲档位的蓝图段名就是 `I.Sonata` / `IV.Finale`
        # 这种「罗马数字.曲式」写法。不允许 `.` 的话整份谱的曲式解析成空表，
        # blueprint 判据只能报「没有写 # form」，而真正的原因在解析器。
        for name, count in re.findall(
                r"([A-Za-z\u4e00-\u9fff][A-Za-z0-9.\u4e00-\u9fff']*)\s*\(\s*(\d+)\s*\)", raw):
            n = int(count)
            out.append((name, cur, cur + n - 1))
            cur += n
        return out


def parse(text: str) -> Score:
    """把谱面文本读成「每声部一串事件」。

    只认这个格式实际用到的语法：`# key: value` 头、`# voice: name` 切声部、`|` 收小节、
    事件里 `音高+PITCH d=时值 记号=值`。刻意不复用 IR 解析器 —— 那一层会把字面压成
    节点，而语义判据要的正是**字面里写了什么**。
    """
    headers: dict[str, str] = {}
    voices: dict[str, list[Event]] = {}
    voice = ""
    bar = 0                 # 小节计数**每个声部各算各的**：谱面文本里两个声部都从 0 数起，
    bars = 0                # 用全局计数会让第二声部的小节号整体偏移，所有按小节判的判据全错
    counters: dict[str, int] = {}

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
            if k == "voice":
                bars = max(bars, bar)      # 换声部前先结算上一个声部的小节数
                voice = v
                bar = 0
                voices.setdefault(voice, [])
                counters.setdefault(voice, 0)
            else:
                headers[k] = v
            continue
        if line == "|":
            bar += 1
            continue

        pitches, keys, dur = [], {}, 0.0
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                keys[k.strip()] = v.strip()
            elif _NOTE.match(tok):
                pitches.append(tok)
            elif tok.split("+") and all(_NOTE.match(p) for p in tok.split("+")):
                pitches.extend(tok.split("+"))
        d = keys.get("d") or ""
        if "/" in d:
            try:
                num, den = d.split("/", 1)
                dur = float(num) / float(den)
            except ValueError:
                dur = 0.0
        elif d:
            # `d=1` 是**整全音符**（四拍），不是「没写时值」。原来只认分数形式，
            # 遇到整数就把时长留成 0.0，于是 `_timeline` 里这些事件没有长度，
            # 所有按「同时发声」判的判据（交叉关系、连音线跨休止）在柱式和弦谱上
            # 集体空转 —— 报出来的零缺陷是假的。语料里 block-chords 等就是 d=1。
            try:
                dur = float(d)
            except ValueError:
                dur = 0.0
        if not voice:
            voices.setdefault("", [])
            counters.setdefault("", 0)
            voice = ""
        ev = Event(pitches=pitches, dur=dur, keys=keys, measure=bar, voice=voice,
                   index=counters[voice])
        counters[voice] += 1
        voices[voice].append(ev)

    return Score(headers=headers, voices=voices, bars=max(bars, bar))


def load(path: str | Path) -> Score:
    return parse(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ 判据


def _defect(code: str, sev: str, where: str, detail: str, bar: int | None = None) -> dict:
    return {"code": code, "severity": sev, "where": where, "detail": detail,
            "measure": (bar + 1) if isinstance(bar, int) else None,
            "weight": WEIGHT[sev]}


def _tie(score: Score) -> list[dict]:
    """连音线：两端必须是**紧邻**的同一个音。

    连音线的定义是「同一个音延续，中间不许重新发音」。所以中间隔了任何东西 ——
    休止、别的音 —— 它就不是连音线了。渲染器画得出来（它按同音高找远端），
    但那是画错了意思。
    """
    out: list[dict] = []
    for voice, evs in score.voices.items():
        for i, ev in enumerate(evs):
            if not ev.flag("tie"):
                continue
            if ev.is_rest or not ev.pitches:
                continue
            nxt = evs[i + 1] if i + 1 < len(evs) else None
            if nxt is None:
                out.append(_defect("tie_dangling", SERIOUS, str(ev),
                                   f"{'/'.join(ev.pitches)} 写了 tie，但这是声部最后一个事件",
                                   ev.measure))
                continue
            if nxt.is_rest:
                out.append(_defect("tie_across_rest", SERIOUS, str(ev),
                                   f"连音线后面紧跟休止（{ev.measure + 1} 小节），声音必须断开",
                                   ev.measure))
                continue
            shared = set(ev.pitches) & set(nxt.pitches)
            # 增和弦式的「部分重合」也算：A4+C5 tie 到 C5+E5，C5 是连的，A4 不是
            missing = set(ev.pitches) - set(nxt.pitches)
            if not shared:
                out.append(_defect("tie_wrong_pitch", SERIOUS, str(ev),
                                   f"连音线连到 {'/'.join(nxt.pitches) or 'R'}，没有共同音高",
                                   ev.measure))
            elif missing:
                out.append(_defect("tie_wrong_pitch", SERIOUS, str(ev),
                                   f"连音线里 {'/'.join(sorted(missing))} 没有延续（另一端只有 "
                                   f"{'/'.join(nxt.pitches)}）", ev.measure))
    return out


def _phrase_points(score: Score) -> dict[str, set[int]]:
    """每个声部里的换气点事件下标。"""
    out: dict[str, set[int]] = {}
    for voice, evs in score.voices.items():
        out[voice] = {e.index for e in evs if e.flag("phrase", "phraseBoundary")}
    return out


def _sections(score: Score) -> list[tuple[int, str]]:
    """段落边界所在小节（0 起）与段名。"""
    return [(b, name) for name, _a, b in score.form]


def _slur(score: Score) -> list[dict]:
    """圆滑线：不能只盖一个音，不能跨换气点，不能跨段落。"""
    out: list[dict] = []
    phrases = _phrase_points(score)
    sections = dict(_sections(score))
    for voice, evs in score.voices.items():
        stack: list[Event] = []
        for ev in evs:
            if ev.flag("slurStart"):
                stack.append(ev)
            if ev.flag("slurEnd") and stack:
                start = stack.pop()
                if start.is_rest or ev.is_rest:
                    out.append(_defect("slur_on_rest", SERIOUS, str(start),
                                       f"圆滑线两端有休止（{start.measure + 1}→{ev.measure + 1} 小节）",
                                       start.measure))
                    continue
                if start.index == ev.index:
                    out.append(_defect("slur_single_note", SERIOUS, str(start),
                                       "圆滑线起止在同一个音上（画不出意义）", start.measure))
                    continue
                # 严格在内才算跨过：句子在换气点上**结束**是对的，越过它才矛盾
                inside = [p for p in phrases.get(voice, ()) if start.index < p < ev.index]
                if inside:
                    out.append(_defect("slur_across_phrase", WARN, str(start),
                                       f"圆滑线 {start.measure + 1}–{ev.measure + 1} 小节跨过换气点",
                                       start.measure))
                crossed = [m for m in sections if start.measure < m < ev.measure]
                if crossed:
                    out.append(_defect("slur_across_section", WARN, str(start),
                                       f"圆滑线跨过段落边界（第 {crossed[0] + 1} 小节是"
                                       f"「{sections[crossed[0]]}」的结束）", start.measure))
        for leftover in stack:
            out.append(_defect("slur_single_note", SERIOUS, str(leftover),
                               "slurStart 没有配对的 slurEnd，被视为单音弧", leftover.measure))
    return out


def _hairpins(score: Score) -> list[dict]:
    """发卡线：必须落到一个力度记号上，且方向不能反。"""
    out: list[dict] = []
    for voice, evs in score.voices.items():
        open_at: tuple[Event, str] | None = None
        for ev in evs:
            if ev.flag("cresc", "crescendo"):
                open_at = (ev, "cresc")
            elif ev.flag("dim", "decresc", "diminuendo"):
                open_at = (ev, "dim")
            if open_at and ev.flag("hairpinEnd", "hairpinClose"):
                start, kind = open_at
                open_at = None
                before = _last_dyn(evs, start.index)
                # 落点优先看发卡线**尖端那一小节**：力度记号通常就写在收尾的音上。
                # 只看之后会把下一段的新力度当成这条渐强的终点。
                after = _dyn_at_bar(evs, ev.measure) or _next_dyn(evs, ev.index, within=1)
                if not after:          # 空串和 None 一个意思：没找到落点
                    out.append(_defect("hairpin_without_target", WARN, str(start),
                                       f"{kind} 线 {start.measure + 1}–{ev.measure + 1} 小节"
                                       "结束处没有力度记号", start.measure))
                    continue
                if before and after:
                    b, a = _DYN_ORDER.get(before, 3), _DYN_ORDER.get(after, 3)
                    if (kind == "cresc" and a <= b) or (kind == "dim" and a >= b):
                        out.append(_defect("hairpin_inverted", WARN, str(start),
                                           f"{kind} 线从 {before} 收到 {after}，与记号方向相反",
                                           start.measure))
        if open_at:
            out.append(_defect("hairpin_without_target", WARN, str(open_at[0]),
                               f"{open_at[1]} 线一直没结束（缺 hairpinEnd）",
                               open_at[0].measure))
    return out


def _last_dyn(evs: list[Event], upto: int) -> str:
    for e in reversed(evs[:upto + 1]):
        if e.dyn:
            return e.dyn
    return ""


def _dyn_at_bar(evs: list[Event], bar: int) -> str:
    """发卡线收尾那一小节里写的力度（取最后一个）。"""
    hit = ""
    for e in evs:
        if e.measure == bar and e.dyn:
            hit = e.dyn
    return hit


def _next_dyn(evs: list[Event], after: int, *, within: int | None = None) -> str:
    """发卡线的落点：从结束事件往后找。

    `within` 是小节数上限 —— 发卡线必须在它结束的地方（或紧接着）落到一个力度上。
    不限距离地往后找，就会把几十小节之后的 `p` 当成这条渐强的终点，
    于是「从 f 渐强到 p」，报出一个没人看得懂的错。
    """
    if after >= len(evs):
        return ""
    limit = None if within is None else evs[after].measure + within
    for e in evs[after:]:
        if limit is not None and e.measure > limit:
            return ""
        if e.dyn:
            return e.dyn
    return ""


def _dynamics(score: Score) -> list[dict]:
    """同一个力度连写两次，是噪音不是信息。"""
    out: list[dict] = []
    for voice, evs in score.voices.items():
        last = ""
        last_ev: Event | None = None
        for ev in evs:
            if not ev.dyn:
                continue
            if ev.dyn == last and last_ev is not None and 0 < ev.measure - last_ev.measure <= 1:
                out.append(_defect("dynamic_repeat", WARN, str(ev),
                                   f"{ev.measure + 1} 小节又写了一次 {ev.dyn}"
                                   f"（上一次在 {last_ev.measure + 1} 小节）", ev.measure))
            last, last_ev = ev.dyn, ev
    return out


def _phrases(score: Score) -> list[dict]:
    """段落结束处应当有换气点。

    只在谱面**已经使用**换气记号时才判：一条 `phrase=true` 都没有，说明作者不打算
    标呼吸，这时候报「缺换气」只是把我的习惯强加给别人。
    """
    out: list[dict] = []
    sections = score.form
    if not sections:
        return out
    marked = any(e.flag("phrase", "phraseBoundary")
                 for evs in score.voices.values() for e in evs)
    if not marked:
        return out
    for name, _start, end in sections:
        # 换气点是**音乐**的属性，不是某个声部的属性：钢琴谱里呼吸标在旋律那一行，
        # 左手照样要跟着换气。逐声部要求"每个声部都有自己的记号"会把整首伴奏判成错。
        tail = [e for evs in score.voices.values()
                for e in evs if e.measure == end and not e.is_rest]
        if not tail:
            continue
        if not any(e.flag("phrase", "phraseBoundary") for e in tail):
            out.append(_defect("phrase_missing", WARN, str(tail[0]),
                               f"「{name}」在第 {end + 1} 小节结束，但没有换气点", end))
    return out


_PITCH = re.compile(r"^([A-G])([#b]?)(-?\d)$")


def _timeline(evs: list[Event]) -> list[tuple[float, float, Event]]:
    """声部内每个事件的 [起, 止) 时间（单位：全音符）。"""
    t, out = 0.0, []
    for e in evs:
        out.append((t, t + float(e.dur), e))
        t += float(e.dur)
    return out


def _cross_relation(score: Score) -> list[dict]:
    """同一时刻，两个声部把同一个音名写成了不同的升降号。

    这不是「同音异名」（那只是拼写风格），而是**两个声部对同一个音级给了两个
    答案**：左手 E♯、右手 E♮，同时按下去是小二度/增八度。在谱面上它完全合法
    —— 每个音单独看都对，所以 `audit`（看像素）和以前每一条判据都抓不到它。

    《长庚》初稿里有 26 处：旋律按自然小调写成 E，而属七的三音是 E♯。这个错
    靠耳朵听不出来（钢琴上是一个键），只能靠读谱。所以它必须是一条判据。

    只判**同时发声**（时间上真有重叠）：先 E♯ 后 E♮ 是半音进行，合法；同时响
    才是矛盾。降为警告是因为倚音、经过音偶尔故意这么写，但它在本项目里一律修掉。
    """
    out: list[dict] = []
    voices = list(score.voices.items())
    for i in range(len(voices)):
        for j in range(i + 1, len(voices)):
            (va, ea), (vb, eb) = voices[i], voices[j]
            ta, tb = _timeline(ea), _timeline(eb)
            # 先按小节分桶，避免两千个事件两两相撞
            for s1, e1, ev1 in ta:
                if ev1.is_rest:
                    continue
                for s2, e2, ev2 in tb:
                    if ev2.is_rest or ev2.measure != ev1.measure:
                        continue
                    if min(e1, e2) - max(s1, s2) <= 1e-9:
                        continue
                    for p1 in ev1.pitches:
                        m1 = _PITCH.match(p1)
                        if not m1:
                            continue
                        for p2 in ev2.pitches:
                            m2 = _PITCH.match(p2)
                            if not m2 or m1.group(1) != m2.group(1):
                                continue
                            if m1.group(2) == m2.group(2):
                                continue
                            out.append(_defect(
                                "cross_relation", WARN, str(ev1),
                                f"{va} 的 {p1} 与 {vb} 的 {p2} 同时发声："
                                f"同一个 {m1.group(1)} 给了两个升降",
                                ev1.measure))
    return out


_PEDAL_SEVERITY = {
    po.CODE_PEDAL_INVALID: SERIOUS,
    po.CODE_PEDAL_UNMATCHED: SERIOUS,
    po.CODE_PEDAL_DANGLING: SERIOUS,
    po.CODE_PEDAL_REPEAT: WARN,
    po.CODE_ORNAMENT_UNKNOWN: SERIOUS,
    po.CODE_ORNAMENT_ON_REST: SERIOUS,
    po.CODE_GRACE_SAME_PITCH: WARN,
}


def _pedal_ornament(score: Score) -> list[dict]:
    """踏板是**整曲一条时间线**，装饰音依附单个音符。

    踏板不分声部：写在 rh 还是 lh 上都作用于同一架钢琴，所以要把所有声部里带
    `ped=` 的事件按 (小节, 声部内时刻) 排成一条线，再判配对。分声部各自判会
    得到「左手从没踩过、右手从没抬过」这种假缺陷。

    「用了就得对，没用不扣分」：谱面一个 `ped=` 都没写时这条判据静默跳过，
    这样新加的尺子不会把四部已交付的旧作品一夜之间全判红。
    """
    out: list[dict] = []
    marks: list[tuple[int, float, str, Event, str]] = []
    for voice, evs in score.voices.items():
        t = 0.0
        for e in evs:
            raw_ped, raw_orn = e.keys.get("ped"), e.keys.get("orn")
            for code, detail in po.validate_event(e.pitches, raw_ped, raw_orn):
                out.append(_defect(code, _PEDAL_SEVERITY[code], str(e), detail, e.measure))
            action, _err = po.parse_pedal(raw_ped)
            if action:
                marks.append((e.measure, t, voice, e, action))
            t += float(e.dur)

    marks.sort(key=lambda m: (m[0], m[1], m[2]))
    down: Event | None = None
    for measure, _t, _voice, e, action in marks:
        if action == "down":
            if down is not None:
                out.append(_defect("pedal_repeat", WARN, str(e),
                                   f"第 {down.measure + 1} 小节踩下后没有抬起，"
                                   "这里又踩了一次", measure))
            down = e
        elif action == "up":
            if down is None:
                out.append(_defect("pedal_unmatched", SERIOUS, str(e),
                                   "抬踏板时并没有踩着", measure))
            else:
                down = None
        elif action == "change":
            if down is None:
                out.append(_defect("pedal_unmatched", SERIOUS, str(e),
                                   "换踏板（抬 + 立即踩）时并没有踩着", measure))
            else:
                down = None
            down = e                     # 同一点立刻重踩
    if down is not None:
        out.append(_defect("pedal_dangling", SERIOUS, str(down),
                           f"第 {down.measure + 1} 小节踩下后全曲再没抬起",
                           down.measure))
    return out


def _step_of(pitch: str) -> int:
    """音名 → 音级（八度 * 7 + 字母序），只用于比较"离谱表多远"。"""
    m = _PITCH.match(str(pitch))
    if not m:
        return 0
    return int(m.group(3)) * 7 + crossstaff.LETTER_STEP.get(m.group(1), 0)


def _cross_staff(score: Score) -> list[dict]:
    """跨谱表：**跨得对不对**，只判已经写了 `staff=` 的事件。

    这里的判据只有一条是真正的音乐判断：**跨过去要挂的加线不能比留在本行更多**。
    跨谱表的唯一理由是「那个音在本行离得太远」，如果跨过去反而更远，这一跨就是
    把音符推到了更难读的地方 —— 钢琴上一个音写在哪儿是能算出来的，不需要审美。

    其余两条是「写了但没意义」：`staff=` 的值不合法（渲染器会静默忽略），
    以及 `staff=` 指向的正是本行谱表（跨了个寂寞）。后一条降为警告 ——
    它不影响读谱，只说明写谱的人以为自己在做一件没做的事。

    「用了才判」同样适用：没写 `staff=` 的谱一个都不进这条判据，
    四部已交付的旧作品因此不会因为新增了跨谱表能力而被重判。
    """
    out: list[dict] = []
    order = list(score.voices)
    for voice, evs in score.voices.items():
        home = crossstaff.voice_clef(voice, order)
        for e in evs:
            raw = e.keys.get("staff")
            if raw is None or not str(raw).strip():
                continue
            target, err = crossstaff.parse_staff(raw)
            if err:
                out.append(_defect("staff_invalid", SERIOUS, str(e), err, e.measure))
                continue
            if target == home:
                out.append(_defect(
                    "crossstaff_redundant", WARN, str(e),
                    f"{voice} 本来就写在 {home} 谱表上，staff={target} 没有产生跨谱表",
                    e.measure))
                continue
            if not e.pitches:
                # 休止符跨谱表是纯排版手段（把休止让给另一只手），没有加线可算
                continue
            steps = [_step_of(p) for p in e.pitches]
            need_target = max(crossstaff.ledger_count(s, target) for s in steps)
            need_home = max(crossstaff.ledger_count(s, home) for s in steps)
            if need_target > need_home:
                out.append(_defect(
                    "crossstaff_excess", SERIOUS, str(e),
                    f"跨到 {target} 谱表要挂 {need_target} 根加线，留在 {home} 只要 "
                    f"{need_home} 根 —— 越跨越远", e.measure))
    return out


CHECKS = (_tie, _slur, _hairpins, _dynamics, _phrases, _cross_relation,
          _pedal_ornament, _cross_staff)


def audit(text_or_score: str | Score) -> dict:
    score = text_or_score if isinstance(text_or_score, Score) else parse(text_or_score)
    defects: list[dict] = []
    for check in CHECKS:
        defects += check(score)

    by_code: dict[str, int] = {code: 0 for code in CODES}
    serious = warn = 0
    for d in defects:
        by_code[d["code"]] = by_code.get(d["code"], 0) + 1
        if d["severity"] == SERIOUS:
            serious += 1
        else:
            warn += 1
    events = sum(len(v) for v in score.voices.values())
    return {
        "ok": serious == 0,
        "serious": serious,
        "warn": warn,
        "score": serious * WEIGHT[SERIOUS] + warn * WEIGHT[WARN],
        "byCode": by_code,
        "defects": defects,
        "bars": score.bars,
        "events": events,
        "voices": {k: len(v) for k, v in score.voices.items()},
        "form": [name for name, _a, _b in score.form],
    }


def audit_file(path: str | Path) -> dict:
    return audit(load(path))


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="语义审计：连音线 / 圆滑线 / 发卡线 / 换气点")
    ap.add_argument("scores", nargs="+")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    import json
    report = []
    for path in args.scores:
        res = audit_file(path)
        report.append({"path": path, **res})
        if args.json:
            continue
        name = Path(path).name
        flag = "OK  " if res["ok"] else "硬缺陷"
        print(f"{flag} {name}  {res['bars']} 小节 / {res['events']} 事件 · "
              f"硬缺陷 {res['serious']} · 警告 {res['warn']}")
        hits = {k: v for k, v in res["byCode"].items() if v}
        if hits:
            print("      " + " · ".join(f"{k}×{v}" for k, v in hits.items()))
        if args.verbose:
            for d in res["defects"]:
                print(f"   - [{d['severity']}] {d['code']}: {d['detail']}")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(r["ok"] for r in report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
