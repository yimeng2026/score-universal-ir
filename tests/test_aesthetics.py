"""美学指标的故障注入测试。

原则：一个判据如果无论输入怎么变都返回同一个数，它就没有在判。
每项都构造「正常样本 + 人为注入的缺陷」，断言指标确实变化且方向正确。
"""

import unittest

from scoreir import aesthetics as A
from scoreir import audit_orch


HEAD = """# title: t
# key: C major
# time: 4/4
# parts: fl,vn1
# part: fl
# instrument: flute
# clef: treble
# part: vn1
# instrument: violin1
# clef: treble
"""


def score(bars: list[str]) -> audit_orch.OScoreDoc:
    body = "\n".join("\n".join(b.split(";")) + "\n|" for b in bars)
    return audit_orch.parse(HEAD + body + "\n")


class TestAesthetics(unittest.TestCase):
    def test_tension_range_responds_to_injected_climax(self):
        """平坦谱的动态范围应远小于有明显高潮的谱。"""
        flat = score(["C5 d=1;D5 d=1;E5 d=1;D5 d=1"] * 16)
        climax = score(
            ["C5 d=1;D5 d=1;E5 d=1;D5 d=1"] * 8 +
            ["C4 d=1/4;C#4 d=1/4;C5 d=1/4;C#5 d=1/4;"
             "F5 d=1/4;B5 d=1/4;C6 d=1/4;B5 d=1/4"] * 2 +
            ["C5 d=1;D5 d=1;E5 d=1;D5 d=1"] * 6
        )
        # window=1 看原始曲线：16 小节平滑会把 2 小节高潮摊薄到看不出来
        a, b = A.tension_arc(flat, window=1), A.tension_arc(climax, window=1)
        self.assertGreater(b["dynamicRange"], a["dynamicRange"] + 0.05,
                           "注入高潮后动态范围没有变大 —— 张力判据没在判")

    def test_tension_peak_moves_to_injected_climax(self):
        """峰值位置应跟着高潮移动，不能钉死在同一处。"""
        quiet = ["C5 d=1;D5 d=1;E5 d=1;D5 d=1"] * 16
        loud = ["C4 d=1/4;C#4 d=1/4;C5 d=1/4;C#5 d=1/4;"
                "F5 d=1/4;B5 d=1/4;C6 d=1/4;B5 d=1/4"]
        early = score(loud * 3 + quiet * 13)
        late = score(quiet * 13 + loud * 3)
        self.assertLess(A.tension_arc(early, window=1)["peakPosition"], 0.4)
        self.assertGreater(A.tension_arc(late, window=1)["peakPosition"], 0.6)

    def test_breath_cv_distinguishes_even_from_grouped(self):
        """均匀打点的 cv 应接近 0；有段落疏密变化的 cv 应明显更大。"""
        even = score(["C5 d=1;D5 d=1;E5 d=1;D5 d=1"] * 16)
        grouped = score((["C5 d=1"] * 2 + ["R d=1"] * 2) * 4)
        a, b = A.breath(even), A.breath(grouped)
        self.assertLess(a["scales"]["1"]["cv"], 0.05)
        self.assertGreater(b["scales"]["1"]["cv"], a["scales"]["1"]["cv"] + 0.3)

    def test_breath_mean_is_not_a_constant_metric(self):
        """回归测试：第一版只测平均密度，任何尺度都相同。

        注意完美均匀的输入本来就该各尺度 cv = 0；这里用**有段落疏密**的
        输入，验证指标确实随尺度变化，而不是退化成常数。
        """
        r = A.breath(score((["C5 d=1"] * 2 + ["R d=1"] * 2) * 8))
        cvs = [v["cv"] for v in r["scales"].values()]
        self.assertGreater(len(set(round(x, 6) for x in cvs)), 1,
                           "各尺度 cv 完全一样 —— 又退化成常数指标了")

    def test_crowding_detects_injected_semitone_collision(self):
        """不同声部半音碰撞必须被数出来。"""
        clean = score(["C5 d=1;D5 d=1;E5 d=1;D5 d=1"] * 8)
        # fl 与 vn1 在同一小节相差半音
        dirty_text = HEAD + (
            "# part: fl\n# instrument: flute\n# clef: treble\n"
            "C5 d=1\n|\n" * 8 +
            "# part: vn1\n# instrument: violin1\n# clef: treble\n"
            "C#5 d=1\n|\n" * 8
        )
        dirty = audit_orch.parse(dirty_text)
        a, b = A.spectral_crowding(clean), A.spectral_crowding(dirty)
        self.assertEqual(a["total"], 0)
        self.assertGreaterEqual(b["total"], 8,
                                "注入半音碰撞后拥挤度没上升 —— 判据没在判")

    def test_crowding_ignores_same_part_chord(self):
        """同一声部的和弦不是跨声部掩蔽，不能算拥挤。"""
        text = HEAD + "# part: fl\n# instrument: flute\n# clef: treble\n" \
               "C5+E5 d=1\n|\n" * 8
        r = A.spectral_crowding(audit_orch.parse(text))
        self.assertEqual(r["total"], 0)

    def test_surprisal_changes_with_ngram_model(self):
        """语料模型必须改变意外度，否则它和自统计没区别。"""
        doc = score(["C5 d=1;D5 d=1;E5 d=1;D5 d=1"] * 16)
        self_model = A.surprisal_band(doc)
        other = A.fit_ngram([score(["F#4 d=1;B4 d=1;E5 d=1;A5 d=1"] * 16)])
        corpus_model = A.surprisal_band(doc, other)
        self.assertEqual(self_model["source"], "self")
        self.assertEqual(corpus_model["source"], "corpus")
        self.assertNotAlmostEqual(self_model["mean"], corpus_model["mean"], places=3)

    def test_analyze_is_json_serialisable(self):
        import json
        r = A.analyze(score(["C5 d=1;D5 d=1;E5 d=1;D5 d=1"] * 8))
        json.dumps(r, ensure_ascii=False)


if __name__ == "__main__":
    unittest.main()
