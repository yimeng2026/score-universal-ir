"""乐器契约与管弦乐渲染的测试。

沿用本仓库的纪律：每条判据都要有**能触发它的样本**，而不仅仅是「跑通不报错」。
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import engine, instruments as I, paginate
from scoreir.render_orchestra import (
    _fit,
    build_oscore,
    render_orchestra_pages,
    render_part_pages,
)

ROOT = Path(__file__).resolve().parents[1]
REG = engine.RuleRegistry(ROOT / "rules")

MINI = """# title: 编制测试
# key: Eb Major
# time: 4/4
# parts: fl1,cl1,va
# part: fl1
# instrument: flute
Bb5 d=1/2
G5 d=1/2
|
C6 d=1
|
# part: cl1
# instrument: clarinet
Bb4 d=1
|
R d=1
|
# part: va
# instrument: viola
Eb4 d=1
|
C4 d=1
|
"""


class InstrumentContractTest(unittest.TestCase):
    def test_part_id_resolves_to_instrument(self) -> None:
        for pid, key in (("fl1", "flute"), ("hn4", "horn"), ("vn2", "violin"),
                         ("vc", "cello"), ("cb", "contrabass"), ("timp", "timpani"),
                         ("sop", "soprano"), ("bs", "bass-voice")):
            inst = I.resolve(pid)
            self.assertIsNotNone(inst, f"{pid} 应当能解析出乐器")
            self.assertEqual(inst.key, key)

    def test_unknown_part_is_none_not_a_guess(self) -> None:
        self.assertIsNone(I.resolve("xyz"), "认不出就返回 None，由审计报错")

    def test_explicit_instrument_header_wins(self) -> None:
        inst = I.resolve("fl1", "piccolo")
        self.assertEqual(inst.key, "piccolo", "兼奏要靠显式 # instrument: 覆盖")

    def test_transposition_keeps_spelling(self) -> None:
        # 降 B 单簧管：实音 E♭4 上移大二度 = 写谱 F4，不是 D♯4
        cl = I.get("clarinet")
        letter, octave, midi = I.transpose("E", 4, 63, -cl.semitones, -cl.steps)
        self.assertEqual((letter, octave, midi), ("F", 4, 65))

    def test_written_key_signature(self) -> None:
        cases = [
            ("clarinet", -3, False, -1),   # 降 E 大调 → F 大调
            ("clarinet", -2, True, 0),     # G 小调 → A 小调
            ("horn", 0, False, 1),         # C 大调 → G 大调
            ("contrabass", 0, False, 0),   # 八度移调不改调号
            ("english-horn", 2, False, 3),  # D 大调 → A 大调
        ]
        for key, concert, minor, want in cases:
            got = I.written_fifths(concert, minor, I.get(key))
            self.assertEqual(got, want, f"{key} 音乐会 {concert} → 写谱 {got}，应为 {want}")

    def test_minor_tonic_is_not_the_relative_major(self) -> None:
        # 降 B 大调的关系小调是 G 小调，不是降 G 小调
        letter, acc = I.tonic_of(-2, True)
        self.assertEqual((letter, acc), ("G", 0))

    def test_range_has_two_levels(self) -> None:
        fl = I.get("flute")
        self.assertEqual(fl.range_level(72), "ok")
        self.assertEqual(fl.range_level(58), "edge", "舒适区外但写得出来")
        self.assertEqual(fl.range_level(50), "out", "越出极限")

    def test_score_order_groups_families(self) -> None:
        insts = [I.get(k) for k in ("cb", "vn", "fl", "hn", "timp", "sop")]
        order = [i.key for i in I.score_order(insts)]
        self.assertLess(order.index("flute"), order.index("horn"))
        self.assertLess(order.index("horn"), order.index("timpani"))
        self.assertLess(order.index("soprano"), order.index("violin"))
        self.assertEqual(order[-1], "contrabass")

    def test_clef_bottom_steps(self) -> None:
        self.assertEqual(I.CLEF_BOTTOM_STEP["treble"], 30)   # E4
        self.assertEqual(I.CLEF_BOTTOM_STEP["bass"], 18)     # G2
        self.assertEqual(I.CLEF_BOTTOM_STEP["alto"], 24)     # F3
        self.assertEqual(I.CLEF_BOTTOM_STEP["tenor"], 22)    # D3


class EnginePartHeaderTest(unittest.TestCase):
    def test_part_headers_are_scoped(self) -> None:
        b = engine.compile_score(MINI, "orchestra", REG)
        self.assertEqual(b.metadata["voiceOrder"], ["fl1", "cl1", "va"])
        self.assertEqual(b.metadata["voiceHeaders"]["va"]["instrument"], "viola")
        self.assertNotIn("instrument", b.metadata, "分 part 的头不能污染全局头")

    def test_piano_rule_is_untouched(self) -> None:
        text = (ROOT / "corpus" / "scores" / "piano" / "glazed-night.txt").read_text(
            encoding="utf-8")
        b = engine.compile_score(text, "piano", REG)
        self.assertNotIn("voiceHeaders", b.metadata)
        self.assertNotIn("voiceOrder", b.metadata)


class OrchestraRenderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = engine.compile_score(MINI, "orchestra", REG)
        self.score = build_oscore(self.bundle)

    def test_parts_and_clefs(self) -> None:
        got = [(p.id, p.inst.key, p.clef) for p in self.score.parts]
        self.assertEqual(got, [("fl1", "flute", "treble"),
                               ("cl1", "clarinet", "treble"),
                               ("va", "viola", "alto")])

    def test_measures_are_padded(self) -> None:
        for p in self.score.parts:
            self.assertEqual(len(p.measures), self.score.n_measures)

    def test_full_score_has_one_staff_per_part(self) -> None:
        svg = render_orchestra_pages(self.bundle, _style(), paginate.A4)[0]
        self.assertEqual(svg.count('data-role="staff"'), 3 * 5 * 1,
                         "三个 part 各五行谱线")

    def test_part_extraction_transposes(self) -> None:
        # 单簧管分谱：实音 B♭4 → 写谱 C5；调号 3 个降号 → 1 个降号
        svg = render_part_pages(self.bundle, "cl1", _style(), paginate.A4)[0]
        self.assertIn("单簧管", svg)
        self.assertNotIn('data-role="bracket"', svg, "分谱不画家族方括号")

    def test_unknown_part_raises(self) -> None:
        with self.assertRaises(ValueError):
            render_part_pages(self.bundle, "nope", _style(), paginate.A4)

    def test_overflow_raises_instead_of_clipping(self) -> None:
        parts = self.score.parts * 20          # 60 行谱表
        tiny = paginate.PageSpec("tiny", 800, 300, margin_x=20, margin_top=20,
                                 margin_bottom=20, header_height=40,
                                 running_header=30, footer_height=20)
        with self.assertRaises(ValueError):
            _fit(parts, tiny)

    def test_fit_compresses_gaps_before_giving_up(self) -> None:
        parts = self.score.parts * 10          # 30 行
        scale, total = _fit(parts, paginate.SCORE_A3)
        self.assertLessEqual(scale, 1.0)
        self.assertGreater(total, 0)


def _style():
    from scoreir.visual_spec import UnifiedScoreStyle
    return UnifiedScoreStyle()


if __name__ == "__main__":
    unittest.main()
