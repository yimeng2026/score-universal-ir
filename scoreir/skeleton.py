"""骨架-填充两阶段管线：把长曲拆成"宏观骨架"和"分块细节"，再校验接缝。

文档 5.2 的问题：200 小节的作品不可能一次生成。硬塞进一次调用只会得到
"前半段还在、后半段开始重复"的东西。正确做法是把"全局一致性"和"局部细节"
分成两次不同的任务：

    阶段一  骨架：曲式、每段调性/拍号、逐小节和弦进行（Token 极少，但管全局）
    阶段二  填充：每 8–16 小节一个块，彼此独立（可并行），只写音符

本模块只做骨架这一侧的确定工作：把骨架切成任务块、校验每块的小节数、
拼回去之后检查接缝处的声部进行与和声是否接得上。它不生成音符——
音符是模型的活，接缝是代码的活。

骨架文本（人写或模型写都可以）：

    # title: 小奏鸣曲
    # time: 4/4
    # section: A bars=8 key=C major
    C | G | Am | F | C | G | F | G
    # section: B bars=8 key=G major
    G | D | Em | C | G | D | G | G
"""

from __future__ import annotations

import importlib
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence


@dataclass
class Section:
    label: str
    bars: int
    key: str
    time: str
    chords: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"label": self.label, "bars": self.bars, "key": self.key,
                "time": self.time, "chords": self.chords}


@dataclass
class Skeleton:
    title: str = "Untitled"
    composer: str = ""
    time: str = "4/4"
    block: int = 8
    sections: list[Section] = field(default_factory=list)

    @property
    def total_bars(self) -> int:
        return sum(s.bars for s in self.sections)

    def to_dict(self) -> dict:
        return {"title": self.title, "composer": self.composer, "time": self.time,
                "block": self.block, "totalBars": self.total_bars,
                "sections": [s.to_dict() for s in self.sections]}


def parse(text: str | Path) -> Skeleton:
    """读骨架文本。和弦行可以写成 `C | G | Am`，也可以空格分隔。

    参数既可以是骨架**内容**，也可以是**文件路径**。字符串走"含换行就当内容、
    否则先试着当路径"的判据——CLI 传进来的是字符串路径，以前直接 `str(text)`
    当成内容，结果解析出一份空骨架，`skeleton plan <file>` 永远是 0 小节。
    """
    if isinstance(text, Path):
        raw = text.read_text(encoding="utf-8")
    else:
        raw = str(text)
        if "\n" not in raw:
            candidate = Path(raw)
            if candidate.is_file():
                raw = candidate.read_text(encoding="utf-8")
    sk = Skeleton()
    cur: Section | None = None
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            body = s.lstrip("#").strip()
            head, _, rest = body.partition(":")
            key = head.strip().lower()
            val = rest.strip()
            if key == "title":
                sk.title = val or sk.title
            elif key == "composer":
                sk.composer = val
            elif key == "time":
                sk.time = val or sk.time
            elif key == "block":
                try:
                    sk.block = max(1, int(val))
                except ValueError:
                    pass
            elif key == "section":
                label = val.split()[0] if val else f"S{len(sk.sections) + 1}"
                m_bars = re.search(r"bars=(\d+)", val)
                bars = int(m_bars.group(1)) if m_bars else 8
                m_key = re.search(r"key=([A-Ga-g][#b]?(?:_?(?:major|minor|maj|min))?)", val)
                key_name = m_key.group(1).replace("_", " ").strip() if m_key else "C major"
                m_time = re.search(r"time=(\d+)[/_](\d+)", val)
                time_sig = f"{m_time.group(1)}/{m_time.group(2)}" if m_time else sk.time
                cur = Section(label=label, bars=bars, key=key_name, time=time_sig)
                sk.sections.append(cur)
            continue
        if cur is None:
            continue
        cur.chords.extend([c.strip() for c in re.split(r"[|\s]+", s) if c.strip()])
    for sec in sk.sections:
        if sec.chords and len(sec.chords) != sec.bars:
            sec.bars = len(sec.chords)
    return sk


def plan(sk: Skeleton, block: int | None = None) -> list[dict[str, Any]]:
    """把骨架切成块。块不跨段——跨段的块没有统一的调性，填充时必然串味。"""
    size = max(1, int(block or sk.block))
    out: list[dict[str, Any]] = []
    bar = 1
    for sec in sk.sections:
        for i in range(0, sec.bars, size):
            take = min(size, sec.bars - i)
            chords = sec.chords[i:i + take] if sec.chords else [""] * take
            out.append({
                "index": len(out) + 1,
                "title": sk.title,
                "section": sec.label,
                "key": sec.key,
                "time": sec.time,
                "startBar": bar + i,
                "endBar": bar + i + take - 1,
                "bars": take,
                "chords": chords,
                "firstChord": chords[0] if chords else "",
                "lastChord": chords[-1] if chords else "",
                "isSectionStart": i == 0,
                "isSectionEnd": i + take >= sec.bars,
            })
        bar += sec.bars
    return out


