"""织体起草器（伴奏声部）的测试。

这一层的存在理由见 `scoreir/figure.py` 的长注释：6641 个伴奏「块-part」不该问 LLM。
既然由代码算，就必须能证明它算出来的东西**合法**：

* 每格一个事件、每小节一条小节线（conform 的对齐前提）；
* 音名只用 ASCII（`♯` 会让 `_EVENT` 正则整行落空）；
* 每个音都是该小节和弦的和弦音，且落在乐器音域内；
* 低音声部每小节必须踩到**根音**正拍（不是「音域内最低的和弦音」）；
* 编制越厚，单声部越简（反了就是糊成一团）；
* 同一输入两次运行结果完全相同（可复现，不靠 `hash()`）。
"""

from __future__ import annotations

import re
import unittest
from fractions import Fraction

from scoreir import figure as F
from scoreir import gen_orch as G
from scoreir import instruments as I
from scoreir import work_plan as W

HEAD = re.compile(r"^([A-G][#b]?\d(?:\+[A-G][#b]?\d)*|R|~)$")


def _grid(time_sig: str) -> list[Fraction]:
    return G.grid_for(time_sig)


def _plan():
    p = W.build_plan()
    return p, {x.id: x for x in p.parts}


class TestFigureShape(unittest.TestCase):
    def test_one_event_per_slot_one_barline_per_bar(self):
        p, byid = _plan()
        b = p.blocks[2]
        grid = _grid(b.time)
        for pid in ("fl3", "hn1", "vn2", "vc", "cb"):
            part = byid[pid]
            lines = [ln for ln in F.figure_drafter(b, part, grid).splitlines() if ln]
            self.assertEqual(lines.count("|"), b.bars, f"{pid} 小节线数")
            self.assertEqual(len(lines) - b.bars, b.bars * len(grid), f"{pid} 事件数")

    def test_ascii_note_names_only(self):
        p, byid = _plan()
        b = p.blocks[2]
        grid = _grid(b.time)
        for part in p.parts:
            text = F.figure_drafter(b, part, grid)
            self.assertNotIn("♯", text)
            self.assertNotIn("♭", text)
            for ln in text.splitlines():
                head = ln.split(" d=")[0]
                if head == "|":
                    continue
                self.assertRegex(head, HEAD, f"{part.id} 输出了非法 token：{ln}")

    def test_deterministic(self):
        p, byid = _plan()
        b = p.blocks[5]
        grid = _grid(b.time)
        part = byid["cl2"]
        self.assertEqual(F.figure_drafter(b, part, grid), F.figure_drafter(b, part, grid))


class TestFigureHarmony(unittest.TestCase):
    def test_every_pitch_is_a_chord_tone_in_range(self):
        p, byid = _plan()
        for bi in (2, 20, 40):
            b = p.blocks[bi]
            grid = _grid(b.time)
            for part in p.parts:
                if part.family == "percussion":
                    continue
                inst = I.BY_KEY.get(part.instrument)
                if inst is None:
                    continue
                scale = F.scale_pcs_of(b)
                text = F.figure_drafter(b, part, grid)
                seen = 0
                # 按小节线切段：第 idx 段就是第 idx 小节（这样不会差一小节）
                for idx, seg in enumerate(text.split("|\n")):
                    chord = b.chords[idx] if idx < len(b.chords) else ""
                    root = F.chord_root_pc(chord)
                    if root is None:
                        continue
                    pcs = {(root + s) % 12 for s in F.chord_pcs(chord)}
                    for ln in seg.splitlines():
                        if not ln.strip():
                            continue
                        head = ln.split(" d=")[0]
                        if head in ("R", "~"):      # ~ 是延音，不是新音
                            continue
                        for name in head.split("+"):
                            midi = I.name_to_midi(name)
                            self.assertIsNotNone(midi, f"{part.id} 音名非法：{name}")
                            # 低音按「根音 + 上方五度」写（开放五度），五度未必是和弦音，
                            # 但必须在调内 —— 五声语汇里低音本来就靠五度撑，不靠三音。
                            allowed = pcs | scale if part.role == "bass" else pcs
                            self.assertIn(midi % 12, allowed,
                                          f"{part.id} 第{idx}小节 {name} 不是 {chord} 的和弦音")
                            self.assertTrue(inst.low <= midi <= inst.high,
                                            f"{part.id} {name} 超出音域 {inst.low}-{inst.high}")
                            seen += 1
                self.assertGreater(seen, 0, f"{part.id} 一个音都没写")

    def test_bass_starts_on_root(self):
        p, _ = _plan()
        for bi in (2, 40):
            b = p.blocks[bi]
            grid = _grid(b.time)
            for part in p.parts:
                if part.role != "bass" or part.family == "percussion":
                    continue
                text = F.figure_drafter(b, part, grid)
                # 按小节线切段，取每段第一个事件
                for idx, seg in enumerate(text.split("|\n")):
                    evs = [x for x in seg.splitlines() if x.strip()]
                    if not evs:
                        continue
                    head = evs[0].split(" d=")[0]
                    chord = b.chords[idx] if idx < len(b.chords) else ""
                    root = F.chord_root_pc(chord)
                    if head == "R" or root is None:
                        continue
                    midi = I.name_to_midi(head)
                    self.assertIsNotNone(midi)
                    self.assertEqual(midi % 12, root,
                                     f"{part.id} 第{idx}小节低音起拍是 {head}，不是 {chord} 根音")


class TestFigureDensity(unittest.TestCase):
    def test_thicker_ensemble_writes_less(self):
        """编制越厚，单声部越简 —— 这条反了就是糊成一团。

        具体到弦乐：薄段落用震音式等值交替（每格都动），厚段落收成半小节柱式
        （每小节两个音），把动作留给领奏与打击乐。
        """
        thin = G.PartPlan(id="x1", instrument="violin", family="strings", role="harmony")
        thick = G.PartPlan(id="x2", instrument="violin", family="strings", role="harmony")
        self.assertEqual(F.pattern_for(thin, ensemble=12), "trem")
        self.assertEqual(F.pattern_for(thick, ensemble=52), "blocks")

    def test_tutti_keeps_attacks_not_drones(self):
        """55 声部一起拖长音会把张力拉平，也不会「激越」：厚段落要有棱角。"""
        for fam, inst in (("brass", "horn"), ("woodwind", "flute")):
            p = G.PartPlan(id="x3", instrument=inst, family=fam, role="harmony")
            self.assertIn(F.pattern_for(p, ensemble=52), ("blocks", "sparkle"))

    def test_all_parts_all_families_write_something(self):
        p, _ = _plan()
        b = p.blocks[2]
        grid = _grid(b.time)
        for part in p.parts:
            if part.family == "percussion":
                continue
            text = F.figure_drafter(b, part, grid)
            self.assertIn("d=", text, f"{part.id} 没有输出")
            self.assertEqual(text.count("|"), b.bars)


if __name__ == "__main__":
    unittest.main()
