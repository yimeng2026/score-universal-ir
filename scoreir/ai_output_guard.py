"""AI Image-Only Output Contract & Guardrails for Score Universal IR.

Enforces the user requirement:
  - AI models must ALWAYS output sheet music images (PNG/SVG), never raw IR
    JSON, <EV:...> tokens, or unstructured ASCII text notation.
  - Output format is strictly unified via UnifiedScoreRenderer.
  - Visual presentation is concise and uncluttered while preserving full
    musical completeness.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from .renderer import HAS_PIL, UnifiedScoreRenderer, build_render_model

IMAGE_ONLY_SYSTEM_PROMPT = """你是 Score Universal IR 乐谱生成助手。你必须严格遵守以下输出契约：
1. **仅输出乐谱图片**：严禁向用户直接输出原始 IR JSON、`<SYS:...>` / `<EV:...>` Token 流或纯文本 ASCII 乐谱。所有创作、转译、编译后的乐谱结果，必须调用 `scoreir_render_score_image`（或 `scoreir_create_and_render`）生成统一格式的乐谱图片（PNG/SVG）并仅返回图片。
2. **格式高度统一**：所有记谱法（五线谱、简谱、吉他 Tab、古琴减字谱、工尺谱、锣鼓经、数字低音、纽姆谱、Sargam、图形谱）必须使用统一画布、标题区、调拍/定弦徽章与小节网格渲染。
3. **简洁明了且表示完整**：画面不出现 `_line`、`sha256`、`provenance` 等调试字段；但必须完整包含曲名、调号/拍号/速度/定弦、小节号、音高/指法/时值/力度/歌词等演奏所需全部信息。
"""


@dataclass
class OutputContractResult:
    valid: bool
    violations: List[str]
    mime_type: Optional[str] = None
    file_path: Optional[str] = None
    ir_sha256: Optional[str] = None


def _measure_count(bundle: Any, model: Any) -> int:
    """大谱表按声部分段书写，通用小节模型会把两手各算一遍，这里按真实小节数返回。"""
    if getattr(model.profile, "renderer_kind", "") == "grand":
        try:
            from .render_piano import build_pscore
            return len(build_pscore(bundle).measures)
        except Exception:
            pass
    return len(model.measures)


class AIResponseGuard:
    """Validates and enforces that AI outputs are unified sheet music images."""

    _FORBIDDEN_PATTERNS = (
        re.compile(r'"irVersion"\s*:'),
        re.compile(r"<SYS:[^>]+>"),
        re.compile(r"<EV:[^>]+>"),
        re.compile(r"<RULE:[^>]+>"),
        re.compile(r'"sourceRefs"\s*:'),
    )

    def __init__(self, output_dir: str | Path = "artifacts/rendered_scores"):
        self.output_dir = Path(output_dir)
        self.renderer = UnifiedScoreRenderer()

    def validate_text_response(self, text: str) -> OutputContractResult:
        """Check whether an LLM text response accidentally leaked raw IR/tokens."""
        violations: List[str] = []
        for pat in self._FORBIDDEN_PATTERNS:
            if pat.search(text or ""):
                violations.append(f"Detected forbidden raw IR/token leak matching: {pat.pattern}")
        return OutputContractResult(valid=len(violations) == 0, violations=violations)

    def render_image_payload(
        self,
        bundle: Any,
        fmt: str = "png",
        filename_stem: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Render an IR bundle to a unified PNG or SVG image and return a strict image payload."""
        model = build_render_model(bundle)
        stem = filename_stem or f"{model.rule_id}_{model.ir_sha256[:10]}"
        self.output_dir.mkdir(parents=True, exist_ok=True)

        fmt_norm = fmt.lower().strip()
        requested = fmt_norm
        fallback = False
        if fmt_norm == "png":
            out_path = self.output_dir / f"{stem}.png"
            try:
                self.renderer.render_png(bundle, out_path)
                mime = "image/png"
            except Exception:
                # Last resort: still deliver an image, as vector.
                fallback = True
                out_path = self.output_dir / f"{stem}.svg"
                self.renderer.render_svg(bundle, out_path)
                mime = "image/svg+xml"
                fmt_norm = "svg"
        else:
            out_path = self.output_dir / f"{stem}.svg"
            self.renderer.render_svg(bundle, out_path)
            mime = "image/svg+xml"

        return {
            "type": "image",
            "format": fmt_norm,
            "requested_format": requested,
            "degraded": fallback,
            "mime_type": mime,
            "file_path": str(out_path),
            "rule_id": model.rule_id,
            "title": model.title,
            "measures": _measure_count(bundle, model),
            "ir_sha256": model.ir_sha256,
            "completeness": {
                "required_header_fields": list(model.profile.required_header_fields),
                "required_event_fields": list(model.profile.required_event_fields),
                "header_chips_rendered": model.metadata_chips,
            },
        }

    def enforce_or_recover(self, raw_output: str | Dict[str, Any], fmt: str = "png") -> Dict[str, Any]:
        """If an LLM returned raw IR JSON instead of calling the image tool, auto-render it."""
        if isinstance(raw_output, dict):
            return self.render_image_payload(raw_output, fmt=fmt)

        stripped = (raw_output or "").strip()
        if stripped.startswith("{") and '"nodes"' in stripped:
            bundle = json.loads(stripped)
            return self.render_image_payload(bundle, fmt=fmt)

        check = self.validate_text_response(stripped)
        if not check.valid:
            raise ValueError(
                "AI output violated Image-Only Contract: " + "; ".join(check.violations)
            )
        return {"type": "text_only_no_score", "valid": True}


def ai_image_tools() -> List[Dict[str, Any]]:
    """Function-calling tool schemas that force AI models to output sheet music images."""
    return [
        {
            "type": "function",
            "function": {
                "name": "scoreir_render_score_image",
                "description": (
                    "Render a ScoreIR v2 bundle into a unified, concise-yet-complete "
                    "sheet music image (PNG or SVG). Always call this instead of "
                    "outputting raw JSON, IR tokens, or ASCII text notation."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "bundle": {
                            "type": "object",
                            "description": "Valid ScoreIR v2 bundle JSON object.",
                        },
                        "format": {
                            "type": "string",
                            "enum": ["png", "svg"],
                            "default": "png",
                            "description": "Target image format.",
                        },
                    },
                    "required": ["bundle"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "scoreir_translate_and_render",
                "description": (
                    "Translate a score from one notation system to another via IR "
                    "and immediately return the rendered unified sheet music image."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "source_bundle": {"type": "object"},
                        "target_rule_id": {
                            "type": "string",
                            "enum": [
                                "cmn", "jianpu", "tab", "jianzipu", "gongche",
                                "gonggu", "figuredbass", "neume", "sargam", "graphic",
                            ],
                        },
                        "format": {"type": "string", "enum": ["png", "svg"], "default": "png"},
                    },
                    "required": ["source_bundle", "target_rule_id"],
                },
            },
        },
    ]
