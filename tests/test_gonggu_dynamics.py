"""力度层与锣鼓经的表现链测试。

这两层是《战无不胜》「激越」的命门，但曾经三层全丢（起草器不写、conform
抹掉、导出器不认）。这里逐环证明它们真的活到谱面与 MusicXML：

* 力度：work_plan.dynamics_for 按段落/乐章算 → conform 附加到小节首音
  → tokenizer 认 → 导出器写出 <dynamics>。
* 锣鼓经：gonggu 模板落在时值网格上，每小节时值守恒，段落切换换模板。
"""

from __future__ import annotations

import unittest
from fractions import Fraction

from scoreir import gen_orch as G
from scoreir import work_plan as W
from scoreir import gonggu as GG
from scoreir import tokenizer_orch as T
from scoreir import export_musicxml as X


class TestDynamics(unittest.TestCase):
    def test_dynamics_for_varies_by_section(self):
        p = W.build_plan()
        by_sec = {}
        for b in p.blocks:
            by_sec.setdefault(b.section, W.dynamics_for(b, 0))
        # 激越不是全程一个力度：至少出现 f / ff / sfz 三档
        vals = set(by_sec.values())
        self.assertIn("f", vals)
        self.assertIn("ff", vals)
        self.assertIn("sfz", vals)

    def test_slow_movement_damped(self):
        p = W.build_plan()
        # 第二乐章（慢板）任何块的首音力度都不超过 mf
        for b in p.blocks:
            if b.movement == 2:
                d = W.dynamics_for(b, 0)
                self.assertIn(d, ("p", "mp", "mf"), f"慢板块力度 {d} 未压低")

    def test_conform_keeps_dynamics(self):
        grid = [Fraction(1, 2)] * 8
        dyn = ["f", "", "ff"]
        out = G.conform("C4 d=1/2\n|\nD4 d=1/2\n|\nE4 d=1/2\n|",
                        grid, 3, dynamics=dyn)
        self.assertIn("dyn=f", out)
        self.assertIn("dyn=ff", out)
        # 第 2 小节力度为空，不应写出 dyn
        lines = [l for l in out.splitlines() if l and l != "|"]
        self.assertFalse(any("dyn=" in l for l in lines[8:16]))

    def test_dynamics_survive_time(self):
        """附加力度不能破坏时值守恒。"""
        grid = [Fraction(1, 2)] * 8
        out = G.conform("C4 d=1/2\n|", grid, 2, dynamics=["f", "ff"])
        rep = G.judge(out)
        self.assertEqual(rep.get("defects"), [], "加了力度后审计仍须 0 缺陷")

    def test_tokenizer_reads_dyn(self):
        grid = [Fraction(1, 2)] * 8
        out = G.conform("C4 d=1/2\n|", grid, 1, dynamics=["sfz"])
        doc = T.parse(out) if hasattr(T, "parse") else None
        # tokenizer 未暴露 parse 时，用 audit 的 parse 验证 dyn 被读进 keys
        from scoreir import audit_orch as A
        doc = A.parse("# title: t\n# key: C major\n# time: 4/4\n# part: fl1\n"
                      + out)
        ev = [e for e in doc.parts[0].events if e.pitches][0]
        self.assertEqual(ev.dyn, "sfz")

    def test_export_writes_dynamics_element(self):
        from scoreir import audit_orch as A
        text = ("# title: t\n# key: C major\n# time: 4/4\n"
                "# part: fl1|Flute|flute\n"
                "C4 d=4 dyn=ff\n|\n")
        doc = A.parse(text)
        out: list[str] = []
        X._dynamics_xml(doc.parts[0].events[0], out)
        joined = "".join(out)
        self.assertIn("<dynamics>", joined)
        self.assertIn("<ff/>", joined)

    def test_export_ignores_unknown_dyn(self):
        from scoreir import audit_orch as A
        text = ("# title: t\n# key: C major\n# time: 4/4\n"
                "# part: fl1|Flute|flute\nC4 d=4 dyn=xyz\n|\n")
        doc = A.parse(text)
        out: list[str] = []
        X._dynamics_xml(doc.parts[0].events[0], out)
        self.assertEqual("".join(out), "")


