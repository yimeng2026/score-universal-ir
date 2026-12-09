"""矢量 PDF 合并：对象重新编号、xref 重算、结构自检。

这里不用"某软件能打开吗"来验证——本机没有 PDF 阅读器。结构正确性可以证明：
每个 `n 0 R` 都要解析到真实对象、页树 /Count 要和 /Kids 一致、每页 /Parent
要指回页树、内容流要能解压。
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from scoreir import pdfmerge

HAS_INKSCAPE = bool(shutil.which("inkscape"))

SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120">
<rect width="200" height="120" fill="#fff"/>
<line x1="10" y1="{y}" x2="190" y2="{y}" stroke="#000" stroke-width="1"/>
</svg>
"""


def make_svg(path: Path, y: int) -> Path:
    path.write_text(SVG.format(y=y), encoding="utf-8")
    return path


class ParseObjectTest(unittest.TestCase):
    def test_length_map_reads_indirect_lengths(self) -> None:
        # Inkscape 写 `/Length 15 0 R`：先把对象号→字节数记下来，
        # 否则流会被截掉末字节，zlib 报 "incomplete or truncated stream"
        data = b"5 0 obj\n42\nendobj\n"
        self.assertEqual(pdfmerge._length_map(data), {5: 42})

    def test_length_map_handles_multiple(self) -> None:
        data = b"1 0 obj\n10\nendobj\n2 0 obj\n20\nendobj\n"
        self.assertEqual(pdfmerge._length_map(data), {1: 10, 2: 20})

    def test_parse_objects_basic(self) -> None:
        data = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
        objs = pdfmerge._parse_objects(data)
        self.assertEqual([o.num for o in objs], [1])
        self.assertIn(b"/Catalog", objs[0].dict)

    def test_parse_objects_with_stream(self) -> None:
        body = b"x" * 5
        data = (b"1 0 obj\n<< /Length 5 >>\nstream\n" + body
                + b"\nendstream\nendobj\n")
        objs = pdfmerge._parse_objects(data)
        self.assertEqual(objs[0].stream, body)

    def test_obj_remap_changes_refs(self) -> None:
        data = b"1 0 obj\n<< /Type /Page /Parent 9 0 R >>\nendobj\n"
        o = pdfmerge._parse_objects(data)[0]
        self.assertIn(b"/Parent 3 0 R", o.remap({9: 3}))

    def test_obj_remap_keeps_unknown_refs(self) -> None:
        data = b"1 0 obj\n<< /Parent 9 0 R >>\nendobj\n"
        o = pdfmerge._parse_objects(data)[0]
        self.assertIn(b"/Parent 9 0 R", o.remap({}))


@unittest.skipUnless(HAS_INKSCAPE, "需要 Inkscape 生成矢量 PDF")
class MergeTest(unittest.TestCase):
    """Inkscape 启动一次要好几秒，所以源 PDF 在 setUpClass 里一次性备好。"""

    @classmethod
    def setUpClass(cls) -> None:
        # 用 mkdtemp 而不是 TemporaryDirectory：后者的清理挂在对象终结器上，
        # 在这个环境里会在用例开跑前就把目录收走（实测 s1.pdf 到用例里已不存在，
        # 而 setUpClass 里的 assert 是过的 —— 说明文件当时真的写出来了）。
        # 目录生命周期就显式交给 tearDownClass，别依赖终结时机。
        cls.shared_dir = tempfile.mkdtemp(prefix="pdfmerge-")
        cls.svgs: list[Path] = []
        cls.pdfs: list[Path] = []
        base = Path(cls.shared_dir)
        for i, y in enumerate((20, 40, 60), start=1):
            svg = make_svg(base / f"s{i}.svg", y)
            pdf = base / f"s{i}.pdf"
            assert pdfmerge.svg_to_pdf(svg, pdf), "Inkscape 导出失败"
            assert pdf.exists(), f"Inkscape 报了成功但没写出 {pdf.name}"
            cls.svgs.append(svg)
            cls.pdfs.append(pdf)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.shared_dir, ignore_errors=True)

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_single_pdf_is_structurally_valid(self) -> None:
        ok = pdfmerge.verify(self.pdfs[0])
        self.assertTrue(ok["ok"], ok)
        self.assertEqual(ok["pages"], 1)
        self.assertEqual(ok["danglingRefs"], [])
        self.assertEqual(ok["badStreams"], [])

    def test_merge_two_pages(self) -> None:
        out = pdfmerge.merge(self.pdfs[:2], self.dir / "merged.pdf")
        rep = pdfmerge.verify(out)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["pages"], 2)
        # /Count 必须与 /Kids 一致：以前保留旧 /Pages 对象时会变成 1
        self.assertEqual(rep["declaredCount"], 2)
        self.assertEqual(rep["kids"], 2)
        self.assertTrue(rep["parentsOk"])

    def test_merge_three_pages(self) -> None:
        out = pdfmerge.merge(self.pdfs, self.dir / "three.pdf")
        rep = pdfmerge.verify(out)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["pages"], 3)

    def test_merge_single_is_noop_safe(self) -> None:
        out = pdfmerge.merge(self.pdfs[:1], self.dir / "one.pdf")
        self.assertTrue(pdfmerge.verify(out)["ok"])

    def test_empty_input_raises(self) -> None:
        with self.assertRaises(ValueError):
            pdfmerge.merge([], self.dir / "none.pdf")

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(ValueError):
            pdfmerge.merge([self.dir / "ghost.pdf"], self.dir / "x.pdf")

    def test_merge_svgs_end_to_end(self) -> None:
        # 必须用**副本**：`merge_svgs` 合完之后会把每页的同名 .pdf 删掉
        # （它把那些单页 PDF 当临时文件）。直接传共享的 `cls.svgs`，就会顺手
        # 把 `cls.pdfs` 删掉 —— 表现是后面三个用例报「没有可合并的 PDF」，
        # 而 setUpClass 里的断言当时是过的。这是用例间的串扰，不是功能坏。
        local = [shutil.copy(p, self.dir / p.name) for p in self.svgs]
        rep = pdfmerge.merge_svgs(local, self.dir / "all.pdf", work_dir=self.dir)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["pages"], 3)
        # merge_svgs 的约定也一并钉住：单页 PDF 是中间产物，不留下
        self.assertFalse([p for p in local if p.with_suffix(".pdf").exists()])

    def test_media_box_is_applied(self) -> None:
        out = pdfmerge.merge(self.pdfs[:1], self.dir / "box.pdf",
                             media_box=(0, 0, 595, 842))
        body = out.read_bytes()
        self.assertIn(b"/MediaBox", body)
        self.assertIn(b"595.00 842.00", body)


if __name__ == "__main__":
    unittest.main()
