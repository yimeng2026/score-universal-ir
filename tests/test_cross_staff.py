"""跨谱表记谱的机制测试。

守四层的契约：

    契约层  词表、声部→谱表、加线数公式（渲染与审计共用一份）
    渲染层  符头画在目标谱表、加线跟着走、符干指回本行、符杠不跨谱表
    语义层  跨得对不对（越跨越远要报）、写了没意义要报、没写一律不判
    几何层  跨过去的符头挂没挂加线
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import audit, audit_sem, crossstaff as xs, engine, structure
from scoreir.render_piano import (_beam_groups, _beam_groups_by_staff, build_pscore,
                                  render_grand_svg)
from scoreir.visual_spec import UnifiedScoreStyle

ROOT = Path(__file__).resolve().parents[1]
RULES = engine.RuleRegistry(ROOT / "rules")
SCORES = ROOT / "corpus" / "scores" / "piano"

HEAD = "# key: C Major\n# time: 4/4\n# voices: rh,lh\n# voice: rh\n"


def read(name: str) -> str:
    return (SCORES / name).read_text(encoding="utf-8")


def compile_svg(text: str) -> str:
    return render_grand_svg(engine.compile_score(text, "piano", RULES),
                            UnifiedScoreStyle())


def two_voice(rh: str, lh: str) -> str:
    return HEAD + rh + "\n|\n# voice: lh\n" + lh + "\n|\n"


# ---------------------------------------------------------------- 契约层

class ContractTest(unittest.TestCase):
    def test_only_two_staves_are_legal(self) -> None:
        self.assertEqual(xs.STAFFS, ("treble", "bass"))
        self.assertEqual(xs.parse_staff("treble"), ("treble", ""))
        self.assertEqual(xs.parse_staff("BASS"), ("bass", ""))
        self.assertEqual(xs.parse_staff(""), ("", ""))
        self.assertTrue(xs.parse_staff("rh")[1], "声部名不是谱表名，必须报错")

    def test_voice_to_staff_mapping_has_one_definition(self) -> None:
        self.assertEqual(xs.voice_clef("rh"), "treble")
        self.assertEqual(xs.voice_clef("lh"), "bass")
        self.assertEqual(xs.voice_clef("LH"), "bass")
        # 名字认不出时按位次：第一个声部在上
        self.assertEqual(xs.voice_clef("alto", ["alto", "tenor"]), "treble")
        self.assertEqual(xs.voice_clef("tenor", ["alto", "tenor"]), "bass")

    def test_ledger_counts_match_the_renderer(self) -> None:
        # 高音谱表底线 E4；低音谱表底线 G2。同一个音在两片谱表上的代价自己算得出来
        self.assertEqual(xs.ledger_count(30, "treble"), 0)   # E4 在高音谱表是底线
        self.assertEqual(xs.ledger_count(30, "bass"), 2)     # 在低音谱表要挂 2 根
        self.assertEqual(xs.ledger_count(18, "bass"), 0)     # G2 在低音谱表是底线
        self.assertEqual(xs.ledger_count(28, "treble"), 1)   # 中央 C：两片谱表等价
        self.assertEqual(xs.ledger_count(28, "bass"), 1)
        self.assertEqual(xs.ledger_count(38, "treble"), 0)   # F5 是第五线
        self.assertEqual(xs.ledger_count(42, "treble"), 2)   # C6 要挂 2 根

    def test_stem_points_home(self) -> None:
        # 左手写进高音谱表：符干朝下（指回低音谱表）
        self.assertFalse(xs.stem_up_for([30, 32, 35], "bass", "treble", 34))
        # 右手下探低音谱表：符干朝上
        self.assertTrue(xs.stem_up_for([26, 24], "treble", "bass", 22))


# ---------------------------------------------------------------- 渲染层

class RenderTest(unittest.TestCase):
    def test_override_reaches_the_model(self) -> None:
        ps = build_pscore(engine.compile_score(
            two_voice("C5 d=1", "E4+G4+C5 d=1 staff=treble"), "piano", RULES))
        self.assertEqual(ps.measures[0].voices["lh"][0].staff, "treble")
        self.assertEqual(ps.measures[0].voices["rh"][0].staff, "")

    def test_cross_noteheads_sit_on_the_target_staff(self) -> None:
        svg = compile_svg(two_voice("C5 d=1", "E4+G4+C5 d=1 staff=treble"))
        doc = audit.parse_svg(svg)
        treble = doc.systems[0].staves[0]
        heads = [o for o in doc.objs if o.role == "notehead" and o.cross]
        self.assertEqual(len(heads), 3)
        # 底线是 E4，往上一个间 12px：G4、C5 各高 12 / 30px
        ys = sorted(round(h.cy) for h in heads)
        self.assertEqual(ys, [round(treble[1]) - 30, round(treble[1]) - 12,
                              round(treble[1])])
        for h in heads:
            self.assertTrue(treble[0] <= h.cy <= treble[1] + 1,
                            "跨谱表符头没落在高音谱表上")

    def test_ledger_is_drawn_for_a_note_below_the_target_staff(self) -> None:
        # C4 在高音谱表下加一线：必须是加线，不是悬空
        svg = compile_svg(two_voice("C5 d=1", "C4 d=1 staff=treble"))
        doc = audit.parse_svg(svg)
        cross = [o for o in doc.objs if o.role == "notehead" and o.cross]
        self.assertEqual(len(cross), 1)
        ledgers = [o for o in doc.objs if o.role == "ledger"
                   and abs(o.cx - cross[0].cx) <= 60
                   and abs(o.cy - cross[0].cy) <= 13]
        self.assertTrue(ledgers, "谱表外的跨谱表音没有加线")

    def test_stem_of_a_cross_note_points_home(self) -> None:
        svg = compile_svg(two_voice("C5 d=1", "A3 d=1/2 staff=treble"))
        doc = audit.parse_svg(svg)
        head = [o for o in doc.objs if o.role == "notehead" and o.cross][0]
        # 符干在符头哪一侧由方向决定：朝下在左侧（x-6.8），朝上在右侧（x+6.8）
        left = [o for o in doc.objs if o.role == "stem"
                and abs(o.cx - (head.cx - 6.8)) < 3]
        self.assertTrue(left, "左手写在高音谱表的音，符干应朝下（指回低音谱表）")
        self.assertGreater(left[0].y1, head.cy)

    def test_beams_never_span_two_staves(self) -> None:
        events = build_pscore(engine.compile_score(two_voice(
            "C5 d=1/8\nD5 d=1/8\nE5 d=1/8\nF5 d=1/8\nG5 d=1\n",
            "C3 d=1/4\nG3 d=1/4\nA3 d=1/4\nB3 d=1/4\nC3 d=1/4\n"),
            "piano", RULES)).measures[0].voices["rh"]
        self.assertEqual(_beam_groups_by_staff(events, "treble"), _beam_groups(events),
                         "没有跨谱表时，分组必须与原实现完全一致")

    def test_cross_staff_eighths_get_their_own_group(self) -> None:
        ps = build_pscore(engine.compile_score(
            "# key: C Major\n# time: 4/4\n# voices: rh,lh\n# voice: rh\n"
            "G5 d=1/8\nA5 d=1/8\nB5 d=1/8\nC6 d=1/8\nG5 d=1\n|\n"
            "# voice: lh\nE4 d=1/4 staff=treble\nF4 d=1/4 staff=treble\n"
            "G4 d=1/4 staff=treble\nA4 d=1/4 staff=treble\n|\n", "piano", RULES))
        lh = ps.measures[0].voices["lh"]
        self.assertEqual(_beam_groups_by_staff(lh, "bass"), {},
                         "跨到另一片谱表的音不能与本行的音共用一条符杠")


# ---------------------------------------------------------------- 语义层

class SemanticTest(unittest.TestCase):
    def test_valid_crossing_is_clean(self) -> None:
        self.assertEqual(audit_sem.audit(
            two_voice("C5 d=1", "E4+G4+C5 d=1 staff=treble"))["defects"], [])

    def test_crossing_saves_ledgers_is_clean(self) -> None:
        # 左手 C5：低音谱表要 4 根加线，高音谱表 0 根 —— 正是跨谱表的用途
        # 注意 byCode 是「含零计数的分母表」，命中要读 defects
        codes = [d["code"] for d in
                 audit_sem.audit(two_voice("C5 d=1", "C5 d=1 staff=treble"))["defects"]]
        self.assertNotIn("crossstaff_excess", codes)

    def test_crossing_the_wrong_way_is_caught(self) -> None:
        # 左手 C3 本来就贴着低音谱表，跨到高音谱表要挂 5 根加线
        codes = [d["code"] for d in
                 audit_sem.audit(two_voice("C5 d=1", "C3 d=1 staff=treble"))["defects"]]
        self.assertIn("crossstaff_excess", codes)

    def test_old_scores_are_not_judged(self) -> None:
        for name in ("evening-star", "night-voyage", "glazed-night",
                     "pedal-nocturne", "baroque-ornaments"):
            with self.subTest(score=name):
                codes = {d["code"] for d in audit_sem.audit(read(name + ".txt"))["defects"]}
                self.assertFalse(codes & {"staff_invalid", "crossstaff_redundant",
                                          "crossstaff_excess"}, name)


# ---------------------------------------------------------------- 交付件

class DeliveryTest(unittest.TestCase):
    def test_demo_is_clean_on_all_three_layers(self) -> None:
        t = read("cross-staff.txt")
        self.assertTrue(engine.roundtrip(t, "piano", RULES)["ok"])
        self.assertEqual(audit_sem.audit(t)["defects"], [])
        st = structure.audit(t)
        self.assertTrue(st["explicit"])
        self.assertEqual(st["hard"], 0, st["defects"])
        rep = audit.audit(compile_svg(t))
        self.assertEqual(rep["serious"], 0, rep["defects"])
        self.assertEqual(rep["warn"], 0, rep["defects"])

    def test_demo_really_crosses_in_both_directions(self) -> None:
        ps = build_pscore(engine.compile_score(read("cross-staff.txt"), "piano", RULES))
        up = down = 0
        for m in ps.measures:
            for voice, evs in m.voices.items():
                home = xs.voice_clef(voice, ps.voice_order)
                for e in evs:
                    if not e.staff or e.staff == home:
                        continue
                    if e.staff == "treble":
                        up += 1
                    else:
                        down += 1
        self.assertGreater(up, 0, "没有一处左手升进高音谱表")
        self.assertGreater(down, 0, "没有一处右手下探低音谱表")

    def test_every_crossing_in_the_demo_saves_ledger_lines(self) -> None:
        """写谱端的不变式：跨谱表必须更省加线，否则曲子本身在教错。"""
        ps = build_pscore(engine.compile_score(read("cross-staff.txt"), "piano", RULES))
        for m in ps.measures:
            for voice, evs in m.voices.items():
                home = xs.voice_clef(voice, ps.voice_order)
                for e in evs:
                    if not e.staff or e.staff == home or not e.notes:
                        continue
                    steps = [n.step for n in e.notes]
                    need_t = max(xs.ledger_count(s, e.staff) for s in steps)
                    need_h = max(xs.ledger_count(s, home) for s in steps)
                    self.assertLessEqual(need_t, need_h,
                                         f"m{m.number} {voice} 越跨越远")

    def test_every_measure_fills_the_time_signature(self) -> None:
        ps = build_pscore(engine.compile_score(read("cross-staff.txt"), "piano", RULES))
        for m in ps.measures:
            for v, evs in m.voices.items():
                self.assertAlmostEqual(sum(e.dur for e in evs), ps.beats,
                                       places=6, msg=f"m{m.number} {v}")


if __name__ == "__main__":
    unittest.main()
