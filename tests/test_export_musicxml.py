"""MusicXML 导出器的判据必须证明「会报」且「不静默降级」。

导出器最危险的失败模式不是报错，而是**悄悄写出一份看起来合法的错谱**：
打谱软件能打开、能播放，只是移调反了或者时值被取整了。所以这里测的重点是
往返一致性，而不是「XML 格式对不对」。
"""

from __future__ import annotations

import unittest
from fractions import Fraction
from pathlib import Path
import tempfile

from scoreir import audit_orch, export_musicxml as X
from scoreir.omr import orchestra_import as oi


def score(text: str) -> audit_orch.OScoreDoc:
    return audit_orch.parse(text)


MINI = """# title: t
# key: C major
# time: 4/4
# parts: fl,cl
# part: fl
# instrument: flute
# clef: treble
C5 d=1
D5 d=1
E5 d=1
F5 d=1
|
G5 d=4
|
# part: cl
# instrument: clarinet
# clef: treble
C5 d=2
R d=2
|
E5 d=4
|
"""


class TestRoundTrip(unittest.TestCase):
    def test_export_reimports(self):
        """导出的 XML 必须能被本项目自己的导入器吃回去。"""
        doc = score(MINI)
        res = X.export(doc, transposed=False)
        self.assertEqual(res.errors, [])
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a.musicxml"
            p.write_text(res.xml, encoding="utf-8")
            back = oi.parse_orchestra(p)
        self.assertEqual(back.report.rejected, "")
        self.assertEqual(len(back.parts), 2)

    def test_bars_and_notes_survive(self):
        doc = score(MINI)
        res = X.export(doc, transposed=False)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a.musicxml"
            p.write_text(res.xml, encoding="utf-8")
            segs = oi.convert_orchestra(p, min_measures=1)
        self.assertTrue(segs)
        seg = segs[0]
        self.assertEqual(seg.report.notes, sum(1 for pt in doc.parts for e in pt.notes()
                                               for _ in e.pitches))

    def test_real_corpus_sample(self):
        """拿真实语料跑一遍 —— 手写的小样测不出导入器的怪癖。"""
        import glob
        files = sorted(glob.glob("D:/score-corpus-raw/imported/*/*.txt"))
        if not files:
            self.skipTest("语料不在本机")
        for f in files[:8]:
            doc = audit_orch.parse(Path(f).read_text(encoding="utf-8"))
            res = X.export(doc, transposed=False)
            self.assertEqual(res.errors, [], f)


class TestTransposition(unittest.TestCase):
    def test_score_is_concert_pitch(self):
        """总谱一律实音，不写 <transpose>。"""
        doc = score(MINI)
        res = X.export(doc, transposed=False)
        self.assertNotIn("<transpose>", res.xml)

    def test_part_has_transpose_element(self):
        doc = score(MINI)
        res = X.export(doc, transposed=True, part_ids=["cl"])
        self.assertIn("<transpose>", res.xml)
        # 降 B 调单簧管：写谱音 + (-2 半音) = 实音
        self.assertIn("<chromatic>-2</chromatic>", res.xml)

    def test_written_pitch_roundtrips_to_concert(self):
        """分谱写谱音按 <transpose> 回算，必须回到总谱实音。

        这是导出器唯一真正要保证的事 —— 分谱发下去之后乐手吹出来的音。
        """
        doc = score(MINI)
        res = X.export(doc, transposed=True, part_ids=["cl"])
        import xml.etree.ElementTree as ET
        root = ET.fromstring(res.xml)
        part = root.find("part[@id='cl']")
        self.assertIsNotNone(part)
        semi = int(part.find(".//transpose/chromatic").text)
        divs = int(part.find(".//divisions").text)
        for note in part.iter("note"):
            p = note.find("pitch")
            if p is None:
                continue
            step = p.find("step").text
            alter_el = p.find("alter")
            alter = int(alter_el.text) if alter_el is not None else 0
            octave = int(p.find("octave").text)
            from scoreir import instruments as I
            written = I.name_to_midi(f"{step}{'#' if alter > 0 else 'b' if alter < 0 else ''}{octave}")
            self.assertIsNotNone(written)
            # 写谱音 + chromatic = 实音
            sounding = written + semi
            # 原谱 cl 的实音是 C5 / E5
            self.assertIn(sounding, {I.name_to_midi("C5"), I.name_to_midi("E5")})
        self.assertGreater(divs, 0)

    def test_concert_part_unchanged(self):
        """不移调的乐器，分谱与总谱的音高必须一模一样。"""
        doc = score(MINI)
        a = X.export(doc, transposed=False, part_ids=["fl"]).xml
        b = X.export(doc, transposed=True, part_ids=["fl"]).xml
        self.assertNotIn("<transpose>", b)
        import re
        pa = re.findall(r"<step>(\w)</step>", a)
        pb = re.findall(r"<step>(\w)</step>", b)
        self.assertEqual(pa, pb)


