"""许可门禁的判据必须证明「会报」。

这个项目栽过几次同样的坑：判据写好了、跑出来零命中，看起来像「没问题」，
实际上判据根本没在判。所以这里每条拒收理由都要有一条能触发它的样本，
而且要有一条**不该报**的对照样本 —— 只测正例的测试挡不住「把一切都拒掉」
这种实现。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "corpus"))

import license_gate as G  # noqa: E402


def rec(composer="", title="", rights=""):
    return {"composer": composer, "title": title, "rights": rights}


class TestNormalize(unittest.TestCase):
    def test_german_eszett(self):
        """ß 不换 ss 的话，Süßmayr 会被查成 'su mayr'，永远放行不了。"""
        self.assertEqual(G.normalize("Franz Xaver Süßmayr"), "franz xaver sussmayr")

    def test_diacritics_folded(self):
        self.assertEqual(G.normalize("G. F. Händel"), "g f handel")
        self.assertEqual(G.normalize("Antonín Dvořák"), "antonin dvorak")

    def test_life_years_stripped(self):
        self.assertEqual(G.normalize("Claude Debussy(1862 – 1918)"), "claude debussy")

    def test_opus_number_stripped(self):
        self.assertEqual(G.normalize("J. Sibelius Op. 26"), "j sibelius")

    def test_cyrillic_transliterated(self):
        self.assertIn("lvov", G.normalize("Алексей Фёдорович Львов"))

    def test_trailing_year_stripped(self):
        self.assertEqual(G.normalize("Henri F. Hemy, 1864"), "henri f hemy")


class TestLookup(unittest.TestCase):
    def test_known_pd(self):
        self.assertEqual(G.lookup("Wolfgang Amadeus Mozart"), ("wolfgang amadeus mozart", 1791))

    def test_comma_order(self):
        self.assertIsNotNone(G.lookup("Mozart, Wolfgang Amadeus"))

    def test_initials(self):
        self.assertIsNotNone(G.lookup("J. S. Bach"))
        self.assertIsNotNone(G.lookup("W. A. Mozart"))

    def test_unknown_is_none(self):
        """认不出就必须返回 None —— 宁可漏收，不可把在世作曲家当公有领域。"""
        for name in ("John Williams", "Joe Hisaishi", "John Rutter",
                     "Nobuo Uematsu", "Toby Fox", "Coldplay", "eatondo", "Composer"):
            self.assertIsNone(G.lookup(name), name)


class TestCollaboration(unittest.TestCase):
    def test_all_pd_collaborators(self):
        found, missing = G.lookup_all("Bach")
        self.assertTrue(found)
        self.assertEqual(missing, [])

    def test_one_unknown_collaborator_blocks(self):
        """合编里只要有一人认不出，整份谱就不能放行。"""
        found, missing = G.lookup_all("Bach/JCS/TAB")
        self.assertTrue(found)
        self.assertTrue(missing)

    def test_collab_rejected_end_to_end(self):
        r = G.judge(rec(composer="Bach/JCS/TAB", title="Bachwards"))
        self.assertEqual(r["verdict"], "reject")
        self.assertTrue(any("合编" in x for x in r["reasons"]), r["reasons"])


class TestJudgeRejects(unittest.TestCase):
    """每条拒收判据各有一个能触发它的样本。"""

    def test_rights_claim(self):
        r = G.judge(rec(composer="Koji Kondo", title="Legend of Zelda",
                        rights="©1986 Nintendo"))
        self.assertEqual(r["verdict"], "reject")
        self.assertTrue(any("版权主张" in x for x in r["reasons"]))

    def test_rights_claim_beats_pd_composer(self):
        """即使作曲已进公有领域，rights 写 © 就说明编曲/制谱有人主张权利。"""
        r = G.judge(rec(composer="J. S. Bach", title="SECONDA PARTE",
                        rights="Copyright © 2009 by the Choral Public"))
        self.assertEqual(r["verdict"], "reject")

    def test_composer_not_yet_pd(self):
        r = G.judge(rec(composer="Shostakovich", title="Symphony"))
        self.assertEqual(r["verdict"], "reject")
        self.assertTrue(any("未满" in x for x in r["reasons"]))

    def test_malcolm_arnold(self):
        r = G.judge(rec(composer="Malcolm Arnold, op. 59", title="Four Scottish Dances"))
        self.assertEqual(r["verdict"], "reject")

    def test_arranger_blocks(self):
        r = G.judge(rec(composer="W. A. Mozart arr. Gerard Antolín", title="X"))
        self.assertEqual(r["verdict"], "reject")
        self.assertTrue(any("编曲" in x for x in r["reasons"]))

    def test_portuguese_orchestration_blocks(self):
        """葡语 Orquestração 漏掉的话，编曲者的版权就被当空气了。"""
        r = G.judge(rec(composer="Orquestração:Mizael Feijoada",
                        title="Mahler/Rainha/Marcha"))
        self.assertEqual(r["verdict"], "reject")

    def test_commercial_title(self):
        r = G.judge(rec(composer="Joe Hisaishi", title="Kiki's Delivery Service"))
        self.assertEqual(r["verdict"], "reject")
        self.assertTrue(any("商业作品" in x for x in r["reasons"]))

    def test_unknown_composer_no_rights(self):
        """查不到 ≠ 没有版权。"""
        r = G.judge(rec(composer="", title="666"))
        self.assertEqual(r["verdict"], "reject")
        self.assertTrue(any("无法证明" in x for x in r["reasons"]))

    def test_modern_composer_no_rights(self):
        r = G.judge(rec(composer="John Rutter", title="Toccata in Seven"))
        self.assertEqual(r["verdict"], "reject")


class TestJudgeKeeps(unittest.TestCase):
    """对照样本：不该拒的不能拒。"""

    def test_classical_composer(self):
        r = G.judge(rec(composer="Ludwig van Beethoven", title="Symphony No. 9",
                        rights="OpenScore (CC0)"))
        self.assertEqual(r["verdict"], "keep", r["reasons"])

    def test_bare_composer_no_rights(self):
        """作曲者明确 PD、rights 空 —— 放行（rights 空不等于有人主张）。"""
        r = G.judge(rec(composer="Johann Sebastian Bach", title="Gloria"))
        self.assertEqual(r["verdict"], "keep", r["reasons"])

    def test_rights_pd_without_composer(self):
        r = G.judge(rec(composer="", title="Non Credo",
                        rights="Domaine public vivant (CC-0)"))
        self.assertEqual(r["verdict"], "keep", r["reasons"])

    def test_title_inference_is_labelled(self):
        """从标题推断出来的放行，必须在 basis 里写明是推断。"""
        r = G.judge(rec(composer="", title="Alexander Borodin - In the Steppes"))
        self.assertEqual(r["verdict"], "keep", r["reasons"])
        self.assertIn("推断", r["basis"])


class TestYearBoundary(unittest.TestCase):
    def test_boundary_is_current_year(self):
        """门槛随年份走：Sibelius 1957 在 2026 未满 70 年，2027 才满。"""
        old = G.CURRENT_YEAR
        try:
            G.CURRENT_YEAR = 2026
            self.assertEqual(G.judge(rec(composer="Sibelius"))["verdict"], "reject")
            G.CURRENT_YEAR = 2027
            self.assertEqual(G.judge(rec(composer="Sibelius"))["verdict"], "keep")
        finally:
            G.CURRENT_YEAR = old


class TestNoSilentDrop(unittest.TestCase):
    def test_every_verdict_has_reason_or_basis(self):
        """每份谱都要有判定依据 —— 不许出现「没说为什么就拒/就放」。"""
        samples = [
            rec(composer="Wolfgang Amadeus Mozart"),
            rec(composer="John Williams", title="Jurassic Park"),
            rec(composer="", title=""),
            rec(composer="Bach/JCS/TAB"),
        ]
        for s in samples:
            r = G.judge(s)
            self.assertTrue(r["reasons"] or r["basis"], r)


if __name__ == "__main__":
    unittest.main()
