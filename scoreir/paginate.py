"""出版级分页（子系统 C 的第二个天花板：单张无限长图）。

超长乐谱渲染成一张 2400×20000 的 PNG，任何阅读器都会缩到看不清；打印更不可能。
本模块只负责"页面预算"这件确定性的事：

  * 标准 A4 / Letter 在给定 DPI 下的像素尺寸与页边距；
  * 每页能放几个系统（按行高预算算，不是写死）；
  * 多张 PNG 合成一份多页 PDF（Pillow 就能做，不引入 LaTeX / Cairo）。

排版仍由 render_piano 负责——这里不画一个音符。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


@dataclass(frozen=True)
class PageSpec:
    name: str = "A4"
    width: int = 2480          # 210mm @ 300dpi
    height: int = 3508         # 297mm @ 300dpi
    margin_x: int = 170
    margin_top: int = 150
    margin_bottom: int = 150
    header_height: int = 230   # 首页标题区
    running_header: int = 90   # 续页页眉
    footer_height: int = 90
    system_gap: int = 46
    dpi: int = 300

    @property
    def usable_width(self) -> int:
        return self.width - 2 * self.margin_x

    def systems_per_page(self, system_height: int) -> int:
        """一行大谱表要占多高，一页就放几个系统。"""
        top = self.margin_top + self.header_height
        bottom = self.height - self.margin_bottom - self.footer_height
        room = max(0, bottom - top)
        return max(1, int((room + self.system_gap) // (system_height + self.system_gap)))


A4 = PageSpec()
LETTER = PageSpec("Letter", 2550, 3300, margin_x=160, margin_top=140,
                  margin_bottom=140, header_height=210)
A4_LANDSCAPE = PageSpec("A4-landscape", 3508, 2480, margin_x=150, margin_top=120,
                        margin_bottom=120, header_height=180, running_header=70,
                        footer_height=80, system_gap=36)
# 总谱用大页：四管编制的总谱有 40 行以上谱表，A4 竖排放不下 —— 真实总谱也印在
# A3 / 11×17 上。分谱仍然用 A4（演奏者拿在谱架上）。
SCORE_A3 = PageSpec("score-a3", 4961, 3508, margin_x=150, margin_top=110,
                    margin_bottom=110, header_height=170, running_header=70,
                    footer_height=70, system_gap=40)
# 超大总谱页：55 分谱四管全编制同时出现时，A3 竖排即使压到最小间隙仍差约 180px。
# 真实总谱遇到这种编制会用更大开本或分册；这里只把高度加大到 3900px，
# 让全编制总谱能整页落下，宽度与 A3 一致（谱表宽度不变）。仅用于总谱，
# 不改 SCORE_A3 本身，避免影响既有测试与默认行为。
SCORE_A3_TALL = PageSpec("score-a3-tall", 4961, 3900, margin_x=150, margin_top=110,
                         margin_bottom=110, header_height=170, running_header=70,
                         footer_height=70, system_gap=40)

# 55 行谱表的总谱页：A2 竖排（420×594mm）。
# 为什么必须再大一档：A3 竖排给 55 行谱表只剩 3420px，`_fit` 会把行间空隙压到
# 0.35 倍（行距 10.5px，而一个谱号上下各要探出约 18px），于是谱号与调号上下
# 咬在一起 —— 实测整页 55 行谱表全部互相压字，缩略图上却看不出来。
# 开本只加高不加宽（宽度仍是 4961px），所以每行的小节数与断行完全不变，
# 只是把行距还给谱表。A2 是马勒级总谱的常用开本，不是超规格。
SCORE_A2 = PageSpec("score-a2", 4961, 7016, margin_x=150, margin_top=110,
                    margin_bottom=110, header_height=170, running_header=70,
                    footer_height=70, system_gap=40)


def get_page(name: str | None) -> PageSpec:
    key = str(name or "a4").strip().lower()
    if key in ("letter", "us-letter"):
        return LETTER
    if key in ("a4-landscape", "landscape", "a4l"):
        return A4_LANDSCAPE
    if key in ("score", "score-a3", "a3", "a3-landscape"):
        return SCORE_A3
    if key in ("score-tall", "score-a3-tall", "a3-tall"):
        return SCORE_A3_TALL
    if key in ("score-a2", "a2"):
        return SCORE_A2
    return A4


def plan_pages(n_systems: int, per_page: int, balance: bool = True) -> list[tuple[int, int]]:
    """把系统下标切成页，返回 [(start, end))。

    默认**均匀分配**：21 个系统、每页 9 行时，贪心会切出 9+9+3，最后一页只剩
    三行、大半张空白——那是一份印出来很难看的谱。均匀分配给 7+7+7。
    """
    per_page = max(1, int(per_page))
    if n_systems <= 0:
        return []
    pages = -(-n_systems // per_page)          # 向上取整
    if not balance or pages <= 1:
        return [(i, min(i + per_page, n_systems))
                for i in range(0, n_systems, per_page)]
    base, extra = divmod(n_systems, pages)
    out: list[tuple[int, int]] = []
    start = 0
    for p in range(pages):
        take = base + (1 if p < extra else 0)
        out.append((start, start + take))
        start += take
    return out


def write_pdf(png_paths: Sequence[str | Path], pdf_path: str | Path,
              dpi: int = 300) -> Path:
    """多页 PDF：每页一张 300dpi 位图，尺寸由图片本身决定。"""
    from PIL import Image

    paths = [Path(p) for p in png_paths]
    if not paths:
        raise ValueError("没有可合成的页面图片")
    frames = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        frames.append(im)
    out = Path(pdf_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out, format="PDF", save_all=True, append_images=frames[1:],
                   resolution=float(dpi))
    return out


def summary(page: PageSpec, n_systems: int, system_height: int) -> dict:
    per = page.systems_per_page(system_height)
    pages = plan_pages(n_systems, per)
    return {"page": page.name, "size": [page.width, page.height], "dpi": page.dpi,
            "systems": n_systems, "systemsPerPage": per, "pages": len(pages),
            "layout": pages}
