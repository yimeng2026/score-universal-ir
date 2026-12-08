"""跨文化乐理规则（`theory_rules/<id>.json`）：把"乐理即数据"延伸出西方和声。

为什么必须做成数据：古琴的徽位跨度、工尺的偏音用法、Sargam 的 Raga 上行音阶，
它们的判断依据不是"和声功能"，而是一张张**音阶表与禁行表**。把这些写进 Python
就等于又造了一个西方中心化的引擎；写成 JSON，则新增一种乐理不需要改代码。

规则文件结构（全部字段可选，缺省即不检查）：

    {
      "id": "sargam",
      "appliesTo": ["sargam"],          # 对应哪个记谱规则
      "checks": [
        {"kind": "degreeRange", "field": "scaleStep", "min": 1, "max": 7},
        {"kind": "scaleSet", "field": "scaleStep", "context": "raga",
         "sets": {"Yaman": [1, 2, 3, 4, 5, 6, 7]}},
        {"kind": "moves", "field": "scaleStep", "context": "raga",
         "sets": {"Yaman": {"aroha": [[1, 2]], "avaroha": [[2, 1]]}}},
        {"kind": "cycle", "context": "tala", "cycles": {"Teentaal": 16}},
        {"kind": "strongBeat", "field": "scaleStep", "avoid": [4, 7]},
        {"kind": "range", "field": "hui", "min": 1, "max": 13},
        {"kind": "maxLeap", "field": "hui", "max": 6}
      ]
    }

约定：**音级/弦/徽位的 0 表示"这一格没有音高"**（工尺谱的板、眼就是这种记号）。
所有数值检查默认跳过 0（`"zeroIsSilent": false` 可关闭），否则节奏记号会被当成
"第 0 级音"而误报。

每种 check 都是纯函数：输入"该谱式的节点序列 + 头字段"，输出若干条提示。
提示分两级：`errors`（物理上做不到，如徽位 15）与 `warnings`（风格偏离，
如 Yaman 上行里出现了 Pa）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable, Sequence


@dataclass
class RuleCheck:
    ruleId: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    infos: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {"rule": self.ruleId, "ok": self.ok, "errors": self.errors,
                "warnings": self.warnings, "infos": self.infos}


def _frac(value: Any) -> Fraction:
    s = str(value or "").strip()
    if not s:
        return Fraction(1)
    if "/" in s:
        try:
            num, den = s.split("/", 1)
            return Fraction(float(num) / float(den) * 4).limit_denominator(64)
        except (ValueError, ZeroDivisionError):
            return Fraction(1)
    try:
        return Fraction(int(s)) * 4
    except ValueError:
        return Fraction(1)


def _notes(bundle: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for n in bundle.nodes:
        if n.type in ("header", "barline") or (n.analysis or {}).get("_macro"):
            continue
        out.append({"id": n.id, "type": n.type, "surface": n.surface,
                    "analysis": n.analysis or {}})
    return out


def _headers(bundle: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for n in bundle.nodes:
        if n.type == "header":
            k = str(n.analysis.get("key") or "").strip().lower()
            if k and k != "voice":
                out[k] = str(n.analysis.get("value") or "")
    return out


def _measures(bundle: Any) -> list[dict[str, Any]]:
    """按小节切开（barline 或时值溢出都算换小节），保留每小节的节点与拍数。"""
    out: list[dict[str, Any]] = [{"items": [], "beats": Fraction(0)}]
    for n in bundle.nodes:
        if n.type == "barline" or (n.surface or "").strip() == "|":
            if out[-1]["items"]:
                out.append({"items": [], "beats": Fraction(0)})
            continue
        if n.type == "header" or (n.analysis or {}).get("_macro"):
            continue
        d = _frac(n.analysis.get("d") or n.analysis.get("duration"))
        out[-1]["items"].append({"id": n.id, "surface": n.surface,
                                 "analysis": n.analysis or {}})
        out[-1]["beats"] += d
    return [m for m in out if m["items"]]


def _beats(value: str) -> Fraction:
    s = str(value or "4/4").strip()
    if "/" in s:
        try:
            num, den = s.split("/", 1)
            return Fraction(int(num) * 4, int(den))
        except (ValueError, ZeroDivisionError):
            return Fraction(4)
    return Fraction(4)


# ---------------------------------------------------------------- 各类检查

def _num(n: dict, fld: str, spec: dict) -> int | None:
    """取一个整数型字段；0 按约定视为"无音高"，默认跳过。"""
    v = n["analysis"].get(fld)
    if v is None:
        return None
    try:
        v = int(v)
    except (TypeError, ValueError):
        return None
    if v == 0 and spec.get("zeroIsSilent", True):
        return None
    return v


def _check_degree_range(nodes, title, spec, res: RuleCheck) -> None:
    lo, hi = spec.get("min", 1), spec.get("max", 7)
    fld = spec.get("field", "scaleStep")
    for n in nodes:
        v = _num(n, fld, spec)
        if v is None:
            continue
        if not (lo <= v <= hi):
            res.errors.append(f"{n['id']}（{n['surface']}）：{fld}={v} 超出 {lo}–{hi}")


def _check_scale_set(nodes, title, spec, res: RuleCheck) -> None:
    fld = spec.get("field", "scaleStep")
    ctx = spec.get("context")
    sets = spec.get("sets") or {}
    key = str(title.get(ctx or "", "")).strip()
    allowed = None
    if key and key in sets:
        allowed = set(sets[key])
    elif "default" in sets:
        allowed = set(sets["default"])
    if allowed is None:
        return
    vals = [v for v in (_num(n, fld, spec) for n in nodes) if v is not None]
    bad = sorted({v for v in vals if v not in allowed})
    if bad:
        res.warnings.append(f"{ctx}={key} 的音阶里没有这些音级：{bad}")


def _check_moves(nodes, title, spec, res: RuleCheck) -> None:
    fld = spec.get("field", "scaleStep")
    ctx = spec.get("context")
    sets = spec.get("sets") or {}
    key = str(title.get(ctx or "", "")).strip()
    table = sets.get(key) or sets.get("default")
    if not table:
        return
    aroha = {tuple(x) for x in table.get("aroha") or []}
    avaroha = {tuple(x) for x in table.get("avaroha") or []}
    seq = [v for v in (_num(n, fld, spec) for n in nodes) if v is not None]
    for a, b in zip(seq, seq[1:]):
        if a == b:
            continue
        allowed = aroha if b > a else avaroha
        if not allowed:
            continue
        if (a, b) not in allowed:
            dirname = "上行" if b > a else "下行"
            res.warnings.append(
                f"{ctx}={key} 的{dirname}音阶不允许 {a}→{b}（{dirname}只走 "
                + ", ".join(f"{x}-{y}" for x, y in sorted(allowed)[:6]) + " …）")


def _check_cycle(bundle, title, spec, res: RuleCheck) -> None:
    ctx = spec.get("context")
    cycles = spec.get("cycles") or {}
    name = str(title.get(ctx or "", "")).strip()
    if not name or name not in cycles:
        return
    cycle = int(cycles[name])
    bars = _measures(bundle)
    total = sum((m["beats"] for m in bars), Fraction(0))
    if total <= 0:
        return
    if total % cycle != 0:
        res.warnings.append(
            f"{ctx}={name}（{cycle} 拍一轮）：全曲共 {float(total):g} 拍，"
            f"不是 {cycle} 的整数倍，节拍周期没有闭合")
    # 分句长度也应当是周期的整数倍
    for i, m in enumerate(bars, start=1):
        if m["beats"] > cycle:
            res.errors.append(f"第 {i} 小节 {float(m['beats']):g} 拍，超过一个 {name} 周期")
            break


def _check_strong_beat(bundle, title, spec, res: RuleCheck) -> None:
    """偏音（清角、变宫之类）落在强拍上，风格上就很"洋"了。"""
    fld = spec.get("field", "scaleStep")
    avoid = {int(x) for x in spec.get("avoid") or []}
    if not avoid:
        return
    label = spec.get("label", "偏音")
    for mi, m in enumerate(_measures(bundle), start=1):
        onset = Fraction(0)
        for n in m["items"]:
            v = _num(n, fld, spec)
            if v is not None and v in avoid and onset == 0:
                res.warnings.append(f"第 {mi} 小节强拍用了{label}（{n['surface']}）")
                break
            onset += _frac(n["analysis"].get("d") or n["analysis"].get("duration"))


def _check_range(nodes, title, spec, res: RuleCheck) -> None:
    fld = spec.get("field", "")
    lo, hi = spec.get("min"), spec.get("max")
    label = spec.get("label", fld)
    for n in nodes:
        v = _num(n, fld, spec)
        if v is None:
            continue
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            res.errors.append(f"{n['id']}（{n['surface']}）：{label}={v} 超出 "
                              f"{lo}–{hi}，物理上做不到")


def _check_max_leap(nodes, title, spec, res: RuleCheck) -> None:
    fld = spec.get("field", "")
    cap = int(spec.get("max", 6))
    label = spec.get("label", fld)
    seq = [(n["surface"], _num(n, fld, spec)) for n in nodes]
    seq = [(s, v) for s, v in seq if v is not None]
    for (s1, a), (s2, b) in zip(seq, seq[1:]):
        # 级数在八度上是循环的：1→7 只隔一级（下行邻音），不是跨六个级
        gap = abs(b - a)
        if spec.get("wrap", True):
            gap = min(gap, abs(7 - gap)) if gap <= 7 else gap
        if gap > cap:
            res.warnings.append(f"「{s1}」→「{s2}」：{label} {gap}，"
                                f"上限 {cap}（同一把位很难连贯）")


_KINDS = {
    "degreeRange": _check_degree_range,
    "scaleSet": _check_scale_set,
    "moves": _check_moves,
    "strongBeat": _check_strong_beat,
    "range": _check_range,
    "maxLeap": _check_max_leap,
}


# ---------------------------------------------------------------- 入口

class TheoryRuleSet:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.rules: dict[str, dict] = {}
        if self.root.is_dir():
            for p in sorted(self.root.glob("*.json")):
                if p.name.startswith("_"):
                    continue
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    continue
                self.rules[str(data.get("id") or p.stem)] = data

    def for_system(self, system: str) -> list[dict]:
        out = []
        for r in self.rules.values():
            targets = [str(x).lower() for x in r.get("appliesTo") or []]
            if system.lower() in targets or "*" in targets:
                out.append(r)
        return out

    def check(self, bundle: Any, system: str | None = None) -> list[RuleCheck]:
        system = (system or getattr(bundle, "profile", "") or "").lower()
        nodes = _notes(bundle)
        title = _headers(bundle)
        results: list[RuleCheck] = []
        for rule in self.for_system(system):
            res = RuleCheck(str(rule.get("id")))
            for spec in rule.get("checks") or []:
                kind = spec.get("kind")
                if kind == "cycle":
                    _check_cycle(bundle, title, spec, res)
                    continue
                if kind == "strongBeat":
                    _check_strong_beat(bundle, title, spec, res)
                    continue
                fn = _KINDS.get(str(kind))
                if fn is None:
                    res.infos.append(f"未知检查类型 {kind}，已跳过")
                    continue
                fn(nodes, title, spec, res)
            results.append(res)
        return results


def summarize(results: Sequence[RuleCheck]) -> str:
    if not results:
        return "没有适用的跨文化乐理规则"
    lines = []
    for r in results:
        lines.append(f"[{r.ruleId}] {'通过' if r.ok else '有错误'} "
                     f"（{len(r.errors)} 错 / {len(r.warnings)} 警）")
        for e in r.errors:
            lines.append(f"  E {e}")
        for w in r.warnings:
            lines.append(f"  W {w}")
    return "\n".join(lines)
