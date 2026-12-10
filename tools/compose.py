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


def _job_key(job: tuple[G.Block, G.PartPlan]) -> str:
    b, p = job
    return f"{b.index}|{p.id}"


def _load_cache(path: str) -> dict[str, str]:
    """读草稿缓存（JSONL）。一行一条 `{"k": 块|part, "t": 谱面文本}`。

    为什么要落盘：一次全量是上千次外部调用，中途断网/额度耗尽/进程被杀都会把
    已花的额度变成沉没成本。缓存让重跑只补缺口，也让「回退重跑」不重复买同样的东西。
    """
    out: dict[str, str] = {}
    if not path:
        return out
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue                    # 半行写坏（进程被杀）不算致命
                if rec.get("k") and rec.get("t"):
                    out[str(rec["k"])] = str(rec["t"])
    except FileNotFoundError:
        pass
    return out


def _append_cache(path: str, items: list[tuple[str, str]]) -> None:
    if not path or not items:
        return
    import os
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for k, t in items:
            f.write(json.dumps({"k": k, "t": t}, ensure_ascii=False) + "\n")


def batch_draft_llm(jobs: list[tuple[G.Block, G.PartPlan]],
                    grids: dict[int, list[Fraction]], *, max_workers: int = 8,
                    max_tokens: int = 900, temperature: float | None = None,
                    model: str = "", cache_path: str = "",
                    requeue_rounds: int = 2, lead: str = "subject"
                    ) -> tuple[list[str], dict]:
    """分派起草：能算的算，只有真需要创作的才问 LLM。返回 (谱面文本列表, 账)。

    三路分派
    --------
    * 打击乐 → `gonggu`（锣鼓经模板，节奏的唯一事实源，顺带省掉全部 API 调用）；
    * 领奏声部 → LLM（主题、对答、展开，真正需要创作的部分）；
    * 其余伴奏 → `figure`（按和弦 + 音域 + 编制密度算出来的织体）。

    为什么不再「每个块-part 都问 LLM」：四管编制一次全量是 7992 次外部调用，而真正
    需要创作的只有 1351 次。伴奏交给 LLM 的三个后果都不轻 —— 烧掉 6 倍额度、同块内
    40 多个声部各写各的（不和声）、织体随手漂移（不稳定）。而且额度是外部硬约束：
    实测 15 把密钥里 10 把在 35 分钟后就被 403「quota is not enough」封掉，
    这条路本来就撑不住全量。

    断点与重跑
    ----------
    `cache_path` 非空时，每条成功草稿立刻追加落盘；重跑时命中的直接复用。
    `requeue_rounds`：本轮没成功的（网络/额度抖动）再补几轮，补的时候降并发 ——
    抖动多半是并发打出来的，用同样的并发重试等于重复制造失败。
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from scoreir import figure as FIG
    from scoreir import gonggu as GG
    from scoreir import llm as LL
    from scoreir import llm_drafter as LD
    from scoreir import orchestration as ORCH
    from scoreir import subject as SUBJ

    cfg = LL.load_config()
    if lead == "llm" and (not cfg.ready or not cfg.entries):
        raise RuntimeError("没有可用的 LLM 密钥（~/.scoreir/keys.json 或 SCOREIR_LLM_KEYS）")
    if model:
        cfg.model = model
    client = LL.Client(cfg) if (cfg.ready and cfg.entries) else None

    results: list[str | None] = [None] * len(jobs)
    # 共享账 + 锁：并发下 Ledger 的计数必须无丢失。
    import threading
    led = LD.Ledger()
    led_lock = threading.Lock()
    status: dict[int, str] = {}
    by_key: dict[str, int] = {}

    def note(block, part, st: str, detail: str = "") -> None:
        i = by_key.get(f"{block.index}|{part.id}")
        if i is not None:
            status[i] = st

    d = (LD.make_llm_drafter(client, max_tokens=max_tokens,
                             temperature=temperature, ledger=led,
                             on_result=note)
         if client is not None else None)

    # —— 1. 分派 ——
    llm_idx: list[int] = []
    det_fig = det_perc = det_subj = 0
    for i, (b, p) in enumerate(jobs):
        by_key[_job_key((b, p))] = i
        if p.family == "percussion":
            # 打击乐不走 LLM：锣鼓经由代码模板生成（唯一事实源），
            # 省 API 调用，且节奏型真正落地而不是裸音高。
            inst = I.BY_KEY.get(p.instrument) or I.resolve(p.id)
            unpitched = inst is None or (inst.low <= 0 and inst.high >= 127)
            if unpitched:
                results[i] = GG.gonggu_drafter(b, p, grids[b.index], pitch="C4")
            else:
                # 有音高的打击乐（定音鼓/钟琴/木琴/管钟/颤音琴/马林巴）敲当前和弦音：
                # 统一塞 C4 会让钟琴在大调和弦上敲出调外音，跨声部判据当场报冲突。
                pitches = []
                for k in range(b.bars):
                    ch = b.chords[k] if k < len(b.chords) else ""
                    ts = FIG.chord_tones(ch, p, center_bias=0.6,
                                         scale_pcs=FIG.scale_pcs_of(b))
                    pitches.append(ts[0] if ts else "")
                results[i] = GG.gonggu_drafter(b, p, grids[b.index], pitches=pitches)
            det_perc += 1
        elif ORCH.is_lead(b.section, b.movement, b.start_bar, p):
            if lead == "llm":
                llm_idx.append(i)
            else:
                results[i] = SUBJ.subject_drafter(b, p, grids[b.index])
                det_subj += 1
        else:
            results[i] = FIG.figure_drafter(b, p, grids[b.index])
            det_fig += 1

    # —— 2. 缓存命中 ——
    cache = _load_cache(cache_path)
    pending: list[int] = []
    hit = 0
    for i in llm_idx:
        k = _job_key(jobs[i])
        if k in cache:
            results[i] = cache[k]
            status[i] = "ok"
            hit += 1
        else:
            pending.append(i)

    print(f"分派：主题 {det_subj} 条 / 织体 {det_fig} 条 / 锣鼓 {det_perc} 条；"
          f"领奏走 LLM 的 {len(llm_idx)} 条（缓存命中 {hit}），"
          f"本轮需起草 {len(pending)} 条；{len(cfg.entries)} 把密钥 / {cfg.model}",
          flush=True)

    # —— 3. LLM 起草 + 补轮 ——
    def one(i: int) -> tuple[int, str]:
        b, p = jobs[i]
        assert d is not None, "领奏走 LLM 却没有可用客户端"
        return i, d(b, p, grids[b.index])

    for rnd in range(max(0, requeue_rounds) + 1):
        if not pending:
            break
        workers = max_workers if rnd == 0 else max(2, max_workers // 3)
        if rnd > 0:
            print(f"  补轮 {rnd}：重跑 {len(pending)} 条，并发降到 {workers}", flush=True)
        done = 0
        fresh: list[tuple[str, str]] = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(one, i) for i in pending]
            for f in as_completed(futs):
                try:
                    i, text = f.result()
                except Exception as exc:
                    # make_llm_drafter 内部已回退，这里只在它自己也崩时兜底。
                    with led_lock:
                        led.errors.append(f"worker: {type(exc).__name__}: {exc}"[:120])
                    continue
                results[i] = text
                if status.get(i) == "ok":
                    fresh.append((_job_key(jobs[i]), text))
                done += 1
                if done % 100 == 0 or done == len(pending):
                    print(f"  起草 {done}/{len(pending)}（回退累计 {led.fallbacks}）", flush=True)
        _append_cache(cache_path, fresh)
        pending = [i for i in pending if status.get(i) != "ok"]
        if pending:
            print(f"  仍有 {len(pending)} 条未成功（网络/额度），继续补", flush=True)

    if pending:
        print(f"  ** {len(pending)} 条最终回退 pedal（已记账）**", flush=True)
    return [r if r is not None else "" for r in results], led.as_dict()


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
            # 谱面是**一个 part 一块**顺序写的，每个 part 各有一份小节序号。
            # 用一个小节计数器跨 55 个 part 累计，跑到第二个 part 时 bar 已经是
            # 2000，永远不再落进 [lo, hi) —— 切出来的"总谱"只剩第一个 part，
            # 却能正常出 PDF：页面上每行一条谱表，看起来像"缩编谱"。
            if line.startswith("# part:"):
                bar = 0
            continue
        if line == "|":
            bar += 1
            if lo < bar <= hi:
                out.append(line)
            continue
        if lo <= bar < hi:
            out.append(line)
    return "\n".join(out) + "\n"


def _retime_header(text: str, time_sig: str) -> str:
    """把乐章切片里的全局 `# time:` 改成该乐章真实拍号。

    谱面只有一处全局拍号头；切片沿用它，三、四乐章（3/4、2/4）的页眉就会
    写着 4/4 —— 演奏者第一眼看到的信息是错的。每行的拍号由小节内容反推
    （`OScore.meter_of`），但页眉读的是头，所以头也得跟着乐章改。
    """
    if not time_sig:
        return text
    out = []
    done = False
    for line in text.splitlines():
        if not done and line.strip().lower().startswith("# time:"):
            out.append(f"# time: {time_sig}")
            done = True
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def _rekey_header(text: str, key: str) -> str:
    """把乐章切片的全局 `# key:` 改成本乐章调，并去掉 `# movements:`。

    切片后小节重新从 0 编号，若留着 `# movements:`（绝对小节号）会全部落到第
    0 段（=第一乐章的调）→ 错。所以切片自带一个正确的 `# key:`，让 build_oscore
    回退到全局 fifths；逐乐章换调号就对了。整卷分谱不切片，保留 `# movements:`
    走 measure_fifths 的行内换调。
    """
    out = []
    done = not key
    for line in text.splitlines():
        low = line.strip().lower()
        if low.startswith("# movements:"):
            continue                      # 切片内移除，避免越界误映射
        if not done and low.startswith("# key:"):
            out.append(f"# key: {key}")
            done = True
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def render_pdfs(score_text: str, plan, out: Path, *, movements: list[int],
                parts: list[str], score_pdf: bool, part_pdf: bool,
                score_page=None) -> dict:
    """谱面文本 → 总谱分册 PDF + 分谱 PDF。返回账。

    score_page 可传页面规格以容纳全编制总谱；缺省 SCORE_A2（55 行谱表在 A3 上
    会被压到谱号互相咬字，`_fit` 现在会直接报错而不是照画）。
    """
    from scoreir import engine, paginate
    from scoreir import render_orchestra as RO

    from scoreir import paginate
    R = engine.RuleRegistry(Path("rules"))
    style = RO.UnifiedScoreStyle()
    score_spec = score_page or paginate.SCORE_A2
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
            mv_key = next((b.key for b in plan.blocks if b.movement == mv), "")
            sub = _rekey_header(
                _retime_header(slice_bars(score_text, lo, hi),
                               next((b.time for b in plan.blocks
                                     if b.movement == mv), "")),
                mv_key)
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
    ap.add_argument("--lead", default="subject", choices=["subject", "llm"],
                    help="领奏声部由谁写：subject=动机驱动的确定性主题（默认，零额度、"
                         "结构可控）；llm=外部模型（额度充足时的增强，失败回退 pedal）")
    ap.add_argument("--llm-workers", type=int, default=8,
                    help="LLM 并发数（默认 8）。实测拐点在 24~32：再高不会更快，"
                         "密钥会互相排队；额度耗尽时并发越高失败越集中")
    ap.add_argument("--llm-max-tokens", type=int, default=2400,
                    help="LLM 输出预算；推理模型（gpt-5.5 等）会把大量 token 花在思考上，"
                         "低于 1000 常导致正文为空而回退")
    ap.add_argument("--llm-model", default="", help="覆盖 LLM 模型名（默认用密钥池配置）")
    ap.add_argument("--llm-requeue", type=int, default=2,
                    help="失败补轮次数（默认 2）：补轮会降并发重跑未成功的那些")
    ap.add_argument("--no-cache", action="store_true",
                    help="不使用草稿缓存（默认写 <out>/drafts.jsonl，重跑只补缺口）")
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
        cache = "" if a.no_cache else str(Path(a.out) / "drafts.jsonl")
        raw, llm_ledger = batch_draft_llm(
            jobs, grids, max_workers=a.llm_workers,
            max_tokens=a.llm_max_tokens, temperature=a.temperature,
            model=a.llm_model, cache_path=cache, requeue_rounds=a.llm_requeue,
            lead=a.lead)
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
    # 无论是否提供语料基线都输出 aesthetics.json，有基线时附带 p10-p90 对照。
    from scoreir import aesthetics as AE
    m = None
    bl = None
    if a.aest_baseline and Path(a.aest_baseline).exists():
        bl = json.loads(Path(a.aest_baseline).read_text(encoding="utf-8"))
        m = AE.NgramModel()
        m.total = bl["ngram"]["total"]
        for prev, cur, n in bl["ngram"]["counts"]:
            m.counts[(None if prev < 0 else prev, cur)] = n
    ae = AE.analyze(audit_orch.parse(fixed_text), m)
    if bl is not None:
        def cmp(key: str, val: float) -> dict:
            b = bl["metrics"][key]
            return {"value": round(val, 3),
                    "corpusP10": round(b["p10"], 3),
                    "corpusMedian": round(b["median"], 3),
                    "corpusP90": round(b["p90"], 3),
                    "inBand": b["p10"] <= val <= b["p90"]}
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
    ten = ae["tension"]
    print(f"美学实测：peakBar={ten['peakBar']} ({ten['peakPosition']:.3f}), "
          f"dynamicRange={ten['dynamicRange']:.3f}, breathSlope={ae['breath']['slope']:.3f}")
    if "comparison" in ae:
        band = sum(1 for x in ae["comparison"].values() if x["inBand"])
        print(f"语料对照：{band}/{len(ae['comparison'])} 项落在语料 p10–p90 区间")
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
