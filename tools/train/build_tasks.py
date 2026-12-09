#!/usr/bin/env python
"""从导入语料构建训练样本（任务集）。

为什么不是「把整份谱 tokenize 完就喂给模型」
--------------------------------------------
整谱自回归学的是「下一个 token 是什么」，而我们要模型会的**不是续写**，
是下面这些有明确输入输出的活：

  orchestrate   给定编制 + 逐小节和声骨架 → 写出某个 part 的音符
  part_write    给定某个 part 的前若干小节 → 续写它（分块填充的基本单位）
  range         给定乐器 + 一个音 → 这个音在不在音域里（越音域判据的对照）
  transpose     给定乐器 + 总谱实音 → 分谱写谱音（移调正确性的对照）
  continue      给定谱面前缀 → 续写（通用语言模型能力，作困惑度基线）

前两类是**生成**任务，后两类是**判定**任务。判定任务的价值在于：它们和
`audit_orch` 用的是同一套事实（乐器表），所以模型学到的音域/移调边界与
审计的边界是同一个边界。审计那边改了音域，这里不改，模型就会学到一个
审计不认的边界 —— 而这种不一致只会在生成结果被审计全盘否决时才暴露。

输出格式：每行一个 JSON，`{"task","input","output","meta"}`。
input/output 都是**谱面文本**（不是 token id），tokenize 留给训练脚本。
为什么留文本不留 id：文本可读、可 diff、可被审计直接读；id 序列一旦词表
变了就全部作废，而文本不会。

用法：
    python tools/train/build_tasks.py <imported_dir> <out_dir> [--limit N] [--seed S]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scoreir import audit_orch                      # noqa: E402
from scoreir import instruments as I                # noqa: E402
from scoreir import theory                          # noqa: E402

# 每个任务最多取多少样本。定这个数是为了让「生成任务」与「判定任务」在
# 训练集里量级相当 —— 否则模型会把 95% 的容量花在续写上，音域/移调学不会。
CAPS = {
    "orchestrate": 40000,
    "part_write": 60000,
    "range": 20000,
    "transpose": 20000,
    "continue": 40000,
}

# part_write / orchestrate 的块长（小节）。8 小节是骨架-填充管线的默认块长，
# 训练时用同一个长度，生成时才不会「训练看 8 小节、推理要 16 小节」。
BLOCK_BARS = 8


def _events_of(part: audit_orch.OPartScore, lo: int, hi: int) -> list[audit_orch.OEvent]:
    return [e for e in part.events if lo <= e.measure < hi]


def _render_events(events: list[audit_orch.OEvent], bars: int,
                   lo: int = 0) -> str:
    """把一段事件还原成谱面文本行（与导入器同构）。

    `lo` 是这一块在全谱里的起始小节号。事件上的 `measure` 是**绝对**小节号，
    而输出要按**块内相对**小节号排 —— 少了这个换算，块里的事件会全部落到
    `by_bar` 之外，渲染出一串只有 `|` 的空块。空块在语法上完全合法，
    所以这个错不会报错，只会让训练集里混进大量「答案是空的」样本。
    """
    out: list[str] = []
    by_bar: dict[int, list[audit_orch.OEvent]] = defaultdict(list)
    for e in events:
        by_bar[e.measure - lo].append(e)
    for b in range(bars):
        for e in by_bar.get(b, []):
            head = "+".join(e.pitches) if e.pitches else "R"
            toks = [head]
            if e.dur:
                toks.append(f"d={e.dur}")
            for k, v in e.keys.items():
                if k == "d":
                    continue
                toks.append(f"{k}={v}")
            out.append(" ".join(toks))
        out.append("|")
    return "\n".join(out)


_CHORD_CACHE: dict[int, list[str]] = {}


def chords_of_doc(doc: audit_orch.OScoreDoc) -> list[str]:
    """整份谱逐小节的和弦。**算一次**，所有块共用。

    每块各算一次的话，882 小节的谱要扫 110 遍全谱 —— 这不是算法问题，
    是把同一个答案重算了 110 遍。
    """
    key = id(doc)
    got = _CHORD_CACHE.get(key)
    if got is None:
        got = _chords_of(doc, 0, doc.bars)
        _CHORD_CACHE.clear()          # 只留最近一份，别把 1173 份谱的缓存都留着
        _CHORD_CACHE[key] = got
    return got


def _chords_of(doc: audit_orch.OScoreDoc, lo: int, hi: int) -> list[str]:
    """逐小节和声骨架：取该小节所有发声音的音级集合，交给 theory 判和弦。

    刻意**不**用「最高音 + 最低音」猜和弦 —— 那是最容易被刷分的代理指标。
    用理论层现成的 `theory.identify`，判定逻辑只有一份。

    复杂度：先按小节把事件分一次组，再逐小节判和弦。
    原来每小节都扫一遍全部 part 的全部事件，是 O(小节 × part × 事件) ——
    在 882 小节 43 part 的谱上要 42 秒，而一次分组只要几毫秒。
    """
    by_bar: dict[int, list[int]] = defaultdict(list)
    for p in doc.parts:
        for e in p.events:
            if lo <= e.measure < hi:
                by_bar[e.measure].extend(e.midis())
    out: list[str] = []
    for b in range(lo, hi):
        midis = by_bar.get(b)
        if not midis:
            out.append("R")
            continue
        try:
            ch = theory.identify(frozenset(m % 12 for m in midis))
        except Exception:
            ch = None
        if not ch:
            out.append("?")
            continue
        root = ch.get("root")
        qual = ch.get("quality", "")
        out.append(f"{I.midi_name(root)[:-1] if root is not None else '?'}{qual}")
    return out


def _part_header(part: audit_orch.OPartScore) -> list[str]:
    lines = [f"# part: {part.id}"]
    for k in ("instrument", "name", "abbrev", "clef", "transpose", "unpitched"):
        v = part.headers.get(k)
        if v:
            lines.append(f"# {k}: {v}")
    return lines


def _blocks(n_bars: int, size: int) -> list[tuple[int, int]]:
    return [(i, min(i + size, n_bars)) for i in range(0, n_bars, size)]


# —— 任务构造 ——

def task_orchestrate(doc, rng: random.Random) -> list[dict]:
    """给定编制 + 和声骨架 → 写一个 part 的 8 小节。"""
    out = []
    bars = doc.bars
    if bars < BLOCK_BARS:
        return out
    for part in doc.parts:
        inst = part.inst
        if inst is None or inst.unpitched:
            continue
        for lo, hi in _blocks(bars, BLOCK_BARS):
            evs = _events_of(part, lo, hi)
            if not any(not e.is_rest for e in evs):
                continue
            chords = chords_of_doc(doc)[lo:hi]
            head = [
                f"# task: orchestrate",
                f"# key: {doc.headers.get('key', 'C major')}",
                f"# time: {doc.headers.get('time', '4/4')}",
                f"# bars: {hi - lo}",
                f"# chords: {' '.join(chords)}",
                f"# ensemble: {' '.join(p.id for p in doc.parts)}",
            ] + _part_header(part)
            out.append({
                "task": "orchestrate",
                "input": "\n".join(head) + "\n",
                "output": _render_events(evs, hi - lo, lo) + "\n",
                "meta": {"source": doc.headers.get("title", ""), "part": part.id,
                         "bars": [lo, hi]},
            })
    return out


def task_part_write(doc, rng: random.Random) -> list[dict]:
    """给定一个 part 的前 4 小节 → 续写后 4 小节。"""
    out = []
    bars = doc.bars
    half = BLOCK_BARS // 2
    if bars < BLOCK_BARS:
        return out
    for part in doc.parts:
        inst = part.inst
        if inst is None or inst.unpitched:
            continue
        for lo, hi in _blocks(bars, BLOCK_BARS):
            mid = lo + half
            a = _events_of(part, lo, mid)
            b = _events_of(part, mid, hi)
            if not any(not e.is_rest for e in a) or not any(not e.is_rest for e in b):
                continue
            head = [
                "# task: part_write",
                f"# key: {doc.headers.get('key', 'C major')}",
                f"# time: {doc.headers.get('time', '4/4')}",
            ] + _part_header(part) + ["# given:"]
            out.append({
                "task": "part_write",
                "input": "\n".join(head) + "\n" + _render_events(a, half, lo) + "\n# write:\n",
                "output": _render_events(b, hi - mid, mid) + "\n",
                "meta": {"source": doc.headers.get("title", ""), "part": part.id,
                         "bars": [mid, hi]},
            })
    return out


def task_range(doc, rng: random.Random) -> list[dict]:
    """音域判定：正例取语料里的真实音，负例取**越界**的音。

    负例不能靠随机生成 —— 随机生成的音 99% 落在音域内，模型学到的会是
    「永远回答在」。这里按乐器极限音域**故意**往外取，并且两个方向都取
    （太低 / 太高），否则模型只会记住一个方向。
    """
    out = []
    for part in doc.parts:
        inst = part.inst
        if inst is None or inst.unpitched:
            continue
        notes = part.notes()
        if not notes:
            continue
        for e in rng.sample(notes, min(len(notes), 40)):
            for p in e.pitches:
                m = I.name_to_midi(p)
                if m is None:
                    continue
                out.append({
                    "task": "range",
                    "input": f"# task: range\n# instrument: {inst.key}\n"
                             f"# pitch: {p}\n# answer:",
                    "output": " in\n" if inst.low <= m <= inst.high else " out\n",
                    "meta": {"instrument": inst.key, "midi": m,
                             "inside": bool(inst.low <= m <= inst.high)},
                })
        # 负例：越界音。上下各取几个，落在极限外 1–12 个半音。
        for lo_m, hi_m in ((inst.low - 12, inst.low - 1), (inst.high + 1, inst.high + 12)):
            for m in rng.sample(range(lo_m, hi_m + 1), 3):
                name = I.midi_name(m)
                if not name:
                    continue
                out.append({
                    "task": "range",
                    "input": f"# task: range\n# instrument: {inst.key}\n"
                             f"# pitch: {name}\n# answer:",
                    "output": " out\n",
                    "meta": {"instrument": inst.key, "midi": m, "inside": False,
                             "synthetic": True},
                })
    return out


def task_transpose(doc, rng: random.Random) -> list[dict]:
    """移调：总谱实音 → 分谱写谱音。

    与 `audit_orch` 用同一个事实源：`I.transpose` 按**音程**移调（音级与半音
    一起动），所以 E♭ 上移大二度得到 F 而不是 D♯。模型学到的移调和审计认的
    移调是同一个。
    """
    out = []
    for part in doc.parts:
        inst = part.inst
        if inst is None or inst.unpitched:
            continue
        semis, steps = inst.semitones, inst.steps
        if semis == 0 and steps == 0:
            continue
        notes = part.notes()
        if not notes:
            continue
        for e in rng.sample(notes, min(len(notes), 40)):
            for p in e.pitches:
                m = I.name_to_midi(p)
                if m is None:
                    continue
                try:
                    letter, octave, _ = I.transpose(p[0], int(p[-1]), m,
                                                    -semis, -steps)
                except Exception:
                    continue
                written = f"{letter}{octave}"
                out.append({
                    "task": "transpose",
                    "input": f"# task: transpose\n# instrument: {inst.key}\n"
                             f"# transpose: {semis},{steps}\n"
                             f"# sounding: {p}\n# written:",
                    "output": f" {written}\n",
                    "meta": {"instrument": inst.key, "sounding": p, "written": written},
                })
    return out


def task_continue(doc, rng: random.Random) -> list[dict]:
    """通用续写：前 8 小节 → 后 8 小节（整谱所有 part 一起）。"""
    out = []
    bars = doc.bars
    if bars < BLOCK_BARS * 2:
        return out
    for lo, hi in _blocks(bars, BLOCK_BARS * 2):
        mid = lo + BLOCK_BARS
        if hi - lo < BLOCK_BARS * 2:
            continue
        head = [f"# key: {doc.headers.get('key', 'C major')}",
                f"# time: {doc.headers.get('time', '4/4')}",
                f"# parts: {doc.headers.get('parts', '')}"]
        pre, post = [], []
        for p in doc.parts:
            pre += _part_header(p)
            pre.append(_render_events(_events_of(p, lo, mid), mid - lo, lo))
            post += _part_header(p)
            post.append(_render_events(_events_of(p, mid, hi), hi - mid, mid))
        out.append({
            "task": "continue",
            "input": "\n".join(head + pre) + "\n",
            "output": "\n".join(post) + "\n",
            "meta": {"source": doc.headers.get("title", ""), "bars": [mid, hi]},
        })
    return out


BUILDERS = {
    "orchestrate": task_orchestrate,
    "part_write": task_part_write,
    "range": task_range,
    "transpose": task_transpose,
    "continue": task_continue,
}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("imported", nargs="+",
                    help="一个或多个导入目录（每个含 <slug>/<slug>__s<N>.txt 与 manifest.jsonl）")
    ap.add_argument("out")
    ap.add_argument("--limit", type=int, default=0, help="只读前 N 份谱（调试用）")
    ap.add_argument("--seed", type=int, default=20261209)
    ap.add_argument("--no-license-gate", action="store_true",
                    help="跳过许可门禁（**只用于调试**，产出的任务集不可用于训练）")
    args = ap.parse_args(argv[1:])

    rng = random.Random(args.seed)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # —— 许可门禁：只有判定为 keep 的谱才进训练集 ——
    #
    # 语料目录里混着 PDMX / Klangwelt 的全部产物，其中相当一部分是受版权保护的
    # （塞尔达传说、Undertale、久石让、John Rutter…）。训练集里混进这些，等于
    # 把别人的作品洗进「原创」生成结果里。所以这一层不是可选的卫生检查，
    # 是构建训练集的前置条件。
    gate = None
    if not args.no_license_gate:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "corpus"))
        import license_gate as G
        gate = G

    files: list[Path] = []
    n_rejected = 0
    for src in args.imported:
        src = Path(src)
        man = src / "manifest.jsonl"
        allowed: set[str] | None = None
        if gate is not None and man.exists():
            allowed = set()
            for line in man.open(encoding="utf-8"):
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if gate.judge(rec)["verdict"] != "keep":
                    n_rejected += 1
                    continue
                for seg in rec.get("segments", []):
                    allowed.add(seg["file"].replace("\\", "/"))
        for f in sorted(src.glob("*/*.txt")):
            rel = f.relative_to(src).as_posix()
            if allowed is not None and rel not in allowed:
                n_rejected += 1
                continue
            files.append(f)

    if args.limit:
        files = files[:args.limit]
    print(f"许可门禁：放行 {len(files)} 份谱文件，拒收 {n_rejected} 份"
          + ("（已跳过门禁 —— 产物不可用于训练）" if gate is None else ""))

    buckets: dict[str, list[dict]] = {k: [] for k in BUILDERS}
    n_doc = n_bad = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        try:
            doc = audit_orch.parse(text)
        except Exception:
            n_bad += 1
            continue
        if not doc.parts or doc.bars < BLOCK_BARS:
            continue
        n_doc += 1
        for name, fn in BUILDERS.items():
            try:
                buckets[name].extend(fn(doc, rng))
            except Exception as exc:
                # 一份谱挂掉不能拖垮整批；记下来而不是静默跳过。
                print(f"  ! {f.name} / {name}: {type(exc).__name__}: {exc}",
                      file=sys.stderr)

    stats = {}
    for name, rows in buckets.items():
        rng.shuffle(rows)
        cap = CAPS.get(name, 0)
        if cap:
            rows = rows[:cap]
        p = out_dir / f"{name}.jsonl"
        with p.open("w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        stats[name] = len(rows)
        print(f"  {name:12s} {len(rows):7d} 条 → {p}")

    (out_dir / "stats.json").write_text(
        json.dumps({"documents": n_doc, "unparsable": n_bad, "tasks": stats,
                    "seed": args.seed, "blockBars": BLOCK_BARS,
                    "licenseGate": gate is not None,
                    "licenseRejected": n_rejected,
                    "sources": [str(Path(x)) for x in args.imported]},
                   ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"文档 {n_doc} 份，解析失败 {n_bad} 份")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
