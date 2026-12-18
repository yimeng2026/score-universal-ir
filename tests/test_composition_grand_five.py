"""华丽五首（灼华 / 星槎 / 焰轮 / 朱明 / 熔金）的交付测试。

与轻快五首共用同一套判据：段落与小节数、每小节 16 个十六分、生成器确定性、
编译往返无损、语义审计无 serious / warn。
"""

from __future__ import annotations

import importlib
import unittest
from pathlib import Path

from scoreir import audit_sem, engine
from scoreir.render_piano import build_pscore

ROOT = Path(__file__).resolve().parent.parent
PIANO = ROOT / "corpus" / "scores" / "piano"
REG = engine.RuleRegistry(ROOT / "rules")

PIECES = {
    "zhuohua": ("compositions.zhuohua", 129, [
        ("Intro", 12), ("A", 24), ("Build1", 12), ("Climax1", 8), ("Interlude", 8),
        ("Interlude2", 8), ("Build2", 12), ("Climax2", 12), ("Retreat", 8),
        ("Build3", 12), ("Coda", 13)]),
    "xingcha": ("compositions.xingcha", 123, [
        ("Intro", 10), ("A", 22), ("Build1", 12), ("Climax1", 8), ("Interlude", 7),
        ("Interlude2", 7), ("Build2", 12), ("Climax2", 12), ("Retreat", 8),
        ("Build3", 12), ("Coda", 13)]),
    "yanlun": ("compositions.yanlun", 136, [
        ("Intro", 14), ("A", 22), ("Build1", 14), ("Climax1", 10), ("Interlude", 8),
        ("Interlude2", 8), ("Build2", 14), ("Climax2", 12), ("Retreat", 8),
        ("Build3", 12), ("Coda", 14)]),
    "zhuming": ("compositions.zhuming", 127, [
        ("Intro", 12), ("A", 22), ("Build1", 13), ("Climax1", 10), ("Interlude", 8),
        ("Interlude2", 8), ("Build2", 12), ("Climax2", 12), ("Retreat", 4),
        ("Build3", 12), ("Coda", 14)]),
    "rongjin": ("compositions.rongjin", 131, [
        ("Intro", 12), ("A", 24), ("Build1", 14), ("Climax1", 10), ("Interlude", 8),
        ("Interlude2", 8), ("Build2", 12), ("Climax2", 12), ("Retreat", 6),
        ("Build3", 12), ("Coda", 13)]),
}


class GrandFiveTest(unittest.TestCase):
    def test_generator_matches_committed_score(self) -> None:
        for name, (module, _bars, _form) in PIECES.items():
            with self.subTest(piece=name):
                mod = importlib.import_module(module)
                self.assertEqual(mod.build(), mod.build())
                self.assertEqual(mod.build(), (PIANO / f"{name}.txt").read_text(encoding="utf-8"),
                                 f"{name} 谱面与生成器不一致，需重跑")

    def test_sections_and_bars(self) -> None:
        for name, (_module, bars, form) in PIECES.items():
            with self.subTest(piece=name):
                sc = audit_sem.parse((PIANO / f"{name}.txt").read_text(encoding="utf-8"))
                self.assertEqual(sc.bars, bars)
                self.assertEqual([(n, b - a + 1) for n, a, b in sc.form], form)

    def test_every_measure_fills_the_bar(self) -> None:
        for name, (_module, bars, _form) in PIECES.items():
            with self.subTest(piece=name):
                ps = build_pscore(engine.compile_score(
                    (PIANO / f"{name}.txt").read_text(encoding="utf-8"), "piano", REG))
                self.assertEqual(len(ps.measures), bars)
                self.assertAlmostEqual(ps.beats, 4.0)
                for m in ps.measures:
                    for voice, evs in m.voices.items():
                        self.assertAlmostEqual(
                            sum(e.dur for e in evs), 4.0,
                            msg=f"{name} 第 {m.number} 小节 {voice} 时值不是 4 拍")

    def test_compile_roundtrip_is_lossless(self) -> None:
        for name in PIECES:
            with self.subTest(piece=name):
                rep = engine.roundtrip((PIANO / f"{name}.txt").read_text(encoding="utf-8"),
                                       "piano", REG)
                self.assertTrue(rep["ok"])
                self.assertEqual(rep["fallbackNodes"], 0)

    def test_semantic_audit_is_clean(self) -> None:
        for name in PIECES:
            with self.subTest(piece=name):
                rep = audit_sem.audit_file(PIANO / f"{name}.txt")
                self.assertEqual(rep["serious"], 0, rep["defects"])
                self.assertEqual(rep["warn"], 0, rep["defects"])


if __name__ == "__main__":
    unittest.main()
