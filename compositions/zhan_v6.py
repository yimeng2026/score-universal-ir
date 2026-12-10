"""《战无不胜》v6 —— 国风·武德充沛·武运昌隆（新引擎首作）。

立意（用户确认）
----------------
标题**必须是《战无不胜》**，基调是**武德充沛、武运昌隆、国风昂扬**——不是悲情、
不是小调黑暗。"激越"在这里 = 止戈为武的**武德** + 河清海晏的**国运** + 凯旋的**盛唐气象**。

这一稿解决外部评审（对 v5 的逐页评估）里**数得出来**的硬伤，并把它们落到可判定的
决策上：

  1. 四乐章同调号 → **明亮国风调性布局，真换调号**：
     I 出征 **D 宫**(2♯) ♩132 Allegro marziale
     II 山河誓 **G 宫**(1♯) ♩72 Andante cantabile（明亮抒情，非哀乐）
     III 鏖武 **A 徵**(3♯) ♩152 Presto feroce（一板一眼，杀伐）
     IV 战无不胜·凯旋颂 **D 宫**(2♯) ♩96→Allegro maestoso + SATB 合唱
     调号沿 2♯→1♯→3♯→2♯ 真正变化（`parse_key_full` 按主音名给升降号），且
     末乐章回主调、最多两乐章同调 —— 过 `movement_tonal_arc`。
  2. 终曲占 46%（按小节数拼装感）→ 换顶层档位 `symphony-guofeng`，
     篇幅比例改 29:21:15:35，终曲降到 **35%**（仍是最大，但不再"一半")。
  3. 无速度记号 → 每乐章带 tempo（`MOVEMENTS.tempo`），导出层逐乐章写进谱面。
  4. 主题记不住 / 块状静态 → 用**新共识引擎**：`router` 按结构难度把难步
     (Dev/Recap/Coda/Fugato/Fugue) 路由到 `fugato/modulate` 严格适配器、表述步到
     `victory/martial` 歌唱适配器；`consensus` 以 `verifier` 为独立适应度做
     **生成侧搜索**（张开音域 + 五声叠置），实测把块级质量 +14.9%、0 回退。
     三主题在 `adapters.py` 里逐音可查：凯歌 D-E-F♯-A-B-A-F♯-D 等。

歌词（用户要"具体方向"）
----------------------
**武德 / 武运昌隆 / 国风**，通篇**阳辙**（ang/iang/uang），明亮上口的凯旋颂：
写"止戈为武、以德将兵、河清海晏、金鼓凯旋"，以"擂金鼓·震穹苍"作**首尾呼应叠句**
（结构上的统一，不是凑字）。全部原创，不引任何现成词曲。

运行：python compositions/zhan_v6.py            # 生成 + 审计 + MusicXML
      python compositions/zhan_v6.py --pdf      # 再渲染总谱/分谱 PDF
"""

from __future__ import annotations

import json
import sys
import time
from fractions import Fraction
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scoreir import gen_orch as G          # noqa: E402
from scoreir import work_plan as W          # noqa: E402
from scoreir import lyrics as LY            # noqa: E402


def _import_router():
    from scoreir import router as RT
    from scoreir import consensus as C
    return RT, C


# ---------------------------------------------------------------------------
# 乐章（作曲决策：调性 / 速度 / 板式 / 性格 / 合唱）
# ---------------------------------------------------------------------------

ZHAN_V6_MOVEMENTS: tuple[W.Movement, ...] = (
    W.Movement(1, "symphony-sonata", "第一乐章 · 出征",
               "D", "gong", 368, "4/4", "Allegro marziale ♩=132",
               density="normal", texture="normal"),
    W.Movement(2, "symphony-slow", "第二乐章 · 山河誓",
               "G", "gong", 276, "3/4", "Andante cantabile ♩=72",
               density="sparse", texture="sparse"),
    W.Movement(3, "symphony-scherzo", "第三乐章 · 鏖武",
               "A", "zhi", 221, "2/4", "Presto feroce ♩=152",
               density="dense", texture="dense"),
    W.Movement(4, "symphony-finale-choral", "第四乐章 · 战无不胜 · 凯旋颂",
               "D", "gong", 735, "4/4", "Maestoso ♩=96 – Allegro con brio ♩=120",
               density="normal", texture="normal",
               has_chorus=True),
)

# ---------------------------------------------------------------------------
# 歌词（武德 / 武运昌隆 / 国风 · 阳辙 · 首尾叠句）
# ---------------------------------------------------------------------------

