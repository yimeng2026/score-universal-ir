"""管弦乐生成管线的测试。

本模块的核心承诺只有一句：**跨 part 的时值对齐由代码保证，不由模型保证。**
所以这里的测试全部围绕这一句：模型写什么都行，`conform` 之后每小节时值
必须守恒；而审计必须真的能报出「不对齐」的情形。

每条判据都要有能触发它的样本 —— 没有样本的保证等于没有保证。
"""

from __future__ import annotations

import unittest
from fractions import Fraction

from scoreir import audit_orch
from scoreir import gen_orch as G
from scoreir import instruments as I


def whole(time_sig: str) -> Fraction:
    """一小节应有的时值总和，**音符时值口径**（全音符 = 1，4/4 一小节 = 1）。

    谱面文本里的 `d=` 写的是音符时值，不是拍 —— 两套口径差 4 倍，混用会让
    解析器把每小节切碎（见 `scoreir/durations.py` 的说明）。测试要与谱面
    同口径，才能真正守住"每小节守恒"这条承诺。
    """
    return G.beats_of(time_sig) * Fraction(1, 4)


class TestGrid(unittest.TestCase):
    def test_grid_sums_to_time_signature(self):
        for ts in ("4/4", "3/4", "2/4", "6/8", "5/4", "7/8", "12/8", "3/2"):
            for dens in ("sparse", "normal", "dense", "rapid"):
                g = G.grid_for(ts, dens)
                self.assertEqual(sum(g), G.beats_of(ts),
                                 f"{ts} / {dens} 网格不守恒")

    def test_bad_time_signature_falls_back(self):
        """写错拍号不能崩，退回 4/4。"""
        self.assertEqual(G.beats_of("乱写"), Fraction(4))
        self.assertEqual(G.beats_of("4/0"), Fraction(4))

    def test_denser_grid_has_more_slots(self):
        a = G.grid_for("4/4", "sparse")
        b = G.grid_for("4/4", "normal")
        c = G.grid_for("4/4", "dense")
        self.assertLess(len(a), len(b))
        self.assertLess(len(b), len(c))


class TestConform(unittest.TestCase):
    """模型写什么都要被拉回网格 —— 这是对齐的唯一保证。"""

    def _bar_sums(self, text: str) -> list[Fraction]:
        out = []
        for bar in text.split("|"):
            evs = [l for l in bar.splitlines() if l.strip()]
            s = Fraction(0)
            for l in evs:
                for t in l.split():
                    if t.startswith("d="):
                        s += Fraction(t[2:])
            out.append(s)
        return [x for x in out if x != 0 or evs]

    def test_garbage_durations_are_replaced(self):
        bad = "C5 d=1\nD5 d=1/2\n|\nE5 d=1/3\n|"
        grid = G.grid_for("4/4", "normal")
        out = G.conform(bad, grid, 2)
        for s in self._bar_sums(out):
            self.assertEqual(s, whole("4/4"))

    def test_too_many_events_are_dropped(self):
        """模型多写的事件被丢掉，账里记一笔。"""
        many = " ".join(f"C5 d=1/16" for _ in range(20)) + "\n|"
        grid = G.grid_for("4/4", "normal")
        out = G.conform(many, grid, 1)
        self.assertEqual(self._bar_sums(out), [whole("4/4")])
        lines = [l for l in out.splitlines() if l.strip() and l != "|"]
        # 20 个音挤在同一行 → 被当成一个和弦塞进第 1 格，其余格补休止。
        # 休止会被合并成**一个**整小节休止（单声部 part 的常规写法），
        # 所以事件数不再是网格格数，而是「1 个音 + 1 个合并休止」。
        self.assertEqual(len(lines), 2)
        self.assertEqual(sum(1 for l in lines if not l.startswith("R")), 1)
        self.assertTrue(any(l.startswith("R") for l in lines))

    def test_too_few_events_are_padded_with_rests(self):
        few = "C5 d=1\n|"
        grid = G.grid_for("4/4", "normal")
        out = G.conform(few, grid, 1)
        self.assertEqual(self._bar_sums(out), [whole("4/4")])
        self.assertIn("R", out)

    def test_empty_input_yields_full_rests(self):
        grid = G.grid_for("3/4", "normal")
        out = G.conform("", grid, 3)
        sums = self._bar_sums(out)
        self.assertEqual(len(sums), 3)
        for s in sums:
            self.assertEqual(s, whole("3/4"))

    def test_missing_bars_are_filled(self):
        """模型只写了 1 小节而任务要 4 小节 —— 必须补齐，不能少段。"""
        grid = G.grid_for("4/4", "normal")
        out = G.conform("C5 d=1\n|", grid, 4)
        self.assertEqual(len(self._bar_sums(out)), 4)

    def test_chord_is_preserved(self):
        grid = G.grid_for("4/4", "sparse")
        out = G.conform("C4+E4+G4 d=1\n|", grid, 1)
        self.assertIn("C4+E4+G4", out)

    def test_pitches_never_invented(self):
        """conform 只重排时值，不许凭空造音。"""
        grid = G.grid_for("4/4", "normal")
        out = G.conform("C5 d=1\n|", grid, 1)
        pitches = {t for l in out.splitlines() for t in l.split()
                   if "=" not in t and t not in ("R", "|")}
        self.assertEqual(pitches, {"C5"})


