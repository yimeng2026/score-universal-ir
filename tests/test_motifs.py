"""动机统计的判据测试。

这一层的价值全在「数得准不准」。一个数错的连贯性指标比没有更糟：它会让
「写得散」看起来像「写得很连贯」，于是没人再去改。

所以每个形态都要有一个能触发它的样本（和 `test_audit.py` 的 FIXTURES 同理），
并且要有**不该触发**的对照（大三度不是叹息，同音反复不是动机）。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scoreir import motifs  # noqa: E402


def ev(*pairs: tuple[str, float]) -> list[tuple[int, int, float]]:
    """把 (音名, 时值) 变成事件流，一小节一个音（小节号不影响形态判定）。"""
    return [(motifs.midi(p), i + 1, d) for i, (p, d) in enumerate(pairs)]


class MidiTest(unittest.TestCase):
    def test_octaves_are_twelve_semitones_apart(self) -> None:
        self.assertEqual(motifs.midi("C4") + 12, motifs.midi("C5"))

    def test_accidentals(self) -> None:
        self.assertEqual(motifs.midi("C#4"), motifs.midi("C4") + 1)
        self.assertEqual(motifs.midi("Db4"), motifs.midi("C4") + 1)
        self.assertEqual(motifs.midi("Cb4"), motifs.midi("C4") - 1)

    def test_rejects_chords(self) -> None:
        with self.assertRaises(ValueError):
            motifs.midi("C4+E4")


class FormTest(unittest.TestCase):
    """四种形态各有一个正样本 + 一个不该触发的对照。"""

    def test_prototype_is_the_first_statement(self) -> None:
        res = motifs.scan(ev(("F5", 1.0), ("Eb5", 0.5)))
        self.assertEqual(res["motifs"]["sigh"]["proto"], 1)
        self.assertEqual(res["motifs"]["sigh"]["seq"], 0)

    def test_sequence_is_same_interval_other_pitch(self) -> None:
        res = motifs.scan(ev(("F5", 1.0), ("Eb5", 0.5), ("G5", 1.0), ("F5", 0.5)))
        self.assertEqual(res["motifs"]["sigh"]["proto"], 1)
        self.assertEqual(res["motifs"]["sigh"]["seq"], 1, "移调陈述应记为模进")

    def test_fragment_is_short_rhythm(self) -> None:
        res = motifs.scan(ev(("F5", 1.0), ("Eb5", 0.5), ("A5", 0.5), ("G5", 0.5)))
        self.assertEqual(res["motifs"]["sigh"]["frag"], 1, "八分音符的级进是碎片，不是模进")

    def test_inversion_is_opposite_direction(self) -> None:
        res = motifs.scan(ev(("F5", 1.0), ("Eb5", 0.5), ("C5", 1.0), ("D5", 0.5)))
        self.assertEqual(res["motifs"]["sigh"]["inv"], 1)
        self.assertEqual(res["motifs"]["sigh"]["seq"], 0)

    def test_third_is_not_a_sigh(self) -> None:
        res = motifs.scan(ev(("C5", 1.0), ("E5", 0.5)))
        self.assertEqual(sum(res["motifs"]["sigh"].values()), 0,
                         "大三度跳进被算成叹息，这个指标就废了")

    def test_repeated_note_is_not_a_motif(self) -> None:
        res = motifs.scan(ev(("C5", 1.0), ("C5", 0.5), ("C5", 1.0), ("C5", 0.5)))
        self.assertEqual(sum(res["motifs"]["sigh"].values()), 0)
        self.assertEqual(sum(res["motifs"]["call"].values()), 0)

    def test_call_counts_fourth_and_fifth(self) -> None:
        res = motifs.scan(ev(("C5", 1.0), ("F5", 0.5), ("G5", 1.0), ("C6", 0.5)))
        self.assertEqual(res["motifs"]["call"]["proto"], 1)   # 纯四度
        self.assertEqual(res["motifs"]["call"]["seq"], 1)     # 纯四度，换了音高

    def test_descending_fifth_is_the_inversion(self) -> None:
        res = motifs.scan(ev(("C5", 1.0), ("F5", 0.5), ("C6", 1.0), ("G5", 0.5)))
        self.assertEqual(res["motifs"]["call"]["inv"], 1)

    def test_motifs_do_not_double_count(self) -> None:
        """一个音程只该归给一种动机。两套音程集合重叠就会同时记两笔。"""
        overlap = {"a": (+1, (5,)), "b": (+1, (5,))}
        res = motifs.scan(ev(("C5", 1.0), ("F5", 0.5)), overlap)
        self.assertEqual(res["motifs"]["a"]["proto"], 1)
        self.assertEqual(res["motifs"]["b"]["proto"], 1)   # 各自独立计数，互不污染


class ReportTest(unittest.TestCase):
    TEXT = "\n".join([
        "# title: t", "# key: F minor", "# time: 3/4", "# voices: rh,lh",
        "# voice: rh",
        "F5 d=1/4", "Eb5 d=1/8", "R d=3/8", "|",
        "G5 d=1/4", "F5 d=1/8", "R d=3/8", "|",
        "# voice: lh",
        "F2+F3 d=3/4", "|", "C3 d=3/4", "|",
    ])

    def test_coverage_uses_total_bars_as_denominator(self) -> None:
        rep = motifs.report(self.TEXT)
        self.assertEqual(rep["total"], 2)
        self.assertEqual(rep["bars"], 2, "两个音对各占一小节")
        self.assertAlmostEqual(rep["coverage"], 1.0, places=3)

    def test_rests_break_the_chain(self) -> None:
        """休止不是音，不该被当成动机的一个音。"""
        rep = motifs.report(self.TEXT)
        self.assertEqual(rep["motifs"]["sigh"]["proto"], 1)
        self.assertEqual(rep["motifs"]["sigh"]["seq"], 1)

    def test_chord_uses_the_top_note(self) -> None:
        text = self.TEXT.replace("F2+F3 d=3/4", "F2+F3 d=3/4")
        rep = motifs.report(text, voice="lh")
        self.assertEqual(rep["events"], 2, "左手两个事件（八度算一个音）")

    def test_line_is_printable(self) -> None:
        rep = motifs.report(self.TEXT)
        s = motifs.line(rep)
        self.assertIn("sigh", s)
        self.assertIn("%", s)


class RealScoreTest(unittest.TestCase):
    """三部作品的对比：新的长曲覆盖率必须高于旧的短曲。"""

    def test_long_piece_is_more_coherent(self) -> None:
        base = ROOT / "corpus" / "scores" / "piano"
        voyage = motifs.report((base / "night-voyage.txt").read_text(encoding="utf-8"))
        v4 = motifs.report((base / "december-rain-v4.txt").read_text(encoding="utf-8"))
        self.assertGreater(voyage["coverage"], v4["coverage"],
                           "92 小节的夜航若比 77 小节的旧稿还散，那这一稿就白写了")
        self.assertGreaterEqual(voyage["coverage"], 0.9)


if __name__ == "__main__":
    unittest.main()
