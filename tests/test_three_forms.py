"""三首结构示例的交付测试：同一套引擎，三种篇幅 / 内容 / 风格 / 编制。

与 test_structure.py 的分工：那边测「判据会不会响」，这边测「三首成品是不是
真的走了三条不同的结构路、且每条路都干净」。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from scoreir import audit_sem, engine, forms, structure
from scoreir.render_piano import build_pscore, render_grand_svg
from scoreir.visual_spec import UnifiedScoreStyle

ROOT = Path(__file__).resolve().parent.parent
PIANO = ROOT / "corpus" / "scores" / "piano"
REG = engine.RuleRegistry(ROOT / "rules")

WORKS = {
    "invention-c.txt": ("invention", 24, 7, 4.0),
    "blues-12.txt": ("blues-12", 12, 3, 4.0),
    "etude-ostinato.txt": ("etude-figure", 16, 4, 2.0),
}


class FormTest(unittest.TestCase):
    def test_each_work_declares_its_own_spec_and_matches_its_blueprint(self) -> None:
        for name, (key, bars, nsec, _beats) in WORKS.items():
            with self.subTest(work=name):
                text = (PIANO / name).read_text(encoding="utf-8")
                sc = audit_sem.parse(text)
                self.assertEqual(sc.headers["form-spec"], key)
                self.assertEqual(sc.bars, bars)
                self.assertEqual(len(sc.form), nsec)
                spec = forms.get(key)
                self.assertEqual([(n, b - a + 1) for n, a, b in sc.form],
                                 [(p.label, p.bars) for p in spec.sections(bars)])

    def test_three_works_occupy_three_different_axis_combinations(self) -> None:
        axes = []
        for name in WORKS:
            rep = structure.audit(PIANO / name)
            axes.append(tuple(sorted(rep["axes"].items())))
        self.assertEqual(len(set(axes)), 3, "三首必须落在四个维度的不同组合上")

    def test_generator_is_deterministic(self) -> None:
        from compositions import three_forms
        for name, fn in three_forms.BUILDS.items():
            self.assertEqual(fn(), fn(), f"{name} 生成不稳定")
            self.assertEqual(fn(), (PIANO / name).read_text(encoding="utf-8"),
                             f"{name} 与已交付谱面不一致，需要重跑生成器")


class CodecTest(unittest.TestCase):
    def test_compile_and_roundtrip_are_lossless(self) -> None:
        for name in WORKS:
            with self.subTest(work=name):
                text = (PIANO / name).read_text(encoding="utf-8")
                bundle = engine.compile_score(text, "piano", REG)
                self.assertGreater(len(bundle.nodes), 20)
                rep = engine.roundtrip(text, "piano", REG)
                self.assertTrue(rep["ok"], rep.get("restored"))
                self.assertEqual(rep["fallbackNodes"], 0)
                # 新增的结构头必须留在 IR 里，不能编译时丢掉
                meta = bundle.metadata or {}
                for k in ("form-spec", "form", "key", "time"):
                    self.assertIn(k, meta)

    def test_every_measure_fills_its_time_signature(self) -> None:
        for name, (_key, bars, _nsec, beats) in WORKS.items():
            with self.subTest(work=name):
                text = (PIANO / name).read_text(encoding="utf-8")
                ps = build_pscore(engine.compile_score(text, "piano", REG))
                self.assertEqual(len(ps.measures), bars)
                self.assertAlmostEqual(ps.beats, beats)
                for m in ps.measures:
                    for voice, evs in m.voices.items():
                        total = sum(e.dur for e in evs)
                        self.assertAlmostEqual(
                            total, beats,
                            msg=f"{name} 第 {m.number} 小节 {voice} 时值 {total} ≠ {beats}")


class StructureTest(unittest.TestCase):
    def test_each_work_is_clean_under_its_own_ruler(self) -> None:
        for name in WORKS:
            with self.subTest(work=name):
                rep = structure.audit(PIANO / name)
                self.assertTrue(rep["ok"], rep["defects"])
                self.assertEqual(rep["hard"], 0)
                self.assertEqual(rep["warn"], 0)
                self.assertTrue(rep["explicit"])
                self.assertTrue(rep["strict"])

    def test_the_three_rulers_are_not_the_same_set(self) -> None:
        sets = {name: set(structure.audit(PIANO / name)["enabled"])
                for name in WORKS}
        self.assertEqual(len({frozenset(v) for v in sets.values()}), 3)
        self.assertIn("theme_entries", sets["invention-c.txt"])
        self.assertIn("harmonic_grid", sets["blues-12.txt"])
        self.assertIn("figure_persistence", sets["etude-ostinato.txt"])

    def test_the_night_ruler_does_not_leak_into_other_genres(self) -> None:
        for name, (key, _b, _n, _t) in WORKS.items():
            with self.subTest(work=name):
                spec = forms.get(key)
                self.assertEqual(spec.level("single_climax"), "off")
                self.assertEqual(spec.level("motif_coverage"), "off")

    def test_forcing_the_night_ruler_on_them_produces_defects(self) -> None:
        """把夜曲尺子硬套回去必须报错 —— 否则「不同结构」只是文档里的话。"""
        for name in WORKS:
            with self.subTest(work=name):
                rep = structure.audit(PIANO / name, spec="nocturne-medium")
                self.assertGreater(rep["hard"], 0)


class SemanticTest(unittest.TestCase):
    def test_no_serious_semantic_defects(self) -> None:
        for name in WORKS:
            with self.subTest(work=name):
                rep = audit_sem.audit_file(PIANO / name)
                self.assertEqual(rep["serious"], 0, rep["defects"])

    def test_blues_blue_notes_are_real_and_exempt(self) -> None:
        """♭3 与 ♮3 同时响是真的写出来、并被这一档显式豁免的。"""
        rep = audit_sem.audit_file(PIANO / "blues-12.txt")
        self.assertGreaterEqual(rep["byCode"]["cross_relation"], 1)
        st = structure.audit(PIANO / "blues-12.txt")
        self.assertEqual(st["exemptSemanticCodes"], ["cross_relation"])
        self.assertEqual(st["hard"], 0)
        self.assertEqual(st["warn"], 0)

    def test_etude_does_not_get_scored_on_motif_coverage(self) -> None:
        """练习曲关掉动机覆盖率：上行音阶不该靠它刷满分。"""
        self.assertEqual(forms.ETUDE_FIGURE.level("motif_coverage"), "off")
        rep = structure.audit(PIANO / "etude-ostinato.txt")
        self.assertNotIn("motif_coverage", rep["enabled"])
        # 但音型贯穿必须真的量出来
        self.assertIn("figure_persistence", rep["enabled"])


class RenderTest(unittest.TestCase):
    def test_all_three_render_to_grand_staff_svg(self) -> None:
        for name, (_key, bars, _n, _b) in WORKS.items():
            with self.subTest(work=name):
                text = (PIANO / name).read_text(encoding="utf-8")
                svg = render_grand_svg(
                    engine.compile_score(text, "piano", REG), UnifiedScoreStyle())
                self.assertEqual(svg.count("<svg"), 1)
                self.assertIn("<ellipse", svg)
                self.assertIn("\U0001D11E", svg)     # 高音谱号
                self.assertIn("\U0001D122", svg)     # 低音谱号
                self.assertGreater(len(svg), 10000)
                self.assertEqual(len(build_pscore(
                    engine.compile_score(text, "piano", REG)).measures), bars)

    def test_integer_whole_note_duration_is_four_beats(self) -> None:
        """`d=1` 曾经在渲染层被当成 1 拍，柱式和弦每小节只画一拍。"""
        from scoreir.render_piano import _dur_beats
        self.assertAlmostEqual(_dur_beats("1/4"), 1.0)
        self.assertAlmostEqual(_dur_beats("1/2"), 2.0)
        self.assertAlmostEqual(_dur_beats("1"), 4.0)
        self.assertAlmostEqual(_dur_beats("2"), 8.0)
        self.assertAlmostEqual(_dur_beats("w"), 4.0)


class ManifestTest(unittest.TestCase):
    def test_all_three_are_licensed(self) -> None:
        data = json.loads((ROOT / "corpus" / "sources.json").read_text(encoding="utf-8"))
        have = {x["file"] for x in data["items"]}
        for name in WORKS:
            self.assertIn(f"piano/{name}", have)


if __name__ == "__main__":
    unittest.main()
