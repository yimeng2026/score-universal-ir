"""score-universal-ir：通用乐谱 IR（零依赖）。

两件事：
  A 子系统 engine —— 规则即数据的无损双向编解码（任意乐谱 ⇄ 通用格式）
  B 子系统 bridge —— 连接通用语料库与大模型（听懂 / 训练 / 创作）
"""

from .engine import (RuleRegistry, compile_score, decompile, roundtrip,
                     validate)
from .bridge import (SYSTEM_PROMPT, ai_tools, anchor_index, build_corpus,
                     create, export_jsonl, mutate_bundle, tokenize)
from .model import IR_VERSION, IRBundle, IRNode

__all__ = [
    "IR_VERSION", "IRBundle", "IRNode", "RuleRegistry", "compile_score",
    "decompile", "roundtrip", "validate", "tokenize", "anchor_index",
    "export_jsonl", "build_corpus", "create", "mutate_bundle", "ai_tools",
    "SYSTEM_PROMPT",
]
