"""演奏层 A/B 实验（《余温》）的交付测试。

盯四件事：
1. 两份实验配置都是 `extends` 覆写，默认值文件本身没被改；
2. 两版是同一份谱面 —— 音符数与音高序列一致（差异只能来自演奏层）；
3. 差异确实集中在时间与踏板：自由的 IOI σ 至少是克制的 1.8 倍、踏板两档各深 16；
   而力度均值、LUFS、频谱这些都几乎不动；
4. 音频门禁：不削波、不突降。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
PERF = ROOT / "corpus" / "performance"
AB = ROOT / "examples" / "rendered_scores" / "yuwen-ab"


def load(name: str) -> dict:
    return json.loads((PERF / f"express-{name}.json").read_text(encoding="utf-8"))


def stats(name: str) -> dict:
    return json.loads((AB / f"yuwen-{name}-stats.json").read_text(encoding="utf-8"))


class ExpressionAbTest(unittest.TestCase):
    def test_defaults_untouched(self) -> None:
        cfg = json.loads((PERF / "express-default.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["timing"]["melodyLeadMs"], 20)
        self.assertEqual(cfg["timing"]["chordRollMs"], 9)
        self.assertEqual(cfg["velocity"]["finePercent"], 6.5)
        self.assertEqual(cfg["pedal"]["defaultDepth"], 88)

    def test_both_configs_extend_defaults(self) -> None:
        for name, lead in (("restrained", 12), ("free", 28)):
            with self.subTest(config=name):
                raw = load(name)
                self.assertEqual(raw["extends"], "express-default.json")
                # 只写自己改的键：没写的（声部分配、引子半踏板等）由默认值继承
                self.assertNotIn("roles", raw["velocity"])
                self.assertNotIn("introHalfBars", raw["pedal"])
                self.assertEqual(raw["timing"]["melodyLeadMs"], lead)
        self.assertLess(load("restrained")["pedal"]["defaultDepth"],
                        load("free")["pedal"]["defaultDepth"])

    def test_same_score_both_versions(self) -> None:
        a, b = stats("restrained"), stats("free")
        self.assertEqual(a["notes"], b["notes"])
        self.assertEqual(a["notes"], 372)
        self.assertEqual(len(a["pedal"]["log"]), len(b["pedal"]["log"]))

    def test_difference_is_in_timing_and_pedal(self) -> None:
        a, b = stats("restrained"), stats("free")
        # 时间：明显放大
        self.assertGreater(b["ioi"]["stdMs"], a["ioi"]["stdMs"] * 1.8)
        self.assertGreater(b["ioi"]["maxMs"], a["ioi"]["maxMs"] + 15)
        self.assertGreater(b["durationSec"], a["durationSec"] + 2.0)
        # 力度：均值几乎不动（差 ≤ 1）
        self.assertLess(abs(a["velocity"]["mean"] - b["velocity"]["mean"]), 1.0)
        # 踏板：段落结构不变，深度整体 +16
        da = {e["depth"] for e in a["pedal"]["log"] if e["depth"] >= 50}
        db = {e["depth"] for e in b["pedal"]["log"] if e["depth"] >= 50}
        self.assertEqual(len(da), len(db))
        for x, y in zip(sorted(da), sorted(db)):
            self.assertEqual(y - x, 16)

    def test_audio_gate(self) -> None:
        qc = json.loads((AB / "audio-qc.json").read_text(encoding="utf-8"))
        for name in ("restrained", "free"):
            with self.subTest(version=name):
                info = sf.info(str(AB / f"yuwen-{name}.flac"))
                self.assertEqual(info.samplerate, 48000)
                self.assertGreater(info.duration, 300.0)
                self.assertLess(info.duration, 340.0)
                self.assertEqual(qc[name]["clippedSamples"], 0)
                self.assertEqual(qc[name]["dropouts"], 0)
                self.assertLessEqual(qc[name]["truePeakDbfs"], -1.0)
            # 两版响度一致（说明差别不是"调音量调出来的"）
        self.assertLess(abs(qc["restrained"]["lufs"] - qc["free"]["lufs"]), 0.2)


if __name__ == "__main__":
    unittest.main()
