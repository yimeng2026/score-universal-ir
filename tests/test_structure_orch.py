"""管弦乐 / 交响曲结构审计的契约测试。

与 `test_audit_orch` 同一条纪律：**每条判据都有一个能触发它的最小样本**。
一张永远报零的判据看起来就像「没问题」，而它可能根本没跑过 ——
`audit_orch` 的 `key_signature_roundtrip` 就曾经因为 `engine.parse_key`
（实际在 `engrave` 里）被 `except Exception` 吞掉而整整一版没跑过。

这里的判据大多直接调函数而不是走 `audit()`：端到端要凑够 400 小节 × 40 分谱
才能过 `scale_in_range` 与 `density`，那是生成器的事，不是判据的契约。
"""

from __future__ import annotations

import unittest

from scoreir import audit_orch, forms, structure_orch as SO
from scoreir import instruments as I


def part(pid: str, inst: str, *, events: str = "C5 d=1\n", **heads) -> str:
    out = [f"# part: {pid}", f"# instrument: {inst}"]
    for k, v in heads.items():
        out.append(f"# {k}: {v}")
    out.append(events)
    return "\n".join(out) + "\n"


def bar(*events: str) -> str:
    return "".join(f"{e}\n" for e in events) + "|\n"


# 四管编制 + 色彩乐器，共 40 个分谱（顶层档位的下限）。
QUAD = [
    ("fl1", "flute"), ("fl2", "flute"), ("fl3", "flute"), ("pic", "piccolo"),
    ("ob1", "oboe"), ("ob2", "oboe"), ("ob3", "oboe"), ("eh", "english-horn"),
    ("cl1", "clarinet"), ("cl2", "clarinet"), ("cl3", "clarinet"),
    ("bcl", "bass-clarinet"),
    ("bn1", "bassoon"), ("bn2", "bassoon"), ("bn3", "bassoon"),
    ("cbn", "contrabassoon"),
    ("hn1", "horn"), ("hn2", "horn"), ("hn3", "horn"), ("hn4", "horn"),
    ("tp1", "trumpet"), ("tp2", "trumpet"), ("tp3", "trumpet"),
    ("tp4", "trumpet"),
    ("tb1", "trombone"), ("tb2", "trombone"), ("tb3", "trombone"),
    ("tba", "tuba"),
    ("timp", "timpani"), ("sn", "snare"), ("bd", "bass-drum"),
    ("cym", "cymbals"), ("tam", "tam-tam"), ("tub", "tubular-bells"),
    ("hp1", "harp"), ("hp2", "harp"), ("cel", "celesta"),
    ("vn1", "violin"), ("vn2", "violin"), ("va", "viola"),
    ("vc", "cello"), ("cb", "contrabass"),
]
SATB = [("s", "soprano"), ("a", "alto"), ("t", "tenor"), ("b", "bass-voice")]


def score(parts: list[tuple[str, str]], *, headers: str = "",
          events: str = "C5 d=1\n", part_heads: dict | None = None) -> str:
    heads = part_heads or {}
    body = "".join(part(pid, inst, events=events, **heads.get(pid, {}))
                   for pid, inst in parts)
    return headers + body


def ctx_for(text: str, spec: str) -> SO.OrchContext:
    res = forms.Resolution(forms.get(spec), True, ("测试强制指定",))
    return SO.build_context(text, res)


def codes_of(defects: list[dict]) -> set[str]:
    return {d["code"] for d in defects}


class AdapterTest(unittest.TestCase):
    def test_parts_become_voices(self) -> None:
        text = score([("fl", "flute"), ("vc", "cello")], events=bar("C5 d=1"))
        ctx = SO.build_context(text, forms.Resolution(forms.get("generic"),
                                                      False, ()))
        self.assertEqual(list(ctx.score.voices), ["fl", "vc"])
        self.assertEqual(ctx.bars, 1)
        self.assertIsNotNone(ctx.doc)

    def test_events_expose_flag_for_the_shared_checks(self) -> None:
        """结构层的 `text_phrase` / `pedal_phrase` 靠 `e.flag(...)` 读标记 ——
        OEvent 没有这个方法的话那几条判据会 AttributeError 或恒为 False。"""
        text = score([("fl", "flute")], events=bar("C5 d=1 phrase=true"))
        ctx = SO.build_context(text, forms.Resolution(forms.get("generic"),
                                                      False, ()))
        ev = ctx.score.voices["fl"][0]
        self.assertTrue(ev.flag("phrase"))
        self.assertFalse(ev.flag("nope"))


