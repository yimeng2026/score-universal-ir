"""管弦乐骨架-填充管线：全局层 → 逐 part 逐块填充 → 审计 → 修复。

为什么不能用 `skeleton.py`
--------------------------
`skeleton.py` 是钢琴的：它按 `# voice: rh/lh` 两个声部分块，拼接时也只认
这两个声部。管弦乐有 40 个 part，每个 part 有自己的谱头（乐器、谱号、移调），
而且**同一个 part 的块必须接在同一个 part 后面**，不是「rh 块1 → lh 块1 →
rh 块2」这种交错。

更要紧的是：钢琴的两个声部可以各自写各自的，跨声部一致性靠乐理校验兜底；
管弦乐 40 个 part 如果各自写各自的，**同一小节的时值根本对不上** ——
小提琴写了 4 拍，圆号写了 3 拍，合起来不是总谱。而这种错在谱面上完全看不出来，
要等到排练才炸。

所以本模块的核心承诺是：
    **跨 part 的时值对齐由代码保证，不由模型保证。**

具体做法：每一块先由代码生成「每个 part 在这 8 小节里的**时值网格**」
（每小节几拍、几个事件位），模型只能在这个网格上填音高与时值；填完之后
由 `conform()` 把时值强行拉回网格。模型可以写错音高，写不错小节数。

五步
----
1. `plan()`      全局层：乐章 → 段落 → 8 小节块，每块带调性、和声骨架、配器计划
2. `grid()`      代码生成时值网格（不经过模型）
3. `fill()`      逐 part 逐块填音高（模型或规则起草器）
4. `conform()`   把填出来的时值拉回网格 —— 跨 part 对齐的硬保证
5. `audit()`     三层审计判决；不过则进修复循环

不变式
------
* 任何 part 的任何一小节，时值总和恒等于拍号（由 `conform` 保证，`tests` 断言）。
* 模型输出**永不直接进总谱**：必先过 `conform` 再过审计。
* 审计是唯一裁判。模型、规则起草器、LLM 提案方都只是「写」，不「判」。
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Callable, Iterable, Sequence

from . import audit_orch
from . import durations
from . import instruments as I
from . import tokenizer_orch as T


# ---------------------------------------------------------------------------
# 配器计划
# ---------------------------------------------------------------------------

@dataclass
class PartPlan:
    """一个 part 在全曲里的角色。"""

    id: str
    instrument: str
    family: str = ""
    role: str = "tutti"          # melody / harmony / bass / pad / color / tutti
    tacet_ranges: list[tuple[int, int]] = field(default_factory=list)

    def active(self, lo: int, hi: int) -> bool:
        """这一块里这个 part 要不要写。全休止的块不必浪费一次生成。"""
        for a, b in self.tacet_ranges:
            if lo < b and a < hi:
                return False
        return True


@dataclass
class Block:
    """8 小节一块。"""

    index: int
    movement: int
    section: str
    start_bar: int
    end_bar: int               # 不含
    key: str
    time: str
    chords: list[str] = field(default_factory=list)
    texture: str = ""
    active: list[str] = field(default_factory=list)   # 这一块要写的 part id
    # 块在本段落里的位置（不含小节号）。力度曲线、加厚曲线、句法位置都要用
    # 「段内相对位置」，只有绝对小节号是算不出来的 —— 段落起点各不相同。
    section_bars: int = 0          # 所在段落共多少小节
    section_offset: int = 0        # 本块首小节在段落内的偏移

    @property
    def progress(self) -> float:
        """块首在段落内的相对位置 0..1（段落未知时为 0）。"""
        if self.section_bars <= 0:
            return 0.0
        p = self.section_offset / self.section_bars
        return 0.0 if p < 0 else 1.0 if p > 1 else p

    @property
    def bars(self) -> int:
        return self.end_bar - self.start_bar

    def to_dict(self) -> dict:
        return {"index": self.index, "movement": self.movement, "section": self.section,
                "startBar": self.start_bar, "endBar": self.end_bar, "key": self.key,
                "time": self.time, "chords": self.chords, "texture": self.texture,
                "active": self.active, "sectionBars": self.section_bars,
                "sectionOffset": self.section_offset}


@dataclass
class Plan:
    title: str = ""
    composer: str = ""
    parts: list[PartPlan] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)
    # 顶层曲式：[(段名, 小节数)] 与档位名。写进谱面的 `# form:` / `# form-spec:`，
    # `structure_orch._blueprint` 才有东西可核对。不写的话判据只能报
    # 「声明了 form-spec 却没有写 form」—— 计划层明明有曲式，谱面却没写出来。
    form_sections: list[tuple[str, int]] = field(default_factory=list)
    form_spec: str = ""
    # 逐乐章布局：[(index, label, start_bar, key, time, tempo)]。供导出层写逐乐章
    # 调号/速度（治"全谱一个调号、无速度记号"）。缺省空 = 旧行为（只有全局 key/time）。
    movement_meta: list[tuple] = field(default_factory=list)

    @property
    def bars(self) -> int:
        return max((b.end_bar for b in self.blocks), default=0)

    def to_dict(self) -> dict:
        return {"title": self.title, "composer": self.composer, "bars": self.bars,
                "parts": [p.__dict__ for p in self.parts],
                "blocks": [b.to_dict() for b in self.blocks],
                "formSections": [list(x) for x in self.form_sections],
                "formSpec": self.form_spec}


# ---------------------------------------------------------------------------
# 时值网格：跨 part 对齐的硬保证
# ---------------------------------------------------------------------------

def beats_of(time_sig: str) -> Fraction:
    """拍号 → 每小节多少个四分音符。写错拍号退回 4/4。"""
    try:
        num, den = str(time_sig).split("/", 1)
        return Fraction(int(num)) * 4 / int(den)
    except (ValueError, ZeroDivisionError):
        return Fraction(4)


def grid_for(time_sig: str, density: str = "normal") -> list[Fraction]:
    """一个小节的事件位时值表。全 part 共用同一张表 —— 这就是对齐的来源。

    `density` 决定一格里放几个事件位：
      sparse  整小节一个音（长音 / 铺底）
      normal  四分音符网格
      dense   八分音符网格
      rapid   十六分音符网格

    为什么网格由代码给而不是让模型自己写时值：40 个 part 各自写时值，
    同一小节必然对不齐。网格是**唯一**的时值来源，模型只决定「这一格放哪个音」。
    """
    total = beats_of(time_sig)
    step = {"sparse": Fraction(1), "normal": Fraction(1, 2),
            "dense": Fraction(1, 4), "rapid": Fraction(1, 8)}.get(density, Fraction(1, 2))
    out: list[Fraction] = []
    left = total
    while left > 0:
        d = step if step <= left else left
        out.append(d)
        left -= d
    return out


def conform(part_text: str, grid: list[Fraction], bars: int,
            part_id: str = "", dynamics: list[str] | None = None,
            expr: dict | None = None) -> str:
    """把模型填出来的 part 文本**强行拉回网格**。

    这是本模块最重要的一条保证：不管模型写了什么，出来的谱面每小节时值总和
    恒等于拍号。做法是**按事件位重建**：读模型给了哪些音，按网格的时值重新
    分配，音高按顺序取，模型多写的音丢掉（记进 `dropped`），少写的补休止。

    为什么不「信任」模型写的时值：模型写的时值之和可能不等于拍号，
    也可能这一小节写了 5 个事件而别的 part 写了 4 个 —— 两种情况都会让总谱
    无法演奏，而谱面上看不出来。

    `dynamics`（可选，长度 = bars）是代码按曲式算出的力度轮廓
    （见 work_plan.dynamics_for），附加到每小节第 0 个事件上。

    `expr`（可选）是句法/演奏法/发卡线，字段：
      slur_bars  int   每几小节一句连音线（0=不连线），连到句内发声事件
      accent     bool  每小节第一个发声事件加重音
      staccato   bool  所有发声事件加跳音（重音优先于跳音）
      hairpin    str   "cresc"/"dim"，块首发声起、块末发声收
    只落在**发声事件**上（休止不画这些记号）。这些也都由代码算，唯一事实源。
    """
    events = _parse_events(part_text)
    n_slots = len(grid)

    def head_at(b: int, i: int) -> str:
        got = events[b] if b < len(events) else []
        if i < len(got):
            pitches = got[i]
            return "+".join(pitches) if pitches else "R"
        return "R"

    # —— 句法/演奏法/发卡线：先算每个位置的附加串 ——
    marks: dict[tuple[int, int], list[str]] = {}
    if expr:
        slur_bars = int(expr.get("slur_bars") or 0)
        accent = bool(expr.get("accent"))
        staccato = bool(expr.get("staccato"))
        hairpin = str(expr.get("hairpin") or "").strip()
        sounding = {b: [i for i in range(n_slots) if head_at(b, i) != "R"]
                    for b in range(bars)}
        all_sounding = [(b, i) for b in range(bars) for i in sounding[b]]
        for b in range(bars):
            first = sounding[b][0] if sounding[b] else -1
            for i in range(n_slots):
                if head_at(b, i) == "R":
                    continue
                if accent and i == first:
                    marks.setdefault((b, i), []).append("artic=accent")
                elif staccato:
                    marks.setdefault((b, i), []).append("artic=staccato")
        if slur_bars > 0:
            for b0 in range(0, bars, slur_bars):
                seg = [(b, i) for b in range(b0, min(b0 + slur_bars, bars))
                       for i in sounding[b]]
                if len(seg) >= 2:
                    marks.setdefault(seg[0], []).append("slurStart=true")
                    marks.setdefault(seg[-1], []).append("slurEnd=true")
        if hairpin and all_sounding:
            tok = "cresc=true" if hairpin == "cresc" else "dim=true"
            marks.setdefault(all_sounding[0], []).append(tok)
            marks.setdefault(all_sounding[-1], []).append("hairpinEnd=true")

    lines: list[str] = []
    dropped = 0
    for b in range(bars):
        got = events[b] if b < len(events) else []
        dyn = (dynamics[b] if dynamics is not None and b < len(dynamics) else "") or ""
        # 先按格收集，再合并延音：`~` 不另起事件，而是把前一个音的时值加上这一格。
        # 这样时值总和仍然恒等于拍号（每格都被消耗掉），但谱面上是真的长音 ——
        # 一律写死成网格时值的话，所有「持续和弦」都会变成敲一下就静音的八分音符。
        built: list[list] = []          # [head, dur, suffix]
        for i, d in enumerate(grid):
            head = head_at(b, i)
            suffix = ""
            if i == 0 and dyn:
                suffix += f" dyn={dyn}"
            for tok in marks.get((b, i), []):
                suffix += f" {tok}"
            if head == HOLD and built and built[-1][0] != "R":
                built[-1][1] = built[-1][1] + d
                built[-1][2] = str(built[-1][2]) + suffix    # 记号归到被延长的那个音
                continue
            if head == HOLD:                                  # 前面没有可延长的音
                built.append(["R", d, suffix])
                continue
            built.append([head, d, suffix])
        # 相邻休止合成一个。整小节静音若写成 8 个八分休止，谱面是一排小方块，
        # 既难读，也让版面权重虚高（每格都算一个"事件"）。单声部 part 的整小节
        # 休止本来就该是一个全休止符。
        merged: list[list] = []
        for item in built:
            if item[0] == "R" and merged and merged[-1][0] == "R":
                merged[-1][1] = merged[-1][1] + item[1]
                merged[-1][2] = str(merged[-1][2]) + item[2]
                continue
            merged.append(item)
        built = merged
        for head, dur, suffix in built:
            lines.append(f"{head} d={_fmt(dur)}{suffix}")
        if len(got) > n_slots:
            dropped += len(got) - n_slots
        lines.append("|")
    return "\n".join(lines) + "\n"


def _fmt(d: Fraction) -> str:
    """网格时值（**拍**）→ 谱面 `d=` 的取值（**音符时值**）。

    网格按拍算（四分音符 = 1），谱面按音符时值写（全音符 = 1）。两套口径
    相差 4 倍，这里是唯一换算点 —— 少了这一步，2000 小节会被解析器当成
    7103 个"小节"，版面一塌糊涂而所有判据照旧通过。见 `scoreir/durations.py`。
    """
    return durations.fmt(durations.to_note_value(d))


_NOTE = re.compile(r"^[A-G][#b]{0,2}\d$")
HOLD = "~"          # 延音记号：这一格不另起音，把前一个音延长


def _parse_events(text: str) -> list[list[list[str]]]:
    """模型输出 → 每小节一个事件列表，每个事件是音高列表（或 [HOLD]）。"""
    bars: list[list[list[str]]] = []
    cur: list[list[str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line == "|":
            bars.append(cur)
            cur = []
            continue
        toks = line.split()
        pitches: list[str] = []
        for t in toks:
            if "=" in t:
                continue
            for p in t.split("+"):
                if p == HOLD:
                    pitches.append(HOLD)
                elif _NOTE.match(p):
                    pitches.append(p)
        cur.append(pitches)
    if cur:
        bars.append(cur)
    return bars


# ---------------------------------------------------------------------------
# 起草器（drafters）
# ---------------------------------------------------------------------------

Drafter = Callable[[Block, PartPlan, list[Fraction]], str]


def rest_drafter(block: Block, part: PartPlan, grid: list[Fraction]) -> str:
    """全休止。用于「这一块这个 part 不响」与测试基线。

    走 `conform("")` 而不是自己按格写：一拍一个 `R d=1/8` 的写法在谱面上是
    一排八分休止符，读者要数格子才知道是"整小节不响"；合并成一个全休止符
    才是常规写法。时值换算也就只有 conform 一处，不会两套口径分叉。
    """
    return conform("", grid, block.bars, part.id)


def pedal_drafter(block: Block, part: PartPlan, grid: list[Fraction]) -> str:
    """持续音：每小节第一个格放和弦音，其余休止。

    铺底声部（圆号、大管、中提琴）的最低成本写法。它不「好听」，
    但它**合法** —— 而合法是修复循环能收敛的前提。
    """
    out = []
    for b in range(block.bars):
        ch = block.chords[b] if b < len(block.chords) else ""
        pitch = _chord_root(ch, part)
        for i, d in enumerate(grid):
            # 持续音 = 第一格起音、其余格延音（`~`），conform 会合并成一个长音。
            # 写成「音 + 一串休止」的话，谱面上是响一下就没声了。
            head = pitch if (i == 0 and pitch) else HOLD
            out.append(f"{head} d={_fmt(d)}")
        out.append("|")
    return "\n".join(out) + "\n"


def _chord_root(chord: str, part: PartPlan) -> str:
    """和弦名 → 该 part 音域内的一个音。取不到返回空串（调用方写休止）。

    八度从**乐器音域的中点**往外找，而不是固定从 4 开始试：固定从 4 开始，
    低音提琴（实音 E1–C5）会拿到 D3 之类的音 —— 在 bass 谱号下挂 4 根加线，
    `clef_mismatch` 判据每次都报。中点起找则各乐器都落在自己的舒适区。
    """
    if not chord or chord in ("R", "?"):
        return ""
    m = re.match(r"^([A-G][#b]?)", chord)
    if not m:
        return ""
    inst = I.BY_KEY.get(part.instrument)
    if inst is None:
        return ""
    name = m.group(1)
    mid = (inst.low + inst.high) // 2
    # 在音域内枚举全部八度，取**最接近音域中点**的那个。
    best = ""
    best_d = None
    for octave in range(0, 9):
        cand = f"{name}{octave}"
        midi = I.name_to_midi(cand)
        if midi is None or not (inst.low <= midi <= inst.high):
            continue
        d = abs(midi - mid)
        if best_d is None or d < best_d:
            best, best_d = cand, d
    return best


def make_model_drafter(model, vocab: T.Vocab, *, max_new: int = 900,
                       temperature: float = 0.9, top_k: int = 40) -> Drafter:
    """把自回归模型包成起草器。

    模型只负责「这一格放什么音」；时值由 `conform` 重建，所以模型的时值预测
    错了也不会破坏对齐 —— 这正是把时值从模型手里拿走的原因。
    """
    forbid = tuple(vocab.index[t] for t in (T.PAD, T.BOS) if t in vocab.index)

    def draft(block: Block, part: PartPlan, grid: list[Fraction]) -> str:
        import torch
        prompt = (
            f"# task: orchestrate\n"
            f"# key: {block.key}\n# time: {block.time}\n"
            f"# bars: {block.bars}\n"
            f"# chords: {' '.join(block.chords)}\n"
            f"# part: {part.id}\n# instrument: {part.instrument}\n"
        )
        ids = T.tokenize(prompt, vocab)
        x = torch.tensor([ids], dtype=torch.long)
        out = model.generate(x, max_new=max_new, temperature=temperature,
                             top_k=top_k, stop_id=vocab.index[T.EOS], forbid=forbid)
        return T.detokenize(out[0].tolist()[len(ids):], vocab)

    return draft


# ---------------------------------------------------------------------------
# 组装
# ---------------------------------------------------------------------------

def render_score(plan: Plan, fills: dict[str, dict[int, str]]) -> str:
    """把各 part 各块的文本拼成一份总谱文本。

    顺序按 `plan.parts`（也就是乐器表的编制次序），不是按 part id 的字母序 ——
    总谱次序是审计判据 `order_mismatch` 的对象，拼接时就得按它来。
    """
    lines = [f"# title: {plan.title}", f"# composer: {plan.composer}",
             f"# parts: {','.join(p.id for p in plan.parts)}"]
    if plan.form_spec:
        lines.append(f"# form-spec: {plan.form_spec}")
    if plan.form_sections:
        # 段名必须与档位蓝图的 label 逐字一致（`I.Sonata` 这种），
        # `_blueprint` 是按名字逐段比对的。
        lines.append("# form: " + "-".join(f"{n}({c})" for n, c in plan.form_sections))
    if plan.blocks:
        lines.append(f"# key: {plan.blocks[0].key}")
        lines.append(f"# time: {plan.blocks[0].time}")
    if plan.movement_meta:
        # 逐乐章调号/拍号/速度：导出层据此换调号、写速度术语（治"全谱一个调号、无速度"）。
        rows = ";".join(
            f"{mi}|{label}|{key}|{time}|{tempo}|{start}"
            for mi, label, start, key, time, tempo in plan.movement_meta)
        lines.append(f"# movements: {rows}")
    for p in plan.parts:
        inst = I.BY_KEY.get(p.instrument)
        lines.append(f"# part: {p.id}")
        lines.append(f"# instrument: {p.instrument}")
        if inst is not None:
            lines.append(f"# name: {inst.name}")
            lines.append(f"# clef: {inst.clef}")
            if inst.semitones or inst.steps:
                lines.append(f"# transpose: {inst.semitones},{inst.steps}")
            if inst.unpitched:
                lines.append("# unpitched: 1")
        got = fills.get(p.id, {})
        for b in plan.blocks:
            text = got.get(b.index)
            if text is None:
                # 这个 part 在这一块不响。**必须写整小节休止，不能写空串** ——
                # 写空串会让这个 part 比全曲少几小节，后面所有事件的小节索引跟着
                # 错位。实测：女高音在第二乐章不写，判据拿「第 428 小节」去查她的
                # 事件，查到的是第三乐章的音，于是报了 63 条假 cross_part_relation
                # （单簧管的 A♭ 与女高音的 A「同时发声」—— 她们根本不在同一小节）。
                text = rest_drafter(b, p, grid_for(b.time, b.texture or "normal"))
            lines.append(text)
    return "\n".join(lines) + "\n"


def build(plan: Plan, drafter: Drafter, *,
          densities: dict[int, str] | None = None) -> tuple[str, dict]:
    """按计划生成整份总谱。返回 (谱面文本, 账)。

    账里记下每块每 part 的来源与丢弃事件数 —— 出问题时能定位到哪一块，
    而不是只看到「审计报了 300 条」。
    """
    densities = densities or {}
    fills: dict[str, dict[int, str]] = {}
    ledger: list[dict] = []
    for b in plan.blocks:
        dens = densities.get(b.index, b.texture or "normal")
        grid = grid_for(b.time, dens)
        for p in plan.parts:
            if p.id not in b.active:
                continue
            raw = drafter(b, p, grid)
            text = conform(raw, grid, b.bars, p.id)
            fills.setdefault(p.id, {})[b.index] = text
            ledger.append({"block": b.index, "part": p.id, "bars": b.bars,
                           "density": dens, "slots": len(grid),
                           "rawChars": len(raw)})
    return render_score(plan, fills), {"ledger": ledger}


# ---------------------------------------------------------------------------
# 审计与修复
# ---------------------------------------------------------------------------

def judge(text: str, *, spec: str | None = None) -> dict:
    """三层审计判决。返回统一形状的字典。

    审计是唯一裁判，所以这里只调审计，不做任何「看起来还行就放过」的判断。
    """
    sem = audit_orch.audit(text)
    out = {"semantic": sem, "defects": list(sem.get("defects", []))}
    try:
        from . import structure_orch
        st = structure_orch.audit(text, spec=spec)
        out["structure"] = st
        out["defects"] += list(st.get("defects", []))
    except Exception as exc:
        out["structure"] = {"error": f"{type(exc).__name__}: {exc}"}
    return out


def repair(plan: Plan, text: str, report: dict, *, max_rounds: int = 4,
           drafter: Drafter | None = None, spec: str | None = None) -> tuple[str, dict]:
    """修复循环：按缺陷类型定向修，而不是「重来一次」。

    定向修的理由很实际：越音域是音高问题，重写整块只会得到另一批越音域；
    编制次序是拼接顺序问题，重写音符一个字都改不了。所以每类缺陷对应一个
    确定性的修法，修完重新判决。
    """
    cur = text
    rep = report
    history: list[dict] = []
    for rnd in range(max_rounds):
        defects = rep.get("defects", [])
        if not defects:
            break
        codes = {d.get("code") for d in defects}
        fixed = 0
        if "instrument_range_out" in codes:
            cur, n = _fix_range(cur)
            fixed += n
        if "order_mismatch" in codes:
            cur, n = _fix_order(cur)
            fixed += n
        history.append({"round": rnd + 1, "codes": sorted(codes), "fixed": fixed})
        if not fixed:
            break
        # 重判必须用**同一个档位**：换个档位重判，等于让修复循环把谱面
        # 改成另一个档位的形状，而初始判决用的是第一个档位。
        rep = judge(cur, spec=spec)
    return cur, {"rounds": history, "final": rep}


def _fix_range(text: str) -> tuple[str, int]:
    """把越音域的音移到该乐器音域内最近的音。

    这是**确定性修复**，不是重写：把音高按八度折回音域内。折回而不是删掉，
    是因为删掉会让那个小节少一个事件，时值就不守恒了。
    """
    doc = audit_orch.parse(text)
    n = 0
    lines = text.splitlines()
    # 逐 part 重建：按 part 分段处理，保留原行的其余属性
    out: list[str] = []
    cur_inst = None
    for line in lines:
        s = line.strip()
        if s.startswith("# part:"):
            cur_inst = None
            out.append(line)
            continue
        if s.startswith("# instrument:"):
            key = s.split(":", 1)[1].strip()
            cur_inst = I.BY_KEY.get(key) or I.resolve("", key)
            out.append(line)
            continue
        if not s or s.startswith("#") or s == "|":
            out.append(line)
            continue
        toks = s.split()
        changed = False
        for i, t in enumerate(toks):
            if "=" in t or t == "R":
                continue
            for j, p in enumerate(t.split("+")):
                if not _NOTE.match(p) or cur_inst is None:
                    continue
                m = I.name_to_midi(p)
                if m is None:
                    continue
                lo, hi = cur_inst.low, cur_inst.high
                while m < lo:
                    m += 12
                    changed = True
                while m > hi:
                    m -= 12
                    changed = True
                if changed:
                    new = I.midi_name(m)
                    toks[i] = toks[i].replace(p, new, 1) if "+" not in t else \
                        "+".join(new if q == p else q for q in t.split("+"))
                    n += 1
        out.append(" ".join(toks) if changed else line)
    return "\n".join(out) + "\n", n


def _fix_order(text: str) -> tuple[str, int]:
    """按乐器表的编制次序重排 part 块。"""
    doc = audit_orch.parse(text)
    if not doc.parts:
        return text, 0
    order = {p.id: (p.inst.order if p.inst else 999) for p in doc.parts}
    want = sorted(doc.parts, key=lambda p: (order[p.id], p.id))
    if [p.id for p in want] == [p.id for p in doc.parts]:
        return text, 0
    head: list[str] = []
    blocks: dict[str, list[str]] = {p.id: [] for p in doc.parts}
    cur = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# part:"):
            cur = s.split(":", 1)[1].strip()
            continue
        if cur is None:
            head.append(line)
            continue
        blocks.setdefault(cur, []).append(line)
    out = list(head)
    for p in want:
        out.append(f"# part: {p.id}")
        out.extend(blocks.get(p.id, []))
    return "\n".join(out) + "\n", 1


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("plan", help="计划 JSON（Plan.to_dict 的形状）")
    ap.add_argument("-o", "--out", default="artifacts/orch_gen.txt")
    ap.add_argument("--drafter", default="pedal",
                    choices=["rest", "pedal"])
    args = ap.parse_args(argv)
    plan = _load_plan(Path(args.plan))
    d = rest_drafter if args.drafter == "rest" else pedal_drafter
    text, ledger = build(plan, d)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text, encoding="utf-8")
    rep = judge(text)
    print(json.dumps({"bars": plan.bars, "defects": len(rep["defects"]),
                      "out": args.out}, ensure_ascii=False))
    return 0


def _load_plan(path: Path) -> Plan:
    d = json.loads(path.read_text(encoding="utf-8"))
    plan = Plan(title=d.get("title", ""), composer=d.get("composer", ""))
    for p in d.get("parts", []):
        plan.parts.append(PartPlan(**p))
    for b in d.get("blocks", []):
        plan.blocks.append(Block(index=b["index"], movement=b.get("movement", 1),
                                 section=b.get("section", ""),
                                 start_bar=b["startBar"], end_bar=b["endBar"],
                                 key=b.get("key", "C major"), time=b.get("time", "4/4"),
                                 chords=b.get("chords", []), texture=b.get("texture", ""),
                                 active=b.get("active", []),
                                 section_bars=b.get("sectionBars", 0),
                                 section_offset=b.get("sectionOffset", 0)))
    return plan


if __name__ == "__main__":
    raise SystemExit(main())
