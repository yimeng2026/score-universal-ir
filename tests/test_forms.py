"""曲类档位契约测试：四维、蓝图、判据默认全关、推断不越权。"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import audit_sem, forms

ROOT = Path(__file__).resolve().parent.parent


class VocabularyTest(unittest.TestCase):
    def test_scale_ranges_tile_the_positive_integers(self) -> None:
        ranges = sorted(forms.SCALE_RANGES.values())
        self.assertEqual(ranges[0][0], 1)
        for (_, a), (b, _) in zip(ranges, ranges[1:]):
            self.assertEqual(b, a + 1, "篇幅档位之间不能有缝或重叠")
        for n in (1, 16, 17, 48, 49, 120, 121, 240, 241, 1000):
            self.assertEqual(forms.scale_of(n),
                             next(k for k, (lo, hi) in forms.SCALE_RANGES.items()
                                  if lo <= n <= hi))

    def test_every_spec_uses_declared_vocabulary(self) -> None:
        for s in forms.ALL:
            with self.subTest(spec=s.key):
                self.assertIn(s.genre, forms.GENRES)
                self.assertIn(s.style, forms.STYLES)
                self.assertIn(s.medium, forms.MEDIA)
                self.assertIn(s.scale, forms.SCALE_RANGES)
                if s.key != "generic":
                    self.assertGreater(s.weight, 0)
                for b in s.blueprint:
                    self.assertGreater(b.weight, 0)
                    self.assertTrue(b.label)

    def test_keys_are_unique_and_lookup_is_strict(self) -> None:
        self.assertEqual(len({s.key for s in forms.ALL}), len(forms.ALL))
        with self.assertRaises(KeyError):
            forms.get("nocturne-typo")


class DefaultOffTest(unittest.TestCase):
    """这一条是整个机制的地基：不写 checks 就不会被夜曲的尺子偷偷量。"""

    def test_every_spec_declares_every_check(self) -> None:
        for s in forms.ALL:
            with self.subTest(spec=s.key):
                self.assertEqual(set(s.checks), set(forms.CHECK_CODES))
                for code, cfg in s.checks.items():
                    self.assertIn(cfg["level"], ("hard", "warn", "off"))

    def test_generic_only_enables_the_two_fact_checks(self) -> None:
        # v3.9.9 制度化：quality.* 创作评审教训判据在所有档位默认 warn（可显式 off），
        # 事实判据的默认 off 行为不变。
        self.assertEqual(
            set(forms.GENERIC.enabled()),
            {"semantic", "density",
             "quality.silence_streak", "quality.dynamics_variety",
             "quality.register_utilization", "quality.register_collision",
             "quality.timbre_stagnation", "quality.parallel_fifths_octaves",
             "quality.phrase_continuation"})

    def test_night_judges_are_not_inherited_by_other_genres(self) -> None:
        night = {"single_climax", "motif_coverage", "tonal_arc"}
        for key in ("invention", "fugue", "variation", "etude-figure",
                    "blues-12", "chorale", "plainchant", "qupai", "suite"):
            s = forms.get(key)
            with self.subTest(spec=key):
                # 允许某一档位碰巧需要其中一条，但绝不能全盘继承夜曲三件套
                self.assertNotEqual(night & set(s.enabled()), night,
                                    f"{key} 把夜曲的结构判据整套继承了")

    def test_etude_and_blues_turn_off_the_right_checks(self) -> None:
        self.assertEqual(forms.ETUDE_FIGURE.level("motif_coverage"), "off")
        self.assertEqual(forms.ETUDE_FIGURE.level("figure_persistence"), "hard")
        self.assertEqual(forms.BLUES_12.level("cross_relation"), "off")
        self.assertEqual(forms.BLUES_12.level("harmonic_grid"), "hard")
        self.assertEqual(forms.INVENTION.level("single_climax"), "off")
        self.assertEqual(forms.INVENTION.level("theme_entries"), "hard")
        self.assertEqual(forms.VARIATION.level("single_climax"), "off")
        self.assertEqual(forms.VARIATION.level("variation_bass"), "hard")


class BlueprintTest(unittest.TestCase):
    def test_sections_sum_exactly_and_never_drop_a_section(self) -> None:
        for s in forms.ALL:
            if not s.blueprint:
                continue
            for total in (len(s.blueprint), 12, 24, 50, 92, 212, 240):
                if total < len(s.blueprint):
                    continue
                with self.subTest(spec=s.key, total=total):
                    sec = s.sections(total)
                    self.assertEqual(len(sec), len(s.blueprint))
                    self.assertEqual(sum(x.bars for x in sec), total)
                    self.assertTrue(all(x.bars >= 1 for x in sec))
                    self.assertEqual(sec[0].start, 0)
                    self.assertEqual(sec[-1].end, total - 1)
                    for a, b in zip(sec, sec[1:]):
                        self.assertEqual(a.end + 1, b.start, "段落必须首尾相接")

    def test_blueprint_reproduces_the_two_delivered_long_works_exactly(self) -> None:
        cases = (("evening-star", "nocturne-long"),
                 ("night-voyage", "nocturne-medium"))
        for name, key in cases:
            with self.subTest(work=name):
                sc = audit_sem.parse(
                    (ROOT / "corpus" / "scores" / "piano" / f"{name}.txt")
                    .read_text(encoding="utf-8"))
                real = [(n, b - a + 1) for n, a, b in sc.form]
                plan = [(x.label, x.bars) for x in forms.get(key).sections(sc.bars)]
                self.assertEqual(real, plan,
                                 "档位配方必须能逐段还原已交付的作品，一个字都不用改")

    def test_suite_has_movements_not_bars(self) -> None:
        s = forms.SUITE
        self.assertEqual(len(s.blueprint), 4)
        self.assertEqual(len(s.movements), 4)
        for m in s.movements:
            self.assertIn(m, {x.key for x in forms.ALL})


class ResolveTest(unittest.TestCase):
    def test_explicit_declaration_wins(self) -> None:
        r = forms.resolve(headers={"form-spec": "etude-figure", "style": "romantic"})
        self.assertEqual(r.spec.key, "etude-figure")
        self.assertTrue(r.explicit)
        self.assertTrue(r.strict)

    def test_misspelled_spec_is_an_error_not_a_fallback(self) -> None:
        with self.assertRaises(KeyError):
            forms.resolve(headers={"form-spec": "inventon"})

    def test_inference_never_marks_strict(self) -> None:
        for name, key in (("evening-star", "nocturne-long"),
                          ("night-voyage", "nocturne-medium"),
                          ("glazed-night", "nocturne-medium"),
                          ("december-rain-v4", "nocturne-medium")):
            with self.subTest(work=name):
                sc = audit_sem.parse(
                    (ROOT / "corpus" / "scores" / "piano" / f"{name}.txt")
                    .read_text(encoding="utf-8"))
                r = forms.resolve(headers=sc.headers, bars=sc.bars,
                                  voices=tuple(sc.voices))
                self.assertEqual(r.spec.key, key)
                self.assertFalse(r.explicit)
                self.assertFalse(r.strict)

    def test_underspecified_score_falls_back_to_generic_loudly(self) -> None:
        r = forms.resolve(headers={}, bars=None, voices=())
        self.assertEqual(r.spec.key, "generic")
        self.assertFalse(r.explicit)
        self.assertTrue(any("generic" in x for x in r.reasons))

    def test_style_hints_push_inference_to_the_right_genre(self) -> None:
        r = forms.resolve(headers={"style": "baroque", "medium": "polyphonic",
                                   "genre": "invention"},
                          bars=24, voices=("rh", "lh"))
        self.assertEqual(r.spec.key, "invention")


class DescribeTest(unittest.TestCase):
    def test_table_lists_every_spec(self) -> None:
        text = forms.describe()
        for s in forms.ALL:
            self.assertIn(s.key, text)
        self.assertIn("判据默认全关", text)


if __name__ == "__main__":
    unittest.main()
