"""提案-验证循环的测试。

这里钉的不是「模型好不好」，而是**闸门管不管用**：越界的值进不来、试过的组合不再试、
看不见的改善不算改善、预言零变化不算命中。这四条一旦松掉，循环就会从「自我改进」
变成「自我确认」—— 日志一天比一天长，谱面一动不动。
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scoreir import audit, loop, paginate, propose, render_piano
from scoreir.cli import load_bundle

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "corpus" / "ir" / "piano__december-rain-v4.json"


def prop(param: str, to: float, metric: str = "serious", delta: float = 0.0) -> dict:
    return {"param": param, "to": to, "why": "测试用",
            "expected": {"metric": metric, "delta": delta}}


def scripted(seq: list[dict]):
    """按剧本出牌，用完之后就不动 —— 用来构造确定的失败场景。"""
    it = iter(seq)

    def f(ctx):
        try:
            return next(it)
        except StopIteration:
            return prop("ARC_CLEAR", ctx["state"]["ARC_CLEAR"])
    return f


class ParseTest(unittest.TestCase):
    def test_accepts_a_well_formed_proposal(self) -> None:
        p, why = propose.parse(prop("BARNUM_DY", 58, delta=-1))
        self.assertIsNotNone(p)
        self.assertEqual((p.param, p.to, p.metric, p.delta), ("BARNUM_DY", 58.0, "serious", -1.0))

    def test_rejects_unknown_param(self) -> None:
        self.assertEqual(propose.parse(prop("FONT_SIZE", 12))[1], "unknown_param")

    def test_rejects_out_of_bounds(self) -> None:
        # 模型不知道 BARNUM_DY=200 会把小节号甩到上一行去，所以这条闸必须硬
        self.assertEqual(propose.parse(prop("BARNUM_DY", 200))[1], "out_of_bounds")

    def test_rejects_missing_prediction(self) -> None:
        raw = prop("BARNUM_DY", 58)
        del raw["expected"]
        self.assertEqual(propose.parse(raw)[1], "malformed")

    def test_rejects_prediction_on_an_unknown_metric(self) -> None:
        self.assertEqual(propose.parse(prop("BARNUM_DY", 58, metric="beauty"))[1], "bad_metric")

    def test_rejects_non_numeric_value(self) -> None:
        self.assertEqual(propose.parse({"param": "BARNUM_DY", "to": "远一点", "why": "",
                                        "expected": {"metric": "serious", "delta": 0}})[1],
                         "malformed")


class GuardTest(unittest.TestCase):
    def test_edge_detects_bounds(self) -> None:
        b = propose.BOUNDS["BARNUM_DY"]
        self.assertTrue(propose._edge(64.0, b))
        self.assertTrue(propose._edge(40.2, b))
        self.assertFalse(propose._edge(52.0, b))

    def test_coverage_denominator_is_the_full_code_list(self) -> None:
        # 分母必须来自写死的全集：从结果反推分母，零命中的类型会直接消失
        cov = propose.coverage([])
        self.assertEqual(set(cov), set(audit.CODES))
        self.assertTrue(all(v == 0 for v in cov.values()))

    def test_gain_ignores_sagitta_above_the_floor(self) -> None:
        flat = loop.Trial({}, 0, 0, 34.0, 3)
        taller = loop.Trial({}, 0, 0, 38.0, 3)
        self.assertEqual(propose._gain(flat, taller), 0.0)
        # 低于地板时，拱高才算数
        low = loop.Trial({}, 0, 0, 24.0, 3)
        self.assertGreater(propose._gain(low, taller), propose.MIN_GAIN)

    def test_one_fewer_defect_is_a_real_gain(self) -> None:
        bad = loop.Trial({}, 1, 0, 34.0, 3)
        good = loop.Trial({}, 0, 0, 34.0, 3)
        self.assertGreaterEqual(propose._gain(bad, good), propose.MIN_GAIN)


class LedgerTest(unittest.TestCase):
    def test_remembers_and_reloads(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ledger.jsonl"
            lg = propose.Ledger(p)
            row = {"round": 1, "sig": "a|b", "param": "BARNUM_DY", "to": 58.0,
                   "why": "", "verdict": "accepted", "reason": "",
                   "predErr": 0.0, "predHit": True}
            lg.add(row)
            self.assertTrue(lg.seen("a|b", "BARNUM_DY", 58.0))
            again = propose.Ledger(p)
            self.assertTrue(again.seen("a|b", "BARNUM_DY", 58.0), "重启后判重必须仍然有效")
            self.assertEqual(json.loads(p.read_text(encoding="utf-8").splitlines()[0])["param"],
                             "BARNUM_DY")

    def test_vacuous_predictions_are_not_counted(self) -> None:
        lg = propose.Ledger()
        lg.add({"round": 1, "sig": "s", "param": "BARNUM_DY", "to": 1.0, "why": "",
                "verdict": "rejected", "reason": "", "predErr": 0.0, "predHit": None})
        self.assertEqual(lg.accuracy(), {"graded": 0, "hits": 0, "rate": None})
        lg.add({"round": 2, "sig": "s", "param": "BARNUM_DY", "to": 2.0, "why": "",
                "verdict": "rejected", "reason": "", "predErr": 0.5, "predHit": False})
        self.assertEqual(lg.accuracy()["graded"], 1)


@unittest.skipUnless(BUNDLE.exists(), "缺第四稿 IR")
class RunTest(unittest.TestCase):
    """真渲染。每次评估约 0.4 秒，所以每个用例只跑必要的轮数。"""

    def setUp(self) -> None:
        self.bundle = load_bundle(BUNDLE)
        self.page = paginate.get_page("a4")
        self.start = loop._snapshot()
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = Path(self.tmp.name) / "l.jsonl"

    def tearDown(self) -> None:
        loop._apply(self.start)
        self.tmp.cleanup()

    def test_out_of_bounds_proposals_abort_the_loop(self) -> None:
        res = propose.run(self.bundle, self.page,
                          scripted([prop("BARNUM_DY", 300), prop("ARC_CLEAR", -5)]),
                          rounds=4, patience=3, strikes=2,
                          ledger_path=self.ledger, verbose=False)
        self.assertIn("不合规", res["stopReason"])
        self.assertEqual(res["accepted"], [])

    def test_marginal_change_is_refused(self) -> None:
        # 56→58 只值 0.4px 拱高，低于可见阈值：不该为了它动常数
        propose.run(self.bundle, self.page, scripted([prop("BARNUM_DY", 58)]),
                    rounds=1, patience=1, ledger_path=self.ledger, verbose=False)
        reasons = [r["reason"] for r in propose.Ledger(self.ledger).rows]
        self.assertTrue(any("可见阈值" in r for r in reasons), reasons)

    def test_same_state_is_not_tried_twice(self) -> None:
        res = propose.run(self.bundle, self.page,
                          scripted([prop("BARNUM_DY", 58), prop("BARNUM_DY", 58),
                                    prop("BARNUM_DY", 58)]),
                          rounds=3, patience=9, ledger_path=self.ledger, verbose=False)
        rows = propose.Ledger(self.ledger).rows
        self.assertTrue(any(r["reason"].startswith("这个状态已经试过") for r in rows))
        self.assertEqual(len(res["accepted"]), 0)

    def test_real_defect_gets_fixed_and_constants_are_restored(self) -> None:
        # 44 是上一版交付里真实出现过的值：小节号被弧线切开
        render_piano.BARNUM_DY = 44.0
        before = loop.evaluate(loop._snapshot(), self.bundle, self.page, 0)
        self.assertGreater(before.serious, 0, "这个起点本该有硬缺陷")

        res = propose.run(self.bundle, self.page,
                          scripted([prop("BARNUM_DY", 56, delta=-1)]),
                          rounds=1, patience=1, ledger_path=self.ledger, verbose=False)

        self.assertEqual(len(res["accepted"]), 1)
        self.assertEqual(res["best"].serious, 0)
        # run() 还原的是**入口状态**（44），不是它搜到的 56。留下 56 就等于偷偷改了
        # 全局版面，调用方下一次渲染会拿到一套它没同意过的常数。
        self.assertEqual(render_piano.BARNUM_DY, 44.0,
                         "循环结束后必须还原入口常数，而不是留下搜到的值")

    def test_a_crashing_proposer_aborts_the_loop(self) -> None:
        # 网关 502 / 超时 / 密钥全失效都会让 proposer 抛异常。一次抖动不该作废整轮，
        # 但连续抖动必须停 —— 不能把进程和调用预算一起烧掉。
        def boom(ctx):
            raise RuntimeError("网关 502")

        res = propose.run(self.bundle, self.page, boom, rounds=4, patience=9, strikes=2,
                          ledger_path=self.ledger, verbose=False)
        self.assertIn("提案方连续异常", res["stopReason"])
        self.assertEqual(res["accepted"], [])

    def test_prediction_is_graded_against_reality(self) -> None:
        render_piano.BARNUM_DY = 44.0
        propose.run(self.bundle, self.page,
                    scripted([prop("BARNUM_DY", 56, delta=-1)]),
                    rounds=1, patience=1, ledger_path=self.ledger, verbose=False)
        rows = [r for r in propose.Ledger(self.ledger).rows if r["predHit"] is not None]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["predHit"], f"预言应命中：{rows[0]}")


if __name__ == "__main__":
    unittest.main()