class OrchestralForcesTest(unittest.TestCase):
    def _ctx(self, parts, spec="symphony-sonata"):
        return ctx_for(score(parts), spec)

    def test_full_quadruple_woodwinds_and_brass_pass(self) -> None:
        d = SO._orchestral_forces(self._ctx(QUAD))
        self.assertEqual(codes_of(d), set(),
                         f"四管编制不该报：{[x['detail'] for x in d]}")

    def test_too_few_parts_is_reported(self) -> None:
        d = SO._orchestral_forces(self._ctx(QUAD[:10]))
        detail = " ".join(x["detail"] for x in d)
        self.assertIn("分谱", detail)
        self.assertIn("40", detail)

    def test_missing_quadruple_woodwind_is_reported(self) -> None:
        """长笛只有 2 件（短笛也算长笛族）。"""
        parts = [(p, i) for p, i in QUAD
                 if not (i == "flute" and p in ("fl2", "fl3"))]
        d = SO._orchestral_forces(self._ctx(parts))
        detail = " ".join(x["detail"] for x in d)
        self.assertIn("长笛", detail)
        self.assertIn("2 件", detail)

    def test_variants_count_towards_the_principal(self) -> None:
        """3 长笛 + 1 短笛 = 四管。变体不归入主乐器就会误报。"""
        parts = [(p, i) for p, i in QUAD if p != "fl3"]
        parts.append(("pic2", "piccolo"))          # 2 长笛 + 2 短笛
        d = SO._orchestral_forces(self._ctx(parts))
        self.assertNotIn("长笛", " ".join(x["detail"] for x in d))

    def test_missing_required_section_is_reported(self) -> None:
        parts = [(p, i) for p, i in QUAD if i != "timpani"]
        d = SO._orchestral_forces(self._ctx(parts))
        self.assertIn("定音鼓", " ".join(x["detail"] for x in d))

    def test_generic_spec_does_not_judge_forces(self) -> None:
        """判据函数本身不看 level —— 关不关是档位的事，走 audit() 才生效。"""
        self.assertEqual(forms.get("generic").level("orchestral_forces"), "off")
        r = SO.audit(score(QUAD[:3]))
        self.assertNotIn("orchestral_forces",
                         {d["code"] for d in r["defects"]})


class MovementTonalArcTest(unittest.TestCase):
    def _ctx(self, keys: str, spec: str = "symphony"):
        heads = "# form: I(200)-II(150)-III(120)-IV(400)\n"
        if keys:
            heads += f"# movement-keys: {keys}\n"
        return ctx_for(score(QUAD, headers=heads), spec)

    def test_four_movements_in_the_same_key_is_reported(self) -> None:
        d = SO._movement_tonal_arc(self._ctx(
            "I=C major, II=C major, III=C major, IV=C major"))
        detail = " ".join(x["detail"] for x in d)
        self.assertIn("4 个乐章", detail)

    def test_more_than_max_same_key_is_reported(self) -> None:
        d = SO._movement_tonal_arc(self._ctx(
            "I=C major, II=C major, III=G minor, IV=C major"))
        self.assertIn("3 个乐章", " ".join(x["detail"] for x in d))

    def test_finale_must_return_to_the_home_key(self) -> None:
        d = SO._movement_tonal_arc(self._ctx(
            "I=C major, II=Bb major, III=G minor, IV=D major"))
        self.assertIn("终曲应回主调", " ".join(x["detail"] for x in d))

    def test_a_proper_arc_is_clean(self) -> None:
        d = SO._movement_tonal_arc(self._ctx(
            "I=C major, II=Bb major, III=G minor, IV=C major"))
        self.assertEqual(codes_of(d), set())

    def test_relative_major_and_minor_count_as_the_same_key(self) -> None:
        """C 大调与 A 小调是关系大小调，同一个五度。"""
        d = SO._movement_tonal_arc(self._ctx(
            "I=C major, II=C major, III=A minor, IV=C major"))
        self.assertIn("3 个乐章", " ".join(x["detail"] for x in d))

    def test_no_header_means_no_judgement(self) -> None:
        """没有事实的地方不下判定，也不猜。"""
        d = SO._movement_tonal_arc(self._ctx(""))
        self.assertEqual(codes_of(d), set())

    def test_unparseable_header_is_reported(self) -> None:
        d = SO._movement_tonal_arc(self._ctx("I"))
        self.assertIn("movement_tonal_arc", codes_of(d))


