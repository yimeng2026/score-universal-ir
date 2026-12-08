"""《夜航》的回归测试：体量、篇幅、连贯性三层各锁几条。

这首曲子要解决的不是「再写一首」，而是两个可测的问题：

  体量   92 小节、725 个事件 —— 前者锁小节数，后者锁音符数，
         只锁小节数会被「每小节一个全音符」骗过去。
  连贯   覆盖率 ≥ 90%、动机密度 ≥ 1.5 处/小节、四种形态都有 ——
         这三条一起才能排除「靠重复堆长度」和「一段一个新主题」两种作弊。

交付层沿用《琉璃夜》的两条判据：语义零缺陷、几何零缺陷。它们这次各自又抓到了
真问题（弧线穿符头、整页小节号消失），所以留在测试里不是为了好看。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "compositions"))

from scoreir import audit, audit_sem, engine, motifs, render_piano  # noqa: E402

import night_voyage as nv  # noqa: E402

BAR_TOTAL = 92


class FormTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = nv.build_score()

    def test_bar_count(self) -> None:
        bars = sum(1 for line in self.text.splitlines() if line.strip() == "|") // 2
        self.assertEqual(bars, BAR_TOTAL)

    def test_sections_are_contiguous(self) -> None:
        total = 0
        for label, a, b in nv.RANGES:
            self.assertEqual(a, total + 1, f"{label} 的起点接不上前一段")
            self.assertGreater(b, a - 1)
            total = b
        self.assertEqual(total, BAR_TOTAL)

    def test_form_header_matches_the_ranges(self) -> None:
        header = dict(nv.HEADERS)["form"]
        parsed = audit_sem.parse(self.text).form
        self.assertEqual([n for n, _a, _b in parsed],
                         [n for n, _a, _b in nv.RANGES])
        self.assertIn("Coda(16)", header)

    def test_volume(self) -> None:
        """体量：不只看小节数，也看音符密度。"""
        res = audit_sem.audit(self.text)
        self.assertGreaterEqual(res["events"], 700, "92 小节只有六七百个事件，说明织体太稀")
        self.assertGreaterEqual(res["events"] / res["bars"], 7.0,
                                "每个小节不到 7 个事件，撑不起夜曲的写法")

    def test_roundtrip_is_lossless(self) -> None:
        reg = engine.RuleRegistry(ROOT / "rules")
        rep = engine.roundtrip(self.text, "piano", reg)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["fallbackNodes"], 0)

    def test_no_validation_errors(self) -> None:
        reg = engine.RuleRegistry(ROOT / "rules")
        bundle = engine.compile_score(self.text, "piano", reg)
        rep = engine.validate(bundle, reg)
        self.assertEqual(rep.get("errors", []), [])

    def test_climax_falls_in_the_golden_window(self) -> None:
        s = audit_sem.parse(self.text)
        top, at = -1, 0
        for evs in s.voices.values():
            for e in evs:
                for p in e.pitches:
                    m = motifs.midi(p)
                    if m > top:
                        top, at = m, e.measure
        where = (at + 1) / s.bars
        self.assertGreaterEqual(where, 0.55, f"最高音在第 {at + 1} 小节（{where:.0%}），太早")
        self.assertLessEqual(where, 0.72, f"最高音在第 {at + 1} 小节（{where:.0%}），太晚")

    def test_ends_on_the_picardy_third(self) -> None:
        """f 小调收在同主音大三和弦上：A♮ 是那个「亮一下」的音，Ab 会让它变回小调。"""
        last = audit_sem.parse(self.text).voices["rh"][-1]
        self.assertIn("A5", last.pitches)
        self.assertNotIn("Ab5", last.pitches)

    def test_expression_layer_obeys_the_semantic_rules(self) -> None:
        marks = nv.expression_marks()
        flat = {bar: " ".join(v.values()) for bar, v in marks.items()}
        for label, a, b in nv.RANGES:
            self.assertTrue(
                any(bar == b and "phrase=true" in tok for bar, tok in flat.items())
                or any(bar == b and "phrase=true" in tok for bar, tok in flat.items()),
                f"{label} 段尾没有换气点")
        # 第 2 小节右手整小节休止，呼吸只能记在左手：给休止画弧线没有意义
        self.assertNotIn("slur", flat.get(1, "") + flat.get(2, ""))
        self.assertIn("phrase=true", flat.get(2, ""))
        for start, kind, end in nv.HAIRPINS:
            self.assertIn(f"{kind}=true", flat[start])
            self.assertIn("hairpinEnd=true", flat[end])


class TextureTest(unittest.TestCase):
    def test_every_texture_fills_exactly_one_bar(self) -> None:
        textures = {tx for _n, _m, _c, tx, _s in nv.SECTIONS} | set(nv.CODA_TEXTURE)
        for texture in textures:
            for chord in nv.CHORDS:
                total = sum(d for _p, d in nv._lh(chord, texture))
                self.assertAlmostEqual(total, 3.0, places=6, msg=f"{texture} 的 {chord}")

    def test_left_hand_stays_inside_the_bass_staff(self) -> None:
        """左手内声部不能飞出低音谱表。

        上一稿的 `block` 把 Fm 写成 C4-F4-Ab4，Ab4 在低音谱表上是上加六线 ——
        渲染出来是三个音飘在谱表上方，和右手抢同一片空白。顶音压到 E4 以内，
        低于 Db2 的也不写（每个音都要多挂两三条加线）。
        """
        ceiling = motifs.midi("E4")
        floor = motifs.midi("Db2")
        for chord, spec in nv.CHORDS.items():
            self.assertGreaterEqual(motifs.midi(str(spec["bass"])), floor, chord)
            for name in spec["block"]:          # type: ignore[union-attr]
                self.assertLessEqual(motifs.midi(str(name)), ceiling, f"{chord} 的柱式顶音 {name}")

    def test_octaves_only_go_up(self) -> None:
        for chord in nv.CHORDS:
            for pitch, _d in nv._lh(chord, "octaves"):
                parts = pitch.split("+")
                if len(parts) != 2:
                    continue
                self.assertLess(int(parts[0][-1]), int(parts[1][-1]), "八度只能往高叠")

    def test_unknown_texture_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            nv._lh("Fm", "nonsense")


class CoherenceTest(unittest.TestCase):
    """连贯性：这是本轮新增的可测判据（`scoreir/motifs.py`）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = nv.build_score()
        cls.rep = motifs.report(cls.text)

    def test_coverage(self) -> None:
        self.assertGreaterEqual(self.rep["coverage"], 0.90,
                                motifs.line(self.rep))

    def test_density(self) -> None:
        hits = sum(motifs.totals(self.rep).values())
        self.assertGreaterEqual(hits / self.rep["total"], 1.5,
                                "动机密度不够：长度是靠新材料堆的，不是靠展开")

    def test_all_four_forms_appear(self) -> None:
        for name, d in self.rep["motifs"].items():
            for form in ("proto", "seq", "frag", "inv"):
                self.assertGreater(d[form], 0, f"{name} 缺少 {form} 形态")

    def test_no_material_is_unused(self) -> None:
        """转调后的调（关系大调 Ab、下属 Db）都必须真的出现过。"""
        used = {c for _n, _m, chords, _t, _s in nv.SECTIONS for c in chords}
        used |= set(nv.CODA_CHORDS)
        for chord in ("Fm", "Ab", "Db", "C7"):
            self.assertIn(chord, used, f"{chord} 在和声表里但没被用到")


class DeliveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = nv.build_score()
        reg = engine.RuleRegistry(ROOT / "rules")
        bundle = engine.compile_score(cls.text, "piano", reg)
        cls.pages = render_piano.render_grand_pages(bundle, render_piano.UnifiedScoreStyle())

    def test_no_semantic_defects(self) -> None:
        res = audit_sem.audit(self.text)
        self.assertEqual(res["serious"], 0, res["defects"])
        self.assertEqual(res["warn"], 0, res["defects"])

    def test_no_geometric_defects(self) -> None:
        for i, svg in enumerate(self.pages, 1):
            res = audit.audit(svg)
            self.assertEqual(res["serious"], 0, f"第 {i} 页有硬缺陷：{res['defects']}")
            self.assertEqual(res["warn"], 0, f"第 {i} 页有警告：{res['defects']}")

    def test_page_count(self) -> None:
        self.assertGreaterEqual(len(self.pages), 3, "92 小节至少要三页")
        for i, svg in enumerate(self.pages, 1):
            self.assertIn(f"第 {i} / {len(self.pages)} 页", svg)

    def test_every_page_has_bar_numbers(self) -> None:
        """整页一个小节号都没有时，翻谱根本没法定位（这版真的发生过）。"""
        for i, svg in enumerate(self.pages, 1):
            self.assertGreater(svg.count('class="mnum"'), 0, f"第 {i} 页没有小节号")

    def test_slurs_are_drawn(self) -> None:
        self.assertIn(" Q ", "".join(self.pages), "圆滑线是二次贝塞尔")


if __name__ == "__main__":
    unittest.main()
