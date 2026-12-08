"""Unified visual specification for Score Universal IR image output.

Defines the single, consistent visual layout, typography, spacing, and
per-notation completeness contract so that AI models always output clean,
uniform, publication-grade sheet music images across all 10+ notation systems.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Dict, List, Tuple


@dataclass(frozen=True)
class UnifiedScoreStyle:
    """Unified page, typography, and color specification (300-DPI-ready)."""

    # Canvas & Grid (16:10 / A4-like landscape or clean 1200px width)
    canvas_width: int = 1400
    margin_x: int = 72
    margin_top: int = 64
    margin_bottom: int = 56
    header_height: int = 112
    footer_height: int = 44
    system_gap: int = 44
    measures_per_system: int = 4

    # Typography (pt-equivalent in px at 2x scale)
    title_size: int = 34
    subtitle_size: int = 18
    badge_size: int = 15
    meta_size: int = 16
    measure_num_size: int = 14
    symbol_size: int = 24
    annotation_size: int = 14
    footer_size: int = 13

    # High-contrast print-grade palette (minimalist, single accent hue)
    bg_color: str = "#FFFFFF"
    ink_primary: str = "#111827"      # Deep charcoal-black for notes & text
    ink_secondary: str = "#4B5563"    # Muted slate for measure numbers & meta
    staff_line_color: str = "#374151"
    barline_color: str = "#1F2937"
    rule_divider_color: str = "#E5E7EB"
    accent_bg: str = "#EFF6FF"        # Subtle badge fill
    accent_fg: str = "#1D4ED8"        # Single accent blue for system badge
    accent_border: str = "#BFDBFE"


@dataclass(frozen=True)
class NotationVisualProfile:
    """Completeness & conciseness contract for each notation family."""

    rule_id: str
    display_name: str
    badge_label: str
    renderer_kind: str  # staff | jianpu | tab | jianzipu | grid_symbol | graphic
    required_header_fields: Tuple[str, ...]
    required_event_fields: Tuple[str, ...]
    omitted_debug_fields: Tuple[str, ...] = ("_line", "_fallback", "sha256", "sourceRefs", "provenance")


NOTATION_PROFILES: Dict[str, NotationVisualProfile] = {
    "cmn": NotationVisualProfile(
        rule_id="cmn",
        display_name="西方五线谱 (CMN)",
        badge_label="CMN · 五线谱",
        renderer_kind="staff",
        required_header_fields=("title", "key", "time", "tempo", "clef"),
        required_event_fields=("pitch", "duration", "accidental", "dynamic"),
    ),
    "jianpu": NotationVisualProfile(
        rule_id="jianpu",
        display_name="简谱 (Jianpu)",
        badge_label="JIANPU · 简谱",
        renderer_kind="jianpu",
        required_header_fields=("title", "key", "time", "tempo"),
        required_event_fields=("degree", "octave", "duration", "dots", "lyric"),
    ),
    "tab": NotationVisualProfile(
        rule_id="tab",
        display_name="吉他/弹拨指法谱 (Tab)",
        badge_label="TAB · 六线谱",
        renderer_kind="tab",
        required_header_fields=("title", "tuning", "time", "tempo"),
        required_event_fields=("string", "fret", "duration", "technique"),
    ),
    "jianzipu": NotationVisualProfile(
        rule_id="jianzipu",
        display_name="古琴减字谱 (Jianzipu)",
        badge_label="JIANZIPU · 减字谱",
        renderer_kind="jianzipu",
        required_header_fields=("title", "tuning", "mode"),
        required_event_fields=("leftFinger", "hui", "technique", "string"),
    ),
    "gongche": NotationVisualProfile(
        rule_id="gongche",
        display_name="工尺谱 (Gongche)",
        badge_label="GONGCHE · 工尺谱",
        renderer_kind="grid_symbol",
        required_header_fields=("title", "diao", "ban"),
        required_event_fields=("syllable", "banyan", "octave"),
    ),
    "gonggu": NotationVisualProfile(
        rule_id="gonggu",
        display_name="锣鼓经 (Gonggu)",
        badge_label="GONGGU · 锣鼓经",
        renderer_kind="grid_symbol",
        required_header_fields=("title", "pattern", "tempo"),
        required_event_fields=("syllable", "instrument", "duration"),
    ),
    "figuredbass": NotationVisualProfile(
        rule_id="figuredbass",
        display_name="数字低音 (Figured Bass)",
        badge_label="FIGURED BASS · 数字低音",
        renderer_kind="staff",
        required_header_fields=("title", "key", "time"),
        required_event_fields=("bass", "figures", "duration"),
    ),
    "neume": NotationVisualProfile(
        rule_id="neume",
        display_name="纽姆谱 (Neume)",
        badge_label="NEUME · 纽姆谱",
        renderer_kind="staff",
        required_header_fields=("title", "mode", "clef"),
        required_event_fields=("neumeType", "pitches", "syllable"),
    ),
    "sargam": NotationVisualProfile(
        rule_id="sargam",
        display_name="印度 Sargam 记谱",
        badge_label="SARGAM · 萨尔甘",
        renderer_kind="jianpu",
        required_header_fields=("title", "raga", "tala", "tempo"),
        required_event_fields=("swara", "octave", "ornament", "matra"),
    ),
    "graphic": NotationVisualProfile(
        rule_id="graphic",
        display_name="现代图形谱 (Graphic)",
        badge_label="GRAPHIC · 图形谱",
        renderer_kind="graphic",
        required_header_fields=("title", "duration", "ensemble"),
        required_event_fields=("shape", "register", "timeSpan", "dynamic"),
    ),
    "piano": NotationVisualProfile(
        rule_id="piano",
        display_name="钢琴大谱表 (Grand Staff)",
        badge_label="PIANO · 大谱表",
        renderer_kind="grand",
        required_header_fields=("title", "key", "time", "tempo", "composer"),
        required_event_fields=("noteName", "octave", "duration", "voice", "dynamic"),
    ),
}


_OVERRIDE_FIELDS = {
    "displayName": "display_name",
    "badgeLabel": "badge_label",
    "rendererKind": "renderer_kind",
    "requiredHeaderFields": "required_header_fields",
    "requiredEventFields": "required_event_fields",
    "omittedDebugFields": "omitted_debug_fields",
}

_RENDERER_KINDS = {"staff", "jianpu", "tab", "jianzipu", "grid_symbol", "graphic", "grand"}


def profile_from_rule(rule_id: str, render: Dict[str, Any] | None) -> NotationVisualProfile:
    """Build a visual profile from a rule's optional `render` block.

    This is what makes "第 11 种记谱法零代码渲染" true: a new rule JSON can
    declare its own rendererKind / badgeLabel / required fields, and the
    renderer picks it up without touching engine code.
    """
    base = get_profile(rule_id)
    if not render:
        return base

    patch: Dict[str, Any] = {}
    for camel, snake in _OVERRIDE_FIELDS.items():
        if camel not in render:
            continue
        value = render[camel]
        if snake == "renderer_kind":
            if str(value) not in _RENDERER_KINDS:
                continue
            value = str(value)
        elif snake in ("required_header_fields", "required_event_fields", "omitted_debug_fields"):
            value = tuple(str(x) for x in value)
        else:
            value = str(value)
        patch[snake] = value

    return replace(base, **patch) if patch else base


def get_profile(rule_id: str) -> NotationVisualProfile:
    """Return the visual profile for a rule_id, falling back to a clean grid profile."""
    key = (rule_id or "cmn").lower().strip()
    if key in NOTATION_PROFILES:
        return NOTATION_PROFILES[key]
    return NotationVisualProfile(
        rule_id=key,
        display_name=key.upper(),
        badge_label=f"{key.upper()} · 通用谱",
        renderer_kind="grid_symbol",
        required_header_fields=("title",),
        required_event_fields=("surface",),
    )