class MovementBalanceTest(unittest.TestCase):
    def _ctx(self, form: str):
        return ctx_for(score(QUAD, headers=f"# form: {form}\n"), "symphony")

    def test_finale_must_be_the_longest(self) -> None:
        d = SO._movement_balance(self._ctx("I(400)-II(150)-III(120)-IV(200)"))
        detail = " ".join(x["detail"] for x in d)
        self.assertIn("最长的乐章是 I", detail)

    def test_a_mahlerian_finale_is_clean(self) -> None:
        d = SO._movement_balance(self._ctx("I(200)-II(150)-III(120)-IV(400)"))
        self.assertEqual(codes_of(d), set())

    def test_single_movement_is_reported(self) -> None:
        d = SO._movement_balance(self._ctx("I(400)"))
        self.assertIn("movement_balance", codes_of(d))


class ChorusForcesTest(unittest.TestCase):
    def _ctx(self, parts, heads=None, spec="symphony-finale-choral",
             events="C5 d=1\n"):
        return ctx_for(score(parts, part_heads=heads or {}, events=events),
                       spec)

    def test_satb_with_lyrics_is_clean(self) -> None:
        heads = {pid: {} for pid, _ in SATB}
        text = score(QUAD + SATB,
                     events=bar("C5 d=1 text=Ah"),
                     part_heads=heads)
        ctx = ctx_for(text, "symphony-finale-choral")
        self.assertEqual(codes_of(SO._chorus_forces(ctx)), set())

    def test_missing_sections_is_reported(self) -> None:
        ctx = self._ctx(QUAD + SATB[:2])
        self.assertIn("人声声部 2 个", " ".join(x["detail"]
                                            for x in SO._chorus_forces(ctx)))

    def test_choir_without_lyrics_is_reported(self) -> None:
        """没有歌词的合唱声部在谱面上就是一件没人知道唱什么的乐器。"""
        ctx = self._ctx(QUAD + SATB)
        d = SO._chorus_forces(ctx)
        self.assertEqual(len(d), 4)
        self.assertIn("没有歌词", d[0]["detail"])

    def test_lyric_key_variants_all_count(self) -> None:
        for key in ("text", "lyr", "lyrics"):
            ctx = self._ctx(QUAD + SATB, events=bar(f"C5 d=1 {key}=Ah"))
            self.assertEqual(codes_of(SO._chorus_forces(ctx)), set(), key)

    def test_orchestral_spec_does_not_require_a_choir(self) -> None:
        ctx = self._ctx(QUAD, spec="symphony-sonata")
        self.assertEqual(codes_of(SO._chorus_forces(ctx)), set())


class ScaleTest(unittest.TestCase):
    def test_min_bars_narrows_the_cyclic_range(self) -> None:
        """篇幅档位必须互斥，所以交响曲不另开一档，而是用 min_bars 收窄。"""
        s = forms.get("symphony-sonata")
        self.assertEqual(s.scale, "cyclic")
        self.assertEqual(s.param("scale_in_range", "min_bars"), 400)
        self.assertEqual(forms.get("symphony").param("scale_in_range",
                                                     "min_bars"), 1600)

    def test_scale_ranges_stay_disjoint(self) -> None:
        keys = list(forms.SCALE_RANGES)
        for a, b in zip(keys, keys[1:]):
            hi = forms.SCALE_RANGES[a][1]
            lo = forms.SCALE_RANGES[b][0]
            self.assertEqual(hi + 1, lo, f"{a} 与 {b} 之间有缝或重叠")


class DensityCalibrationTest(unittest.TestCase):
    def test_calibrate_reports_quantiles(self) -> None:
        """阈值是实测出来的，函数必须真的能算。"""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a.txt"
            p.write_text(score([("fl", "flute")], events=bar(*["C5 d=1/4"] * 4)),
                         encoding="utf-8")
            r = SO.calibrate_density([p])
        self.assertEqual(r["n"], 1)
        self.assertGreater(r["median"], 0)

    def test_thresholds_are_not_the_piano_default(self) -> None:
        """钢琴档位的 1.5 对 40 个分谱形同虚设 —— 语料里最稀的一份也有 11.8。"""
        for key in ("symphony-sonata", "symphony-scherzo",
                    "symphony-finale-choral"):
            self.assertGreater(forms.get(key).param("density", "min"), 11.8)


