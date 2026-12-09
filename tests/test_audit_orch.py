"""管弦乐语义审计的契约测试。

**每条判据都有一个能触发它的最小样本。** 只写「正常谱」的测试等于没测：
`audit_sem` 的第一版就把装饰音 XPath 写错了一层，在 518 份语料里一个装饰音都
没找到，而所有正常样本都「通过」了。

所以这里的每个测试都在问同一件事：**这条判据真的能报出来吗？**
"""

from __future__ import annotations

import unittest
import unittest.mock

from scoreir import audit_orch as A
from scoreir import instruments as I


def score(*parts: str, headers: str = "") -> str:
    return f"{headers}{''.join(parts)}"


def part(pid: str, inst: str, *, clef: str = "", transpose: str = "",
         notes: str = "", unpitched: bool = False) -> str:
    head = [f"# part: {pid}", f"# instrument: {inst}"]
    if clef:
        head.append(f"# clef: {clef}")
    if transpose:
        head.append(f"# transpose: {transpose}")
    if unpitched:
        head.append("# unpitched: 1")
    return "\n".join(head) + "\n" + notes


def bar(*events: str) -> str:
    return "".join(f"{e}\n" for e in events) + "|\n"


def rep(text: str, **kw) -> dict:
    return A.audit(text, **kw)


def codes(report: dict) -> set[str]:
    return {d["code"] for d in report["defects"]}


class ParserTest(unittest.TestCase):
    def test_part_headers_do_not_leak_across_parts(self) -> None:
        """每个 part 有自己的谱头 —— 塞进全局字典会让第二个覆盖第一个。"""
        doc = A.parse(score(
            part("fl", "flute", clef="treble", notes=bar("C5 d=1")),
            part("vc", "cello", clef="bass", notes=bar("C3 d=1")),
        ))
        self.assertEqual([p.id for p in doc.parts], ["fl", "vc"])
        self.assertEqual(doc.parts[0].clef, "treble")
        self.assertEqual(doc.parts[1].clef, "bass")

    def test_global_headers_stay_global(self) -> None:
        doc = A.parse(score(
            part("fl", "flute", notes=bar("C5 d=1")),
            headers="# title: T\n# time: 3/4\n"))
        self.assertEqual(doc.headers.get("time"), "3/4")
        self.assertNotIn("time", doc.parts[0].headers)

    def test_chord_is_one_event(self) -> None:
        doc = A.parse(score(part("vn", "violin", notes=bar("C5+E5+G5 d=1"))))
        evs = doc.parts[0].notes()
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0].pitches, ["C5", "E5", "G5"])

    def test_double_accidentals_parse(self) -> None:
        """移调后重升降号是常规写法，`engine.name_to_midi` 认不了。"""
        self.assertEqual(I.name_to_midi("G##5"), I.name_to_midi("A5"))
        self.assertEqual(I.name_to_midi("Bbb4"), I.name_to_midi("A4"))
        self.assertIsNone(I.name_to_midi("H5"))

    def test_bars_count_per_part(self) -> None:
        doc = A.parse(score(
            part("fl", "flute", notes=bar("C5 d=1") + bar("D5 d=1")),
            part("ob", "oboe", notes=bar("C5 d=1") + bar("D5 d=1")),
        ))
        self.assertEqual(doc.parts[0].bars, 2)
        self.assertEqual(doc.parts[1].bars, 2)


class InstrumentTest(unittest.TestCase):
    def test_unknown_instrument_is_reported(self) -> None:
        r = rep(score(part("xx", "kazoo", notes=bar("C5 d=1"))))
        self.assertIn("unknown_instrument", codes(r))

    def test_known_instrument_is_not_reported(self) -> None:
        r = rep(score(part("fl", "flute", notes=bar("C5 d=1"))))
        self.assertNotIn("unknown_instrument", codes(r))

    def test_parts_header_mismatch_is_reported(self) -> None:
        r = rep(score(
            part("fl", "flute", notes=bar("C5 d=1")),
            headers="# parts: fl,ob\n"))
        self.assertIn("parts_header_mismatch", codes(r))

    def test_parts_header_agreeing_is_not_reported(self) -> None:
        r = rep(score(
            part("fl", "flute", notes=bar("C5 d=1")),
            part("ob", "oboe", notes=bar("C5 d=1")),
            headers="# parts: fl,ob\n"))
        self.assertNotIn("parts_header_mismatch", codes(r))


