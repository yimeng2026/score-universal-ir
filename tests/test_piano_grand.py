"""大谱表 / 和弦 / 声部 的回归测试。"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from scoreir import engine
from scoreir.render_piano import (FLAT_ORDER, KEY_POS, SHARP_ORDER, _acc_dy,
                                  _y_of, build_pscore, render_grand_svg)
from scoreir.visual_spec import UnifiedScoreStyle

ROOT = Path(__file__).resolve().parent.parent
REG = engine.RuleRegistry(ROOT / "rules")

CHORD_SCORE = """# title: 和弦与声部
# composer: test
# key: A minor
# time: 3/4
# tempo: Andante  ♩=72
# voice: rh
E5 d=1/4
D5 d=1/4
C5 d=1/4
|
C5 d=1/2
B4 d=1/4
|
# voice: lh
A2 d=1/4
E3+A3+C4 d=1/4
E3+A3+C4 d=1/4
|
F2 d=1/4
C3+F3+A3 d=1/4
C3+F3+A3 d=1/4
|
"""


class ChordAndVoiceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = engine.compile_score(CHORD_SCORE, "piano", REG)
        self.nodes = [n for n in self.bundle.nodes if n.type == "note"]

    def test_chord_decodes_into_ordered_stack(self) -> None:
        chord = [n for n in self.nodes if n.analysis.get("_stack")][0]
        notes = chord.analysis["stack"]
        self.assertEqual([x["noteName"] for x in notes], ["E", "A", "C"])
        self.assertEqual([x["midi"] for x in notes], [52, 57, 60])
        self.assertEqual(chord.analysis["midi"], 52)  # 低音作代表音

    def test_chord_anchor_is_compact(self) -> None:
        chord = [n for n in self.nodes if n.analysis.get("_stack")][0]
        self.assertEqual(chord.anchor["chord"], "c.52-57-60")

    def test_voice_assignment(self) -> None:
        voices = {n.analysis.get("voice") for n in self.nodes}
        self.assertEqual(voices, {"rh", "lh"})

    def test_roundtrip_is_byte_exact(self) -> None:
        rep = engine.roundtrip(CHORD_SCORE, "piano", REG)
        self.assertTrue(rep["ok"], rep.get("restored"))
        self.assertEqual(rep["fallbackNodes"], 0)

    def test_mutating_chord_note_rerenders_surface(self) -> None:
        chord = [n for n in self.nodes if n.analysis.get("_stack")][0]
        chord.analysis["stack"][2]["noteName"] = "D"
        chord.analysis["stack"][2]["midi"] = 62
        chord.analysis["_mutated"] = True
        self.assertEqual(REG.get("piano").encode(chord), "E3+A3+D4")

    def test_measure_durations_match_time_signature(self) -> None:
        score = build_pscore(self.bundle)
        self.assertEqual(score.beats, 3.0)
        self.assertEqual(len(score.measures), 2)
        for measure in score.measures:
            for voice, events in measure.voices.items():
                total = sum(e.dur for e in events)
                self.assertAlmostEqual(total, 3.0, msg=f"bar {measure.number} {voice}")


class GrandRenderTest(unittest.TestCase):
    def test_render_draws_two_staves_and_clefs(self) -> None:
        bundle = engine.compile_score(CHORD_SCORE, "piano", REG)
        svg = render_grand_svg(bundle, UnifiedScoreStyle())
        # 每个系统两条五线谱 = 10 条横线
        self.assertGreaterEqual(svg.count('<line'), 10)
        self.assertIn("\U0001D11E", svg)  # 高音谱号
        self.assertIn("\U0001D122", svg)  # 低音谱号
        self.assertIn("<ellipse", svg)
        self.assertNotIn("stack", svg)  # 内部结构不外泄到画布

    def test_full_piano_piece_renders(self) -> None:
        path = ROOT / "corpus" / "ir" / "piano__december-rain.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        bundle = __import__("scoreir.model", fromlist=["IRBundle"]).IRBundle.from_dict(data)
        svg = render_grand_svg(bundle, UnifiedScoreStyle())
        self.assertEqual(svg.count("<svg"), 1)
        self.assertGreater(len(svg), 20000)
        self.assertEqual(len(build_pscore(bundle).measures), 36)


class ChordSpacingTest(unittest.TestCase):
    """和弦符头不许叠死：二度必须错列，三度只许相贴、不许相交。"""

    SPACING_SCORE = """# title: 和弦间距
