"""微表情层（expression layer）：把谱面上的演奏提示变成可计算的数据。

文档 v2.4 的要求是两层：
  * 视觉层 —— 圆滑线（Slur）、连音线（Tie）、渐强渐弱发卡线（Hairpin）要画出来；
  * 听觉层 —— 乐句呼吸点（phraseBoundary）、局部速度曲线（rubato）、声部权重。

两者的共同前提是：这些信息必须先成为**结构化数据**，而不是画家现场猜。
本模块只做"字面 → 跨度"这一步，纯函数、零渲染依赖，渲染器和 MIDI 都能用。

字段来自谱面的 key=value（`slurStart`、`slurEnd`、`tie`、`cresc`、`dim`、
`hairpin=start|end`、`phrase`、`rubato=0.85`）。不认识这些字段的规则完全不受
影响：没有字段就没有跨度。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

_FALSE = {"0", "false", "no", "off", "none", "-"}


def _flag(value: Any) -> bool:
    if value is None:
        return True          # 只有键没有值（slurStart）也算打开
    return str(value).strip().lower() not in _FALSE


def tokens(analysis: dict) -> list[str]:
    """从一个音符的 analysis 里抽出表情记号 token。"""
    out: list[str] = []
    a = analysis or {}

    if "slurStart" in a and _flag(a.get("slurStart")):
        out.append("slur:open")
    if "slurEnd" in a and _flag(a.get("slurEnd")):
        out.append("slur:close")
    slur = str(a.get("slur") or "").strip().lower()
    if slur in ("start", "open", "begin", "on", "1"):
        out.append("slur:open")
    elif slur in ("end", "close", "stop", "off", "0"):
        out.append("slur:close")

    if "tie" in a and _flag(a.get("tie")):
        out.append("tie")

    for key, label in (("cresc", "cresc"), ("crescendo", "cresc"),
                       ("dim", "dim"), ("decresc", "dim"), ("diminuendo", "dim")):
        if key in a and _flag(a.get(key)):
            out.append(f"hairpin:{label}")
            break
    hairpin = str(a.get("hairpin") or "").strip().lower()
    if hairpin in ("cresc", "crescendo", "<"):
        out.append("hairpin:cresc")
    elif hairpin in ("dim", "decresc", "decrescendo", ">"):
        out.append("hairpin:dim")
    elif hairpin in ("end", "close", "stop", "off"):
        out.append("hairpin:close")
    if "hairpinEnd" in a and _flag(a.get("hairpinEnd")):
        out.append("hairpin:close")

    if ("phrase" in a and _flag(a.get("phrase"))) or \
            ("phraseBoundary" in a and _flag(a.get("phraseBoundary"))):
        out.append("phrase")
    return out


@dataclass
class Span:
    """一段弧线或发卡线；start/end 是同一声部内的事件下标（含两端）。"""

    kind: str                 # slur | tie | hairpin
    start: int
    end: int
    label: str = ""           # cresc / dim / 空
    dangling: bool = False    # 没写结束记号，由乐句边界或声部末尾兜底

    def to_dict(self) -> dict:
        return {"kind": self.kind, "start": self.start, "end": self.end,
                "label": self.label, "dangling": self.dangling}


def _next_same_pitch(events: Sequence[dict], i: int) -> int | None:
    """连音线的另一端：后面第一个含同音高的事件。"""
    midis = events[i].get("midis") or ([events[i]["midi"]] if events[i].get("midi") is not None else [])
    if not midis:
        return None
    for j in range(i + 1, len(events)):
        other = events[j].get("midis") or ([events[j]["midi"]] if events[j].get("midi") is not None else [])
        if set(midis) & set(other):
            return j
        if j - i > 6:
            break
    return None


def collect_spans(events: Sequence[dict]) -> list[Span]:
    """按出现顺序配对：圆滑线用栈（可嵌套），发卡线到边界即收口。"""
    spans: list[Span] = []
    slur_stack: list[int] = []
    hairpin_open: tuple[int, str] | None = None

    for i, ev in enumerate(events):
        tk = ev.get("tokens") or tokens(ev.get("analysis") or {})
        ev["tokens"] = tk

        for t in tk:
            if t == "slur:open":
                slur_stack.append(i)
            elif t == "slur:close" and slur_stack:
                start = slur_stack.pop()
                if i > start:
                    spans.append(Span("slur", start, i))
            elif t == "hairpin:cresc" or t == "hairpin:dim":
                label = "cresc" if t.endswith("cresc") else "dim"
                if hairpin_open is None:
                    hairpin_open = (i, label)
            elif t == "hairpin:close" and hairpin_open:
                start, label = hairpin_open
                if i > start:
                    spans.append(Span("hairpin", start, i, label))
                hairpin_open = None
            elif t == "tie":
                end = _next_same_pitch(events, i)
                if end is not None and end > i:
                    spans.append(Span("tie", i, end))

        if "phrase" in tk and hairpin_open:
            start, label = hairpin_open
            if i > start:
                spans.append(Span("hairpin", start, i, label))
            hairpin_open = None

    last = len(events) - 1
    for start in slur_stack:
        if last > start:
            spans.append(Span("slur", start, last, dangling=True))
    if hairpin_open and last > hairpin_open[0]:
        spans.append(Span("hairpin", hairpin_open[0], last, hairpin_open[1], dangling=True))
    spans.sort(key=lambda s: (s.start, s.end))
    return spans


def profile(bundle: Any) -> dict:
    """乐句/速度层摘要：给渲染器写术语，也给 MIDI 试听。

    `metadata.expression` 是自由字段，缺省时按谱面记号自动归纳：
    有 phrase 记号的音就是呼吸点。
    """
    data = bundle.to_dict() if hasattr(bundle, "to_dict") else (bundle or {})
    meta = (data.get("metadata") or {}).get("expression")
    out: dict = {"phrases": [], "rubato": [], "voices": {}}
    if isinstance(meta, dict):
        out.update({k: v for k, v in meta.items() if k in ("phrases", "rubato", "voices")})

    phrases: list[dict] = list(out.get("phrases") or [])
    for node in data.get("nodes") or []:
        a = node.get("analysis") or {}
        if "phrase" in tokens(a) or "phraseBoundary" in a:
            phrases.append({"node": node.get("id"), "measure": a.get("measure")})
        if a.get("rubato") not in (None, ""):
            out["rubato"].append({"node": node.get("id"), "value": a.get("rubato")})
    out["phrases"] = phrases
    return out


def summarize(spans: Iterable[Span]) -> dict:
    counts = {"slur": 0, "tie": 0, "hairpin": 0}
    for s in spans:
        counts[s.kind] = counts.get(s.kind, 0) + 1
    return counts