def task_text(sk: Skeleton, task: dict[str, Any]) -> str:
    """一块的"任务书"：模型按这个头信息与和弦进行把音符填进去。"""
    lines = [
        f"# title: {sk.title}（第 {task['index']} 块）",
        f"# composer: {sk.composer or 'ScoreIR AI'}",
        f"# key: {task['key']}",
        f"# time: {task['time']}",
        f"# section: {task['section']}  bars {task['startBar']}-{task['endBar']}",
        f"# chords: {' '.join(task['chords'])}",
        "# voice: rh",
        f"# 请写 {task['bars']} 小节右手旋律，每小节 {task['time']}",
        "",
        "# voice: lh",
        f"# 请写 {task['bars']} 小节左手伴奏，和弦依次为 {' '.join(task['chords'])}",
        "",
    ]
    return "\n".join(lines)


def estimate(blocks: Sequence[dict[str, Any]]) -> dict:
    """粗略的 Token 预算：一次生成整曲 vs 分块生成。"""
    bars = sum(b["bars"] for b in blocks)
    per_bar = 12          # 每小节双声部约 12 个模型 token（音名+时值）
    single = bars * per_bar
    per_block = max((b["bars"] for b in blocks), default=0) * per_bar
    return {"blocks": len(blocks), "bars": bars,
            "singleShotTokens": single,
            "perBlockTokens": per_block,
            "compression": round(single / per_block, 2) if per_block else 1.0}


@dataclass
class FillResult:
    """一块的填充结果。失败也是一种结果——记下来，别抛，否则一个块挂掉整批就没了。"""

    index: int
    task: dict[str, Any] = field(default_factory=dict)
    text: str = ""
    error: str = ""
    ms: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.text.strip())

    def to_dict(self) -> dict[str, Any]:
        return {"index": self.index, "ok": self.ok, "error": self.error,
                "ms": round(self.ms, 1), "bars": self.task.get("bars", 0),
                "section": self.task.get("section", ""),
                "chars": len(self.text)}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "FillResult":
        return cls(index=int(d.get("index", 0)), task=d.get("task") or {},
                   text=str(d.get("text") or ""), error=str(d.get("error") or ""),
                   ms=float(d.get("ms") or 0.0))


def _voice_bars(text: str) -> dict[str, int]:
    """按声部数小节线。一个块里两个声部各有 4 条 `|`，小节数是 4 不是 8。"""
    counts: dict[str, int] = {}
    cur = "v1"
    for line in text.splitlines():
        t = line.strip()
        if t.startswith("#") and ":" in t:
            k, _, v = t.lstrip("#").partition(":")
            if k.strip().lower() == "voice" and v.strip():
                cur = v.strip().lower()
                counts.setdefault(cur, 0)
            continue
        if t == "|":
            counts[cur] = counts.get(cur, 0) + 1
    return counts


def _strip_meta(text: str) -> list[str]:
    """只去掉曲名/调/拍这类全局头，保留 `# voice:` 段标记与音符行。

    声部标记必须留着：拼接时 `rh 块1 → lh 块1 → rh 块2 → lh 块2` 这样的顺序，
    才能让引擎把第二块接在第一块的同一行谱表后面。
    """
    out: list[str] = []
    for line in text.splitlines():
        t = line.strip()
        if not t:
            continue
        if t.startswith("#"):
            k = t.lstrip("#").partition(":")[0].strip().lower()
            if k in ("voice",):
                out.append(t)
            continue
        out.append(t)
    return out