class RangeTest(unittest.TestCase):
    def test_out_of_absolute_range_is_serious(self) -> None:
        r = rep(score(part("fl", "flute", notes=bar("C2 d=1"))))
        self.assertIn("instrument_range_out", codes(r))
        self.assertEqual(r["counts"]["instrument_range_out"], 1)

    def test_edge_range_is_warn(self) -> None:
        # 长笛舒适区 C4–F6，极限 G3–A6；F#6 在舒适区外、极限内
        r = rep(score(part("fl", "flute", notes=bar("F#6 d=1"))))
        self.assertIn("instrument_range_edge", codes(r))
        self.assertNotIn("instrument_range_out", codes(r))

    def test_comfortable_range_is_clean(self) -> None:
        r = rep(score(part("fl", "flute", notes=bar("C5 d=1"))))
        self.assertNotIn("instrument_range_out", codes(r))
        self.assertNotIn("instrument_range_edge", codes(r))

    def test_piccolo_sounding_pitch_is_judged_not_written(self) -> None:
        """短笛音域是**实音**。写谱 D4 = 实音 D5，在舒适区内。

        乐器表第一版把短笛的音域存成了写谱音高（D4），而字段注释写的是实音 ——
        于是短笛的每一个正常音都被判成出界。
        """
        pic = I.get("piccolo")
        self.assertEqual(pic.range_level(74), "ok")     # 实音 D5
        self.assertEqual(pic.range_level(62), "out")    # 写谱 D4 当实音

    def test_same_pitch_is_reported_once_with_a_count(self) -> None:
        """一个越界音重复 50 次只报一条 —— 否则缺陷列表变成噪音。"""
        notes = bar(*["C2 d=1"] * 50)
        r = rep(score(part("fl", "flute", notes=notes)))
        self.assertEqual(r["counts"]["instrument_range_out"], 1)
        self.assertIn("共 50 次", r["defects"][0]["detail"])

    def test_unpitched_part_is_skipped(self) -> None:
        r = rep(score(part("tri", "triangle", notes=bar("C5 d=1"),
                           unpitched=True)))
        self.assertNotIn("instrument_range_out", codes(r))

    def test_missing_transpose_skips_the_range_check(self) -> None:
        """移调乐器没写 `# transpose:` 头 → 实音未知，音域无从判断。

        不跳过的话，语料里 379 条低音提琴「越界」全是这种：源谱没给移调信息，
        写谱 E2 被当成实音 E2。
        """
        r = rep(score(part("cb", "contrabass", notes=bar("E2 d=1"))))
        self.assertIn("transpose_missing", codes(r))
        self.assertNotIn("instrument_range_out", codes(r))

    def test_explicit_zero_transpose_does_not_skip(self) -> None:
        """头写了 `0,0` 是**事实**（C 调变体），不是缺失 —— 照常判音域。"""
        # 低音提琴极限 C1（实音 MIDI 24），C0 越界
        r = rep(score(part("cb", "contrabass", transpose="0,0",
                           notes=bar("C0 d=1"))))
        self.assertNotIn("transpose_missing", codes(r))
        self.assertIn("instrument_range_out", codes(r))


class TransposeHeaderTest(unittest.TestCase):
    def test_malformed_transpose_header_is_serious(self) -> None:
        """写坏的移调头会被当成 0,0 —— 圆号写错一个字符，分谱整体差纯五度。"""
        r = rep(score(part("hn", "horn", transpose="down a fifth",
                           notes=bar("C4 d=1"))))
        self.assertIn("transpose_header_invalid", codes(r))

    def test_wellformed_transpose_header_is_clean(self) -> None:
        r = rep(score(part("hn", "horn", transpose="-7,-4",
                           notes=bar("C4 d=1"))))
        self.assertNotIn("transpose_header_invalid", codes(r))

    def test_transpose_of_prefers_the_header(self) -> None:
        doc = A.parse(score(part("cl", "clarinet", transpose="-3,-2",
                                 notes=bar("C4 d=1"))))
        self.assertEqual(A._transpose_of(doc.parts[0]), (-3, -2),
                         "A 调单簧管不能被乐器表的降 B 调默认值顶替")


