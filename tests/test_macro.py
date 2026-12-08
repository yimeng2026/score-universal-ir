"""宏指令（Macro-IR）：展开正确性、变体算子、压缩比、字面往返。"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import engine, macro

ROOT = Path(__file__).resolve().parent.parent
REG = engine.RuleRegistry(ROOT / "rules")

HEAD = """# title: 宏测试
# key: C major
# time: 4/4
"""


def bars_of(text: str, voice: str = "lh") -> int:
    """数某声部的小节数（一个声部内出现几次 |）。"""
    n, cur = 0, None
    for line in text.splitlines():
        s = line.strip()
        if s.lower().startswith("# voice:"):
            cur = s.partition(":")[2].strip().lower()
            continue
        if s == "|" and (cur is None or cur == voice):
            n += 1
    return n


class NoMacroTest(unittest.TestCase):
    def test_plain_text_is_untouched(self) -> None:
        plain = HEAD + "# voice: rh\nC5 d=1/4\nD5 d=1/4\n|\n"
        out, rep = macro.expand_text(plain)
        self.assertEqual(out, plain)
        self.assertEqual(rep.macroLines, 0)
        self.assertEqual(rep.errors, [])


class PatternTest(unittest.TestCase):
    def test_alberti_fills_requested_bars(self) -> None:
        text = HEAD + "%pattern template=alberti_bass chords=C,Am,F,G7 bars=4 voice=lh\n"
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.patterns, 1)
        self.assertEqual(rep.barsFromMacros, 4)
        self.assertEqual(bars_of(out, "lh"), 4)

    def test_pattern_notes_are_valid_pitches(self) -> None:
        text = HEAD + "%pattern template=broken_chord chords=C bars=1 voice=lh\n"
        out, _ = macro.expand_text(text, beats=4.0)
        # C 三和弦的破和弦只能用 C/E/G
        self.assertIn("C", out)
        for line in out.splitlines():
            if line.startswith("#") or line == "|":
                continue
            for token in line.split("+")[0].split():
                if token and token[0] in "ABCDEFG":
                    self.assertIn(token[0], "CEG", f"意外的音: {line}")

    def test_chords_cycle_when_fewer_than_bars(self) -> None:
        text = HEAD + "%pattern template=block_chord chords=C,G bars=4 voice=lh\n"
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.errors, [])
        self.assertEqual(bars_of(out, "lh"), 4)

    def test_unknown_template_is_reported_not_raised(self) -> None:
        text = HEAD + "%pattern template=nonsense bars=1 voice=lh\n"
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertTrue(rep.errors)
        self.assertIn("未知织体模板", rep.errors[0])

    def test_voice_parameter_targets_the_right_block(self) -> None:
        # voice=lh 必须写进左手：不认这个参数会让左手整段伴奏静默消失
        text = (HEAD + "# voice: rh\nC5 d=1\n|\n"
                + "%pattern template=alberti_bass chords=C bars=2 voice=lh\n")
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.errors, [])
        self.assertEqual(bars_of(out, "rh"), 1, "右手原有小节被改动")
        self.assertEqual(bars_of(out, "lh"), 2, "左手没拿到宏展开的小节")

    def test_macro_inherits_voice_marker(self) -> None:
        text = HEAD + "# voice: lh\n%pattern template=block_chord chords=C bars=1\n"
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.errors, [])
        self.assertEqual(bars_of(out, "lh"), 1)

    def test_all_templates_produce_output(self) -> None:
        for tpl in macro.PATTERNS:
            text = HEAD + f"%pattern template={tpl} chords=C bars=1 voice=lh\n"
            out, rep = macro.expand_text(text, beats=4.0)
            self.assertEqual(rep.errors, [], f"{tpl} 展开失败")
            self.assertGreater(bars_of(out, "lh"), 0, f"{tpl} 没产出小节")

    def test_long_note_split_across_barline_is_tied(self) -> None:
        # 3/4 拍里写 4 拍长音：必须拆成两段，且 tie 打在前一段（连到下一个小节）
        text = (HEAD.replace("4/4", "3/4")
                + "%motif id=long notes=C5:4\n"
                + "%motif_ref motif=long voice=rh\n")
        out, rep = macro.expand_text(text, beats=3.0)
        self.assertEqual(rep.errors, [])
        self.assertEqual(bars_of(out, "rh"), 2)   # 3 拍 + 1 拍
        body = [ln for ln in out.splitlines() if ln.startswith("C5")]
        self.assertIn("tie=1", body[0], "tie 应该打在被连接的前一段上")
        self.assertNotIn("tie=1", body[1])


class MotifTest(unittest.TestCase):
    def test_motif_ref_emits_notes(self) -> None:
        text = (HEAD
                + "%motif id=m1 notes=C5:1,E5:1,G5:2 voice=rh\n"
                + "%motif_ref motif=m1 voice=rh\n")
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.motifs, 1)
        self.assertEqual(rep.refs, 1)
        self.assertIn("C5", out)
        self.assertIn("G5", out)

    def test_transpose_shifts_every_note(self) -> None:
        text = (HEAD
                + "%motif id=m1 notes=C5:1,E5:1,G5:2\n"
                + "%motif_ref motif=m1 transpose=2 voice=rh\n")
        out, _ = macro.expand_text(text, beats=4.0)
        for name in ("D5", "F#5", "A5"):
            self.assertIn(name, out, f"上行大二度后缺 {name}")

    def test_retrograde_reverses_order(self) -> None:
        text = (HEAD
                + "%motif id=m1 notes=C5:1,D5:1,E5:2\n"
                + "%motif_ref motif=m1 variation=retrograde voice=rh\n")
        out, _ = macro.expand_text(text, beats=4.0)
        body = [ln.split()[0] for ln in out.splitlines()
                if ln and ln[0] in "ABCDEFG"]
        self.assertEqual(body[0], "E5")
        self.assertEqual(body[-1], "C5")

    def test_inversion_mirrors_around_first_note(self) -> None:
        text = (HEAD
                + "%motif id=m1 notes=C5:1,E5:1,G5:2\n"
                + "%motif_ref motif=m1 variation=inversion voice=rh\n")
        out, _ = macro.expand_text(text, beats=4.0)
        # 以 C5 为轴：E5(上行大三度) → Ab4(下行大三度)
        self.assertIn("G#4", out.replace("Ab4", "G#4"))

    def test_diminution_halves_durations(self) -> None:
        text = (HEAD + "%motif id=m1 notes=C5:2\n"
                + "%motif_ref motif=m1 variation=diminution voice=rh\n")
        out, _ = macro.expand_text(text, beats=4.0)
        self.assertIn("d=1/4", out)

    def test_augmentation_doubles_durations(self) -> None:
        text = (HEAD + "%motif id=m1 notes=C5:1\n"
                + "%motif_ref motif=m1 variation=augmentation voice=rh\n")
        out, _ = macro.expand_text(text, beats=4.0)
        self.assertIn("d=1/2", out)

    def test_sequence_steps_up_each_repeat(self) -> None:
        text = (HEAD + "%motif id=m1 notes=C5:1,E5:1,G5:2\n"
                + "%motif_ref motif=m1 variation=sequence times=3 voice=rh\n")
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.errors, [])
        for name in ("C5", "D5", "E5"):
            self.assertIn(name, out)

    def test_ornament_adds_grace_note(self) -> None:
        text = (HEAD + "%motif id=m1 notes=C5:2\n"
                + "%motif_ref motif=m1 variation=ornament voice=rh\n")
        out, _ = macro.expand_text(text, beats=4.0)
        self.assertIn("D5", out)   # 上邻音装饰

    def test_undefined_motif_is_reported(self) -> None:
        text = HEAD + "%motif_ref motif=ghost voice=rh\n"
        _, rep = macro.expand_text(text, beats=4.0)
        self.assertTrue(any("未定义" in e for e in rep.errors))


class RepeatTest(unittest.TestCase):
    def test_repeat_duplicates_region(self) -> None:
        text = (HEAD + "# voice: rh\nC5 d=1\n|\nD5 d=1\n|\n"
                + "%repeat bars=1-1 times=3 voice=rh\n")
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.repeats, 1)
        self.assertEqual(bars_of(out, "rh"), 4)   # 2 原有 + 2 复制

    def test_repeat_out_of_range_is_reported(self) -> None:
        text = HEAD + "# voice: rh\nC5 d=1\n|\n%repeat bars=1-5 times=2 voice=rh\n"
        _, rep = macro.expand_text(text, beats=4.0)
        self.assertTrue(any("超出" in e for e in rep.errors))

    def test_repeat_all_voices(self) -> None:
        text = (HEAD + "# voice: rh\nC5 d=1\n|\n# voice: lh\nC3 d=1\n|\n"
                + "%repeat bars=1-1 times=2 voice=all\n")
        out, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.errors, [])
        self.assertEqual(bars_of(out, "rh"), 2)
        self.assertEqual(bars_of(out, "lh"), 2)


class UnknownMacroTest(unittest.TestCase):
    def test_unknown_directive_is_reported(self) -> None:
        _, rep = macro.expand_text(HEAD + "%modulate target=G\n", beats=4.0)
        self.assertTrue(any("未知宏指令" in e for e in rep.errors))


class CompressionTest(unittest.TestCase):
    def test_compression_is_meaningful(self) -> None:
        # 16 小节阿尔贝蒂：逐音符写是 128 行，宏只要 1 行
        text = HEAD + "%pattern template=alberti_bass chords=C,Am,F,G bars=16 voice=lh\n"
        _, rep = macro.expand_text(text, beats=4.0)
        self.assertEqual(rep.barsFromMacros, 16)
        self.assertGreater(rep.tokensBefore, 200)
        self.assertGreater(rep.compression, 3.0)

    def test_report_serializes(self) -> None:
        _, rep = macro.expand_text(HEAD + "%pattern chords=C bars=1 voice=lh\n")
        d = rep.to_dict()
        for key in ("macroLines", "compression", "errors", "expandedEventLines"):
            self.assertIn(key, d)


class LiteralRoundtripTest(unittest.TestCase):
    def test_macro_lines_survive_compile_and_decompile(self) -> None:
        src = HEAD + "%pattern template=alberti_bass chords=C,Am bars=2 voice=lh\n"
        b = engine.compile_score(src, "piano", REG)
        self.assertEqual(engine.decompile(b, REG).rstrip("\n"), src.rstrip("\n"))

    def test_macro_nodes_keep_their_kind(self) -> None:
        src = HEAD + "%motif id=m1 notes=C5:1\n%motif_ref motif=m1 voice=rh\n"
        b = engine.compile_score(src, "piano", REG)
        kinds = [n.type for n in b.nodes if n.analysis.get("_macro")]
        self.assertEqual(kinds, ["motif", "motif_ref"])

    def test_expanded_text_roundtrips(self) -> None:
        src = HEAD + "%pattern template=broken_chord chords=C,G bars=2 voice=lh\n"
        expanded, rep = macro.expand_text(src, beats=4.0)
        self.assertEqual(rep.errors, [])
        b = engine.compile_score(expanded, "piano", REG)
        self.assertEqual(engine.decompile(b, REG).rstrip("\n"), expanded.rstrip("\n"))


if __name__ == "__main__":
    unittest.main()
