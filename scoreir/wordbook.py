"""乐谱册：把谱面 PNG 装进 Word 文档（.docx）。

为什么单独做一层
----------------
用户约定：生成的作品图片统一用 Word 文档装载交付。乐谱不是普通截图 ——
一页谱就是一页书，顺序错了、页码乱了、图被压扁了，观赏性立刻塌掉。

这一版的装帧
------------
「万灯」是《金蛇狂舞》的姊妹篇：同源气质，不是拼贴。装帧走同一路 ——
朱红 + 描金 + 米白，戏台帘幕式封面、灯影色扉页、画框般的谱页。
背景用表格底纹实现（Word 打印可见，不是只在屏幕上显示的页面底色）。

纪律
----
* **一页一图**：每个谱页独占一段一页，页码可精确预测，目录页码不是估的。
* **次序来自唯一事实源**：分谱按 `instruments.BY_KEY[key].order` 排，
  总谱按 `work_plan.MOVEMENTS` 排。生成器自己不发明任何顺序。
* **不改原图比例**：只等比缩放；PNG 尺寸从文件头读，不引入图像依赖。
* **Word 域做页码**：页脚用 PAGE 域，打开就是真页码。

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
from dataclasses import dataclass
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
    "score": (12.0, 12.0, 12.0, 12.0),   # left, right, top, bottom
    "parts": (16.0, 16.0, 14.0, 14.0),
}

# 装帧配色：朱红帘幕、描金、米白纸、墨字。
RED = "8C2A2A"
RED_DARK = "6E1F1F"
GOLD = "B8912F"
GOLD_LIGHT = "E8D9A8"
CREAM = "F7F2E6"
PAPER = "FCFAF4"
INK = "2B2B2B"
MUTED = "7A7468"
FRAME = "D9C9A3"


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

    `fill=False`：只缩不放，尊重 300dpi 原图的物理尺寸。
    `fill=True`：等比填满可用框，允许放大 —— 乐谱册里一页谱就该占满一页，
    否则 150dpi 的历史扫描件会缩成 A3 中间一小条。谱面是线稿，放大不糊。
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
        n += 1 + max(1, len(sec.pages))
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
# Word XML 小工具
# ---------------------------------------------------------------------------
def _q(n: str):
    from docx.oxml.ns import qn
    return qn(n)


def _el(tag: str):
    from docx.oxml import OxmlElement
    return OxmlElement(tag)


def _twips(mm: float) -> int:
    return int(round(mm * 56.6929))


def _font(run, *, size: float | None = None, bold: bool | None = None,
          color: str | None = None, eastasia: str = "宋体",
          latin: str = "Times New Roman", spacing: float | None = None) -> None:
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
    if spacing is not None:
        sp = _el("w:spacing")
        sp.set(_q("w:val"), str(int(spacing * 20)))  # half-points
        rPr.append(sp)


def _shade(el, fill: str) -> None:
    """给段落 / 单元格加底纹 —— 打印可见的背景。"""
    for old in el.findall(_q("w:shd")):
        el.remove(old)
    shd = _el("w:shd")
    shd.set(_q("w:val"), "clear")
    shd.set(_q("w:color"), "auto")
    shd.set(_q("w:fill"), fill)
    el.append(shd)


def _rule(paragraph, color: str = GOLD, size: int = 8) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    pbdr = _el("w:pBdr")
    bottom = _el("w:bottom")
    bottom.set(_q("w:val"), "single")
    bottom.set(_q("w:sz"), str(size))
    bottom.set(_q("w:space"), "2")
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
    _font(run, size=9, color=GOLD)


def _set_page(doc, section, kind: str) -> None:
    from docx.enum.section import WD_ORIENT
    from docx.shared import Mm
    w, h = PAGE_MM[kind]
    section.page_width, section.page_height = Mm(w), Mm(h)
    section.orientation = WD_ORIENT.LANDSCAPE if w > h else WD_ORIENT.PORTRAIT
    left, right, top, bottom = MARGIN_MM[kind]
    section.left_margin, section.right_margin = Mm(left), Mm(right)
    section.top_margin, section.bottom_margin = Mm(top), Mm(bottom)
    section.header_distance = Mm(5)
    section.footer_distance = Mm(6)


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
    _rule(hp, GOLD_LIGHT, 4)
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


def _page_background(section, color: str) -> None:
    """Word 屏幕页面底色（配合表格底纹，打印也好看）。"""
    sectPr = section._sectPr
    for old in sectPr.findall(_q("w:background")):
        sectPr.remove(old)
    bg = _el("w:background")
    bg.set(_q("w:color"), color)
    sectPr.append(bg)


def _table(doc, widths_mm: Sequence[float]):
    from docx.shared import Mm
    t = doc.add_table(rows=0, cols=1)
    t.autofit = False
    for col, w in zip(t.columns, widths_mm):
        col.width = Mm(w)
    # 去表格边框：装帧靠色块本身，不靠网格线。
    borders = _el("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = _el(f"w:{edge}")
        e.set(_q("w:val"), "nil")
        borders.append(e)
    t._tbl.tblPr.append(borders)
    return t


def _band(table, height_mm: float, fill: str, *,
          text: str = "", size: float = 9, color: str = INK,
          bold: bool = False, align: int = 1, spacing: float | None = None,
          eastasia: str = "宋体") -> None:
    """一行色带：设定行高、底纹、垂直居中，写一行文字。"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.shared import Mm

    row = table.add_row()
    row.height = Mm(height_mm)
    trPr = row._tr.get_or_add_trPr()
    trPr.append(_el("w:cantSplit"))
    trh = trPr.find(_q("w:trHeight"))
    if trh is not None:
        trh.set(_q("w:hRule"), "atLeast")
    cell = row.cells[0]
    cell.width = Mm(table.columns[0].width.mm)
    tcPr = cell._tc.get_or_add_tcPr()
    _shade(tcPr, fill)
    va = _el("w:vAlign"); va.set(_q("w:val"), "center")
    tcPr.append(va)
    p = cell.paragraphs[0]
    p.alignment = A.CENTER if align == 1 else (A.RIGHT if align == 2 else A.LEFT)
    p.paragraph_format.space_before = p.paragraph_format.space_after = 0
    if text:
        r = p.add_run(text)
        _font(r, size=size, bold=bold, color=color,
              eastasia=eastasia, spacing=spacing)


