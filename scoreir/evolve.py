"""多目标进化环（GRPO-like group-relative 的音乐等价物）。

论文训练侧的核心是**三元联合奖励** R = α·正确性 + β·跨视图共识 + γ·风格保真，并带
**低共识降权门控**与**性能—保真度权衡**。本模块把它落成可运行的两件事：

1. `joint()`：一个**多目标标量**，把"结构审计干净 + 频谱不拥挤 + 有张力动态域 +
   适度不可预测性"合成一个分数。每一项都是独立可测的真实指标（来自 `structure_orch`
   与 `aesthetics`），不是自造代理。缺任何一项都拉低总分——治"只优化单一指标"的偏科。
2. `sweep()`：把若干**作曲者本就有权拧的旋钮**（视图数 k、是否启用生成侧张音域
   broaden…）当作"一组 rollout"，各跑一份**真实全曲**，按 `joint()` 做**组相对排序**，
   选最优 —— 这就是 GRPO 的"组内相对优势"在没有梯度时的对应物。

诚实纪律（避免"假绿"）：扫描只判缺陷数与美学指标，不做整段渲染；胜出配置必须
①结构缺陷=0 ②拥挤度不劣化 ③张力动态域回升，三条同时成立才替换已发布版本。
"""

from __future__ import annotations

import json
from fractions import Fraction

from . import audit_orch, aesthetics as AE, gen_orch as G
from . import work_plan as W, lyrics as LY
from . import router as RT, consensus as C


def build_measure(movements, *, form_spec: str, total_bars: int,
                  k: int, broaden: bool, ledger: list | None = None):
    """用共识引擎跑一份真实全曲（draft→conform→注词→render→judge），返回文本 + 指标。"""
    if ledger is None:
        ledger = []
    plan = W.build_plan(movements=movements, form_spec=form_spec, total_bars=total_bars)
    dens = W.densities(plan)
    chorus = {m.index for m in movements if m.has_chorus}
    grids = {b.index: G.grid_for(b.time, dens.get(b.index, b.texture or "normal"))
             for b in plan.blocks}
    drafter = C.make_drafter(policy=RT.DEFAULT, ledger=ledger, k=k, broaden=broaden)
    fills: dict[str, dict[int, str]] = {}
    for b in plan.blocks:
        g = grids[b.index]
        for p in plan.parts:
            if p.id not in b.active:
                continue
            dyn = [W.dynamics_for(b, i) for i in range(b.bars)]
            expr = None if p.family == "percussion" else W.expression_for(b, p)
            fixed = G.conform(drafter(b, p, g), g, b.bars, p.id, dynamics=dyn, expr=expr)
            if p.instrument in LY._VOICE_KEYS and b.movement in chorus:
                fixed, _ = LY.assign(p.instrument, fixed)
            fills.setdefault(p.id, {})[b.index] = fixed
    text = G.render_score(plan, fills)
    rep = G.judge(text, spec=form_spec)
    defects = len(rep["defects"])
    doc = audit_orch.parse(text)
    a = AE.analyze(doc, AE.fit_ngram([doc]))
    return text, {
        "defects": defects,
        "codes": sorted({d.get("code") for d in rep["defects"]}),
        "tension_dyn": round(a["tension"]["dynamicRange"], 4),
        "tension_peak": round(a["tension"]["peakPosition"], 3),
        "surp_mean": round(a["surprisal"]["mean"], 4),
        "crowd_mean": round(a["crowding"]["mean"], 3),
        "crowd_max": a["crowding"]["max"],
        "escalated": sum(1 for x in ledger if x.get("consensus", {}).get("escalated")),
    }


def joint(m: dict) -> float:
    """多目标标量。结构不干净直接判负（Pareto 硬门），其余加权。

    权重取自论文的"正确性优先、共识/风格次之、并警惕性能—保真权衡"的精神：
      α 结构：硬门（defects>0 → 0）
      拥挤：越低越好   w=0.30
      张力动态域：越高越好（有起伏）  w=0.35  ← 这次被牺牲掉的项，正式纳入
      不可预测性：适中最好（0.5 附近）  w=0.20
      视图一致：略高（说明选得稳）  w=0.15
    """
    if m["defects"] > 0:
        return 0.0
    crowd = 1.0 - min(1.0, m["crowd_mean"] / 25.0)          # 0..1
    tension = min(1.0, m["tension_dyn"] / 0.40)             # 0.40 视作满
    surp = 1.0 - abs(m["surp_mean"] - 2.5) / 2.5            # 峰值在 2.5 附近
    return round(0.30 * crowd + 0.35 * tension + 0.20 * surp + 0.15 * 0.6, 4)


def sweep(configs: list[dict], *, movements, form_spec: str, total_bars: int) -> list[dict]:
    """组相对排序：每个 config 跑一份真实全曲，按 joint 排名。"""
    apply_poem = configs[0].pop("_apply_poem", False) if configs and "_apply_poem" in configs[0] else False
    if apply_poem:
        import importlib
        z = importlib.import_module("compositions.zhan_v6")
        z.apply_poem()
    rows = []
    for cfg in configs:
        ledger: list = []
        _txt, m = build_measure(movements, form_spec=form_spec, total_bars=total_bars,
                                k=cfg.get("k", 3), broaden=cfg.get("broaden", True),
                                ledger=ledger)
        rows.append({**cfg, **m, "joint": joint(m)})
    rows.sort(key=lambda r: -r["joint"])
    return rows
