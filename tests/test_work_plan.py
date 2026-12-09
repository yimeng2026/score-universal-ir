"""作品计划的测试：计划必须能直接喂给判据。

这里不断言「好不好听」，只断言**计划与判据用的是同一份事实**：
编制够不够四管、分谱够不够 40、终曲够不够 400 小节、SATB 是否齐全、
五声是否恰好 5 个音、块的小节数加起来是否等于乐章小节数。

「按最豪华规格」这句话只有变成这些数字之后才可验收。
"""

from __future__ import annotations

import unittest

from scoreir import forms
from scoreir import gen_orch as G
from scoreir import instruments as I
from scoreir import structure_orch as S
from scoreir import work_plan as W


class TestForces(unittest.TestCase):
    def setUp(self):
        self.parts = W.part_plans()
        self.counts = {}
        for p in self.parts:
            self.counts[p.instrument] = self.counts.get(p.instrument, 0) + 1

    def test_at_least_40_parts(self):
        self.assertGreaterEqual(len(self.parts), 40)

    def test_quadruple_winds(self):
        """四管：木管与铜管各 4 支，变体乐器计入。"""
        for key, want in S._QUAD_MIN.items():
            got = self.counts.get(key, 0)
            got += sum(self.counts.get(v, 0) for v, tgt in S._VARIANT_OF.items()
                       if tgt == key)
            self.assertGreaterEqual(got, want, f"{key} 不足 {want} 支")

    def test_required_sections_present(self):
        for key in S._REQUIRED:
            self.assertGreaterEqual(self.counts.get(key, 0), 1, f"缺 {key}")

    def test_satb_present(self):
        voices = [p.instrument for p in self.parts if p.family == "voice"]
        self.assertEqual(sorted(voices), ["alto", "bass-voice", "soprano", "tenor"])

    def test_color_instruments_present(self):
        """色彩乐器：竖琴、钢片琴、钟琴、木琴、颤音琴、马林巴、管钟、锣。"""
        for key in ("harp", "celesta", "glockenspiel", "xylophone",
                    "vibraphone", "marimba", "tubular-bells", "tam-tam"):
            self.assertIn(key, self.counts, f"缺色彩乐器 {key}")

    def test_order_follows_instrument_table(self):
        """总谱次序按乐器表，不按 part id 字母序。"""
        orders = [I.BY_KEY[p.instrument].order for p in self.parts]
        self.assertEqual(orders, sorted(orders))

    def test_part_ids_unique(self):
        ids = [p.id for p in self.parts]
        self.assertEqual(len(ids), len(set(ids)))


class TestScale(unittest.TestCase):
    def test_pentatonic_has_five_tones(self):
        s = W.scale_of("D", "gong")
        self.assertEqual(len(s), 5)

    def test_heptatonic_has_seven_tones(self):
        s = W.scale_of("D", "gong", hepta=True)
        self.assertEqual(len(s), 7)

    def test_pentatonic_matches_gong_shang_jue_zhi_yu(self):
        """宫调式五声 = 0 2 4 7 9（相对主音的半音数）→ C D E G A。"""
        s = W.scale_of("C", "gong")
        self.assertEqual(set(s), {"C", "D", "E", "G", "A"})

    def test_yu_mode_differs_from_gong(self):
        """羽调式与宫调式不是同一个集合 —— 否则「调式」这个词就没意义。"""
        self.assertNotEqual(W.scale_of("C", "yu"), W.scale_of("C", "gong"))

    def test_every_mode_gives_five_tones(self):
        for mode in ("gong", "shang", "jue", "zhi", "yu"):
            self.assertEqual(len(W.scale_of("D", mode)), 5, mode)

    def test_mode_offset_is_subtracted_not_added(self):
        """主音是调式主音，宫音在它**下方**：A 商 → 宫=G → G A B D E。

        加法版本会把「A 商」算成以 B 为宫（B C# D# F# G#），
        听不出来但整套和弦不是本调 —— 只能靠测试钉住。
        """
        self.assertEqual(W.scale_of("A", "shang"), ["G", "A", "B", "D", "E"])
        self.assertEqual(W.scale_of("G", "yu"), ["Bb", "C", "D", "F", "G"])
        self.assertEqual(W.scale_of("D", "zhi"), ["G", "A", "B", "D", "E"])

    def test_degree_order_starts_at_gong(self):
        """返回要按音级顺序，因为 `_PROGRESSIONS` 的级数是 0=宫 1=商…"""
        for tonic, mode in (("D", "gong"), ("G", "yu"), ("A", "shang")):
            s = W.scale_of(tonic, mode)
            self.assertEqual(s[0], W.chord_for(tonic, mode, "theme", 0).split("-")[0],
                             f"{tonic} {mode} 的 0 级不是宫音")


