"""管弦乐 / 交响曲的结构审计。

为什么不另写一套判据
--------------------
`structure.py` 的 18 条判据吃 `Context`，而 `Context.score` 要的形状是
`audit_sem.Score(headers, voices, bars)` —— 也就是「声部名 → 事件串」。
管弦乐的 part 正好填得进去。所以这里做的是**适配**，不是重写：
`OScoreDoc` 适配成 `Score`，18 条原样复用，只另加 4 条只有管弦乐才谈得上的
判据（编制 / 乐章调性弧 / 乐章篇幅 / 合唱）。

「判据算错对象」在这里的具体形态
--------------------------------
钢琴档位的 `density` 阈值是 1.5 事件/小节。40 个分谱的交响曲按这个阈值量，
永远通过 —— 一把量错对象的尺子会给出漂亮的零缺陷。阈值是**在语料上实测出来**
的（见 `_DENSITY_NOTE`），不是照搬。

`bass_by_bar(voice="lh")` 在管弦乐里落到 `ctx.voices[-1]`：总谱自上而下排列，
最后一个分谱正是最低声部（大提琴 / 低音提琴）。这是巧合但不是错 —— 判据要的是
「最低声部的低音骨架」，管弦乐里它确实在最后。

`motif_coverage` 取 `ctx.voices[0]`：管弦乐里那是长笛，不是主旋律声部。
本层的档位**一律不开** `motif_coverage` —— 与其给它一个假的主旋律声部，
不如不开。
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import audit_orch, audit_sem, forms
from . import instruments as I
from . import structure
from . import quality as _quality

HARD = structure.HARD
WARN = structure.WARN

# 密度阈值的来源：Klangwelt 语料里通过全部检查的 474 份管弦乐谱，
# 实测每小节事件数的中位数与分位数。写在这里是为了让下一个改阈值的人
# 知道它不是拍脑袋定的。
_DENSITY_NOTE = (
    "density 阈值由 structure_orch.calibrate_density() 在语料上实测得出；"
    "钢琴档位的 1.5 事件/小节对 40 个分谱的编制没有意义。"
)

# 四管编制：主乐器件数下限。变体乐器归入主乐器计数
# （3 长笛 + 1 短笛 = 四管；3 单簧管 + 1 低音单簧管 = 四管）。
_QUAD_MIN: dict[str, int] = {
    "flute": 4, "oboe": 4, "clarinet": 4, "bassoon": 4,
    "horn": 4, "trumpet": 4, "trombone": 3,
}
_VARIANT_OF: dict[str, str] = {
    "piccolo": "flute",
    "english-horn": "oboe",
    "eb-clarinet": "clarinet",
    "bass-clarinet": "clarinet",
    "contrabassoon": "bassoon",
    "bass-trombone": "trombone",
    "cimbasso": "trombone",
    "ophicleide": "tuba",
}
# 大型编制里不能缺的声部（每族至少一件）。
_REQUIRED: tuple[str, ...] = (
    "violin", "viola", "cello", "contrabass", "timpani", "tuba",
)

# 合唱声部的歌词键。`text=` 与 `lyr=` 等价。
# 歌词属性的**唯一事实源**：写入端（lyrics.py）与判定端（_chorus_forces）必须
# 用同一组键。原来这里只有 text/lyr/lyrics，而 lyrics.py 写的是 `lyric=`，
# 结果配了 2811 个字，审计仍报「四个声部都没有歌词」—— 交付物自己判不过自己。
_TEXT_KEYS = ("text", "lyr", "lyrics", "lyric")


@dataclass
class OrchContext(structure.Context):
    """`structure.Context` 加一个 `doc` —— 管弦乐判据要读 part 头（乐器、移调），
    而 `score.voices` 只留事件。"""

    doc: audit_orch.OScoreDoc | None = None
    _report: dict | None = None


def _orch_report(ctx: OrchContext) -> dict:
    """`audit_orch` 的结果缓存 —— `semantic` 与 `cross_relation` 都读它，
    不跑两遍。"""
    if ctx._report is None:
        ctx._report = audit_orch.audit(ctx.doc, check_order=False)
    return ctx._report


def _semantic(ctx: OrchContext) -> list[dict]:
    """管弦乐语义审计。

    **不能借用 `structure._semantic`**：那一条调的是 `audit_sem`，它的跨谱表
    判据是为钢琴大谱表设计的 —— 竖琴本来就写在两行谱表上，`staff=bass` 被判成
    「冗余的跨谱表」，语料里一报 16 万条。判据算错对象时给出的不是缺陷，是噪音。
    """
    if ctx.doc is None:
        return []
    cfg = ctx.spec.checks["semantic"]
    disabled = set(cfg.get("disabled", ()))
    out: list[dict] = []
    for d in _orch_report(ctx)["defects"]:
        if d["code"] in disabled or d["code"] == "cross_part_relation":
            continue
        level = HARD if d["severity"] == audit_orch.SERIOUS else WARN
        if cfg["level"] == WARN:
            level = WARN
        out.append(structure._defect("semantic." + d["code"], level,
                                     d.get("where", ""), d.get("detail", ""),
                                     d.get("bar")))
    return out


def _cross_relation(ctx: OrchContext) -> list[dict]:
    """跨 part 的交叉关系 —— 管弦乐里 `audit_sem` 的同声部交叉关系没有意义
    （一个 part 一条时间线），要看的是两个 part 对同一音级给了两个答案。"""
    if ctx.doc is None:
        return []
    return [structure._defect("cross_relation", WARN, d.get("where", ""),
                              d.get("detail", ""), d.get("bar"))
            for d in _orch_report(ctx)["defects"]
            if d["code"] == "cross_part_relation"]


def _principal(key: str) -> str:
    """变体乐器归入主乐器：piccolo → flute。"""
    return _VARIANT_OF.get(key, key)


def _instrument_counts(doc: audit_orch.OScoreDoc) -> Counter:
    out: Counter = Counter()
    for p in doc.parts:
        inst = p.inst
        if inst is not None:
            out[_principal(inst.key)] += 1
    return out


def _movements(ctx: OrchContext) -> list[tuple[str, int]]:
    """`# form:` 解析出的乐章段 → [(标签, 小节数)]。

    顶层档位的蓝图每段就是一个乐章，所以直接用 `ctx.sections`。
    """
    return [(n, b - a + 1) for n, a, b in ctx.sections]


# ---------------------------------------------------------------- 新判据

def _movement_forces(ctx: structure.Context) -> list[dict]:
    """每乐章实际发声声部数下限（小编制套曲的档口）。

    orchestral_forces 只看全曲声明了多少分谱——55 个 part 声部表全写上，
    单乐章只用 13 个也照样"合规"。套曲（节气八阕）每阕编制不同，须按
    **乐章**数实际发声的声部。缺声部的是事实，报 hard。
    """
    min_parts = int(ctx.spec.param("movement_forces", "min", 0) or 0)
    if min_parts <= 0 or not ctx.sections:
        return []
    out: list[dict] = []
    for n, a, b in ctx.sections:
        sounding: set[str] = set()
        for pid, evs in ctx.score.voices.items():
            for e in evs:
                if not e.is_rest and a <= e.measure <= b:
                    sounding.add(pid)
                    break
        if len(sounding) < min_parts:
            out.append(structure._defect(
                "movement_forces", structure.HARD, n,
                f"乐章 {n} 实际发声声部仅 {len(sounding)}（要 ≥{min_parts}）；"
                f"小编制套曲的每阕编制是契约，不是建议"))
    return out


def _orchestral_forces(ctx: OrchContext) -> list[dict]:
    """编制下限：分谱总数 + 四管 + 必备声部。

    只报事实：差哪一件、差几件。不判「这个编制好不好听」。
    """
    doc = ctx.doc
    if doc is None:
        return []
    out: list[dict] = []
    min_parts = ctx.spec.param("orchestral_forces", "min_parts", 0)
    if min_parts and len(doc.parts) < min_parts:
        out.append(structure._defect(
            "orchestral_forces", HARD, "编制",
            f"{len(doc.parts)} 个分谱，{ctx.spec.name} 要 ≥{min_parts}"))
    counts = _instrument_counts(doc)
    if ctx.spec.param("orchestral_forces", "quadruple", False):
        for key, want in _QUAD_MIN.items():
            got = counts.get(key, 0)
            if got < want:
                inst = I.get(key)
                name = inst.name if inst else key
                out.append(structure._defect(
                    "orchestral_forces", HARD, "编制",
                    f"{name} {got} 件，四管编制要 ≥{want} 件"
                    f"（变体乐器计入：短笛→长笛、英国管→双簧管、"
                    f"低音单簧管→单簧管、低音大管→大管、低音长号→长号）"))
    missing = [k for k in _REQUIRED if counts.get(k, 0) < 1]
    if missing:
        names = "、".join((I.get(k).name if I.get(k) else k) for k in missing)
        out.append(structure._defect(
            "orchestral_forces", HARD, "编制", f"缺少声部：{names}"))
    return out


def _movement_tonal_arc(ctx: OrchContext) -> list[dict]:
    """乐章级调性弧：四个乐章不能同调，末乐章回主调。

    读 `# movement-keys: I=C major, II=Bb major, III=G minor, IV=C major`。
    没写这个头就**不判** —— 没有事实的地方不下判定，也不猜。
    """
    raw = (ctx.score.headers.get("movement-keys") or "").strip()
    if not raw:
        return []
    pairs: list[tuple[str, str]] = []
    for item in re.split(r"[,;]", raw):
        item = item.strip()
        if not item:
            continue
        # `I=C major` 与 `I: C major` 两种写法都认 —— 头是自己定的格式，
        # 只认一种会让「写错分隔符」与「没写」分不开。
        m = re.match(r"^([^=:]+)[=:](.*)$", item)
        if not m:
            continue
        pairs.append((m.group(1).strip(), m.group(2).strip()))
    if len(pairs) < 2:
        return [structure._defect(
            "movement_tonal_arc", HARD, "谱面头",
            f"# movement-keys: 只认出 {len(pairs)} 个乐章"
            f"（写法：I=C major, II=Bb major）")]
    out: list[dict] = []
    norm = [(_tonic_of(k), _is_minor(k)) for _l, k in pairs]
    max_same = ctx.spec.param("movement_tonal_arc", "max_same_key", 0)
    if max_same:
        for (pc, minor), n in Counter(norm).items():
            if n > max_same:
                key = pairs[norm.index((pc, minor))][1]
                out.append(structure._defect(
                    "movement_tonal_arc", HARD, "乐章",
                    f"{key} 在 {n} 个乐章里出现，超过上限 {max_same}；"
                    f"四个乐章同调不是交响曲，是把一个乐章拉长四遍"))
    if ctx.spec.param("movement_tonal_arc", "require_return", False):
        if norm[0] != norm[-1]:
            out.append(structure._defect(
                "movement_tonal_arc", HARD, "乐章",
                f"末乐章是 {pairs[-1][1]}，第一乐章是 {pairs[0][1]}；"
                f"终曲应回主调"))
    return out


def _movement_balance(ctx: OrchContext) -> list[dict]:
    """乐章篇幅：末乐章最长（马勒式终曲的形态要求）。"""
    moves = _movements(ctx)
    if len(moves) < 2:
        return [structure._defect(
            "movement_balance", HARD, "谱面头",
            "声明了乐章篇幅判据，但 # form: 里认不出两个以上的乐章段")]
    out: list[dict] = []
    if ctx.spec.param("movement_balance", "finale_is_longest", False):
        last_label, last_bars = moves[-1]
        longest = max(moves, key=lambda t: t[1])
        if longest[0] != last_label:
            out.append(structure._defect(
                "movement_balance", HARD, "乐章",
                f"最长的乐章是 {longest[0]}（{longest[1]} 小节），"
                f"不是末乐章 {last_label}（{last_bars} 小节）"))
    return out


def _chorus_forces(ctx: OrchContext) -> list[dict]:
    """合唱终曲：SATB 四声部齐全且带歌词。

    「合唱终曲」不是把乐队谱加个声部名就算的 —— 没有歌词的合唱声部
    在谱面上就是一件没人知道唱什么的乐器。
    """
    doc = ctx.doc
    if doc is None:
        return []
    out: list[dict] = []
    vocal = [p for p in doc.parts if (p.inst is not None and p.inst.family == "voice")]
    min_sections = ctx.spec.param("chorus_forces", "min_sections", 0)
    if min_sections and len(vocal) < min_sections:
        out.append(structure._defect(
            "chorus_forces", HARD, "合唱",
            f"人声声部 {len(vocal)} 个，{ctx.spec.name} 要 ≥{min_sections} 个"
            f"（SATB 四部）"))
    if ctx.spec.param("chorus_forces", "require_text", False):
        for p in vocal:
            has_text = any(any(k in e.keys for k in _TEXT_KEYS)
                           for e in p.events)
            if not has_text:
                inst = p.inst
                out.append(structure._defect(
                    "chorus_forces", HARD, p.id,
                    f"{inst.name if inst else p.id} 整个声部没有歌词"
                    f"（{' / '.join(_TEXT_KEYS)}=）"))
    return out


CHECKS: dict[str, Callable[[structure.Context], list[dict]]] = {
    **structure.CHECKS,
    # 语义与交叉关系、编制职责板（见 _semantic 的 docstring）
    "semantic": _semantic,
    "cross_relation": _cross_relation,
    "orchestral_forces": _orchestral_forces,
    "movement_forces": _movement_forces,
    "movement_tonal_arc": _movement_tonal_arc,
    "movement_balance": _movement_balance,
    "chorus_forces": _chorus_forces,
    # 作品级质量判据（v5→v7 创作评审教训的制度化，见 quality.py；全 WARN 级）
    **_quality.CHECKS,
}


# ---------------------------------------------------------------- 调号辅助

_TONIC_RE = re.compile(r"^([A-Ga-g])([#b]?)")
_MINOR_RE = re.compile(r"(minor|min|小调)", re.IGNORECASE)


def _tonic_of(key: str) -> int:
    m = _TONIC_RE.match(str(key or "").strip())
    if not m:
        return -1
    base = I.LETTER_SEMITONE[m.group(1).upper()]
    return (base + {"#": 1, "b": -1}.get(m.group(2), 0)) % 12


def _is_minor(key: str) -> bool:
    return _MINOR_RE.search(str(key or "")) is not None


# ---------------------------------------------------------------- 上下文

def build_context(text: str, res: forms.Resolution | None = None) -> OrchContext:
    doc = audit_orch.parse(text)
    # `audit_sem.Score` 的形状就是「声部名 → 事件串」+ 头 + 小节数，管弦乐的
    # part 直接填得进去 —— 18 条判据因此可以原样复用。
    score = audit_sem.Score(headers=doc.headers,
                            voices={p.id: p.events for p in doc.parts},
                            bars=doc.bars)
    res = res or resolve_for(text)
    plan = res.spec.sections(score.bars) if res.strict else []
    sections = [(n, a, b) for n, a, b in score.form]
    by_bar: dict[int, list] = {}
    for evs in score.voices.values():
        for e in evs:
            by_bar.setdefault(e.measure, []).append(e)
    return OrchContext(text, score, res, plan, sections, by_bar, doc=doc)


def resolve_for(text: str) -> forms.Resolution:
    doc = audit_orch.parse(text)
    return forms.resolve(headers=doc.headers, bars=doc.bars,
                         voices=tuple(p.id for p in doc.parts))


def audit(text_or_path: str | Path, *, spec: str | None = None) -> dict:
    raw = text_or_path
    looks_like_path = isinstance(raw, Path) or (
        isinstance(raw, str) and "\n" not in raw and len(raw) < 240)
    if looks_like_path:
        p = Path(raw)
        if p.is_file():
            raw = p.read_text(encoding="utf-8")
    text = raw if isinstance(raw, str) else str(raw)
    if spec:
        res = forms.Resolution(forms.get(spec), True,
                               (f"命令行强制指定档位：{spec}",))
    else:
        res = resolve_for(text)
    ctx = build_context(text, res)
    s = res.spec

    defects: list[dict] = []
    advisories: list[dict] = []
    structure.run_checks(ctx, res, CHECKS, defects, advisories)

    hard = sum(1 for d in defects if d["level"] == HARD)
    warn = len(defects) - hard
    by_code = Counter(d["code"].split(".")[0] for d in defects)
    return {
        "ok": hard == 0,
        "hard": hard, "warn": warn,
        "score": hard * structure.WEIGHT[HARD] + warn * structure.WEIGHT[WARN],
        "spec": s.key, "name": s.name,
        "explicit": res.explicit, "strict": res.strict,
        "axes": {"scale": s.scale, "genre": s.genre,
                 "style": s.style, "medium": s.medium},
        "bars": ctx.bars, "events": ctx.events,
        "parts": len(ctx.doc.parts) if ctx.doc else 0,
        "voices": list(ctx.voices),
        "enabled": s.enabled(),
        "blueprint": [p.as_dict() for p in ctx.plan],
        "byCode": dict(by_code),
        "defects": defects,
        "advisories": advisories,
        "reasons": list(res.reasons),
    }


def calibrate_density(paths: list[Path]) -> dict:
    """在语料上实测每小节事件数，给档位的 density 阈值提供依据。

    阈值不拍脑袋：钢琴档位的 1.5 事件/小节对 40 个分谱的编制没有意义。
    """
    rows: list[float] = []
    for p in paths:
        doc = audit_orch.load(p)
        if doc.bars <= 0:
            continue
        rows.append(sum(len(x.events) for x in doc.parts) / doc.bars)
    if not rows:
        return {"n": 0}
    rows.sort()
    n = len(rows)
    return {
        "n": n,
        "min": rows[0],
        "p10": rows[n // 10],
        "p25": rows[n // 4],
        "median": rows[n // 2],
        "p75": rows[(3 * n) // 4],
        "p90": rows[(9 * n) // 10],
        "max": rows[-1],
        "note": _DENSITY_NOTE,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="管弦乐 / 交响曲结构审计")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--spec", help="强制指定档位 key")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    reports = [audit(p, spec=args.spec) for p in args.paths]
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
        return 0
    for r, p in zip(reports, args.paths):
        print(f"[{'通过' if r['ok'] else '不通过'}] {p}")
        print(f"    档位 {r['spec']}（{r['name']}）  "
              f"{r['parts']} 分谱 / {r['bars']} 小节 / {r['events']} 事件  "
              f"hard {r['hard']} warn {r['warn']}")
        for d in r["defects"][:20]:
            print(f"      {d['level']:5s} {d['code']:22s} [{d['where']}] "
                  f"{d['detail'][:110]}")
    return 0 if all(r["ok"] for r in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
