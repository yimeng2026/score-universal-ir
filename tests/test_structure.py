"""结构判据测试：每条判据都要有能触发它的样本，否则等于没有判据。

这里不测「好谱子零缺陷」——那由 test_three_forms.py 与 CorpusTest 负责。
这里测的是**判据真的会响**，以及档位把它关掉时它真的不响。
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import audit_sem, forms, structure

ROOT = Path(__file__).resolve().parent.parent
PIANO = ROOT / "corpus" / "scores" / "piano"


def Q(p: str, *flags: str) -> str:
    return f"{p} d=1/4" + (" " + " ".join(flags) if flags else "")


def W(p: str, *flags: str) -> str:
    return f"{p} d=1" + (" " + " ".join(flags) if flags else "")


def H(p: str, *flags: str) -> str:
    return f"{p} d=1/2" + (" " + " ".join(flags) if flags else "")


def E(p: str, *flags: str) -> str:
    return f"{p} d=1/8" + (" " + " ".join(flags) if flags else "")


def make(spec: str, sections, *, key: str = "C Major", time: str = "4/4",
         voices=("rh", "lh"), extra: dict | None = None) -> str:
    """sections: [(段名, [(rh 行列表, lh 行列表), ...]), ...]"""
    form = "-".join(f"{lab}({len(bars)})" for lab, bars in sections)
    lines = ["# title: 判据样本", f"# key: {key}", f"# time: {time}",
             f"# voices: {','.join(voices)}", f"# form-spec: {spec}",
             f"# form: {form}"]
    for k, v in (extra or {}).items():
        lines.append(f"# {k}: {v}")
    for i, voice in enumerate(voices):
        lines.append(f"# voice: {voice}")
        for _lab, bars in sections:
            for m in bars:
                # 声部多于谱面给的轨数时复用最后一轨（判据样本够用即可）
                lines.extend(m[min(i, len(m) - 1)])
                lines.append("|")
    return "\n".join(lines) + "\n"


def codes(rep: dict) -> set[str]:
    return {d["code"].split(".")[0] for d in rep["defects"]}


def read(name: str) -> str:
    return (PIANO / name).read_text(encoding="utf-8")


# 一个 4/4、每小节 4 个四分音符 + 1 个全音符和弦的空白模板
def bar_quarter(rh="C5", lh="C3+E3+G3") -> tuple[list[str], list[str]]:
    return ([Q(rh)] * 4, [W(lh)])


class EveryCheckCanFireTest(unittest.TestCase):
    """十六条判据，逐条给一个能让它响的样本。"""

    def test_scale_in_range(self) -> None:
        # 24 小节的创意曲硬套 12 小节布鲁斯档位
        rep = structure.audit(PIANO / "invention-c.txt", spec="blues-12")
        self.assertIn("scale_in_range", codes(rep))

    def test_blueprint(self) -> None:
        txt = read("invention-c.txt").replace("Exposition(4)", "Exposition(3)", 1)
        rep = structure.audit(txt)
        self.assertIn("blueprint", codes(rep))

    def test_voices_match(self) -> None:
        txt = read("invention-c.txt")
        txt = txt[:txt.index("# voice: lh")]
        rep = structure.audit(txt)
        self.assertIn("voices_match", codes(rep))

    def test_density(self) -> None:
        sections = [(lab, [bar_quarter() for _ in range(n)])
                    for lab, n in zip(
                        ["Intro", "Intro'", "A", "A'", "T", "B", "B'", "P", "P'",
                         "A''", "Coda"], [2, 4, 12, 8, 4, 12, 10, 6, 6, 12, 16])]
        # 每小节只留 1 个事件 → 密度 1.0 < 1.5
        for _lab, bars in sections:
            for i in range(len(bars)):
                bars[i] = ([W("C5")], [])
        rep = structure.audit(make("nocturne-medium", sections))
        self.assertIn("density", codes(rep))

    def test_single_climax(self) -> None:
        # 创意曲有多个高点；拿夜曲档位量就会报「不是一个顶点」
        rep = structure.audit(PIANO / "invention-c.txt", spec="nocturne-medium")
        self.assertIn("single_climax", codes(rep))

    def test_motif_coverage(self) -> None:
        sections = [(lab, [bar_quarter() for _ in range(n)])
                    for lab, n in zip(
                        ["Intro", "Intro'", "A", "A'", "T", "B", "B'", "P", "P'",
                         "A''", "Coda"], [2, 4, 12, 8, 4, 12, 10, 6, 6, 12, 16])]
        rep = structure.audit(make("nocturne-medium", sections))
        self.assertIn("motif_coverage", codes(rep))

    def test_theme_entries(self) -> None:
        # 答题起音从 G4（属调）挪到 C5，主题进入的调关系就断了
        txt = read("invention-c.txt").replace("G4 d=1/4\nB4 d=1/4\nD5 d=1/4\nB4 d=1/4",
                                               "C5 d=1/4\nB4 d=1/4\nD5 d=1/4\nB4 d=1/4", 1)
        rep = structure.audit(txt)
        self.assertIn("theme_entries", codes(rep))

    def test_variation_bass(self) -> None:
        labels = ["Theme", "Var1", "Var2", "Var3", "Var4", "Var5", "Coda"]
        sections = []
        for i, lab in enumerate(labels):
            bass = "G2" if lab == "Var1" else "C3"      # 一个变奏换了低音骨架
            sections.append((lab, [([Q("C5")] * 4, [W(bass)]) for _ in range(8)]))
        rep = structure.audit(make("variation", sections))
        self.assertIn("variation_bass", codes(rep))
        self.assertLess(rep["byCode"].get("variation_bass", 0), 6,
                        "只该报改掉骨架的那一个变奏，不该整片误伤")

    def test_harmonic_grid(self) -> None:
        # 第 5 小节该是 F7，改成 C7
        txt = read("blues-12.txt").replace(
            "F3+A3+C4+Eb4 d=1", "C3+E3+G3+Bb3 d=1", 1)
        rep = structure.audit(txt)
        self.assertIn("harmonic_grid", codes(rep))

    def test_figure_persistence(self) -> None:
        # 把前四小节（16 个八分音符）改成四分，主导节奏型覆盖率掉到 10/16
        import re
        txt = re.sub(r"d=1/8", "d=1/4", read("etude-ostinato.txt"), count=16)
        rep = structure.audit(txt)
        self.assertIn("figure_persistence", codes(rep))

    def test_text_phrase(self) -> None:
        sections = [("Stollen1", [bar_quarter() for _ in range(4)]),
                    ("Stollen2", [bar_quarter() for _ in range(4)]),
                    ("Abgesang", [bar_quarter() for _ in range(8)])]
        # 换气点全打在第 1 小节，句读在 4 / 8 / 16
        sections[0][1][0] = ([Q("C5", "phrase=true")] * 4, [W("C3+E3+G3")])
        rep = structure.audit(make("chorale", sections, voices=("s", "a", "t", "b")))
        self.assertIn("text_phrase", codes(rep))

    def test_cross_relation(self) -> None:
        # 布鲁斯谱面本来就有 8 处 ♭3/♮3 同时响；夜曲档位不豁免它
        rep = structure.audit(PIANO / "blues-12.txt", spec="nocturne-medium")
        self.assertIn("cross_relation", codes(rep))

    def test_register_range(self) -> None:
        txt = read("invention-c.txt").replace("A5 d=1/4", "C8 d=1/4", 1)
        rep = structure.audit(txt)
        self.assertIn("register_range", codes(rep))

    def test_cadence(self) -> None:
        txt = read("etude-ostinato.txt").replace("C5 d=1/2 phrase=true",
                                                 "D5 d=1/2 phrase=true", 1)
        i = txt.rfind("C3 d=1/2")            # 末小节的低音，不是第 1 小节那个
        txt = txt[:i] + "D3 d=1/2" + txt[i + len("C3 d=1/2"):]
        rep = structure.audit(txt)
        self.assertIn("cadence", codes(rep))

    def test_tonal_arc(self) -> None:
        # Answer 段整段换成远关系调的五声黑键：与前一段只有 0 个共同音级
        labels = [("Exposition", 4), ("Answer", 4), ("Episode1", 4),
                  ("Statement", 4), ("Episode2", 4), ("Stretto", 2), ("Coda", 2)]
        sections = []
        for lab, n in labels:
            pitches = ["C#5", "D#5", "F#5", "G#5", "A#5"] if lab == "Answer" \
                else ["C5", "D5", "E5", "G5", "A5"]
            lh = "C#3" if lab == "Answer" else "C3"
            sections.append((lab, [([Q(pitches[i % 5])] * 4, [W(lh)])
                                   for i in range(n)]))
        rep = structure.audit(make("invention", sections))
        self.assertIn("tonal_arc", codes(rep))

    def test_semantic(self) -> None:
        sections = [("Exposition", [([Q("C5", "slurStart=true", "slurEnd=true")] * 4,
                                     [W("C3")]) for _ in range(4)]),
                    ("Answer", [([Q("G4")] * 4, [W("G2")]) for _ in range(4)]),
                    ("Episode1", [([Q("D5")] * 4, [W("D3")]) for _ in range(4)]),
                    ("Statement", [([Q("C5")] * 4, [W("C3")]) for _ in range(4)]),
                    ("Episode2", [([Q("E5")] * 4, [W("E3")]) for _ in range(4)]),
                    ("Stretto", [([Q("G4")] * 4, [W("G2")]) for _ in range(2)]),
                    ("Coda", [([Q("C5")] * 4, [W("C3")]) for _ in range(2)])]
        rep = structure.audit(make("invention", sections))
        self.assertTrue(any(d["code"].startswith("semantic.") for d in rep["defects"]))


class OrchestrationTest(unittest.TestCase):
    """档位编排本身：关得掉、推断不越权、豁免不是暗门。"""

    def test_all_three_new_scores_are_clean_under_their_own_spec(self) -> None:
        for name, key in (("invention-c.txt", "invention"),
                          ("blues-12.txt", "blues-12"),
                          ("etude-ostinato.txt", "etude-figure")):
            with self.subTest(score=name):
                rep = structure.audit(PIANO / name)
                self.assertEqual(rep["spec"], key)
                self.assertTrue(rep["explicit"])
                self.assertTrue(rep["strict"])
                self.assertEqual(rep["hard"], 0, rep["defects"])
                self.assertEqual(rep["warn"], 0, rep["defects"])

    def test_inference_gives_advice_not_verdict(self) -> None:
        rep = structure.audit(PIANO / "december-rain-v4.txt")
        self.assertFalse(rep["explicit"])
        self.assertFalse(any(d["level"] != "info" for d in rep["advisories"]))
        self.assertEqual(rep["hard"], 0)
        strict = structure.audit(PIANO / "december-rain-v4.txt",
                                 spec="nocturne-medium")
        self.assertTrue(strict["explicit"])
        self.assertGreater(strict["hard"], 0,
                           "显式声明后，同一份谱面必须按配方判缺陷")

    def test_exempt_codes_are_exact(self) -> None:
        self.assertEqual(structure.exempt_codes("blues-12"), {"cross_relation"})
        self.assertEqual(structure.exempt_codes("invention"), set())
        self.assertEqual(structure.exempt_codes("plainchant"),
                         {"phrase_missing", "dynamic_repeat", "cross_relation"})

    def test_generic_only_uses_fact_checks(self) -> None:
        rep = structure.audit("# title: 无头片段\n# voice: rh\nC5 d=1/4\n|\n")
        self.assertEqual(rep["spec"], "generic")
        self.assertEqual(
        set(rep["enabled"]),
        {"semantic", "density",
         "quality.silence_streak", "quality.dynamics_variety",
         "quality.register_utilization", "quality.register_collision",
         "quality.timbre_stagnation", "quality.parallel_fifths_octaves",
         "quality.phrase_continuation"})
        self.assertFalse(rep["strict"])

    def test_integer_duration_is_not_zero(self) -> None:
        """`d=1` 曾经被解析成 0.0，让所有「同时发声」判据在柱式和弦上空转。"""
        s = audit_sem.parse(read("block-chords.txt"))
        notes = [e for evs in s.voices.values() for e in evs if e.pitches]
        self.assertTrue(notes)
        self.assertTrue(all(e.dur > 0 for e in notes))
        self.assertTrue(any(abs(e.dur - 1.0) < 1e-9 for e in notes))

    def test_report_is_json_serialisable(self) -> None:
        import json
        rep = structure.audit(PIANO / "invention-c.txt")
        json.dumps(rep, ensure_ascii=False)
        self.assertIn("axes", rep)
        self.assertEqual(rep["axes"]["style"], "baroque")
        self.assertEqual(len(rep["blueprint"]), 7)


if __name__ == "__main__":
    unittest.main()
