"""参数搜索的回归测试。

搜索器最怕两件事：把「没变好」当成变好（在等分平台上来回横跳），以及退出时把
模块常数留在试验值上（下一次渲染莫名其妙换一套版面）。两条都钉死在这里。
"""

from __future__ import annotations

import unittest

from scoreir import loop, render_piano

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="2000" '
    'viewBox="0 0 1000 2000">'
    '<style>.mnum { font-size: 13px; }</style>'
    '<ellipse cx="100" cy="300" rx="6.8" ry="4.6" fill="#111827"/>'
    '<ellipse cx="500" cy="300" rx="6.8" ry="4.6" fill="#111827"/>'
    '<path d="M 100 280 Q 300 200 500 280" fill="none" stroke="#111827"/>'
    '<text x="300" y="250" class="mnum" text-anchor="middle">2</text>'
    '</svg>'
)


def fake_renderer(pages: int = 1, ignore_params: bool = True):
    """假渲染器：可以假装「无论常数怎么改，版面都一样」。"""
    def _render(bundle, style, page):
        return [SVG] * pages
    return _render


class KeyOrderTest(unittest.TestCase):
    def test_defects_dominate_sagitta(self) -> None:
        flat_perfect = loop.Trial({}, serious=0, warn=0, sagitta=5.0, pages=3)
        tall_broken = loop.Trial({}, serious=1, warn=0, sagitta=99.0, pages=3)
        self.assertLess(flat_perfect.key, tall_broken.key)

    def test_warnings_beat_sagitta(self) -> None:
        clean = loop.Trial({}, serious=0, warn=0, sagitta=10.0, pages=3)
        noisy = loop.Trial({}, serious=0, warn=1, sagitta=99.0, pages=3)
        self.assertLess(clean.key, noisy.key)

    def test_sagitta_breaks_ties(self) -> None:
        flat = loop.Trial({}, serious=0, warn=0, sagitta=30.0, pages=3)
        round_ = loop.Trial({}, serious=0, warn=0, sagitta=34.0, pages=3)
        self.assertLess(round_.key, flat.key)

    def test_unusable_trial_never_wins(self) -> None:
        broken = loop.Trial({}, serious=0, warn=0, sagitta=0.0, pages=0,
                            ok=False, error="boom")
        worst_real = loop.Trial({}, serious=5, warn=9, sagitta=0.0, pages=3)
        self.assertLess(worst_real.key, broken.key)


class EvaluateGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        self.start = loop._snapshot()
        self._orig = loop.render_grand_pages

    def tearDown(self) -> None:
        loop.render_grand_pages = self._orig
        loop._apply(self.start)

    def test_page_count_change_is_rejected(self) -> None:
        loop.render_grand_pages = fake_renderer(pages=1)
        trial = loop.evaluate(self.start, None, None, baseline_pages=3)
        self.assertFalse(trial.ok)
        self.assertIn("页数", trial.error)

    def test_render_exception_is_rejected(self) -> None:
        def boom(bundle, style, page):
            raise RuntimeError("版面炸了")
        loop.render_grand_pages = boom
        trial = loop.evaluate(self.start, None, None, baseline_pages=1)
        self.assertFalse(trial.ok)
        self.assertIn("RuntimeError", trial.error)

    def test_good_trial_reports_real_numbers(self) -> None:
        loop.render_grand_pages = fake_renderer(pages=1)
        trial = loop.evaluate(self.start, None, None, baseline_pages=1)
        self.assertTrue(trial.ok)
        self.assertEqual(trial.pages, 1)
        self.assertEqual(trial.serious, 0)
        # 弧线端点 280、控制点 200 → 拱高 (280+200)/2-280 = 40
        self.assertAlmostEqual(trial.sagitta, 40.0, places=1)


class DescendTest(unittest.TestCase):
    def setUp(self) -> None:
        self.start = loop._snapshot()
        self._orig = loop.render_grand_pages

    def tearDown(self) -> None:
        loop.render_grand_pages = self._orig
        loop._apply(self.start)

    def test_no_improvement_means_no_change(self) -> None:
        # 渲染器不理会常数 → 所有试验同分 → 一个都不能采纳
        loop.render_grand_pages = fake_renderer()
        res = loop.descend(None, None, rounds=1, verbose=False)
        self.assertFalse(res["improved"])
        self.assertEqual(res["best"].values, self.start)

    def test_constants_are_restored_afterwards(self) -> None:
        loop.render_grand_pages = fake_renderer()
        loop.descend(None, None, rounds=1, verbose=False)
        after = {p.name: float(getattr(render_piano, p.name)) for p in loop.PARAMS}
        self.assertEqual(after, self.start)

    def test_search_is_deterministic(self) -> None:
        loop.render_grand_pages = fake_renderer()
        a = loop.descend(None, None, rounds=2, verbose=False)["best"].values
        b = loop.descend(None, None, rounds=2, verbose=False)["best"].values
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
