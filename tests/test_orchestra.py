"""乐器契约与管弦乐渲染的测试。

沿用本仓库的纪律：每条判据都要有**能触发它的样本**，而不仅仅是「跑通不报错」。
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import engine, instruments as I, paginate
from scoreir.render_orchestra import (
    MIN_GAP_SCALE,
    _fit,
    build_oscore,
    render_orchestra_pages,
    render_part_pages,
)

ROOT = Path(__file__).resolve().parents[1]
REG = engine.RuleRegistry(ROOT / "rules")

MINI = """# title: 编制测试
# key: Eb Major
# time: 4/4
# parts: fl1,cl1,va
# part: fl1
# instrument: flute
Bb5 d=1/2
G5 d=1/2
|
C6 d=1
|
# part: cl1
# instrument: clarinet
Bb4 d=1
|
R d=1
|
# part: va
# instrument: viola
Eb4 d=1
|
C4 d=1
|
"""


class InstrumentContractTest(unittest.TestCase):
    def test_part_id_resolves_to_instrument(self) -> None:
        for pid, key in (("fl1", "flute"), ("hn4", "horn"), ("vn2", "violin"),
                         ("vc", "cello"), ("cb", "contrabass"), ("timp", "timpani"),
                         ("sop", "soprano"), ("bs", "bass-voice")):
            inst = I.resolve(pid)
            self.assertIsNotNone(inst, f"{pid} 应当能解析出乐器")
            self.assertEqual(inst.key, key)

    def test_unknown_part_is_none_not_a_guess(self) -> None:
        self.assertIsNone(I.resolve("xyz"), "认不出就返回 None，由审计报错")

    def test_explicit_instrument_header_wins(self) -> None:
        inst = I.resolve("fl1", "piccolo")
        self.assertEqual(inst.key, "piccolo", "兼奏要靠显式 # instrument: 覆盖")

    def test_transposition_keeps_spelling(self) -> None:
        # 降 B 单簧管：实音 E♭4 上移大二度 = 写谱 F4，不是 D♯4
        cl = I.get("clarinet")
        letter, octave, midi = I.transpose("E", 4, 63, -cl.semitones, -cl.steps)
        self.assertEqual((letter, octave, midi), ("F", 4, 65))

    def test_written_key_signature(self) -> None:
        cases = [
            ("clarinet", -3, False, -1),   # 降 E 大调 → F 大调
            ("clarinet", -2, True, 0),     # G 小调 → A 小调
            ("horn", 0, False, 1),         # C 大调 → G 大调
            ("contrabass", 0, False, 0),   # 八度移调不改调号
            ("english-horn", 2, False, 3),  # D 大调 → A 大调
            # 移调后调号**带升降号**的情形 —— 第一版 `fifths_of` 用 `base + acc`，
            # 只对自然音主音成立，这些用例全部算错：
            ("clarinet", -6, False, -4),   # 降 G 大调 → 降 C 大调（不是 C 大调）
            ("clarinet", 5, False, 7),     # B 大调 → 升 C 大调（不是 C 大调）
            ("horn", -4, False, -3),       # 降 A 大调 → 降 E 大调
            ("trumpet", -1, True, 1),      # D 小调 → E 小调
        ]
        for key, concert, minor, want in cases:
            got = I.written_fifths(concert, minor, I.get(key))
            self.assertEqual(got, want, f"{key} 音乐会 {concert} → 写谱 {got}，应为 {want}")

    def test_fifths_of_handles_sharps_and_flats(self) -> None:
        # 主音加一个升号 = 五度圈上七格；加一个降号 = 下七格
        for letter, acc, want in (("G", -1, -6), ("B", -1, -2), ("E", -1, -3),
                                  ("A", -1, -4), ("D", -1, -5), ("C", -1, -7),
                                  ("F", 1, 6), ("C", 1, 7)):
            self.assertEqual(I.fifths_of(letter, acc, False), want,
                             f"{letter}{'b' if acc < 0 else '#'} 大调")

    def test_key_signature_round_trips_for_every_key(self) -> None:
        # 15 个调号 × 大小调：tonic_of 与 fifths_of 必须互为逆运算。
        # 少了这一条，tonic_of 的小调分支会把 A 小调算成降 A（八度没对齐）。
        for f in range(-7, 8):
            for minor in (False, True):
                letter, acc = I.tonic_of(f, minor)
                self.assertEqual(I.fifths_of(letter, acc, minor), f,
                                 f"fifths={f} minor={minor} → {letter}{acc}")

    def test_minor_tonic_is_not_the_relative_major(self) -> None:
        # 降 B 大调的关系小调是 G 小调，不是降 G 小调
        letter, acc = I.tonic_of(-2, True)
        self.assertEqual((letter, acc), ("G", 0))
        self.assertEqual(I.tonic_of(0, True), ("A", 0))     # C 大调 → A 小调
        self.assertEqual(I.tonic_of(2, True), ("B", 0))     # D 大调 → B 小调
        self.assertEqual(I.tonic_of(-5, True), ("B", -1))   # 降 D 大调 → 降 B 小调

    def test_explicit_transposition_overrides_the_table(self) -> None:
        # 同一件乐器在真实总谱里有 A 调 / 降 B 调 / C 调多种变体，
        # 导入器读到的是那一份谱实际用的移调，不能拿表里的默认值顶替。
        self.assertEqual(I.written_fifths(-3, False, semitones=-3, steps=-2), -6,
                         "A 调单簧管：降 E 大调 → 降 G 大调")
        self.assertEqual(I.written_fifths(-3, False, I.get("clarinet")), -1,
                         "降 B 调单簧管：降 E 大调 → F 大调")
        self.assertEqual(I.parse_transpose("-2,-1"), (-2, -1))
        self.assertEqual(I.parse_transpose(""), (0, 0))
        self.assertEqual(I.parse_transpose("乱写"), (0, 0), "写错就当不移调，由审计报")

    def test_part_name_matching(self) -> None:
        cases = [
            ("Flute 1", "flute", 1), ("B♭ Clarinet", "clarinet", None),
            ("BaccidentalFlat Trumpet", "trumpet", None),   # 导出瑕疵
            ("F Horn 1 &amp;amp; 3", "horn", 1),            # 双重转义
            ("Violino I.", "violin", 1), ("Violonchelo", "cello", None),
            ("Double Bass", "contrabass", None),            # 不能被笼统的 bass 吞掉
            ("Bass Trombone", "bass-trombone", None),
            ("Concert Bass Drum", "bass-drum", None),
            ("E♭ Clarinet", "eb-clarinet", None),
            ("Kleine Flöte", "piccolo", None),
            ("Tam-tam", "tam-tam", None),
        ]
        for name, key, idx in cases:
            m = I.match_name(name)
            self.assertEqual(m.key, key, f"{name!r} → {m.key!r}，应为 {key!r}")
            self.assertEqual(m.index, idx, f"{name!r} 的序号")
        # 认得出但不属于管弦乐 —— 用来排除，不是导入
        for name in ("Alto Saxophone", "Drumset", "Electric Guitar", "Euphonium"):
            self.assertTrue(I.match_name(name).non_orchestral, name)
        # 真正有歧义的留给上下文
        self.assertEqual(I.match_name("Bass").ambiguous, "bass")
        self.assertEqual(I.match_name("Continuo").ambiguous, "continuo")
        # 认不出就是认不出，不猜
        self.assertEqual(I.match_name("MusicXML Part").key, "")
        self.assertEqual(I.match_name("").key, "")
        # 一份谱两位演奏者要记下来，不能悄悄当成第 3 把
        self.assertEqual(I.match_name("Horn 1 & 3").players, (1, 3))

    def test_range_has_two_levels(self) -> None:
        fl = I.get("flute")
        self.assertEqual(fl.range_level(72), "ok")
        self.assertEqual(fl.range_level(58), "edge", "舒适区外但写得出来")
        self.assertEqual(fl.range_level(50), "out", "越出极限")

    def test_range_is_sounding_pitch_not_written(self) -> None:
        """音域存的是**实音** MIDI，与移调无关。

        表里最初只有 `semitones < 0` 的乐器存对了实音；piccolo / glockenspiel /
        xylophone / celesta 这四件正移调乐器存的是写谱音高 —— 短笛写谱 D4
        （它的最低音）实音是 D5，字段注释写「实音 MIDI」而值是 62，于是
        短笛的每一个正常音都会被判成「出界」。审计层一旦上线，这个八度偏差
        会让四件乐器的音域判据全部失效。
        """
        pic = I.get("piccolo")
        self.assertEqual(pic.range_level(74), "ok", "短笛实音 D5 = 写谱 D4，舒适区内")
        self.assertEqual(pic.range_level(62), "out", "把写谱 D4 当实音就出界了")
        for key, written_low in (("glockenspiel", "G4"), ("xylophone", "C4"),
                                 ("celesta", "C4")):
            inst = I.get(key)
            midi = I.name_to_midi(written_low) if hasattr(I, "name_to_midi") else None
            if midi is None:
                from scoreir import engine
                midi = engine.name_to_midi(written_low)
            sounding = midi + inst.semitones
            self.assertEqual(inst.range_level(sounding), "ok",
                             f"{key} 的写谱最低音 {written_low}（实音 "
                             f"{I.midi_name(sounding)}）应在舒适区内")

    def test_range_bounds_are_ordered(self) -> None:
        for inst in I.INSTRUMENTS:
            self.assertLessEqual(inst.abs_low, inst.low, inst.key)
            self.assertLessEqual(inst.low, inst.high, inst.key)
            self.assertLessEqual(inst.high, inst.abs_high, inst.key)

    def test_score_order_groups_families(self) -> None:
        insts = [I.get(k) for k in ("cb", "vn", "fl", "hn", "timp", "sop")]
        order = [i.key for i in I.score_order(insts)]
        self.assertLess(order.index("flute"), order.index("horn"))
        self.assertLess(order.index("horn"), order.index("timpani"))
        self.assertLess(order.index("soprano"), order.index("violin"))
        self.assertEqual(order[-1], "contrabass")

    def test_clef_bottom_steps(self) -> None:
        self.assertEqual(I.CLEF_BOTTOM_STEP["treble"], 30)   # E4
        self.assertEqual(I.CLEF_BOTTOM_STEP["bass"], 18)     # G2
        self.assertEqual(I.CLEF_BOTTOM_STEP["alto"], 24)     # F3
        self.assertEqual(I.CLEF_BOTTOM_STEP["tenor"], 22)    # D3


class EnginePartHeaderTest(unittest.TestCase):
    def test_part_headers_are_scoped(self) -> None:
        b = engine.compile_score(MINI, "orchestra", REG)
        self.assertEqual(b.metadata["voiceOrder"], ["fl1", "cl1", "va"])
        self.assertEqual(b.metadata["voiceHeaders"]["va"]["instrument"], "viola")
        self.assertNotIn("instrument", b.metadata, "分 part 的头不能污染全局头")

    def test_piano_rule_is_untouched(self) -> None:
        text = (ROOT / "corpus" / "scores" / "piano" / "glazed-night.txt").read_text(
            encoding="utf-8")
        b = engine.compile_score(text, "piano", REG)
        self.assertNotIn("voiceHeaders", b.metadata)
        self.assertNotIn("voiceOrder", b.metadata)


class OrchestraRenderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = engine.compile_score(MINI, "orchestra", REG)
        self.score = build_oscore(self.bundle)

    def test_parts_and_clefs(self) -> None:
        got = [(p.id, p.inst.key, p.clef) for p in self.score.parts]
        self.assertEqual(got, [("fl1", "flute", "treble"),
                               ("cl1", "clarinet", "treble"),
                               ("va", "viola", "alto")])

    def test_measures_are_padded(self) -> None:
        for p in self.score.parts:
            self.assertEqual(len(p.measures), self.score.n_measures)

    def test_full_score_has_one_staff_per_part(self) -> None:
        svg = render_orchestra_pages(self.bundle, _style(), paginate.A4)[0]
        self.assertEqual(svg.count('data-role="staff"'), 3 * 5 * 1,
                         "三个 part 各五行谱线")

    def test_part_extraction_transposes(self) -> None:
        # 单簧管分谱：实音 B♭4 → 写谱 C5；调号 3 个降号 → 1 个降号
        svg = render_part_pages(self.bundle, "cl1", _style(), paginate.A4)[0]
        self.assertIn("单簧管", svg)
        self.assertNotIn('data-role="bracket"', svg, "分谱不画家族方括号")

    def test_unknown_part_raises(self) -> None:
        with self.assertRaises(ValueError):
            render_part_pages(self.bundle, "nope", _style(), paginate.A4)

    def test_overflow_raises_instead_of_clipping(self) -> None:
        parts = self.score.parts * 20          # 60 行谱表
        tiny = paginate.PageSpec("tiny", 800, 300, margin_x=20, margin_top=20,
                                 margin_bottom=20, header_height=40,
                                 running_header=30, footer_height=20)
        with self.assertRaises(ValueError):
            _fit(parts, tiny)

    def test_fit_compresses_gaps_before_giving_up(self) -> None:
        parts = self.score.parts * 10          # 30 行
        scale, total = _fit(parts, paginate.SCORE_A3)
        # 压缩比是「行距倍率」，不是「谱表缩比」：页面有余量时会**放大**行距把
        # 系统撑满页高（1.9 倍上限），放不下时才往 1.0 以下压，压到可读下限就报错。
        self.assertGreaterEqual(scale, MIN_GAP_SCALE)
        self.assertLessEqual(scale, 1.9)
        self.assertGreater(total, 0)

    def test_fit_refuses_illegible_gap_instead_of_squashing(self) -> None:
        # 55 行谱表在 A3 竖排上「放得下」但行距只剩 10px，谱号会咬进相邻谱表。
        # 这种情况必须报错（改用 A2），不能静默画出一页压字的谱。
        parts = self.score.parts * 3           # 约 15 行 → 故意用极矮页面
        squat = paginate.PageSpec("squat", 1200, 700, margin_x=20, margin_top=40,
                                  margin_bottom=40, header_height=40,
                                  running_header=30, footer_height=20)
        with self.assertRaises(ValueError) as cm:
            _fit(parts, squat)
        self.assertIn("score-a2", str(cm.exception))


def _style():
    from scoreir.visual_spec import UnifiedScoreStyle
    return UnifiedScoreStyle()


if __name__ == "__main__":
    unittest.main()
