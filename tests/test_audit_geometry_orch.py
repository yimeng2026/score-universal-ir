"""管弦乐几何审计的契约测试。

**每条判据都有一个能触发它的最小样本**，并且每条都要说明「钢琴谱为什么不触发」
——`data-part` 是管弦乐渲染器才打的，钢琴谱上这些判据必须自始至终保持沉默，
否则就是拿管弦乐的尺子量钢琴。

`_char_w` 对音乐符号的宽度系数改过一次：0.95em → 0.5em。第一版把谱号的字身框
当成墨迹框（font-size=69.6 时算出 66px 宽），把左边的乐器名「压」进去，
语料里一报 144 条 —— 判据算错对象时给出的不是缺陷，是噪音。
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import audit, engine, paginate
from scoreir.render_orchestra import render_orchestra_pages
from scoreir.visual_spec import UnifiedScoreStyle

ROOT = Path(__file__).resolve().parents[1]
REG = engine.RuleRegistry(ROOT / "rules")


def orchestra(pids: list[tuple[str, str]], *, events: str) -> str:
    out = ["# title: 几何测试", "# key: C Major", "# time: 4/4",
           "# parts: " + ",".join(p for p, _ in pids)]
    for pid, inst in pids:
        out.append(f"# part: {pid}")
        out.append(f"# instrument: {inst}")
        out.append(events)
    return "\n".join(out) + "\n"


def svg_of(text: str, page=None) -> str:
    b = engine.compile_score(text, "orchestra", REG)
    return render_orchestra_pages(b, UnifiedScoreStyle(), page or paginate.A4)[0]


def codes_of(svg: str) -> set[str]:
    return {d["code"] for d in audit.audit(svg)["defects"]}


class PartOwnershipTest(unittest.TestCase):
    def test_renderer_tags_every_part(self) -> None:
        svg = svg_of(orchestra([("fl", "flute"), ("vc", "cello")],
                               events="C5 d=1\n|\n"))
        self.assertIn('data-part="fl"', svg)
        self.assertIn('data-part="vc"', svg)

    def test_parser_reads_the_owner(self) -> None:
        doc = audit.parse_svg(svg_of(orchestra([("fl", "flute")],
                                               events="C5 d=1\n|\n")))
        self.assertTrue(any(o.part == "fl" for o in doc.role("notehead")))

    def test_staff_parts_line_up_with_staves(self) -> None:
        doc = audit.parse_svg(svg_of(orchestra(
            [("fl", "flute"), ("ob", "oboe"), ("vc", "cello")],
            events="C5 d=1\n|\n")))
        self.assertTrue(doc.systems)
        s = doc.systems[0]
        self.assertEqual(len(s.staff_parts), len(s.staves))
        self.assertEqual(s.staff_parts, ["fl", "ob", "vc"])

    def test_piano_svg_is_untouched(self) -> None:
        """钢琴渲染器不设 `pen.part` —— 已入库 SVG 必须逐字节不变。"""
        from scoreir.render_piano import render_grand_svg

        src = ROOT / "corpus" / "scores" / "piano" / "glazed-night.txt"
        if not src.exists():
            self.skipTest("无谱料")
        b = engine.compile_score(src.read_text(encoding="utf-8"), "piano", REG)
        svg = render_grand_svg(b, UnifiedScoreStyle(), page=paginate.A4)
        self.assertNotIn("data-part", svg)


class LedgerOwnershipTest(unittest.TestCase):
    def test_ledger_steps_follows_the_owning_part(self) -> None:
        """密集排列下「最近的那片谱表」会把加线算到别人头上。

        y=160 在两片谱表之间：离 fl 的上沿 12px（1 个音级），离 ob 的下沿 18px
        （1.5 个音级）。按「最近谱表」算永远是 1 —— 但这个音如果属于 ob，它挂的
        是 2 根加线。
        """
        s = audit.System(staves=[(100.0, 148.0), (178.0, 226.0)],
                         staff_parts=["fl", "ob"])
        self.assertEqual(s.ledger_steps(160.0, "fl"), 1)
        self.assertEqual(s.ledger_steps(160.0, "ob"), 2)
        self.assertEqual(s.ledger_steps(160.0), 1,
                         "没有 part 时退回「最近谱表」")
        self.assertEqual(s.ledger_steps(120.0, "fl"), 0, "在 fl 谱表内")

    def test_without_part_it_falls_back_to_nearest(self) -> None:
        s = audit.System(staves=[(100.0, 148.0), (178.0, 226.0)],
                         staff_parts=["fl", "ob"])
        self.assertEqual(s.ledger_steps(160.0), 1)


class StaffCollisionTest(unittest.TestCase):
    def test_a_note_pushed_into_a_neighbour_is_reported(self) -> None:
        """单簧管的高音符头压进大管谱表区 —— 真实总谱上的真缺陷。"""
        text = orchestra([("cl", "clarinet"), ("fg", "bassoon")],
                         events="C7 d=1\n|\n")
        doc = audit.parse_svg(svg_of(text))
        # 造一个确定的侵入样本：直接往几何里放一个压进别人谱表的符头
        s = doc.systems[0]
        victim = s.staves[1]
        doc.objs.append(audit.Obj("notehead", 300, victim[0] + 4,
                                  314, victim[0] + 14, part="cl"))
        got = {d["code"] for d in audit._staff_collision(doc)}
        self.assertIn("staff_collision", got)

    def test_clean_score_has_no_collision(self) -> None:
        text = orchestra([("fl", "flute"), ("ob", "oboe")],
                         events="C5 d=1\n|\n")
        self.assertNotIn("staff_collision", codes_of(svg_of(text)))

    def test_piano_is_never_judged(self) -> None:
        """没有 data-part 就整体不判 —— 钢琴的跨谱表另有判据。"""
        doc = audit.Doc(2480, 3508, [], [], {})
        self.assertEqual(audit._staff_collision(doc), [])


class LabelOverlapTest(unittest.TestCase):
    def test_a_long_label_is_right_aligned_away_from_the_clef(self) -> None:
        """`anchor="start"` 从 staff_x0-26 向右画，长名字会压过谱号位置。"""
        svg = svg_of(orchestra([("cl", "clarinet"), ("fg", "bassoon")],
                               events="C5 d=1\n|\n"))
        doc = audit.parse_svg(svg)
        for lb in doc.role("label"):
            if not lb.part:
                continue
            for g in doc.role("glyph"):
                self.assertIsNone(audit._inter(lb, g),
                                  f"乐器名「{lb.text}」压到 {g.text}")

    def test_overlap_is_reported_when_it_happens(self) -> None:
        doc = audit.parse_svg(svg_of(orchestra([("fl", "flute")],
                                               events="C5 d=1\n|\n")))
        doc.objs.append(audit.Obj("label", 150, 250, 260, 266,
                                  text="超长的乐器名", part="fl"))
        got = {d["code"] for d in audit._label_overlap(doc)}
        self.assertIn("label_overlap", got)

    def test_musical_symbol_width_is_the_ink_not_the_em(self) -> None:
        """𝄞 的字身框是正方形，墨迹只占一半宽。"""
        self.assertAlmostEqual(audit._char_w("\U0001D11E", 69.6), 34.8)
        self.assertGreater(audit._char_w("A", 16.0), 0)


class GapCompressedTest(unittest.TestCase):
    def test_a_tight_gap_is_serious(self) -> None:
        doc = audit.Doc(2480, 3508, [], [
            audit.System(staves=[(100.0, 148.0), (156.0, 204.0)],
                         staff_parts=["fl", "ob"])], {})
        d = audit._gap_compressed(doc)
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["severity"], audit.SERIOUS, "8px 比一个音级还窄")

    def test_a_readable_gap_is_clean(self) -> None:
        doc = audit.Doc(2480, 3508, [], [
            audit.System(staves=[(100.0, 148.0), (200.0, 248.0)],
                         staff_parts=["fl", "ob"])], {})
        self.assertEqual(audit._gap_compressed(doc), [])

    def test_single_staff_system_is_skipped(self) -> None:
        doc = audit.Doc(2480, 3508, [], [
            audit.System(staves=[(100.0, 148.0)], staff_parts=["fl"])], {})
        self.assertEqual(audit._gap_compressed(doc), [])


class RealScoreTest(unittest.TestCase):
    """判据必须先在真谱上跑通，而不是只在人造样本上。"""

    def _beethoven(self):
        imp = Path("D:/score-corpus-raw/imported")
        f = next(imp.rglob("*beethoven-f-nfte*__s0.txt"), None)
        if f is None:
            self.skipTest("语料不在本机")
        b = engine.compile_score(f.read_text(encoding="utf-8"), "orchestra", REG)
        return render_orchestra_pages(b, UnifiedScoreStyle(), paginate.SCORE_A3)

    def test_audit_runs_clean_on_a_real_score(self) -> None:
        pages = self._beethoven()
        self.assertGreater(len(pages), 1)
        doc = audit.parse_svg(pages[0])
        self.assertTrue(doc.systems)
        self.assertEqual(len(doc.systems[0].staff_parts),
                         len(doc.systems[0].staves))
        rep = audit.audit(pages[0])
        self.assertIsInstance(rep["defects"], list)
        # 真实的总谱允许有缺陷，但不允许有「跨谱表」这种钢琴专属判据的噪音
        self.assertFalse({d["code"] for d in rep["defects"]
                          if "crossstaff" in d["code"]})

    def test_score_a3_holds_more_systems_than_a4(self) -> None:
        """总谱该用大页 —— A4 上每页一个系统、页底空一半。"""
        imp = Path("D:/score-corpus-raw/imported")
        f = next(imp.rglob("*beethoven-f-nfte*__s0.txt"), None)
        if f is None:
            self.skipTest("语料不在本机")
        text = f.read_text(encoding="utf-8")
        b = engine.compile_score(text, "orchestra", REG)
        a4 = render_orchestra_pages(b, UnifiedScoreStyle(), paginate.A4)
        a3 = render_orchestra_pages(b, UnifiedScoreStyle(), paginate.SCORE_A3)
        self.assertLess(len(a3), len(a4),
                        "同样的谱，A3 的页数应该更少")


if __name__ == "__main__":
    unittest.main()
