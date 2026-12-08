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

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence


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

    for i, text in enumerate(texts):
        body = _strip_meta(text)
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
