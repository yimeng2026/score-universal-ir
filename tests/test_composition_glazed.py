"""《琉璃夜》的回归测试：旋律、和声、表情、排版四层各锁一条。

这首曲子的意义不只是"又写了一首"。它是**语义审计写出来之后的第一首曲子** ——
表情层不是事后画上去的装饰，而是先被 audit_sem 的判据约束过再生成的。所以这里的
测试分两类：

  * 作曲层的硬约束（每小节三拍、曲式与段落一致、黄金分割的高点）；
  * 交付层的硬约束（零语义缺陷、零几何缺陷、页数）。

第二类是本轮真正新增的东西：以前"谱面看着还行"只能靠人眼，现在有两条可数的判据。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "compositions"))

from scoreir import audit, audit_sem, engine, render_piano  # noqa: E402

import glazed_night as gn  # noqa: E402


class ScoreTextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = gn.build_score()

    def test_bar_count_matches_the_form(self) -> None:
        bars = sum(1 for line in self.text.splitlines() if line.strip() == "|") // 2
        declared = sum(n for _name, _a, _b, n in [] ) or sum(
            b - a + 1 for _label, a, b in gn.RANGES)
        self.assertEqual(bars, 50)
        self.assertEqual(bars, declared)

    def test_every_section_starts_where_the_ranges_say(self) -> None:
        total = 0
        for label, a, b in gn.RANGES:
            self.assertEqual(a, total + 1, f"{label} 的起点接不上前一段")
            total = b
        self.assertEqual(total, 50)

    def test_roundtrip_is_lossless(self) -> None:
        reg = engine.RuleRegistry(ROOT / "rules")
        rep = engine.roundtrip(self.text, "piano", reg)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["fallbackNodes"], 0, "有字面保底说明有节点没被结构化")

    def test_no_validation_errors(self) -> None:
        reg = engine.RuleRegistry(ROOT / "rules")
        bundle = engine.compile_score(self.text, "piano", reg)
        rep = engine.validate(bundle, reg)
        self.assertEqual(rep.get("errors", []), [])

    def test_climax_falls_in_the_golden_window(self) -> None:
        """最高音要落在 55%–72% 之间。放太早像起步就喊，放太晚像收不回来。"""
        s = audit_sem.parse(self.text)
        names = "C C# D D# E F F# G G# A A# B".split()
        def midi(p):
            letter, octv = p[:-1], int(p[-1])
            acc = 1 if "#" in letter else (-1 if "b" in letter else 0)
            return names.index(letter[0] + ("#" if letter.endswith("#") else "")) + 12 * (octv + 1) + acc
        top, at = -1, 0
        for voice, evs in s.voices.items():
            for e in evs:
                for p in e.pitches:
                    m = midi(p)
                    if m > top:
                        top, at = m, e.measure
        where = (at + 1) / s.bars
        self.assertGreaterEqual(where, 0.55, f"最高音在第 {at + 1} 小节（{where:.0%}），太早")
        self.assertLessEqual(where, 0.72, f"最高音在第 {at + 1} 小节（{where:.0%}），太晚")

    def test_expression_layer_obeys_the_semantic_rules(self) -> None:
        """表情层的三条规矩，全部来自 audit_sem 报过的错。"""
        marks = gn.expression_marks()
        flat = {bar: " ".join(v.values()) for bar, v in marks.items()}
        for label, a, b in gn.RANGES:
            self.assertIn("phrase=true", flat.get(b, ""), f"{label} 段尾没有换气点")
            starts = [bar for bar, tok in flat.items() if a <= bar <= b and "slurStart=true" in tok]
            self.assertTrue(starts, f"{label} 段内一条圆滑线都没有")
        # 引子前两小节整小节休止：给休止画弧线是"给没有音的地方连线"
        self.assertNotIn("slur", flat.get(1, "") + flat.get(2, ""))
        # 每条渐强渐弱都要有头有尾
        for start, kind, end in gn.HAIRPINS:
            self.assertIn(f"{kind}=true", flat[start])
            self.assertIn("hairpinEnd=true", flat[end])


class LeftHandTextureTest(unittest.TestCase):
    def test_every_texture_fills_exactly_one_bar(self) -> None:
        seen = set()
        for _name, _mel, chords, texture in gn.SECTIONS:
            seen.add(texture)
            for chord in chords:
                total = sum(d for _p, d in gn._lh(chord, texture))
                self.assertAlmostEqual(total, 3.0, places=6,
                                       msg=f"{texture} 的 {chord} 不是三拍")
        for chord, texture in zip(gn.CODA_CHORDS, gn.CODA_TEXTURE):
            self.assertAlmostEqual(sum(d for _p, d in gn._lh(chord, texture)), 3.0, places=6)

    def test_octaves_only_go_up(self) -> None:
        """八度只往高叠。往下叠会让低音拖出三四条加线，把低音谱表下方塞满。"""
        for chord in gn.CHORDS:
            for _p, _d in gn._lh(chord, "wide"):
                pass
            bass = str(gn.CHORDS[chord]["bass"])
            # 只挑"同一个音的两个八度"这种成对写法；柱式和弦里的 C4+Eb4+G4 不算
            for pitch, _d in gn._lh(chord, "wide"):
                parts = pitch.split("+")
                if len(parts) != 2 or parts[0][0] != parts[1][0]:
                    continue
                low, high = parts
                self.assertEqual(low, bass)
                self.assertGreater(int(high[-1]), int(low[-1]), "八度只能往高叠")

    def test_unknown_texture_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            gn._lh("Cm", "nonsense")


class DeliveryTest(unittest.TestCase):
    """交付层的硬约束：语义干净、几何干净、页数稳定。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = gn.build_score()
        reg = engine.RuleRegistry(ROOT / "rules")
        cls.bundle = engine.compile_score(cls.text, "piano", reg)
        cls.pages = render_piano.render_grand_pages(cls.bundle, render_piano.UnifiedScoreStyle())

    def test_no_semantic_defects(self) -> None:
        res = audit_sem.audit(self.text)
        self.assertEqual(res["serious"], 0, res["defects"])
        self.assertEqual(res["warn"], 0, res["defects"])

    def test_no_geometric_defects(self) -> None:
        for i, svg in enumerate(self.pages, 1):
            res = audit.audit(svg)
            self.assertEqual(res["serious"], 0,
                             f"第 {i} 页有硬缺陷：{res['defects']}")
            self.assertEqual(res["warn"], 0, f"第 {i} 页有警告：{res['defects']}")

    def test_it_is_a_multi_page_deliverable(self) -> None:
        self.assertGreaterEqual(len(self.pages), 2, "50 小节至少要两页")
        for i, svg in enumerate(self.pages, 1):
            self.assertIn(f"第 {i} / {len(self.pages)} 页", svg)

    def test_slurs_and_hairpins_are_drawn(self) -> None:
        joined = "".join(self.pages)
        self.assertIn(" Q ", joined, "圆滑线是二次贝塞尔，没有 Q 就没有弧")
        # 渐强的楔形是两条斜线，宽度逐段变化；至少有若干条短斜线存在
        self.assertGreater(joined.count("<line"), 100)


if __name__ == "__main__":
    unittest.main()
