"""跨文化乐理规则：`theory_rules/<id>.json` 的声明式校验。

设计目标是"乐理即数据"——古琴、工尺、Sargam 的规矩写进 JSON，引擎只认
`checks[].kind` 这几种通用形状。所以测试既要覆盖每种 kind，也要覆盖
"规则文件坏掉时不能把整条流水线炸掉"。
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scoreir import engine
from scoreir.theory_rules import RuleCheck, TheoryRuleSet, summarize

ROOT = Path(__file__).resolve().parent.parent
REG = engine.RuleRegistry(ROOT / "rules")
RULES = TheoryRuleSet(ROOT / "theory_rules")


def compile_text(text: str, system: str):
    return engine.compile_score(text, system, REG)


def sargam(body: str, raga: str = "", tala: str = "") -> str:
    head = "# title: t\n"
    if raga:
        head += f"# raga: {raga}\n"
    if tala:
        head += f"# tala: {tala}\n"
    return head + body


class RuleLoadingTest(unittest.TestCase):
    def test_shipped_rule_files_are_discovered(self) -> None:
        ids = set(RULES.rules)
        for expected in ("sargam", "gongche", "jianpu", "jianzipu", "cpp"):
            self.assertIn(expected, ids)

    def test_template_file_is_skipped(self) -> None:
        # 下划线开头是模板，不该被当成生效规则
        self.assertNotIn("_template", RULES.rules)

    def test_broken_json_does_not_raise(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            Path(d, "bad.json").write_text("{ 不是 json", encoding="utf-8")
            rs = TheoryRuleSet(d)
            self.assertEqual(rs.rules, {})

    def test_missing_directory_is_empty(self) -> None:
        rs = TheoryRuleSet(ROOT / "no-such-dir")
        self.assertEqual(rs.for_system("sargam"), [])

    def test_applies_to_filters_by_system(self) -> None:
        self.assertTrue(RULES.for_system("sargam"))
        self.assertEqual(RULES.for_system("piano")[0]["id"], "cpp")


class DegreeRangeTest(unittest.TestCase):
    def test_all_seven_degrees_pass(self) -> None:
        text = sargam("Sa d=1/4\nRe d=1/4\nGa d=1/4\nMa d=1/4\nPa d=1/4\n"
                      "Dha d=1/4\nNi d=1/4\n|\n")
        res = [r for r in RULES.check(compile_text(text, "sargam"), "sargam")
               if r.ruleId == "sargam"]
        self.assertEqual(res[0].errors, [])

    def test_custom_range_flags_out_of_range(self) -> None:
        # 用一份临时规则把上限压到 5，验证 kind 本身接得上
        rule = {"id": "trange", "appliesTo": ["sargam"], "checks": [
            {"kind": "degreeRange", "field": "scaleStep", "min": 1, "max": 5}]}
        with tempfile.TemporaryDirectory() as d:
            Path(d, "trange.json").write_text(
                json.dumps(rule, ensure_ascii=False), encoding="utf-8")
            text = sargam("Sa d=1/4\nNi d=1/4\n|\n")
            res = TheoryRuleSet(d).check(compile_text(text, "sargam"), "sargam")
        self.assertFalse(res[0].ok)
        self.assertIn("Ni", res[0].errors[0])


class ScaleSetTest(unittest.TestCase):
    def test_bhoopali_rejects_ma(self) -> None:
        text = sargam("Sa d=1/4\nRe d=1/4\nGa d=1/4\nMa d=1/4\n|\n",
                      raga="Bhoopali")
        res = RULES.check(compile_text(text, "sargam"), "sargam")
        joined = " ".join(res[0].warnings)
        self.assertIn("音阶里没有", joined)
        self.assertIn("[4]", joined)

    def test_bhoopali_accepts_its_own_notes(self) -> None:
        text = sargam("Sa d=1/4\nRe d=1/4\nGa d=1/4\nPa d=1/4\nDha d=1/4\n|\n",
                      raga="Bhoopali")
        res = RULES.check(compile_text(text, "sargam"), "sargam")
        self.assertFalse(any("音阶里没有" in w for w in res[0].warnings))

    def test_unknown_raga_is_simply_not_checked(self) -> None:
        text = sargam("Sa d=1/4\n|\n", raga="NotARaga")
        res = RULES.check(compile_text(text, "sargam"), "sargam")
        self.assertEqual(res[0].errors, [])


class MovesTest(unittest.TestCase):
    def test_yaman_aroha_avoids_pa(self) -> None:
        # Yaman 上行绕开 Pa 是它最著名的特征
        text = sargam("Sa d=1/4\nRe d=1/4\nGa d=1/4\nMa d=1/4\nPa d=1/4\n|\n",
                      raga="Yaman")
        res = RULES.check(compile_text(text, "sargam"), "sargam")
        self.assertTrue(any("4→5" in w for w in res[0].warnings))

    def test_yaman_legal_leap_passes(self) -> None:
        text = sargam("Sa d=1/4\nRe d=1/4\nGa d=1/4\nMa d=1/4\nDha d=1/4\n|\n",
                      raga="Yaman")
        res = RULES.check(compile_text(text, "sargam"), "sargam")
        self.assertFalse(any("4→5" in w or "4→" in w for w in res[0].warnings))


class CycleTest(unittest.TestCase):
    def test_teentaal_needs_sixteen_beats(self) -> None:
        text = sargam("Sa d=1/4\n|\n", tala="Teentaal")
        res = RULES.check(compile_text(text, "sargam"), "sargam")
        self.assertTrue(any("节拍周期没有闭合" in w for w in res[0].warnings))

    def test_sixteen_beats_closes_the_cycle(self) -> None:
        body = "Sa d=1\n|\n" * 4          # 4 小节 × 4 拍
        text = sargam(body, tala="Teentaal")
        res = RULES.check(compile_text(text, "sargam"), "sargam")
        self.assertFalse(any("没有闭合" in w for w in res[0].warnings))


class GongcheTest(unittest.TestCase):
    def test_ban_and_yan_are_not_degree_zero_pitches(self) -> None:
        # 板/眼是节奏标记，scaleStep=0 表示"这一格没有音高"，不能报"第 0 级越界"
        text = (ROOT / "corpus" / "scores" / "gongche" / "kunqu.txt").read_text(
            encoding="utf-8")
        res = RULES.check(compile_text(text, "gongche"), "gongche")
        for r in res:
            self.assertEqual(r.errors, [], f"板眼被当成音高: {r.errors}")

    def test_pian_yin_on_strong_beat_is_warned(self) -> None:
        # 凡(4) / 乙(7) 是偏音；落在小节强拍上就带西洋大小调味了
        text = ("# title: t\n# diao: 小工调\n# ban: 一板三眼\n"
                "凡 d=1/4\n上 d=1/4\n尺 d=1/4\n工 d=1/4\n|\n")
        res = RULES.check(compile_text(text, "gongche"), "gongche")
        joined = " ".join(res[0].warnings)
        self.assertIn("偏音", joined)
        self.assertIn("凡", joined)

    def test_zheng_yin_on_strong_beat_is_fine(self) -> None:
        text = ("# title: t\n# diao: 小工调\n# ban: 一板三眼\n"
                "上 d=1/4\n尺 d=1/4\n工 d=1/4\n六 d=1/4\n|\n")
        res = RULES.check(compile_text(text, "gongche"), "gongche")
        self.assertFalse(any("偏音" in w for w in res[0].warnings))


class HelpersTest(unittest.TestCase):
    def test_rule_check_ok_property(self) -> None:
        self.assertTrue(RuleCheck("x").ok)
        self.assertFalse(RuleCheck("x", errors=["bad"]).ok)

    def test_summarize_marks_failures(self) -> None:
        text = sargam("Sa d=1/4\nNi d=1/4\n|\n")
        rule = {"id": "tr", "appliesTo": ["sargam"], "checks": [
            {"kind": "degreeRange", "field": "scaleStep", "min": 1, "max": 3}]}
        with tempfile.TemporaryDirectory() as d:
            Path(d, "tr.json").write_text(json.dumps(rule), encoding="utf-8")
            res = TheoryRuleSet(d).check(compile_text(text, "sargam"), "sargam")
        self.assertIn("有错误", summarize(res))
        self.assertTrue(res[0].to_dict()["errors"])

    def test_engine_validate_includes_rule_checks(self) -> None:
        # 引擎的 validate 要把跨文化规则接进报告，而不是只跑西洋乐理
        text = sargam("Sa d=1/4\n|\n", tala="Teentaal")
        rep = engine.validate(compile_text(text, "sargam"), REG, theory=True)
        self.assertIn("ruleChecks", rep)
        self.assertTrue(rep["ruleChecks"])


if __name__ == "__main__":
    unittest.main()
