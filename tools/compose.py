#!/usr/bin/env python
"""作品编排器：计划 → 生成 → 审计 → 修复 → 交付。

这是 #31 与 #32 的接缝。前面几层各管一段：
    work_plan   四乐章 + SATB 的编制与 8 小节块计划（结构由判据的蓝图决定）
    gen_orch    网格、conform、judge、repair
    export_musicxml  总谱实音 / 分谱移调
这一层把它们串成一次可复现的运行，并把**账**记全：哪一块用了哪个起草器、
审计报了什么、修复轮了几轮、最终还剩什么。

为什么生成要批量
----------------
计划是 211 块 × 52 个活跃 part ≈ 10988 个「块-part」组合。逐条调用自回归模型
（每条 900 token）单条 1–2 秒，串行要 3–6 小时；批量（32 条一炉）只要十几分钟。
所以这里先收集全部组合、批量生成、再统一 conform —— 而不是照 `gen_orch.build`
那样一条一条调。

用法：
    python tools/compose.py --out artifacts/work [--drafter model|pedal|rest|llm]
                            [--ckpt path.pt] [--movements 1,2,3,4]

--drafter llm 用 scoreir.llm 的密钥池（仓库外 ~/.scoreir/keys.json）并发起草：
每个块-part 一次 chat，失败或空回复显式回退到 pedal 并记账。审计/修复/导出
与本地模型走完全相同的下游。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scoreir import audit_orch                      # noqa: E402
from scoreir import export_musicxml as X            # noqa: E402
from scoreir import gen_orch as G                   # noqa: E402
from scoreir import instruments as I                # noqa: E402
from scoreir import lyrics as LY                  # noqa: E402
from scoreir import tokenizer_orch as T             # noqa: E402
from scoreir import work_plan as W                  # noqa: E402


def _prompt(block: G.Block, part: G.PartPlan) -> str:
    """与 `gen_orch.make_model_drafter` 的提示逐字一致 —— 训练时就是这么喂的。"""
    return (
        f"# task: orchestrate\n"
        f"# key: {block.key}\n# time: {block.time}\n"
        f"# bars: {block.bars}\n"
        f"# chords: {' '.join(block.chords)}\n"
        f"# part: {part.id}\n# instrument: {part.instrument}\n"
    )


def batch_draft(model, vocab: T.Vocab, jobs: list[tuple[G.Block, G.PartPlan]],
                *, max_new: int, batch_size: int, temperature: float, top_k: int,
                device: str) -> list[str]:
    """批量自回归生成。返回与 jobs 等长的谱面文本列表。

    短提示补 PAD 到等长，生成时屏蔽 PAD/BOS；生成完按各自提示长度截断。
    """
    import torch

    forbid = tuple(vocab.index[t] for t in (T.PAD, T.BOS) if t in vocab.index)
    stop_id = vocab.index[T.EOS]
    out: list[str] = []

    for i in range(0, len(jobs), batch_size):
        chunk = jobs[i:i + batch_size]
        prompts = [T.tokenize(_prompt(b, p), vocab) for b, p in chunk]
        n = max(len(x) for x in prompts)
        pad = vocab.index[T.PAD]
        x = torch.full((len(chunk), n), pad, dtype=torch.long, device=device)
        for j, ids in enumerate(prompts):
            x[j, :len(ids)] = torch.tensor(ids, dtype=torch.long, device=device)
        gen = model.generate(x, max_new=max_new, temperature=temperature,
                            top_k=top_k, stop_id=stop_id, forbid=forbid)
        for j, ids in enumerate(prompts):
            tail = gen[j].tolist()[n:]
            out.append(T.detokenize(tail, vocab))
        print(f"  生成 {min(i + batch_size, len(jobs))}/{len(jobs)}", flush=True)
    return out


def batch_draft_llm(jobs: list[tuple[G.Block, G.PartPlan]],
                    grids: dict[int, list[Fraction]], *, max_workers: int = 8,
                    max_tokens: int = 900, temperature: float | None = None,
                    model: str = ""
                    ) -> tuple[list[str], dict]:
    """用 LLM 密钥池并发起草。返回 (谱面文本列表, 账)。

    并发靠 KeyPool 自己的在途计数挑最闲的 key；每把 key 独立 Slot，
    所以 max_workers 可以大于 key 数而不冲突。失败全部显式记账并回退 pedal。
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from scoreir import llm as LL
    from scoreir import llm_drafter as LD

    cfg = LL.load_config()
    if not cfg.ready or not cfg.entries:
        raise RuntimeError("没有可用的 LLM 密钥（~/.scoreir/keys.json 或 SCOREIR_LLM_KEYS）")
    if model:
        cfg.model = model
    client = LL.Client(cfg)
    print(f"LLM：{len(cfg.entries)} 把密钥 / {cfg.model} / 并发 {max_workers}", flush=True)

    results: list[str | None] = [None] * len(jobs)
    # 共享账 + 锁：并发下 Ledger 的计数必须无丢失。
    import threading
    led = LD.Ledger()
    led_lock = threading.Lock()
    d = LD.make_llm_drafter(client, max_tokens=max_tokens,
                            temperature=temperature, ledger=led)

    from scoreir import gonggu as GG

    def one(i: int) -> tuple[int, str]:
        b, p = jobs[i]
        # 打击乐不走 LLM：锣鼓经由代码模板生成（唯一事实源），
        # 省 API 调用，且节奏型真正落地而不是裸音高。
        if p.family == "percussion":
            if p.instrument == "timpani":
                # 定音鼓有音高：用当前调性主音（key 的第一段）作为击打音
                tonic = b.key.replace("-", " ").split()[0]
                pit = f"{tonic}2"
            else:
                pit = "C4"  # 无音高乐器：固定打击位标记（渲染器画 X 符头）
            return i, GG.gonggu_drafter(b, p, grids[b.index], pitch=pit)
        return i, d(b, p, grids[b.index])

    done = 0
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(one, i) for i in range(len(jobs))]
        for f in as_completed(futs):
            try:
                i, text = f.result()
            except Exception as exc:
                # make_llm_drafter 内部已回退，这里只在它自己也崩时兜底。
                with led_lock:
                    led.errors.append(f"worker: {type(exc).__name__}: {exc}"[:120])
                raise
            results[i] = text
            done += 1
            if done % 200 == 0 or done == len(jobs):
                print(f"  起草 {done}/{len(jobs)}（回退 {led.fallbacks}）", flush=True)

    return [r for r in results], led.as_dict()