class SemanticRoutingTest(unittest.TestCase):
    """管弦乐语义必须走 `audit_orch`，不能借用钢琴的 `audit_sem`。"""

    def test_semantic_is_the_orchestral_one(self) -> None:
        self.assertIs(SO.CHECKS["semantic"], SO._semantic)
        self.assertIs(SO.CHECKS["cross_relation"], SO._cross_relation)

    def test_harp_two_staves_is_not_a_redundant_crossstaff(self) -> None:
        """`audit_sem` 的跨谱表判据是为钢琴大谱表设计的 —— 竖琴本来就写在两行
        谱表上，`staff=bass` 会被判成「冗余的跨谱表」，语料里一报 16 万条。"""
        text = score([("hp", "harp")],
                     events=bar("C5 d=1/2 staff=treble", "C3 d=1/2 staff=bass"))
        r = SO.audit(text, spec="symphony-sonata")
        got = {d["code"] for d in r["defects"] + r["advisories"]}
        self.assertFalse({c for c in got if "crossstaff" in c},
                         f"不该出现跨谱表判据：{sorted(got)}")

    def test_orchestral_semantic_defects_still_surface(self) -> None:
        """换判据集不能变成「什么都不报」。

        低音提琴必须显式写 `# transpose:` —— 没写时实音未知，音域判据会跳过
        （这正是 `transpose_missing` 的用途）。
        """
        text = score([("cb", "contrabass")], events=bar("A0 d=1"),
                     part_heads={"cb": {"transpose": "0,0"}})
        r = SO.audit(text, spec="symphony-sonata")
        got = {d["code"] for d in r["defects"] + r["advisories"]}
        self.assertIn("semantic.instrument_range_out", got)

    def test_cross_part_relation_is_routed_as_cross_relation(self) -> None:
        text = score([("vn", "violin"), ("va", "viola")],
                     events=bar("E5 d=1"))
        heads = {"va": {}}
        text = score([("vn", "violin"), ("va", "viola")],
                     events=bar("E5 d=1")) + ""
        # vn 写 E5、va 写 E#5（同一八度），同时发声
        text = (score([("vn", "violin")], events=bar("E5 d=1"))
                + score([("va", "viola")], events=bar("E#5 d=1")))
        r = SO.audit(text, spec="symphony-sonata")
        got = {d["code"] for d in r["defects"] + r["advisories"]}
        self.assertIn("cross_relation", got)


class CoverageTest(unittest.TestCase):
    def test_every_orchestral_code_is_registered(self) -> None:
        for code in ("orchestral_forces", "movement_tonal_arc",
                     "movement_balance", "chorus_forces"):
            self.assertIn(code, forms.CHECK_CODES)
            self.assertIn(code, SO.CHECKS)

    def test_shared_checks_are_still_available(self) -> None:
        """适配不是重写：除 semantic / cross_relation 外全部原样复用。"""
        from scoreir import structure

        for code in ("density", "blueprint", "tonal_arc", "register_range",
                     "cadence", "text_phrase", "single_climax", "pedal_phrase",
                     "ornament_style", "scale_in_range", "voices_match"):
            self.assertIn(code, SO.CHECKS)
            self.assertIs(SO.CHECKS[code], structure.CHECKS[code], code)

    def test_semantic_and_cross_relation_are_deliberately_replaced(self) -> None:
        """这两条**故意**不用钢琴版 —— 见 SemanticRoutingTest。"""
        from scoreir import structure

        for code in ("semantic", "cross_relation"):
            self.assertIsNot(SO.CHECKS[code], structure.CHECKS[code], code)

    def test_movement_specs_never_enable_motif_coverage(self) -> None:
        """`motif_coverage` 取 `ctx.voices[0]` —— 管弦乐里那是长笛，不是主旋律。
        与其给它一个假的主旋律声部，不如不开。"""
        for key in ("symphony-sonata", "symphony-slow", "symphony-scherzo",
                    "symphony-finale-choral", "symphony"):
            self.assertEqual(forms.get(key).level("motif_coverage"), "off", key)


if __name__ == "__main__":
    unittest.main()
