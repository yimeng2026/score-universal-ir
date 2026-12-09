"""生产链路升级回归测试：断点续渲判定、PDF 缓存跳过、展开部瘦身阶梯。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scoreir import pdfmerge
from scoreir import work_plan as W
from tools import render_zhan as RZ


class TestProductionPipeline(unittest.TestCase):
    def test_resume_detection_parts_and_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            # 1. 未创建目录 → False
            self.assertFalse(RZ.is_part_done(out, "fl1"))
            self.assertFalse(RZ.is_score_done(out, 1))

            # 2. 有成品但残留半截单页 *_p*.pdf → False（不能误判为完成）
            p_dir = out / "parts-pdf" / "fl1"
            p_dir.mkdir(parents=True)
            (p_dir / "part-fl1.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
            (p_dir / "part-fl1_p002.pdf").write_bytes(b"%PDF-1.4\n")
            self.assertFalse(RZ.is_part_done(out, "fl1"))

            # 3. 删掉半截单页后 → True
            (p_dir / "part-fl1_p002.pdf").unlink()
            self.assertTrue(RZ.is_part_done(out, "fl1"))

            # 4. 总谱同理
            mv_dir = out / "score-mv1"
            mv_dir.mkdir(parents=True)
            (mv_dir / "score-mv1.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
            (mv_dir / "score-mv1_p010.pdf").write_bytes(b"%PDF-1.4\n")
            self.assertFalse(RZ.is_score_done(out, 1))
            (mv_dir / "score-mv1_p010.pdf").unlink()
            self.assertTrue(RZ.is_score_done(out, 1))

    def test_svgs_to_pdfs_reuses_existing_nonempty_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            svg1 = d / "p1.svg"
            svg2 = d / "p2.svg"
            svg1.write_text("<svg/>", encoding="utf-8")
            svg2.write_text("<svg/>", encoding="utf-8")
            seed = b"%PDF-1.4\n%%EOF\n"
            (d / "p1.pdf").write_bytes(seed)
            res = pdfmerge.svgs_to_pdfs([svg1, svg2])
            # 已有非空 PDF 必须复用（不重写），且返回 True
            self.assertTrue(res[str(svg1)])
            self.assertEqual((d / "p1.pdf").read_bytes(), seed)
            # svg2 的结果必须与磁盘一致：True⇔p2.pdf 存在且非空（有/无 Inkscape 均可判定）
            exists2 = (d / "p2.pdf").exists() and (d / "p2.pdf").stat().st_size > 0
            self.assertEqual(res[str(svg2)], exists2)

    def test_dev_orchestration_slimmed_ramp(self):
        plan = W.build_plan()
        counts = sorted({len(b.active) for b in plan.blocks if b.section == "Dev"})
        self.assertEqual(counts, [19, 26, 31, 43, 50])


if __name__ == "__main__":
    unittest.main()
