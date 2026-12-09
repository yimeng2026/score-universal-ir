"""踏板与装饰音的机制测试。

守的是四层各自的契约，而不是「画出来看着还行」：

    契约层  词表与解析，三层共用一套写法
    语义层  踏板是整曲一条时间线（不分声部）、装饰音必须依附音符
    渲染层  新墨迹打 data-role，踏板在低音谱表下方，跨系统切段
    结构层  用了就得对、没用不扣分；不同风格硬套回去必须报错
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import audit, audit_sem, engine, forms, pedal_ornament as po, structure
from scoreir.render_piano import build_pscore, render_grand_svg
from scoreir.visual_spec import UnifiedScoreStyle

ROOT = Path(__file__).resolve().parents[1]
RULES = engine.RuleRegistry(ROOT / "rules")
SCORES = ROOT / "corpus" / "scores" / "piano"

HEAD = ("# key: C Major\n# time: 4/4\n# voices: rh,lh\n"
        "# form-spec: romantic-miniature\n# form: A(2)-B(2)\n# voice: rh\n")


def read(name: str) -> str:
    return (SCORES / name).read_text(encoding="utf-8")


def compile_svg(text: str) -> str:
    return render_grand_svg(engine.compile_score(text, "piano", RULES),
                            UnifiedScoreStyle())


def codes(rep: dict) -> set[str]:
    return {d["code"].split(".")[0] for d in rep["defects"]}


# ---------------------------------------------------------------- 契约层

class ContractTest(unittest.TestCase):
    def test_pedal_actions(self) -> None:
        self.assertEqual(po.PEDAL_ACTIONS, {"down", "up", "change"})
        for a in po.PEDAL_ACTIONS:
            self.assertEqual(po.parse_pedal(a), (a, ""))
        self.assertTrue(po.parse_pedal("float")[1])

    def test_ornament_kinds_and_grace_pitch(self) -> None:
        self.assertIn("trill", po.ORNAMENT_KINDS)
        self.assertIn("arpeggio", po.ORNAMENT_KINDS)
        got, errs = po.parse_ornaments("grace:D5,trill")
        self.assertEqual(errs, [])
        self.assertEqual([(o.kind, o.pitch) for o in got],
                         [("grace", "D5"), ("trill", "")])
        self.assertTrue(got[0].slash)
        self.assertFalse(po.parse_ornaments("app:D5")[0][0].slash)

    def test_bad_ornament_spellings_are_all_reported(self) -> None:
        _got, errs = po.parse_ornaments("wobble,grace,trill:C5,grace:H9")
        self.assertEqual(len(errs), 4)
        self.assertTrue(all("未知" in e or "必须" in e or "不是" in e or
                            "不需要" in e for e in errs))

    def test_validate_event_covers_every_local_rule(self) -> None:
        self.assertEqual(po.validate_event(["C5"], "down", "grace:D5"), [])
        got = po.validate_event(["C5"], "float", "wobble")
        self.assertIn(po.CODE_PEDAL_INVALID, [c for c, _ in got])
        self.assertIn(po.CODE_ORNAMENT_UNKNOWN, [c for c, _ in got])
        self.assertIn(po.CODE_ORNAMENT_ON_REST,
                      [c for c, _ in po.validate_event([], "", "trill")])
        self.assertIn(po.CODE_GRACE_SAME_PITCH,
                      [c for c, _ in po.validate_event(["C5"], "", "grace:C5")])


# ---------------------------------------------------------------- 语义层

class SemanticTest(unittest.TestCase):
    def test_complete_pedal_phrase_is_clean(self) -> None:
        t = HEAD + "C5 d=1/4 ped=down\nE5 d=1/2 ped=change\nG5 d=1/4 ped=up\n|\n"
        self.assertEqual(audit_sem.audit(t)["defects"], [])

    def test_pedal_is_one_timeline_across_voices(self) -> None:
        # 右手踩、左手抬：分声部各自判会报「右手没抬、左手没踩」两条假缺陷
        t = (HEAD + "C5 d=1/2 ped=down\nE5 d=1/2\n|\n"
             "# voice: lh\nC3 d=1/2\nG3 d=1/2 ped=up\n|\n")
        res = audit_sem.audit(t)
        # audit_sem 的 byCode 是「全部代码含零计数」的分母表，不是命中表
        self.assertEqual(res["byCode"]["pedal_unmatched"], 0)
        self.assertEqual(res["byCode"]["pedal_dangling"], 0)

    def test_all_seven_new_codes_have_a_trigger(self) -> None:
        for code in ("pedal_invalid", "pedal_unmatched", "pedal_dangling",
                     "pedal_repeat", "ornament_unknown", "ornament_on_rest",
                     "grace_same_pitch"):
            with self.subTest(code=code):
                self.assertIn(code, [d["code"] for d in
                                     audit_sem.audit(audit_sem_fixture(code))["defects"]])

    def test_old_scores_are_not_judged_by_the_new_ruler(self) -> None:
        for name in ("evening-star", "night-voyage", "glazed-night",
                     "december-rain-v4"):
            with self.subTest(score=name):
                t = read(name + ".txt")
                sem = audit_sem.audit(t)
                self.assertFalse(any(d["code"].startswith(("pedal_", "ornament_",
                                                           "grace_"))
                                     for d in sem["defects"]), name)
                st = structure.audit(t)
                self.assertEqual(st["hard"], 0, name)
                self.assertNotIn("pedal_phrase", st["byCode"], name)
                self.assertNotIn("ornament_style", st["byCode"], name)


def audit_sem_fixture(code: str) -> str:
    """复用 test_audit_sem 的最小样本，避免两套样本各自漂移。"""
    from tests.test_audit_sem import FIXTURES
    return FIXTURES[code]


# ---------------------------------------------------------------- 渲染层

class RenderTest(unittest.TestCase):
    def test_svg_marks_new_ink_with_data_role(self) -> None:
        svg = compile_svg(read("pedal-nocturne.txt"))
        self.assertGreater(svg.count('data-role="pedal"'), 10)
        self.assertGreater(svg.count('data-role="ornament"'), 5)
        self.assertGreater(svg.count('data-role="gracenote"'), 0)

    def test_pedal_ink_lies_below_the_bass_staff(self) -> None:
        svg = compile_svg(read("pedal-nocturne.txt"))
        doc = audit.parse_svg(svg)
        pedals = [o for o in doc.objs if o.role == "pedal"]
        self.assertTrue(pedals)
        # 每一行各有自己的低音谱表：拿「全页最低的那根谱线」去比前几行的踏板，
        # 等于让上一行跟下一行比 —— 判据算错对象。按所属系统逐行比。
        for p in pedals:
            owners = [s for s in doc.systems
                      if s.top - 90 <= p.cy <= s.bot + 90]
            self.assertTrue(owners, "踏板记号不属于任何一行")
            self.assertGreater(p.y0, owners[0].bot,
                               "踏板记号跑进它那一行的谱表了")
        self.assertNotIn("pedal_overlaps_staff", audit.audit(svg)["byCode"])

    def test_ornament_ink_never_touches_a_notehead(self) -> None:
        svg = compile_svg(read("baroque-ornaments.txt"))
        rep = audit.audit(svg)
        self.assertNotIn("ornament_overlaps_notehead", rep["byCode"])
        self.assertIn("ornament", rep["objects"])

    def test_gracenote_is_not_counted_as_a_normal_notehead(self) -> None:
        svg = compile_svg(read("pedal-nocturne.txt"))
        rep = audit.audit(svg)
        self.assertGreater(rep["objects"].get("gracenote", 0), 0)
        self.assertEqual(rep["serious"], 0)
        self.assertEqual(rep["warn"], 0)

    def test_pedal_line_is_split_across_systems(self) -> None:
        # 16 小节会被排进多个系统；每一行都应有踏板墨迹，且几何审计不能报越界
        svg = compile_svg(read("pedal-nocturne.txt"))
        doc = audit.parse_svg(svg)
        pedals = [o for o in doc.objs if o.role == "pedal"]
        rows = {round(p.cy / 100) for p in pedals}
        self.assertGreater(len(rows), 1, "踏板线没有跨系统切段")
        rep = audit.audit(svg)
        self.assertNotIn("pedal_outside_system", rep["byCode"])

    def test_every_measure_fills_the_time_signature(self) -> None:
        for name in ("pedal-nocturne", "baroque-ornaments"):
            with self.subTest(score=name):
                t = read(name + ".txt")
                ps = build_pscore(engine.compile_score(t, "piano", RULES))
                for m in ps.measures:
                    for v, evs in m.voices.items():
                        self.assertAlmostEqual(sum(e.dur for e in evs), ps.beats,
                                               places=6, msg=f"{name} m{m.number} {v}")


# ---------------------------------------------------------------- 结构层

class StructureTest(unittest.TestCase):
    def test_each_demo_is_clean_under_its_own_spec(self) -> None:
        for name, key in (("pedal-nocturne", "romantic-miniature"),
                          ("baroque-ornaments", "baroque-miniature")):
            with self.subTest(score=name):
                rep = structure.audit(read(name + ".txt"))
                self.assertTrue(rep["explicit"])
                self.assertEqual(rep["spec"], key)
                self.assertEqual(rep["hard"], 0, rep["defects"])
                self.assertEqual(rep["warn"], 0, rep["defects"])

    def test_swap_the_spec_and_both_fail(self) -> None:
        a = structure.audit(read("pedal-nocturne.txt"), spec="baroque-miniature")
        b = structure.audit(read("baroque-ornaments.txt"), spec="romantic-miniature")
        self.assertIn("ornament_style", a["byCode"])
        self.assertIn("pedal_phrase", b["byCode"])

    def test_pedal_may_not_cross_a_section_boundary(self) -> None:
        t = (HEAD + "C5 d=1/2 ped=down\nE5 d=1/2\n|\n"
             "G5 d=1/2\nC5 d=1/2\n|\n"
             "D5 d=1/2\nE5 d=1/2 ped=up\n|\n"
             "C5 d=1\n|\n")
        rep = structure.audit(t)
        self.assertIn("pedal_phrase", rep["byCode"])

    def test_unknown_ornament_kind_is_rejected_by_the_spec(self) -> None:
        t = read("baroque-ornaments.txt").replace("orn=trill", "orn=arpeggio", 1)
        self.assertIn("ornament_style", structure.audit(t)["byCode"])

    def test_min_kinds_is_enforced(self) -> None:
        t = read("baroque-ornaments.txt")
        for kind in ("mordent", "turn", "trill", "mordent-lower"):
            t = t.replace(f"orn={kind}", "orn=grace:D5")
        self.assertIn("ornament_style", structure.audit(t)["byCode"])

    def test_inferred_spec_never_enforces_style(self) -> None:
        # 去掉显式声明后，推断档位只出 advisory，不能把踏板判成缺陷
        t = read("pedal-nocturne.txt").replace("# form-spec: romantic-miniature\n", "")
        rep = structure.audit(t)
        self.assertFalse(rep["explicit"])
        self.assertEqual(rep["hard"], 0)
        self.assertNotIn("pedal_phrase", rep["byCode"])

    def test_new_check_codes_are_registered(self) -> None:
        self.assertIn("pedal_phrase", forms.CHECK_CODES)
        self.assertIn("ornament_style", forms.CHECK_CODES)
        for key in ("romantic-miniature", "baroque-miniature"):
            spec = forms.get(key)
            self.assertTrue(spec.enabled())
        # 档位数不写死（新增档位是正常演进），但 key 必须唯一且与 _BY_KEY 一致
        keys = [s.key for s in forms.ALL]
        self.assertEqual(len(keys), len(set(keys)), "档位 key 重复")
        self.assertEqual(set(keys), set(forms._BY_KEY))
        for key in ("symphony", "symphony-sonata", "symphony-slow",
                    "symphony-scherzo", "symphony-finale-choral"):
            self.assertIn(key, keys)

    def test_short_fragment_is_not_inferred_as_a_genre(self) -> None:
        r = forms.resolve(headers={}, bars=2, voices=("rh", "lh"))
        self.assertEqual(r.spec.key, "generic")


class DeliveryTest(unittest.TestCase):
    def test_roundtrip_and_semantic_and_geometry_all_clean(self) -> None:
        for name in ("pedal-nocturne", "baroque-ornaments"):
            with self.subTest(score=name):
                t = read(name + ".txt")
                self.assertTrue(engine.roundtrip(t, "piano", RULES)["ok"])
                self.assertEqual(audit_sem.audit(t)["defects"], [])
                rep = audit.audit(compile_svg(t))
                self.assertEqual(rep["serious"], 0, rep["defects"])
                self.assertEqual(rep["warn"], 0, rep["defects"])


if __name__ == "__main__":
    unittest.main()
