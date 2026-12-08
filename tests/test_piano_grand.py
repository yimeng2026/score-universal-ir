"""大谱表 / 和弦 / 声部 的回归测试。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from scoreir import engine
from scoreir.render_piano import build_pscore, render_grand_svg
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