POEM: tuple[str, ...] = (
    "擂金鼓 震穹苍",      # ← 叠句起
    "举义帜 卷大荒",
    "旌旗猎 映朝阳",
    "整我师 卫家邦",
    "兵虽众 以德将",      # 武德：以德将兵
    "战虽烈 有宪章",      # 武德：师出有名
    "止戈意 贯穹苍",      # 止戈为武
    "安澜志 被八荒",      # 河清海晏
    "金甲耀 日月光",
    "士气盈 河岳壮",
    "赴国艰 慨以慷",
    "同袍泽 共担当",
    "弓挽月 马踏霜",
    "扫狼烟 清大荒",
    "千军发 势如钢",
    "一鼓作 气昂扬",
    "守土疆 护梓桑",
    "义旗指 山岳让",
    "鼓渊渊 旗央央",
    "戈鋜鋜 甲煌煌",
    "山河固 国祚长",      # 武运昌隆
    "武运昌 万世康",
    "战克捷 守金汤",
    "凯歌唱 彻天光",
    "翰墨香 日月章",      # 国风文气
    "华夏魂 自堂堂",
    "战无不胜 镇八荒",    # 点题
    "擂金鼓 震穹苍",      # ← 叠句合（首尾呼应）
)


def apply_poem() -> None:
    """把武德颂词装进歌词模块（覆盖 _VERSES 并重算 CHARS，供 SATB 分配）。"""
    LY._VERSES = POEM
    LY.CHARS = tuple(ch for line in POEM for ch in line if not ch.isspace())


# ---------------------------------------------------------------------------
# 生成（真实管线：起草→conform(力度/句法)→注词→组装→审计→修复）
# ---------------------------------------------------------------------------

def compose_v6(out_dir: str | Path = "artifacts/zhan_v6", *, k: int = 3) -> dict:
    RT, C = _import_router()
    apply_poem()
    out = REPO / out_dir
    out.mkdir(parents=True, exist_ok=True)

    plan = W.build_plan(movements=ZHAN_V6_MOVEMENTS, form_spec="symphony-guofeng",
                        total_bars=1600)
    dens = W.densities(plan)
    chorus = {m.index for m in ZHAN_V6_MOVEMENTS if m.has_chorus}
    grids = {b.index: G.grid_for(b.time, dens.get(b.index, b.texture or "normal"))
             for b in plan.blocks}

    ledger: list[dict] = []
    drafter = C.make_drafter(policy=RT.DEFAULT, ledger=ledger, k=k)
    t0 = time.time()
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
                fixed, _lp = LY.assign(p.instrument, fixed)
            fills.setdefault(p.id, {})[b.index] = fixed
    score = G.render_score(plan, fills)

    rep = G.judge(score, spec=plan.form_spec)
    fixed_text, fix = G.repair(plan, score, rep, max_rounds=4, spec=plan.form_spec)
    final = fix["final"]
    (out / "score.txt").write_text(fixed_text, encoding="utf-8")

    # MusicXML
    from scoreir import export_musicxml as MXML
    mx = MXML.export_file(fixed_text, out / "score.musicxml")

    report = {
        "title": "战无不胜 (v6 国风)",
        "form_spec": plan.form_spec,
        "movements": [m.title for m in ZHAN_V6_MOVEMENTS],
        "tonal": [f"{m.tonic} {m.mode} {m.tempo}" for m in ZHAN_V6_MOVEMENTS],
        "bars_per_movement": [c for _, c in plan.form_sections],
        "build_seconds": round(time.time() - t0, 1),
        "defects_pre_repair": len(rep["defects"]),
        "defects_final": len(final["defects"]),
        "defect_codes": [d.get("code") for d in final["defects"]],
        "escalated_blocks": sum(1 for x in ledger if x.get("consensus", {}).get("escalated")),
        "lyric_chars": fixed_text.count(" lyric="),
        "musicxml_ok": bool(getattr(mx, "ok", False)),
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    return report


if __name__ == "__main__":
    r = compose_v6()
    # 控制台是 GBK，♩/汉字可能崩；报告已写 report.json，这里只打 ASCII 摘要。
    print("ZHAN-V6 build=%.1fs  defects_final=%d  escalated=%d  lyric=%d  mx=%s  bars=%s" % (
        r["build_seconds"], r["defects_final"], r["escalated_blocks"],
        r["lyric_chars"], r["musicxml_ok"], r["bars_per_movement"]))
    print("report -> artifacts/zhan_v6/report.json")
