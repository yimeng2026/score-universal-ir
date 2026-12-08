"""排版内核的回归测试：弹性间距、系统分组、符杠斜率、A4 分页预算。

这些是"观感"的量化底座，肉眼看不出来的退化（比如某天有人把 log2 改回线性，
或把每行 4 小节写死）必须靠断言挡住。
"""

from __future__ import annotations

import unittest

from scoreir import paginate, spacing


class ElasticWeightTest(unittest.TestCase):
    def test_shortest_value_is_unit_width(self) -> None:
        self.assertAlmostEqual(spacing.elastic_weight(0.25, 0.25), 1.0)

    def test_sixteen_times_longer_is_not_sixteen_times_wider(self) -> None:
        # 十六分音符 ×16 = 全音符。线性缩放会给 16，刻谱惯例约 3.6
        w = spacing.elastic_weight(4.0, 0.25)
        self.assertGreater(w, 3.0)
        self.assertLess(w, 4.0)

    def test_weight_grows_monotonically(self) -> None:
        durs = [0.25, 0.5, 1.0, 2.0, 4.0]
        ws = [spacing.elastic_weight(d, 0.25) for d in durs]
        self.assertEqual(ws, sorted(ws))
        self.assertEqual(len(set(ws)), len(ws))

    def test_absurd_duration_is_capped(self) -> None:
        # 异常时值（比如 1024 拍）不能把版面拉爆
        self.assertLess(spacing.elastic_weight(1024.0, 0.25), 5.0)


class TimeColumnsTest(unittest.TestCase):
    def test_two_voices_share_columns(self) -> None:
        cols = spacing.time_columns([(0.0, 2.0), (2.0, 2.0),
                                    (0.0, 1.0), (1.0, 1.0)])
        self.assertEqual([round(t, 6) for t, _ in cols], [0.0, 1.0, 2.0])

    def test_column_width_follows_next_onset(self) -> None:
        cols = dict(spacing.time_columns([(0.0, 0.5), (0.5, 1.5)]))
        self.assertAlmostEqual(cols[0.0], 0.5)
        self.assertAlmostEqual(cols[0.5], 1.5)

    def test_simultaneous_notes_do_not_duplicate(self) -> None:
        cols = spacing.time_columns([(0.0, 1.0), (0.0, 1.0)])
        self.assertEqual(len(cols), 1)

    def test_empty_input(self) -> None:
        self.assertEqual(spacing.time_columns([]), [])
        self.assertEqual(spacing.elastic_positions([], 500.0), {})


class WaterfillTest(unittest.TestCase):
    def test_minimum_gap_is_respected_when_it_can_be(self) -> None:
        # 一个十六分音符 + 一个全音符，空间够：短的那列仍要抬到下限
        pos = spacing.elastic_positions([(0.0, 0.25), (0.25, 4.0)], 100.0,
                                        min_gap=30.0)
        self.assertAlmostEqual(pos[0.25] - pos[0.0], 30.0, places=6)

    def test_impossible_floor_degrades_to_even_shares(self) -> None:
        # 16 个十六分音符挤 100px：16×18 放不下。此时不能把音符摊到小节线外，
        # 只能整体等比压缩，各列宽度相等
        spans = [(i * 0.25, 0.25) for i in range(16)]
        pos = spacing.elastic_positions(spans, 100.0, min_gap=18.0)
        xs = [pos[round(i * 0.25, 6)] for i in range(16)]
        gaps = [b - a for a, b in zip(xs, xs[1:])]
        self.assertAlmostEqual(min(gaps), max(gaps), places=6)
        self.assertLessEqual(max(xs), 100.0)

    def test_wide_space_stays_proportional(self) -> None:
        # 空间充裕时不应触发注水，位置仍然是严格单调的
        pos = spacing.elastic_positions([(0.0, 1.0), (1.0, 1.0)], 600.0)
        self.assertLess(pos[0.0], pos[1.0])
        self.assertGreater(pos[1.0] - pos[0.0], 200.0)

    def test_available_width_is_used(self) -> None:
        spans = [(i * 0.5, 0.5) for i in range(8)]
        pos = spacing.elastic_positions(spans, 800.0)
        self.assertLessEqual(max(pos.values()), 800.0)


