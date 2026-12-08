"""提案层：让模型只做「搜索做不到的那件事」——提出一个可被证伪的改动。

为什么模型不能当自己的裁判
--------------------------
模型看自己的产物给的分数，衡量的是「这和我刚才想的像不像」，不是「这对不对」。
它必然会收敛到自洽：越改越自信，越自信越不改。所以这个文件里，模型的输出是
**提案**，不是**结论**；结论一律由 `audit` 与 `loop.evaluate` 出。

一份提案必须能被证伪
--------------------
每份提案强制带一个 `expected`：它预言「这次改动会让哪个指标、朝哪个方向、变多少」。
跑完立刻比对预言与实测。于是「自我评价」不再是一个形容词，而是：

    预言 硬缺陷 0→0、拱高 +3，实测 硬缺陷 0、拱高 +2.6  →  命中
    预言 硬缺陷 3→0，实测 硬缺陷 3                     →  落空

预言连续落空的提案方，其「理由」就不该再被采信。这是把模型的自我评价变成可测量的
东西的唯一办法 —— 不测它，就只能信它。

四道闸门（「不出差错、不混乱」在这里落地）
------------------------------------------
1. 结构闸：字段不全、参数名不认识、值越出刻谱惯例区间 → 直接拒，不渲染。
   越界是最容易发生的坏事：模型不知道 `BARNUM_DY=200` 会把小节号甩到上一行去。
2. 重复闸：同一个状态上试过的组合不再试。没有这一闸，模型会在两个值之间来回跳，
   日志刷满而谱面不动 —— 这就是「混乱」的具体形态。
3. 单调闸：只接受**严格变好**。同分回滚，不靠掷骰子前进。
4. 终局闸：全部落定后跑测试，不绿则整轮回滚。

边际收益为什么会衰减，以及唯一解法
----------------------------------
在**固定**的参数空间里做优化，收益一定递减直到归零 —— 这不是方法问题，是数学。
所以这个循环的产出不是「一组更好的常数」，而是 **常数 + 判定器** 这一对。当
`plateau` 判停时，它不会说「继续跑」，而会说「审计里有 N 个从没触发过的缺陷类型，
去把它们造出来」：空间是靠新增测量扩大的，不是靠多跑几轮撑大的。
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import loop, render_piano

ROOT = Path(__file__).resolve().parents[1]

# 刻谱惯例区间。搜索网格是「离散候选」，这里给的是「连续硬边界」：
# 模型可以提网格外的值（它可能真的想出更合理的数），但绝不能出这个圈。
# 每条边界都要能说出为什么 —— 说不出理由的边界，迟早被当成「挡路的」删掉。
BOUNDS: dict[str, tuple[float, float, str]] = {
    "BARNUM_DY": (40.0, 64.0, "小节号离谱表 40px 以内会撞符杠，64px 以上会顶出系统框压到上一行"),
    "ARC_CLEAR": (0.0, 8.0, "0 表示允许贴边（300dpi 下就是粘住），8px 以上弧线会被压得看不出乐句"),
    "ARC_BULGE_MAX": (20.0, 44.0, "20 以下长句成直线，44 以上顶进上一行的加线区"),
    "ARC_BULGE_MIN": (4.0, 14.0, "4 以下短句看不出是弧，14 以上三度连奏像个驼峰"),
    "SYS_TOP_PAD": (48.0, 76.0, "48 以下小节号放不下，76 以上每页掉一行"),
    "SYS_BOT_PAD": (46.0, 74.0, "46 以下力度记号压到下一行，74 以上每页掉一行"),
    "STAFF_GAP": (66.0, 92.0, "66 以下加线互相侵入，92 以上两片谱表读不成一个系统"),
}

# 提案方必须二选一：要么预言某个缺陷计数，要么预言拱高。
# 不开放「预言好看」这类没有量纲的目标 —— 那等于没预言。
METRICS = ("serious", "warn", "sagitta")

REJECT = {
    "malformed": "字段不全或类型不对",
    "unknown_param": "参数名不在可调清单里",
    "out_of_bounds": "值越出刻谱惯例区间",
    "no_op": "提出来的值和当前值相同",
    "missing_expected": "没有给出可证伪的预言",
    "bad_metric": "预言的指标不存在",
    "already_tried": "这个状态已经试过",
    "edge_riding": "贴着区间边界，说明真实最优在区间外",
    "marginal": "改善低于可见阈值",
    "crashed": "渲染异常",
}

# 小于这个量的拱高差异，300dpi 下看不出来（0.8px ≈ 0.07mm）。
# 它是「边际收益」的物理定义：低于它就不是改进，是噪声。没有这条，循环会为了
# 0.2px 的抖动把常数一点点挪到区间边界，日志很热闹，谱面一模一样。
MIN_GAIN = 0.8

# 拱高的**地板**，不是目标。低于它是问题（长句圆滑线会读成一条直线），高于它
# 就没差别。为什么在这一层必须是地板：模型一旦发现「拱高越大分越高」，就会把
# ARC_BULGE_MAX 一路顶到区间上限，换来一堆没人看得出的"改进"。给它可优化的连续
# 目标，它就会优化那个目标 —— 这是提案层和搜索层最大的区别。
SAGITTA_FLOOR = 30.0


@dataclass
class Proposal:
    param: str
    to: float
    why: str
    metric: str
    delta: float
    tolerance: float = 1.0
    raw: dict = field(default_factory=dict)


def parse(raw) -> tuple[Proposal | None, str]:
    """把提案方的输出变成 Proposal，或给出拒绝理由。

    这里刻意不接受「顺手也把另一个参数调了」的多轴提案：一轮一轴才能把「为什么变好」
    归因到具体那一个改动上。多轴同改，指标一好就说不清是谁的功劳，一坏也说不清该回滚谁。
    """
    if not isinstance(raw, dict):
        return None, "malformed"
    need = ("param", "to", "why", "expected")
    if any(k not in raw for k in need):
        return None, "malformed"
    exp = raw["expected"]
    if not isinstance(exp, dict) or "metric" not in exp or "delta" not in exp:
        return None, "missing_expected"
    try:
        to = float(raw["to"])
        delta = float(exp["delta"])
    except (TypeError, ValueError):
        return None, "malformed"
    param = str(raw["param"])
    if param not in BOUNDS:
        return None, "unknown_param"
    lo, hi, _ = BOUNDS[param]
    if not (lo <= to <= hi):
        return None, "out_of_bounds"
    metric = str(exp["metric"])
    if metric not in METRICS:
        return None, "bad_metric"
    tol = float(exp.get("tolerance", 1.0) or 1.0)
    return Proposal(param, to, str(raw["why"]), metric, delta, tol, raw), ""


def _sig(values: dict[str, float]) -> str:
    """状态签名。用来做「这个状态试过了」的判重。

    四舍五入到 0.1 —— 浮点噪声会让同一个状态算出两个签名，判重就形同虚设。
    """
    return "|".join(f"{v:.1f}" for _, v in sorted(values.items()))


def _metric_of(trial: loop.Trial, name: str) -> float:
    return float({"serious": trial.serious, "warn": trial.warn,
                  "sagitta": trial.sagitta}[name])


class Ledger:
    """台账：每次尝试一条，只追加。

    它是这个循环唯一的记忆。模型每轮看到的上下文全部从这里来 —— 不是「上一条消息」，
    因为上一条消息会随对话滚走，而台账不会。没有台账的循环会稳定地重复犯同一个错。
    """

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self.rows: list[dict] = []
        self._tried: set[tuple[str, str]] = set()
        if self.path and self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.rows.append(row)
                    self._tried.add((row["sig"], f'{row["param"]}={row["to"]:.1f}'))

    def seen(self, sig: str, param: str, to: float) -> bool:
        return (sig, f"{param}={to:.1f}") in self._tried

    def add(self, row: dict) -> None:
        self.rows.append(row)
        self._tried.add((row["sig"], f'{row["param"]}={row["to"]:.1f}'))
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def rejects(self, n: int = 6) -> list[str]:
        out = []
        for r in reversed(self.rows):
            if r["verdict"] == "rejected":
                out.append(f'{r["param"]}={r["to"]:g} 被拒：{r["reason"]}')
            if len(out) >= n:
                break
        return list(reversed(out))

    def accuracy(self) -> dict:
        # 只统计「说了会变多少」的预言。预言零变化的提案不计入 —— 它不可能错，
        # 也就什么都没证明。
        graded = [r for r in self.rows if r.get("predHit") is not None]
        hits = [r for r in graded if r["predHit"]]
        return {"graded": len(graded), "hits": len(hits),
                "rate": (len(hits) / len(graded)) if graded else None}


def coverage(reports: list[dict]) -> dict[str, int]:
    """每一种缺陷各触发过几次。零命中的就是「审计的空洞」。

    分母取自 `audit.CODES`（写死的全集），不是取自已触发的结果 —— 从结果反推分母，
    零命中的类型会直接消失，看起来就永远「全覆盖」。
    """
    from .audit import CODES

    codes: dict[str, int] = {c: 0 for c in CODES}
    for r in reports:
        for k, v in r.get("byCode", {}).items():
            codes[k] = codes.get(k, 0) + int(v)
    return codes


def _edge(to: float, bounds: tuple[float, float, str]) -> bool:
    """值是否贴在区间边界上（2% 以内）。

    贴边不是「找到了最优」，而是「最优在区间外」—— 该动的是边界与其理由，不是值。
    放任贴边的循环会一路顶到边界，然后宣称自己收敛了。
    """
    lo, hi, _ = bounds
    pad = (hi - lo) * 0.02
    return to <= lo + pad or to >= hi - pad


def _gain(best: loop.Trial, trial: loop.Trial) -> float:
    """把三维损失压成一个可比的正数：缺陷 1 个 = 10px 拱高，权重照 audit.WEIGHT。

    拱高只在**低于地板**时计入，且只按"离地板还有多远"计。这一条是防漂移的关键：
    否则每一次把弧拱高一点点都算改进，循环会顺着这个方向一路推到区间边界，
    而肉眼看到的是同一张谱。
    """
    gain = (best.serious - trial.serious) * 10 + (best.warn - trial.warn)
    if min(best.sagitta, trial.sagitta) < SAGITTA_FLOOR:
        gain += trial.sagitta - best.sagitta
    return gain


def _context(values, best: loop.Trial, ledger: Ledger, cov: dict[str, int],
             rounds_left: int) -> dict:
    """喂给提案方的全部信息。手写字段而不是把整个对象丢过去 ——
    模型看不见的东西，就不能作为它改动的依据。"""
    return {
        "state": {k: round(v, 1) for k, v in values.items()},
        "metrics": {"serious": best.serious, "warn": best.warn,
                    "sagitta": round(best.sagitta, 2), "pages": best.pages},
        "bounds": {k: [lo, hi] for k, (lo, hi, _) in BOUNDS.items()},
        "recentRejects": ledger.rejects(6),
        "coverage": cov,
        "untested": [c for c, n in cov.items() if n == 0],
        "roundsLeft": rounds_left,
    }


def run(bundle, page, proposer, *, rounds: int = 8, patience: int = 3,
        strikes: int = 2, ledger_path=None, verbose: bool = True) -> dict:
    """一轮一轮地「提案 → 验证 → 接受/回滚」。

    patience：连续多少轮没有严格变好就判停。它是用来防「为了交差而乱改」的 ——
    预算不是必须花完的，花完只是把噪声写进源码。
    strikes：连续多少份**不合规**提案（越界/缺字段）就中止。模型开始胡写的时候，
    继续给它机会只会得到更多胡写。
    """
    start = loop._snapshot()
    ledger = Ledger(ledger_path or (ROOT / "artifacts" / "propose_ledger.jsonl"))
    accepted: list[dict] = []
    stall = 0
    bad = 0
    pages_reports: list[dict] = []

    try:
        base = loop.evaluate(start, bundle, page, baseline_pages=0)
        best = base
        _, reports = _audit_state(start, bundle, page)
        pages_reports = reports
        cov = coverage(reports)
        if verbose:
            print(f"起点：缺陷 {best.serious} / 警告 {best.warn} / "
                  f"拱高 {best.sagitta}px / {best.pages} 页")

        for r in range(1, rounds + 1):
            loop._apply(best.values)                    # 每轮都从当前最优出发渲染
            ctx = _context(best.values, best, ledger, cov, rounds - r + 1)
            try:
                raw = proposer(ctx)
            except Exception as exc:                    # 模型超时 / 网关 5xx / 密钥失效
                bad += 1
                ledger.add({"round": r, "sig": _sig(best.values), "param": "?",
                            "to": 0.0, "why": "", "verdict": "rejected",
                            "reason": f"提案方异常：{type(exc).__name__}", "predErr": None,
                            "predHit": None})
                if verbose:
                    print(f"  第{r}轮 提案方异常（{type(exc).__name__}: {str(exc)[:80]}），跳过。")
                if bad >= strikes:
                    return _finish(start, base, best, accepted, ledger, cov,
                                   "提案方连续异常，中止", r, verbose)
                stall += 1
                continue
            prop, reason = parse(raw)

            if prop is None:                            # —— 结构闸
                bad += 1
                ledger.add({"round": r, "sig": _sig(best.values), "param": str(
                    (raw or {}).get("param", "?")), "to": 0.0, "why": "",
                    "verdict": "rejected", "reason": REJECT.get(reason, reason),
                    "predErr": None, "predHit": None})
                if verbose:
                    print(f"  第{r}轮 提案不合规（{REJECT.get(reason, reason)}），拒。")
                if bad >= strikes:
                    return _finish(start, base, best, accepted, ledger, cov,
                                   "不合规提案达到上限，中止", r, verbose)
                stall += 1
                continue
            bad = 0

            sig = _sig(best.values)
            if abs(prop.to - best.values[prop.param]) < 1e-9:      # —— 空转
                ledger.add(_row(r, sig, prop, best, "rejected", REJECT["no_op"], None, None))
                if verbose:
                    print(f"  第{r}轮 {prop.param}={prop.to:g} 与当前值相同，拒。")
                stall += 1
            elif _edge(prop.to, BOUNDS[prop.param]):                # —— 贴边闸
                ledger.add(_row(r, sig, prop, best, "rejected",
                                REJECT["edge_riding"], None, None))
                if verbose:
                    print(f"  第{r}轮 {prop.param}={prop.to:g} 贴着区间边界，拒。"
                          f"（最优在区间外，该改的是边界）")
                stall += 1
            elif ledger.seen(sig, prop.param, prop.to):            # —— 重复闸
                ledger.add(_row(r, sig, prop, best, "rejected",
                                REJECT["already_tried"], None, None))
                if verbose:
                    print(f"  第{r}轮 {prop.param}={prop.to:g} 在这个状态上试过了，拒。")
                stall += 1
            else:
                trial_values = dict(best.values)
                trial_values[prop.param] = prop.to
                trial = loop.evaluate(trial_values, bundle, page, baseline_pages=best.pages)

                if not trial.ok:
                    ledger.add(_row(r, sig, prop, best, "rejected", trial.error, None, None))
                    if verbose:
                        print(f"  第{r}轮 {prop.param}={prop.to:g} 渲染失败（{trial.error}），拒。")
                    stall += 1
                else:
                    before = _metric_of(best, prop.metric)
                    pred = before + prop.delta
                    actual = _metric_of(trial, prop.metric)
                    err = abs(actual - pred)
                    # 预言「从 0 变到 0」是恒真的废话 —— 不计入命中率，否则自评会
                    # 靠一堆废话刷到 100%，看起来特别可靠。
                    vacuous = prop.delta == 0 and before == 0
                    hit = None if vacuous else err <= prop.tolerance

                    gain = _gain(best, trial)
                    better = gain >= MIN_GAIN
                    if better:
                        reason_txt = ""
                    elif gain < 0:
                        reason_txt = f"变差了（{gain:+.2f}），回滚"
                    else:
                        reason_txt = (f"改善 {gain:+.2f} 低于可见阈值 {MIN_GAIN}"
                                      "（看不见的改善等于没改善）")
                    verdict = "accepted" if better else "rejected"
                    ledger.add(_row(r, sig, prop, best, verdict, reason_txt,
                                    round(err, 2), hit, trial))
                    if verbose:
                        _report_step(r, prop, best, trial, better, pred, actual, hit,
                                     vacuous, reason_txt)
                    if better:
                        best = trial
                        _, reports = _audit_state(best.values, bundle, page)
                        pages_reports = reports
                        cov = coverage(reports)
                        accepted.append({
                            "round": r, "param": prop.param,
                            "from": round(best.values[prop.param], 1), "to": prop.to,
                            "why": prop.why, "predErr": round(err, 2), "predHit": hit,
                        })
                        stall = 0
                    else:
                        stall += 1

            if stall >= patience:
                return _finish(start, base, best, accepted, ledger, cov,
                               f"连续 {patience} 轮没有严格变好", r, verbose)

        return _finish(start, base, best, accepted, ledger, cov,
                       "预算用完", rounds, verbose)
    finally:
        loop._apply(start)


def _audit_state(values: dict[str, float], bundle, page) -> tuple[dict, list[dict]]:
    from .render_piano import render_grand_pages
    from .visual_spec import UnifiedScoreStyle
    from . import audit as _audit

    loop._apply(values)
    svgs = render_grand_pages(bundle, UnifiedScoreStyle(), page)
    rep = _audit.audit_svgs(svgs)
    return rep, rep["perPage"]


def _row(round_no: int, sig: str, prop: Proposal, best: loop.Trial, verdict: str,
         reason: str, pred_err, pred_hit: bool,
         trial: loop.Trial | None = None) -> dict:
    p = prop
    row = {
        "round": round_no, "sig": sig, "param": p.param, "to": p.to, "why": p.why,
        "verdict": verdict, "reason": reason,
        "expected": {"metric": p.metric, "delta": p.delta},
        "predErr": pred_err, "predHit": pred_hit,
        "before": {"serious": best.serious, "warn": best.warn,
                   "sagitta": round(best.sagitta, 2)},
    }
    if trial is not None:
        row["after"] = {"serious": trial.serious, "warn": trial.warn,
                        "sagitta": round(trial.sagitta, 2)}
    return row


def _report_step(r, prop, best, trial, better, pred, actual, hit, vacuous, reason) -> None:
    arrow = "采纳" if better else "放弃"
    if vacuous:
        mark = "预言空洞（预测零变化，不计数）"
    else:
        mark = "预言命中" if hit else "预言落空"
    delta = actual - _metric_of(best, prop.metric)
    print(f"  第{r}轮 {prop.param} {best.values[prop.param]:g}→{prop.to:g}："
          f"缺陷 {best.serious}→{trial.serious} 警告 {best.warn}→{trial.warn} "
          f"拱高 {best.sagitta:.1f}→{trial.sagitta:.1f} … {arrow}")
    print(f"        预言 {prop.metric} {prop.delta:+.1f}，实测 {delta:+.1f}"
          f"（误差 {abs(actual - pred):.1f}）→ {mark}")
    if reason:
        print(f"        拒因：{reason}")


def _finish(start, base, best, accepted, ledger, cov, reason, rounds_run, verbose) -> dict:
    acc = ledger.accuracy()
    holes = [c for c, n in cov.items() if n == 0]
    result = {
        "start": start, "baseline": base, "best": best, "accepted": accepted,
        "rounds": rounds_run, "stopReason": reason, "coverage": cov,
        "ledger": ledger.accuracy(), "accuracy": acc,
        "verdict": "improved" if _gain(base, best) >= MIN_GAIN else "unchanged",
    }
    if verbose:
        print(f"\n停：{reason}（{rounds_run} 轮，采纳 {len(accepted)} 项）")
        if accepted:
            print(f"缺陷 {base.serious}→{best.serious}，警告 {base.warn}→{best.warn}，"
                  f"拱高 {base.sagitta:.1f}→{best.sagitta:.1f}px")
        else:
            print("一个改动都没接受 —— 当前状态在可测空间里已是局部最优。")
        if acc["rate"] is not None:
            print(f"预言命中 {acc['hits']}/{acc['graded']} = {acc['rate']:.0%}")
            if acc["graded"] >= 4 and acc["rate"] < 0.5:
                print("  命中率低于一半：这个提案方的「理由」不可采信，"
                      "别把它的解释当依据，只把它的输出当候选。")
        print(f"本谱面命中 {len(cov) - len(holes)}/{len(cov)} 类判据")
        if holes:
            print("  未命中：" + "、".join(holes))
        print("  这个数字低不代表谱子好，也不代表检测器漏 —— 九类判据各有触发样本"
              "（tests/test_audit.py 的 FIXTURES 会盯着这张表）。")
        print("  它只说明：在**这套判据**里已经到顶。想要更多改进，只能新增判据，"
              "而不是多跑几轮同样的搜索。")
    return result


SYSTEM_PROMPT = """你在为一个乐谱排版引擎调参。你的任务不是解释，是提出**一个**改动并预言它的效果。
只输出一个 JSON 对象，不要 Markdown 代码块，不要任何解释文字。

