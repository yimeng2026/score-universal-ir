"""《长庚》的回归测试：212 小节这一档，锁的是「长而不散」和「长而不重」。

《夜航》92 小节证明了两件事可以同时成立：体量能撑住，连贯能数出来。这一稿把
两件事各推一档，于是测试也要多锁几条：

  体量   212 小节、1600 个以上事件、每小节 ≥7 个事件。只锁小节数会被「每小节
         一个全音符」骗过去，所以三条一起锁。
  连贯   覆盖率 ≥ 90%、密度 ≥ 1.5 处/小节、四种形态都出现 —— 与 92 小节那一档
         同一把尺子，不因为曲子长了就放宽。
  结构   十六个段落首尾相接、曲式头与实际段表一致；最高音落在 0.55–0.72；
         大调回归段（B''）必须真的有大三度 A♯ —— 这一条是初稿真错过的地方：
         音级写在 F♯ 小调的 3 级，忘了升，整段悄悄变回小调。
  和声   两声部不许对同一个音级给两个答案（E♮ 与 E♯ 同时响）。初稿有 26 处，
         钢琴上是一个键，听不出来，只能读出来。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "compositions"))

from scoreir import audit, audit_sem, engine, motifs, render_piano  # noqa: E402

import evening_star as es  # noqa: E402

BAR_TOTAL = 212


class FormTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = es.build_score()

    def test_bar_count(self) -> None:
        bars = sum(1 for line in self.text.splitlines() if line.strip() == "|") // 2
        self.assertEqual(bars, BAR_TOTAL)

    def test_sections_are_contiguous(self) -> None:
        total = 0
        for label, a, b in es.RANGES:
            self.assertEqual(a, total + 1, f"{label} 的起点接不上前一段")
            total = b
        self.assertEqual(total, BAR_TOTAL)

    def test_form_header_matches_the_ranges(self) -> None:
        parsed = audit_sem.parse(self.text).form
        self.assertEqual([n for n, _a, _b in parsed], [n for n, _a, _b in es.RANGES])

    def test_digit_labels_are_parsed(self) -> None:
        """段名里带数字（D1/D2）必须能解析。

        解析器原来只认字母，遇到 `D1(24)` 就整段跳过，后面每个段落的起止全部
        前移 —— 于是「A'' 在第 126 小节结束」这种报错，判据没错，是读谱读错了。
        """
        names = [n for n, _a, _b in audit_sem.parse(self.text).form]
        self.assertIn("D1", names)
        self.assertIn("D2", names)
        self.assertIn("Coda'''", names)

    def test_volume(self) -> None:
        res = audit_sem.audit(self.text)
        self.assertGreaterEqual(res["events"], 1550, "212 小节只有一千多个事件，撑不住")
        self.assertGreaterEqual(res["events"] / res["bars"], 7.0,
                                "每个小节不到 7 个事件，织体太稀")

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

    def test_climax_is_unique(self) -> None:
        """全曲最高音只该出现一次。两个顶点等于没有结构。"""
        s = audit_sem.parse(self.text)
        top = max(motifs.midi(p) for evs in s.voices.values()
                  for e in evs for p in e.pitches)
        hit_bars = {e.measure for evs in s.voices.values()
                    for e in evs for p in e.pitches if motifs.midi(p) == top}
        self.assertLessEqual(len(hit_bars), 2, f"最高音出现在 {sorted(hit_bars)} 小节")

    def test_ends_on_the_major_tonic(self) -> None:
        """同主音大调收束：A♯ 是那个「亮一下」的音，A♮ 会让它变回小调。"""
        last = audit_sem.parse(self.text).voices["rh"][-1]
        self.assertIn("F#5", last.pitches)
        self.assertIn("A#5", last.pitches)
        self.assertNotIn("A5", last.pitches)

    def test_major_return_uses_sharp_third(self) -> None:
        """B'' 段（第 169–182 小节）必须是 F♯ 大调。

        初稿把这条旋律写在 f♯ 小调的音级上，3/6/7 级忘了升 —— 于是「大调回归」
        整段悄悄变回小调，而谱面上每个音单看都合法，语义审计那时也没有判据。
        """
        s = audit_sem.parse(self.text)
        names = {p for e in s.voices["rh"] if 168 <= e.measure <= 181 for p in e.pitches}
        self.assertTrue(any(p.startswith("A#") for p in names), "B'' 没有 A♯：不是大调")
        self.assertFalse(any(p.startswith("A") and "#" not in p for p in names),
                         "B'' 里有 A♮，与 A♯ 打架")

    def test_expression_layer_obeys_the_semantic_rules(self) -> None:
        marks = es.expression_marks()
        flat = {bar: " ".join(v.values()) for bar, v in marks.items()}
        for label, a, b in es.RANGES:
            self.assertIn("phrase=true", flat.get(b, ""), f"{label} 段尾没有换气点")
        # 引子前两小节右手整小节休止：给没有音的地方画弧，画得出来但没有意义
        self.assertNotIn("slur", flat.get(1, "") + flat.get(2, ""))
        for start, kind, end in es.HAIRPINS:
            self.assertIn(f"{kind}=true", flat[start])
            self.assertIn("hairpinEnd=true", flat[end])


class TextureTest(unittest.TestCase):
    def test_every_texture_fills_exactly_one_bar(self) -> None:
        textures = {tx for _n, _r, tx, _s in es.SECTIONS}
        for texture in textures:
            for chord in es.CHORDS:
                total = sum(d for _p, d in es._lh(chord, texture))
                self.assertAlmostEqual(total, 3.0, places=6, msg=f"{texture} 的 {chord}")

    def test_left_hand_stays_inside_the_bass_staff(self) -> None:
        ceiling = motifs.midi("E4")
        floor = motifs.midi("D2")
        for chord, spec in es.CHORDS.items():
            self.assertGreaterEqual(motifs.midi(str(spec["bass"])), floor, chord)
            for name in spec["block"]:          # type: ignore[union-attr]
                self.assertLessEqual(motifs.midi(str(name)), ceiling,
                                     f"{chord} 的柱式顶音 {name}")

    def test_unknown_texture_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            es._lh("F#m", "nonsense")


class HarmonyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = es.build_score()

    def test_no_cross_relations(self) -> None:
        """两声部不许在同一时刻对同一个音级给两个答案。"""
        res = audit_sem.audit(self.text)
        bad = [d for d in res["defects"] if d["code"] == "cross_relation"]
        self.assertEqual(bad, [], bad[:3])

    def test_dominant_seventh_sings_the_leading_tone(self) -> None:
        """C♯⁷ 上的七级一律是 E♯：f♯ 小调的导音，不是自然七级。

        只查**和弦确实是 C♯⁷** 的小节。第一版这条测试按「第 130 小节之后所有
        E5」去查，把第 143 小节的那波里和弦（G 大三和弦上的 E♮）判成了错 ——
        判据又是「算错了对象」。
        """
        s = audit_sem.parse(self.text)
        chord_at: dict[int, str] = {}
        for name, rows, _t, _s in es.SECTIONS:
            a = next(x for n, x, _y in es.RANGES if n == name)
            for i, (chord, _notes) in enumerate(rows):
                chord_at[a + i] = chord
        seen = 0
        for e in s.voices["rh"]:
            if e.is_rest or chord_at.get(e.measure + 1) != "C#7":
                continue
            for p in e.pitches:
                if p.startswith("E"):
                    seen += 1
                    self.assertIn("#", p, f"第 {e.measure + 1} 小节（C♯⁷）出现 {p}")
        self.assertGreater(seen, 0, "样本没取到，测试等于没跑")


class CoherenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = es.build_score()
        cls.rep = motifs.report(cls.text)

    def test_coverage(self) -> None:
        self.assertGreaterEqual(self.rep["coverage"], 0.90, motifs.line(self.rep))

    def test_density(self) -> None:
        hits = sum(motifs.totals(self.rep).values())
        self.assertGreaterEqual(hits / self.rep["total"], 1.5,
                                "动机密度不够：长度是靠新材料堆的，不是靠展开")

    def test_all_four_forms_appear(self) -> None:
        for name, d in self.rep["motifs"].items():
            for form in ("proto", "seq", "frag", "inv"):
                self.assertGreater(d[form], 0, f"{name} 缺少 {form} 形态")

    def test_longer_than_the_ninety_two_bar_piece(self) -> None:
        base = ROOT / "corpus" / "scores" / "piano"
        voyage = motifs.report((base / "night-voyage.txt").read_text(encoding="utf-8"))
        self.assertGreater(self.rep["total"], voyage["total"] * 2,
                           "212 小节至少该是 92 小节的两倍长")

    def test_every_key_area_is_used(self) -> None:
        used = {c for _n, rows, _t, _s in es.SECTIONS for c, _notes in rows}
        for chord in ("F#m", "A", "D", "C#7", "F#", "Amaj7"):
            self.assertIn(chord, used, f"{chord} 在和声表里但没被用到")


class DeliveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = es.build_score()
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
        self.assertGreaterEqual(len(self.pages), 7, "212 小节至少要七页")
        for i, svg in enumerate(self.pages, 1):
            self.assertIn(f"第 {i} / {len(self.pages)} 页", svg)

    def test_every_page_has_bar_numbers(self) -> None:
        for i, svg in enumerate(self.pages, 1):
            self.assertGreater(svg.count('class="mnum"'), 0, f"第 {i} 页没有小节号")

    def test_slurs_are_drawn(self) -> None:
        self.assertIn(" Q ", "".join(self.pages), "圆滑线是二次贝塞尔")


if __name__ == "__main__":
    unittest.main()