class SystemPlanTest(unittest.TestCase):
    def test_measure_count_per_system_is_not_hardcoded(self) -> None:
        # 疏密交替的 12 小节：分组必须跟着权重走，不能吐出千篇一律的 4 小节
        weights = [0.7, 1.1, 3.2, 0.8, 0.6, 1.0, 2.8, 0.9, 1.2, 0.7, 2.4, 1.0]
        systems = spacing.plan_systems(weights, budget=4.4, min_measures=2,
                                       max_measures=5)
        sizes = {len(s) for s in systems}
        self.assertGreater(len(sizes), 1, f"每行小节数完全相同: {systems}")

    def test_dense_measures_get_their_own_system(self) -> None:
        # 一个权重极高的小节不该和别的挤在一起
        systems = spacing.plan_systems([1, 1, 9, 1, 1], budget=4.4)
        host = next(s for s in systems if 2 in s)
        self.assertLessEqual(len(host), 2)

    def test_never_more_than_max(self) -> None:
        systems = spacing.plan_systems([0.5] * 40, budget=99.0, max_measures=5)
        self.assertLessEqual(max(len(s) for s in systems), 5)

    def test_no_lonely_last_system(self) -> None:
        # 收尾只剩 1 小节最难看，应该从上一行借
        systems = spacing.plan_systems([1.0] * 7, budget=4.0, min_measures=2)
        self.assertGreaterEqual(len(systems[-1]), 2)

    def test_all_measures_are_covered_exactly_once(self) -> None:
        weights = [0.8, 1.2, 3.0, 1.0, 0.6, 2.2, 1.1, 1.4, 0.9]
        systems = spacing.plan_systems(weights, budget=4.0)
        flat = [i for s in systems for i in s]
        self.assertEqual(flat, list(range(len(weights))))


class BeamSlopeTest(unittest.TestCase):
    def test_slope_is_capped(self) -> None:
        slope = spacing.beam_slope(0, 0, 100, 500, max_dy=18)
        self.assertAlmostEqual(slope * 100, 18)

    def test_slope_keeps_gentle_rise(self) -> None:
        slope = spacing.beam_slope(0, 100, 200, 94, max_dy=18)
        self.assertAlmostEqual(slope * 200, -6)

    def test_same_pitch_still_tilts_a_little(self) -> None:
        # 完全水平会让同音反复显得呆板
        slope = spacing.beam_slope(0, 100, 120, 100, max_dy=18)
        self.assertNotEqual(slope, 0.0)
        self.assertAlmostEqual(abs(slope * 120), 2.0)

    def test_degenerate_horizontal_distance(self) -> None:
        self.assertEqual(spacing.beam_slope(50, 10, 50, 90, max_dy=18), 0.0)


class PageSpecTest(unittest.TestCase):
    def test_a4_is_300_dpi(self) -> None:
        a4 = paginate.get_page("A4")
        self.assertEqual(a4.dpi, 300)
        self.assertEqual((a4.width, a4.height), (2480, 3508))

    def test_letter_exists(self) -> None:
        page = paginate.get_page("letter")
        self.assertEqual(page.name, "Letter")
        self.assertEqual((page.width, page.height), (2550, 3300))
        self.assertNotEqual(page, paginate.get_page("A4"))

    def test_systems_per_page_shrinks_with_taller_systems(self) -> None:
        a4 = paginate.get_page("A4")
        self.assertGreater(a4.systems_per_page(300), a4.systems_per_page(600))

    def test_plan_pages_covers_all_systems(self) -> None:
        chunks = paginate.plan_pages(9, 3)
        self.assertEqual(chunks, [(0, 3), (3, 6), (6, 9)])

    def test_plan_pages_handles_empty(self) -> None:
        self.assertEqual(paginate.plan_pages(0, 3), [])

    def test_last_page_is_not_left_nearly_empty(self) -> None:
        # 21 行、每页 9 行：贪心会切出 9+9+3，最后一页大半张空白
        chunks = paginate.plan_pages(21, 9)
        self.assertEqual(len(chunks), 3)
        self.assertEqual([b - a for a, b in chunks], [7, 7, 7])

    def test_balanced_chunks_still_cover_everything(self) -> None:
        for n in range(1, 40):
            chunks = paginate.plan_pages(n, 9)
            self.assertEqual(chunks[0][0], 0)
            self.assertEqual(chunks[-1][1], n)
            for (_a, b), (c, _d) in zip(chunks, chunks[1:]):
                self.assertEqual(b, c)          # 无缝隙、无重叠
            self.assertTrue(all(b - a <= 9 for a, b in chunks))

    def test_unbalanced_mode_is_available(self) -> None:
        self.assertEqual(paginate.plan_pages(21, 9, balance=False),
                         [(0, 9), (9, 18), (18, 21)])

    def test_summary_reports_overflow(self) -> None:
        a4 = paginate.get_page("A4")
        s = paginate.summary(a4, n_systems=20, system_height=600)
        self.assertGreater(s["pages"], 1)


if __name__ == "__main__":
    unittest.main()
