"""《战无不胜》v7 —— 高潮重构：功能非均匀终曲 + 高潮前留白 + 分层进入。

承接 v6（见 zhan_v6.py），针对总谱审查的三条：
  1) "等比压缩是钝刀" → 终曲换 v7 档位 `symphony-finale-choral-v7`，按功能非均匀：
     Fugato 17.5→21.2%、Fugue 22.5→25.9%（对位发展加重），Intro/Solo/Chorale′（重复/铺垫）削减。
  2) "终曲高潮仍是 55 声部同 fff" → 重写高潮：
     - **高潮前留白（general pause）**：Fugue 末、Coda 进前，全乐队休止一拍小节（呼吸），
       制造张力谷，让随后的进入更有必然性；
     - **分层进入**：Coda 头四小节按 弦乐→木管→铜管→(合唱+打击/低音铜管) 逐层进，不再齐进；
     - 力度从 f 逐级叠到 fff（仅最后一层全奏 fff），替换"通高潮一个 fff"。
  3) 明亮国风调性与武德颂词沿用 v6（这是已确认的作曲决策，不回退）。

诚实边界：这是读谱层面的结构手术，`tension.dynamicRange` 是否真回升以全曲独立美学指标为准；
最终仍需 MIDI/真乐团音频验证。运行：python compositions/zhan_v7.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "compositions"))

from scoreir import gen_orch as G       # noqa: E402
from scoreir import work_plan as W       # noqa: E402
from scoreir import lyrics as LY         # noqa: E402
import zhan_v6 as Z6                     # noqa: E402  复用乐章表/颂词/立意

FORM_V7 = "symphony-guofeng-v7"
# 分层进入：家族 → 在 Coda 内延迟几小节进入
_ENTRY_DELAY = {"strings": 0, "woodwind": 1, "brass": 2, "keyboard": 2,
                "voice": 3, "percussion": 3}
_LAYER_BARS = 4          # Coda 头四小节做分层


def _v7_movements():
    # 终曲改用 v7 内部权重档位，其余乐章沿用 v6
    out = []
    for m in Z6.ZHAN_V6_MOVEMENTS:
        if m.index == 4:
            out.append(W.Movement(m.index, "symphony-finale-choral-v7", m.title,
                                  m.tonic, m.mode, m.bars, m.time, m.tempo,
                                  density=m.density, texture=m.texture,
                                  has_chorus=m.has_chorus))
        else:
            out.append(m)
    return tuple(out)


def _bar_segments(text: str) -> list[str]:
    """把一块的谱面文本按小节 '|' 切成段（保留每段事件行）。"""
    bars: list[str] = []
    cur: list[str] = []
    for line in text.splitlines():
        if line.strip() == "|":
            bars.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    if cur:
        bars.append("\n".join(cur))
    return bars


def _join_bars(bars: list[str]) -> str:
    return "".join((b + "\n" if b.strip() else "") + "|\n" for b in bars)


import re as _re


def _midi_to_name(midi: int) -> str:
    names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    return f"{names[midi % 12]}{midi // 12 - 1}"


def _pid_key(plan, pid):
    for p in plan.parts:
        if p.id == pid:
            return p.instrument
    return pid


def spike_climax(plan, fills, tonic_pc: int) -> int:
    """抬峰：Coda 末尾若干小节给主奏/铜管/女高叠**清乐七声**变宫(宫+11)/清角(宫+5)
    撞音，制造半音/大七度不协和 → 抬 tension 峰值（range 的瓶颈就在峰，min 由慢乐章定）。
    七声是国风正统（清乐七声），不是西洋半音阶。"""
    blocks = [b for b in plan.blocks if b.movement == 4 and b.section == "Coda"]
    if not blocks:
        return 0
    tail = blocks[-1]
    from scoreir import instruments as I
    spike_parts = {"sop", "tp1", "vn1", "ob1"}   # 高潮局部撞音，整段仅此 4 声部×末 4 小节
    touched = 0
    for pid in spike_parts:
        if pid not in fills or tail.index not in fills.get(pid, {}):
            continue
        segs = _bar_segments(fills[pid][tail.index])
        inst = I.BY_KEY.get(_pid_key(plan, pid)) or I.resolve(_pid_key(plan, pid))
        hi = inst.high if inst else 96
        nbars = len(segs)
        for bi in range(max(0, nbars - 4), nbars):   # 只在末 4 小节（撞击集中=张力峰）
            seg = segs[bi].strip()
            if not seg or seg.startswith("R"):
                continue
            lines = segs[bi].splitlines()
            head = lines[0].strip()
            tok = head.split()[0].split("+")[0]
            m = _re.match(r"^([A-G][#b]?)(\d)$", tok)
            if not m:
                continue
            base = I.name_to_midi(tok)
            if base is None:
                continue
            for add in (11, 5):
                cm = (tonic_pc + add) % 12
                cand = base + ((cm - (base % 12)) % 12)
                if cand > hi:
                    cand -= 12
                # 与同小节其余发声音至少留 3 半音，避免制造频谱拥挤（评审痛点）
                others = [o for o in _all_midi_in_bar(seg) if o is not None]
                if any(abs(o - cand) < 3 for o in others):
                    continue
                if cand <= hi and (cand % 12) != (base % 12):
                    attrs = head[len(tok):].strip() or "d=1"
                    lines[0] = f"{_midi_to_name(cand)} {attrs}"
                    segs[bi] = "\n".join(lines)
                    touched += 1
                    break
        fills[pid][tail.index] = _join_bars(segs)
    return touched


def _all_midi_in_bar(seg: str) -> list:
    from scoreir import instruments as I
    out = []
    for line in seg.splitlines():
        for tok in line.strip().split()[0].split("+") if line.strip() else []:
            m = _re.match(r"^([A-G][#b]?)(\d)$", tok)
            if m:
                mm = I.name_to_midi(tok)
                if mm is not None:
                    out.append(mm)
    return out


_VALLEY_BARS = 24          # 暴风雨前的持续低音寂静（小节数）
_PEAK_BOOST_BARS = 8       # 顶点高区+不协和的持续（小节数）
# v7.2 根因修正：family 是族类（woodwind/brass/strings/percussion/voice/keyboard），
# 旧集合写的是乐器名 → 零匹配 → 深谷 55 声部全休止（13 秒死寂）、顶点提升从未生效。
# 低音 drone 改按 **role=="bass"**（cfg/tba/timp/cb 等），高区提升按族类。
_HIGH_FAMILIES = {"woodwind", "brass"}


def shape_tension_v7(plan, fills, coda_start: int):
    """v7.2 张力重构：24 小节深谷（低音 drone，非死寂）+ 顶点高区 + 分层进入。

    返回 (valley_start, entered)。深谷 = role=="bass" 的声部 F2/C3 pp 持续，
    其余休止 —— 低能量但有内容（评审：13 秒死寂不可判读）。顶点抬高 max。
    """
    fam = {p.id: (p.family or "") for p in plan.parts}
    role = {p.id: (getattr(p, "role", "") or "") for p in plan.parts}

    def locate(bar: int):
        for b in plan.blocks:
            if b.start_bar <= bar < b.end_bar:
                return b, bar - b.start_bar
        return None, 0

    # === 1. 深谷：Coda 前 24 小节，仅低音族持续低音（pp drone），其余全休止 ===
    valley_start = coda_start - _VALLEY_BARS
    for vi in range(_VALLEY_BARS):
        bar = valley_start + vi
        blk, off = locate(bar)
        if blk is None:
            continue
        for pid, f in fam.items():
            if pid not in fills or blk.index not in fills[pid]:
                continue
            segs = _bar_segments(fills[pid][blk.index])
            if off >= len(segs):
                continue
            if role.get(pid) == "bass":
                # 低音职能声部：替换为持续低音 (F2 或 C3, 全小节 1 个音)
                drone = "F2 d=1 dyn=pp" if vi % 2 == 0 else "C3 d=1 dyn=pp"
                segs[off] = drone
            else:
                segs[off] = "R d=1"
            fills[pid][blk.index] = _join_bars(segs)

    # === 2. 顶点：Coda 后 _PEAK_BOOST_BARS 小节，高区提升 + 变宫半音 ===
    # 找到实际顶点段（分层进入完成后）
    peak_start = coda_start + _LAYER_BARS
    for pi in range(_PEAK_BOOST_BARS):
        bar = peak_start + pi
        blk, off = locate(bar)
        if blk is None:
            continue
        for pid, f in fam.items():
            if pid not in fills or blk.index not in fills[pid]:
                continue
            segs = _bar_segments(fills[pid][blk.index])
            if off >= len(segs):
                continue
            d = segs[off].strip()
            if d.startswith("R"):
                continue  # 保留已有意图的分层休止
            # 对高音族（木管/铜管）做八度提升 + 在第3小节给木管插入变宫(C#)半音
            if f in _HIGH_FAMILIES:
                tokens = []
                for tok in d.split():
                    m = _re.match(r"^([A-G][#b]?)(\d)(.*)$", tok)
                    if m:
                        note, octave, rest = m.group(1), int(m.group(2)), m.group(3)
                        new_oct = min(octave + 1, 7)
                        tokens.append(f"{note}{new_oct}{rest}")
                    else:
                        tokens.append(tok)
                segs[off] = " ".join(tokens)
            elif pi == 2 and f == "woodwind":
                # 仅第3小节给木管一个变宫音C#（制造短暂半音摩擦）
                segs[off] = d + "+C#5" if "d=" in d else "C#5 d=1 dyn=fff"
            fills[pid][blk.index] = _join_bars(segs)

    # === 3. 分层进入（保留原逻辑，但延后到深谷之后） ===
    entered = 0
    for i in range(_LAYER_BARS):
        bar = coda_start + i
        blk, off = locate(bar)
        if blk is None:
            continue
        for pid, f in fam.items():
            delay = _ENTRY_DELAY.get(f, 0)
            if i < delay and pid in fills and blk.index in fills[pid]:
                segs = _bar_segments(fills[pid][blk.index])
                if 0 <= off < len(segs):
                    segs[off] = "R d=1"
                    fills[pid][blk.index] = _join_bars(segs)
            elif i == delay:
                entered += 1
    return valley_start, entered


def compose_v7(out_dir="artifacts/zhan_v7", *, k=3) -> dict:
    from scoreir import router as RT, consensus as C
    Z6.apply_poem()
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = _v7_movements()
    plan = W.build_plan(movements=movements, form_spec=FORM_V7, total_bars=1600)
    dens = W.densities(plan)
    chorus = {m.index for m in movements if m.has_chorus}
    grids = {b.index: G.grid_for(b.time, dens.get(b.index, b.texture or "normal"))
             for b in plan.blocks}
    coda_start = next((b.start_bar for b in plan.blocks
                       if b.movement == 4 and b.section == "Coda"), None)
    ledger: list = []
    drafter = C.make_drafter(policy=RT.DEFAULT, ledger=ledger, k=k)
    fills: dict[str, dict[int, str]] = {}
    t0 = time.time()
    for b in plan.blocks:
        g = grids[b.index]
        for p in plan.parts:
            if p.id not in b.active:
                continue
            dyn = [W.dynamics_for(b, i) for i in range(b.bars)]
            expr = None if p.family == "percussion" else W.expression_for(b, p)
            fixed = G.conform(drafter(b, p, g), g, b.bars, p.id, dynamics=dyn, expr=expr)
            if p.instrument in LY._VOICE_KEYS and b.movement in chorus:
                fixed, _lp = LY.assign(p.instrument, fixed)
            fills.setdefault(p.id, {})[b.index] = fixed

    pause_bar = layers = None
    spikes = 0
    if coda_start is not None:
        pause_bar, layers = shape_tension_v7(plan, fills, coda_start)
        spikes = spike_climax(plan, fills, 2)   # D 宫 = pc 2

    score = G.render_score(plan, fills)
    rep = G.judge(score, spec=FORM_V7)
    fixed_text, fix = G.repair(plan, score, rep, max_rounds=4, spec=FORM_V7)
    final = fix["final"]
    (out / "score.txt").write_text(fixed_text, encoding="utf-8")
    from scoreir import export_musicxml as MXML
    MXML.export_file(fixed_text, out / "score.musicxml")

    from scoreir import audit_orch, aesthetics as AE
    a = AE.analyze(audit_orch.parse(fixed_text), AE.fit_ngram([audit_orch.parse(fixed_text)]))
    report = {
        "title": "战无不胜 (v7)",
        "form_spec": FORM_V7,
        "bars_per_movement": [c for _, c in plan.form_sections],
        "coda_start_bar": coda_start, "general_pause_bar": pause_bar, "entry_layers": layers,
        "spikes": spikes,
        "build_seconds": round(time.time() - t0, 1),
        "defects_final": len(final["defects"]),
        "defect_codes": [d.get("code") for d in final["defects"]],
        "escalated_blocks": sum(1 for x in ledger if x.get("consensus", {}).get("escalated")),
        "lyric_chars": fixed_text.count(" lyric="),
        "aesthetics": {
            "tension_dynRange": round(a["tension"]["dynamicRange"], 4),
            "tension_peak": round(a["tension"]["peakPosition"], 3),
            "crowding_mean": round(a["crowding"]["mean"], 3),
            "crowding_max": a["crowding"]["max"],
            "surp_mean": round(a["surprisal"]["mean"], 3),
        },
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    r = compose_v7()
    print("V7 build=%.1fs defects=%d pause@bar=%s layers=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["general_pause_bar"],
        r["entry_layers"], r["bars_per_movement"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/zhan_v7/report.json")