class ClefTest(unittest.TestCase):
    def test_clef_mismatch_is_reported_with_a_suggestion(self) -> None:
        """大提琴全在高音区却用低音谱号 → 大片加线，该换谱号。"""
        notes = bar(*["C6 d=1"] * 12)
        r = rep(score(part("vc", "cello", clef="bass", notes=notes)))
        self.assertIn("clef_mismatch", codes(r))
        detail = next(d for d in r["defects"] if d["code"] == "clef_mismatch")["detail"]
        self.assertIn("treble", detail)

    def test_matching_clef_is_clean(self) -> None:
        notes = bar(*["C3 d=1"] * 12)
        r = rep(score(part("vc", "cello", clef="bass", notes=notes)))
        self.assertNotIn("clef_mismatch", codes(r))

    def test_ledger_lines_count_is_shared_with_the_renderer(self) -> None:
        """`engrave._draw_ledger` 用同一组常量 —— 两套算法会报出谱面上
        不存在的加线。"""
        bottom = I.CLEF_BOTTOM_STEP["treble"]
        # 上加一间（底线+9）不需要加线；上加一线（底线+10）需要 1 根
        self.assertEqual(I.ledger_lines("treble", bottom + 9), 0)
        self.assertEqual(I.ledger_lines("treble", bottom + 10), 1)
        self.assertEqual(I.ledger_lines("treble", bottom + 12), 2)
        # 下加一间（底线-1）不需要；下加一线（底线-2）需要 1 根
        self.assertEqual(I.ledger_lines("treble", bottom - 1), 0)
        self.assertEqual(I.ledger_lines("treble", bottom - 2), 1)

    def test_transposition_is_applied_before_counting_ledgers(self) -> None:
        """短笛 `# clef: treble` + `# transpose: 12,7`：实音 G6 画在 G5 的位置。

        拿实音 G6 去算会报 5 根加线，于是短笛的每个正常音都被判成该换谱号。
        """
        notes = bar(*["G6 d=1"] * 12)
        r = rep(score(part("pic", "piccolo", clef="treble", transpose="12,7",
                           notes=notes)))
        self.assertNotIn("clef_mismatch", codes(r))

    def test_tiny_part_is_not_judged(self) -> None:
        """只有一两个音时比例没有意义 —— 100% 触发是误报。"""
        r = rep(score(part("vc", "cello", clef="bass", notes=bar("C6 d=1"))))
        self.assertNotIn("clef_mismatch", codes(r))


class OrderTest(unittest.TestCase):
    def test_strings_above_woodwinds_is_reported(self) -> None:
        r = rep(score(
            part("vn", "violin", notes=bar("C5 d=1")),
            part("fl", "flute", notes=bar("C5 d=1")),
        ))
        self.assertIn("order_mismatch", codes(r))

    def test_conventional_order_is_clean(self) -> None:
        r = rep(score(
            part("fl", "flute", notes=bar("C5 d=1")),
            part("hn", "horn", notes=bar("C4 d=1")),
            part("vn", "violin", notes=bar("C5 d=1")),
        ))
        self.assertNotIn("order_mismatch", codes(r))

    def test_each_family_pair_is_reported_once(self) -> None:
        """一份谱里弦乐与木管反序会牵涉几十个 part 对 —— 每对报一次就是噪音。"""
        r = rep(score(
            part("vn1", "violin", notes=bar("C5 d=1")),
            part("vn2", "violin", notes=bar("C5 d=1")),
            part("va", "viola", notes=bar("C4 d=1")),
            part("vc", "cello", notes=bar("C3 d=1")),
            part("fl1", "flute", notes=bar("C5 d=1")),
            part("fl2", "flute", notes=bar("C5 d=1")),
            part("ob", "oboe", notes=bar("C5 d=1")),
        ))
        self.assertEqual(r["counts"]["order_mismatch"], 1,
                         "家族对只报一次，不是 3×3 = 9 次")

    def test_check_order_can_be_switched_off(self) -> None:
        """审计导入语料时关掉 —— 那里的排列是源谱事实。"""
        text = score(part("vn", "violin", notes=bar("C5 d=1")),
                     part("fl", "flute", notes=bar("C5 d=1")))
        self.assertIn("order_mismatch", codes(rep(text)))
        self.assertNotIn("order_mismatch", codes(rep(text, check_order=False)))


