"""审计器的回归测试。

这里最要紧的一条是「三页 A4 必须零缺陷」：它不是风格检查，是把「弧线不许穿过小节号」
这类以前只能靠人眼发现的问题钉死成断言。改之前那条硬缺陷出现过 3 次（第 20、32、61 小节），
肉眼在一整页里看不出来，缩小到 300 dpi 才算得上「明显」。
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scoreir import audit

ROOT = Path(__file__).resolve().parents[1]
V4 = ROOT / "examples" / "rendered_scores" / "december-rain-v4"


def svg(body: str, w: int = 1000, h: int = 2000) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}">'
            f'<style>.mnum {{ font-size: 13px; }} .mus {{ font-size: 22px; }}</style>'
            f'{body}</svg>')


def head(cx: float, cy: float, rx: float = 6.8) -> str:
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{rx * 0.68}" fill="#111827"/>'


def arc(xa: float, ya: float, cx: float, cy: float, xb: float, yb: float) -> str:
    return f'<path d="M {xa} {ya} Q {cx} {cy} {xb} {yb}" fill="none" stroke="#111827"/>'


def barnum(x: float, y: float, s: str = "20") -> str:
    return f'<text x="{x}" y="{y}" class="mnum" text-anchor="middle">{s}</text>'


def staff(y0: float, x0: float = 0, x1: float = 900) -> str:
    return "".join(f'<line x1="{x0}" y1="{y0 + i * 12}" x2="{x1}" y2="{y0 + i * 12}" '
                   f'stroke="#374151" stroke-width="0.9"/>' for i in range(5))


class OverlapTest(unittest.TestCase):
    def test_two_noteheads_on_each_other_are_caught(self) -> None:
        rep = audit.audit(svg(head(100, 100) + head(104, 102)))
        self.assertEqual(rep["byCode"].get("notehead_overlap"), 1)
        self.assertFalse(rep["ok"])

    def test_chord_second_apart_is_not_an_overlap(self) -> None:
        # 和弦里相邻二度的两个符头错位 12px：外框高 9.2px，不该相交
        rep = audit.audit(svg(head(100, 100) + head(100, 112)))
        self.assertNotIn("notehead_overlap", rep["byCode"])

    def test_rest_glyph_on_a_notehead_is_caught(self) -> None:
        rep = audit.audit(svg(head(100, 100) +
                              '<text x="100" y="104" class="mus" text-anchor="middle">'
                              '\U0001D13D</text>'))
        self.assertIn("glyph_overlap_notehead", rep["byCode"])


class ArcTest(unittest.TestCase):
    def test_arc_through_a_notehead_is_caught(self) -> None:
        # 弧顶 (300,150) 正好落在符头里
        rep = audit.audit(svg(head(300, 150) + arc(100, 300, 300, 0, 500, 300)))
        self.assertIn("arc_runs_into_notehead", rep["byCode"])

    def test_arc_over_the_notes_is_fine(self) -> None:
        # 音符在谱表里，弧在它们上方 100px：不该报
        rep = audit.audit(svg(head(100, 300) + head(500, 300) +
                              arc(100, 280, 300, 100, 500, 280)))
        self.assertNotIn("arc_runs_into_notehead", rep["byCode"])

    def test_sagitta_is_measured_not_guessed(self) -> None:
        # 两端等高 300，控制点 100 → 真实拱高 (300+100)/2 - 300 ... 见下
        rep = audit.audit(svg(arc(100, 300, 300, 100, 500, 300)))
        # 二次贝塞尔中点 = 0.25*300 + 0.5*100 + 0.25*300 = 200 → 拱高 100
        self.assertAlmostEqual(rep["sagittaMean"], 100.0, places=1)


class BarnumTest(unittest.TestCase):
    def test_bar_number_cut_by_arc_is_serious(self) -> None:
        # 字基线 150 → 字身 140.6…152.6；弧顶也到 150，正穿过字身
        rep = audit.audit(svg(barnum(300, 150) + arc(100, 300, 300, 0, 500, 300)))
        self.assertEqual(rep["byCode"].get("barnum_arc_close"), 1)
        self.assertEqual(rep["serious"], 1)

    def test_bar_number_above_the_arc_is_fine(self) -> None:
        # 字号挪到 120，弧顶 200：间隔够，不该报
        rep = audit.audit(svg(barnum(300, 120) + arc(100, 300, 300, 100, 500, 300)))
        self.assertNotIn("barnum_arc_close", rep["byCode"])

    def test_long_arc_bbox_does_not_cause_false_positive(self) -> None:
        # 跨三小节的长弧：外框纵跨整个拱高，但曲线本身离小节号很远。
        # 用外框比就会误报，用取样点比才正确 —— 这条测试就是钉住「必须取样」。
        body = (barnum(300, 120) +
                arc(100, 400, 500, 300, 900, 400))
        rep = audit.audit(svg(body))
        self.assertNotIn("barnum_arc_close", rep["byCode"])


class SystemTest(unittest.TestCase):
    def test_grand_staff_counts_as_one_system(self) -> None:
        body = staff(100) + staff(226)      # 上片 100…148，下片 226…274
        doc = audit.parse_svg(svg(body))
        self.assertEqual(len(doc.systems), 1)

    def test_single_staff_counts_as_a_system(self) -> None:
        # 单谱表曲子（长笛、民歌）也必须有系统，否则单行谱的审计就是空转。
        # 判据是「成组的 4 条以上平行线」，不是「必须有两片谱表」。
        doc = audit.parse_svg(svg(staff(100)))
        self.assertEqual(len(doc.systems), 1)

    def test_isolated_line_is_not_a_system(self) -> None:
        # 页眉那类单根浅色分隔线不能被当成谱表
        doc = audit.parse_svg(svg(
            '<line x1="0" y1="40" x2="2408" y2="40" stroke="#E5E7EB" stroke-width="2"/>'))
        self.assertEqual(len(doc.systems), 0)

    def test_ledger_steps_measured_from_nearest_staff(self) -> None:
        doc = audit.parse_svg(svg(staff(100) + staff(226)))
        s = doc.systems[0]
        self.assertEqual(s.ledger_steps(124), 0)     # 谱表内
        self.assertEqual(s.ledger_steps(160), 1)     # 下沿 148 之外 12px
        self.assertEqual(s.ledger_steps(184), 3)     # 再往下 3 条


def grand(y: float) -> str:
    """一个大谱表：两片谱表，间隔 78px（与渲染器一致）。"""
    return staff(y) + staff(y + 126)


# 每种缺陷一份「必须被抓到」的样本。
#
# 这张表是审计器可信度的**分母**：某个代码没在这里出现，就等于宣称「它永远不会报」，
# 那种代码在覆盖率统计里恒为零，看起来像「这类问题不存在」，实际上只是没人验证过。
# `test_every_code_has_a_fixture` 会盯着这张表和 audit.CODES 一致。
FIXTURES: dict[str, str] = {
    # 两个符头咬在一起
    "notehead_overlap": head(100, 100) + head(104, 102),
    # 休止符字形压在符头上
    "glyph_overlap_notehead": head(100, 100) +
        '<text x="100" y="104" class="mus" text-anchor="middle">\U0001D13D</text>',
    # 弧顶正好落在符头里
    "arc_runs_into_notehead": head(300, 150) + arc(100, 300, 300, 0, 500, 300),
    # 小节号被弧线穿过
    "barnum_arc_close": barnum(300, 150) + arc(100, 300, 300, 0, 500, 300),
    # 两行的墨迹在中缝里咬住（上行的低音下探 349.6，下行的高音上探 346.4）
    "system_overlap": grand(100) + grand(420) + head(120, 345) + head(600, 351),
    # 两行只隔 0.8px：没碰上，但 300dpi 下已经粘在一起
    "system_tight": grand(100) + grand(420) + head(120, 340) + head(600, 350),
    # 一个系统里塞了跨两个八度的音
    "system_crowded": grand(100) + head(120, 100) + head(300, 440),
    # 一个音挂 8 根加线
    "ledger_excess": grand(100) + head(300, 380),
    # 页底 90% 是空白
    "page_bottom_empty": staff(100),
    # 踏板线画进谱表：data-role 不会被形状分类成第六条谱线，但仍要判它在哪
    "pedal_overlaps_staff": staff(100) +
        '<path d="M 100 110 L 300 118 L 300 124" data-role="pedal" '
        'fill="none" stroke="#111827"/>',
    # 踏板记号掉到所有系统版面之外
    "pedal_outside_system": grand(100) +
        '<path d="M 100 1900 L 300 1900" data-role="pedal" '
        'fill="none" stroke="#111827"/>',
    # 装饰音符号压住它所装饰的符头
    "ornament_overlaps_notehead": head(100, 100) +
        '<path d="M 90 95 L 110 105" data-role="ornament" '
        'fill="none" stroke="#111827"/>',
    # 跨谱表的音落在目标谱表之外，却没有一根加线托着它：
    # 这是"换了谱表但忘了换加线基准"的病征，符头会孤零零悬在两片谱表之间
    "crossstaff_ledger_missing": grand(100) +
        '<ellipse cx="300" cy="76" rx="6.8" ry="4.62" fill="#111827" data-cross="1"/>',
}


class DetectorVerifiedTest(unittest.TestCase):
    """检测器自身得先被验证过，才有资格去判别人的错。

    实测教训：`system_overlap` / `system_tight` 写了两周、跑了上百次审计，
    一次都没触发过 —— 不是谱面没问题，是它们各扩 ±90px 取墨，窗口重叠时同一个墨迹
    会跟自己比间距，间距恒为负：`tight` 永远报不出来，`overlap` 一有音落进中缝就误报。
    没有这条测试，这个洞会一直躺在「全部通过」里。
    """

    def test_every_code_has_a_fixture(self) -> None:
        self.assertEqual(set(FIXTURES), set(audit.CODES),
                         "新增缺陷类型必须同时给出能触发它的样本")

    def test_every_code_actually_fires(self) -> None:
        for code, body in FIXTURES.items():
            with self.subTest(code=code):
                rep = audit.audit(svg(body))
                self.assertIn(code, rep["byCode"],
                              f"{code} 的样本没能触发它：{rep['byCode']}")

    def test_overlap_and_tight_do_not_share_a_sample(self) -> None:
        # 两条判据必须分得开：同一份样本只能落进其中一档，否则阈值形同虚设
        overlap = audit.audit(svg(FIXTURES["system_overlap"]))["byCode"]
        tight = audit.audit(svg(FIXTURES["system_tight"]))["byCode"]
        self.assertIn("system_overlap", overlap)
        self.assertNotIn("system_tight", overlap)
        self.assertIn("system_tight", tight)
        self.assertNotIn("system_overlap", tight)

    def test_one_note_in_the_gutter_is_not_an_overlap(self) -> None:
        # 中缝里只有一个音时，它没有"对面那个音"，不该报系统重叠
        body = grand(100) + grand(420) + head(120, 347)
        self.assertNotIn("system_overlap", audit.audit(svg(body))["byCode"])
        self.assertNotIn("system_tight", audit.audit(svg(body))["byCode"])


class RealDeliverableTest(unittest.TestCase):
    """交付件的硬约束。这三份 PDF/PNG 是对外承诺，谱面缺陷必须为零。"""

    def setUp(self) -> None:
        self.files = sorted(V4.glob("*.svg"))
        if not self.files:
            self.skipTest("没有第四稿成品")

    def test_three_pages(self) -> None:
        self.assertEqual(len(self.files), 3)

    def test_no_defects_on_any_page(self) -> None:
        rep = audit.audit_many(self.files)
        self.assertTrue(rep["ok"], f"硬缺陷：{rep['byCode']}")
        self.assertEqual(rep["serious"], 0, f"硬缺陷：{rep['byCode']}")

    def test_structure_is_recognised(self) -> None:
        # 每页满载 7–8 个系统（页面预算是 8，末页按篇幅均衡）、有符头有弧线有小节号
        # —— 分类失败会让上面那条测试变成空转。
        total = 0
        for f in self.files:
            rep = audit.audit_file(f)
            self.assertTrue(7 <= rep["systems"] <= 8, f"{f.name} 认出了 {rep['systems']} 个系统")
            self.assertGreater(rep["objects"].get("notehead", 0), 100, f.name)
            self.assertGreater(rep["objects"].get("arc", 0), 0, f.name)
            self.assertGreater(rep["objects"].get("barnum", 0), 10, f.name)
            total += rep["systems"]
        # 77 小节排满三页，系统数不能凭空多出一个或少一个
        self.assertEqual(total, 22)

    def test_page_is_filled(self) -> None:
        for f in self.files:
            rep = audit.audit_file(f)
            self.assertLess(rep["bottomRatio"], 0.05, f"{f.name} 页底空太多")


if __name__ == "__main__":
    unittest.main()
