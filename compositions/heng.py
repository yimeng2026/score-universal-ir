# -*- coding: utf-8 -*-
"""《衡》XI —— 拱形对称交响诗（arch form，范式采样：对称结构）。

立意（Bartók 签名范式）
--------------------
五段回文 A-B-C-B'-A'：B'/A' 的内容是 B/A 的**真实镜像复用**（小节序
反转 + 力度对称），中心段反拱——最小编制（独奏贴话）放在结构核心，
拱的支点是空的。对称即结构：不需要"发展"，只需要"平衡"。

调性：F 商（E 宫系统）。拱的对称性可判定：内容面读数应诚实反映
镜像（低），而非惩罚对称——这是 growth v3 取舍契约的实测。
运行：python compositions/heng.py   （产出 artifacts/heng/）
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "compositions"))

from scoreir import gen_orch as G                      # noqa: E402
from scoreir import work_plan as W                     # noqa: E402
from scoreir import router as RT                       # noqa: E402
from scoreir import consensus as C                     # noqa: E402
import zhan_v7 as Z7                                   # noqa: E402  谱面文本工具

FORM = "symphony-heng"
MV_TONIC, MV_MODE = "F", "shang"
MIRROR = {"HengA2": ("HengA", "mf"), "HengB2": ("HengB", "f")}   # 镜像目标段 + 对称力度
DYN = {"HengA": "mf", "HengB": "f", "HengC": "pp", "HengB2": "f", "HengA2": "mf"}


def _set_dyn(seg: str, new_dyn: str) -> str:
    lines = []
    for ln in seg.splitlines():
        s = ln.strip()
        if not s:
            lines.append(ln)
            continue
        toks = [t for t in s.split() if not t.startswith("dyn=")]
        lines.append(" ".join(toks) + f" dyn={new_dyn}")
    return "\n".join(lines)


def mirror(plan, fills) -> dict:
    """回文镜像：B'/A' ← B/A 的小节序反转 + 力度对称。"""
    stat = {"mirrored_parts": 0, "mirror_bars": 0}
    for target, (source, dyn) in MIRROR.items():
        src_blocks = {b.index: b for b in plan.blocks if b.section == source}
        dst_blocks = [b for b in plan.blocks if b.section == target]
        for p in plan.parts:
            for db in dst_blocks:
                if p.id not in fills or db.index not in fills[p.id]:
                    continue
                # 找长度匹配的源块（取最后一个；蓝图权重同段等长）
                sbs = [src_blocks[i] for i in sorted(src_blocks, reverse=True)]
                src_segs = None
                for sb in sbs:
                    if p.id in fills and sb.index in fills[p.id]:
                        src_segs = Z7._bar_segments(fills[p.id][sb.index])
                        break
                if not src_segs:
                    continue
                segs = Z7._bar_segments(fills[p.id][db.index])
                for bi in range(len(segs)):
                    ri = len(src_segs) - 1 - bi
                    if ri < 0 or not src_segs[ri].strip():
                        continue
                    segs[bi] = _set_dyn(src_segs[ri], dyn)
                    stat["mirror_bars"] += 1
                fills[p.id][db.index] = Z7._join_bars(segs)
                stat["mirrored_parts"] += 1
    return stat


def center_dyn(plan, fills) -> int:
    """中心段 C：反拱最弱（pp），与两侧对称。"""
    n = 0
    for b in plan.blocks:
        if b.section != "HengC":
            continue
        for p in plan.parts:
            if p.family == "percussion" or p.id not in fills \
                    or b.index not in fills[p.id]:
                continue
            segs = Z7._bar_segments(fills[p.id][b.index])
            for bi, seg in enumerate(segs):
                if seg.strip() and not seg.strip().startswith("R"):
                    segs[bi] = _set_dyn(segs[bi], DYN["HengC"])
                    n += 1
            fills[p.id][b.index] = Z7._join_bars(segs)
    return n


def compose_heng(out_dir="artifacts/heng", *, k=3) -> dict:
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)
    movements = (
        W.Movement(1, "poem-arch", "衡（单乐章拱形）", MV_TONIC, MV_MODE,
                   580, "4/4", "♩=72", density="normal", texture="normal"),
    )
    plan = W.build_plan(movements=movements, form_spec=FORM, total_bars=580,
                        orch_profile="default")
    plan.title = "衡"
    dens = {b.index: movements[b.movement - 1].density for b in plan.blocks}
    grids = {b.index: G.grid_for(b.time, dens.get(b.index, b.texture or "normal"))
             for b in plan.blocks}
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
            fixed = G.conform(drafter(b, p, g), g, b.bars, p.id,
                              dynamics=dyn, expr=expr)
            fills.setdefault(p.id, {})[b.index] = fixed

    shape = mirror(plan, fills)
    center = center_dyn(plan, fills)

    score = G.render_score(plan, fills)
    rep = G.judge(score, spec=FORM)
    fixed_text, fix = G.repair(plan, score, rep, max_rounds=4, spec=FORM)
    final = fix["final"]
    (out / "score.txt").write_text(fixed_text, encoding="utf-8")
    from scoreir import export_musicxml as MXML
    MXML.export_file(fixed_text, out / "score.musicxml")

    from scoreir import audit_orch, aesthetics as AE
    a = AE.analyze(audit_orch.parse(fixed_text),
                   AE.fit_ngram([audit_orch.parse(fixed_text)]))
    report = {
        "title": "衡 (XI)",
        "form_spec": FORM,
        "tonality": f"{MV_TONIC} {MV_MODE}（五段回文 A-B-C-B'-A'）",
        "bars": [c for _, c in plan.form_sections],
        "arch": {**shape, "center_dyn_bars": center},
        "build_seconds": round(time.time() - t0, 1),
        "defects_final": len(final["defects"]),
        "defect_codes": [d.get("code") for d in final["defects"]],
        "aesthetics": {
            "tension_dynRange": round(a["tension"]["dynamicRange"], 4),
            "tension_peak": round(a["tension"]["peakPosition"], 3),
            "crowding_mean": round(a["crowding"]["mean"], 3),
            "crowding_max": a["crowding"]["max"],
            "surp_mean": round(a["surprisal"]["mean"], 3),
        },
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False,
                                                indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    r = compose_heng()
    print("HENG build=%.1fs defects=%d arch=%s bars=%s" % (
        r["build_seconds"], r["defects_final"], r["arch"], r["bars"]))
    print("aest:", json.dumps(r["aesthetics"]))
    print("report -> artifacts/heng/report.json")
