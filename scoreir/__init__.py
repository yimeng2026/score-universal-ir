"""score-universal-ir：通用乐谱 IR（零依赖）。

三件事：
  A 子系统 engine     —— 规则即数据的无损双向编解码（任意乐谱 ⇄ 通用格式）
  B 子系统 bridge     —— 连接通用语料库与大模型（听懂 / 训练 / 创作）
  C 子系统 renderer   —— 把 IR 统一渲染为简洁完整的乐谱图片（PNG/SVG），
                        并以 IMAGE_ONLY 契约约束大模型只输出图片
"""

from .engine import (RuleRegistry, compile_score, decompile, roundtrip,
                     validate)
from .bridge import (SYSTEM_PROMPT, ai_tools, anchor_index, build_corpus,
                     create, export_jsonl, mutate_bundle, tokenize)
from .model import IR_VERSION, IRBundle, IRNode
from .ai_output_guard import (IMAGE_ONLY_SYSTEM_PROMPT, AIResponseGuard,
                              OutputContractResult, ai_image_tools)
from .renderer import (RenderEvent, RenderMeasure, RenderScoreModel,
                       UnifiedScoreRenderer, build_render_model)
from .visual_spec import (NOTATION_PROFILES, NotationVisualProfile,
                          UnifiedScoreStyle, get_profile, profile_from_rule)

__all__ = [
    # A — lossless codec
    "IR_VERSION", "IRBundle", "IRNode", "RuleRegistry", "compile_score",
    "decompile", "roundtrip", "validate",
    # B — AI bridge
    "tokenize", "anchor_index", "export_jsonl", "build_corpus", "create",
    "mutate_bundle", "ai_tools", "SYSTEM_PROMPT",
    # C — unified image output
    "IMAGE_ONLY_SYSTEM_PROMPT", "AIResponseGuard", "OutputContractResult",
    "ai_image_tools", "RenderEvent", "RenderMeasure", "RenderScoreModel",
    "UnifiedScoreRenderer", "build_render_model", "NOTATION_PROFILES",
    "NotationVisualProfile", "UnifiedScoreStyle", "get_profile",
    "profile_from_rule",
]
