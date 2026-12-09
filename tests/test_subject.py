"""主题起草器（领奏声部）的测试。

主题层是《战无不胜》的「可辨识性」所在：同一对细胞（α 出征问句 0-3-4-3、
β 决胜答句 4-3-1-0）要能被听出来，而不是每块各写各的。所以这里既测结构
（形状、音域、ASCII），也测动机本身（变形是否按曲式逻辑、强拍是否落和弦音）。
"""

from __future__ import annotations

import re
import unittest

from scoreir import figure as F
from scoreir import gen_orch as G
from scoreir import instruments as I
from scoreir import subject as S
from scoreir import work_plan as W

HEAD = re.compile(r"^([A-G][#b]?\d(?:\+[A-G][#b]?\d)*|R|~)$")


def _plan():
    p = W.build_plan()
    return p, {x.id: x for x in p.parts}


class TestTransform(unittest.TestCase):
    def test_identity_is_the_compound_motif(self):
        a = W._MOTIF_CELLS["alpha"]
        self.assertEqual(S._transform(a, "id", 0), a)
        self.assertEqual(a, (0, 3, 4, 3), "α 细胞被改动了")

    def test_sequence_moves_by_scale_steps(self):
        a = W._MOTIF_CELLS["alpha"]
        self.assertEqual(S._transform(a, "seq", 1), (1, 4, 5, 4))
        self.assertEqual(S._transform(a, "seq", -1), (-1, 2, 3, 2))

    def test_inversion_mirrors_around_first_degree(self):
        a = W._MOTIF_CELLS["alpha"]
        self.assertEqual(S._transform(a, "inv", 0), (0, -3, -4, -3))

    def test_retrograde_and_truncation(self):
        a = W._MOTIF_CELLS["alpha"]
        self.assertEqual(S._transform(a, "retro", 0), (3, 4, 3, 0))
        self.assertEqual(S._transform(a, "trunc", 0), (0, 3, 4))

    def test_wrap_moves_by_octave_not_clamp(self):
        """越界要整八度搬移：clamp 到端点会把「继续上行」变成同音反复。"""
        self.assertEqual(S._wrap(10, 10, 5), 5)
        self.assertEqual(S._wrap(-1, 10, 5), 4)
        self.assertEqual(S._wrap(3, 10, 5), 3)


class TestOnsets(unittest.TestCase):
    def test_drive_section_sounds_every_slot(self):
        self.assertTrue(all(S._onsets(8, 8, section="Dev")))

    def test_answer_sections_start_in_second_half(self):
        # 密度不超过半小节时，答句整体推到后半（先听问句，再回答）
        for sec in ("Expo.S", "Recap.S", "B"):
            o = S._onsets(8, 4, section=sec)
            self.assertFalse(any(o[:4]), f"{sec} 答句应在后半起")
            self.assertTrue(any(o[4:]), f"{sec} 答句没有起音")

    def test_density_two_spreads_not_clusters(self):
        """2 个音要均分成两个二分骨架，不能挤在第 1、2 格。"""
        o = S._onsets(8, 2, section="Intro")
        self.assertEqual([i for i, v in enumerate(o) if v], [0, 4])

    def test_question_sections_start_immediately(self):
        o = S._onsets(8, 6, section="Expo.P")
        self.assertTrue(o[0])
        self.assertFalse(o[-1], "问句末格要留气口")


class TestSubjectOutput(unittest.TestCase):
    def test_shape_and_ascii(self):
        p, byid = _plan()
        b = p.blocks[2]
        grid = G.grid_for(b.time)
        for pid in ("fl1", "ob1", "vn1", "vc"):
            text = S.subject_drafter(b, byid[pid], grid)
            lines = [x for x in text.splitlines() if x]
            self.assertEqual(lines.count("|"), b.bars)
            self.assertEqual(len(lines) - b.bars, b.bars * len(grid))
            self.assertNotIn("♯", text)
            for ln in lines:
                if ln == "|":
                    continue
                self.assertRegex(ln.split(" d=")[0], HEAD)

    def test_all_pitches_in_instrument_range(self):
        p, byid = _plan()
        for bi in (2, 30, 60):
            b = p.blocks[bi]
            grid = G.grid_for(b.time)
            for pid in ("fl1", "ob1", "cl1", "vn1", "vc", "tr1"):
                part = byid.get(pid)
                if part is None:
                    continue
                inst = I.BY_KEY.get(part.instrument)
                for ln in S.subject_drafter(b, part, grid).splitlines():
                    if ln == "|":
                        continue
                    head = ln.split(" d=")[0]
                    if head in ("R", "~"):      # ~ 是延音，不产生新音
                        continue
                    midi = I.name_to_midi(head)
                    self.assertIsNotNone(midi, f"{pid} 音名非法 {head}")
                    self.assertTrue(inst.low <= midi <= inst.high,
                                    f"{pid} {head} 超出 {inst.low}-{inst.high}")

    def test_strong_beats_are_chord_tones(self):
        p, byid = _plan()
        b = p.blocks[2]
        grid = G.grid_for(b.time)
        for pid in ("fl1", "vn1"):
            text = S.subject_drafter(b, byid[pid], grid)
            for idx, seg in enumerate(text.split("|\n")):
                evs = [x for x in seg.splitlines() if x.strip()]
                if not evs:
                    continue
                chord = b.chords[idx] if idx < len(b.chords) else ""
                root = G_root(chord)
                if root is None:
                    continue
                tones = {(root + s) % 12 for s in F.chord_pcs(chord)}
                for pos in (0, len(grid) // 2):
                    if pos >= len(evs):
                        continue
                    head = evs[pos].split(" d=")[0]
                    if head in ("R", "~"):
                        continue
                    midi = I.name_to_midi(head)
                    self.assertIn(midi % 12, tones,
                                  f"{pid} 第{idx}小节第{pos}格 {head} 不是 {chord} 的和弦音")

    def test_sections_differ(self):
        """不同段落必须写出不同的东西，否则「呈示—展开—回归」就是空话。"""
        p, byid = _plan()
        part = byid["vn1"]
        texts = {}
        for sec in ("Expo.P", "Expo.S", "Dev"):
            blk = next(b for b in p.blocks if b.section == sec)
            texts[sec] = S.subject_drafter(blk, part, G.grid_for(blk.time))
        self.assertNotEqual(texts["Expo.P"], texts["Expo.S"])
        self.assertNotEqual(texts["Expo.P"], texts["Dev"])

    def test_deterministic(self):
        p, byid = _plan()
        b = p.blocks[9]
        grid = G.grid_for(b.time)
        self.assertEqual(S.subject_drafter(b, byid["ob1"], grid),
                         S.subject_drafter(b, byid["ob1"], grid))


def G_root(chord: str) -> int | None:
    return F.chord_root_pc(chord)


if __name__ == "__main__":
    unittest.main()
