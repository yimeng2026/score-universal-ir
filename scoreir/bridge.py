"""子系统 B：AI 桥接层。

把通用 IR + 规则库 + 语料库接到任意大模型：
  * 统一 token 化：所有谱式共享同一套词表，模型能"听懂"乐谱。
  * 跨谱式语义锚点：不同谱式的同一音乐对象共享 <A:...> token。
  * JSONL 训练语料：compile / decompile / translate / continue / rule_induction / anchor_match。
  * 创作接口：在 IR 层生成，再反编译成任意目标谱式。
"""

from __future__ import annotations

import copy
import json
import random
from pathlib import Path

from .engine import RuleRegistry, compile_score, decompile
from .model import IRBundle, IRNode, public_analysis, utcnow

SYSTEM_PROMPT = """你是通用乐谱 IR 助手。乐谱以统一 IR 表示：
- <SYS:xxx> 记谱系统；<RULE:x> 规则版本；<EV:type> 事件开始；</EV> 事件结束。
- <F:k=v> 是结构化字段；<A:k=v> 是跨谱式语义锚点，不同谱式的 <A:...> 相同即表示同一音乐对象。
- surface 是原始字面，永远不得丢弃；analysis 是可加工语义。
你必须：1) 保留 surface 以保证无损；2) 只在 IR 层创作，再反编译回目标谱式；3) 不臆造规则里不存在的字段。"""


def tokenize(bundle: IRBundle) -> list[str]:
    """把任意谱式的 IR 编成统一 token 流（跨谱式同一词表）。

    和弦不展开成 JSON，而是压成 `<A:chord=c.60-64-67>` 这样的锚点；
    声部只在切换时发一个 `<V:rh>`，避免每行重复占 token。
    """
    tokens: list[str] = [f"<SYS:{bundle.profile}>"]
    rule = bundle.rule or {}
    tokens.append(f"<RULE:{rule.get('version', '0')}>")
    current_voice = None
    for node in bundle.nodes:
        if node.type == "header":
            tokens.append(f"<HEADER:{node.analysis.get('key', '')}={node.analysis.get('value', '')}>")
            continue
        if node.type == "barline":
            tokens.append("<BAR>")
            continue
        voice = node.analysis.get("voice")
        if voice and voice != current_voice:
            tokens.append(f"<V:{voice}>")
            current_voice = voice
        stacked = bool(node.analysis.get("_stack"))
        tokens.append("<EV:chord>" if stacked else f"<EV:{node.type}>")
        analysis = public_analysis(node.analysis)
        skip = {"voice"}
        if stacked:
            skip |= {"stack", "midiList", "noteCount"}
        for key in sorted(analysis):
            if key in skip:
                continue
            value = analysis[key]
            if value in ("", None):
                continue
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False, sort_keys=True)
            tokens.append(f"<F:{key}={value}>")
        for key in sorted(node.anchor):
            tokens.append(f"<A:{key}={node.anchor[key]}>")
        tokens.append("</EV>")
    return tokens


def anchor_index(bundles: list[IRBundle]) -> dict:
    """跨谱式语义锚点索引：anchor -> 出现它的 (system, node_id)。"""
    index: dict = {}
    for bundle in bundles:
        for node in bundle.nodes:
            for key, value in node.anchor.items():
                slot = f"{key}={value}"
                index.setdefault(slot, []).append({"system": bundle.profile, "nodeId": node.id,
                                                   "surface": node.surface})
    return index


