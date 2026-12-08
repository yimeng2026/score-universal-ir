"""骨架-填充两阶段管线：骨架解析、分块、任务书、拼接与接缝校验。

"一次写不完就分块写"听起来简单，但块与块之间的边界才是出事的地方：
少写一小节、块跨了段（没有统一调性）、声部标记丢了导致拼到错的谱表上。
这里的断言盯的都是这些。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scoreir import engine, skeleton

ROOT = Path(__file__).resolve().parent.parent
REG = engine.RuleRegistry(ROOT / "rules")

SK_TEXT = """# title: 骨架测试
# composer: test
# time: 4/4
# block: 4
# section: A bars=8 key=C_major
C | G | Am | F | C | G | F | C
# section: B bars=4 key=G_major
G | D | Em | C
"""


def block_text(bars: int, voice: str = "rh", pitch: str = "C5") -> str:
    """造一块"填好的"谱面：每小节一个音 + 小节线。"""
    lines = [f"# voice: {voice}"]
    for _ in range(bars):
        lines.append(f"{pitch} d=1")
        lines.append("|")
    if voice == "rh":
        lines += ["# voice: lh"]
        for _ in range(bars):
            lines.append("C3 d=1")
            lines.append("|")
    return "\n".join(lines) + "\n"


class ParseTest(unittest.TestCase):
    def test_headers(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        self.assertEqual(sk.title, "骨架测试")
        self.assertEqual(sk.time, "4/4")
        self.assertEqual(sk.block, 4)

    def test_sections_and_bars(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        self.assertEqual([s.label for s in sk.sections], ["A", "B"])
        self.assertEqual([s.bars for s in sk.sections], [8, 4])
        self.assertEqual(sk.total_bars, 12)

    def test_key_underscore_becomes_space(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        self.assertEqual(sk.sections[0].key, "C major")
        self.assertEqual(sk.sections[1].key, "G major")

    def test_chords_parsed_from_pipe_or_space(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        self.assertEqual(sk.sections[0].chords[:4], ["C", "G", "Am", "F"])
        self.assertEqual(len(sk.sections[1].chords), 4)

    def test_chord_count_overrides_bar_count(self) -> None:
        # 写了 3 个和弦却说 bars=8：以和弦为准，否则填充时必然对不上
        sk = skeleton.parse("# section: A bars=8 key=C\nC | G | Am\n")
        self.assertEqual(sk.sections[0].bars, 3)

    def test_parse_from_path(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "sk.txt")
            p.write_text(SK_TEXT, encoding="utf-8")
            self.assertEqual(skeleton.parse(p).total_bars, 12)

    def test_parse_from_string_path(self) -> None:
        # CLI 传的是字符串路径，不是 Path；当成内容解析会得到空骨架
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "sk.txt")
            p.write_text(SK_TEXT, encoding="utf-8")
            sk = skeleton.parse(str(p))
            self.assertEqual(sk.total_bars, 12)
            self.assertEqual(sk.title, "骨架测试")

    def test_parse_from_inline_text(self) -> None:
        sk = skeleton.parse("# title: t\n# section: A bars=2 key=C\nC | G\n")
        self.assertEqual((sk.title, sk.total_bars), ("t", 2))


class PlanTest(unittest.TestCase):
    def test_blocks_do_not_cross_sections(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        blocks = skeleton.plan(sk)
        for b in blocks:
            self.assertEqual(b["section"], "A" if b["startBar"] <= 8 else "B")
            self.assertLessEqual(b["endBar"], 8 if b["section"] == "A" else 12)

    def test_block_sizes(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        self.assertEqual([b["bars"] for b in skeleton.plan(sk)], [4, 4, 4])

    def test_bar_ranges_are_contiguous(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        blocks = skeleton.plan(sk)
        for prev, cur in zip(blocks, blocks[1:]):
            self.assertEqual(cur["startBar"], prev["endBar"] + 1)

    def test_section_flags(self) -> None:
        blocks = skeleton.plan(skeleton.parse(SK_TEXT))
        self.assertTrue(blocks[0]["isSectionStart"])
        self.assertTrue(blocks[1]["isSectionEnd"])
        self.assertFalse(blocks[0]["isSectionEnd"])

    def test_partial_last_block(self) -> None:
        sk = skeleton.parse("# block: 4\n# section: A bars=6 key=C\n"
                            "C | G | Am | F | C | G\n")
        self.assertEqual([b["bars"] for b in skeleton.plan(sk)], [4, 2])

    def test_default_block_is_used_when_unspecified(self) -> None:
        sk = skeleton.parse("# section: A bars=6 key=C\nC | G | Am | F | C | G\n")
        self.assertEqual([b["bars"] for b in skeleton.plan(sk)], [6])

    def test_block_override_argument(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        self.assertEqual([b["bars"] for b in skeleton.plan(sk, block=8)], [8, 4])

    def test_estimate_reports_compression(self) -> None:
        blocks = skeleton.plan(skeleton.parse(SK_TEXT))
        est = skeleton.estimate(blocks)
        self.assertEqual(est["bars"], 12)
        self.assertGreater(est["singleShotTokens"], est["perBlockTokens"])
        self.assertGreater(est["compression"], 1.0)


class TaskTextTest(unittest.TestCase):
    def test_task_carries_key_time_and_chords(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        task = skeleton.plan(sk)[0]
        txt = skeleton.task_text(sk, task)
        self.assertIn("# key: C major", txt)
        self.assertIn("# time: 4/4", txt)
        self.assertIn("C G Am F", txt)
        self.assertIn("# voice: rh", txt)
        self.assertIn("# voice: lh", txt)

    def test_write_tasks_creates_one_file_per_block(self) -> None:
        sk = skeleton.parse(SK_TEXT)
        with tempfile.TemporaryDirectory() as d:
            files = skeleton.write_tasks(sk, d)
            self.assertEqual(len(files), 3)
            self.assertTrue(all(Path(f).exists() for f in files))


class AssembleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sk = skeleton.parse(SK_TEXT)

    def test_matching_blocks_are_accepted(self) -> None:
        texts = [block_text(4) for _ in range(3)]
        rep = skeleton.assemble(texts, self.sk, REG)
        self.assertEqual(rep["errors"], [])
        self.assertIn("# voices: rh,lh", rep["text"])

    def test_assembled_text_compiles(self) -> None:
        rep = skeleton.assemble([block_text(4) for _ in range(3)], self.sk, REG)
        bundle = engine.compile_score(rep["text"], "piano", REG)
        # 12 小节 × 2 声部
        bars = len([n for n in bundle.nodes if n.type == "barline"])
        self.assertEqual(bars, 24)

    def test_missing_bar_is_caught(self) -> None:
        texts = [block_text(4), block_text(3), block_text(4)]
        rep = skeleton.assemble(texts, self.sk, REG)
        self.assertTrue(any("写了 3 小节" in e for e in rep["errors"]), rep["errors"])

    def test_wrong_block_count_is_caught(self) -> None:
        rep = skeleton.assemble([block_text(4)], self.sk, REG)
        self.assertTrue(any("块数不符" in e for e in rep["errors"]))

    def test_non_strict_downgrades_to_warning(self) -> None:
        rep = skeleton.assemble([block_text(4), block_text(3), block_text(4)],
                                self.sk, REG, strict=False)
        self.assertEqual(rep["errors"], [])
        self.assertTrue(rep["warnings"])

    def test_voice_markers_are_preserved(self) -> None:
        # 去掉 `# voice:` 会让第二块接到第一块的右手段后面，整曲错位
        rep = skeleton.assemble([block_text(4) for _ in range(3)], self.sk, REG)
        self.assertEqual(rep["text"].count("# voice: rh"), 3)
        self.assertEqual(rep["text"].count("# voice: lh"), 3)

    def test_global_headers_are_not_duplicated(self) -> None:
        rep = skeleton.assemble([block_text(4) for _ in range(3)], self.sk, REG)
        self.assertEqual(rep["text"].count("# title:"), 1)
        self.assertEqual(rep["text"].count("# key:"), 1)


if __name__ == "__main__":
    unittest.main()