def _cover(doc, spec: BookSpec) -> None:
    """戏台帘幕式封面：朱红顶带 + 描金标题区 + 落款 + 朱红底带。"""
    w, _ = PAGE_MM[spec.kind]
    left, right, _, _ = MARGIN_MM[spec.kind]
    t = _table(doc, [w - left - right])

    _band(t, 6, RED)
    _band(t, 13, RED, text="SCOREIR  ·  ORCHESTRAL EDITION",
          size=9, color=GOLD_LIGHT, align=2, eastasia="Arial", spacing=2)
    _band(t, 5, RED_DARK)
    _band(t, 3, PAPER)

    _band(t, 34, PAPER, text=spec.title, size=33, bold=True,
          color=RED_DARK, eastasia="黑体", spacing=4)
    _band(t, 16, PAPER, text=spec.subtitle or (
        "总谱" if spec.kind == "score" else "分谱"),
        size=14, color=GOLD, eastasia="黑体", spacing=3)
    _band(t, 4, PAPER, text="◆ ─────── ◆", size=10, color=GOLD)
    _band(t, 8, PAPER)

    _band(t, 20, CREAM, text=f"作曲　{spec.composer}", size=13, color=INK,
          eastasia="楷体", spacing=2)
    if spec.dedication:
        _band(t, 10, CREAM, text=spec.dedication, size=10, color=MUTED)
    if spec.date:
        _band(t, 9, CREAM, text=spec.date, size=10, color=MUTED)
    _band(t, 6, CREAM)

    _band(t, 5, RED_DARK)
    _band(t, 9, RED, text="万 灯 · 同 源 而 非 拼 贴", size=9,
          color=GOLD_LIGHT, eastasia="黑体", spacing=3)
    _band(t, 4, RED)