class TestDrafters(unittest.TestCase):
    def _block(self, bars=2, time="4/4", chords=None):
        return G.Block(index=1, movement=1, section="A", start_bar=0, end_bar=bars,
                       key="C major", time=time, chords=chords or ["C"] * bars,
                       texture="normal", active=["fl"])

    def _part(self, inst="flute"):
        return G.PartPlan(id="fl", instrument=inst, family="woodwind")

    def test_rest_drafter_conforms(self):
        b, p = self._block(), self._part()
        grid = G.grid_for(b.time, "normal")
        raw = G.rest_drafter(b, p, grid)
        out = G.conform(raw, grid, b.bars)
        self.assertNotIn("C", out.replace("d=", ""))

    def test_pedal_drafter_stays_in_range(self):
        """起草器给的音必须落在乐器音域内 —— 否则修复循环永远不收敛。"""
        for inst_key in ("flute", "horn", "contrabass", "piccolo", "tuba"):
            b = self._block(chords=["C", "G"])
            p = self._part(inst_key)
            inst = I.BY_KEY[inst_key]
            grid = G.grid_for(b.time, "normal")
            raw = G.pedal_drafter(b, p, grid)
            for tok in raw.split():
                if "=" in tok or tok == "R":
                    continue
                m = I.name_to_midi(tok)
                if m is not None:
                    self.assertTrue(inst.low <= m <= inst.high,
                                    f"{inst_key} 起草越音域：{tok}")


class TestBuild(unittest.TestCase):
    def _plan(self):
        plan = G.Plan(title="t", composer="c")
        plan.parts = [G.PartPlan(id="fl", instrument="flute", family="woodwind"),
                      G.PartPlan(id="vc", instrument="cello", family="strings")]
        plan.blocks = [G.Block(index=1, movement=1, section="A", start_bar=0,
                              end_bar=4, key="C major", time="4/4",
                              chords=["C", "G", "Am", "F"], texture="normal",
                              active=["fl", "vc"])]
        return plan

    def test_every_part_every_bar_is_conserved(self):
        plan = self._plan()
        text, ledger = G.build(plan, G.pedal_drafter)
        doc = audit_orch.parse(text)
        self.assertEqual(len(doc.parts), 2)
        for p in doc.parts:
            for bar in range(4):
                evs = [e for e in p.events if e.measure == bar]
                self.assertEqual(sum((e.dur for e in evs), Fraction(0)),
                                 whole("4/4"), f"{p.id} 第 {bar + 1} 小节不守恒")

    def test_meter_change_does_not_fragment_measures(self):
        """变拍号混排时，解析出的小节数必须等于块里的小节数。

        曾经因为「网格按拍、谱面按音符时值」两套口径在 conform 里直接对接
        （差 4 倍），2000 小节被解析成 7103 个假小节：版面每行只剩一两小节、
        分谱渲染报错，而所有守恒判据都"通过"—— 因为错得均匀。
        """
        plan = self._plan()
        plan.blocks.append(G.Block(
            index=2, movement=1, section="A", start_bar=4, end_bar=7,
            key="C major", time="3/4", chords=["C"] * 3,
            texture="normal", active=["fl", "vc"]))
        text, _ = G.build(plan, G.pedal_drafter)
        doc = audit_orch.parse(text)
        self.assertEqual(doc.bars, 7)
        for p in doc.parts:
            for bar in range(4, 7):
                self.assertEqual(sum((e.dur for e in p.events if e.measure == bar),
                                     Fraction(0)), whole("3/4"),
                                 f"{p.id} 第 {bar + 1} 小节（3/4）不守恒")

    def test_part_headers_come_from_instrument_table(self):
        """谱头由乐器表生成，不由模型生成 —— 移调/谱号是审计的判定对象。"""
        plan = self._plan()
        text, _ = G.build(plan, G.pedal_drafter)
        doc = audit_orch.parse(text)
        fl = doc.part("fl")
        self.assertEqual(fl.headers.get("instrument"), "flute")
        self.assertEqual(fl.headers.get("clef"), I.BY_KEY["flute"].clef)

    def test_transposing_instrument_gets_transpose_header(self):
        plan = G.Plan(title="t")
        plan.parts = [G.PartPlan(id="cl", instrument="clarinet", family="woodwind")]
        plan.blocks = [G.Block(index=1, movement=1, section="A", start_bar=0,
                              end_bar=2, key="C major", time="4/4",
                              chords=["C", "G"], active=["cl"])]
        text, _ = G.build(plan, G.pedal_drafter)
        doc = audit_orch.parse(text)
        cl = doc.part("cl")
        self.assertIn("transpose", cl.headers)

    def test_inactive_part_gets_full_bar_rests(self):
        """不活跃的声部必须写整小节休止，不能写空串。

        写空串会让这个 part 少几小节，后面所有事件的小节索引跟着漂移；
        跨 part 判据拿同一个小节号去查不同声部，就会拿错音，报出假的
        cross_part_relation。实测整曲曾因此报 63 条假警报。

        本测试用故障注入的反向形式：若写空串，小节线数会少，断言就失败。
        """
        plan = self._plan()
        plan.blocks[0].active = ["fl"]
        text, _ = G.build(plan, G.pedal_drafter)
        doc = audit_orch.parse(text)
        vc = doc.part("vc")
        self.assertGreater(len(vc.events), 0, "不活跃声部应补整小节休止")
        self.assertTrue(all(e.is_rest for e in vc.events))
        # 小节数必须和活跃声部一致，否则索引会漂移
        self.assertEqual(vc.bars, doc.part("fl").bars)