def export_jsonl(bundles: list[IRBundle], alignments: list[dict]) -> dict[str, list[dict]]:
    """生成 6 类训练任务；返回 task -> 样本列表。"""
    samples: dict[str, list[dict]] = {k: [] for k in
                                     ("compile", "decompile", "continue", "translate",
                                      "rule_induction", "anchor_match")}
    by_system: dict[str, list[IRBundle]] = {}
    for b in bundles:
        by_system.setdefault(b.profile, []).append(b)

    for b in bundles:
        src = b.sources[0].get("inlineText", "") if b.sources else ""
        toks = tokenize(b)
        ir_text = " ".join(toks)
        meta = {"system": b.profile, "ruleVersion": b.rule.get("version"), "nodeCount": len(b.nodes)}
        samples["compile"].append({"task": "compile", "input": src.strip(), "output": ir_text, "meta": meta})
        samples["decompile"].append({"task": "decompile", "input": ir_text, "output": src.strip(), "meta": meta})
        ev_toks = [i for i, t in enumerate(toks) if t.startswith("<EV:")]
        if len(ev_toks) >= 2:
            cut = ev_toks[len(ev_toks) // 2]
            samples["continue"].append({
                "task": "continue", "input": " ".join(toks[:cut]) + " <CONTINUE>",
                "output": " ".join(toks[cut:]), "meta": meta,
            })
        rule_meta = {"id": b.profile, "version": b.rule.get("version"),
                     "nodeType": b.rule.get("nodeType"), "strategy": b.rule.get("strategy")}
        samples["rule_induction"].append({
            "task": "rule_induction",
            "input": json.dumps({"rule": rule_meta, "score": src.strip()}, ensure_ascii=False),
            "output": ir_text, "meta": meta,
        })

    for align in alignments:
        members = align.get("members", [])
        for src_m in members:
            for dst_m in members:
                if src_m["system"] == dst_m["system"]:
                    continue
                src_b = next((b for b in bundles if b.profile == src_m["system"] and
                              b.metadata.get("title") == align.get("id")), None)
                dst_b = next((b for b in bundles if b.profile == dst_m["system"] and
                              b.metadata.get("title") == align.get("id")), None)
                if not src_b or not dst_b:
                    continue
                samples["translate"].append({
                    "task": "translate",
                    "input": f"<FROM:{src_b.profile}>\n{src_b.sources[0]['inlineText'].strip()}\n<TO:{dst_b.profile}>",
                    "output": dst_b.sources[0]["inlineText"].strip(),
                    "meta": {"anchor": align.get("anchor"), "from": src_b.profile, "to": dst_b.profile},
                })

    idx = anchor_index(bundles)
    for slot, occurrences in idx.items():
        systems = {o["system"] for o in occurrences}
        if len(systems) >= 2:
            samples["anchor_match"].append({
                "task": "anchor_match", "input": json.dumps(occurrences[:4], ensure_ascii=False),
                "output": slot, "meta": {"systems": sorted(systems)},
            })
    return samples


def mutate_bundle(bundle: IRBundle, registry: "RuleRegistry", node_id: str,
                  patch: dict, by: str = "ai") -> IRBundle:
    """AI 在 IR 层修改单个节点，重新编码 surface，并留下可追溯 realization。"""
    work = copy.deepcopy(bundle)
    node = work.node_by_id(node_id)
    if node is None:
        raise ValueError(f"节点不存在: {node_id}")
    node.analysis.update(patch)
    node.analysis["_mutated"] = True
    for pair in node.analysis.get("_kv", []):
        if pair[0] in patch:
            pair[1] = str(patch[pair[0]])
    rule = registry.get(node.system)
    node.surface = rule.encode(node)
    node.anchor = dict(rule.anchors_for(node.analysis))
    node.provenance["modifiedBy"] = by
    node.provenance["modifiedAt"] = utcnow()
    work.realizations.append({"op": "mutate", "nodeId": node_id,
                              "patch": patch, "by": by, "at": utcnow()})
    return work


def create(bundle: IRBundle, registry: "RuleRegistry", steps: int = 4,
           seed: int = 7, target_system: str | None = None) -> dict:
    """创作：在 IR 层按规则的词表采样生成新事件，再反编译成目标谱式。"""
    rng = random.Random(seed)
    system = target_system or bundle.profile
    rule = registry.get(system)
    work = copy.deepcopy(bundle)
    if work.profile != system:
        work.profile = system
    base_nodes = [n for n in work.nodes if n.type not in ("header", "barline")]
    pool = base_nodes or []
    seed_surface = base_nodes[0].surface if base_nodes else ""
    generated: list[IRNode] = []
    for i in range(steps):
        if pool and rng.random() < 0.5:
            src = copy.deepcopy(rng.choice(pool))
        else:
            src = None
        if src is None:
            typ, analysis = rule.decode(seed_surface)
        else:
            typ = src.type
            analysis = copy.deepcopy(src.analysis)
            analysis["_surface"] = src.surface
        analysis["_mutated"] = True
        analysis["_kv"] = analysis.get("_kv", [])
        node = IRNode(
            id=f"{system}.gen.{i:04d}", type=typ, system=system,
            analysis=analysis, surface="",
            anchor=dict(rule.anchors_for(analysis)),
            provenance={"createdBy": "bridge.create", "seed": seed, "createdAt": utcnow()},
        )
        node.surface = rule.encode(node)
        generated.append(node)
    score = IRBundle(
        irVersion=work.irVersion, profile=system, createdAt=utcnow(),
        rule=rule.summary(), sources=[{"uri": "ai://create", "mediaType": "text/plain"}],
        nodes=generated, metadata={"generatedBy": "bridge.create", "seed": seed},
    )
    return {"text": decompile(score, registry), "tokens": tokenize(score), "bundle": score.to_dict()}


def ai_tools() -> list[dict]:
    return [
        {"name": "scoreir_list_rules", "description": "列出所有已注册记谱法及其规则摘要。",
         "parameters": {"type": "object", "properties": {}}},
        {"name": "scoreir_compile", "description": "把任意已注册谱式的字面文本编译为通用 IR。",
         "parameters": {"type": "object", "properties": {
             "system": {"type": "string"}, "text": {"type": "string"}}, "required": ["system", "text"]}},
        {"name": "scoreir_decompile", "description": "把通用 IR 无损反编译回原谱式。",
         "parameters": {"type": "object", "properties": {"bundle": {"type": "object"}}, "required": ["bundle"]}},
        {"name": "scoreir_add_rule", "description": "零代码接入一种全新乐谱：提交规则 JSON，立即生效。",
         "parameters": {"type": "object", "properties": {"rule": {"type": "object"}}, "required": ["rule"]}},
        {"name": "scoreir_mutate", "description": "修改 IR 中某个节点并自动还原为对应乐谱；原谱不被覆盖。",
         "parameters": {"type": "object", "properties": {
             "bundle": {"type": "object"}, "nodeId": {"type": "string"},
             "patch": {"type": "object"}}, "required": ["bundle", "nodeId", "patch"]}},
        {"name": "scoreir_create", "description": "在 IR 层创作，并反编译为指定乐谱。",
         "parameters": {"type": "object", "properties": {
             "system": {"type": "string"}, "steps": {"type": "integer"},
             "seed": {"type": "integer"}}, "required": ["system"]}},
        {"name": "scoreir_train_batch", "description": "从语料库取一批训练样本投喂模型。",
         "parameters": {"type": "object", "properties": {
             "task": {"type": "string", "enum": ["compile", "decompile", "continue", "translate", "rule_induction", "anchor_match"]},
             "limit": {"type": "integer"}}, "required": ["task"]}},
    ]


def build_corpus(root: str | Path, registry: RuleRegistry) -> dict:
    """构建通用语料库：编译所有谱料，导出 IR、对齐、JSONL 与词表。"""
    root = Path(root)
    scores_dir = root / "corpus" / "scores"
    ir_dir = root / "corpus" / "ir"
    train_dir = root / "corpus" / "train"
    align_dir = root / "corpus" / "alignments"
    for d in (ir_dir, train_dir, align_dir):
        d.mkdir(parents=True, exist_ok=True)

    bundles: list[IRBundle] = []
    for path in sorted(scores_dir.glob("*/*.txt")):
        system = path.parent.name
        if system not in registry.rules:
            continue
        text = path.read_text(encoding="utf-8")
        title = path.stem
        bundle = compile_score(text, system, registry,
                               source_uri=f"corpus/scores/{system}/{path.name}", title=title)
        (ir_dir / f"{system}__{title}.json").write_text(
            json.dumps(bundle.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        bundles.append(bundle)

    alignments = []
    for path in sorted(align_dir.glob("*.json")):
        alignments.append(json.loads(path.read_text(encoding="utf-8")))

    samples = export_jsonl(bundles, alignments)
    vocab: dict[str, int] = {}
    for task, rows in samples.items():
        out = train_dir / f"{task}.jsonl"
        with out.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        for row in rows:
            for tok in row["output"].split():
                if tok.startswith("<") and tok.endswith(">"):
                    vocab[tok] = vocab.get(tok, 0) + 1
    (train_dir / "vocab.json").write_text(
        json.dumps({"size": len(vocab), "tokens": vocab, "systemPrompt": SYSTEM_PROMPT,
                    "tools": ai_tools()}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "scores": len(bundles),
        "systems": sorted({b.profile for b in bundles}),
        "tasks": {k: len(v) for k, v in samples.items()},
        "vocabSize": len(vocab),
        "irFiles": len(list(ir_dir.glob("*.json"))),
    }