class TestMovements(unittest.TestCase):
    def test_four_movements(self):
        self.assertEqual(len(W.MOVEMENTS), 4)

    def test_finale_has_chorus(self):
        self.assertTrue(W.MOVEMENTS[-1].has_chorus)
        self.assertEqual(W.MOVEMENTS[-1].form, "symphony-finale-choral")

    def test_finale_meets_scale_floor(self):
        """终曲判据要 ≥400 小节。"""
        spec = forms.get("symphony-finale-choral")
        floor = spec.param("scale_in_range", "min_bars", 0)
        self.assertGreaterEqual(W.MOVEMENTS[-1].bars, floor)

    def test_every_movement_form_exists(self):
        for m in W.MOVEMENTS:
            self.assertIsNotNone(forms.get(m.form))

    def test_total_length_exceeds_ordinary_symphony(self):
        """篇幅显著超过一般交响曲：一般四乐章约 40–60 分钟 / 1200–1800 小节。"""
        total = sum(m.bars for m in W.MOVEMENTS)
        self.assertGreaterEqual(total, 1600)

    def test_movements_use_different_modes(self):
        """四乐章用不同调式 —— 调性弧判据要看得出变化。"""
        modes = {m.mode for m in W.MOVEMENTS}
        self.assertGreaterEqual(len(modes), 3)


class TestPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = W.build_plan()

    def test_block_bars_sum_to_blueprint_allocation(self):
        """每乐章的小节数必须等于**顶层蓝图**摊出来的数，不是 MOVEMENTS 里写的数。

        `structure_orch._blueprint` 是硬判据：它拿谱面 `# form:` 的段落小节数与
        档位蓝图按比例算出的数逐段比对。计划若按 MOVEMENTS 里写死的 420/300/320/560
        走，与蓝图 200:150:120:400 必然对不上。
        """
        by_mv: dict[int, int] = {}
        for b in self.plan.blocks:
            by_mv[b.movement] = by_mv.get(b.movement, 0) + b.bars
        want = W._movement_bars(W.TOTAL_BARS)
        for m in W.MOVEMENTS:
            self.assertEqual(by_mv.get(m.index, 0), want[m.index - 1],
                             f"第 {m.index} 乐章小节数与蓝图分配对不上")

    def test_total_bars_match_spec_minimum(self):
        """总小节数必须压在 `symphony` 档位的 scale_in_range 下限之上。"""
        from scoreir import forms
        spec = forms.get("symphony")
        lo = spec.checks["scale_in_range"]["min_bars"]
        self.assertGreaterEqual(self.plan.bars, lo)

    def test_finale_is_longest(self):
        """`movement_balance` 判据：终曲必须是最长的乐章。"""
        by_mv: dict[int, int] = {}
        for b in self.plan.blocks:
            by_mv[b.movement] = by_mv.get(b.movement, 0) + b.bars
        self.assertEqual(max(by_mv, key=lambda k: by_mv[k]), 4)

    def test_form_sections_match_blueprint_labels(self):
        """`# form:` 的段名必须与蓝图 label 逐字一致，判据按名字逐段比对。"""
        from scoreir import forms
        labels = [b.label for b in forms.get("symphony").blueprint]
        self.assertEqual([n for n, _ in self.plan.form_sections], labels)
        self.assertEqual(sum(c for _, c in self.plan.form_sections),
                         self.plan.bars)

    def test_blocks_are_contiguous(self):
        """块与块之间不能有空隙 —— 空隙就是丢段。"""
        cur = 0
        for b in self.plan.blocks:
            self.assertEqual(b.start_bar, cur, f"第 {b.index} 块起点跳了")
            cur = b.end_bar

    def test_every_block_has_chords(self):
        for b in self.plan.blocks:
            self.assertEqual(len(b.chords), b.bars,
                             f"第 {b.index} 块和弦数不等于小节数")

    def test_chorus_only_in_finale(self):
        """合唱只在终曲的合唱段落唱，器乐段（引子/赋格/独奏）不唱。

        早先的假设是「终曲每块都有人声」，但那是错的：赋格、引子、独奏是纯器乐，
        合唱在这些段落静默、在 Chorale/Chorale'/Coda 进入，才是合唱终曲的正常写法
        （贝九、马勒八都是合唱中途进入并贯穿到尾声）。
        """
        voice_ids = {p.id for p in self.plan.parts if p.family == "voice"}
        choral = {"Chorale", "Chorale'", "Coda"}
        for b in self.plan.blocks:
            has = bool(voice_ids & set(b.active))
            if b.movement != 4:
                self.assertFalse(has, f"第 {b.index} 块（乐章 {b.movement}）不该有合唱")
            elif b.section in choral:
                self.assertTrue(has, f"第 {b.index} 块（终曲 {b.section}）该有合唱")
            else:
                self.assertFalse(has, f"第 {b.index} 块（终曲 {b.section}）器乐段不该有合唱")
        # 至少要有一段合唱（否则「合唱终曲」名不副实）
        self.assertTrue(any(b.movement == 4 and b.section in choral
                            for b in self.plan.blocks))

    def test_every_block_has_active_parts(self):
        for b in self.plan.blocks:
            self.assertTrue(b.active, f"第 {b.index} 块没有任何 part")

    def test_densities_cover_every_block(self):
        d = W.densities(self.plan)
        self.assertEqual(set(d), {b.index for b in self.plan.blocks})

    def test_summary_matches_plan(self):
        s = W.summary(self.plan)
        self.assertEqual(s["parts"], len(self.plan.parts))
        self.assertEqual(s["bars"], self.plan.bars)
        self.assertEqual(sum(s["barsByMovement"].values()), self.plan.bars)


class TestPlanBuildsScore(unittest.TestCase):
    """计划必须真的能生成出谱面，且时值守恒 —— 计划不能只是纸面数字。"""

    def test_small_plan_builds_and_conserves(self):
        plan = G.Plan(title="t", composer="c")
        plan.parts = W.part_plans()[:6]
        plan.blocks = [G.Block(index=1, movement=1, section="A", start_bar=0,
                              end_bar=4, key="D gong", time="4/4",
                              chords=["D-maj"] * 4, texture="normal",
                              active=[p.id for p in plan.parts])]
        text, ledger = G.build(plan, G.pedal_drafter)
        self.assertTrue(text.strip())
        self.assertEqual(len(ledger["ledger"]), 6)

    def test_chords_are_in_scale(self):
        """和弦根音必须落在该乐章调式的五声内 —— 这是「中国语汇」的可判定部分。"""
        plan = W.build_plan()
        for b in plan.blocks:
            mv = next(m for m in W.MOVEMENTS if m.index == b.movement)
            allowed = set(W.scale_of(mv.tonic, mv.mode))
            for ch in b.chords:
                root = ch.split("-")[0]
                self.assertIn(root, allowed,
                              f"第 {b.index} 块和弦 {ch} 不在 {mv.tonic} {mv.mode} 五声内")


if __name__ == "__main__":
    unittest.main()
