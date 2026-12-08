"""乐理校验层：把"人眼看着还行"变成可断言的判定。"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import engine, theory

ROOT = Path(__file__).resolve().parents[1]
REG = engine.RuleRegistry(ROOT / "rules")


def bundle(text: str, system: str = "piano"):
    return engine.compile_score(text, system, REG)


class ChordIdentifyTest(unittest.TestCase):
    def test_triad_is_not_read_as_seventh(self) -> None:
        # C-E-G 只是三和弦。若允许"省略七音"，它会被读成 C7，整份谱都会错。
        hit = theory.identify(frozenset({0, 4, 7}))
        self.assertIsNotNone(hit)
        self.assertEqual((hit["root"], hit["quality"]), (0, "maj"))

    def test_seventh_requires_seventh(self) -> None:
        hit = theory.identify(frozenset({0, 4, 7, 10}))
        self.assertEqual((hit["root"], hit["quality"]), (0, "dom7"))

    def test_triad_not_read_as_sixth(self) -> None:
        # A-C-E 是 Am，不是省略五音的 C6。音数必须限制候选模板。
        hit = theory.identify(frozenset({9, 0, 4}))
        self.assertEqual((hit["root"], hit["quality"]), (9, "min"))

    def test_omitted_fifth_allowed(self) -> None:
        hit = theory.identify(frozenset({0, 4}))
        self.assertIsNone(hit, "两个音不足以判定和弦")


class RomanNumeralTest(unittest.TestCase):
    def test_minor_key_degrees(self) -> None:
        self.assertEqual(theory.roman(9, "min", 9, "minor"), "i")
        self.assertEqual(theory.roman(5, "maj", 9, "minor"), "VI")
        self.assertEqual(theory.roman(4, "maj", 9, "minor"), "V")   # E 大调三和弦
        self.assertEqual(theory.roman(0, "maj", 9, "minor"), "III")

    def test_leading_tone_chord(self) -> None:
        # A 小调的 G# 是导音，构成 vii°，不是 VII
        self.assertEqual(theory.roman(8, "dim", 9, "minor"), "vii\u00b0")


class ExtractTest(unittest.TestCase):
    def test_voice_marker_splits_parts(self) -> None:
        text = ("# time: 1/4\n# voices: rh,lh\n# voice: rh\nC5 d=1/4\n|\n"
                "# voice: lh\nC3 d=1/4\n|\n")
        voices, meta = theory.extract(bundle(text))
        self.assertEqual(sorted(voices), ["lh", "rh"])
        self.assertEqual(len(voices["rh"]), 1)
        self.assertEqual(float(meta["time"]), 1.0)

    def test_sustained_note_counted_in_later_slices(self) -> None:
        # 右手长音必须在左手后续音的时间点上仍然计入，否则切片不完整
        text = ("# time: 3/4\n# voices: rh,lh\n# voice: rh\nC5 d=3/4\n|\n"
                "# voice: lh\nC3 d=1/4\nE3 d=1/4\nG3 d=1/4\n|\n")
        voices, _ = theory.extract(bundle(text))
        measure = {v: voices[v][0] for v in voices}
        slices = theory._slices(measure)
        self.assertEqual(len(slices), 3)
        for _, parts in slices:
            self.assertIn(72, parts["rh"], "长音应出现在每个切片的右手声部")


class AnalysisTest(unittest.TestCase):
    def test_parallel_fifths_detected(self) -> None:
        # 右手 C5→D5，左手 F3→G3：连续两个纯五度，同向
        text = ("# time: 2/4\n# voices: rh,lh\n# voice: rh\nC5 d=1/4\nD5 d=1/4\n|\n"
                "# voice: lh\nF3 d=1/4\nG3 d=1/4\n|\n")
        result = theory.analyze(bundle(text))
        self.assertTrue(any("平行" in w for w in result["warnings"]), result["warnings"])

    def test_staff_inversion_flagged(self) -> None:
        text = ("# time: 1/4\n# voices: rh,lh\n# voice: rh\nC4 d=1/4\n|\n"
                "# voice: lh\nC6 d=1/4\n|\n")
        result = theory.analyze(bundle(text))
        self.assertFalse(result["ok"])
        self.assertTrue(any("颠倒" in e for e in result["errors"]))

    def test_bar_overflow_is_warning_by_default_and_error_when_strict(self) -> None:
        # 4/4 小节里塞了 6 个四分音符
        text = "# time: 4/4\n" + "".join(f"C4 d=1/4\n" for _ in range(6)) + "|\n"
        loose = theory.analyze(bundle(text, "cmn"))
        strict = theory.analyze(bundle(text, "cmn"), strict_bars=True)
        self.assertTrue(loose["ok"])
        self.assertTrue(any("超过拍号" in w for w in loose["warnings"]))
        self.assertFalse(strict["ok"])

    def test_cadence_detected_in_original_piece(self) -> None:
        src = ROOT / "corpus" / "scores" / "piano" / "december-rain-v2.txt"
        result = theory.analyze(bundle(src.read_text(encoding="utf-8")))
        self.assertEqual(result["key"], {"tonic": "A", "mode": "minor"})
        last = result["cadences"][-1]
        self.assertEqual(last["type"], "正格终止")
        self.assertEqual(last["to"], "i")


class ValidateIntegrationTest(unittest.TestCase):
    def test_theory_flag_merges_into_report(self) -> None:
        src = ROOT / "corpus" / "scores" / "piano" / "december-rain-v2.txt"
        b = bundle(src.read_text(encoding="utf-8"))
        report = engine.validate(b, REG, theory=True)
        self.assertTrue(report["ok"])
        self.assertIn("theory", report)
        self.assertEqual(report["theory"]["key"]["tonic"], "A")

    def test_without_flag_no_theory_section(self) -> None:
        src = ROOT / "corpus" / "scores" / "cmn" / "c-major-3.txt"
        report = engine.validate(bundle(src.read_text(encoding="utf-8"), "cmn"), REG)
        self.assertNotIn("theory", report)


if __name__ == "__main__":
    unittest.main()