class CrossPartTest(unittest.TestCase):
    def test_cross_part_relation_is_reported(self) -> None:
        """同一时刻两 part 对同一个 E 给了两个答案。"""
        r = rep(score(
            part("vn", "violin", notes=bar("E5 d=1")),
            part("va", "viola", notes=bar("E#5 d=1")),
        ))
        self.assertIn("cross_part_relation", codes(r))

    def test_sequential_crossing_is_not_reported(self) -> None:
        """先 E♯ 后 E♮ 是半音进行 —— 合法。只有同时响才是矛盾。"""
        r = rep(score(
            part("vn", "violin", notes=bar("E#5 d=1/2", "C5 d=1/2")),
            part("va", "viola", notes=bar("C4 d=1/2", "E4 d=1/2")),
        ))
        self.assertNotIn("cross_part_relation", codes(r))

    def test_enharmonic_same_key_is_not_a_contradiction(self) -> None:
        """E♯ 与 F 是同一个键 —— 同音异名，不是「两个答案」。"""
        r = rep(score(
            part("vn", "violin", notes=bar("E#5 d=1")),
            part("va", "viola", notes=bar("F5 d=1")),
        ))
        self.assertNotIn("cross_part_relation", codes(r))

    def test_same_part_is_not_compared_with_itself(self) -> None:
        r = rep(score(part("vn", "violin", notes=bar("E5 d=1", "E#5 d=1"))))
        self.assertNotIn("cross_part_relation", codes(r))

    def test_parts_with_different_bar_counts_still_align(self) -> None:
        """各 part 小节数不同时必须按**绝对时间**对齐，不能按小节号。

        `audit_sem` 那层按 `ev.measure` 相等才比 —— 合唱只在部分小节有词时，
        跨 part 的错位比较会整体漏掉。
        """
        r = rep(score(
            part("vn", "violin", notes=bar("E5 d=1") + bar("E5 d=1")),
            part("sop", "soprano", notes=bar("E#5 d=1")),   # 只有一小节
        ))
        self.assertIn("cross_part_relation", codes(r))

    def test_same_pitch_in_different_octaves_is_not_a_contradiction(self) -> None:
        """vn1 的 F5 与 vn2 的 F4 —— 八度不同、升降号都是天然音，不是矛盾。

        第一版写成「音名不同就报」，语料里一报 70 万条，判据直接失去意义。
        """
        r = rep(score(
            part("vn1", "violin", notes=bar("F5 d=1")),
            part("vn2", "violin", notes=bar("F4 d=1")),
        ))
        self.assertNotIn("cross_part_relation", codes(r))

    def test_cross_part_relation_across_octaves_is_not_reported(self) -> None:
        """单簧管 F♯5 与大管 F3 相隔两个八度 —— 正常的半音和声。

        只有同八度里的 E♮ 与 E♯ 才是「读谱的人无从分辨该按哪个」。
        """
        r = rep(score(
            part("cl", "clarinet", notes=bar("F#5 d=1")),
            part("fg", "bassoon", notes=bar("F3 d=1")),
        ))
        self.assertNotIn("cross_part_relation", codes(r))

    def test_each_pair_is_reported_once(self) -> None:
        r = rep(score(
            part("vn", "violin", notes=bar(*["E5 d=1/4"] * 8)),
            part("va", "viola", notes=bar(*["E#5 d=1/4"] * 8)),
        ))
        self.assertEqual(r["counts"]["cross_part_relation"], 1)


class UnisonStatsTest(unittest.TestCase):
    def test_unison_is_a_statistic_not_a_defect(self) -> None:
        """长笛与小提琴齐奏是正常配器 —— 报成缺陷就成了噪音。"""
        r = rep(score(
            part("fl", "flute", notes=bar("C5 d=1")),
            part("vn", "violin", notes=bar("C5 d=1")),
        ))
        self.assertNotIn("unison_collision", codes(r))
        self.assertEqual(r["stats"]["unison"]["maxPartsOnOnePitch"], 2)
        self.assertEqual(r["stats"]["unison"]["unisonMoments"], 1)

    def test_no_unison_when_pitches_differ(self) -> None:
        r = rep(score(
            part("fl", "flute", notes=bar("C5 d=1")),
            part("vn", "violin", notes=bar("E5 d=1")),
        ))
        self.assertEqual(r["stats"]["unison"]["unisonMoments"], 0)

    def test_unpitched_parts_do_not_count(self) -> None:
        r = rep(score(part("tri", "triangle", notes=bar("C5 d=1"),
                           unpitched=True)))
        self.assertEqual(r["stats"]["unison"]["pitchedNotes"], 0)


