"""产物审计：把「谱面看着不对」变成一组可数的缺陷。

为什么审计 SVG 而不是审计渲染器内部结构
--------------------------------------
- 交付的是 SVG / PNG。内部结构正确但产物难看，是最常见的一种失败，审计内部结构看不见它。
- SVG 里每个墨迹自带坐标与尺寸，符号角色可以从标签、类名、线宽、路径命令稳定区分出来，
  不需要改渲染器去吐一份「布局日志」（那份日志还会和真实产物漂移）。
- 历史交付的 SVG 已经躺在 examples/ 里，可以直接回扫，不必重新生成。

能测什么，不能测什么
--------------------
测的是**几何与拓扑**：两个墨迹是否压在一起、弧线是否扎进符头、小节号是否被弧顶穿过、
系统内音高跨度是否过大、页底留白是否过多。这些都是确定性可判的。

**不测**「好听」与「好看」。弧线是否盖住了正确的乐句、织体选得对不对，这里一律不判 ——
这类判断没有判定器，硬凑一个代理指标只会让系统学会钻空子（把 warning 刷成零，曲子写死）。

所以本模块的定位是：给参数搜索提供损失函数，而不是给音乐质量打分。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

SERIOUS = "serious"
WARN = "warn"
WEIGHT = {SERIOUS: 10, WARN: 1}

# 审计能报出的**全部**缺陷类型，含严重度。
#
# 这张表是「测量覆盖」的分母，所以它必须写死，不能从运行结果里推。某个代码长期零
# 命中，不代表「这类问题不存在」，只代表「这类问题还没被造出来过」—— 两者的区别，
# 就是这个仓库能不能继续变好的区别。
CODES: dict[str, str] = {
    "notehead_overlap": SERIOUS,       # 两个符头咬在一起
    "glyph_overlap_notehead": SERIOUS,  # 记号压住符头
    "arc_runs_into_notehead": SERIOUS,  # 圆滑线扎进符头
    "barnum_arc_close": SERIOUS,        # 小节号被弧线切过
    "system_overlap": SERIOUS,          # 相邻系统墨迹重叠
    "system_tight": WARN,               # 相邻系统挤得太近
    "system_crowded": WARN,             # 系统内音高跨度过大
    "ledger_excess": WARN,              # 同一列加线过多
    "page_bottom_empty": WARN,          # 页底留白过多，最后一行白排
    "pedal_overlaps_staff": SERIOUS,    # 踏板线画进谱表里了
    "pedal_outside_system": WARN,       # 踏板记号落在任何一行的版面之外
    "ornament_overlaps_notehead": SERIOUS,  # 装饰音符号压住它所装饰的音符
    "crossstaff_ledger_missing": SERIOUS,  # 跨谱表的音跑到另一片谱表外却没画加线
}

NS = "{http://www.w3.org/2000/svg}"


@dataclass
class Obj:
    """一个墨迹对象。bbox 是保守外框，宁大不小（碰撞检测宁可误报也不漏报）。"""
    role: str
    x0: float
    y0: float
    x1: float
    y1: float
    text: str = ""
    stroke_w: float = 0.0
    cross: bool = False     # 跨谱表符头：渲染器打的 data-cross 标记
    part: str = ""          # 渲染器打的 data-part；钢琴谱为空

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0


@dataclass
class System:
    """一个系统。钢琴是上下两片五线谱；管弦乐是 N 片（18 个分谱就是 18 片）。

    `staff_parts[i]` 是第 i 片谱表归属的 part —— 管弦乐谱表间距只有 30px，
    一个音挂 3 根加线就伸进相邻声部的谱表区，靠「最近的那片谱表」猜归属会猜错。
    """
    staves: list[tuple[float, float]]
    notes: list[Obj] = field(default_factory=list)
    staff_parts: list[str] = field(default_factory=list)

    def staff_of(self, part: str) -> tuple[float, float] | None:
        """这个 part 的谱表；没有 data-part（钢琴）时返回 None。"""
        for span, pid in zip(self.staves, self.staff_parts):
            if pid and pid == part:
                return span
        return None

    @property
    def top(self) -> float:
        return self.staves[0][0]

    @property
    def bot(self) -> float:
        return self.staves[-1][1]

    @property
    def staff_span(self) -> float:
        return self.bot - self.top

    def inside_any_staff(self, y: float) -> bool:
        return any(a <= y <= b for a, b in self.staves)

    def ledger_steps(self, y: float, part: str = "") -> int:
        """音符离开**它自己那片谱表**多少条加线的距离。12px = 一个音级。

        有 `part` 时按归属算：管弦乐谱表间距只有 30px，一个音挂 3 根加线（36px）
        就伸进相邻声部的谱表区，「最近的那片谱表」会把它算到别人头上 —— 报出
        「长笛的高音挂 0 根加线」这种不存在的缺陷。
        """
        own = self.staff_of(part) if part else None
        if own is not None:
            if own[0] <= y <= own[1]:
                return 0
            dist = min(abs(y - own[0]), abs(y - own[1]))
            return max(0, int(round(dist / 12.0)))
        if self.inside_any_staff(y):
            return 0
        dist = min(min(abs(y - a), abs(y - b)) for a, b in self.staves)
        return max(0, int(round(dist / 12.0)))


@dataclass
class Doc:
    width: float
    height: float
    objs: list[Obj]
    systems: list[System]
    sizes: dict[str, float]

    def role(self, name: str) -> list[Obj]:
        return [o for o in self.objs if o.role == name]

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for o in self.objs:
            out[o.role] = out.get(o.role, 0) + 1
        return out


# ------------------------------------------------------------------ 解析

def _num(v: str | None, default: float = 0.0) -> float:
    try:
        return float(v) if v is not None else default
    except (TypeError, ValueError):
        return default


def _style_sizes(root: ET.Element) -> dict[str, float]:
    """从内联 CSS 读每个 class 的字号。字号写在 `.mus { font-size: 22 }` 这类规则里，
    不读 CSS 就得把字号表复制一份到审计器 —— 两处各改一次，早晚对不上。"""
    sizes: dict[str, float] = {}
    for node in root.iter():
        if node.tag != f"{NS}style" or not node.text:
            continue
        for cls, size in re.findall(r"\.([\w-]+)\s*\{[^}]*?font-size:\s*([\d.]+)px", node.text):
            sizes.setdefault(cls, float(size))
    return sizes


def _char_w(ch: str, size: float) -> float:
    """近似字宽。只用于文本外框，误差 ±1 个字符以内，不影响碰撞判定的量级。"""
    code = ord(ch)
    if 0x4E00 <= code <= 0x9FFF:          # CJK 全角
        return size
    if 0x1D100 <= code <= 0x1D1FF:        # Musical Symbols
        # 字身框是正方形，但 𝄞 / 𝄢 / 𝄴 的**墨迹**只占一半宽。第一版用 0.95em，
        # 谱号 font-size=69.6 时算出 66px 宽的外框，把左边的乐器名「压」进去 ——
        # 语料里一报 144 条，判据直接失去意义。
        return size * 0.5
    return size * 0.54


def _text_box(o: ET.Element, sizes: dict[str, float]) -> tuple[float, float, float, float, str, float]:
    x = _num(o.get("x"))
    y = _num(o.get("y"))
    cls = o.get("class", "meta")
    size = _num(o.get("font-size"), sizes.get(cls, 16.0))
    style = o.get("style") or ""
    m = re.search(r"font-size:\s*([\d.]+)px", style)
    if m:
        size = float(m.group(1))
    s = "".join(o.itertext())
    width = sum(_char_w(c, size) for c in s)
    anchor = o.get("text-anchor", "start")
    if anchor == "middle":
        x0 = x - width / 2
    elif anchor == "end":
        x0 = x - width
    else:
        x0 = x
    # 基线到字身：上沿约 0.72 em，下沿约 0.20 em
    return x0, y - size * 0.72, x0 + width, y + size * 0.20, s, size


_D = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")


def _path_points(d: str) -> list[tuple[str, list[float]]]:
    """把 path 的 d 拆成 [(命令, 参数)]。只处理本渲染器实际用到的绝对命令。"""
    cmds: list[tuple[str, list[float]]] = []
    for tok in _D.findall(d):
        if tok.isalpha():
            cmds.append((tok.upper(), []))
        elif cmds:
            cmds[-1][1].append(float(tok))
    return cmds


def _quad_samples(cmds: list[tuple[str, list[float]]], n: int = 48) -> list[tuple[float, float]]:
    """二次贝塞尔取样。弧线是 Q 曲线，用控制点算外框会把弧高估成两倍，所以真要采样。"""
    pts: list[tuple[float, float]] = []
    cur = (0.0, 0.0)
    for cmd, args in cmds:
        if cmd == "M" and len(args) >= 2:
            cur = (args[0], args[1])
            pts.append(cur)
        elif cmd == "Q" and len(args) >= 4:
            (xa, ya), (cx, cy), (xb, yb) = cur, (args[0], args[1]), (args[2], args[3])
            for i in range(1, n + 1):
                t = i / n
                u = 1 - t
                pts.append((u * u * xa + 2 * u * t * cx + t * t * xb,
                            u * u * ya + 2 * u * t * cy + t * t * yb))
            cur = (xb, yb)
        elif cmd in ("L", "C") and len(args) >= 2:
            for i in range(0, len(args) - 1, 2):
                pts.append((args[i], args[i + 1]))
            cur = pts[-1] if pts else cur
    return pts


def parse_svg(text: str) -> Doc:
    root = ET.fromstring(text)
    sizes = _style_sizes(root)
    width = _num(root.get("width"), 0.0)
    height = _num(root.get("height"), 0.0)
    if not width or not height:
        vb = (root.get("viewBox") or "").split()
        if len(vb) == 4:
            width, height = float(vb[2]), float(vb[3])

    raw: list[Obj] = []
    arcs: list[tuple[Obj, list[tuple[float, float]]]] = []

    for o in root.iter():
        tag = o.tag.replace(NS, "")
        # 渲染器给踏板 / 装饰音打了显式 data-role。形状分类在这里靠不住：
        # 踏板线是长横线（会被数成第六根谱表线），颤音波浪线是 Q 路径
        # （会被当成圆滑线去判「扎进符头」）。显式标记优先于几何猜测。
        forced = o.get("data-role") or ""
        owner = o.get("data-part") or ""
        if tag == "ellipse":
            cx, cy = _num(o.get("cx")), _num(o.get("cy"))
            rx, ry = _num(o.get("rx")), _num(o.get("ry"))
            role = forced or ("notehead" if rx >= 5.0 else "dot")
            raw.append(Obj(role, cx - rx, cy - ry, cx + rx, cy + ry,
                           stroke_w=_num(o.get("stroke-width")),
                           cross=o.get("data-cross") == "1", part=owner))
        elif tag == "line":
            x1, y1 = _num(o.get("x1")), _num(o.get("y1"))
            x2, y2 = _num(o.get("x2")), _num(o.get("y2"))
            w = _num(o.get("stroke-width"))
            horiz = abs(y2 - y1) < 0.01
            length = abs(x2 - x1) if horiz else abs(y2 - y1)
            if horiz and length > 800:
                role = "staff"
            elif horiz and length <= 60:
                role = "ledger"
            elif not horiz and length > 60:
                role = "barline"
            elif not horiz:
                role = "stem"
            else:
                role = "hline"
            raw.append(Obj(forced or role, min(x1, x2), min(y1, y2),
                           max(x1, x2), max(y1, y2), stroke_w=w, part=owner))
        elif tag == "text":
            x0, y0, x1, y1, s, _size = _text_box(o, sizes)
            cls = o.get("class", "meta")
            role = "barnum" if cls == "mnum" else ("glyph" if cls == "mus" else "label")
            raw.append(Obj(forced or role, x0, y0, x1, y1, text=s, part=owner))
        elif tag == "path":
            d = o.get("d", "")
            cmds = _path_points(d)
            pts = _quad_samples(cmds)
            if not pts:
                continue
            kind = "".join(c for c, _a in cmds)
            filled = (o.get("fill") or "none") not in ("none", "")
            dx = max(p[0] for p in pts) - min(p[0] for p in pts)
            if filled:
                role = "shape"                      # 符杠等实心块
            elif "C" in kind and dx < 60:
                role = "brace"                      # 连谱号，贴在左边距
            elif "Q" in kind and dx >= 24:
                role = "arc"                        # 圆滑线 / 连音线
            elif "Q" in kind:
                role = "flag"                       # 符尾，跨度只有十几像素
            else:
                role = "shape"
            role = forced or role
            box = Obj(role, min(p[0] for p in pts), min(p[1] for p in pts),
                      max(p[0] for p in pts), max(p[1] for p in pts),
                      stroke_w=_num(o.get("stroke-width")))
            box.part = owner
            raw.append(box)
            if role == "arc":
                arcs.append((box, pts))

    # 谱表线：长横线里出现最多的描边色才是谱表，页眉页脚的浅色分隔线不是
    longs = [o for o in raw if o.role == "staff"]
    if longs:
        from collections import Counter
        # stroke_w 0.9 是本渲染器的谱表线宽；浅色分隔线是 1.0 / 2.0
        thin = [o for o in longs if o.stroke_w <= 0.95]
        keep = thin or longs
        for o in raw:
            if o.role == "staff" and o not in keep:
                o.role = "hline"

    systems = _build_systems(raw)
    # 音符按**最近系统的中线**归属，不做 ±220 的窗口扩张。
    # 窗口扩张的版本里，一个系统会把上下相邻系统各六七十个音符全收进来
    # （行距只有 228px，而窗口有 614px 高），于是 `ledger_excess` 把别人的
    # 低音算到自己头上，报出"一个音挂 18 根加线"这种不存在的缺陷。
    mids = [(s.top + s.bot) / 2.0 for s in systems]
    if mids:
        for o in raw:
            if o.role != "notehead":
                continue
            k = min(range(len(mids)), key=lambda i: abs(o.cy - mids[i]))
            systems[k].notes.append(o)
    doc = Doc(width, height, raw, systems, sizes)
    # 弧线采样点挂到 doc 上，避免 Obj 里塞几何细节
    doc.arc_pts = arcs                                     # type: ignore[attr-defined]
    return doc


def _build_systems(objs: list[Obj]) -> list[System]:
    """把长横线聚成大谱表系统。

    一片谱表 5 条线、线距 12px；上下两片之间隔 STAFF_GAP（78px）。所以先按 30px 聚成
    单片谱表，再按 130px 把相邻两片合成一个系统 —— 阈值必须跨越 STAFF_GAP，否则
    一个系统会被数成两个，跨度和留白全部算错。
    """
    staff = sorted((o for o in objs if o.role == "staff"), key=lambda o: o.cy)
    if not staff:
        return []

    staves: list[list[Obj]] = []
    for o in staff:
        if staves and o.cy - staves[-1][-1].cy < 30:
            staves[-1].append(o)
        else:
            staves.append([o])

    spans = [(g[0].cy, g[-1].cy) for g in staves if len(g) >= 4]
    owners = [next((o.part for o in g if o.part), "") for g in staves
              if len(g) >= 4]
    systems: list[System] = []
    for span, owner in zip(spans, owners):
        if systems and span[0] - systems[-1].bot < 130:
            systems[-1].staves.append(span)
            systems[-1].staff_parts.append(owner)
        else:
            systems.append(System(staves=[span], staff_parts=[owner]))
    return systems


# ------------------------------------------------------------------ 判定

def _inter(a: Obj, b: Obj) -> tuple[float, float, float, float] | None:
    x0, y0 = max(a.x0, b.x0), max(a.y0, b.y0)
    x1, y1 = min(a.x1, b.x1), min(a.y1, b.y1)
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1, y1


def _defect(code: str, sev: str, at: tuple[float, float], detail: str) -> dict:
    return {"code": code, "severity": sev,
            "at": [round(at[0], 1), round(at[1], 1)], "detail": detail}


def _arc_runs_into_notehead(doc: Doc) -> list[dict]:
    """弧线扎进符头。

    两端的音符本来就要被弧线"搭"住，所以跳过端点邻域；中间任何一个取样点落进符头外框，
    就是弧线从音符身上穿过去了 —— 上一轮那句「句尾那端飘在音上方 20 多像素」是反过来的
    同类问题，用同一个测法都能覆盖。
    """
    out: list[dict] = []
    noteheads = doc.role("notehead")
    for arc, pts in getattr(doc, "arc_pts", []):
        ends = [pts[0], pts[-1]]
        for p in pts[1:-1]:
            if any(abs(p[0] - e[0]) < 18 and abs(p[1] - e[1]) < 22 for e in ends):
                continue
            for n in noteheads:
                if n.x0 <= p[0] <= n.x1 and n.y0 <= p[1] <= n.y1:
                    out.append(_defect("arc_runs_into_notehead", SERIOUS, p,
                                       f"弧线穿过符头（符头中心 {n.cx:.0f},{n.cy:.0f}）"))
                    break
            else:
                continue
            break
    return out


def _notehead_overlaps(doc: Doc) -> list[dict]:
    """符头互相压住。

    和弦里相邻二度的两个符头要错位，错不开就会压在一起 —— 这不是审美问题，
    是「两个音看不出来是两个音」的读谱错误。相交面积 > 2 px² 才算，
    免得旋转椭圆的近似外框把正常的边缘接触报成缺陷。
    """
    out: list[dict] = []
    heads = sorted(doc.role("notehead") + doc.role("dot"), key=lambda o: o.x0)
    for i, a in enumerate(heads):
        for b in heads[i + 1:]:
            if b.x0 > a.x1:
                break
            box = _inter(a, b)
            if not box:
                continue
            area = (box[2] - box[0]) * (box[3] - box[1])
            if area > 2.0:
                out.append(_defect("notehead_overlap", SERIOUS, (box[0], box[1]),
                                   f"{a.role} 与 {b.role} 相交 {area:.0f} px²"))
    return out


def _glyph_into_notehead(doc: Doc) -> list[dict]:
    """临时记号 / 休止符 / 谱号被符头压住，或反过来压住符头。"""
    out: list[dict] = []
    heads = doc.role("notehead")
    for g in doc.role("glyph"):
        for n in heads:
            box = _inter(g, n)
            if box and (box[2] - box[0]) * (box[3] - box[1]) > 3.0:
                out.append(_defect("glyph_overlap_notehead", SERIOUS, (box[0], box[1]),
                                   f"字形「{g.text[:2]}」与符头相交"))
                break
    return out


def _barnum_arc(doc: Doc, min_gap: float = 3.0) -> list[dict]:
    """小节号被弧顶穿过。

    小节号在谱表上方 46px，圆滑线的顶点也会拱到谱表上方几十像素 —— 两者会在同一片空域里
    抢位置。

    这里必须用**弧线取样点**去量，不能用外框：一条跨三小节的圆滑线，外框横跨整行、
    纵跨整个拱高，用小节号去比外框等于「只要小节号在这行的拱高区间里就算撞上」，
    会把完全没碰到的位置全报成硬缺陷。取样点到矩形的最小距离才是真实间隙。
    """
    out: list[dict] = []
    arcs = getattr(doc, "arc_pts", [])
    if not arcs:
        return out
    for b in doc.role("barnum"):
        best = None
        for _arc, pts in arcs:
            for px, py in pts:
                dx = max(b.x0 - px, px - b.x1, 0.0)
                dy = max(b.y0 - py, py - b.y1, 0.0)
                gap = (dx * dx + dy * dy) ** 0.5
                if best is None or gap < best:
                    best = gap
                if best == 0.0:
                    break
            if best == 0.0:
                break
        if best is not None and best < min_gap:
            out.append(_defect("barnum_arc_close", SERIOUS if best <= 0.0 else WARN,
                               (b.cx, b.cy),
                               f"小节号「{b.text}」到弧线仅 {best:.1f}px"))
    return out


def _ledger_excess(doc: Doc, limit: int = 5) -> list[dict]:
    """单个音挂的加线过多。

    用几何算，不用数加线对象：和弦里的三个音各自会画一条加线，一列三根加线看着多，
    其实是三个音各一根，完全正常。判断的是**一个音**离开谱表有多远。
    """
    out: list[dict] = []
    for s in doc.systems:
        worst = 0
        worst_note = None
        for n in s.notes:
            steps = s.ledger_steps(n.cy, n.part)
            if steps > worst:
                worst, worst_note = steps, n
        if worst > limit and worst_note is not None:
            out.append(_defect("ledger_excess", WARN, (worst_note.cx, worst_note.cy),
                               f"一个音挂 {worst} 根加线"))
    return out


def _system_spread(doc: Doc, ratio: float = 1.9) -> list[dict]:
    """系统内音高跨度。

    大谱表本身跨 174px，音符再往外伸一点是正常的。这里只在跨度超过谱表近两倍时报警 ——
    那种系统在视线上会和相邻系统黏在一起，属于「这一行塞太多了」的信号，不是错误。

    阈值给得宽是故意的：这是给参数搜索用的损失项，宁可漏报也不要为了消掉 warn
    去改音乐（那属于数据侧的决定，不该被排版优化碰）。
    """
    out: list[dict] = []
    for s in doc.systems:
        if not s.notes or s.staff_span <= 0:
            continue
        lo = min(n.cy for n in s.notes)
        hi = max(n.cy for n in s.notes)
        spread = hi - lo
        if spread > s.staff_span * ratio:
            out.append(_defect("system_crowded", WARN, (doc.width / 2, (lo + hi) / 2),
                               f"音高跨度 {spread:.0f}px / 谱表 {s.staff_span:.0f}px"))
    return out


def _system_ink_gap(doc: Doc) -> list[dict]:
    """相邻两个系统之间的墨迹间距。

    这一项是最容易被漏掉的，因为它在**系统之外**：把小节号往上顶、把弧线拱得更高、
    把力度记号往下塞，单看一个系统都合规，但相邻两行会在中间撞上。

    实测教训：不加这一项时，参数搜索会把 `BARNUM_DY` 一路调到 56（小节号上沿顶出
    系统框），损失却一直是 0 —— 不是它改得对，是审计看不见。
    """
    out: list[dict] = []
    if len(doc.systems) < 2:
        return out

    bands: list[list[Obj]] = []
    for s in doc.systems:
        lo, hi = s.top - 90, s.bot + 90
        bands.append([o for o in doc.objs
                      if o.role not in ("staff", "hline") and o.cy >= lo and o.cy <= hi])

    for i in range(len(doc.systems) - 1):
        a, b = doc.systems[i], doc.systems[i + 1]
        # 按中位线切分归属，不能各扩 ±90px 去取：两行靠得近时窗口会重叠，同一个墨迹
        # 会被同时算进"上一行的下方"和"下一行的上方"，于是拿它跟自己比间距，恒为负 ——
        # `system_tight` 永远报不出来，而 `system_overlap` 只要有一个音落进中缝就误报。
        mid = (a.bot + b.top) / 2
        above = [o for o in bands[i] if o.cy < mid]
        below = [o for o in bands[i + 1] if o.cy >= mid]
        if not above or not below:
            continue
        bottom = max(o.y1 for o in above)
        top = min(o.y0 for o in below)
        gap = top - bottom
        if gap < 0:
            out.append(_defect("system_overlap", SERIOUS,
                               (doc.width / 2, (bottom + top) / 2),
                               f"第 {i + 1} 与第 {i + 2} 个系统墨迹重叠 {-gap:.1f}px"))
        elif gap < 8:
            out.append(_defect("system_tight", WARN,
                               (doc.width / 2, (bottom + top) / 2),
                               f"第 {i + 1} 与第 {i + 2} 个系统只隔 {gap:.1f}px"))
    return out


def _page_bottom(doc: Doc, limit: float = 0.16) -> list[dict]:
    """页底留白比。

    最后一页留白多是正常的（曲子就是在那结束的），所以这里只报数字，
    判定交给调用方：只有非末页留白过多才是问题。
    """
    if not doc.objs:
        return []
    bottom = max(o.y1 for o in doc.objs if o.role != "hline")
    ratio = (doc.height - bottom) / doc.height if doc.height else 0.0
    if ratio > limit:
        return [_defect("page_bottom_empty", WARN, (doc.width / 2, bottom),
                        f"页底留白 {ratio * 100:.1f}%")]
    return []


def _pedal_geometry(doc: Doc) -> list[dict]:
    """踏板记号必须在低音谱表**下方**，且落在某一行的版面里。

    这是新功能自己的判定器：踏板线画对了没人夸，画进谱表、画到页外却会让
    演奏者以为那是一条谱线。data-role 让它不会被当成谱表线，但也就没人管它
    在哪了 —— 这条把「在哪」补上。
    """
    out: list[dict] = []
    pedals = [o for o in doc.objs if o.role == "pedal"]
    if not pedals:
        return out
    staff = [o for o in doc.objs if o.role == "staff"]
    for p in pedals:
        for s in staff:
            # 谱表线是零高度的 line，用矩形相交（要求正面积）永远判不出来。
            # 要判的是「踏板的纵向范围跨过了这条谱线的 y」+ 横向有重叠。
            if (p.x0 <= s.x1 and s.x0 <= p.x1
                    and p.y0 <= s.cy <= p.y1):
                out.append(_defect("pedal_overlaps_staff", SERIOUS, (p.cx, p.cy),
                                   "踏板记号跨过谱表线，跑进谱表里了"))
                break
    if doc.systems:
        for p in pedals:
            if not any(s.top - 90 <= p.cy <= s.bot + 90 for s in doc.systems):
                out.append(_defect("pedal_outside_system", WARN, (p.cx, p.cy),
                                   "踏板记号落在所有系统的版面之外"))
    return out


def _ornament_geometry(doc: Doc) -> list[dict]:
    """装饰音符号不许压住它要装饰的那个符头。

    倚音小符头是 gracenote 角色，本来就该紧挨主音，不参与这条判定；
    这里只管 tr / 波音 / 回音这些画在符头上方的符号。
    """
    out: list[dict] = []
    heads = doc.role("notehead")
    for o in doc.objs:
        if o.role != "ornament":
            continue
        for n in heads:
            box = _inter(o, n)
            if box and (box[2] - box[0]) * (box[3] - box[1]) > 3.0:
                out.append(_defect("ornament_overlaps_notehead", SERIOUS,
                                   (n.cx, n.cy), "装饰音符号与符头相交"))
                break
    return out


def _crossstaff_geometry(doc: Doc) -> list[dict]:
    """跨谱表的音跑到目标谱表之外时，**必须挂着加线**。

    这是新功能自己的判定器。跨谱表最容易出的错不是「画歪了」——是渲染器换谱表时
    漏换了一处加线基准：符头挪到高音谱表上，加线仍按低音谱表的高度画，于是音符
    悬在两片谱表之间，既没有线也没有归属。人眼在一整页里看不出来，只有数坐标才行。

    判据：符头在目标谱表的五线之外 → 同一横坐标附近必须有一根加线落在它旁边
    （最近的加线离符头不超过一个音级）。谱表之内的跨谱表音不需要加线，跳过。
    """
    out: list[dict] = []
    heads = [o for o in doc.objs if o.role == "notehead" and o.cross]
    if not heads:
        return out
    ledgers = [o for o in doc.objs if o.role == "ledger"]
    for n in heads:
        if not doc.systems:
            break
        owner = min(doc.systems, key=lambda s: abs(n.cy - (s.top + s.bot) / 2.0))
        # 谱表正下方的那一个「间」不需要加线（第一根加线在线位 step-2 上）。
        # 用「离谱表多少个音级」判，而不是用「在不在五条线之间」判 ——
        # 后者会把整个间都算成谱表外，报出一堆不存在的缺线。
        if owner.ledger_steps(n.cy, n.part) <= 0:
            continue
        near = [lg for lg in ledgers
                if abs(lg.cx - n.cx) <= 60 and abs(lg.cy - n.cy) <= 13]
        if not near:
            out.append(_defect("crossstaff_ledger_missing", SERIOUS, (n.cx, n.cy),
                               "跨谱表的音落在目标谱表之外，却没有加线支撑"))
    return out


def _staff_collision(doc: Doc) -> list[dict]:
    """一个 part 的墨迹侵入了**别的 part** 的谱表区。

    管弦乐总谱的谱表间距只有 30px（压缩后更小），而一个音挂 3 根加线就是 36px ——
    高音区的加线会直接压到上方声部的谱表上，力度记号会掉进下方声部的谱表里。
    读谱的人在总谱上分不清哪条线是谁的，而这种错在分谱上完全看不到。

    只在有 `data-part` 时判（钢琴谱没有 part 归属，它的跨谱表另有判据）。
    按 (part, 被侵入的 part) 聚合，每对只报一次并带次数 —— 18 片谱表逐个元素报
    会刷屏。
    """
    out: list[dict] = []
    if not any(s.staff_parts and any(s.staff_parts) for s in doc.systems):
        return out
    watch = ("notehead", "ledger", "stem", "arc", "flag", "glyph", "shape")
    hits: dict[tuple[str, str], list[Obj]] = {}
    for s in doc.systems:
        for o in doc.objs:
            if not o.part or o.role not in watch:
                continue
            if s.staff_of(o.part) is None:
                continue
            for span, pid in zip(s.staves, s.staff_parts):
                if not pid or pid == o.part:
                    continue
                if span[0] <= o.cy <= span[1]:
                    hits.setdefault((o.part, pid), []).append(o)
                    break
    for (src, dst), objs in sorted(hits.items()):
        first = min(objs, key=lambda o: (o.y0, o.x0))
        out.append(_defect(
            "staff_collision", SERIOUS, (first.cx, first.cy),
            f"{src} 的 {first.role} 压进 {dst} 的谱表区（{len(objs)} 处）"))
    return out


def _label_overlap(doc: Doc) -> list[dict]:
    """乐器名压到谱表或音符上。

    乐器名栏 `LABEL_W=138px` 是固定的；分谱数多、名字长的时候，名字会伸进
    谱表起点的位置。压在谱表线上的乐器名等于没写 —— 读者不知道这一行是谁的。
    """
    out: list[dict] = []
    labels = [o for o in doc.role("label") if o.part]
    if not labels:
        return out
    targets = doc.role("staff") + doc.role("notehead") + doc.role("glyph")
    seen: set[str] = set()
    for lb in labels:
        for t in targets:
            if not _inter(lb, t):
                continue
            if lb.part in seen:
                break
            seen.add(lb.part)
            out.append(_defect(
                "label_overlap", SERIOUS, (lb.cx, lb.cy),
                f"{lb.part} 的乐器名「{lb.text}」压到 {t.role} 上"))
            break
    return out


def _gap_compressed(doc: Doc, readable: float = 20.0, minimal: float = 12.0) -> list[dict]:
    """谱表间距被压缩到读不出来。

    渲染器的 `_fit` 会把间距压到 0.28 倍来把编制塞进一页 —— 压到 30×0.28 = 8.4px
    时，谱表间距比谱表线距（12px）还窄，加线必然压到相邻声部。`_fit` 放不下会
    报错，但「放得下」不等于「读得出来」，这条判据管的是后者。
    """
    out: list[dict] = []
    for si, s in enumerate(doc.systems):
        if len(s.staves) < 2:
            continue
        for i in range(len(s.staves) - 1):
            gap = s.staves[i + 1][0] - s.staves[i][1]
            if gap >= readable:
                continue
            a = s.staff_parts[i] if i < len(s.staff_parts) else ""
            b = s.staff_parts[i + 1] if i + 1 < len(s.staff_parts) else ""
            sev = SERIOUS if gap < minimal else WARN
            out.append(_defect(
                "gap_compressed", sev,
                (0.0, (s.staves[i][1] + s.staves[i + 1][0]) / 2),
                f"系统 {si + 1} 里 {a or '?'} 与 {b or '?'} 的谱表间距只有 "
                f"{gap:.1f}px（可读下限 {readable}px）"))
    return out


def _sagitta(pts: list[tuple[float, float]]) -> float:
    """拱高：弧线相对两端连线的最大偏移。

    这是**审美量**，不是缺陷量 —— 它只用来防止参数搜索把弧线压成一条直线。
    缺陷数已经归零时，搜索若还继续压弧高，谱面会「合规但难看」，这里就是那道反对票。
    """
    if len(pts) < 3:
        return 0.0
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    if abs(x1 - x0) < 1e-6:
        return 0.0
    best = 0.0
    for x, y in pts:
        t = (x - x0) / (x1 - x0)
        best = max(best, abs(y0 + (y1 - y0) * t - y))
    return best


def audit(text_or_doc: str | Doc, *, barnum_gap: float = 3.0) -> dict:
    doc = parse_svg(text_or_doc) if isinstance(text_or_doc, str) else text_or_doc
    defects: list[dict] = []
    defects += _notehead_overlaps(doc)
    defects += _glyph_into_notehead(doc)
    defects += _arc_runs_into_notehead(doc)
    defects += _barnum_arc(doc, min_gap=barnum_gap)
    defects += _ledger_excess(doc)
    defects += _system_spread(doc)
    defects += _system_ink_gap(doc)
    defects += _page_bottom(doc)
    defects += _pedal_geometry(doc)
    defects += _ornament_geometry(doc)
    defects += _crossstaff_geometry(doc)
    defects += _staff_collision(doc)
    defects += _label_overlap(doc)
    defects += _gap_compressed(doc)

    serious = sum(1 for d in defects if d["severity"] == SERIOUS)
    warn = len(defects) - serious
    by_code: dict[str, int] = {}
    for d in defects:
        by_code[d["code"]] = by_code.get(d["code"], 0) + 1
    counts = doc.counts()
    arcs = [pts for _a, pts in getattr(doc, "arc_pts", []) if pts and pts[-1][0] - pts[0][0] > 40]
    sag = [_sagitta(p) for p in arcs]
    # 只有谱表、没有音符的页面是合法的（封面、全休止页、刚分页的空行），
    # 审计器不能因此崩 —— 崩一次，整条交付链就断了，而它本来该做的是报"这里没东西"。
    spreads = [max(n.cy for n in s.notes) - min(n.cy for n in s.notes)
               for s in doc.systems if s.notes]
    return {
        "ok": serious == 0,
        "score": serious * WEIGHT[SERIOUS] + warn * WEIGHT[WARN],
        "serious": serious,
        "warn": warn,
        "byCode": by_code,
        "defects": defects,
        "objects": counts,
        "systems": len(doc.systems),
        "arcCount": len(sag),
        "sagittaMean": round(sum(sag) / len(sag), 2) if sag else 0.0,
        "sagittaMin": round(min(sag), 2) if sag else 0.0,
        "spreadMax": round(max(spreads), 1) if spreads else 0.0,
        "bottomRatio": round((doc.height - max((o.y1 for o in doc.objs), default=0)) / doc.height, 4)
        if doc.height else 0.0,
        "page": {"w": doc.width, "h": doc.height},
    }


def audit_file(path: str | Path, **kw) -> dict:
    p = Path(path)
    rep = audit(p.read_text(encoding="utf-8"), **kw)
    rep["file"] = str(p)
    return rep


def audit_many(paths: list[str | Path], **kw) -> dict:
    pages = [audit_file(p, **kw) for p in paths]
    return _aggregate(pages)


def audit_svgs(svgs: list[str], names: list[str] | None = None, **kw) -> dict:
    """直接审内存里的 SVG 字符串。

    参数搜索每试一组常数就要审一次，走文件系统等于每组多两次磁盘往返；
    而且中间结果不该落盘 —— artifacts/ 里堆满试验品，下次就没人分得清哪份是交付。
    """
    labels = names or [f"page{i}" for i in range(1, len(svgs) + 1)]
    pages = []
    for name, svg in zip(labels, svgs):
        rep = audit(svg, **kw)
        rep["file"] = name
        pages.append(rep)
    return _aggregate(pages)


def _aggregate(pages: list[dict]) -> dict:
    codes: dict[str, int] = {}
    for r in pages:
        for k, v in r["byCode"].items():
            codes[k] = codes.get(k, 0) + v
    arcs = sum(p["arcCount"] for p in pages)
    sag = (sum(p["sagittaMean"] * p["arcCount"] for p in pages) / arcs) if arcs else 0.0
    return {
        "pages": len(pages),
        "ok": all(p["ok"] for p in pages),
        "serious": sum(p["serious"] for p in pages),
        "warn": sum(p["warn"] for p in pages),
        "score": sum(p["score"] for p in pages),
        "arcCount": arcs,
        "sagittaMean": round(sag, 2),
        "byCode": codes,
        "perPage": pages,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="审计渲染产物：把几何缺陷数出来")
    ap.add_argument("paths", nargs="+", help="SVG 文件或目录")
    ap.add_argument("--json", action="store_true", help="机器可读")
    ap.add_argument("--verbose", "-v", action="store_true", help="列出每条缺陷")
    args = ap.parse_args(argv)

    files: list[Path] = []
    for raw in args.paths:
        p = Path(raw)
        if p.is_dir():
            files += sorted(p.glob("*.svg"))
        else:
            files.append(p)
    if not files:
        print("没有找到 SVG。", file=sys.stderr)
        return 1

    report = audit_many(files)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    print(f"\n审计 {report['pages']} 页：硬缺陷 {report['serious']}，"
          f"警告 {report['warn']}，加权分 {report['score']}")
    for r in report["perPage"]:
        objs = r["objects"]
        print(f"  {Path(r['file']).name}")
        print(f"    符头 {objs.get('notehead', 0)} · 弧线 {objs.get('arc', 0)} · "
              f"小节号 {objs.get('barnum', 0)} · 系统 {r['systems']} · "
              f"跨度 {r['spreadMax']}px · 拱高均值 {r['sagittaMean']}px · "
              f"页底留白 {r['bottomRatio'] * 100:.1f}%")
        if args.verbose:
            for d in r["defects"]:
                print(f"    [{d['severity']}] {d['code']} @({d['at'][0]:.0f},"
                      f"{d['at'][1]:.0f}) {d['detail']}")
    if report["byCode"]:
        print("\n按类型：" + "、".join(f"{k} {v}" for k, v in sorted(report["byCode"].items())))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