字段：
  param     必须是 bounds 里的键之一
  to        数字，必须落在 [lo, hi] 内，且不要贴着边界（贴边说明最优在区间外）
  why       一句话，必须引用 recentRejects 或 coverage 里的具体内容
  expected  {"metric": "serious" | "warn" | "sagitta", "delta": 数字, "tolerance": 数字}

硬规则：
1. 一次只改一个参数。同时改两个，指标一好就说不清是谁的功劳，一坏也说不清该回滚谁。
2. recentRejects 里已经出现过的「参数=值」不要再提，那个状态试过了。
3. 每次都要给 expected。预言零变化没有意义：它不可能错，也就什么都没证明。
4. 宁可提一个你能预言的小改动，也不要提一个你说不清的大改动。预言落空的代价是你的
   理由从此不被采信。
5. 如果所有指标都已经无法改善，就诚实一点：提出一个 to 与当前值相同的提案，并在 why
   里写「已到局部最优」。系统会拒绝它，但那比编一个假改动好。"""


def _extract_json(text: str):
    """从回复里抠出第一个 JSON 对象。

    不抠的话，模型一句「好的，我的提案是：」就能让整轮判成 malformed —— 那不是模型
    的错，是解析太脆。但抠出来之后仍然要过 `parse()` 的严格校验：宽容解析，严格验收。
    """
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", s)
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end <= start:
        return text
    try:
        return json.loads(s[start:end + 1])
    except json.JSONDecodeError:
        return text


def llm_proposer(client, *, model: str | None = None, temperature: float | None = None,
                 max_tokens: int = 2000):
    """把 LLM 包成 proposer。返回值仍然只是一份**提案**，它没有判决权。

    `client.chat` 失败会抛异常，由 `run()` 兜住并计入 strikes —— 一次网络抖动不该
    让整轮搜索作废，但连续抖动应该停。
    """
    stats = {"calls": 0, "latencyMs": 0, "lastError": ""}

    def propose_one(ctx: dict) -> dict:
        stats["calls"] += 1
        reply = client.chat(
            [{"role": "system", "content": SYSTEM_PROMPT},
             {"role": "user", "content": json.dumps(ctx, ensure_ascii=False)}],
            model=model, temperature=temperature, max_tokens=max_tokens)
        stats["latencyMs"] += reply.latency_ms
        return _extract_json(reply.content)

    propose_one.stats = stats          # 便于 CLI 打印调用次数与平均延迟
    return propose_one


def demo_proposer(ctx: dict):
    """确定性提案方，不接模型也能把整条链路跑通、写进测试。

    行为刻意拟人：看当前状态、看被拒记录、一次只动一个参数一档，并附一个狂妄的预言。
    它的存在是为了证明「闸门和台账不依赖模型」—— 换成真模型，闸门一行都不用改。
    """
    state, bounds = ctx["state"], ctx["bounds"]
    rejected = " ".join(ctx["recentRejects"])
    for name, (lo, hi) in bounds.items():
        cur = state[name]
        step = max(1.0, round((hi - lo) / 12))
        for target in (cur + step, cur - step):
            if lo <= target <= hi and f"{name}={target:g}" not in rejected:
                return {"param": name, "to": round(target, 1),
                        "why": f"往{'外' if target > cur else '内'}再挪一档试试",
                        "expected": {"metric": "serious", "delta": 0, "tolerance": 1.0}}
    return {"param": "ARC_CLEAR", "to": state["ARC_CLEAR"], "why": "无路可走",
            "expected": {"metric": "serious", "delta": 0}}


def main(argv: list[str] | None = None) -> int:
    import argparse

    from . import llm, paginate, profiles
    from .cli import load_bundle

    ap = argparse.ArgumentParser(description="提案-验证循环：模型提案，审计判决")
    ap.add_argument("bundle")
    ap.add_argument("--page", default="a4")
    ap.add_argument("--profile", default="plain", choices=[p.key for p in profiles.ALL],
                    help="plain=零依赖离线；enhanced=接模型提案（需密钥）")
    ap.add_argument("--model", default=None, help="覆盖默认模型")
    ap.add_argument("--max-tokens", type=int, default=2000,
                    help="单次提案的输出上限。推理模型（gpt-5 / claude-opus 系）会把预算先花在\n思考上，给 600 会得到空正文，看起来像网关故障")
    ap.add_argument("--temperature", type=float, default=None)
    ap.add_argument("--rounds", type=int, default=8)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    want, notes = profiles.resolve(args.profile)
    proposer = demo_proposer
    if want.key == "enhanced":
        client = llm.Client()
        if not client.available:
            print("密钥不可用：全部已失效或在冷却。", file=sys.stderr)
            return 2
        proposer = llm_proposer(client, model=args.model,
                                temperature=args.temperature, max_tokens=args.max_tokens)
    if not args.json:
        print(f"方案：{want.name}（{want.key}）· 提案：{want.proposer}")
        for n in notes:
            print(f"  · {n}")

    try:
        res = run(load_bundle(args.bundle), paginate.get_page(args.page), proposer,
                  rounds=args.rounds, patience=args.patience,
                  ledger_path=args.ledger, verbose=not args.json)
    finally:
        stats = getattr(proposer, "stats", None)
        if stats and stats["calls"]:
            print(f"模型调用 {stats['calls']} 次，平均 {stats['latencyMs'] // stats['calls']}ms")
    if args.json:
        print(json.dumps({k: v for k, v in res.items()
                          if k not in ("start", "best", "baseline")},
                         ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