class TranspositionTest(unittest.TestCase):
    """移调正确性是**端到端**判据：它不自己再实现一遍移调，而是拿渲染器
    实际画的写谱音做逆运算。所以这里的测试必须能**注入错误** —— 全语料
    零命中时，「判据对」与「判据根本没跑」是分不开的。"""

    def _clarinet(self, **kw) -> str:
        return score(part("cl", "clarinet", transpose="-2,-1",
                          notes=bar(*["C5 d=1/4"] * 4)), **kw)

    def test_a_correct_transposition_is_clean(self) -> None:
        r = rep(self._clarinet())
        self.assertNotIn("transpose_roundtrip", codes(r))
        self.assertNotIn("transpose_spelling", codes(r))

    def test_a_wrong_transposition_is_caught(self) -> None:
        """写谱音差一个半音 → 演奏者吹出来的不是总谱写的那个音。"""
        from scoreir import render_orchestra as R

        real = R._display_notes

        def broken(notes, inst, transposed, override=(0, 0), override_set=False):
            # 只改 midi，并把升降号同步跟上去 —— 否则拼写判据会连带报警，
            # 测的就不是「往返」这一条了。
            out = []
            for d in real(notes, inst, transposed, override, override_set):
                acc = I.accidental_for(d.step, d.midi + 1)
                out.append(R.DNote(d.letter, d.octave, d.midi + 1, d.step, acc))
            return out

        with unittest.mock.patch.object(R, "_display_notes", broken):
            r = rep(self._clarinet())
        self.assertIn("transpose_roundtrip", codes(r))
        self.assertNotIn("transpose_spelling", codes(r))

    def test_a_wrong_spelling_is_caught(self) -> None:
        """midi 对、step 对，但升降号画错 —— 读谱的人会读成另一个音。"""
        from scoreir import render_orchestra as R

        real = R._display_notes

        def broken(notes, inst, transposed, override=(0, 0), override_set=False):
            # 拿真实写谱音，只把升降号改成不自洽的那个
            return [R.DNote(d.letter, d.octave, d.midi, d.step, d.acc + 1)
                    for d in real(notes, inst, transposed, override, override_set)]

        with unittest.mock.patch.object(R, "_display_notes", broken):
            r = rep(self._clarinet())
        self.assertIn("transpose_spelling", codes(r))
        self.assertNotIn("transpose_roundtrip", codes(r),
                         "midi 没变，不该连带报往返失败")

    def test_it_uses_the_parts_own_transposition_not_the_table(self) -> None:
        """降 B 调圆号（-2,-1）与乐器表的 F 调（-7,-4）是两回事。

        拿乐器表的默认值去反算，这个 part 的每一个音都会被判成「回不到实音」。
        """
        r = rep(score(part("hn", "horn", transpose="-2,-1",
                           notes=bar(*["C4 d=1/4"] * 4))))
        self.assertNotIn("transpose_roundtrip", codes(r))

    def test_non_transposing_parts_are_skipped(self) -> None:
        r = rep(score(part("fl", "flute", notes=bar("C5 d=1"))))
        self.assertNotIn("transpose_roundtrip", codes(r))
        self.assertNotIn("transpose_spelling", codes(r))


class KeySignatureTest(unittest.TestCase):
    def test_written_key_folds_to_an_enharmonic_not_the_boundary(self) -> None:
        """升 F 大调经降 B 调单簧管上移大二度得 G♯ 大调（五度 8）。

        真实总谱写降 A 大调（-4）。夹到边界 7 会变成 C♯ 大调 —— 差一个增四度，
        而音符本身是对的，所以这个错在谱面上完全看不出来。
        """
        self.assertEqual(I.fifths_of("G", 1, False, clamp=False), 8)
        self.assertEqual(I.written_fifths(6, False, semitones=-2, steps=-1), -4)
        self.assertEqual(I.tonic_of(-4, False), ("A", -1))

    def test_clamped_fifths_is_still_the_default(self) -> None:
        self.assertEqual(I.fifths_of("G", 1, False), 7)

    def test_parse_key_full_reports_the_mode(self) -> None:
        """大小调共用同一个五度 —— 丢了调式，A 小调会被当成 C 大调。"""
        from scoreir import engrave

        self.assertEqual(engrave.parse_key_full("A minor"), (0, "A", True))
        self.assertEqual(engrave.parse_key_full("C Major"), (0, "C", False))
        self.assertEqual(engrave.parse_key_full("c小调"), (-3, "C", True),
                         "C 小调 = 3 个降号")
        self.assertEqual(engrave.parse_key("A minor"), (0, "A"),
                         "二元投影必须保持原样")

    def test_a_correct_written_key_is_clean(self) -> None:
        r = rep(score(part("cl", "clarinet", transpose="-2,-1",
                           notes=bar("C5 d=1")),
                      headers="# key: F# major\n"))
        self.assertNotIn("key_signature_roundtrip", codes(r))

    def test_a_wrong_written_key_is_caught(self) -> None:
        with unittest.mock.patch.object(I, "written_fifths", lambda *a, **k: 5):
            r = rep(score(part("cl", "clarinet", transpose="-2,-1",
                               notes=bar("C5 d=1")),
                          headers="# key: F# major\n"))
        self.assertIn("key_signature_roundtrip", codes(r))

    def test_minor_keys_are_judged_as_minor(self) -> None:
        """A 小调移调后仍是小调 —— 判成大调会推荐一个差小三度的调号。"""
        r = rep(score(part("cl", "clarinet", transpose="-2,-1",
                           notes=bar("C5 d=1")),
                      headers="# key: A minor\n"))
        self.assertNotIn("key_signature_roundtrip", codes(r))

    def test_an_unrecognised_key_header_is_serious(self) -> None:
        """`parse_key` 对认不出的 key 静默返回 C 大调 —— 调号错了没人知道。"""
        r = rep(score(part("fl", "flute", notes=bar("C5 d=1")),
                      headers="# key: H major\n"))
        self.assertIn("key_header_invalid", codes(r))

    def test_a_tonic_outside_the_fifths_table_is_serious(self) -> None:
        """B♯ 小调不在 `engrave.MINOR_FIFTHS` 里 → `parse_key` 静默返回 0。"""
        r = rep(score(part("fl", "flute", notes=bar("C5 d=1")),
                      headers="# key: B# minor\n"))
        self.assertIn("key_header_invalid", codes(r))


