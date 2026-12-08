"""语义审计的判据自检。

这个文件守的是**判据本身**，不是某一首曲子：

1. 每一条判据都要有一个能触发它的样本。没有样本的判据等于没有判据 —— 它永远报零，
   看起来像"没问题"，而真正的问题是"没人量过"。
2. 每一条判据都要有一个**不该触发**的近似样本。只会报警的判据不可信：它可能对一切
   都报警，用"记得修"来掩盖"根本没判对"。
3. 交付语料必须零缺陷。这条是唯一一条和具体曲子绑定的断言，放这里是为了让"改判据
   改到旧曲子变红"立刻可见。
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import audit_sem

ROOT = Path(__file__).resolve().parent.parent

HEAD = "# key: C minor\n# time: 3/4\n# voice: rh\n"


def score(body: str, form: str = "", voice: str = "rh") -> str:
    head = HEAD.replace("# voice: rh", f"# voice: {voice}")
    if form:
        head += f"# form: {form}\n"
    return head + body


# 每条判据一个最小样本。故意写得极短 —— 样本越短，判据到底在判什么就越清楚。
FIXTURES: dict[str, str] = {
    "tie_across_rest": score("C5 d=1/4 tie=true\n|\nR d=1/4\nC5 d=1/2\n|\n"),
    "tie_wrong_pitch": score("C5 d=1/2 tie=true\n|\nD5 d=1/2\n|\n"),
    "tie_dangling": score("C5 d=3/4 tie=true\n|\n"),
    "slur_single_note": score("C5 d=3/4 slurStart=true slurEnd=true\n|\n"),
    "slur_on_rest": score("R d=3/4 slurStart=true\n|\nR d=3/4 slurEnd=true\n|\n"),
    "slur_across_phrase": score(
        "C5 d=1/4 slurStart=true\nD5 d=1/4 phrase=true\nE5 d=1/2 slurEnd=true\n|\n"),
    "slur_across_section": score(
        "C5 d=3/4 slurStart=true\n|\nD5 d=3/4\n|\nE5 d=3/4 slurEnd=true\n|\n",
        form="A(1)-B(1)-C(1)"),
    "hairpin_without_target": score(
        "C5 d=3/4 cresc=true\n|\nD5 d=3/4\n|\nE5 d=3/4 hairpinEnd=true\n|\n"),
    "hairpin_inverted": score(
        "C5 d=3/4 dyn=p cresc=true\n|\nD5 d=3/4\n|\nE5 d=3/4 dyn=pp hairpinEnd=true\n|\n"),
    "dynamic_repeat": score("C5 d=3/4 dyn=f\n|\nD5 d=3/4 dyn=f\n|\n"),
    "phrase_missing": score(
        "C5 d=3/4 phrase=true\n|\nD5 d=3/4\n|\nE5 d=3/4 phrase=true\n|\nF5 d=3/4 phrase=true\n|\n",
        form="A(2)-B(2)"),
    # 两声部同时把同一个音名写成不同的升降号：左手 E♭、右手 E♮
    "cross_relation": (HEAD + "E5 d=3/4\n|\n# voice: lh\nEb4 d=3/4\n|\n"),
    # 踏板与装饰音：每条只触发自己。pedal_repeat 末尾必须补一次 up，
    # 否则会顺带触发 pedal_dangling，样本就不「最小」了。
    "pedal_invalid": score("C5 d=3/4 ped=sideways\n|\n"),
    "pedal_unmatched": score("C5 d=3/4 ped=up\n|\n"),
    "pedal_dangling": score("C5 d=3/4 ped=down\n|\n"),
    "pedal_repeat": score(
        "C5 d=3/4 ped=down\n|\nD5 d=3/4 ped=down\n|\nE5 d=3/4 ped=up\n|\n"),
    "ornament_unknown": score("C5 d=3/4 orn=wobble\n|\n"),
    "ornament_on_rest": score("R d=3/4 orn=trill\n|\n"),
    "grace_same_pitch": score("C5 d=3/4 orn=grace:C5\n|\n"),
    # 跨谱表：写了不存在的谱表名（渲染器会静默忽略，只有这里能报出来）
    "staff_invalid": score("C5 d=3/4 staff=alto\n|\n"),
    # 声明跨谱表，但指向的正是本行谱表 —— 跨了个寂寞
    "crossstaff_redundant": score("C5 d=3/4 staff=treble\n|\n"),
    # 右手 C5 本来就贴着高音谱表；跨到低音谱表要挂 4 根加线，越跨越远
    "crossstaff_excess": score("C5 d=3/4 staff=bass\n|\n"),
}

# 近似样本：写法上像有问题，实际上完全合法。判据必须**不报**。
NEAR_MISSES: dict[str, str] = {
    # 圆滑线正好在换气点上结束 —— 这是"句子在这里收"，不是"跨过去"
    "slur_ends_on_phrase": score(
        "C5 d=1/4 slurStart=true\nD5 d=1/4\nE5 d=1/2 slurEnd=true phrase=true\n|\n"
        "F5 d=3/4 phrase=true\n|\n", form="A(1)-B(1)"),
    # 渐强的落点写在收尾那一小节里，方向也对
    "hairpin_with_target": score(
        "C5 d=3/4 dyn=p cresc=true\n|\nD5 d=3/4\n|\nE5 d=3/4 dyn=f hairpinEnd=true\n|\n"),
    # 跨小节的同音连音：两端音高完全一致，只是中间隔了一条小节线
    "tie_over_barline": score("A4+C5 d=1/2 tie=true\n|\nA4+C5 d=1/2\n|\n"),
    # 同一个字母、不同的升降，但**不同时响**：这是半音进行，不是矛盾
    "same_letter_but_sequential": (
        HEAD + "Eb5 d=1/4\nR d=1/2\n|\n# voice: lh\nR d=1/2\nE4 d=1/4\n|\n"),
    # 完整的踏板段 + 合法的倚音 / 颤音：不该报任何缺陷
    "pedal_and_ornaments_are_clean": score(
        "C5 d=1/4 ped=down orn=grace:D5\nE5 d=1/4 orn=trill\nG5 d=1/4 ped=up\n|\n"),
    # change 是「抬 + 立刻踩」，本身合法，不该被当成 unmatched
    "pedal_change_is_legal": score(
        "C5 d=1/4 ped=down\nE5 d=1/4 ped=change\nG5 d=1/4 ped=up\n|\n"),
    # 中央 C 到两片谱表的距离一样（各挂 1 根加线）：跨与不跨都合理，不该报
    "crossstaff_middle_c_is_neutral": score("C4 d=3/4 staff=bass\n|\n"),
    # 左手写进高音谱表：E4 在高音谱表是底线（0 根加线），本行要 2 根 —— 正是跨谱表的用途
    "crossstaff_up_into_treble": (
        "# key: C Major\n# time: 3/4\n# voice: lh\nE4 d=3/4 staff=treble\n|\n"),
}


class FixtureTest(unittest.TestCase):
    def test_every_code_has_a_triggering_fixture(self) -> None:
        self.assertEqual(set(FIXTURES), set(audit_sem.CODES),
                         "判据与样本必须一一对应：新增判据要同时给样本")

    def test_each_fixture_triggers_its_own_code(self) -> None:
        for code, text in FIXTURES.items():
            with self.subTest(code=code):
                res = audit_sem.audit(text)
                self.assertIn(code, [d["code"] for d in res["defects"]],
                              f"{code} 的样本没能触发它：{res['byCode']}")

    def test_fixtures_are_minimal(self) -> None:
        # 一条判据的样本不该顺带触发另外三条判据：那说明样本写得太杂，
        # 以后判据出错时也分不清是谁的锅
        for code, text in FIXTURES.items():
            with self.subTest(code=code):
                codes = {d["code"] for d in audit_sem.audit(text)["defects"]}
                self.assertEqual(codes, {code}, f"{code} 的样本还触发了 {codes - {code}}")

    def test_near_misses_are_clean(self) -> None:
        for name, text in NEAR_MISSES.items():
            with self.subTest(name=name):
                res = audit_sem.audit(text)
                self.assertEqual(res["defects"], [], f"{name} 是合法写法，不该报缺陷")


class CrossRelationTest(unittest.TestCase):
    """交叉关系只看**同时发声**。"""

    def test_octave_apart_still_conflicts(self) -> None:
        text = HEAD + "E5 d=3/4\n|\n# voice: lh\nEb2 d=3/4\n|\n"
        codes = [d["code"] for d in audit_sem.audit(text)["defects"]]
        self.assertIn("cross_relation", codes, "隔两个八度仍是同一个音级")

    def test_same_accidental_is_fine(self) -> None:
        text = HEAD + "E5 d=3/4\n|\n# voice: lh\nE3 d=3/4\n|\n"
        self.assertEqual(audit_sem.audit(text)["defects"], [])

    def test_enharmonic_spelling_is_not_this_defect(self) -> None:
        """F♮ 与 E♯ 是同一个键，但不是同一个音级的两个答案 —— 归同音异名管，不归这里。"""
        text = HEAD + "F5 d=3/4\n|\n# voice: lh\nE#2 d=3/4\n|\n"
        codes = [d["code"] for d in audit_sem.audit(text)["defects"]]
        self.assertNotIn("cross_relation", codes)


class ParseTest(unittest.TestCase):
    def test_reads_headers_voices_and_bars(self) -> None:
        s = audit_sem.parse(score("C5 d=1/2\nE5 d=1/4\n|\nG5 d=3/4\n|\n"))
        self.assertEqual(s.bars, 2)
        self.assertEqual(s.headers["key"], "C minor")
        self.assertEqual(len(s.voices["rh"]), 3)
        self.assertEqual(s.voices["rh"][0].pitches, ["C5"])

    def test_chord_is_one_event(self) -> None:
        s = audit_sem.parse(score("C5+E5+G5 d=3/4\n|\n"))
        self.assertEqual(len(s.voices["rh"]), 1)
        self.assertEqual(s.voices["rh"][0].pitches, ["C5", "E5", "G5"])

    def test_form_is_expanded_to_measure_ranges(self) -> None:
        s = audit_sem.parse(score("C5 d=3/4\n|\n", form="Intro(2)-A(3)-Coda(1)"))
        self.assertEqual(s.form, [("Intro", 0, 1), ("A", 2, 4), ("Coda", 5, 5)])

    def test_no_form_means_no_form_dependent_checks(self) -> None:
        s = audit_sem.parse(score("C5 d=3/4 phrase=true\n|\n"))
        self.assertEqual(s.form, [])
        self.assertEqual(audit_sem.audit(s)["defects"], [])

    def test_two_voices_are_kept_apart(self) -> None:
        text = (score("C5 d=3/4\n|\n") + "# voice: lh\nC3 d=3/4\n|\n")
        s = audit_sem.parse(text)
        self.assertEqual(set(s.voices), {"rh", "lh"})
        self.assertEqual(len(s.voices["lh"]), 1)


class CorpusTest(unittest.TestCase):
    """交付语料必须是干净的。改判据把旧曲子改成红的，这里会立刻响。

    v3.0 起「干净」要按曲类档位说：布鲁斯的 ♭3 与 ♮3 同时响是蓝调音，
    那一档显式关闭了 cross_relation，语义层报出来的警告不算缺陷。但豁免
    必须是**显式声明**的、且只豁免指定的 code —— 推断档位一律不给豁免。
    """

    def test_delivered_scores_are_semantically_clean(self) -> None:
        from scoreir import structure

        paths = sorted((ROOT / "corpus" / "scores" / "piano").glob("*.txt"))
        self.assertTrue(paths, "语料目录空了？")
        for path in paths:
            with self.subTest(score=path.name):
                res = audit_sem.audit_file(path)
                self.assertEqual(res["serious"], 0,
                                 f"{path.name} 有硬缺陷："
                                 f"{[d['detail'] for d in res['defects'] if d['severity'] == 'serious']}")
                exempt = set(structure.audit(path)["exemptSemanticCodes"])
                left = [d for d in res["defects"] if d["code"] not in exempt]
                self.assertEqual(left, [],
                                 f"{path.name} 有未被档位豁免的警告："
                                 f"{[d['detail'] for d in left]}")

    def test_exemption_is_real_not_a_noop(self) -> None:
        """豁免不能是空转：布鲁斯必须真的写出蓝调交叉关系，且只豁免这一条。"""
        from scoreir import structure

        path = ROOT / "corpus" / "scores" / "piano" / "blues-12.txt"
        res = audit_sem.audit_file(path)
        self.assertGreater(res["byCode"].get("cross_relation", 0), 0,
                           "谱面里没有蓝调交叉关系，豁免就变成了没有意义的开关")
        rep = structure.audit(path)
        self.assertTrue(rep["explicit"], "布鲁斯必须显式声明档位")
        self.assertEqual(rep["exemptSemanticCodes"], ["cross_relation"])
        self.assertEqual(rep["hard"], 0)
        self.assertEqual(rep["warn"], 0)

    def test_inferred_scores_get_no_exemption(self) -> None:
        """没声明档位就不给豁免，否则「推断」会变成绕过判据的暗门。"""
        from scoreir import structure

        path = ROOT / "corpus" / "scores" / "piano" / "night-voyage.txt"
        rep = structure.audit(path)
        self.assertFalse(rep["explicit"])
        self.assertEqual(rep["exemptSemanticCodes"], [])


if __name__ == "__main__":
    unittest.main()
