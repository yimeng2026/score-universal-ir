"""Unified Sheet Music Image Renderer (Subsystem C) for Score Universal IR.

Renders any ScoreIR v2 bundle into a clean, uniform, concise-yet-complete
sheet music image (PNG via Pillow, or zero-dependency SVG).

Design goals:
1. Unified Layout: Identical header/metadata bar, measure grid, typography,
   contrast, and footer across all 10+ notation families.
2. Concise & Complete: Strips internal debug fields (_line, sha256, raw JSON)
   from the visual canvas while preserving every musical element needed for
   reading and performance.
3. Lossless Traceability: Embeds `scoreir_sha256` and compact rule metadata in
   PNG tEXt chunks / SVG <metadata> without cluttering the score.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from html import escape as html_escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .visual_spec import (NotationVisualProfile, UnifiedScoreStyle, get_profile,
                          profile_from_rule)

try:
    from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


# ---------------------------------------------------------------------------
# Font discovery (CJK + Latin + Math/Symbols)
# ---------------------------------------------------------------------------

_FONT_CANDIDATES_BOLD = [
    os.environ.get("SCOREIR_FONT_BOLD", ""),
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/Dengb.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/PingFang.ttc",
]

_FONT_CANDIDATES_REGULAR = [
    os.environ.get("SCOREIR_FONT_REGULAR", ""),
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/Deng.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/PingFang.ttc",
]

_FONT_CANDIDATES_MONO = [
    os.environ.get("SCOREIR_FONT_MONO", ""),
    "C:/Windows/Fonts/consola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
]


def _pick_font_path(candidates: Sequence[str]) -> Optional[str]:
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def _load_pil_font(size: int, bold: bool = False, mono: bool = False):
    if not HAS_PIL:
        raise RuntimeError("Pillow is required for PNG rendering.")
    if mono:
        path = _pick_font_path(_FONT_CANDIDATES_MONO) or _pick_font_path(_FONT_CANDIDATES_REGULAR)
    elif bold:
        path = _pick_font_path(_FONT_CANDIDATES_BOLD) or _pick_font_path(_FONT_CANDIDATES_REGULAR)
    else:
        path = _pick_font_path(_FONT_CANDIDATES_REGULAR)
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def rasterize_many(svg_paths: list[str | Path], width: int = 1400,
                   chunk: int = 40) -> dict[str, bool]:
    """批量光栅化：一次启动把多张 SVG 转成同名 .png，返回 {svg: ok}。

    为什么必须批量：Inkscape 每启动一次要 5 秒左右（还要加载字体配置），
    43 页分谱逐页调就是 4 分钟，其中 95% 的时间花在启动上。一次传 40 个文件
    只花 7 秒 —— 同一批图，快四倍。分谱 55 份 × 40 页，这个差别是 7 小时和
    1 小时的区别。
    """
    import shutil
    import subprocess

    paths = [Path(p) for p in svg_paths]
    ok: dict[str, bool] = {str(p): False for p in paths}
    if not paths:
        return ok
    if shutil.which("inkscape"):
        for i in range(0, len(paths), chunk):
            group = paths[i:i + chunk]
            cmd = ["inkscape", "--export-type=png", f"--export-width={width}",
                   "--export-background=white", *[str(p) for p in group]]
            try:
                subprocess.run(cmd, check=True, capture_output=True, timeout=600)
            except Exception:
                continue
            for p in group:
                png = p.with_suffix(".png")
                if png.exists() and png.stat().st_size > 0:
                    ok[str(p)] = True
    # 批量没成功的零头再逐张试（其他工具/单张调用）
    for p in paths:
        if ok[str(p)]:
            continue
        png = p.with_suffix(".png")
        ok[str(p)] = rasterize_svg(p, png, width=width)
    return ok


def rasterize_svg(svg_path: str | Path, png_path: str | Path, width: int = 1400) -> bool:
    """Rasterize an SVG with whatever local tool is available (no Python deps).

    Order: Inkscape -> rsvg-convert -> ImageMagick. Returns True on success.
    """
    import shutil
    import subprocess

    svg_path, png_path = Path(svg_path), Path(png_path)
    candidates = []
    if shutil.which("inkscape"):
        candidates.append([
            "inkscape", str(svg_path), "--export-type=png",
            f"--export-filename={png_path}", f"--export-width={width}",
            "--export-background=white",
        ])
    if shutil.which("rsvg-convert"):
        candidates.append(["rsvg-convert", "-w", str(width), "-o", str(png_path), str(svg_path)])
    if shutil.which("magick"):
        candidates.append(["magick", "-background", "white", str(svg_path), str(png_path)])
    if shutil.which("resvg"):
        candidates.append(["resvg", str(svg_path), str(png_path)])

    for cmd in candidates:
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=90)
            if png_path.exists() and png_path.stat().st_size > 0:
                return True
        except Exception:
            continue
    return False


# ---------------------------------------------------------------------------
# Pitch & Duration Normalization Helpers
# ---------------------------------------------------------------------------

_NOTE_TO_STEP = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}


def _parse_pitch_staff_step(pitch: str, clef: str = "treble") -> Tuple[int, str]:
    """Return (diatonic_step_from_bottom_line, accidental_symbol).

    In treble clef, bottom line is E4 (4*7 + 2 = 30).
    In bass clef, bottom line is G2 (2*7 + 4 = 18).
    """
    if not pitch or str(pitch).lower() in ("r", "rest", "0", "-"):
        return 4, ""
    m = re.match(r"^([A-Ga-g])([#b♯♭♮]?)(-?\d+)?$", str(pitch).strip())
    if not m:
        return 4, ""
    letter = m.group(1).upper()
    acc = m.group(2) or ""
    acc = acc.replace("#", "♯").replace("b", "♭")
    octave = int(m.group(3)) if m.group(3) is not None else 4
    abs_step = octave * 7 + _NOTE_TO_STEP.get(letter, 0)
    ref_step = 18 if str(clef).lower().startswith("bass") else 30  # E4=30, G2=18
    return abs_step - ref_step, acc


def _duration_beats(dur: Any) -> float:
    if dur is None:
        return 1.0
    if isinstance(dur, (int, float)):
        return float(dur)
    s = str(dur).strip().lower()
    # Corpora use fractional durations ("1/4" = quarter, "1/8" = eighth).
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", s)
    if m:
        num, den = int(m.group(1)), int(m.group(2))
        return (4.0 * num / den) if den else 1.0
    mapping = {
        "w": 4.0, "whole": 4.0, "1": 4.0,
        "h": 2.0, "half": 2.0, "2": 2.0,
        "q": 1.0, "quarter": 1.0, "4": 1.0,
        "e": 0.5, "eighth": 0.5, "8": 0.5,
        "s": 0.25, "sixteenth": 0.25, "16": 0.25,
    }
    return mapping.get(s, 1.0)


def _display_technique_cn(surface: str, analysis: Dict[str, Any]) -> str:
    """Recover the Chinese technique glyph (勾/挑/抹...) from a composite surface.

    Rules map techniques to pinyin ids ("gou") for machine semantics, but the
    printed score must stay in Chinese. Subtracting the other decoded parts from
    the original surface is the most reliable way back.
    """
    tech = str(analysis.get("technique") or "")
    s = str(surface or "")
    for part in (analysis.get("leftFinger"), analysis.get("hui"), analysis.get("string")):
        if part:
            s = s.replace(str(part), "", 1)
    s = s.strip()
    return s or tech


_CN_NUMERALS = {
    1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七",
    8: "八", 9: "九", 10: "十", 11: "十一", 12: "十二", 13: "十三",
}


def _num_to_cn(value: Any) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return _CN_NUMERALS.get(value, str(value))
    s = str(value)
    return _CN_NUMERALS.get(int(s), s) if s.isdigit() else s


def _reverse_vocab(vocabs: Dict[str, Any], name: str) -> Dict[str, str]:
    return {str(v): k for k, v in (vocabs.get(name) or {}).items()}


_INSTRUMENT_CN = {
    "daluo": "大锣", "xiaoluo": "小锣", "bo": "钹", "naobo": "铙钹",
    "gu": "鼓", "bangu": "板鼓", "tanggu": "堂鼓", "rest": "休止",
}

_SHAPE_CN = {
    "line": "线", "linear": "线", "curve": "曲线", "gliss": "滑音",
    "circle": "点", "dot": "点", "rect": "块", "block": "块",
    "cluster": "音簇", "square": "方块", "box": "块",
}


def _build_display(analysis: Dict[str, Any], vocabs: Dict[str, Any]) -> Dict[str, str]:
    """Map machine ids back to printable glyphs using the rule vocabulary."""
    out: Dict[str, str] = {}
    for fieldname, vocabname in (
        ("leftFinger", "leftFinger"), ("technique", "technique"), ("symbol", "symbol"),
    ):
        val = analysis.get(fieldname)
        if val is None:
            continue
        out[fieldname] = _reverse_vocab(vocabs, vocabname).get(str(val), str(val))
    inst = analysis.get("instrument")
    if inst is not None:
        out["instrument"] = _INSTRUMENT_CN.get(str(inst), str(inst))
    for fieldname in ("hui", "string"):
        val = analysis.get(fieldname)
        if val is not None:
            out[fieldname] = _num_to_cn(val)
    return out


def _normalize_event_analysis(analysis: Dict[str, Any], vocabs: Dict[str, Any]) -> Dict[str, Any]:
    """Map each family's real IR field names onto the renderer's canonical names.

    Real corpora are inconsistent by design (they follow each notation's own
    semantics): CMN uses noteName+octave, figured bass uses bassNote+fig,
    gongche uses an English symbol id, graphic uses primitive+pitchBand.
    Normalizing here keeps every SVG/PNG backend simple and complete.
    """
    a = dict(analysis)
    if "duration" not in a and "d" in a:
        a["duration"] = a["d"]
    if "pitch" not in a:
        name = a.get("noteName") or a.get("bassNote")
        if name:
            octv = a.get("octave")
            acc = a.get("accidental") or ""
            a["pitch"] = f"{name}{acc}{octv}" if octv is not None else str(name)
    if "figures" not in a and "fig" in a:
        a["figures"] = a["fig"]
    if "syllable" not in a and a.get("symbol") is not None:
        a["syllable"] = _reverse_vocab(vocabs, "symbol").get(str(a["symbol"]), str(a["symbol"]))
    if "register" not in a and "pitchBand" in a:
        a["register"] = a["pitchBand"]
    # `primitive` is the authoritative geometry for graphic scores.
    if a.get("primitive"):
        a["shape"] = a["primitive"]
    elif "shape" not in a:
        a["shape"] = "dot"
    return a


# ---------------------------------------------------------------------------
# Bundle Normalization (IR dict / IRBundle -> Measure-grouped RenderModel)
# ---------------------------------------------------------------------------

@dataclass
class RenderEvent:
    raw: Dict[str, Any]
    surface: str
    analysis: Dict[str, Any]
    display: Dict[str, str] = field(default_factory=dict)
    is_rest: bool = False


@dataclass
class RenderMeasure:
    number: int
    events: List[RenderEvent]


@dataclass
class RenderScoreModel:
    rule_id: str
    profile: NotationVisualProfile
    title: str
    composer: str
    metadata_chips: List[str]
    measures: List[RenderMeasure]
    ir_sha256: str
    bundle_version: str
    clef: str = "treble"


def _extract_bundle_dict(bundle: Any) -> Dict[str, Any]:
    if hasattr(bundle, "to_dict"):
        return bundle.to_dict()
    if isinstance(bundle, dict):
        return bundle
    raise TypeError("bundle must be an IRBundle or dict")


_HEADER_ALIASES = {
    "曲名": "title", "标题": "title", "title": "title", "name": "title",
    "作曲": "composer", "作者": "composer", "composer": "composer",
    "调号": "key", "调": "key", "key": "key",
    "拍号": "time", "time": "time",
    "速度": "tempo", "tempo": "tempo",
    "谱号": "clef", "clef": "clef",
    "定弦": "tuning", "tuning": "tuning",
    "调式": "mode", "mode": "mode",
    "板眼": "ban", "ban": "ban", "diao": "diao",
    "锣鼓点": "pattern", "pattern": "pattern",
    "raga": "raga", "tala": "tala", "duration": "duration",
    "编制": "ensemble", "ensemble": "ensemble",
}


def _normalize_header_key(key: Any) -> str:
    k = str(key or "").strip()
    if not k:
        return ""
    return _HEADER_ALIASES.get(k, _HEADER_ALIASES.get(k.lower(), k))


def _put_header(out: Dict[str, str], key: Any, value: Any) -> None:
    """Merge one header field; title/composer from header nodes win over metadata."""
    k = _normalize_header_key(key)
    if not k or value is None:
        return
    v = str(value).strip()
    if not v:
        return
    if k in ("title", "composer") or k not in out:
        out[k] = v


def _parse_header_surface(surface: str, out: Dict[str, str]) -> None:
    """Parse `# title: X`, `^key=value` style header surfaces."""
    s = str(surface or "").strip()
    if not s:
        return
    s = re.sub(r"^[#^]+\s*", "", s)
    m = re.match(r"^([^:=]{1,32})\s*[:=]\s*(.+)$", s)
    if m:
        _put_header(out, m.group(1).strip(), m.group(2).strip())


def _beats_per_measure(time_sig: Any) -> float:
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", str(time_sig or "").strip())
    if not m:
        return 4.0
    num, den = int(m.group(1)), int(m.group(2))
    if den <= 0:
        return 4.0
    return max(1.0, num * (4.0 / den))


def _regroup_events(events: List["RenderEvent"], beats_per_measure: float,
                    max_events: int = 8) -> List["RenderMeasure"]:
    measures: List[RenderMeasure] = []
    current: List[RenderEvent] = []
    acc = 0.0
    for ev in events:
        current.append(ev)
        acc += _duration_beats(ev.analysis.get("duration"))
        if acc >= beats_per_measure - 1e-6 or len(current) >= max_events:
            measures.append(RenderMeasure(number=len(measures) + 1, events=current))
            current, acc = [], 0.0
    if current:
        measures.append(RenderMeasure(number=len(measures) + 1, events=current))
    return measures


def build_render_model(bundle: Any) -> RenderScoreModel:
    """Convert an IRBundle or dict into a clean, unified RenderScoreModel."""
    data = _extract_bundle_dict(bundle)
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ir_sha = hashlib.sha256(canonical).hexdigest()

    rule_info = data.get("rule") or {}
    rule_id = (
        rule_info.get("id")
        or data.get("profile")
        or "cmn"
    )
    render_block = rule_info.get("render") if isinstance(rule_info.get("render"), dict) else None
    profile = profile_from_rule(rule_id, render_block)
    vocabs = rule_info.get("vocabularies") or {}

    meta = data.get("metadata") or {}
    nodes = data.get("nodes") or []

    # Collect header metadata from metadata dict and header nodes.
    header_fields: Dict[str, str] = {}
    for k, v in meta.items():
        if isinstance(v, (str, int, float)) and str(v).strip():
            _put_header(header_fields, k, v)

    measures: List[RenderMeasure] = []
    current_events: List[RenderEvent] = []
    measure_idx = 1
    saw_barline = False

    prev_neume_step = 4
    for node in nodes:
        ntype = (node.get("type") or "").lower()
        analysis = _normalize_event_analysis(node.get("analysis") or {}, vocabs)
        surface = str(node.get("surface") or "").strip()

        if ntype in ("header", "meta", "metadata"):
            # Legacy corpora encode headers as {"key": "...", "value": "..."}
            if "key" in analysis and "value" in analysis:
                _put_header(header_fields, analysis.get("key"), analysis.get("value"))
            elif isinstance(analysis.get("attributes"), list):
                for pair in analysis["attributes"]:
                    if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                        _put_header(header_fields, pair[0], pair[1])
            else:
                for k, v in analysis.items():
                    if k.startswith("_") or k in profile.omitted_debug_fields:
                        continue
                    if isinstance(v, (str, int, float)):
                        _put_header(header_fields, k, v)
            _parse_header_surface(surface, header_fields)
            continue

        if ntype in ("bar", "barline", "measure_break") or surface in ("|", "||", "|]"):
            saw_barline = True
            if current_events:
                measures.append(RenderMeasure(number=measure_idx, events=current_events))
                measure_idx += 1
                current_events = []
            continue

        is_rest = (
            ntype == "rest"
            or str(analysis.get("pitch", "")).lower() in ("r", "rest")
            or str(analysis.get("degree", "")) == "0"
            or surface in ("0", "r", "rest", "𝄽")
        )
        # Neumes carry contour, not absolute pitch: walk a virtual staff cursor.
        if profile.rule_id == "neume" and "pitch" not in (node.get("analysis") or {}):
            contour = str(analysis.get("contour") or "").lower()
            if contour in ("up", "ascending", "asc"):
                prev_neume_step = min(9, prev_neume_step + 1)
            elif contour in ("down", "descending", "desc"):
                prev_neume_step = max(-1, prev_neume_step - 1)
            analysis["_renderStep"] = prev_neume_step
        current_events.append(
            RenderEvent(raw=node, surface=surface, analysis=analysis,
                        display=_build_display(analysis, vocabs), is_rest=is_rest)
        )

    if current_events:
        measures.append(RenderMeasure(number=measure_idx, events=current_events))

    # Fallback if no measures at all
    if not measures:
        measures.append(RenderMeasure(number=1, events=[]))
    elif not saw_barline and len(measures) == 1 and len(measures[0].events) > 4:
        # Corpora without explicit barlines (gesture / tab / neume) would cram
        # every event onto one horizontal line. Regroup by beats for readability.
        measures = _regroup_events(
            measures[0].events,
            beats_per_measure=_beats_per_measure(header_fields.get("time")),
        ) or measures

    title = header_fields.get("title") or data.get("title") or "Untitled Score"
    composer = header_fields.get("composer") or ""

    # Build concise, complete metadata chips strictly from profile.required_header_fields
    chips: List[str] = []
    label_map = {
        "key": "调号",
        "time": "拍号",
        "tempo": "速度",
        "clef": "谱号",
        "tuning": "定弦",
        "mode": "调式",
        "diao": "调",
        "ban": "板眼",
        "pattern": "锣鼓点",
        "raga": "Raga",
        "tala": "Tala",
        "duration": "时长",
        "ensemble": "编制",
    }
    for f in profile.required_header_fields:
        if f in ("title", "composer"):
            continue
        val = header_fields.get(f)
        if val:
            lbl = label_map.get(f, f)
            chips.append(f"{lbl}: {val}")

    return RenderScoreModel(
        rule_id=rule_id,
        profile=profile,
        title=title,
        composer=composer,
        metadata_chips=chips,
        measures=measures,
        ir_sha256=ir_sha,
        bundle_version=str(data.get("irVersion", "2.0.0")),
        clef=str(header_fields.get("clef") or ("bass" if rule_id == "figuredbass" else "treble")).lower(),
    )


# ---------------------------------------------------------------------------
# Unified PNG Renderer (Pillow, 2x Supersampled for Crisp Anti-Aliasing)
# ---------------------------------------------------------------------------

class UnifiedScoreRenderer:
    """Renders RenderScoreModel into unified PNG or SVG sheet music images."""

    def __init__(self, style: Optional[UnifiedScoreStyle] = None):
        self.style = style or UnifiedScoreStyle()

    def _compute_systems(self, model: RenderScoreModel) -> List[List[RenderMeasure]]:
        per_sys = self.style.measures_per_system
        return [
            model.measures[i : i + per_sys]
            for i in range(0, len(model.measures), per_sys)
        ]

    def _system_height(self, kind: str) -> int:
        if kind == "staff":
            return 144
        if kind == "tab":
            return 154
        if kind == "jianzipu":
            return 156
        if kind == "graphic":
            return 150
        return 126  # jianpu, grid_symbol

    # ---------------- PNG Rendering ----------------

    def render_png(self, bundle: Any, output_path: str | Path) -> Path:
        output_path = Path(output_path)
        kind = build_render_model(bundle).profile.renderer_kind
        if kind == "grand" or not HAS_PIL:
            # No Pillow (or 大谱表 only has a vector backend): rasterize the SVG.
            svg_path = output_path.with_suffix(".svg")
            self.render_svg(bundle, svg_path)
            if rasterize_svg(svg_path, output_path, width=self.style.canvas_width):
                return output_path
            raise RuntimeError(
                "Pillow 未安装，且未找到 Inkscape / rsvg-convert / ImageMagick；请改用 SVG 输出。"
            )

        model = build_render_model(bundle)
        st = self.style
        systems = self._compute_systems(model)
        sys_h = self._system_height(model.profile.renderer_kind)

        total_h = (
            st.margin_top
            + st.header_height
            + len(systems) * sys_h
            + max(0, len(systems) - 1) * st.system_gap
            + st.footer_height
            + st.margin_bottom
        )

        # Render at 2x scale then downsample with LANCZOS for crisp typography & lines
        S = 2
        W, H = st.canvas_width * S, total_h * S
        img = Image.new("RGB", (W, H), st.bg_color)
        draw = ImageDraw.Draw(img)

        f_title = _load_pil_font(st.title_size * S, bold=True)
        f_sub = _load_pil_font(st.subtitle_size * S, bold=False)
        f_badge = _load_pil_font(st.badge_size * S, bold=True)
        f_meta = _load_pil_font(st.meta_size * S, bold=False)
        f_mnum = _load_pil_font(st.measure_num_size * S, bold=True)
        f_sym = _load_pil_font(st.symbol_size * S, bold=True)
        f_ann = _load_pil_font(st.annotation_size * S, bold=False)
        f_foot = _load_pil_font(st.footer_size * S, bold=False)

        mx = st.margin_x * S
        y = st.margin_top * S

        # --- 1. Unified Header Block ---
        # Notation system badge (top-left)
        badge_text = model.profile.badge_label
        bb = draw.textbbox((0, 0), badge_text, font=f_badge)
        bw = (bb[2] - bb[0]) + 28 * S
        bh = (bb[3] - bb[1]) + 14 * S
        draw.rounded_rectangle(
            [mx, y, mx + bw, y + bh],
            radius=6 * S,
            fill=st.accent_bg,
            outline=st.accent_border,
            width=1 * S,
        )
        draw.text((mx + 14 * S, y + 6 * S), badge_text, fill=st.accent_fg, font=f_badge)

        # Composer (top-right, if present)
        if model.composer:
            cb = draw.textbbox((0, 0), model.composer, font=f_sub)
            cw = cb[2] - cb[0]
            draw.text((W - mx - cw, y + 4 * S), model.composer, fill=st.ink_secondary, font=f_sub)

        # Title (centered)
        tb = draw.textbbox((0, 0), model.title, font=f_title)
        tw = tb[2] - tb[0]
        draw.text(((W - tw) // 2, y + 6 * S), model.title, fill=st.ink_primary, font=f_title)

        # Metadata chips row (centered below title)
        meta_line = "   ·   ".join(model.metadata_chips) if model.metadata_chips else model.profile.display_name
        mb = draw.textbbox((0, 0), meta_line, font=f_meta)
        mw = mb[2] - mb[0]
        draw.text(((W - mw) // 2, y + 60 * S), meta_line, fill=st.ink_secondary, font=f_meta)

        # Clean divider line
        div_y = y + st.header_height * S - 14 * S
        draw.line([(mx, div_y), (W - mx, div_y)], fill=st.rule_divider_color, width=2 * S)

        # --- 2. Unified System Grid ---
        body_y = y + st.header_height * S
        usable_w = W - 2 * mx
        kind = model.profile.renderer_kind
        clef = model.clef

        for sys_idx, sys_measures in enumerate(systems):
            sy = body_y + sys_idx * (sys_h + st.system_gap) * S
            is_last_sys = sys_idx == len(systems) - 1
            n_m = len(sys_measures)
            # Justify the last (possibly partial) system to fill the page width.
            if is_last_sys and n_m < st.measures_per_system:
                m_w = usable_w / max(1, n_m)
            else:
                m_w = usable_w / st.measures_per_system

            if kind == "staff":
                self._draw_staff_system_pil(
                    draw, mx, sy, m_w * n_m, sys_measures, st, S,
                    f_mnum, f_sym, f_ann, clef, is_last_sys, m_w
                )
            elif kind == "tab":
                self._draw_tab_system_pil(
                    draw, mx, sy, m_w * n_m, sys_measures, st, S,
                    f_mnum, f_sym, f_ann, is_last_sys, m_w
                )
            elif kind == "jianzipu":
                self._draw_jianzipu_system_pil(
                    draw, mx, sy, m_w * n_m, sys_measures, st, S,
                    f_mnum, f_sym, f_ann, is_last_sys, m_w
                )
            elif kind == "graphic":
                self._draw_graphic_system_pil(
                    draw, mx, sy, m_w * n_m, sys_measures, st, S,
                    f_mnum, f_sym, f_ann, is_last_sys, m_w
                )
            else:
                self._draw_jianpu_or_grid_pil(
                    draw, mx, sy, m_w * n_m, sys_measures, st, S,
                    f_mnum, f_sym, f_ann, is_last_sys, m_w, kind
                )

        # --- 3. Minimalist Footer ---
        fy = H - st.margin_bottom * S - 10 * S
        draw.line([(mx, fy - 12 * S), (W - mx, fy - 12 * S)], fill=st.rule_divider_color, width=1 * S)
        foot_left = f"Score Universal IR v{model.bundle_version}  ·  {model.rule_id.upper()}"
        foot_right = f"ID: {model.ir_sha256[:12]}   |   Page 1 / 1"
        draw.text((mx, fy), foot_left, fill=st.ink_secondary, font=f_foot)
        fb = draw.textbbox((0, 0), foot_right, font=f_foot)
        draw.text((W - mx - (fb[2] - fb[0]), fy), foot_right, fill=st.ink_secondary, font=f_foot)

        # Downsample 2x -> 1x for crisp edges
        final_img = img.resize((st.canvas_width, total_h), Image.Resampling.LANCZOS)

        png_info = PngImagePlugin.PngInfo()
        png_info.add_text("scoreir_version", model.bundle_version)
        png_info.add_text("scoreir_rule", model.rule_id)
        png_info.add_text("scoreir_sha256", model.ir_sha256)

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        final_img.save(out, format="PNG", pnginfo=png_info, dpi=(300, 300))
        return out

    def _draw_staff_system_pil(
        self, draw, mx, sy, sys_w, measures, st, S,
        f_mnum, f_sym, f_ann, clef, is_last_sys, m_w
    ):
        line_gap = 12 * S
        top_y = sy + 28 * S
        bot_y = top_y + 4 * line_gap
        # 5 staff lines
        for i in range(5):
            ly = top_y + i * line_gap
            draw.line([(mx, ly), (mx + sys_w, ly)], fill=st.staff_line_color, width=1 * S)

        # Clef label on left
        clef_txt = "𝄞" if clef == "treble" else "𝄢"
        draw.text((mx + 6 * S, top_y + 2 * S), "G" if clef == "treble" else "F", fill=st.ink_primary, font=f_sym)

        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            # Measure number
            draw.text((x0 + 4 * S, sy + 2 * S), str(m.number), fill=st.ink_secondary, font=f_mnum)
            # Left barline
            draw.line([(x0, top_y), (x0, bot_y)], fill=st.barline_color, width=2 * S)
            # Right barline (double bar on final measure)
            if idx == len(measures) - 1:
                if is_last_sys:
                    draw.line([(x1 - 6 * S, top_y), (x1 - 6 * S, bot_y)], fill=st.barline_color, width=1 * S)
                    draw.line([(x1, top_y), (x1, bot_y)], fill=st.barline_color, width=4 * S)
                else:
                    draw.line([(x1, top_y), (x1, bot_y)], fill=st.barline_color, width=2 * S)

            pad_left = 36 * S if idx == 0 else 18 * S
            n_ev = max(1, len(m.events))
            step_x = (m_w - pad_left - 14 * S) / n_ev

            for ei, ev in enumerate(m.events):
                cx = x0 + pad_left + ei * step_x + step_x * 0.35
                a = ev.analysis
                beats = _duration_beats(a.get("duration"))

                if ev.is_rest:
                    ry = top_y + 1.5 * line_gap
                    draw.rectangle([cx - 6 * S, ry, cx + 6 * S, ry + 6 * S], fill=st.ink_primary)
                    continue

                pitch = a.get("pitch") or a.get("bass") or ev.surface
                step, acc = _parse_pitch_staff_step(str(pitch), clef)
                # step=0 is bottom line (bot_y); each step moves up by line_gap/2
                ny = bot_y - step * (line_gap / 2)

                # Ledger lines if outside staff
                if step < 0:
                    for ls in range(-2, step - 1, -2):
                        ly = bot_y - ls * (line_gap / 2)
                        draw.line([(cx - 11 * S, ly), (cx + 11 * S, ly)], fill=st.staff_line_color, width=1 * S)
                elif step > 8:
                    for ls in range(10, step + 1, 2):
                        ly = bot_y - ls * (line_gap / 2)
                        draw.line([(cx - 11 * S, ly), (cx + 11 * S, ly)], fill=st.staff_line_color, width=1 * S)

                if acc:
                    draw.text((cx - 18 * S, ny - 10 * S), acc, fill=st.ink_primary, font=f_ann)

                # Notehead
                rx, ry = 7 * S, 5 * S
                is_hollow = beats >= 2.0
                if is_hollow:
                    draw.ellipse([cx - rx, ny - ry, cx + rx, ny + ry], fill=st.bg_color, outline=st.ink_primary, width=2 * S)
                else:
                    draw.ellipse([cx - rx, ny - ry, cx + rx, ny + ry], fill=st.ink_primary)

                # Stem (for < 4 beats)
                if beats < 4.0:
                    stem_up = step < 4
                    sx = cx + rx - 1 * S if stem_up else cx - rx + 1 * S
                    sy2 = ny - 32 * S if stem_up else ny + 32 * S
                    draw.line([(sx, ny), (sx, sy2)], fill=st.ink_primary, width=2 * S)
                    # Flag for eighth/sixteenth
                    if beats <= 0.5:
                        flag_y = sy2 + 8 * S if stem_up else sy2 - 8 * S
                        draw.line([(sx, sy2), (sx + 8 * S, flag_y)], fill=st.ink_primary, width=2 * S)
                    if beats <= 0.25:
                        flag_y2 = sy2 + 15 * S if stem_up else sy2 - 15 * S
                        draw.line([(sx, sy2 + (7 * S if stem_up else -7 * S)), (sx + 8 * S, flag_y2)], fill=st.ink_primary, width=2 * S)

                # Articulation: draw staccato as a dot, not an English word
                articulation = str(a.get("a") or "").lower()
                if articulation in ("staccato", "stacc.", "stacc"):
                    draw.ellipse([cx - 2.2 * S, ny - 16 * S, cx + 2.2 * S, ny - 11.6 * S], fill=st.ink_primary)
                elif articulation:
                    draw.text((cx - 8 * S, bot_y + 32 * S), articulation, fill=st.ink_secondary, font=f_ann)

                # Dynamic / figured bass / syllable annotation below staff
                sub = a.get("dynamic") or a.get("figures") or a.get("syllable") or ""
                if sub:
                    draw.text((cx - 8 * S, bot_y + 18 * S), str(sub), fill=st.ink_secondary, font=f_ann)

    def _draw_tab_system_pil(
        self, draw, mx, sy, sys_w, measures, st, S,
        f_mnum, f_sym, f_ann, is_last_sys, m_w
    ):
        n_strings = 6
        line_gap = 14 * S
        top_y = sy + 28 * S
        bot_y = top_y + (n_strings - 1) * line_gap
        for i in range(n_strings):
            ly = top_y + i * line_gap
            draw.line([(mx, ly), (mx + sys_w, ly)], fill=st.staff_line_color, width=1 * S)

        # Vertical TAB label with clean white background mask
        draw.rectangle([mx + 5 * S, top_y + 2 * S, mx + 22 * S, bot_y - 2 * S], fill=st.bg_color)
        for idx, ch in enumerate(("T", "A", "B")):
            draw.text((mx + 8 * S, top_y + idx * 22 * S + 4 * S), ch, fill=st.ink_primary, font=f_ann)

        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            draw.text((x0 + 4 * S, sy + 2 * S), str(m.number), fill=st.ink_secondary, font=f_mnum)
            draw.line([(x0, top_y), (x0, bot_y)], fill=st.barline_color, width=2 * S)
            if idx == len(measures) - 1:
                draw.line([(x1, top_y), (x1, bot_y)], fill=st.barline_color, width=(4 if is_last_sys else 2) * S)

            pad_left = 34 * S if idx == 0 else 18 * S
            n_ev = max(1, len(m.events))
            step_x = (m_w - pad_left - 14 * S) / n_ev
            for ei, ev in enumerate(m.events):
                cx = x0 + pad_left + ei * step_x + step_x * 0.35
                a = ev.analysis
                string_num = int(a.get("string") or 1)
                string_num = max(1, min(n_strings, string_num))
                fret = str(a.get("fret") if a.get("fret") is not None else ev.surface or "0")
                tech = str(a.get("technique") or "")
                ny = top_y + (string_num - 1) * line_gap

                # White pill mask so fret number reads cleanly over string line
                fb = draw.textbbox((0, 0), fret, font=f_ann)
                fw, fh = fb[2] - fb[0], fb[3] - fb[1]
                draw.rectangle([cx - fw / 2 - 4 * S, ny - fh / 2 - 2 * S, cx + fw / 2 + 4 * S, ny + fh / 2 + 4 * S], fill=st.bg_color)
                draw.text((cx - fw / 2, ny - fh / 2 - 2 * S), fret, fill=st.ink_primary, font=f_ann)

                if tech:
                    draw.text((cx + fw / 2 + 3 * S, ny - fh / 2 - 4 * S), tech, fill=st.accent_fg, font=f_ann)

                # Duration stem below tab
                beats = _duration_beats(a.get("duration"))
                if beats < 4.0:
                    draw.line([(cx, bot_y + 8 * S), (cx, bot_y + 24 * S)], fill=st.ink_secondary, width=2 * S)
                    if beats <= 0.5:
                        draw.line([(cx, bot_y + 24 * S), (cx + 7 * S, bot_y + 20 * S)], fill=st.ink_secondary, width=2 * S)

    def _draw_jianzipu_system_pil(
        self, draw, mx, sy, sys_w, measures, st, S,
        f_mnum, f_sym, f_ann, is_last_sys, m_w
    ):
        top_y = sy + 28 * S
        card_h = 84 * S
        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            draw.text((x0 + 4 * S, sy + 2 * S), f"段 {m.number}", fill=st.ink_secondary, font=f_mnum)
            draw.line([(x0, top_y), (x0, top_y + card_h)], fill=st.rule_divider_color, width=2 * S)
            if idx == len(measures) - 1:
                draw.line([(x1, top_y), (x1, top_y + card_h)], fill=st.barline_color, width=(3 if is_last_sys else 2) * S)

            n_ev = max(1, len(m.events))
            step_x = (m_w - 24 * S) / n_ev
            for ei, ev in enumerate(m.events):
                cx = x0 + 12 * S + ei * step_x + step_x * 0.45
                a = ev.analysis
                lf = ev.display.get("leftFinger") or str(a.get("leftFinger") or "")
                hui = ev.display.get("hui") or str(a.get("hui") or "")
                tech = ev.display.get("technique") or _display_technique_cn(ev.surface, a)
                string_s = ev.display.get("string") or str(a.get("string") or "")

                # Clean traditional 减字 character block
                top_glyph = f"{lf}{hui}".strip() or "·"
                bot_glyph = f"{tech}{string_s}".strip() or ev.surface
                box_w = 46 * S
                draw.rounded_rectangle(
                    [cx - box_w / 2, top_y, cx + box_w / 2, top_y + card_h - 16 * S],
                    radius=5 * S,
                    fill="#F9FAFB",
                    outline=st.rule_divider_color,
                    width=1 * S,
                )
                tb1 = draw.textbbox((0, 0), top_glyph, font=f_ann)
                draw.text((cx - (tb1[2] - tb1[0]) / 2, top_y + 6 * S), top_glyph, fill=st.ink_secondary, font=f_ann)
                tb2 = draw.textbbox((0, 0), bot_glyph, font=f_sym)
                draw.text((cx - (tb2[2] - tb2[0]) / 2, top_y + 28 * S), bot_glyph, fill=st.ink_primary, font=f_sym)

                # Concise action gloss below
                gloss = f"{string_s}弦" if string_s else ""
                if gloss:
                    gb = draw.textbbox((0, 0), gloss, font=f_ann)
                    draw.text((cx - (gb[2] - gb[0]) / 2, top_y + card_h - 10 * S), gloss, fill=st.ink_secondary, font=f_ann)

    def _draw_jianpu_or_grid_pil(
        self, draw, mx, sy, sys_w, measures, st, S,
        f_mnum, f_sym, f_ann, is_last_sys, m_w, kind
    ):
        top_y = sy + 28 * S
        bot_y = top_y + 62 * S
        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            draw.text((x0 + 4 * S, sy + 2 * S), str(m.number), fill=st.ink_secondary, font=f_mnum)
            draw.line([(x0, top_y), (x0, bot_y)], fill=st.barline_color, width=2 * S)
            if idx == len(measures) - 1:
                if is_last_sys:
                    draw.line([(x1 - 6 * S, top_y), (x1 - 6 * S, bot_y)], fill=st.barline_color, width=1 * S)
                    draw.line([(x1, top_y), (x1, bot_y)], fill=st.barline_color, width=4 * S)
                else:
                    draw.line([(x1, top_y), (x1, bot_y)], fill=st.barline_color, width=2 * S)

            n_ev = max(1, len(m.events))
            step_x = (m_w - 24 * S) / n_ev
            for ei, ev in enumerate(m.events):
                cx = x0 + 14 * S + ei * step_x + step_x * 0.4
                a = ev.analysis
                main_sym = str(
                    a.get("degree")
                    or a.get("swara")
                    or a.get("syllable")
                    or ev.surface
                    or "0"
                )
                sb = draw.textbbox((0, 0), main_sym, font=f_sym)
                sw, sh = sb[2] - sb[0], sb[3] - sb[1]
                draw.text((cx - sw / 2, top_y + 12 * S), main_sym, fill=st.ink_primary, font=f_sym)

                # Octave dots
                octave = int(a.get("octave") or 0)
                if octave > 0:
                    for oi in range(min(2, octave)):
                        draw.ellipse([cx - 2.5 * S, top_y + (6 - oi * 6) * S, cx + 2.5 * S, top_y + (11 - oi * 6) * S], fill=st.ink_primary)
                elif octave < 0:
                    for oi in range(min(2, abs(octave))):
                        draw.ellipse([cx - 2.5 * S, top_y + (46 + oi * 6) * S, cx + 2.5 * S, top_y + (51 + oi * 6) * S], fill=st.ink_primary)

                # Duration underlines (for jianpu)
                beats = _duration_beats(a.get("duration"))
                if beats <= 0.5:
                    draw.line([(cx - 10 * S, top_y + 44 * S), (cx + 10 * S, top_y + 44 * S)], fill=st.ink_primary, width=2 * S)
                if beats <= 0.25:
                    draw.line([(cx - 10 * S, top_y + 49 * S), (cx + 10 * S, top_y + 49 * S)], fill=st.ink_primary, width=2 * S)
                if beats >= 2.0 and not ev.is_rest:
                    draw.text((cx + sw / 2 + 8 * S, top_y + 12 * S), "—", fill=st.ink_primary, font=f_sym)

                # Lyric / Banyan / Instrument annotation below
                sub = str(a.get("lyric") or a.get("banyan") or a.get("instrument") or a.get("ornament") or "")
                if sub:
                    ab = draw.textbbox((0, 0), sub, font=f_ann)
                    draw.text((cx - (ab[2] - ab[0]) / 2, bot_y + 6 * S), sub, fill=st.ink_secondary, font=f_ann)

    def _draw_graphic_system_pil(
        self, draw, mx, sy, sys_w, measures, st, S,
        f_mnum, f_sym, f_ann, is_last_sys, m_w
    ):
        top_y = sy + 28 * S
        lane_h = 84 * S
        draw.rectangle([mx, top_y, mx + sys_w, top_y + lane_h], outline=st.rule_divider_color, width=1 * S)
        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            draw.text((x0 + 4 * S, sy + 2 * S), f"{m.number}", fill=st.ink_secondary, font=f_mnum)
            draw.line([(x0, top_y), (x0, top_y + lane_h)], fill=st.rule_divider_color, width=1 * S)
            n_ev = max(1, len(m.events))
            step_x = (m_w - 20 * S) / n_ev
            for ei, ev in enumerate(m.events):
                cx = x0 + 10 * S + ei * step_x + step_x * 0.45
                a = ev.analysis
                shape = str(a.get("shape") or "dot").lower()
                reg = str(a.get("register") or "mid").lower()
                cy = top_y + (22 * S if reg == "high" else (62 * S if reg == "low" else 42 * S))
                if shape in ("line", "gliss", "bar"):
                    draw.line([(cx - 16 * S, cy + 8 * S), (cx + 16 * S, cy - 8 * S)], fill=st.ink_primary, width=4 * S)
                elif shape in ("cluster", "block"):
                    draw.rectangle([cx - 12 * S, cy - 10 * S, cx + 12 * S, cy + 10 * S], fill=st.ink_primary)
                else:
                    draw.ellipse([cx - 9 * S, cy - 9 * S, cx + 9 * S, cy + 9 * S], fill=st.accent_fg)
                lbl = str(a.get("dynamic") or ev.surface or "")
                if lbl:
                    draw.text((cx - 8 * S, top_y + lane_h + 6 * S), lbl, fill=st.ink_secondary, font=f_ann)

    # ---------------- Zero-Dependency SVG Rendering ----------------

    def render_svg(self, bundle: Any, output_path: Optional[str | Path] = None) -> str:
        """Render unified vector SVG with zero external dependencies.

        This is the reference backend: for every notation family it must carry
        the same musical information as the PNG backend (fingerings, hui,
        strings, octave dots, lyrics, techniques, dynamics...).
        """
        model = build_render_model(bundle)
        st = self.style

        if model.profile.renderer_kind == "grand":
            # 钢琴大谱表：双谱表 + 双声部 + 和弦，走专用排版后端
            from .render_piano import render_grand_svg
            svg_str = render_grand_svg(bundle, st)
            if output_path is not None:
                out = Path(output_path)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(svg_str, encoding="utf-8")
            return svg_str

        systems = self._compute_systems(model)
        sys_h = self._system_height(model.profile.renderer_kind)

        total_h = (
            st.margin_top
            + st.header_height
            + len(systems) * sys_h
            + max(0, len(systems) - 1) * st.system_gap
            + st.footer_height
            + st.margin_bottom
        )
        W = st.canvas_width
        mx = st.margin_x
        usable_w = W - 2 * mx
        fam = '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Noto Sans", sans-serif'

        parts: List[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{total_h}" viewBox="0 0 {W} {total_h}">',
            f'  <metadata><scoreir version="{html_escape(model.bundle_version)}" rule="{html_escape(model.rule_id)}" sha256="{model.ir_sha256}"/></metadata>',
            f'  <rect width="{W}" height="{total_h}" fill="{st.bg_color}"/>',
            f'  <style>',
            f'    text {{ font-family: {fam}; }}',
            f'    .title {{ font-size: {st.title_size}px; font-weight: 700; fill: {st.ink_primary}; }}',
            f'    .meta {{ font-size: {st.meta_size}px; fill: {st.ink_secondary}; }}',
            f'    .badge {{ font-size: {st.badge_size}px; font-weight: 700; fill: {st.accent_fg}; }}',
            f'    .mnum {{ font-size: {st.measure_num_size}px; font-weight: 700; fill: {st.ink_secondary}; }}',
            f'    .sym {{ font-size: {st.symbol_size}px; font-weight: 700; fill: {st.ink_primary}; }}',
            f'    .sym2 {{ font-size: {st.symbol_size + 6}px; font-weight: 700; fill: {st.ink_primary}; }}',
            f'    .ann {{ font-size: {st.annotation_size}px; fill: {st.ink_secondary}; }}',
            f'    .tech {{ font-size: {st.annotation_size}px; font-weight: 700; fill: {st.accent_fg}; }}',
            f'    .foot {{ font-size: {st.footer_size}px; fill: {st.ink_secondary}; }}',
            f'    .clef {{ font-size: 34px; font-weight: 700; fill: {st.ink_primary}; font-family: "Segoe UI Symbol", "Noto Music", "Bravura", serif; }}',
            f'  </style>',
        ]

        y = st.margin_top
        badge_w = max(140, len(model.profile.badge_label) * 13 + 28)
        parts.append(f'  <rect x="{mx}" y="{y}" width="{badge_w}" height="32" rx="6" fill="{st.accent_bg}" stroke="{st.accent_border}"/>')
        parts.append(f'  <text x="{mx + 14}" y="{y + 22}" class="badge">{html_escape(model.profile.badge_label)}</text>')
        if model.composer:
            parts.append(f'  <text x="{W - mx}" y="{y + 22}" text-anchor="end" class="meta">{html_escape(model.composer)}</text>')
        parts.append(f'  <text x="{W / 2}" y="{y + 38}" text-anchor="middle" class="title">{html_escape(model.title)}</text>')
        meta_line = "   ·   ".join(model.metadata_chips) if model.metadata_chips else model.profile.display_name
        parts.append(f'  <text x="{W / 2}" y="{y + 72}" text-anchor="middle" class="meta">{html_escape(meta_line)}</text>')
        div_y = y + st.header_height - 14
        parts.append(f'  <line x1="{mx}" y1="{div_y}" x2="{W - mx}" y2="{div_y}" stroke="{st.rule_divider_color}" stroke-width="2"/>')

        body_y = y + st.header_height
        kind = model.profile.renderer_kind
        clef = model.clef

        for sys_idx, sys_measures in enumerate(systems):
            sy = body_y + sys_idx * (sys_h + st.system_gap)
            n_m = len(sys_measures)
            is_last_sys = sys_idx == len(systems) - 1
            # Justify the last (possibly partial) system so a 1-measure score
            # fills the page instead of hugging the left margin.
            if is_last_sys and n_m < st.measures_per_system:
                m_w = usable_w / max(1, n_m)
            else:
                m_w = usable_w / st.measures_per_system
            sys_w = m_w * n_m

            if kind == "staff":
                parts += self._svg_staff(mx, sy, sys_w, sys_measures, st, m_w, clef, is_last_sys)
            elif kind == "tab":
                parts += self._svg_tab(mx, sy, sys_w, sys_measures, st, m_w, is_last_sys)
            elif kind == "jianzipu":
                parts += self._svg_jianzipu(mx, sy, sys_w, sys_measures, st, m_w, is_last_sys)
            elif kind == "graphic":
                parts += self._svg_graphic(mx, sy, sys_w, sys_measures, st, m_w, is_last_sys)
            else:  # jianpu / grid_symbol
                parts += self._svg_jianpu_grid(mx, sy, sys_w, sys_measures, st, m_w, is_last_sys, kind)

        fy = total_h - st.margin_bottom - 10
        parts.append(f'  <line x1="{mx}" y1="{fy - 14}" x2="{W - mx}" y2="{fy - 14}" stroke="{st.rule_divider_color}" stroke-width="1"/>')
        parts.append(f'  <text x="{mx}" y="{fy}" class="foot">Score Universal IR v{html_escape(model.bundle_version)}  ·  {html_escape(model.rule_id.upper())}</text>')
        parts.append(f'  <text x="{W - mx}" y="{fy}" text-anchor="end" class="foot">ID: {model.ir_sha256[:12]}   |   Page 1 / 1</text>')
        parts.append("</svg>")

        svg_str = "\n".join(parts)
        if output_path is not None:
            out = Path(output_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(svg_str, encoding="utf-8")
        return svg_str

    # ---- SVG per-family backends ----

    def _svg_staff(self, mx, sy, sys_w, measures, st, m_w, clef, is_last_sys) -> List[str]:
        out: List[str] = []
        lg = 12
        top_y = sy + 28
        bot_y = top_y + 4 * lg
        for i in range(5):
            out.append(f'  <line x1="{mx}" y1="{top_y + i * lg}" x2="{mx + sys_w}" y2="{top_y + i * lg}" stroke="{st.staff_line_color}" stroke-width="1"/>')
        out.append(f'  <text x="{mx + 4}" y="{top_y + 36}" class="clef">{"𝄞" if clef == "treble" else "𝄢"}</text>')

        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            out.append(f'  <text x="{x0 + 4}" y="{sy + 14}" class="mnum">{m.number}</text>')
            out.append(f'  <line x1="{x0}" y1="{top_y}" x2="{x0}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="2"/>')
            if idx == len(measures) - 1:
                if is_last_sys:
                    out.append(f'  <line x1="{x1 - 6}" y1="{top_y}" x2="{x1 - 6}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="1"/>')
                    out.append(f'  <line x1="{x1}" y1="{top_y}" x2="{x1}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="4"/>')
                else:
                    out.append(f'  <line x1="{x1}" y1="{top_y}" x2="{x1}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="2"/>')

            pad_l = 36 if idx == 0 else 18
            step_x = (m_w - pad_l - 14) / max(1, len(m.events))
            for ei, ev in enumerate(m.events):
                cx = x0 + pad_l + ei * step_x + step_x * 0.35
                a = ev.analysis
                beats = _duration_beats(a.get("duration"))

                if ev.is_rest:
                    out.append(f'  <rect x="{cx - 6}" y="{top_y + 18}" width="12" height="6" fill="{st.ink_primary}"/>')
                    sub = str(a.get("dynamic") or "")
                    if sub:
                        out.append(f'  <text x="{cx}" y="{bot_y + 22}" text-anchor="middle" class="ann">{html_escape(sub)}</text>')
                    continue

                pitch = a.get("pitch") or a.get("bass") or ev.surface
                step, acc = _parse_pitch_staff_step(str(pitch), clef)
                if "_renderStep" in a:
                    step = int(a["_renderStep"])
                    acc = ""
                ny = bot_y - step * (lg / 2)

                if step < 0:
                    for ls in range(-2, step - 1, -2):
                        out.append(f'  <line x1="{cx - 11}" y1="{bot_y - ls * (lg / 2)}" x2="{cx + 11}" y2="{bot_y - ls * (lg / 2)}" stroke="{st.staff_line_color}" stroke-width="1"/>')
                elif step > 8:
                    for ls in range(10, step + 1, 2):
                        out.append(f'  <line x1="{cx - 11}" y1="{bot_y - ls * (lg / 2)}" x2="{cx + 11}" y2="{bot_y - ls * (lg / 2)}" stroke="{st.staff_line_color}" stroke-width="1"/>')

                if acc:
                    out.append(f'  <text x="{cx - 17}" y="{ny + 5}" class="ann">{html_escape(acc)}</text>')

                if "neumeType" in a:
                    # Neumes use square heads, not round noteheads.
                    out.append(f'  <rect x="{cx - 6}" y="{ny - 5}" width="12" height="10" fill="{st.ink_primary}"/>')
                elif beats >= 2.0:
                    out.append(f'  <ellipse cx="{cx}" cy="{ny}" rx="7" ry="5" fill="{st.bg_color}" stroke="{st.ink_primary}" stroke-width="2"/>')
                else:
                    out.append(f'  <ellipse cx="{cx}" cy="{ny}" rx="7" ry="5" fill="{st.ink_primary}" stroke="{st.ink_primary}" stroke-width="2"/>')

                if beats < 4.0:
                    up = step < 4
                    sx = cx + 6 if up else cx - 6
                    sy2 = ny - 32 if up else ny + 32
                    out.append(f'  <line x1="{sx}" y1="{ny}" x2="{sx}" y2="{sy2}" stroke="{st.ink_primary}" stroke-width="2"/>')
                    if beats <= 0.5:
                        out.append(f'  <line x1="{sx}" y1="{sy2}" x2="{sx + 8}" y2="{sy2 + (8 if up else -8)}" stroke="{st.ink_primary}" stroke-width="2"/>')
                    if beats <= 0.25:
                        base = sy2 + (7 if up else -7)
                        out.append(f'  <line x1="{sx}" y1="{base}" x2="{sx + 8}" y2="{base + (8 if up else -8)}" stroke="{st.ink_primary}" stroke-width="2"/>')

                articulation = str(a.get("a") or "").lower()
                if articulation in ("staccato", "stacc.", "stacc"):
                    out.append(f'  <circle cx="{cx}" cy="{ny - 14}" r="2.2" fill="{st.ink_primary}"/>')
                elif articulation:
                    out.append(f'  <text x="{cx}" y="{bot_y + 36}" text-anchor="middle" class="ann">{html_escape(articulation)}</text>')

                sub = a.get("dynamic") or a.get("figures") or a.get("syllable") or ""
                if sub:
                    out.append(f'  <text x="{cx}" y="{bot_y + 22}" text-anchor="middle" class="ann">{html_escape(str(sub))}</text>')
        return out

    def _svg_tab(self, mx, sy, sys_w, measures, st, m_w, is_last_sys) -> List[str]:
        out: List[str] = []
        n_strings = 6
        lg = 14
        top_y = sy + 28
        bot_y = top_y + (n_strings - 1) * lg
        for i in range(n_strings):
            out.append(f'  <line x1="{mx}" y1="{top_y + i * lg}" x2="{mx + sys_w}" y2="{top_y + i * lg}" stroke="{st.staff_line_color}" stroke-width="1"/>')
        out.append(f'  <rect x="{mx + 4}" y="{top_y + 2}" width="18" height="{bot_y - top_y - 4}" fill="{st.bg_color}"/>')
        for i, ch in enumerate(("T", "A", "B")):
            out.append(f'  <text x="{mx + 7}" y="{top_y + 16 + i * 22}" class="mnum">{ch}</text>')

        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            out.append(f'  <text x="{x0 + 4}" y="{sy + 14}" class="mnum">{m.number}</text>')
            out.append(f'  <line x1="{x0}" y1="{top_y}" x2="{x0}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="2"/>')
            if idx == len(measures) - 1:
                out.append(f'  <line x1="{x1}" y1="{top_y}" x2="{x1}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="{4 if is_last_sys else 2}"/>')

            pad_l = 34 if idx == 0 else 18
            step_x = (m_w - pad_l - 14) / max(1, len(m.events))
            for ei, ev in enumerate(m.events):
                cx = x0 + pad_l + ei * step_x + step_x * 0.35
                a = ev.analysis
                try:
                    s_num = max(1, min(n_strings, int(a.get("string") or 1)))
                except (TypeError, ValueError):
                    s_num = 1
                fret = str(a.get("fret") if a.get("fret") is not None else ev.surface or "0")
                ny = top_y + (s_num - 1) * lg
                tech = str(a.get("technique") or "")
                w = max(14, len(fret) * 9)
                out.append(f'  <rect x="{cx - w / 2}" y="{ny - 8}" width="{w}" height="16" fill="{st.bg_color}"/>')
                out.append(f'  <text x="{cx}" y="{ny + 5}" text-anchor="middle" class="ann" style="fill:{st.ink_primary};font-weight:700">{html_escape(fret)}</text>')
                if tech:
                    out.append(f'  <text x="{cx + w / 2 + 4}" y="{ny - 4}" class="tech">{html_escape(tech)}</text>')
                beats = _duration_beats(a.get("duration"))
                if beats < 4.0:
                    out.append(f'  <line x1="{cx}" y1="{bot_y + 8}" x2="{cx}" y2="{bot_y + 24}" stroke="{st.ink_secondary}" stroke-width="2"/>')
                    if beats <= 0.5:
                        out.append(f'  <line x1="{cx}" y1="{bot_y + 24}" x2="{cx + 7}" y2="{bot_y + 20}" stroke="{st.ink_secondary}" stroke-width="2"/>')
        return out

    def _svg_jianzipu(self, mx, sy, sys_w, measures, st, m_w, is_last_sys) -> List[str]:
        out: List[str] = []
        top_y = sy + 28
        card_h = 84
        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            out.append(f'  <text x="{x0 + 4}" y="{sy + 14}" class="mnum">段 {m.number}</text>')
            out.append(f'  <line x1="{x0}" y1="{top_y}" x2="{x0}" y2="{top_y + card_h}" stroke="{st.rule_divider_color}" stroke-width="2"/>')
            if idx == len(measures) - 1:
                out.append(f'  <line x1="{x1}" y1="{top_y}" x2="{x1}" y2="{top_y + card_h}" stroke="{st.barline_color}" stroke-width="{3 if is_last_sys else 2}"/>')

            step_x = (m_w - 24) / max(1, len(m.events))
            for ei, ev in enumerate(m.events):
                cx = x0 + 12 + ei * step_x + step_x * 0.45
                a = ev.analysis
                lf = ev.display.get("leftFinger") or str(a.get("leftFinger") or "")
                hui = ev.display.get("hui") or str(a.get("hui") or "")
                string_s = ev.display.get("string") or str(a.get("string") or "")
                tech_cn = ev.display.get("technique") or _display_technique_cn(ev.surface, a)
                top_glyph = f"{lf}{hui}".strip() or "·"
                bot_glyph = f"{tech_cn}{string_s}".strip() or ev.surface
                box_w = 46
                out.append(f'  <rect x="{cx - box_w / 2}" y="{top_y}" width="{box_w}" height="{card_h - 16}" rx="5" fill="#F9FAFB" stroke="{st.rule_divider_color}"/>')
                out.append(f'  <text x="{cx}" y="{top_y + 26}" text-anchor="middle" class="ann">{html_escape(top_glyph)}</text>')
                out.append(f'  <text x="{cx}" y="{top_y + 58}" text-anchor="middle" class="sym">{html_escape(bot_glyph)}</text>')
                if string_s:
                    out.append(f'  <text x="{cx}" y="{top_y + card_h - 8}" text-anchor="middle" class="ann">{html_escape(string_s)}弦</text>')
        return out

    def _svg_jianpu_grid(self, mx, sy, sys_w, measures, st, m_w, is_last_sys, kind) -> List[str]:
        out: List[str] = []
        top_y = sy + 28
        bot_y = top_y + 62
        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            x1 = x0 + m_w
            out.append(f'  <text x="{x0 + 4}" y="{sy + 14}" class="mnum">{m.number}</text>')
            out.append(f'  <line x1="{x0}" y1="{top_y}" x2="{x0}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="2"/>')
            if idx == len(measures) - 1:
                if is_last_sys:
                    out.append(f'  <line x1="{x1 - 6}" y1="{top_y}" x2="{x1 - 6}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="1"/>')
                    out.append(f'  <line x1="{x1}" y1="{top_y}" x2="{x1}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="4"/>')
                else:
                    out.append(f'  <line x1="{x1}" y1="{top_y}" x2="{x1}" y2="{bot_y}" stroke="{st.barline_color}" stroke-width="2"/>')

            step_x = (m_w - 24) / max(1, len(m.events))
            for ei, ev in enumerate(m.events):
                cx = x0 + 14 + ei * step_x + step_x * 0.4
                a = ev.analysis
                main = str(a.get("degree") or a.get("swara") or a.get("syllable") or ev.surface or "0")
                out.append(f'  <text x="{cx}" y="{top_y + 34}" text-anchor="middle" class="sym2">{html_escape(main)}</text>')

                try:
                    octave = int(a.get("octave") or 0)
                except (TypeError, ValueError):
                    octave = 0
                if octave > 0:
                    for oi in range(min(2, octave)):
                        out.append(f'  <circle cx="{cx}" cy="{top_y + 10 - oi * 6}" r="2.5" fill="{st.ink_primary}"/>')
                elif octave < 0:
                    for oi in range(min(2, abs(octave))):
                        out.append(f'  <circle cx="{cx}" cy="{top_y + 46 + oi * 6}" r="2.5" fill="{st.ink_primary}"/>')

                beats = _duration_beats(a.get("duration"))
                if beats <= 0.5:
                    out.append(f'  <line x1="{cx - 10}" y1="{top_y + 44}" x2="{cx + 10}" y2="{top_y + 44}" stroke="{st.ink_primary}" stroke-width="2"/>')
                if beats <= 0.25:
                    out.append(f'  <line x1="{cx - 10}" y1="{top_y + 49}" x2="{cx + 10}" y2="{top_y + 49}" stroke="{st.ink_primary}" stroke-width="2"/>')
                if beats >= 2.0 and not ev.is_rest:
                    out.append(f'  <text x="{cx + 24}" y="{top_y + 34}" class="sym">—</text>')

                sub = str(
                    a.get("lyric") or a.get("banyan")
                    or ev.display.get("instrument") or a.get("instrument")
                    or a.get("ornament") or ""
                )
                if sub:
                    out.append(f'  <text x="{cx}" y="{bot_y + 18}" text-anchor="middle" class="ann">{html_escape(sub)}</text>')
        return out

    def _svg_graphic(self, mx, sy, sys_w, measures, st, m_w, is_last_sys) -> List[str]:
        out: List[str] = []
        top_y = sy + 28
        lane_h = 84
        out.append(f'  <rect x="{mx}" y="{top_y}" width="{sys_w}" height="{lane_h}" fill="none" stroke="{st.rule_divider_color}"/>')
        for idx, m in enumerate(measures):
            x0 = mx + idx * m_w
            out.append(f'  <text x="{x0 + 4}" y="{sy + 14}" class="mnum">{m.number}</text>')
            out.append(f'  <line x1="{x0}" y1="{top_y}" x2="{x0}" y2="{top_y + lane_h}" stroke="{st.rule_divider_color}"/>')
            step_x = (m_w - 20) / max(1, len(m.events))
            for ei, ev in enumerate(m.events):
                cx = x0 + 10 + ei * step_x + step_x * 0.45
                a = ev.analysis
                shape = str(a.get("shape") or "dot").lower()
                reg = str(a.get("register") or "mid").lower()
                cy = top_y + (22 if reg == "high" else (62 if reg == "low" else 42))
                if shape in ("line", "linear", "gliss", "bar", "curve"):
                    out.append(f'  <line x1="{cx - 16}" y1="{cy + 8}" x2="{cx + 16}" y2="{cy - 8}" stroke="{st.ink_primary}" stroke-width="4"/>')
                elif shape in ("cluster", "block", "rect", "box", "square"):
                    out.append(f'  <rect x="{cx - 12}" y="{cy - 10}" width="24" height="20" fill="{st.ink_primary}"/>')
                else:
                    out.append(f'  <circle cx="{cx}" cy="{cy}" r="9" fill="{st.accent_fg}"/>')
                dyn = a.get("dynamic")
                lbl = str(dyn or ev.surface or "")
                if not dyn:
                    lbl = _SHAPE_CN.get(lbl.lower(), lbl)
                if lbl:
                    out.append(f'  <text x="{cx}" y="{top_y + lane_h + 18}" text-anchor="middle" class="ann">{html_escape(lbl)}</text>')
        return out