class CoverageTest(unittest.TestCase):
    def test_every_code_has_a_triggering_sample(self) -> None:
        """判据表里每一条都必须被某个样本触发过。

        长期零命中的判据不代表「这类问题不存在」，只代表「还没被造出来过」——
        而一张永远报零的判据看起来就像「没问题」。
        """
        from scoreir import render_orchestra as R

        triggered: set[str] = set()
        samples = [
            score(part("xx", "kazoo", notes=bar("C5 d=1"))),
            score(part("fl", "flute", notes=bar("C2 d=1"))),
            score(part("fl", "flute", notes=bar("F#6 d=1"))),
            score(part("cb", "contrabass", notes=bar("E2 d=1"))),
            score(part("hn", "horn", transpose="down", notes=bar("C4 d=1"))),
            score(part("vc", "cello", clef="bass", notes=bar(*["C6 d=1"] * 12))),
            score(part("fl", "flute", notes=bar("C5 d=1")),
                  headers="# parts: fl,ob\n"),
            score(part("vn", "violin", notes=bar("C5 d=1")),
                  part("fl", "flute", notes=bar("C5 d=1"))),
            score(part("vn", "violin", notes=bar("E5 d=1")),
                  part("va", "viola", notes=bar("E#5 d=1"))),
            score(part("fl", "flute", notes=bar("C5 d=1")),
                  headers="# key: H major\n"),
        ]
        for text in samples:
            triggered |= codes(rep(text))

        cl = score(part("cl", "clarinet", transpose="-2,-1",
                        notes=bar("C5 d=1")), headers="# key: F# major\n")
        real = R._display_notes

        def wrong_midi(notes, inst, transposed, override=(0, 0),
                       override_set=False):
            return [R.DNote(d.letter, d.octave, d.midi + 1, d.step,
                            I.accidental_for(d.step, d.midi + 1))
                    for d in real(notes, inst, transposed, override,
                                  override_set)]

        def wrong_acc(notes, inst, transposed, override=(0, 0),
                      override_set=False):
            return [R.DNote(d.letter, d.octave, d.midi, d.step, d.acc + 1)
                    for d in real(notes, inst, transposed, override,
                                  override_set)]

        with unittest.mock.patch.object(R, "_display_notes", wrong_midi):
            triggered |= codes(rep(cl))
        with unittest.mock.patch.object(R, "_display_notes", wrong_acc):
            triggered |= codes(rep(cl))
        with unittest.mock.patch.object(I, "written_fifths",
                                        lambda *a, **k: 5):
            triggered |= codes(rep(cl))

        missing = set(A.CODES) - triggered
        self.assertEqual(missing, set(), f"这些判据没有样本触发：{sorted(missing)}")

    def test_every_code_has_a_severity(self) -> None:
        for code, sev in A.CODES.items():
            self.assertIn(sev, (A.SERIOUS, A.WARN), code)


if __name__ == "__main__":
    unittest.main()
