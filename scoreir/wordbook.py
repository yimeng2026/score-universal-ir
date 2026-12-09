"""乐谱册：把谱面 PNG 装进 Word 文档（.docx）。

为什么单独做一层
----------------
用户约定：生成的作品图片统一用 Word 文档装载交付。乐谱不是普通截图 ——
一页谱就是一页书，顺序错了、页码乱了、图被压扁了，观赏性立刻塌掉。

这里的纪律
----------
* **一页一图**：每个谱页独占一段一页，页码可精确预测，目录页码不是估的。
* **次序来自唯一事实源**：分谱按 `instruments.BY_KEY[key].order` 排，
  总谱按 `work_plan.MOVEMENTS` 排。生成器自己不发明任何顺序。
* **不改原图**：只按原始宽高等比缩放，绝不拉伸；PNG 尺寸从文件头读，
  不引入 Pillow 之类的图像依赖。
* **Word 域做页码**：页脚用 PAGE 域，打开就是真页码，不是写死的数字。

用法
----
    from scoreir import wordbook as WB
    spec = WB.BookSpec(title="金蛇姊妹篇 · 万灯", composer="ScoreIR",
                       subtitle="四乐章交响曲 · 合唱终曲",
                       kind="score", sections=[...])
    ledger = WB.build(spec, Path("artifacts/work/总谱.docx"))
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

# PageSpec 的 dpi 与 paginate 一致：谱面 PNG 就是按这个 DPI 渲染的。
DPI = 300
MM_PER_INCH = 25.4

PAGE_MM = {
    "score": (420.0, 297.0),   # A3 横向：四管总谱
    "parts": (210.0, 297.0),   # A4 竖向：分谱拿上谱架
}
MARGIN_MM = {
    "score": (12.0, 12.0, 14.0, 14.0),   # left, right, top, bottom
    "parts": (18.0, 18.0, 16.0, 16.0),
}

INK = "1F3864"      # 深靛蓝：标题与分隔线
MUTED = "6B7280"    # 灰：页眉页脚
RULE = "C9D2E3"     # 浅蓝灰：细分隔线


@dataclass(frozen=True)
class Page:
    """一页谱面图片。"""
    path: Path
    caption: str = ""


@dataclass(frozen=True)
class Section:
    """一个章节：一个乐章或一件乐器的分谱。"""
    title: str
    subtitle: str = ""
    pages: tuple[Page, ...] = ()
    note: str = ""


@dataclass
class BookSpec:
    """一本书的全部输入。"""
    title: str
    composer: str
    sections: Sequence[Section]
    kind: str = "parts"               # score | parts
    subtitle: str = ""
    date: str = ""
    dedication: str = ""


# ---------------------------------------------------------------------------
# 纯函数：尺寸与次序
# ---------------------------------------------------------------------------
def png_size(path: Path | str) -> tuple[int, int]:
    """从 PNG 文件头 IHDR 读 (宽, 高)，不解码整张图。"""
    p = Path(path)
    with p.open("rb") as fh:
        head = fh.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"不是 PNG：{p}")
    if head[12:16] != b"IHDR":
        raise ValueError(f"PNG 缺少 IHDR：{p}")
    w, h = struct.unpack(">II", head[16:24])
    if w <= 0 or h <= 0:
        raise ValueError(f"PNG 尺寸非法：{p} ({w}x{h})")
    return w, h


def fit_mm(px_w: int, px_h: int, max_w: float, max_h: float,
           dpi: int = DPI, *, fill: bool = False) -> tuple[float, float]:
    """把像素尺寸等比放进可用毫米框，返回 (宽mm, 高mm)。

    `fill=False`（默认）：只缩不放，尊重 300dpi 原图的物理尺寸。
    `fill=True`：等比填满可用框，允许放大 —— 乐谱册里一页谱就该占满一页，
    否则 150dpi 的历史扫描件会缩成 A3 中间一小条，很难看。谱面是线稿，
    适度放大不会像照片那样糊。
    """
    if px_w <= 0 or px_h <= 0 or max_w <= 0 or max_h <= 0:
        raise ValueError("尺寸与可用框必须为正")
    w = px_w * MM_PER_INCH / dpi
    h = px_h * MM_PER_INCH / dpi
    scale = min(max_w / w, max_h / h)
    if not fill:
        scale = min(1.0, scale)
    return w * scale, h * scale


def page_numbers(sections: Sequence[Section]) -> list[int]:
    """目录用的每章起始页码。封面、目录不编号，正文从第 1 页起。

    章节首页是一张扉页，之后每图一页，所以下一章 = 当前 + 1 + 页数。
    """
    out: list[int] = []
    n = 1
    for sec in sections:
        out.append(n)
        n += 1 + max(1, len(sec.pages))   # 空章也占一张扉页
    return out


def order_sections(ids: Iterable[str], order: dict[str, int],
                   titles: dict[str, str] | None = None,
                   subtitles: dict[str, str] | None = None) -> list[str]:
    """按给定次序过滤并排序 id。未知 id 一律排到最后，不静默丢弃。"""
    titles = titles or {}
    subtitles = subtitles or {}
    return sorted(ids, key=lambda x: (order.get(x, 10**6), titles.get(x, x),
                                      subtitles.get(x, "")))


# ---------------------------------------------------------------------------
# Word 组装
# ---------------------------------------------------------------------------
def _q(n: str):
    from docx.oxml.ns import qn
    return qn(n)


def _el(tag: str):
    from docx.oxml import OxmlElement
    return OxmlElement(tag)


def _font(run, *, size: float | None = None, bold: bool | None = None,
          color: str | None = None, eastasia: str = "宋体",
          latin: str = "Times New Roman") -> None:
    run.font.name = latin
    if size is not None:
        from docx.shared import Pt
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        from docx.shared import RGBColor
        run.font.color.rgb = RGBColor.from_string(color)
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(_q("w:rFonts"))
    if rFonts is None:
        rFonts = _el("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(_q("w:eastAsia"), eastasia)


def _rule(paragraph, color: str = RULE, size: int = 6) -> None:
    """段落下边框当分隔线。"""
    pPr = paragraph._p.get_or_add_pPr()
    pbdr = _el("w:pBdr")
    bottom = _el("w:bottom")
    bottom.set(_q("w:val"), "single")
    bottom.set(_q("w:sz"), str(size))
    bottom.set(_q("w:space"), "1")
    bottom.set(_q("w:color"), color)
    pbdr.append(bottom)
    pPr.append(pbdr)


def _page_field(paragraph) -> None:
    """插入 PAGE 域：Word 打开后显示真实页码。"""
    run = paragraph.add_run()
    b = _el("w:fldChar"); b.set(_q("w:fldCharType"), "begin")
    i = _el("w:instrText"); i.set(_q("xml:space"), "preserve"); i.text = " PAGE "
    e = _el("w:fldChar"); e.set(_q("w:fldCharType"), "end")
    run._r.append(b); run._r.append(i); run._r.append(e)
    _font(run, size=9, color=MUTED)


def _set_page(doc, section, kind: str) -> None:
    from docx.enum.section import WD_ORIENT
    from docx.shared import Mm
    w, h = PAGE_MM[kind]
    section.page_width, section.page_height = Mm(w), Mm(h)
    section.orientation = WD_ORIENT.LANDSCAPE if w > h else WD_ORIENT.PORTRAIT
    left, right, top, bottom = MARGIN_MM[kind]
    section.left_margin, section.right_margin = Mm(left), Mm(right)
    section.top_margin, section.bottom_margin = Mm(top), Mm(bottom)
    section.header_distance = Mm(6)
    section.footer_distance = Mm(7)


def _no_header_footer(section) -> None:
    section.header.is_linked_to_previous = False
    section.footer.is_linked_to_previous = False
    for p in section.header.paragraphs + section.footer.paragraphs:
        p.text = ""


def _running_header_footer(section, title: str, subtitle: str) -> None:
    section.header.is_linked_to_previous = False
    section.footer.is_linked_to_previous = False
    hp = section.header.paragraphs[0]
    hp.text = ""
    hr = hp.add_run(f"{title}　·　{subtitle}" if subtitle else title)
    _font(hr, size=8, color=MUTED)
    fp = section.footer.paragraphs[0]
    fp.text = ""
    fp.alignment = 1  # CENTER
    _page_field(fp)


def _start_page_at(section, n: int) -> None:
    sectPr = section._sectPr
    for old in sectPr.findall(_q("w:pgNumType")):
        sectPr.remove(old)
    pg = _el("w:pgNumType")
    pg.set(_q("w:start"), str(n))
    sectPr.append(pg)


def _cover(doc, spec: BookSpec) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.shared import Pt

    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph(); p.alignment = A.CENTER
    r = p.add_run(spec.title); _font(r, size=30, bold=True, color=INK, eastasia="黑体")
    p = doc.add_paragraph(); p.alignment = A.CENTER
    r = p.add_run(spec.subtitle or ("总谱" if spec.kind == "score" else "分谱"))
    _font(r, size=15, color=MUTED, eastasia="黑体")
    p = doc.add_paragraph(); p.alignment = A.CENTER
    _rule(p, INK, 10)

    for _ in range(2):
        doc.add_paragraph()
    if spec.dedication:
        p = doc.add_paragraph(); p.alignment = A.CENTER
        r = p.add_run(spec.dedication); _font(r, size=11, color=MUTED)
    p = doc.add_paragraph(); p.alignment = A.CENTER
    r = p.add_run(f"作曲：{spec.composer}"); _font(r, size=12)
    if spec.date:
        p = doc.add_paragraph(); p.alignment = A.CENTER
        r = p.add_run(spec.date); _font(r, size=10, color=MUTED)
    p = doc.add_paragraph(); p.alignment = A.CENTER
    r = p.add_run("ScoreIR · 乐谱册"); _font(r, size=8, color=MUTED, latin="Arial")


def _toc(doc, spec: BookSpec, first: Sequence[int]) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A, WD_TAB_ALIGNMENT, WD_TAB_LEADER
    from docx.shared import Mm, Pt

    p = doc.add_paragraph()
    r = p.add_run("目　录"); _font(r, size=17, bold=True, color=INK, eastasia="黑体")
    _rule(p, INK, 8)
    doc.add_paragraph()

    # 制表位贴右边距，点引导线；章节名左，页码右。
    w, _ = PAGE_MM[spec.kind]
    left, right, _, _ = MARGIN_MM[spec.kind]
    stop = Mm(w - left - right)
    for sec, n in zip(spec.sections, first):
        p = doc.add_paragraph()
        p.paragraph_format.tab_stops.add_tab_stop(
            stop, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        r = p.add_run(sec.title); _font(r, size=11)
        r = p.add_run(f"\t{n}"); _font(r, size=10, color=MUTED)
        if sec.subtitle:
            p2 = doc.add_paragraph()
            p2.paragraph_format.left_indent = Mm(8)
            r2 = p2.add_run(sec.subtitle); _font(r2, size=8, color=MUTED)
        p2n = doc.add_paragraph()
        r3 = p2n.add_run(f"谱面 {len(sec.pages)} 页")
        _font(r3, size=8, color=MUTED)


def _chapter(doc, sec: Section, sec_no: int) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.shared import Pt

    for _ in range(3):
        doc.add_paragraph()
    p = doc.add_paragraph(); p.alignment = A.CENTER
    r = p.add_run(f"{sec_no:02d}"); _font(r, size=11, color=MUTED, latin="Arial")
    p = doc.add_paragraph(); p.alignment = A.CENTER
    r = p.add_run(sec.title); _font(r, size=22, bold=True, color=INK, eastasia="黑体")
    if sec.subtitle:
        p = doc.add_paragraph(); p.alignment = A.CENTER
        r = p.add_run(sec.subtitle); _font(r, size=11, color=MUTED)
    p = doc.add_paragraph(); p.alignment = A.CENTER
    _rule(p, RULE, 6)
    if sec.note:
        p = doc.add_paragraph(); p.alignment = A.CENTER
        r = p.add_run(sec.note); _font(r, size=9, color=MUTED)
    p = doc.add_paragraph(); p.alignment = A.CENTER
    r = p.add_run(f"谱面 {len(sec.pages)} 页")
    _font(r, size=9, color=MUTED)


def _picture(doc, page: Page, kind: str) -> tuple[float, float]:
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.shared import Inches

    w, h = PAGE_MM[kind]
    left, right, top, bottom = MARGIN_MM[kind]
    iw, ih = fit_mm(*png_size(page.path), w - left - right,
                    h - top - bottom - 8, fill=True)
    p = doc.add_paragraph()
    p.alignment = A.CENTER
    pf = p.paragraph_format
    pf.space_before = pf.space_after = 0
    pf.line_spacing = 1.0
    p.add_run().add_picture(str(page.path), width=Inches(iw / MM_PER_INCH),
                            height=Inches(ih / MM_PER_INCH))
    return iw, ih


def build(spec: BookSpec, out: Path | str) -> dict:
    """生成 .docx。返回账：章节、图片、尺寸、页码。"""
    import docx
    from docx.enum.text import WD_BREAK

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if spec.kind not in PAGE_MM:
        raise ValueError(f"未知册型：{spec.kind}")

    doc = docx.Document()
    _set_page(doc, doc.sections[0], spec.kind)
    _no_header_footer(doc.sections[0])
    _cover(doc, spec)

    # 目录另起一节，仍无页眉页脚。
    toc_sec = doc.add_section()
    _set_page(doc, toc_sec, spec.kind)
    _no_header_footer(toc_sec)
    first = page_numbers(spec.sections)
    _toc(doc, spec, first)

    # 正文另起一节：页眉页脚生效，页码从 1 开始。
    body = doc.add_section()
    _set_page(doc, body, spec.kind)
    _running_header_footer(body, spec.title, spec.subtitle)
    _start_page_at(body, 1)

    ledger: dict = {"kind": spec.kind, "title": spec.title,
                    "sections": [], "images": 0, "size": {}, "out": str(out)}
    for idx, (sec, start) in enumerate(zip(spec.sections, first), 1):
        _chapter(doc, sec, idx)
        sizes: list[dict] = []
        for pg in sec.pages:
            br = doc.add_paragraph().add_run()
            br.add_break(WD_BREAK.PAGE)
            iw, ih = _picture(doc, pg, spec.kind)
            sizes.append({"page": pg.path.name,
                          "mm": [round(iw, 1), round(ih, 1)]})
            ledger["images"] += 1
        if idx < len(spec.sections):
            br = doc.add_paragraph().add_run()
            br.add_break(WD_BREAK.PAGE)
        ledger["sections"].append({"title": sec.title, "pages": len(sec.pages),
                                   "start": start, "sizes": sizes})
        ledger["size"].setdefault(sec.title, [len(sec.pages), start])

    doc.save(out)
    ledger["bytes"] = out.stat().st_size
    return ledger