class TestRepair(unittest.TestCase):
    def test_range_defect_is_repaired(self):
        """越音域必须被修掉，而且修完时值仍然守恒。

        样本本身每小节写满 4 拍 —— 否则「修完守恒」这条断言测的是样本的毛病，
        不是修复器的毛病。
        """
        text = (
            "# title: t\n# key: C major\n# time: 4/4\n# parts: fl\n"
            "# part: fl\n# instrument: flute\n# clef: treble\n"
            "C2 d=1\nC2 d=1\nC2 d=1\nC2 d=1\n|\n"
            "C5 d=1\nC5 d=1\nC5 d=1\nC5 d=1\n|\n"
        )
        rep = G.judge(text)
        codes = {d["code"] for d in rep["defects"]}
        self.assertIn("instrument_range_out", codes,
                      "越音域判据没有报 —— 它可能根本没在判")
        fixed, info = G.repair(G.Plan(), text, rep, max_rounds=3)
        rep2 = G.judge(fixed)
        self.assertNotIn("instrument_range_out", {d["code"] for d in rep2["defects"]})
        doc = audit_orch.parse(fixed)
        for bar in range(2):
            evs = [e for e in doc.parts[0].events if e.measure == bar]
            self.assertEqual(sum((e.dur for e in evs), Fraction(0)), Fraction(4))

    def test_order_defect_is_repaired(self):
        text = (
            "# title: t\n# key: C major\n# time: 4/4\n# parts: vc,fl\n"
            "# part: vc\n# instrument: cello\n# clef: bass\n"
            "C3 d=1\n|\n"
            "# part: fl\n# instrument: flute\n# clef: treble\n"
            "C5 d=1\n|\n"
        )
        rep = G.judge(text)
        codes = {d["code"] for d in rep["defects"]}
        self.assertIn("order_mismatch", codes)
        fixed, _ = G.repair(G.Plan(), text, rep, max_rounds=3)
        doc = audit_orch.parse(fixed)
        self.assertEqual(doc.parts[0].id, "fl",
                         "大提琴排在小提琴上面没被修掉")

    def test_repair_reports_what_it_did(self):
        text = ("# title: t\n# key: C major\n# time: 4/4\n# parts: fl\n"
                "# part: fl\n# instrument: flute\n# clef: treble\n"
                "C2 d=1\n|\n")
        rep = G.judge(text)
        _, info = G.repair(G.Plan(), text, rep, max_rounds=2)
        self.assertTrue(info["rounds"], "修复循环什么都没记")
        self.assertIn("instrument_range_out", info["rounds"][0]["codes"])


if __name__ == "__main__":
    unittest.main()
