"""《十二月的雨》第四稿：77 小节、三页 A4 的回归测试。

这一稿是整个仓库唯一一首"真的靠人工写作决定"的曲子，所以它同时是三条链路的
端到端样本：谱面文本能不能往返、乐理成不成立、版面能不能分页。任何一处改坏，
这里都该先响。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from scoreir import engine, render_piano
from scoreir.visual_spec import UnifiedScoreStyle

ROOT = Path(__file__).resolve().parent.parent
REG = engine.RuleRegistry(ROOT / "rules")
sys.path.insert(0, str(ROOT / "compositions"))

import december_rain_v4 as v4  # noqa: E402


class ScoreTextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = v4.build_score()

    def test_bar_count_matches_the_form(self) -> None:
        bars = sum(1 for line in self.text.splitlines() if line.strip() == "|") // 2
        self.assertEqual(bars, 77)
        self.assertEqual(sum(b - a + 1 for _l, a, b in v4.RANGES), 77)

    def test_every_section_starts_where_the_ranges_say(self) -> None:
        # RANGES 是表情层与文档共用的那张表，和实际小节数错位会让圆滑线跨段
        start = 1
        for label, a, b in v4.RANGES:
            self.assertEqual(a, start, f"{label} 的起始小节与上一段接不上")
            start = b + 1
        self.assertEqual(start, 78)

    def test_roundtrip_is_lossless(self) -> None:
        rep = engine.roundtrip(self.text, "piano", REG)
        self.assertTrue(rep["ok"])

    def test_no_validation_errors(self) -> None:
        rep = engine.validate(engine.compile_score(self.text, "piano", REG),
                              REG, theory=True, strict_bars=False)
        self.assertEqual(rep["errors"], [])

    def test_form_is_declared_and_parsed(self) -> None:
        bundle = engine.compile_score(self.text, "piano", REG)
        form = engine.validate(bundle, REG, theory=True)["theory"]["form"]
        self.assertTrue(form["declared"])
        self.assertEqual([s["label"] for s in form["sections"]],
                         ["Intro", "A", "A'", "B", "C", "A''", "A'''", "Coda"])

    def test_climax_falls_in_the_golden_window(self) -> None:
        bundle = engine.compile_score(self.text, "piano", REG)
        peak = engine.validate(bundle, REG, theory=True)["theory"]["form"]["peak"]
        self.assertTrue(peak["golden"], peak)
        self.assertGreaterEqual(peak["ratio"], 0.55)
        self.assertLessEqual(peak["ratio"], 0.72)

    def test_expression_layer_covers_every_section(self) -> None:
        marks = v4.expression_marks()
        flat = {bar: " ".join(v.values()) for bar, v in marks.items()}
        for label, a, b in v4.RANGES:
            self.assertIn("phrase=true", flat.get(b, ""), f"{label} 段尾没有换气点")
            starts = [bar for bar, tok in flat.items()
                      if a <= bar <= b and "slurStart=true" in tok]
            self.assertTrue(starts, f"{label} 段内一条圆滑线都没有")
        # 渐强必须有头有尾，否则发卡线会一直开到曲末
        self.assertIn("cresc=true", marks[41]["head"])
        self.assertIn("hairpinEnd=true", marks[48]["tail"])
        # 引子前两小节是整小节休止：给"没有音的地方"画圆滑线没有意义，
        # audit_sem 会把它记成硬缺陷 slur_on_rest
        self.assertNotIn("slur", flat.get(1, "") + flat.get(2, ""))


class LeftHandTextureTest(unittest.TestCase):
    """左手音型的唯一硬约束：每小节正好三拍。"""

    def test_every_texture_fills_exactly_one_bar(self) -> None:
        for name, _mel, chords, texture in v4.SECTIONS:
            for chord in chords:
                total = sum(d for _p, d in v4._lh(chord, texture))
                self.assertAlmostEqual(total, 3.0, places=6,
                                       msg=f"{name} 的 {chord} 不是 3 拍")

    def test_unknown_texture_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            v4._lh("Am", "nonsense")

    def test_octave_texture_stays_inside_the_bass_staff(self) -> None:
        # 往高处叠八度会撞进高音谱表，往低处叠会拖出三四条加线
        for chord in ("Am", "F", "C", "G", "Dm", "E"):
            notes = [p for p, _d in v4._lh(chord, "octave")]
            self.assertTrue(any("+" in n for n in notes), chord)
            for n in notes:
                for part in n.split("+"):
                    octave = int(part[-1])
                    self.assertLessEqual(octave, 4, f"{chord} 的 {part} 太高")


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        bundle = engine.compile_score(v4.build_score(), "piano", REG)
        cls.pages = render_piano.render_grand_pages(bundle, UnifiedScoreStyle())

    def test_it_really_needs_three_pages(self) -> None:
        self.assertEqual(len(self.pages), 3, "77 小节应当排成三页 A4")

    def test_every_page_is_a_complete_svg(self) -> None:
        for i, svg in enumerate(self.pages, 1):
            self.assertTrue(svg.startswith("<svg"), f"第 {i} 页不是 SVG")
            self.assertIn("viewBox", svg)
            self.assertIn("</svg>", svg)

    def test_page_footer_carries_the_page_number(self) -> None:
        self.assertIn("第 1 / 3 页", self.pages[0])
        self.assertIn("第 3 / 3 页", self.pages[2])

    def test_slurs_and_hairpins_are_drawn(self) -> None:
        # 圆滑线是二次贝塞尔（M…Q…），发卡线是两条斜线
        self.assertIn(" Q ", self.pages[0])
        joined = "".join(self.pages)
        self.assertGreater(joined.count(" Q "), 20, "圆滑线数量明显偏少")


if __name__ == "__main__":
    unittest.main()
