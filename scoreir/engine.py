"""子系统 A：规则即数据的无损双向编解码引擎。

"绝对适配任意一种乐谱"的实现方式：
  * 通用引擎不认识任何具体谱式；所有谱式由 rules/*.json 声明。
  * 新增一种乐谱 = 新增一个规则 JSON，零代码改动（RuleRegistry.register）。
  * 字面层 100% 无损保底（passthrough / _surface 回退）；
    语义层按规则渐进增强（regex / vocab / composite 三种解码策略）。
  * 编译 compile 与反编译 decompile 均确定性，sha256 往返可校验。
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .model import IR_VERSION, IRBundle, IRNode, public_analysis, utcnow

SEMITONE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NOTE_ORDER = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def name_to_midi(text: str) -> int | None:
    m = re.match(r"^([A-G])([#b]?)(\d)$", text)
    if not m:
        return None
    letter, acc, octave = m.groups()
    delta = 1 if acc == "#" else (-1 if acc == "b" else 0)
    return (int(octave) + 1) * 12 + SEMITONE[letter] + delta


def midi_to_name(midi: int) -> str:
    return f"{NOTE_ORDER[midi % 12]}{midi // 12 - 1}"


class Rule:
    """一条记谱法规则：从 JSON 加载，提供 decode / encode / anchors。"""

    def __init__(self, data: dict, path: str | None = None):
        self.data = data
        self.path = path
        self.id = data["id"]
        self.version = data.get("version", "0.0.0")
        self.displayName = data.get("displayName", self.id)
        self.family = data.get("family", "other")
        self.nodeType = data.get("nodeType", "symbol")
        self.line = data.get("line", {})
        self.vocabs = data.get("vocabularies", {})
        self.decoder = data.get("decoder", {"strategy": "passthrough"})
        self.encoder = data.get("encoder", {})
        self.anchorTemplates = data.get("anchors", {})
        self.aiHints = data.get("aiHints", {})
        self.render = data.get("render", {})
        self._inverse_cache: dict[str, dict] = {}

    def summary(self) -> dict:
        out = {
            "id": self.id, "version": self.version, "displayName": self.displayName,
            "family": self.family, "nodeType": self.nodeType,
            "strategy": self.decoder.get("strategy"), "description": self.data.get("description", ""),
        }
        if self.render:
            out["render"] = self.render
        if self.vocabs:
            # Carry the symbol vocabulary so renderers and AI can map machine
            # ids (thumb/gou/9) back to printable glyphs (大/勾/九).
            out["vocabularies"] = self.vocabs
        return out

    # ---------- decode ----------

    def decode(self, surface: str) -> tuple[str, dict]:
        a: dict = {"_surface": surface, "_literals": {}}
        # 可选：和弦 / 叠置记号（规则里声明 stack.separator 即生效，未声明的规则完全不受影响）
        sep = (self.decoder.get("stack") or {}).get("separator")
        if sep and sep in surface:
            ok = self._decode_stack(surface, a, sep)
            if not ok:
                a = {"_surface": surface, "_literals": {}}
                ok = self._decode_single(surface, a)
        else:
            ok = self._decode_single(surface, a)
        if not ok:
            alt = self._decode_alternate(surface, a)
            if alt:
                return alt, a
            a["_fallback"] = True
        return self.nodeType, a

    def _decode_alternate(self, surface: str, a: dict) -> str | None:
        """同一记谱单元的第二形态（例如休止符 R）。

        规则里声明 `decoder.alternates` 即生效；引擎不认识"休止"这个概念，
        只知道"这个字面还有另一种解析方式，且产出另一类节点"。
        """
        for spec in self.decoder.get("alternates") or []:
            pattern = spec.get("pattern")
            if not pattern:
                continue
            m = re.match(pattern, surface)
            if not m:
                continue
            a.clear()
            a.update({"_surface": surface, "_literals": {}, "_alternate": True})
            for f in spec.get("fields") or []:
                value = m.group(f["group"])
                cast = f.get("cast")
                if cast == "int":
                    value = int(value)
                elif cast == "float":
                    value = float(value)
                a[f["field"]] = value
            if spec.get("derive"):
                self._apply_derives(surface, a, spec["derive"])
            return spec.get("nodeType", self.nodeType)
        return None

    def _decode_single(self, surface: str, a: dict) -> bool:
        strategy = self.decoder.get("strategy", "passthrough")
        if strategy == "regex":
            ok = self._decode_regex(surface, a)
        elif strategy == "vocab":
            ok = self._decode_vocab(surface, a)
        elif strategy == "composite":
            ok = self._decode_composite(surface, a)
        else:
            ok = False
            a["raw"] = surface
        self._apply_derives(surface, a)
        return ok

    def _decode_stack(self, surface: str, a: dict, sep: str) -> bool:
        """把一个纵向叠置记号（如 C4+E4+G4）拆成有序音符栈。

        只是"把同一个正则跑 N 次"，所以规则里除 separator 之外不需要任何
        和弦专用语法；编码端用同一 separator 拼回，往返仍然逐字相等。
        """
        notes: list[dict] = []
        for part in surface.split(sep):
            sub: dict = {"_surface": part, "_literals": {}}
            if not self._decode_single(part, sub):
                a["unparsed"] = part
                return False
            notes.append({k: v for k, v in sub.items() if not k.startswith("_")})
        if not notes:
            return False
        a["_stack"] = True
        a["stack"] = notes
        a["noteCount"] = len(notes)
        a["midiList"] = [n.get("midi") for n in notes]
        audible = [n for n in notes if n.get("midi") is not None]
        if audible:
            lowest = min(audible, key=lambda n: n["midi"])
            for k in ("noteName", "accidental", "octave", "midi"):
                if k in lowest:
                    a[k] = lowest[k]
        return True

    def _decode_regex(self, surface: str, a: dict) -> bool:
        pattern = self.decoder.get("pattern")
        if not pattern:
            return False
        m = re.match(pattern, surface)
        if not m:
            return False
        for spec in self.decoder.get("fields", []):
            value = m.group(spec["group"])
            cast = spec.get("cast")
            if cast == "int":
                value = int(value)
            elif cast == "float":
                value = float(value)
            a[spec["field"]] = value
        return True

    def _decode_vocab(self, surface: str, a: dict) -> bool:
        name = self.decoder.get("vocab")
        vocab = self.vocabs.get(name, {})
        if surface not in vocab:
            a["raw"] = surface
            return False
        self._assign(a, self.decoder.get("field", "value"), surface, vocab[surface])
        return True

    def _longest_prefix(self, vocab: dict, text: str, pos: int) -> str | None:
        best = None
        for key in vocab:
            if text.startswith(key, pos) and (best is None or len(key) > len(best)):
                best = key
        return best

    def _decode_composite(self, surface: str, a: dict) -> bool:
        pos = 0
        parts = self.decoder.get("parts", [])
        for part in parts:
            vocab = self.vocabs.get(part.get("vocab", ""), {})
            key = self._longest_prefix(vocab, surface, pos)
            if key is None:
                if not part.get("optional", False):
                    a["unparsed"] = surface[pos:]
                    return False
                continue
            self._assign(a, part["field"], key, vocab[key])
            pos += len(key)
        if pos < len(surface):
            a["unparsed"] = surface[pos:]
            return False
        return True

    def _assign(self, a: dict, field: str, literal: str, value) -> None:
        a["_literals"][field] = literal
        if isinstance(value, dict):
            a.update(value)
            a[field] = literal
        else:
            a[field] = value

    def _apply_derives(self, surface: str, a: dict, specs: list | None = None) -> None:
        for spec in (self.decoder.get("derive", []) if specs is None else specs):
            func = spec.get("func")
            arg = spec.get("arg", "_surface")
            src = surface if arg == "_surface" else a.get(arg, arg)
            try:
                if func == "name_to_midi":
                    a[spec["field"]] = name_to_midi(src)
                elif func == "midi_to_name":
                    a[spec["field"]] = midi_to_name(int(src))
                elif func == "vocab_lookup":
                    a[spec["field"]] = self.vocabs.get(spec["vocab"], {}).get(src)
                elif func == "literal":
                    a[spec["field"]] = src
            except (TypeError, ValueError):
                a[spec["field"]] = None

    # ---------- encode ----------

    def _inverse(self, vocab_name: str) -> dict:
        if vocab_name not in self._inverse_cache:
            rev = {}
            for key, value in self.vocabs.get(vocab_name, {}).items():
                if isinstance(value, dict):
                    rev[key] = key
                else:
                    rev[str(value)] = key
            self._inverse_cache[vocab_name] = rev
        return self._inverse_cache[vocab_name]

    def encode(self, node: IRNode) -> str:
        a = node.analysis
        original = a.get("_surface", node.surface)
        template = self.encoder.get("template")
        inverse = self.encoder.get("inverse", {})
        literals = a.get("_literals", {})
        token = original

        if a.get("_stack") and a.get("stack") and template:
            # 被 AI 改过的和弦：用同一个模板逐个音符重排，再用原分隔符拼回。
            sep = (self.decoder.get("stack") or {}).get("separator", "+")
            if a.get("_mutated"):
                token = sep.join(
                    self._fill_template(template, note, inverse, literals) for note in a["stack"]
                )
        elif template:
            token = self._fill_template(template, a, inverse, literals, literals_applied=not a.get("_mutated"))
        elif "raw" in a:
            token = str(a["raw"])
        if not a.get("_mutated") and token != original:
            token = original
        return token

    def _fill_template(self, template: str, values: dict, inverse: dict,
                       literals: dict, literals_applied: bool = True) -> str:
        """把字段值填进编码模板；未被修改时优先复用原始字面，保证逐字还原。"""

        def render_field(field: str) -> str:
            value = values.get(field)
            if value is None:
                return ""
            if literals_applied and field in literals:
                return literals[field]
            vocab_name = inverse.get(field)
            if vocab_name:
                return self._inverse(vocab_name).get(str(value), str(value))
            return str(value)

        return re.sub(r"\{(\w+)\}", lambda m: render_field(m.group(1)), template)

    # ---------- anchors ----------

    def anchors_for(self, analysis: dict) -> dict:
        out = {}
        for key, template in self.anchorTemplates.items():
            if not template:
                continue
            # 模板引用的字段缺一个就不生成锚点。否则休止符会产出 p.None，
            # 训练语料里就混进了不存在的音高。
            fields = re.findall(r"\{(\w+)\}", template)
            if any(analysis.get(f) in (None, "") for f in fields):
                continue
            try:
                value = re.sub(r"\{(\w+)\}", lambda m: str(analysis.get(m.group(1), "")), template)
                if value and "{}" not in value:
                    out[key] = value
            except (KeyError, TypeError):
                continue
        return out


class RuleRegistry:
    def __init__(self, rules_dir: str | Path | None = None):
        self.rules: dict[str, Rule] = {}
        if rules_dir:
            self.load_dir(rules_dir)

    def load_dir(self, rules_dir: str | Path) -> int:
        count = 0
        for path in sorted(Path(rules_dir).glob("*.json")):
            if path.name.startswith("_"):
                continue
            self.register(path)
            count += 1
        return count

    def register(self, path: str | Path) -> Rule:
        """零代码接入任意新乐谱。"""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rule = Rule(data, str(path))
        self.rules[rule.id] = rule
        return rule

    def add(self, data: dict) -> Rule:
        rule = Rule(data)
        self.rules[rule.id] = rule
        return rule

    def get(self, system: str) -> Rule:
        if system not in self.rules:
            raise ValueError(f"未注册记谱系统 '{system}'；已注册: {', '.join(sorted(self.rules))}")
        return self.rules[system]

    def list(self) -> list[dict]:
        return [self.rules[k].summary() for k in sorted(self.rules)]

    def validate_rule(self, data: dict) -> list[str]:
        errors = []
        for key in ("id", "version", "displayName", "decoder", "encoder"):
            if key not in data:
                errors.append(f"缺少字段 {key}")
        strategy = data.get("decoder", {}).get("strategy")
        if strategy and strategy not in ("regex", "vocab", "composite", "passthrough"):
            errors.append(f"未知解码策略 {strategy}")
        return errors


def split_line(line: str, rule: Rule) -> tuple[str, list[list[str]]]:
    parts = line.strip().split()
    if not parts:
        return "", []
    surface = parts[0]
    pairs = []
    for item in parts[1:]:
        if "=" in item:
            k, v = item.split("=", 1)
            pairs.append([k, v])
    return surface, pairs


def compile_score(text: str, system: str, registry: RuleRegistry,
                  source_uri: str = "inline", title: str | None = None) -> IRBundle:
    rule = registry.get(system)
    nodes: list[IRNode] = []
    comment = rule.line.get("commentPrefix", "#")
    barline = rule.line.get("barline", "|")
    voice_key = str(rule.line.get("voiceKey", "voice")).lower()
    macro_prefix = str(rule.line.get("macroPrefix", "") or "")
    macro_types = tuple(rule.line.get("macroTypes") or
                        ("pattern", "motif", "motif_ref", "repeat"))
    current_voice: str | None = None
    headers: dict[str, str] = {}       # 谱头 `# key: value` 全部进 metadata
    # 分 part 的谱头（`# instrument:` / `# clef:` 这类「每个乐器一份」的头）。
    # 由规则显式声明哪些 key 属于 part —— 不声明的规则行为与从前逐字节相同，
    # 已入库的 IR 因此不会因为多了这个能力而整批变样。
    part_keys = frozenset(str(k).strip().lower()
                          for k in (rule.line.get("partHeaderKeys") or ()))
    voice_headers: dict[str, dict[str, str]] = {}

    for idx, raw in enumerate([l.rstrip() for l in text.splitlines() if l.strip()], start=1):
        stripped = raw.strip()
        if comment and stripped.startswith(comment):
            key, _, value = stripped[len(comment):].partition(":")
            analysis = {"key": key.strip(), "value": value.strip()}
            if key.strip().lower() == voice_key and value.strip():
                # 声部段标记：后续事件归属该声部（大谱表据此分上下两行）
                current_voice = value.strip().lower()
                analysis["voice"] = current_voice
                analysis["_voiceMarker"] = True
            else:
                # 曲式（form）、速度、调性这些全局头必须能被下游读到：
                # `analyze_form` 读 metadata["form"]，以前 compile 只填 title，
                # 于是写了 form 也永远 declared=false，曲式校验形同虚设。
                k = key.strip().lower()
                if k and value.strip():
                    if part_keys and current_voice and k in part_keys:
                        # 同一个 part 内重复写同一个头：先写的赢（与全局头一致）
                        voice_headers.setdefault(current_voice, {}).setdefault(
                            k, value.strip())
                        analysis["_partScoped"] = True
                        analysis["voice"] = current_voice
                    elif k not in headers:
                        headers[k] = value.strip()
            nodes.append(IRNode(
                id=f"meta.{idx:04d}", type="header", system="meta",
                analysis=analysis, surface=stripped,
                sourceRefs=[{"uri": source_uri, "locator": f"line:{idx}"}],
            ))
            continue
        if stripped == barline:
            nodes.append(IRNode(
                id=f"bar.{idx:04d}", type="barline", system="meta",
                analysis={"kind": "barline"}, surface=stripped,
                sourceRefs=[{"uri": source_uri, "locator": f"line:{idx}"}],
            ))
            continue
        if macro_prefix and stripped.startswith(macro_prefix):
            # 宏指令：一条声明代表一整段音符。节点只存意图（kind + 参数），
            # 展开是渲染 / 乐理 / 校验前的独立一步，字面层因此逐字不变。
            body = stripped[len(macro_prefix):].strip()
            kind, _, rest = body.partition(" ")
            params: dict[str, str] = {}
            for item in rest.split():
                if "=" in item:
                    k, v = item.split("=", 1)
                    params[k.strip()] = v.strip()
            mac_kind = kind.strip().lower()
            nodes.append(IRNode(
                id=f"macro.{idx:04d}",
                type=mac_kind if mac_kind in macro_types else "macro",
                system=system,
                analysis={"kind": mac_kind, "params": params, "_macro": True,
                          "_line": stripped, "voice": current_voice or ""},
                surface=stripped,
                anchor={"macro": f"{mac_kind}:" + ",".join(sorted(params.values()))},
                sourceRefs=[{"uri": source_uri, "locator": f"line:{idx}"}],
                provenance={"rule": {"id": rule.id, "version": rule.version},
                            "createdBy": "engine.compile.macro"},
            ))
            continue
        surface, pairs = split_line(stripped, rule)
        typ, analysis = rule.decode(surface)
        for k, v in pairs:
            analysis[k] = v
        analysis["_kv"] = pairs
        analysis["_line"] = stripped
        if current_voice:
            analysis["voice"] = current_voice
        anchor = dict(rule.anchors_for(analysis))
        if "anchor" in analysis:
            anchor["explicit"] = analysis["anchor"]
        if analysis.get("_stack") and analysis.get("midiList"):
            anchor["chord"] = "c." + "-".join(str(m) for m in analysis["midiList"] if m is not None)
        nodes.append(IRNode(
            id=f"{system}.{idx:04d}", type=typ, system=system,
            analysis=analysis, surface=surface, anchor=anchor,
            sourceRefs=[{"uri": source_uri, "locator": f"line:{idx}"}],
            provenance={"rule": {"id": rule.id, "version": rule.version}, "createdBy": "engine.compile"},
        ))

    meta = {"title": title or "", "lineCount": len(nodes), **headers}
    if part_keys:                      # 只有声明了分 part 谱头的规则才带这份
        meta["voiceHeaders"] = voice_headers
        meta["voiceOrder"] = [v for v in _voice_order(nodes)]
    return IRBundle(
        irVersion=IR_VERSION, profile=system, createdAt=utcnow(),
        rule=rule.summary(),
        sources=[{"uri": source_uri, "mediaType": "text/plain",
                  "sha256": sha256_text(text), "inlineText": text}],
        nodes=nodes,
        metadata=meta,
    )


def _voice_order(nodes: list[IRNode]) -> list[str]:
    """按谱面出现的先后列出 part / voice 名（去重，保序）。

    渲染器要按「谱面写的顺序」排总谱，而不是按字母排序 —— 演奏者读的顺序
    就是写的顺序；`# parts:` 头若与实际出现的 part 不一致，由审计报出来。
    """
    out: list[str] = []
    for n in nodes:
        a = n.analysis or {}
        if a.get("_voiceMarker") and a.get("voice") and a["voice"] not in out:
            out.append(a["voice"])
    return out


def decompile(bundle: IRBundle, registry: RuleRegistry) -> str:
    lines: list[str] = []
    for node in bundle.nodes:
        if node.type == "header":
            lines.append(f"# {node.analysis.get('key', '')}: {node.analysis.get('value', '')}")
        elif node.type == "barline":
            lines.append("|")
        elif node.analysis.get("_macro"):
            # 宏指令原样吐回：字面往返逐字相等，展开层另有 sha256
            lines.append(node.surface)
        else:
            rule = registry.get(node.system)
            token = rule.encode(node)
            extra = " ".join(f"{k}={v}" for k, v in node.analysis.get("_kv", []))
            lines.append(f"{token} {extra}".strip())
    return "\n".join(lines) + ("\n" if lines else "")


def roundtrip(text: str, system: str, registry: RuleRegistry) -> dict:
    bundle = compile_score(text, system, registry)
    restored = decompile(bundle, registry)
    return {
        "ok": sha256_text(text) == sha256_text(restored),
        "originalSha256": sha256_text(text),
        "restoredSha256": sha256_text(restored),
        "system": system,
        "nodeCount": len(bundle.nodes),
        "structuredNodes": sum(1 for n in bundle.nodes if n.type not in ("header", "barline") and not n.analysis.get("_fallback")),
        "fallbackNodes": sum(1 for n in bundle.nodes if n.analysis.get("_fallback")),
        "restored": restored,
    }


def validate(bundle: IRBundle, registry: RuleRegistry, theory: bool = False,
             strict_bars: bool = False) -> dict:
    errors, warnings = [], []
    if bundle.irVersion != IR_VERSION:
        errors.append(f"IR 版本不匹配: {bundle.irVersion}")
    for src in bundle.sources:
        if src.get("inlineText") is not None and sha256_text(src["inlineText"]) != src.get("sha256"):
            errors.append(f"来源哈希不匹配: {src.get('uri')}")
    for node in bundle.nodes:
        if node.type in ("header", "barline", "score"):
            continue
        if node.system not in registry.rules:
            errors.append(f"{node.id}: 规则未注册 {node.system}")
            continue
        rule = registry.get(node.system)
        token = rule.encode(node)
        original = node.analysis.get("_surface", node.surface)
        if token != original and not node.analysis.get("_mutated"):
            errors.append(f"{node.id}: 语义往返失败 '{original}' -> '{token}'")
        if node.analysis.get("_fallback"):
            warnings.append(f"{node.id}: 字面保底（未结构化），无损性不受影响")
    if bundle.realizations:
        warnings.append("含 AI 修订，跳过与初始源逐字比对")
    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "nodeCount": len(bundle.nodes), "realizationCount": len(bundle.realizations)}
    if theory:
        # 结构无损只证明"没坏"，这一层才检查"对不对"
        from .theory import analyze
        t = analyze(bundle, strict_bars=strict_bars)
        errors.extend(t["errors"])
        warnings.extend(t["warnings"])
        report["ok"] = not errors
        report["theory"] = {k: t[k] for k in
                            ("key", "chords", "cadences", "stats", "infos", "form")}

        # 跨文化乐理（theory_rules/*.json）：按谱式套用对应的音阶/旋法/物理约束
        from .theory_rules import TheoryRuleSet
        rules_dir = Path(__file__).resolve().parent.parent / "theory_rules"
        rs = TheoryRuleSet(rules_dir)
        checks = rs.check(bundle, bundle.profile)
        if checks:
            for c in checks:
                errors.extend(c.errors)
                warnings.extend(c.warnings)
            report["ruleChecks"] = [c.to_dict() for c in checks]
            report["ok"] = not errors
    return report