def assemble(texts: Sequence[str], sk: Skeleton,
             registry: Any = None, strict: bool = True) -> dict:
    """把各块拼成整曲，并检查接缝。

    接缝检查三件事：
      1. 每块每个声部的小节数是否等于任务书要求——少写一节，曲式就整体错位；
      2. 块数是否与骨架一致（漏块比写错更难发现）；
      3. 拼起来的谱子在乐理上是否成立（声部进行、平行五八度、终止式）。
    """
    errors: list[str] = []
    warnings: list[str] = []
    blocks = plan(sk)
    if len(texts) != len(blocks):
        errors.append(f"块数不符：骨架切出 {len(blocks)} 块，收到 {len(texts)} 块")

    merged: list[str] = []
    if blocks:
        merged.extend([f"# title: {sk.title}",
                       f"# composer: {sk.composer or 'ScoreIR AI'}",
                       f"# key: {blocks[0]['key']}",
                       f"# time: {sk.time}", "# voices: rh,lh"])

    for i, item in enumerate(texts):
        # 允许直接传 fill() 的结果：失败块必须显式记成错误，不能被当成"空块"拼进去，
        # 否则整曲会静默少一段，而错误列表里一个字都没有。
        if isinstance(item, FillResult) or isinstance(item, dict):
            res = item if isinstance(item, FillResult) else FillResult.from_dict(item)
            if res.error:
                errors.append(f"第 {i + 1} 块填充失败：{res.error}")
                continue
            text = res.text
        else:
            text = str(item)
        body = _strip_meta(text)
        if not body:
            errors.append(f"第 {i + 1} 块是空的")
            continue
        if i < len(blocks):
            want = blocks[i]["bars"]
            got = _voice_bars(text)
            for voice, n in got.items():
                if n and n != want:
                    (errors if strict else warnings).append(
                        f"第 {i + 1} 块（{voice}）写了 {n} 小节，任务书要求 {want} 小节")
        if not any(l.startswith("# voice") for l in body):
            body = ["# voice: rh"] + body
        merged.extend(body)

    text = "\n".join(merged) + "\n"

    from . import engine

    checks: dict[str, Any] = {"bars": sum(_voice_bars(text).values()) // max(1, len(_voice_bars(text)))}
    if registry is not None and text.strip():
        bundle = engine.compile_score(text, "piano", registry, title=sk.title)
        ver = engine.validate(bundle, registry, theory=True, strict_bars=strict)
        errors.extend(ver["errors"])
        warnings.extend(ver["warnings"])
        checks["theory"] = ver.get("theory", {}).get("stats", {})
        checks["cadences"] = ver.get("theory", {}).get("cadences", [])
        checks["form"] = ver.get("theory", {}).get("form", {})
    return {"ok": not errors, "text": text, "errors": errors,
            "warnings": warnings, "checks": checks}


def write_tasks(sk: Skeleton, out_dir: str | Path, block: int | None = None) -> list[str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for task in plan(sk, block):
        p = out / f"block_{task['index']:02d}.txt"
        p.write_text(task_text(sk, task), encoding="utf-8")
        paths.append(str(p))
    return paths


# ---------------------------------------------------------------------------
# 并行填充
# ---------------------------------------------------------------------------

MAX_PARALLEL = 8


def _resolve_workers(max_workers: int | None, n_tasks: int) -> int:
    """并发度。`None` = 自动（最多 8 路），`1` = 顺序跑（调试与可复现时用）。"""
    if n_tasks <= 1:
        return 1
    if max_workers is None:
        return min(MAX_PARALLEL, n_tasks)
    return max(1, min(int(max_workers), n_tasks))


def fill(sk: Skeleton, worker: Callable[[dict[str, Any]], str], *,
         block: int | None = None, max_workers: int | None = None,
         retries: int = 0, on_done: Callable[[FillResult], None] | None = None,
         ) -> list[FillResult]:
    """并行填所有块。**块的独立性正是并行的前提**：每块只带自己的调性、拍号、
    和弦进行与起始小节号，块与块之间不共享任何上下文——所以谁先跑完都不影响
    结果，拼回来的顺序永远是骨架顺序（按 index 收集，不按完成先后）。

    worker 的签名是 `worker(task) -> str`，task 就是 `plan()` 吐出的那一块
    （带 title/key/time/chords/startBar/bars）。它通常是"调一次模型"，是网络
    I/O，所以用线程而不是进程：进程之间还得把谱面文本序列化一遍，反而更慢。

    一个块抛异常不会带走整批：异常被记进 `FillResult.error`，其余块照常跑完，
    最后由 `assemble` 把"第 N 块填充失败"报出来。
    """
    tasks = plan(sk, block)
    if not tasks:
        return []
    workers = _resolve_workers(max_workers, len(tasks))
    results: dict[int, FillResult] = {}

    def one(task: dict[str, Any]) -> FillResult:
        t0 = time.perf_counter()
        last: FillResult | None = None
        for _attempt in range(max(0, retries) + 1):
            try:
                text = worker(task)
                if text is None:
                    raise ValueError("worker 返回 None")
                if not str(text).strip():
                    raise ValueError("worker 返回空文本")
                last = FillResult(index=task["index"], task=task, text=str(text),
                                  ms=(time.perf_counter() - t0) * 1000.0)
                break
            except Exception as exc:                     # noqa: BLE001 - 逐块兜底
                last = FillResult(index=task["index"], task=task,
                                  error=f"{type(exc).__name__}: {exc}",
                                  ms=(time.perf_counter() - t0) * 1000.0)
        assert last is not None
        results[task["index"]] = last
        if on_done is not None:
            on_done(last)
        return last

    if workers == 1:
        for task in tasks:
            one(task)
    else:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="fill") as pool:
            list(pool.map(one, tasks))       # map 保序，异常已在 one() 内部吃掉
    return [results[t["index"]] for t in tasks]


def run(sk: Skeleton, worker: Callable[[dict[str, Any]], str], *,
        registry: Any = None, block: int | None = None,
        max_workers: int | None = None, retries: int = 0,
        strict: bool = True) -> dict:
    """填充 + 拼接一条龙，并报告这次并行到底快了多少。

    `speedup` 是"各块耗时之和 / 墙钟时间"。受 GIL 与网络抖动影响，它不会等于
    并发度；但明显大于 1 就说明并行确实生效了。
    """
    tasks = plan(sk, block)
    workers = _resolve_workers(max_workers, len(tasks))
    t0 = time.perf_counter()
    results = fill(sk, worker, block=block, max_workers=max_workers,
                   retries=retries)
    wall_ms = (time.perf_counter() - t0) * 1000.0
    out = assemble(results, sk, registry, strict=strict)
    sum_ms = sum(r.ms for r in results)
    out["fill"] = {
        "blocks": len(results),
        "succeeded": sum(1 for r in results if r.ok),
        "maxWorkers": workers,
        "wallMs": round(wall_ms, 1),
        "sumMs": round(sum_ms, 1),
        "speedup": round(sum_ms / wall_ms, 2) if wall_ms > 1e-6 else 1.0,
    }
    out["blocks"] = [r.to_dict() for r in results]
    return out


def worker_from_spec(spec: str) -> Callable[[dict[str, Any]], str]:
    """把 `pkg.mod:func` 变成可调用对象，供 CLI 用。"""
    mod_name, _, attr = spec.partition(":")
    if not attr:
        mod_name, _, attr = spec.rpartition(".")
    if not mod_name or not attr:
        raise ValueError(f"worker 说明应为 pkg.mod:func，收到 {spec!r}")
    fn = getattr(importlib.import_module(mod_name), attr)
    if not callable(fn):
        raise TypeError(f"{spec} 不是可调用对象")
    return fn


# ---------------------------------------------------------------------------
# 参考 worker：不接模型也能把管线跑通
# ---------------------------------------------------------------------------

_PC = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def _chord_tones(symbol: str, octave: int) -> list[str]:
    base = symbol.split("/")[0].strip() or "C"
    m = re.match(r"([A-Ga-g])([#b]?)(.*)$", base)
    if not m:
        return [f"C{octave}", f"E{octave}", f"G{octave}"]
    letter, accidental, quality = m.group(1).upper(), m.group(2), m.group(3).lower()
    pc = (_PC.index(letter) + {"": 0, "#": 1, "b": -1}[accidental]) % 12
    minor = quality.startswith("m") and not quality.startswith("maj")
    ivs = [0, 3 if minor else 4, 7]
    if "maj7" in quality:
        ivs.append(11)
    elif "7" in quality:
        ivs.append(10)
    out: list[str] = []
    for iv in ivs:
        n = pc + iv
        out.append(f"{_PC[n % 12]}{octave + n // 12}")
    return out


def demo_worker(task: dict[str, Any]) -> str:
    """一个确定性的"占位填充器"：按和弦音写三拍子，用来跑通管线与测并行。

    它不是作曲——只是让 `skeleton run` 在没有模型的情况下也能端到端产出可编译
    的谱面，从而让"接缝校验"这件事可被测试。
    """
    beats = 3
    m = re.search(r"(\d+)\s*[/_]\s*(\d+)", str(task.get("time") or "3/4"))
    if m:
        beats = int(m.group(1))
    chords = [c for c in (task.get("chords") or []) if c] or ["C"]
    rh = ["# voice: rh"]
    lh = ["# voice: lh"]
    for ch in chords:
        hi = _chord_tones(ch, 5)
        for k in range(beats):
            rh.append(f"{hi[k % len(hi)]} d=1/4")
        rh.append("|")
    for ch in chords:
        lo = _chord_tones(ch, 3)
        if beats <= 2:
            lh.append(f"{lo[0]} d=1/2")
            lh.append(f"{lo[1]}+{lo[2]} d=1/2")
        else:
            lh.append(f"{lo[0]} d=1/4")
            lh.append(f"{'+'.join(lo)} d=1/2")
            lh.append(f"{'+'.join(lo)} d=1/4")
        lh.append("|")
    return "\n".join(rh + lh) + "\n"