def slice_bars(text: str, lo: int, hi: int) -> str:
    """从总谱文本里切出 [lo, hi) 小节，保留全部 part 与谱头。

    总谱渲染是内存大户：55 行谱表 × 420 小节就把进程撑爆过一次。
    按乐章分册既绕开这个限制，也符合实际排练的做法（指挥不会拿一整本 1600 小节
    的总谱上台）。
    """
    out: list[str] = []
    bar = 0
    for line in text.splitlines():
        if line.startswith("#"):
            out.append(line)
            continue
        if line == "|":
            bar += 1
            if lo < bar <= hi:
                out.append(line)
            continue
        if lo <= bar < hi:
            out.append(line)
    return "\n".join(out) + "\n"


def render_pdfs(score_text: str, plan, out: Path, *, movements: list[int],
                parts: list[str], score_pdf: bool, part_pdf: bool,
                score_page=None) -> dict:
    """谱面文本 → 总谱分册 PDF + 分谱 PDF。返回账。

    score_page 可传更大的页面规格（如 SCORE_A3_TALL）以容纳全编制总谱；
    缺省仍用 SCORE_A3，不改变既有调用方。
    """
    from scoreir import engine, paginate
    from scoreir import render_orchestra as RO

    from scoreir import paginate
    R = engine.RuleRegistry(Path("rules"))
    style = RO.UnifiedScoreStyle()
    score_spec = score_page or paginate.SCORE_A3
    ledger: dict = {"score": [], "parts": []}

    if score_pdf:
        # 每乐章的小节范围来自计划，不靠数小节线 —— 数出来的会跟计划漂。
        spans: dict[int, list[int]] = {}
        for b in plan.blocks:
            lo, hi = spans.get(b.movement, (b.start_bar, b.end_bar))
            spans[b.movement] = (min(lo, b.start_bar), max(hi, b.end_bar))
        for mv in movements:
            if mv not in spans:
                continue
            lo, hi = spans[mv]
            sub = slice_bars(score_text, lo, hi)
            bundle = engine.compile_score(sub, "orchestra", R)
            d = out / f"score-mv{mv}"
            res = RO.render_orchestra_png_pages(bundle, style, d, score_spec,
                                                f"score-mv{mv}", pdf=True)
            ledger["score"].append({"movement": mv, "bars": [lo, hi],
                                    "pages": res["pages"],
                                    "pdf": res["pdf"],
                                    "verify": res["verify"]})
            print(f"  总谱乐章 {mv}：{res['pages']} 页 → {res['pdf'] or '（PDF 失败）'}",
                  flush=True)

    if part_pdf:
        bundle = engine.compile_score(score_text, "orchestra", R)
        for pid in parts:
            d = out / "parts-pdf" / pid
            res = RO.render_part_png_pages(bundle, pid, style, d, paginate.A4,
                                           f"part-{pid}", pdf=True)
            ledger["parts"].append({"part": pid, "pages": res["pages"],
                                    "pdf": res["pdf"], "verify": res["verify"]})
            print(f"  分谱 {pid}：{res['pages']} 页 → {res['pdf'] or '（PDF 失败）'}",
                  flush=True)
    return ledger


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="artifacts/work")
    ap.add_argument("--drafter", default="pedal", choices=["model", "pedal", "rest", "llm"])
    ap.add_argument("--ckpt", default="")
    ap.add_argument("--llm-workers", type=int, default=8,
                    help="LLM 并发数（默认 8；并发过高会触发网关 SSL 抖动）")
    ap.add_argument("--llm-max-tokens", type=int, default=2400,
                    help="LLM 输出预算；推理模型（gpt-5.5 等）会把大量 token 花在思考上，"
                         "低于 1000 常导致正文为空而回退")
    ap.add_argument("--llm-model", default="", help="覆盖 LLM 模型名（默认用密钥池配置）")
    ap.add_argument("--movements", default="", help="只做指定乐章，如 1,4（调试用）")
    ap.add_argument("--max-jobs", type=int, default=0,
                    help="只起草前 N 个块-part 组合（预演用；0 表示全部）")
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--max-new", type=int, default=900)
    ap.add_argument("--temperature", type=float, default=0.9)
    ap.add_argument("--top-k", type=int, default=40)
    ap.add_argument("--repair-rounds", type=int, default=4)
    ap.add_argument("--no-export", action="store_true")
    ap.add_argument("--aest-baseline", default="",
                    help="语料美学基线 JSON（tools/train/measure_aesthetics.py 产出）")
    ap.add_argument("--pdf", action="store_true", help="渲染总谱分册与分谱 PDF")
    ap.add_argument("--no-score-pdf", action="store_true")
    ap.add_argument("--no-part-pdf", action="store_true")
    ap.add_argument("--parts-pdf", default="", help="只渲染这些分谱的 PDF（逗号分隔）")
    a = ap.parse_args(argv[1:])

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # —— 1. 计划 ——
    plan = W.build_plan()
    dens = W.densities(plan)
    if a.movements:
        want = {int(x) for x in a.movements.split(",") if x.strip()}
        plan.blocks = [b for b in plan.blocks if b.movement in want]
        # 只生成部分乐章时，谱头不能声明全曲曲式：声明了就会同时撞上
        # scale_in_range（735 < 1600）与 blueprint（段落小节数对不上）。
        # 调试模式就是调试模式，不要让它伪装成完整作品。
        plan.form_sections = []
        plan.form_spec = ""
        print(f"只做乐章 {sorted(want)}：{len(plan.blocks)} 块 / {plan.bars} 小节"
              f"（调试模式：不写 form 头，不按整部档位判）")

    # 有合唱的乐章才配歌词。前三乐章是纯器乐。
    chorus_movements = {m.index for m in W.MOVEMENTS if m.has_chorus}

    jobs: list[tuple[G.Block, G.PartPlan]] = []
    grids: dict[int, list[Fraction]] = {}
    for b in plan.blocks:
        grids[b.index] = G.grid_for(b.time, dens.get(b.index, b.texture or "normal"))
        for p in plan.parts:
            if p.id in b.active:
                jobs.append((b, p))
    if a.max_jobs and len(jobs) > a.max_jobs:
        # 预演：只起草前 N 个组合。必须同步裁掉未被覆盖的块，否则那些块
        # 在 render_score 里补成整小节休止，曲式蓝图按 1600 小节判就会报一堆
        # 假缺陷 —— 那是调试模式自己制造的，不是真问题。
        jobs = jobs[:a.max_jobs]
        keep = {b.index for b, _ in jobs}
        plan.blocks = [b for b in plan.blocks if b.index in keep]
        plan.form_sections = []
        plan.form_spec = ""
        print(f"预演：截取前 {a.max_jobs} 个组合 / {len(plan.blocks)} 块"
              f"（不写 form 头，按普通总谱判）")
    print(f"计划：{len(plan.parts)} 分谱 / {len(plan.blocks)} 块 / {plan.bars} 小节，"
          f"{len(jobs)} 个块-part 组合")

    # —— 2. 生成 ——
    raw: list[str]
    llm_ledger: dict = {}
    if a.drafter == "model":
        import torch
        from scoreir import model_orch as M
        if not a.ckpt:
            print("** --drafter model 需要 --ckpt **", file=sys.stderr)
            return 2
        ck = torch.load(a.ckpt, map_location="cpu", weights_only=False)
        cfg = M.ModelConfig(**ck["config"])
        model = M.build(cfg)
        model.load_state_dict(ck["state_dict"])
        device = "cuda" if torch.cuda.is_available() else "cpu"
        model.to(device).eval()
        vocab = T.build_vocab()
        print(f"模型：{M.n_params(model) / 1e6:.1f}M 参数，device={device}")
        raw = batch_draft(model, vocab, jobs, max_new=a.max_new,
                          batch_size=a.batch_size, temperature=a.temperature,
                          top_k=a.top_k, device=device)
    elif a.drafter == "llm":
        raw, llm_ledger = batch_draft_llm(
            jobs, grids, max_workers=a.llm_workers,
            max_tokens=a.llm_max_tokens, temperature=a.temperature,
            model=a.llm_model)
        print(f"LLM 起草：{llm_ledger['ok']}/{llm_ledger['calls']} 成功，"
              f"{llm_ledger['fallbacks']} 次回退 pedal")
    else:
        d = G.rest_drafter if a.drafter == "rest" else G.pedal_drafter
        raw = [d(b, p, grids[b.index]) for b, p in jobs]
        print(f"起草器 {a.drafter}：{len(raw)} 条")

    # —— 3. conform + 组装 ——
    fills: dict[str, dict[int, str]] = {}
    ledger: list[dict] = []
    lyric_ledger: list[dict] = []
    for (b, p), text in zip(jobs, raw):
        # 力度轮廓由代码按曲式算（唯一事实源），conform 附加到每小节首音。
        dyn = [W.dynamics_for(b, k) for k in range(b.bars)]
        # 句法/演奏法/发卡线也由代码算；打击乐已自带锣鼓节奏，不另加记号。
        expr = None if p.family == "percussion" else W.expression_for(b, p)
        fixed = G.conform(text, grids[b.index], b.bars, p.id, dynamics=dyn, expr=expr)
        # 合唱声部配歌词：`chorus_forces` 是硬判据，SATB 没有歌词直接报 hard。
        if p.instrument in LY._VOICE_KEYS and b.movement in chorus_movements:
            fixed, lp = LY.assign(p.instrument, fixed)
            lyric_ledger.append({**lp.as_dict(), "block": b.index})
        fills.setdefault(p.id, {})[b.index] = fixed
        ledger.append({"block": b.index, "part": p.id, "bars": b.bars,
                       "movement": b.movement, "rawChars": len(text)})
    if lyric_ledger:
        tot = sum(x["assigned"] for x in lyric_ledger)
        print(f"歌词：{len(lyric_ledger)} 个声部块，共配 {tot} 个字")
    score_text = G.render_score(plan, fills)
    (out / "score.txt").write_text(score_text, encoding="utf-8")
    print(f"组装完成：{len(score_text) / 1e6:.1f} MB 谱面文本")

    # —— 4. 审计 + 修复 ——
    # 判据必须按**顶层档位**判：四乐章整部用 `symphony`，
    # 它的蓝图/编制/终曲最长/SATB 带歌词都是硬判据。
    rep = G.judge(score_text, spec=plan.form_spec or None)
    n0 = len(rep["defects"])
    print(f"审计：{n0} 条缺陷")
    fixed_text, fix = G.repair(plan, score_text, rep, max_rounds=a.repair_rounds,
                               spec=plan.form_spec or None)
    final = fix["final"]
    (out / "score.txt").write_text(fixed_text, encoding="utf-8")
    print(f"修复 {len(fix['rounds'])} 轮，剩余缺陷 {len(final['defects'])} 条")

    report = {
        "title": plan.title,
        "composer": plan.composer,
        "plan": W.summary(plan),
        "drafter": a.drafter,
        "ckpt": a.ckpt,
        "llmLedger": llm_ledger,
        "jobs": len(jobs),
        "defectsBefore": n0,
        "defectsAfter": len(final["defects"]),
        "repairRounds": fix["rounds"],
        "lyrics": {"chars": LY.char_count(),
                   "assigned": sum(x["assigned"] for x in lyric_ledger)},
        "defects": final["defects"][:200],
        "seconds": round(time.time() - t0, 1),
    }
    (out / "audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    # —— 4.5 美学实测 ——
    # 审计只保证「没错」，不保证「好听」。四项可测不变量提供第二视角：
    # 与真实语料的实测分布对照，而不是凭感觉下结论。
    if a.aest_baseline and Path(a.aest_baseline).exists():
        from scoreir import aesthetics as AE
        bl = json.loads(Path(a.aest_baseline).read_text(encoding="utf-8"))
        m = AE.NgramModel()
        m.total = bl["ngram"]["total"]
        for prev, cur, n in bl["ngram"]["counts"]:
            m.counts[(None if prev < 0 else prev, cur)] = n
        ae = AE.analyze(audit_orch.parse(fixed_text), m)

        def cmp(key: str, val: float) -> dict:
            b = bl["metrics"][key]
            return {"value": round(val, 3),
                    "corpusP10": round(b["p10"], 3),
                    "corpusMedian": round(b["median"], 3),
                    "corpusP90": round(b["p90"], 3),
                    "inBand": b["p10"] <= val <= b["p90"]}
        sc = ae["breath"]["scales"]
        ae["comparison"] = {
            "surprisal": cmp("surprisal", ae["surprisal"]["mean"]),
            "tensionPeak": cmp("peakPosition", ae["tension"]["peakPosition"]),
            "tensionRange": cmp("dynamicRange", ae["tension"]["dynamicRange"]),
            "breathSlope": cmp("breathSlope", ae["breath"]["slope"]),
            "crowding": cmp("crowdingMean", ae["crowding"]["mean"]),
        }
        ae["corpus"] = {"n": bl["n"], "minBars": bl["minBars"]}
        (out / "aesthetics.json").write_text(
            json.dumps(ae, ensure_ascii=False, indent=1), encoding="utf-8")
        band = sum(1 for x in ae["comparison"].values() if x["inBand"])
        print(f"美学实测：{band}/{len(ae['comparison'])} 项落在语料 p10–p90 区间")
        for k, v in ae["comparison"].items():
            flag = "OK" if v["inBand"] else "超出"
            print(f"   {k:14s} {v['value']:8.3f}  语料 {v['corpusP10']:7.3f}"
                  f"/{v['corpusMedian']:7.3f}/{v['corpusP90']:7.3f}  {flag}")

    if a.no_export:
        print("跳过导出")
        return 0

    # —— 5. 交付：总谱 + 分谱 MusicXML ——
    doc = audit_orch.parse(fixed_text)
    score_res = X.export(doc, transposed=False,
                         title=plan.title, composer=plan.composer)
    if score_res.errors:
        print(f"** 总谱导出有 {len(score_res.errors)} 处错误 **")
        for e in score_res.errors[:10]:
            print("   ", e)
    else:
        (out / "score.musicxml").write_text(score_res.xml, encoding="utf-8")
        print(f"总谱 → {out / 'score.musicxml'}")

    parts_dir = out / "parts"
    parts_dir.mkdir(exist_ok=True)
    n_ok = n_err = 0
    errs: list[str] = []
    for p in plan.parts:
        r = X.export(doc, transposed=True, part_ids=[p.id],
                     title=plan.title, composer=plan.composer)
        if r.errors:
            n_err += 1
            errs.extend(r.errors[:2])
            continue
        (parts_dir / f"{p.id}.musicxml").write_text(r.xml, encoding="utf-8")
        n_ok += 1
    print(f"分谱：{n_ok} 份成功，{n_err} 份有错")
    for e in errs[:10]:
        print("   ", e)

    if a.pdf:
        mvs = sorted({b.movement for b in plan.blocks})
        want = [x for x in a.parts_pdf.split(",") if x.strip()] or [p.id for p in plan.parts]
        print(f"渲染 PDF：总谱 {len(mvs)} 册 + 分谱 {len(want)} 份", flush=True)
        led = render_pdfs(fixed_text, plan, out, movements=mvs, parts=want,
                          score_pdf=not a.no_score_pdf, part_pdf=not a.no_part_pdf)
        (out / "pdf-ledger.json").write_text(
            json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")
        n_ok = sum(1 for x in led["score"] + led["parts"] if x["pdf"])
        print(f"PDF：{n_ok}/{len(led['score']) + len(led['parts'])} 份成功")

    print(f"用时 {time.time() - t0:.1f}s → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