def _toc(doc, spec: BookSpec, first: Sequence[int]) -> None:
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    from docx.shared import Mm

    p = doc.add_paragraph()
    _shade(p._p.get_or_add_pPr(), CREAM)
    r = p.add_run("　目　录　"); _font(r, size=17, bold=True, color=RED_DARK,
                                      eastasia="黑体", spacing=4)
    _rule(p, GOLD, 10)
    doc.add_paragraph()

    w, _ = PAGE_MM[spec.kind]
    left, right, _, _ = MARGIN_MM[spec.kind]
    stop = Mm(w - left - right)
    for sec, n in zip(spec.sections, first):
        p = doc.add_paragraph()
        p.paragraph_format.tab_stops.add_tab_stop(
            stop, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        r = p.add_run(sec.title); _font(r, size=11, color=INK)
        r = p.add_run(f"\t{n}"); _font(r, size=10, color=RED)
        if sec.subtitle:
            p2 = doc.add_paragraph()
            p2.paragraph_format.left_indent = Mm(8)
            r2 = p2.add_run(sec.subtitle); _font(r2, size=8, color=MUTED)
        p2n = doc.add_paragraph()
        r3 = p2n.add_run(f"谱面 {len(sec.pages)} 页")
        _font(r3, size=8, color=GOLD)


def _chapter(doc, sec: Section, sec_no: int, kind: str) -> None:
    """灯影色扉页：大号描金编号 + 朱红标题 + 金色分隔线。"""
    w, _ = PAGE_MM[kind]
    left, right, _, _ = MARGIN_MM[kind]
    t = _table(doc, [w - left - right])

    _band(t, 6, RED)
    _band(t, 9, RED, text="SCOREIR", size=9, color=GOLD_LIGHT,
          align=2, eastasia="Arial", spacing=2)
    _band(t, 3, GOLD)
    _band(t, 3, PAPER)
    _band(t, 46, PAPER, text=f"{sec_no:02d}", size=64, bold=True,
          color=GOLD_LIGHT, eastasia="Georgia", spacing=8)
    _band(t, 30, PAPER, text=sec.title, size=25, bold=True,
          color=RED_DARK, eastasia="黑体", spacing=3)
    _band(t, 5, PAPER, text="◆ ───────── ◆", size=9, color=GOLD)
    if sec.subtitle:
        _band(t, 12, PAPER, text=sec.subtitle, size=11, color=MUTED)
    if sec.note:
        _band(t, 9, PAPER, text=sec.note, size=9, color=MUTED)
    _band(t, 12, CREAM, text=f"谱面 {len(sec.pages)} 页", size=9, color=GOLD)


def _picture(doc, page: Page, kind: str) -> tuple[float, float]:
    """画框式谱页：淡米白底纹 + 四边细金框，图片等比撑满。"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.shared import Inches

    w, h = PAGE_MM[kind]
    left, right, top, bottom = MARGIN_MM[kind]
    # 高度留 14mm 给画框线 + 段落标记，否则满幅图会把段落挤到下一页，
    # 凭空多出一张空白页（实测 A3 原版 14 页变 21 页）。
    iw, ih = fit_mm(*png_size(page.path), w - left - right - 4,
                    h - top - bottom - 14, fill=True)

    p = doc.add_paragraph()
    p.alignment = A.CENTER
    pf = p.paragraph_format
    pf.space_before = pf.space_after = 0
    pf.line_spacing = 1.0
    pPr = p._p.get_or_add_pPr()
    _shade(pPr, PAPER)
    pbdr = _el("w:pBdr")
    for edge in ("top", "left", "bottom", "right"):
        e = _el(f"w:{edge}")
        e.set(_q("w:val"), "single")
        e.set(_q("w:sz"), "6")
        e.set(_q("w:color"), FRAME)
        e.set(_q("w:space"), "2")
        pbdr.append(e)
    pPr.append(pbdr)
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
    _page_background(doc.sections[0], CREAM)
    _cover(doc, spec)

    toc_sec = doc.add_section()
    _set_page(doc, toc_sec, spec.kind)
    _no_header_footer(toc_sec)
    _page_background(toc_sec, PAPER)
    first = page_numbers(spec.sections)
    _toc(doc, spec, first)

    body = doc.add_section()
    _set_page(doc, body, spec.kind)
    _page_background(body, PAPER)
    _running_header_footer(body, spec.title, spec.subtitle)
    _start_page_at(body, 1)

    ledger: dict = {"kind": spec.kind, "title": spec.title,
                    "sections": [], "images": 0, "size": {}, "out": str(out)}
    for idx, (sec, start) in enumerate(zip(spec.sections, first), 1):
        _chapter(doc, sec, idx, spec.kind)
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
