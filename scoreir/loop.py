"""参数搜索：以审计出的缺陷数为损失，在版面常数上做坐标下降。

为什么是坐标下降，不是贝叶斯优化 / 遗传算法
------------------------------------------
- 参数量不到 10 个，每个都有明确的物理含义和合理区间。维数低到用不着代理模型。
- 每次评估要渲染一次 77 小节的谱面（百毫秒级），够便宜，但也没便宜到能承受上千次采样。
  坐标下降每轮只需「参数量 × 候选数」次评估，通常两三轮就停。
- 最要紧的是**可解释**：报告会写「把 BARNUM_DY 从 52 调到 56，缺陷 0→0、拱高 30.5→30.9」。
  贝叶斯优化给不出这种句子，而这个仓库的每个常数都要能讲清理由。

回滚规则（为什么损失不降就丢弃）
--------------------------------
版面常数互相耦合：把上留白调小能多塞一行，却会让小节号撞弧线。所以只接受**严格变好**的
改动，同分一律回滚 —— 否则会在等分平台上来回横跳，跑到一个说不出理由的位置。

三道护栏
--------
1. 渲染抛异常 → 该组常数作废
2. 页数变化 → 作废（「三页」是对外交付的一部分，不能为了少 4px 留白变成四页）
3. 搜完跑测试 → 不绿则全部回滚，一个常数都不改
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import audit, render_piano
from .render_piano import render_grand_pages
from .visual_spec import UnifiedScoreStyle

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Param:
    name: str
    candidates: list[float]
    why: str


# 只放**版面几何**常数。音乐侧的参数（织体、曲式、和声）一律不进这个列表：
# 那些没有判定器，放进来就是让搜索去优化代理指标。
PARAMS: list[Param] = [
    Param("BARNUM_DY", [46.0, 48.0, 50.0, 52.0, 54.0, 56.0],
          "小节号离谱表多远：越大越不撞弧线，但越容易顶出系统框"),
    Param("ARC_CLEAR", [2.0, 3.0, 4.0, 5.0, 6.0],
          "弧顶与小节号之间必须留的空隙：这是「不撞」与「不压扁弧线」的直接权衡"),
    Param("ARC_BULGE_MAX", [26.0, 30.0, 34.0, 38.0],
          "长句圆滑线的拱高上限：太小吃不出乐句，太大顶到上一行的加线"),
    Param("ARC_BULGE_MIN", [7.0, 9.0, 11.0],
          "短句圆滑线的拱高下限：太小吃不出是弧线，太大像驼峰"),
    Param("SYS_TOP_PAD", [56.0, 60.0, 64.0, 68.0],
          "系统上方留白：给小节号和弧顶让出的高度，压小能多排一行"),
    Param("SYS_BOT_PAD", [54.0, 58.0, 62.0, 66.0],
          "系统下方留白：给发卡线和力度记号让出的高度"),
    Param("STAFF_GAP", [72.0, 78.0, 84.0],
          "两片谱表之间的距离：小了加线会互相侵入，大了整页显得松散"),
]


def _snapshot() -> dict[str, float]:
    return {p.name: float(getattr(render_piano, p.name)) for p in PARAMS}


def _apply(values: dict[str, float]) -> None:
    for name, v in values.items():
        setattr(render_piano, name, v)


@dataclass
class Trial:
    values: dict[str, float]
    serious: int
    warn: int
    sagitta: float
    pages: int
    ok: bool = True
    error: str = ""

    @property
    def key(self) -> tuple:
        """字典序：先消缺陷，再提拱高。

        缺陷是硬约束，不能拿拱高去换；缺陷清零之后才轮到「弧线别太扁」。
        三元的 —— 硬缺陷、警告、负拱高（取负是因为这里统一取最小）。
        不可用的试验排在最前，永远不会被选中。
        """
        if not self.ok:
            return (10 ** 6, 10 ** 6, 0.0)
        return (self.serious, self.warn, -round(self.sagitta, 2))


def evaluate(values: dict[str, float], bundle, page,
             baseline_pages: int) -> Trial:
    _apply(values)
    try:
        svgs = render_grand_pages(bundle, UnifiedScoreStyle(), page)
    except Exception as exc:                      # 常数组合把渲染搞崩了，作废
        return Trial(values, 0, 0, 0.0, 0, ok=False, error=f"{type(exc).__name__}: {exc}")
    if baseline_pages and len(svgs) != baseline_pages:
        # 页数变了就意味着「三页」这个交付承诺没守住，直接判死
        return Trial(values, 0, 0, 0.0, len(svgs), ok=False,
                     error=f"页数 {baseline_pages} → {len(svgs)}")
    rep = audit.audit_svgs(svgs)
    return Trial(values, rep["serious"], rep["warn"], rep["sagittaMean"], len(svgs))


def descend(bundle, page, *, rounds: int = 3, verbose: bool = True) -> dict:
    start = _snapshot()
    try:
        return _descend(bundle, page, start, rounds=rounds, verbose=verbose)
    finally:
        # 搜索过程靠改模块常数来渲染，退出时必须还原：否则调用方拿到的「源码里的值」
        # 和进程里实际生效的值不一致，下一次渲染会莫名其妙地换一套版面。
        _apply(start)


def _descend(bundle, page, start: dict[str, float], *,
             rounds: int, verbose: bool) -> dict:
    baseline = evaluate(start, bundle, page, baseline_pages=0)
    best = baseline
    history: list[dict] = []
    if verbose:
        print(f"起点：缺陷 {baseline.serious} / 警告 {baseline.warn} / "
              f"拱高 {baseline.sagitta}px / {baseline.pages} 页")

    for r in range(1, rounds + 1):
        improved = False
        for p in PARAMS:
            current_v = best.values[p.name]
            for cand in p.candidates:
                if cand == current_v:
                    continue
                trial_values = dict(best.values)
                trial_values[p.name] = cand
                trial = evaluate(trial_values, bundle, page, baseline.pages)
                better = trial.key < best.key
                history.append({
                    "round": r, "param": p.name, "from": current_v, "to": cand,
                    "accepted": better, "serious": trial.serious, "warn": trial.warn,
                    "sagitta": trial.sagitta, "error": trial.error,
                })
                if verbose:
                    mark = "采纳" if better else "放弃"
                    extra = f"  ({trial.error})" if trial.error else ""
                    print(f"  第{r}轮 {p.name} {current_v:g}→{cand:g}："
                          f"缺陷 {trial.serious} 警告 {trial.warn} "
                          f"拱高 {trial.sagitta}px … {mark}{extra}")
                if better:
                    best = trial
                    improved = True
                    break                      # 接受后从新位置继续扫这个参数
        if not improved:
            if verbose:
                print(f"  第{r}轮没有更好的组合，停止。")
            break

    return {"start": start, "best": best, "history": history,
            "baseline": baseline, "improved": best.key < baseline.key}


def _write_back(values: dict[str, float]) -> list[str]:
    """把胜出的常数写回源码。

    只替换 `NAME = <数字>` 这一种形态，改不到就报错而不是静默跳过 —— 静默跳过会
    让「已应用」变成谎话：报告说改了，源码没动。
    """
    path = Path(render_piano.__file__)
    text = path.read_text(encoding="utf-8")
    changed = []
    for name, v in values.items():
        new, n = re.subn(rf"^({name}\s*=\s*)([0-9.]+)", rf"\g<1>{v:g}", text, count=1, flags=re.M)
        if n != 1:
            raise SystemExit(f"写回失败：源码里找不到 `{name} = <数字>` 这一行")
        text = new
        changed.append(f"{name} = {v:g}")
    path.write_text(text, encoding="utf-8")
    return changed


def run_tests() -> dict:
    proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                          cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    tail = (proc.stderr or proc.stdout).strip().splitlines()
    ran, ok = 0, False
    for line in tail:
        if line.startswith("Ran "):
            try:
                ran = int(line.split()[1])
            except (IndexError, ValueError):
                pass
        if line.strip() == "OK" or line.startswith("OK ("):
            ok = True
        if line.startswith("FAILED"):
            ok = False
    return {"ok": ok, "ran": ran, "detail": "\n".join(tail[-8:])}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="版面常数的坐标下降：以审计缺陷为损失")
    ap.add_argument("bundle", help="IR / bundle JSON")
    ap.add_argument("--page", default="a4")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--apply", action="store_true", help="把胜出的常数写回源码（默认不写）")
    ap.add_argument("--skip-tests", action="store_true", help="跳过最终测试门禁（不建议）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    from . import paginate
    from .cli import load_bundle

    bundle = load_bundle(args.bundle)
    page = paginate.get_page(args.page)
    start = _snapshot()
    try:
        res = descend(bundle, page, rounds=args.rounds, verbose=not args.json)
        best: Trial = res["best"]

        tests = None
        if not args.skip_tests:
            if not args.json:
                print("\n跑测试门禁 …")
            tests = run_tests()
            if not args.json:
                print(f"  {tests['ran']} 项：{'通过' if tests['ok'] else '失败'}")
            if not tests["ok"]:
                if not args.json:
                    print(tests["detail"], file=sys.stderr)
                print("测试未通过，全部回滚，一个常数都没改。", file=sys.stderr)
                return 2

        applied = []
        changed = {k: v for k, v in best.values.items() if v != start[k]}
        if args.apply and res["improved"]:
            applied = _write_back(changed)
    finally:
        _apply(start)                              # 无论成败，进程内状态还原

    report = {
        "improved": res["improved"],
        "baseline": {"serious": res["baseline"].serious, "warn": res["baseline"].warn,
                     "sagitta": res["baseline"].sagitta, "pages": res["baseline"].pages},
        "best": {"serious": best.serious, "warn": best.warn,
                 "sagitta": best.sagitta, "pages": best.pages},
        "changed": {k: [start[k], best.values[k]] for k in best.values if best.values[k] != start[k]},        "applied": applied,
        "tests": tests,
        "evaluations": len(res["history"]),
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if (not tests or tests["ok"]) else 2

    print(f"\n评估 {report['evaluations']} 组常数。")
    if not res["improved"]:
        print("没有找到严格更好的组合 —— 当前常数已经在局部最优，不动。")
    else:
        print(f"缺陷 {res['baseline'].serious}→{best.serious}，"
              f"警告 {res['baseline'].warn}→{best.warn}，"
              f"拱高 {res['baseline'].sagitta}→{best.sagitta}px")
        for k, (a, b) in report["changed"].items():
            print(f"  {k}: {a:g} → {b:g}")
        if applied:
            print("已写回 scoreir/render_piano.py：")
            for line in applied:
                print(f"  {line}")
        else:
            print("未写回（加 --apply 才会改源码）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
