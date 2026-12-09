"""Word 乐谱册：尺寸、页码、次序与真实 .docx 往返。"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

from scoreir import wordbook as WB


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def _png(tmp_path: Path, name: str, w: int, h: int) -> Path:
    """造一个真实可解码的最小 PNG（IHDR + IDAT + IEND）。"""
    p = tmp_path / name
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    # 每行一个 filter 字节 + RGB 像素；全黑即可。
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * w for _ in range(h))
    body = (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) +
            _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b""))
    p.write_bytes(body)
    return p


def test_png_size_from_header(tmp_path):
    p = _png(tmp_path, "p.png", 2480, 3508)
    assert WB.png_size(p) == (2480, 3508)


def test_png_size_rejects_non_png(tmp_path):
    p = tmp_path / "x.txt"
    p.write_text("not a png")
    with pytest.raises(ValueError):
        WB.png_size(p)


def test_fit_mm_keeps_aspect_and_never_upscales():
    w, h = WB.fit_mm(2480, 3508, 174, 265)
    assert w <= 174 and h <= 265
    assert abs(w / h - 2480 / 3508) < 1e-6
    # 默认不放大：可用框很大时保持 300dpi 原尺寸。
    w2, h2 = WB.fit_mm(2480, 3508, 1000, 1000)
    assert (w2, h2) == pytest.approx((2480 * 25.4 / 300, 3508 * 25.4 / 300))
    # fill 模式等比填满：低 dpi 的旧谱页也能占满 A3。
    w3, h3 = WB.fit_mm(1240, 1754, 396, 267, fill=True)
    assert w3 <= 396 and h3 <= 267
    assert abs(h3 - 267) < 1e-6 or abs(w3 - 396) < 1e-6
    assert abs(w3 / h3 - 1240 / 1754) < 1e-6


def test_page_numbers_account_for_title_pages():
    secs = [WB.Section("a", pages=(WB.Page("a1"), WB.Page("a2"))),
            WB.Section("b", pages=(WB.Page("b1"),))]
    assert WB.page_numbers(secs) == [1, 4]


def test_order_sections_puts_unknown_last():
    got = WB.order_sections(["cl1", "zz", "fl1"], {"fl1": 1, "cl1": 2})
    assert got == ["fl1", "cl1", "zz"]


def test_build_real_docx(tmp_path):
    """生成一份真文档：封面 + 目录 + 两章 + 一页图。"""
    from docx import Document

    pg = _png(tmp_path, "score_p1.png", 1000, 1400)
    spec = WB.BookSpec(
        title="测试乐章", composer="T", subtitle="示范", kind="parts",
        sections=[WB.Section("第一谱", pages=(WB.Page(pg),)),
                  WB.Section("第二谱", pages=(WB.Page(pg),))])
    out = tmp_path / "book.docx"
    led = WB.build(spec, out)

    assert out.exists() and led["images"] == 2
    assert led["sections"][0]["start"] == 1
    assert led["sections"][1]["start"] == 3
    doc = Document(out)
    assert len(doc.sections) == 3  # 封面、目录、正文
    footer_xml = doc.sections[2].footer.paragraphs[0]._p.xml
    assert "PAGE" in footer_xml  # 页脚是真页码域
    assert len(doc.inline_shapes) == 2
    # 封面是表格装帧：标题在首张表的色带里。
    all_text = "".join(p.text for t in doc.tables for row in t.rows
                       for cell in row.cells for p in cell.paragraphs)
    assert "测试乐章" in all_text
    assert doc.tables  # 背景色块确实生成了
    assert "w:shd" in doc.tables[0].rows[0].cells[0]._tc.xml  # 底纹背景