class TestNoSilentDegradation(unittest.TestCase):
    def test_odd_duration_is_representable_not_rounded(self):
        """1/7 拍：divisions 自适应成 7 之后能精确表示，不该被取整成 0。"""
        doc = score(MINI)
        doc.parts[0].events[0].dur = Fraction(1, 7)
        res = X.export(doc, transposed=False)
        self.assertEqual(res.errors, [])
        self.assertIn("<divisions>7</divisions>", res.xml)
        self.assertIn("<duration>1</duration>", res.xml)

    def test_absurd_duration_reported_not_rounded(self):
        """分母大到超过 divisions 上限时报错，不许悄悄取整。

        悄悄取整的谱面在打谱软件里能打开、能播放，只是时值全错 —— 比报错坏。
        """
        doc = score(MINI)
        doc.parts[0].events[0].dur = Fraction(1, 200_000)
        res = X.export(doc, transposed=False)
        self.assertTrue(res.errors, "超限时值必须报错")
        self.assertFalse(res.ok)

    def test_unknown_clef_reported(self):
        doc = score(MINI)
        doc.parts[0].headers["clef"] = "soprano-8va"
        res = X.export(doc, transposed=False)
        self.assertTrue(any("谱号" in e for e in res.errors), res.errors)

    def test_missing_part_reported(self):
        doc = score(MINI)
        res = X.export(doc, transposed=False, part_ids=["nope"])
        self.assertTrue(any("不存在" in e for e in res.errors), res.errors)

    def test_bad_pitch_reported(self):
        doc = score(MINI)
        doc.parts[0].events[0].pitches = ["H4"]
        res = X.export(doc, transposed=False)
        self.assertTrue(res.errors)

    def test_divisions_adapts(self):
        """1/64 拍在固定 divisions=480 下是 7.5 tick —— 必须自适应。"""
        doc = score(MINI)
        doc.parts[0].events[0].dur = Fraction(1, 64)
        res = X.export(doc, transposed=False)
        self.assertEqual(res.errors, [])
        self.assertIn("<divisions>64</divisions>", res.xml)

    def test_tuplet_gets_time_modification(self):
        """三连音必须写 <time-modification>，否则打谱软件会显示成三个普通音。"""
        doc = score(MINI)
        doc.parts[0].events[0].dur = Fraction(1, 3)
        res = X.export(doc, transposed=False)
        self.assertEqual(res.errors, [])
        self.assertIn("<time-modification>", res.xml)

    def test_dotted_note(self):
        doc = score(MINI)
        doc.parts[0].events[0].dur = Fraction(3, 2)
        res = X.export(doc, transposed=False)
        self.assertEqual(res.errors, [])
        self.assertIn("<dot/>", res.xml)


class TestEmptyBars(unittest.TestCase):
    def test_empty_bar_is_written(self):
        """空小节必须写整小节休止 —— 跳过会让后面所有小节号错位。"""
        doc = score(MINI)
        doc.parts[1].events = [e for e in doc.parts[1].events if e.measure == 0]
        doc.parts[1].bars = 2
        res = X.export(doc, transposed=False, part_ids=["cl"])
        self.assertIn('measure="yes"', res.xml)
        self.assertIn('<measure number="2">', res.xml)


class TestChorus(unittest.TestCase):
    def test_lyric_exported(self):
        """合唱终曲是硬要求，歌词必须进 XML，否则分谱没法唱。"""
        text = MINI.replace("C5 d=1\nD5", "C5 d=1 lyric=啊 syll=begin\nD5")
        doc = score(text)
        res = X.export(doc, transposed=False, part_ids=["fl"])
        self.assertIn("<lyric>", res.xml)
        self.assertIn("啊", res.xml)
        self.assertIn("<syllabic>begin</syllabic>", res.xml)


class TestPartList(unittest.TestCase):
    def test_part_names_from_instrument_table(self):
        doc = score(MINI)
        res = X.export(doc, transposed=False)
        self.assertIn("长笛", res.xml)          # 乐器表里的中文名
        self.assertIn("单簧管", res.xml)

    def test_title_and_composer(self):
        doc = score(MINI)
        res = X.export(doc, transposed=False, title="T", composer="C")
        self.assertIn("<work-title>T</work-title>", res.xml)
        self.assertIn("<creator type=\"composer\">C</creator>", res.xml)


if __name__ == "__main__":
    unittest.main()
