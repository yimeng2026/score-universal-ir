"""管弦乐 MusicXML 导入的契约测试。

每条行为都有一个**能触发它**的最小 MusicXML 样本 —— 只写「正常路径」的测试
等于没测：这一层的第一版就把装饰音 XPath 写错了一层（`ornaments/*` 而不是
`notations/ornaments/*`），在 518 份语料里一个装饰音都没找到，而所有正常
样本都「通过」了。
"""

from __future__ import annotations

import unittest
from fractions import Fraction

from scoreir import engine, instruments as I
from scoreir.omr import orchestra_import as oi
from pathlib import Path

R = engine.RuleRegistry(Path("rules"))


def score(body: str, *, part_list: str = "", work: str = "") -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <work><work-title>{work or 'T'}</work-title></work>
  <part-list>{part_list}</part-list>
  {body}
</score-partwise>"""


def part(pid: str, measures: str) -> str:
    return f'<part id="{pid}">{measures}</part>'


def measure(attrs: str, notes: str, num: int = 1) -> str:
    return f'<measure number="{num}">{attrs}{notes}</measure>'


def note(pitch: str, dur: int, *, voice: str = "1", staff: int = 1,
         chord: bool = False, tie: str = "", grace: bool = False,
         rest: bool = False, ornaments: str = "") -> str:
    if rest:
        head = "<rest/>"
    else:
        step, acc, octave = pitch[0], pitch[1:-1], pitch[-1]
        alter = {"": 0, "#": 1, "b": -1, "##": 2, "bb": -2}[acc]
        head = (f"<pitch><step>{step}</step>"
                f"{f'<alter>{alter}</alter>' if alter else ''}"
                f"<octave>{octave}</octave></pitch>")
    ties = "".join(f'<tie type="{t}"/>' for t in tie.split(",") if t)
    return (f"<note>{'<grace/>' if grace else ''}{'<chord/>' if chord else ''}"
            f"{head}{ties}<duration>{dur}</duration>"
            f"<voice>{voice}</voice><staff>{staff}</staff>"
            f"{f'<notations>{ornaments}</notations>' if ornaments else ''}</note>")


ATTR = "<attributes><divisions>4</divisions><key><fifths>0</fifths></key>" \
       "<time><beats>4</beats><beat-type>4</beat-type></time>" \
       "<clef><sign>G</sign><line>2</line></clef></attributes>"


class TranspositionTest(unittest.TestCase):
    def test_transpose_is_applied_to_concert_pitch(self) -> None:
        # 降 B 单簧管：写谱 C4 → 实音 Bb3
        attrs = ATTR.replace("</attributes>",
                             "<transpose><diatonic>-1</diatonic>"
                             "<chromatic>-2</chromatic></transpose></attributes>")
        xml = score(part("P1", measure(attrs, note("C4", 16))),
                    part_list='<score-part id="P1">'
                    '<part-name>Clarinet</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertEqual(len(segs), 1)
        self.assertIn("Bb3 d=1", segs[0].text)
        self.assertIn("# transpose: -2,-1", segs[0].text)

    def test_clef_octave_change_is_applied(self) -> None:
        # 男高音用 treble-8vb：写谱 C5 → 实音 C4。**漏了这一步会整体高八度**。
        xml = score(part("P1", measure(
            ATTR.replace("<clef><sign>G</sign><line>2</line></clef>",
                         "<clef><sign>G</sign><line>2</line>"
                         "<clef-octave-change>-1</clef-octave-change></clef>"),
            note("C5", 16))), part_list='<score-part id="P1">'
            '<part-name>Tenor</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertIn("C4 d=1", segs[0].text)
        self.assertIn("# clef: treble-8vb", segs[0].text)
        # 移调与谱号八度变化合成一个量，渲染时只需要一个逆运算
        self.assertIn("# transpose: -12,-7", segs[0].text)

    def test_bass_clef_octave_change_is_supported(self) -> None:
        # 低音提琴常靠 F4 + clef-octave-change -1 表达八度，而不是 <transpose>
        xml = score(part("P1", measure(
            ATTR.replace("<clef><sign>G</sign><line>2</line></clef>",
                         "<clef><sign>F</sign><line>4</line>"
                         "<clef-octave-change>-1</clef-octave-change></clef>"),
            note("C3", 16))), part_list='<score-part id="P1">'
            '<part-name>Contrabass</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertIn("C2 d=1", segs[0].text)
        self.assertIn("# clef: bass-8vb", segs[0].text)

    def test_transposing_instrument_without_transpose_is_recorded_not_guessed(self) -> None:
        # C 调小号本来就移调为 0 —— 拿乐器表的降 B 调默认值去顶替会错。
        # 源谱**没声明**移调时不写 `# transpose:` 头：写了 `0,0` 就等于断言
        # 「实音 = 写谱」，审计会把「导出漏了」当成「C 调变体」，低音提琴写谱
        # E2 当成实音 E2，一口气报出几百条越界。
        xml = score(part("P1", measure(ATTR, note("C4", 16))),
                    part_list='<score-part id="P1">'
                              '<part-name>C Trumpet</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertIn("C4 d=1", segs[0].text, "不能偷偷移调")
        self.assertNotIn("# transpose:", segs[0].text,
                         "没声明移调就不写头 —— 实音未知，不能断言 0,0")
        self.assertTrue(any("没给移调信息" in lim for lim in segs[0].report.limits))

    def test_declared_transpose_is_written_even_when_zero(self) -> None:
        # 源谱**声明了** `<transpose><chromatic>0</chromatic>`（C 调小号 / C 调
        # 单簧管）：这时实音是已知的，必须写头，否则渲染器会退回乐器表默认值。
        attrs = ATTR.replace("</attributes>",
                             "<transpose><diatonic>0</diatonic>"
                             "<chromatic>0</chromatic></transpose></attributes>")
        xml = score(part("P1", measure(attrs, note("C4", 16))),
                    part_list='<score-part id="P1">'
                              '<part-name>C Trumpet</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertIn("# transpose: 0,0", segs[0].text)
        self.assertFalse(any("没给移调信息" in lim
                             for lim in segs[0].report.limits))


class OrnamentTest(unittest.TestCase):
    def test_ornaments_live_under_notations(self) -> None:
        xml = score(part("P1", measure(
            ATTR, note("C5", 16, ornaments="<ornaments><trill-mark/></ornaments>"))),
            part_list='<score-part id="P1">'
            '<part-name>Flute</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertIn("orn=trill", segs[0].text)

    def test_grace_note_becomes_an_ornament_on_the_next_note(self) -> None:
        xml = score(part("P1", measure(
            ATTR, note("B4", 0, grace=True) + note("C5", 16))),
            part_list='<score-part id="P1">'
            '<part-name>Flute</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertIn("C5 d=1 orn=grace:B4", segs[0].text)
        self.assertEqual(segs[0].report.graces, 1)

    def test_mordent_variants_map_to_our_vocabulary(self) -> None:
        for tag, want in (("mordent", "mordent"),
                          ("inverted-mordent", "mordent-lower"),
                          ("turn", "turn")):
            xml = score(part("P1", measure(
                ATTR, note("C5", 16, ornaments=f"<ornaments><{tag}/></ornaments>"))),
                part_list='<score-part id="P1">'
                '<part-name>Flute</part-name></score-part>')
            self.assertIn(f"orn={want}", oi.convert_orchestra(xml, min_measures=1)[0].text, tag)


class TieTest(unittest.TestCase):
    def test_tie_inside_a_measure_is_merged(self) -> None:
        xml = score(part("P1", measure(
            ATTR, note("C5", 8, tie="start") + note("C5", 8, tie="stop"))),
            part_list='<score-part id="P1">'
            '<part-name>Flute</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertIn("C5 d=1", segs[0].text)
        self.assertEqual(segs[0].text.count("C5"), 1)
        self.assertEqual(segs[0].report.ties_merged, 1)

    def test_tie_across_a_barline_is_kept_as_two_notes_and_counted(self) -> None:
        # 文本格式的事件时值不能跨小节，合并会把后面所有小节挤歪
        xml = score(part("P1",
                         measure(ATTR, note("C5", 16, tie="start"), 1) +
                         measure("", note("C5", 16, tie="stop"), 2)),
                    part_list='<score-part id="P1">'
                    '<part-name>Flute</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertEqual(segs[0].report.ties_across_bar, 1)
        self.assertTrue(any("跨小节连音线" in lim for lim in segs[0].report.limits))


class SegmentationTest(unittest.TestCase):
    def test_meter_change_splits_into_segments(self) -> None:
        attrs34 = ATTR.replace("<beats>4</beats>", "<beats>3</beats>")
        body = (measure(ATTR, note("C5", 16), 1) +
                measure("", note("C5", 16), 2) +
                measure(attrs34, note("C5", 12), 3) +
                measure("", note("C5", 12), 4))
        xml = score(part("P1", body), part_list='<score-part id="P1">'
                    '<part-name>Flute</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertEqual(len(segs), 2)
        self.assertEqual([s.time for s in segs], ["4/4", "3/4"])
        self.assertEqual([(s.start, s.end) for s in segs], [(0, 2), (2, 4)])

    def test_short_segments_are_dropped_and_counted(self) -> None:
        attrs34 = ATTR.replace("<beats>4</beats>", "<beats>3</beats>")
        body = (measure(ATTR, note("C5", 16), 1) +
                measure(attrs34, note("C5", 12), 2) +
                measure("", note("C5", 12), 3) +
                measure("", note("C5", 12), 4))
        xml = score(part("P1", body), part_list='<score-part id="P1">'
                    '<part-name>Flute</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=3)
        self.assertEqual(len(segs), 1)
        self.assertTrue(any("短于" in lim for lim in segs[0].report.limits))

    def test_key_change_splits_and_uses_the_reference_part(self) -> None:
        attrs_g = ATTR.replace("<fifths>0</fifths>", "<fifths>1</fifths>")
        body = (measure(ATTR, note("C5", 16), 1) +
                measure("", note("C5", 16), 2) +
                measure(attrs_g, note("C5", 16), 3) +
                measure("", note("C5", 16), 4))
        xml = score(part("P1", body), part_list='<score-part id="P1">'
                    '<part-name>Flute</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertEqual([s.fifths for s in segs], [0, 1])
        self.assertIn("# key: C major", segs[0].text)
        self.assertIn("# key: G major", segs[1].text)

    def test_conflicting_meters_across_parts_are_rejected(self) -> None:
        attrs34 = ATTR.replace("<beats>4</beats>", "<beats>3</beats>")
        xml = score(
            part("P1", measure(ATTR, note("C5", 16))) +
            part("P2", measure(attrs34, note("C4", 16))),
            part_list='<score-part id="P1"><part-name>Flute</part-name></score-part>'
                      '<score-part id="P2"><part-name>Oboe</part-name></score-part>')
        doc = oi.parse_orchestra(xml)
        self.assertEqual(oi.segments(doc), [], "拍号冲突必须在切段时报出来")
        self.assertIn("拍号不一致", doc.report.rejected)
        self.assertEqual(oi.convert_orchestra(xml, min_measures=1), [])


class RejectionTest(unittest.TestCase):
    def test_unsupported_clef_is_rejected_with_a_reason(self) -> None:
        attrs = ATTR.replace("<clef><sign>G</sign><line>2</line></clef>",
                             "<clef><sign>C</sign><line>1</line></clef>")
        xml = score(part("P1", measure(attrs, note("C5", 16))),
                    part_list='<score-part id="P1">'
                    '<part-name>Flute</part-name></score-part>')
        doc = oi.parse_orchestra(xml)
        self.assertIn("不支持的谱号", doc.report.rejected)

    def test_clef_octave_two_is_rejected(self) -> None:
        attrs = ATTR.replace("<clef><sign>G</sign><line>2</line></clef>",
                             "<clef><sign>G</sign><line>2</line>"
                             "<clef-octave-change>2</clef-octave-change></clef>")
        xml = score(part("P1", measure(attrs, note("C5", 16))),
                    part_list='<score-part id="P1">'
                    '<part-name>Glockenspiel</part-name></score-part>')
        doc = oi.parse_orchestra(xml)
        self.assertIn("15ma", doc.report.rejected)

    def test_too_many_unresolved_parts_rejects_the_segment(self) -> None:
        xml = score(
            part("P1", measure(ATTR, note("C5", 16))) +
            part("P2", measure(ATTR, note("C4", 16))) +
            part("P3", measure(ATTR, note("C4", 16))),
            part_list='<score-part id="P1"><part-name>Flute</part-name></score-part>'
                      '<score-part id="P2"><part-name>Zzz</part-name></score-part>'
                      '<score-part id="P3"><part-name>Yyy</part-name></score-part>')
        self.assertEqual(oi.convert_orchestra(xml, min_measures=1), [])


class HeaderTest(unittest.TestCase):
    def test_part_name_with_newline_stays_on_one_line(self) -> None:
        # 真实语料里有 'Tromba\nin' —— 直接拼进头会把一行劈成两行
        xml = score(part("P1", measure(ATTR, note("C5", 16))),
                    part_list='<score-part id="P1">'
                    '<part-name>Tromba\nin F</part-name></score-part>')
        text = oi.convert_orchestra(xml, min_measures=1)[0].text
        self.assertIn("# name: Tromba in F", text)
        for line in text.splitlines():
            self.assertFalse(line.startswith("in F"), "头值必须单行")

    def test_output_round_trips_through_the_engine(self) -> None:
        xml = score(
            part("P1", measure(ATTR, note("C5", 8) + note("E5", 8))) +
            part("P2", measure(ATTR.replace(
                "<clef><sign>G</sign><line>2</line></clef>",
                "<clef><sign>F</sign><line>4</line></clef>"), note("C3", 16))),
            part_list='<score-part id="P1"><part-name>Flute</part-name></score-part>'
                      '<score-part id="P2"><part-name>Cello</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertEqual(len(segs), 1)
        rt = engine.roundtrip(segs[0].text, "orchestra", R)
        self.assertTrue(rt["ok"], rt.get("restored", "")[:200])


class PartResolutionTest(unittest.TestCase):
    def test_two_voices_in_one_part_become_two_parts(self) -> None:
        # 我们的格式一个 part 只有一条时间线，同 part 的两个声部必须拆开
        notes = (note("C5", 8, voice="1") +
                 '<backup><duration>8</duration></backup>' +
                 note("E4", 8, voice="2"))
        xml = score(part("P1", measure(ATTR, notes)),
                    part_list='<score-part id="P1">'
                    '<part-name>Flute</part-name></score-part>')
        segs = oi.convert_orchestra(xml, min_measures=1)
        self.assertEqual(segs[0].report.voices_split, 1)
        self.assertIn("fl,flv2", segs[0].text)

    def test_ambiguous_bass_resolves_by_context(self) -> None:
        # 有合唱声部而没有低音提琴 → 男低音；否则按低音提琴
        xml = score(
            part("P1", measure(ATTR, note("C5", 16))) +
            part("P2", measure(ATTR, note("C4", 16))) +
            part("P3", measure(ATTR, note("C3", 16))),
            part_list='<score-part id="P1"><part-name>Soprano</part-name></score-part>'
                      '<score-part id="P2"><part-name>Bass</part-name></score-part>'
                      '<score-part id="P3"><part-name>Violoncello</part-name>'
                      '</score-part>')
        text = oi.convert_orchestra(xml, min_measures=1)[0].text
        self.assertIn("# instrument: bass-voice", text)

        xml2 = score(
            part("P1", measure(ATTR, note("C5", 16))) +
            part("P2", measure(ATTR, note("C3", 16))),
            part_list='<score-part id="P1"><part-name>Violin</part-name></score-part>'
                      '<score-part id="P2"><part-name>Bass</part-name></score-part>')
        text2 = oi.convert_orchestra(xml2, min_measures=1)[0].text
        self.assertIn("# instrument: contrabass", text2)

    def test_duplicate_instruments_get_distinct_ids(self) -> None:
        xml = score(
            part("P1", measure(ATTR, note("C5", 16))) +
            part("P2", measure(ATTR, note("C5", 16))),
            part_list='<score-part id="P1"><part-name>Violin</part-name></score-part>'
                      '<score-part id="P2"><part-name>Violin</part-name></score-part>')
        text = oi.convert_orchestra(xml, min_measures=1)[0].text
        self.assertIn("# parts: vn,vnv2", text)

    def test_two_staff_part_uses_staff_attribute(self) -> None:
        notes = (note("C5", 16, staff=1) +
                 '<backup><duration>16</duration></backup>' +
                 note("C3", 16, staff=2))
        attrs = ATTR.replace("</attributes>",
                             "<staves>2</staves></attributes>")
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                    '<part-name>Piano</part-name></score-part>')
        text = oi.convert_orchestra(xml, min_measures=1)[0].text
        self.assertIn("# parts: pf", text, "两行谱表应是一个 part")
        self.assertIn("C5 d=1 staff=treble", text)
        self.assertIn("C3 d=1 staff=bass", text)


class MeasureRestTest(unittest.TestCase):
    """整小节休止符：`<rest measure="yes"/>` 的 `<duration>` 不可信。

    MusicXML 允许导出器在整小节休止里写任意 duration —— PDMX 就写过 31
    （3/4 拍的小节里）。真正决定时值的是拍号。第一版直接信了 duration，
    语料里出现 15.5 拍对 3 拍的「溢出」，而 `build_oscore` 一旦遇到越界
    事件就会新开小节，**后面所有小节都错位**。
    """

    def _attrs(self, time_sig: str) -> str:
        return ATTR.replace("<beats>4</beats><beat-type>4</beat-type>", time_sig)

    def _text(self, attrs: str, measures: str) -> str:
        xml = score(part("P1", measures),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        return oi.convert_orchestra(xml, min_measures=1)[0].text

    def test_measure_rest_ignores_a_lying_duration(self) -> None:
        attrs = self._attrs("<beats>3</beats><beat-type>4</beat-type>")
        m = measure(attrs, '<note><rest measure="yes"/><duration>31</duration>'
                           '<voice>1</voice></note>')
        text = self._text(attrs, m)
        self.assertIn("R d=3/4", text)
        self.assertNotIn("31", text)

    def test_measure_rest_uses_the_declared_time_not_the_duration(self) -> None:
        # 6/8 小节里写 duration=8（divisions=4 → 2 拍）：应以 6/8 为准
        attrs = self._attrs("<beats>6</beats><beat-type>8</beat-type>")
        m = measure(attrs, '<note><rest measure="yes"/><duration>8</duration>'
                           '<voice>1</voice></note>')
        text = self._text(attrs, m)
        self.assertIn("R d=3/4", text, "6/8 整小节 = 3 个四分音符")

    def test_measure_rest_follows_a_mid_score_time_change(self) -> None:
        # 换拍号会切段，所以直接看 parse 出来的 OEvent
        first = measure(self._attrs("<beats>4</beats><beat-type>4</beat-type>"),
                        '<note><rest measure="yes"/><duration>16</duration>'
                        '<voice>1</voice></note>', num=1)
        second = measure(self._attrs("<beats>2</beats><beat-type>4</beat-type>"),
                         '<note><rest measure="yes"/><duration>16</duration>'
                         '<voice>1</voice></note>', num=2)
        xml = score(part("P1", first + second),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        doc = oi.parse_orchestra(xml)
        bars = doc.parts[0].measures
        self.assertEqual(bars[0][0].dur, Fraction(4), "4/4 整小节 = 4 拍")
        self.assertEqual(bars[1][0].dur, Fraction(2), "2/4 整小节 = 2 拍")

    def test_ordinary_rest_still_trusts_its_duration(self) -> None:
        attrs = self._attrs("<beats>4</beats><beat-type>4</beat-type>")
        m = measure(attrs, note("C5", 8) + note("", 8, rest=True))
        text = self._text(attrs, m)
        self.assertIn("C5 d=1/2", text)
        self.assertIn("R d=1/2", text, "普通休止符不能被当成整小节休止")


class OverflowTest(unittest.TestCase):
    """小节时值溢出：源谱把多个小节塞进一个 <measure>。

    文本格式的小节边界是硬的 —— `build_oscore` 一遇到越界事件就新开小节，
    后面所有小节都会错位。所以：连音符取整的微小溢出夹紧，其余整段拒收。
    """

    def _doc(self, measures: str, time_sig: str = "4/4") -> oi.ODoc:
        attrs = ATTR.replace("<beats>4</beats><beat-type>4</beat-type>", time_sig)
        xml = score(part("P1", measures),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        return oi.parse_orchestra(xml)

    def test_tiny_overflow_is_clamped_and_recorded(self) -> None:
        # divisions=640：整小节 2560。末尾多写 1 个 division 的休止符（1/640 拍），
        # 属于连音符取整的累积误差 —— 扣掉那个休止符即可，音符一个不动。
        attrs = ("<attributes><divisions>640</divisions><key><fifths>0</fifths></key>"
                 "<time><beats>4</beats><beat-type>4</beat-type></time>"
                 "<clef><sign>G</sign><line>2</line></clef></attributes>")
        notes = ("<note><pitch><step>C</step><octave>5</octave></pitch>"
                 "<duration>2560</duration><voice>1</voice></note>"
                 "<note><rest/><duration>1</duration><voice>1</voice></note>")
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        seg = oi.convert_orchestra(xml, min_measures=1)[0]
        self.assertIn("C5 d=1", seg.text)
        self.assertNotIn("1/2560", seg.text, "末尾休止符整段抵消，不输出")
        self.assertEqual(seg.report.clamped, 1)
        self.assertTrue(any("夹紧" in s for s in seg.report.limits))

    def test_clamping_shortens_a_trailing_rest_rather_than_dropping_it(self) -> None:
        # 末尾休止符比溢出量长：应缩短而不是删掉
        attrs = ("<attributes><divisions>640</divisions><key><fifths>0</fifths></key>"
                 "<time><beats>4</beats><beat-type>4</beat-type></time>"
                 "<clef><sign>G</sign><line>2</line></clef></attributes>")
        notes = ("<note><pitch><step>C</step><octave>5</octave></pitch>"
                 "<duration>1920</duration><voice>1</voice></note>"
                 "<note><rest/><duration>641</duration><voice>1</voice></note>")
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        seg = oi.convert_orchestra(xml, min_measures=1)[0]
        self.assertIn("C5 d=3/4", seg.text)
        self.assertIn("R d=1/4", seg.text, "641/640 拍扣掉 1/640 溢出后正好 1/4")

    def test_clamping_refuses_to_shorten_a_trailing_note(self) -> None:
        # 溢出量比末尾音符还长 → 不能靠删音符抵消，拒收
        attrs = ("<attributes><divisions>640</divisions><key><fifths>0</fifths></key>"
                 "<time><beats>4</beats><beat-type>4</beat-type></time>"
                 "<clef><sign>G</sign><line>2</line></clef></attributes>")
        notes = ("<note><pitch><step>C</step><octave>5</octave></pitch>"
                 "<duration>2560</duration><voice>1</voice></note>"
                 "<note><pitch><step>E</step><octave>5</octave></pitch>"
                 "<duration>2</duration><voice>1</voice></note>")
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        self.assertEqual(oi.convert_orchestra(xml, min_measures=1), [])

    def test_large_overflow_rejects_the_whole_segment(self) -> None:
        # 整小节休止 + 下一小节的 1 拍弱起塞进同一个 <measure>（贝多芬第五就这
        # 样）：多出来的是 1 拍，远超容忍度，且切分点无从推断。
        attrs = ATTR
        notes = ('<note><rest measure="yes"/><duration>16</duration>'
                 '<voice>1</voice></note>'
                 '<note><rest/><duration>4</duration><voice>1</voice></note>')
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        self.assertEqual(oi.convert_orchestra(xml, min_measures=1), [],
                         "大溢出必须整段拒收，而不是猜怎么切")

    def test_rejected_reason_names_the_part_and_bar(self) -> None:
        attrs = ATTR
        notes = ('<note><rest measure="yes"/><duration>16</duration>'
                 '<voice>1</voice></note>'
                 '<note><rest/><duration>4</duration><voice>1</voice></note>')
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        doc = oi.parse_orchestra(xml)
        seg = oi.segments(doc, min_measures=1)[0]
        text, report = oi.to_orchestra_text(doc, seg)
        self.assertEqual(text, "")
        self.assertIn("fl 第 1 小节", report.rejected)
        self.assertIn("1 拍", report.rejected)

    def test_exact_fit_is_untouched(self) -> None:
        attrs = ATTR
        notes = note("C5", 16)
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        seg = oi.convert_orchestra(xml, min_measures=1)[0]
        self.assertIn("C5 d=1", seg.text)
        self.assertEqual(seg.report.clamped, 0)


    def test_overlapping_events_in_one_voice_reject_the_segment(self) -> None:
        # 源谱用 <backup> 在同一个 voice 里写了并行声部（真实语料里就有：
        # hajime-mizoguchi-romance 的 vn 第 3 小节 onset 1 dur 2 与 onset 2 重叠）。
        # 文本格式每个 part 只有一条时间线，表达不了。
        attrs = ATTR
        notes = (note("C5", 8) + note("E5", 8) +
                 '<backup><duration>4</duration></backup>' +
                 note("G5", 8))
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Flute</part-name></score-part>')
        doc = oi.parse_orchestra(xml)
        seg = oi.segments(doc, min_measures=1)[0]
        text, report = oi.to_orchestra_text(doc, seg)
        self.assertEqual(text, "")
        self.assertIn("重叠事件", report.rejected)

    def test_two_staff_part_may_overlap_because_staff_is_expressible(self) -> None:
        # 多行谱表有 `staff=` 属性，重叠是合法的：钢琴左右手同一时刻
        attrs = ATTR.replace("</attributes>", "<staves>2</staves></attributes>")
        notes = (note("C5", 16, staff=1) +
                 '<backup><duration>16</duration></backup>' +
                 note("C3", 16, staff=2))
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Piano</part-name></score-part>')
        seg = oi.convert_orchestra(xml, min_measures=1)[0]
        self.assertIn("C5 d=1 staff=treble", seg.text)
        self.assertIn("C3 d=1 staff=bass", seg.text)


    def test_padding_rest_carries_the_staff_it_fills(self) -> None:
        # 右手只占半小节：补出来的休止符必须落在 treble 线上。合并成一条补的话
        # 那个休止符不属于任何一条线，treble 那半小节在谱面上就是空白。
        attrs = ATTR.replace("</attributes>", "<staves>2</staves></attributes>")
        notes = (note("C5", 8, staff=1) +
                 '<backup><duration>8</duration></backup>' +
                 note("C3", 16, staff=2))
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Piano</part-name></score-part>')
        seg = oi.convert_orchestra(xml, min_measures=1)[0]
        self.assertIn("C5 d=1/2 staff=treble", seg.text)
        self.assertIn("R d=1/2 staff=treble", seg.text)
        self.assertIn("C3 d=1 staff=bass", seg.text)
        self.assertEqual(seg.text.count("staff=bass"), 1)

    def test_empty_measure_pads_every_staff(self) -> None:
        attrs = ATTR.replace("</attributes>", "<staves>2</staves></attributes>")
        xml = score(part("P1", measure(attrs, note("", 16, rest=True, staff=1))),
                    part_list='<score-part id="P1">'
                              '<part-name>Piano</part-name></score-part>')
        seg = oi.convert_orchestra(xml, min_measures=1)[0]
        self.assertIn("R d=1 staff=treble", seg.text)
        self.assertIn("R d=1 staff=bass", seg.text,
                      "左手整小节休止不能因为右手有内容就被省掉")


    def test_more_than_two_staves_rejects_the_segment(self) -> None:
        # 文本格式的 `staff=` 只有 treble / bass 两个值。罗西尼《威廉·退尔》的
        # 大提琴独奏有 5 行谱表 —— 硬塞进两行会让 treble 线凭空多出 3 遍休止。
        attrs = ATTR.replace("</attributes>", "<staves>3</staves></attributes>")
        notes = (note("C5", 16, staff=1) +
                 '<backup><duration>16</duration></backup>' +
                 note("C4", 16, staff=2) +
                 '<backup><duration>16</duration></backup>' +
                 note("C3", 16, staff=3))
        xml = score(part("P1", measure(attrs, notes)),
                    part_list='<score-part id="P1">'
                              '<part-name>Piano</part-name></score-part>')
        doc = oi.parse_orchestra(xml)
        seg = oi.segments(doc, min_measures=1)[0]
        text, report = oi.to_orchestra_text(doc, seg)
        self.assertEqual(text, "")
        self.assertIn("3 行谱表", report.rejected)


class InstrumentTableTest(unittest.TestCase):
    def test_every_instrument_has_a_usable_part_id(self) -> None:
        # 导入器用 aliases[0] 当分谱 id 前缀；没有别名就会退化成整串 key
        for inst in I.INSTRUMENTS:
            self.assertTrue(inst.aliases, f"{inst.key} 没有别名，分谱 id 会很难读")
            self.assertIs(I.resolve(f"{inst.aliases[0]}1"), inst,
                          f"{inst.key} 的分谱 id {inst.aliases[0]}1 解析不回来")


if __name__ == "__main__":
    unittest.main()