# composer: test
# key: C Major
# time: 3/4
# tempo: Test
# voice: rh
C4+D4 d=3/4
|
A4+C5+E5+A5 d=3/4
|
E4+G4+C5 d=3/4
|
"""

    @staticmethod
    def _heads(svg: str) -> list[tuple[float, float, float, float]]:
        """抽出所有符头椭圆 (cx, cy, rx, ry)，忽略附点那种小圆点。"""
        import re
        out = []
        for cx, cy, rx, ry in re.findall(
                r'<ellipse cx="([-\d.]+)" cy="([-\d.]+)" rx="([\d.]+)" ry="([\d.]+)"', svg):
            if float(rx) > 5.0:
                out.append((float(cx), float(cy), float(rx), float(ry)))
        return out

    @staticmethod
    def _visual_height(rx: float, ry: float, stroke: float = 1.3, rot_deg: float = 18.0) -> float:
        """旋转椭圆的纵向视觉高度（含描边），用来判断两个符头是否相交。"""
        import math
        t = math.radians(rot_deg)
        return 2 * math.sqrt((ry * math.cos(t)) ** 2 + (rx * math.sin(t)) ** 2) + stroke

    def test_second_chord_heads_are_offset(self) -> None:
        svg = render_grand_svg(engine.compile_score(self.SPACING_SCORE, "piano", REG),
                               UnifiedScoreStyle())
        heads = self._heads(svg)
        # 二度 = 纵向只差半格（6px）的一对符头
        pairs = [(a, b) for i, a in enumerate(heads) for b in heads[i + 1:]
                 if abs(abs(a[1] - b[1]) - 6.0) < 0.6]
        self.assertTrue(pairs, "没找到二度和弦的符头对")
        # 纵向只差半格，只能靠横向错开一列躲开；错位量应约等于一个符头宽
        self.assertTrue(any(abs(a[0] - b[0]) > 12.0 for a, b in pairs),
                        "二度和弦的两个符头必须在横向错开，否则会叠成一坨")

    def test_stacked_thirds_do_not_intersect(self) -> None:
        svg = render_grand_svg(engine.compile_score(self.SPACING_SCORE, "piano", REG),
                               UnifiedScoreStyle())
        # 只取 A4-C5-E5-A5 这一列（四音和弦，竖排）
        cols: dict[float, list] = {}
        for cx, cy, rx, ry in self._heads(svg):
            cols.setdefault(round(cx, 1), []).append((cy, rx, ry))
        stacked = [v for v in cols.values() if len(v) == 4]
        self.assertTrue(stacked, "没找到竖排的四音和弦")
        ys = sorted(stacked[0])
        for (y1, rx1, ry1), (y2, rx2, ry2) in zip(ys, ys[1:]):
            gap = (y2 - y1) - (self._visual_height(rx1, ry1) + self._visual_height(rx2, ry2)) / 2
            self.assertGreater(gap, 0.3, f"符头相交了（余隙 {gap:.2f}px），会连成一串")

    def test_stem_spans_whole_chord(self) -> None:
        svg = render_grand_svg(engine.compile_score(self.SPACING_SCORE, "piano", REG),
                               UnifiedScoreStyle())
        import re
        cols: dict[float, list] = {}
        for cx, cy, rx, ry in self._heads(svg):
            cols.setdefault(round(cx, 1), []).append(cy)
        stacked = [c for c, v in cols.items() if len(v) == 4]
        self.assertTrue(stacked, "没找到竖排的四音和弦")
        cx = stacked[0]
        ys = sorted(cols[cx])

        # 符干是 1.7 宽的竖线，贴在这一列的左/右边缘
        spans = []
        for x1, y1, x2, y2 in re.findall(
                r'<line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" y2="([\d.]+)" '
                r'stroke="[\w#]+" stroke-width="1.7"', svg):
            x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
            if abs(x1 - x2) < 0.5 and abs(x1 - cx) < 9:
                spans.append((min(y1, y2), max(y1, y2)))
        self.assertTrue(spans, "和弦没有画出符干")
        top, bottom = min(s[0] for s in spans), max(s[1] for s in spans)
        # 符干必须从最高音一直落到最低音之外 40px 左右
        self.assertLessEqual(top, ys[0] + 1.0, "符干没有伸到最高音")
        self.assertGreaterEqual(bottom, ys[-1] + 35.0, "符干没有越过最低音，只挂在个别符头上")


class KeySignaturePlacementTest(unittest.TestCase):
    """调号必须落在标准音级上，且字形的**视觉中心**对齐符头中心。

    这里有两类断言，故意分开：
      · 位置表（哪一格）——纯乐理，可独立推导，不依赖任何字体度量；
      · 字形锚点（偏移多少）——依赖字体实测，用 `_ACC_CENTER` 反推。
    只查一类的话，改错了另一边仍然全绿。
    """

    LETTERS = "CDEFGAB"
    BOTTOM_LETTER = {"treble": "E", "bass": "G"}      # 五线谱底线的字母

    H_MAJOR = "# title: 三个升号\n# composer: test\n# key: F# minor\n# time: 3/4\n" \
              "# tempo: Andante  ♩=72\n\n# voice: rh\nF#5 d=3/4\n|\n# voice: lh\nF#3 d=3/4\n|\n"
    F_MINOR = "# title: 四个降号\n# composer: test\n# key: F minor\n# time: 3/4\n" \
              "# tempo: Andante  ♩=72\n\n# voice: rh\nF5 d=3/4\n|\n# voice: lh\nF3 d=3/4\n|\n"

    def _staves(self, svg: str):
        ys = sorted({round(float(b), 1) for a, b, c, d in re.findall(
            r'<line x1="([-\d.]+)" y1="([-\d.]+)" x2="([-\d.]+)" y2="([-\d.]+)"', svg)
            if abs(float(b) - float(d)) < 0.01 and abs(float(c) - float(a)) > 100})
        groups, cur = [], []
        for y in ys:
            if cur and y - cur[-1] > 14:
                groups.append(cur)
                cur = []
            cur.append(y)
        if cur:
            groups.append(cur)
        fives = [g for g in groups if len(g) == 5]
        self.assertGreaterEqual(len(fives), 2, "没找到两组五线谱")
        treble, bass = fives[0], fives[1]
        return treble, bass

    def _glyph_centers(self, svg: str, kind: str):
        glyph = {"#": "\u266f", "b": "\u266d"}[kind]
        out = []
        for x, y, size in re.findall(
                r'<text x="([-\d.]+)" y="([-\d.]+)" class="(?:mus|smufl)" font-size="([\d.]+)" '
                r'text-anchor="middle">' + glyph + "</text>", svg):
            out.append((float(x), float(y) - _acc_dy(kind, float(size))))
        return out

    # ---- 位置表：不依赖字体 ----
    def test_step_says_the_same_letter_as_the_order_does(self) -> None:
        """从「底线字母 + 半格数」反推字母，必须等于表格里那个字母。

        这条能抓住「表里写了 B♯ 却给到 G 的格子」这类错，而且完全不碰字体。
        """
        for clef in ("treble", "bass"):
            base = self.LETTERS.index(self.BOTTOM_LETTER[clef])
            for kind, order in (("sharp", SHARP_ORDER), ("flat", FLAT_ORDER)):
                for i, step in enumerate(KEY_POS[clef][kind]):
                    derived = self.LETTERS[(base + step) % 7]
                    self.assertEqual(derived, order[i],
                                     f"{clef}/{kind} 第{i + 1}个应落在 {order[i]}，表却给了 {derived}")

    def test_flat_of_a_letter_is_the_same_pitch_as_its_sharp(self) -> None:
        """升降号必须指同一个音级：同字母的格子只能差整数个八度（7 个半格）。"""
        for clef in ("treble", "bass"):
            sharp = dict(zip(SHARP_ORDER, KEY_POS[clef]["sharp"]))
            flat = dict(zip(FLAT_ORDER, KEY_POS[clef]["flat"]))
            for letter in "ABCDEFG":
                diff = sharp[letter] - flat[letter]
                self.assertEqual(diff % 7, 0,
                                 f"{clef} 的 {letter}♯ 与 {letter}♭ 不是同一个音级")
                self.assertIn(diff, (0, 7),
                              f"{clef} 的 {letter}♭ 离 {letter}♯ 不止一个八度")

    def test_table_covers_every_letter_exactly_once(self) -> None:
        """七条位置互不相同，且首尾字母对得上（B/F 在两张表里各是一次）。"""
        for clef in ("treble", "bass"):
            self.assertEqual(sorted(SHARP_ORDER), list("ABCDEFG"))
            self.assertEqual(sorted(FLAT_ORDER), list("ABCDEFG"))
            for kind in ("sharp", "flat"):
                steps = KEY_POS[clef][kind]
                self.assertEqual(len(set(steps)), 7, f"{clef}/{kind} 有两格重合")

    # ---- 字形锚点：依赖实测度量的那半边 ----
    def test_sharp_centers_land_on_the_standard_steps(self) -> None:
        svg = render_grand_svg(engine.compile_score(self.H_MAJOR, "piano", REG),
                               UnifiedScoreStyle())
        treble, bass = self._staves(svg)
        lg = treble[1] - treble[0]
        centers = self._glyph_centers(svg, "#")
        self.assertEqual(len(centers), 6, "两个谱表各三个升号")
        for staff, steps in ((treble, KEY_POS["treble"]["sharp"][:3]),
                             (bass, KEY_POS["bass"]["sharp"][:3])):
            bottom = staff[-1]
            got = sorted(c for x, c in centers
                         if staff[0] - 24 <= c <= staff[-1] + 24)
            want = sorted(_y_of(s, 0, bottom, lg) for s in steps)
            self.assertEqual(len(got), 3)
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, delta=1.0,
                                       msg="升号的视觉中心没落在音级上")

    def test_flat_bowl_centers_land_on_the_standard_steps(self) -> None:
        svg = render_grand_svg(engine.compile_score(self.F_MINOR, "piano", REG),
                               UnifiedScoreStyle())
        treble, bass = self._staves(svg)
        lg = treble[1] - treble[0]
        centers = self._glyph_centers(svg, "b")
        self.assertEqual(len(centers), 8, "两个谱表各四个降号")
        for staff, steps in ((treble, KEY_POS["treble"]["flat"][:4]),
                             (bass, KEY_POS["bass"]["flat"][:4])):
            bottom = staff[-1]
            got = sorted(c for x, c in centers
                         if staff[0] - 24 <= c <= staff[-1] + 24)
            want = sorted(_y_of(s, 0, bottom, lg) for s in steps)
            self.assertEqual(len(got), 4)
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, delta=1.0,
                                       msg="降号的腹部中心没落在音级上")

    def test_glyphs_do_not_share_one_offset(self) -> None:
        """♯ 上下对称、♭ 的腹部在下半截 —— 共用一个偏移必然一头偏。"""
        self.assertNotAlmostEqual(_acc_dy("#", 18), _acc_dy("b", 18), delta=1.0)
        self.assertAlmostEqual(_acc_dy("#", 15), _acc_dy("#", 18) * 15 / 18, places=6)


class CorpusIntegrityTest(unittest.TestCase):
    def test_every_corpus_file_roundtrips(self) -> None:
        files = sorted((ROOT / "corpus" / "scores").glob("*/*.txt"))
        self.assertGreaterEqual(len(files), 40)
        failures = []
        for path in files:
            rep = engine.roundtrip(path.read_text(encoding="utf-8"), path.parent.name, REG)
            if not rep["ok"]:
                failures.append(str(path.relative_to(ROOT)))
        self.assertEqual(failures, [])

    def test_sources_manifest_covers_every_score(self) -> None:
        manifest = json.loads((ROOT / "corpus" / "sources.json").read_text(encoding="utf-8"))
        listed = {item["file"] for item in manifest["items"]}
        on_disk = {f"{p.parent.name}/{p.name}" for p in (ROOT / "corpus" / "scores").glob("*/*.txt")}
        missing = sorted(on_disk - listed)
        self.assertEqual(missing, [], f"未登记许可的谱料: {missing}")


if __name__ == "__main__":
    unittest.main()
