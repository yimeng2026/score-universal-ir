"""通用乐谱 IR 数据模型（v2）。

设计要点：通用格式不是新乐谱，而是"转换 / 保存 / 加工"的规则产物。
每个节点同时保存 surface（原字面，无损锚）与 analysis（结构化语义），
并带跨谱式语义锚点 anchor，供 AI 桥接层使用。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

IR_VERSION = "2.0.0"


def utcnow() -> str:
    """当前 UTC 时间；设了 SOURCE_DATE_EPOCH 就固定在那一刻。

    语料库里的 IR 是**产物**，不该每跑一次 `corpus-build` 就整批变一次——
    否则 diff 里全是时间戳，评审时看不出真正的改动。想要可复现的构建，
    设 `SOURCE_DATE_EPOCH=<unix 秒>` 即可（与 Debian 可复现构建同一约定）。
    """
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        try:
            return datetime.fromtimestamp(int(epoch), timezone.utc).isoformat(
                timespec="seconds")
        except (ValueError, OSError, OverflowError):
            pass
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class IRNode:
    id: str
    type: str
    system: str
    analysis: dict
    surface: str = ""
    anchor: dict = field(default_factory=dict)
    sourceRefs: list = field(default_factory=list)
    provenance: dict = field(default_factory=dict)
    confidence: float = 1.0
    tags: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "type": self.type, "system": self.system,
            "analysis": self.analysis, "surface": self.surface,
            "anchor": self.anchor, "sourceRefs": self.sourceRefs,
            "provenance": self.provenance, "confidence": self.confidence,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "IRNode":
        return cls(
            id=d["id"], type=d["type"], system=d.get("system", ""),
            analysis=dict(d.get("analysis", {})), surface=d.get("surface", ""),
            anchor=dict(d.get("anchor", {})), sourceRefs=list(d.get("sourceRefs", [])),
            provenance=dict(d.get("provenance", {})),
            confidence=float(d.get("confidence", 1.0)), tags=list(d.get("tags", [])),
        )


@dataclass
class IRBundle:
    irVersion: str
    profile: str
    createdAt: str
    rule: dict
    sources: list
    nodes: list
    realizations: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def node_by_id(self, node_id: str) -> IRNode | None:
        for n in self.nodes:
            if n.id == node_id:
                return n
        return None

    def to_dict(self) -> dict:
        return {
            "irVersion": self.irVersion, "profile": self.profile,
            "createdAt": self.createdAt, "rule": self.rule,
            "sources": self.sources, "nodes": [n.to_dict() for n in self.nodes],
            "realizations": self.realizations, "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "IRBundle":
        return cls(
            irVersion=d.get("irVersion", IR_VERSION), profile=d.get("profile", ""),
            createdAt=d.get("createdAt", utcnow()), rule=dict(d.get("rule", {})),
            sources=list(d.get("sources", [])),
            nodes=[IRNode.from_dict(x) for x in d.get("nodes", [])],
            realizations=list(d.get("realizations", [])),
            metadata=dict(d.get("metadata", {})),
        )


def public_analysis(analysis: dict) -> dict:
    return {k: v for k, v in analysis.items() if not k.startswith("_")}