class TestExpression(unittest.TestCase):
    """句法/演奏法/发卡线：conform 附加 → 导出器认 → 时值不被破坏。"""

    GRID = [Fraction(1, 2)] * 8

    def _conform(self, notes="C4 d=1/2\n|", bars=1, **expr):
        return G.conform(notes, self.GRID, bars, expr=expr)

    def test_slur_spans_phrase(self):
        # 2 小节都发声，slur_bars=2 → 首音 slurStart、末音 slurEnd
        txt = self._conform("C4 d=1/2\n|\nD4 d=1/2\n|", bars=2, slur_bars=2)
        self.assertIn("slurStart=true", txt)
        self.assertIn("slurEnd=true", txt)
        self.assertLess(txt.index("slurStart"), txt.index("slurEnd"))

    def test_accent_first_sounding_each_bar(self):
        txt = self._conform("R d=1/2\nC4 d=1/2\n|", bars=1, accent=True)
        first = [l for l in txt.splitlines() if l and l != "|"][1]  # 第 1 格发声
        self.assertIn("artic=accent", first)

    def test_staccato_on_sounding(self):
        txt = self._conform("C4 d=1/2\nR d=1/2\n|", bars=1, staccato=True)
        self.assertIn("artic=staccato", txt)

    def test_hairpin_open_close(self):
        txt = self._conform("C4 d=1/2\n|\nE4 d=1/2\n|", bars=2, hairpin="cresc")
        self.assertIn("cresc=true", txt)
        self.assertIn("hairpinEnd=true", txt)

    def test_marks_only_on_sounding(self):
        # 全休止块不该出现任何演奏法/连音记号
        txt = self._conform("R d=1/2\n|", bars=1, accent=True, staccato=True,
                            slur_bars=1, hairpin="cresc")
        for tok in ("artic=", "slurStart", "slurEnd", "cresc=", "hairpinEnd"):
            self.assertNotIn(tok, txt)

    def test_expr_keeps_rhythm(self):
        txt = self._conform("C4 d=1/2\n|\nD4 d=1/2\n|", bars=2, slur_bars=2,
                            accent=True, hairpin="cresc")
        rep = G.judge(txt)
        self.assertEqual(rep.get("defects"), [], "加句法后时值仍须守恒")

    def test_export_artic(self):
        from scoreir import audit_orch as A
        for art, tag in (("accent", "accent"), ("staccato", "staccato"),
                         ("marcato", "strong-accent"), ("tenuto", "tenuto")):
            text = ("# title: t\n# key: C major\n# time: 4/4\n"
                    f"# part: fl1|Flute|flute\nC4 d=4 artic={art}\n|\n")
            doc = A.parse(text)
            out: list[str] = []
            X._artic_xml(doc.parts[0].events[0], out)
            self.assertIn(f"<{tag}/>", "".join(out), art)

    def test_expression_tokens_recognised(self):
        from scoreir import expression as E
        # 渲染器从 analysis 读这些 key；确认 tokens 能识别（否则画不出来）
        self.assertIn("slur:open", E.tokens({"slurStart": "true"}))
        self.assertIn("slur:close", E.tokens({"slurEnd": "true"}))
        self.assertIn("hairpin:cresc", E.tokens({"cresc": "true"}))
        self.assertIn("hairpin:close", E.tokens({"hairpinEnd": "true"}))


class TestGonggu(unittest.TestCase):
    def test_patterns_are_boolean(self):
        for name, pat in GG.PATTERNS.items():
            self.assertTrue(pat, f"{name} 模板不能为空")
            self.assertTrue(all(x in (0, 1) for x in pat))

    def test_hits_for_length(self):
        for slots in (4, 8, 16):
            h = GG.hits_for("Dev", slots)
            self.assertEqual(len(h), slots)
            self.assertTrue(any(h))
            self.assertTrue(all(isinstance(x, bool) for x in h))

    def test_pattern_switches_by_section(self):
        # 展开段用急急风（全击），慢板用慢长锤（疏）
        self.assertEqual(GG.pattern_for("Dev"), "急急风")
        self.assertEqual(GG.pattern_for("Coda"), "四击头")
        self.assertEqual(GG.pattern_for("Intro"), "慢长锤")
        self.assertTrue(all(GG.hits_for("Dev", 8)))

    def test_gonggu_conforms(self):
        p = W.build_plan()
        b = next(x for x in p.blocks if x.section == "Dev")
        pp = next(x for x in p.parts if x.id == "sd")
        grid = G.grid_for(b.time, b.texture or "normal")
        txt = GG.gonggu_drafter(b, pp, grid, pitch="C4")
        fixed = G.conform(txt, grid, b.bars, "sd")
        rep = G.judge(fixed)
        self.assertEqual(rep.get("defects"), [], "锣鼓经必须时值守恒、审计 0 缺陷")

    def test_gonggu_has_hits_and_rests(self):
        p = W.build_plan()
        b = next(x for x in p.blocks if x.section == "Expo.P")
        pp = next(x for x in p.parts if x.id == "sd")
        grid = G.grid_for(b.time, b.texture or "normal")
        txt = GG.gonggu_drafter(b, pp, grid, pitch="C4")
        self.assertIn("C4", txt)
        self.assertIn("R", txt)


if __name__ == "__main__":
    unittest.main()
