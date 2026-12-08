"""子系统 B 的工具调用层：把"看得懂"升级成"能操作、且操作必须过验"。

设计要点：
  1. 工具定义是标准 function-calling 格式，任何支持 tool calling 的模型都能直接用；
  2. 所有执行结果都是 JSON，失败也返回 ok=false + 可操作的 hint，绝不抛异常中断会话；
  3. `scoreir_edit_and_verify` 把"改谱 → 编译 → 往返 → 乐理 → 渲染"封成原子操作。
     模型不能只提交一版谱就完事，校验不过就拿不到通过回执，只能按 hint 重写。

无损性由这段代码守住，不由模型的概率守住。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import bridge, engine
from .ai_output_guard import AIResponseGuard, IMAGE_ONLY_SYSTEM_PROMPT
from .model import IRBundle

TOOL_DEFS: list[dict[str, Any]] = [
    {
        "name": "scoreir_list_rules",
        "description": "列出全部已注册记谱法及规则摘要。要写谱或选谱式之前先调它。",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "scoreir_compile_text",
        "description": "把某种谱式的字面文本编译为通用 IR（返回 bundle 对象，供后续工具使用）。",
        "parameters": {"type": "object", "properties": {
            "system": {"type": "string", "description": "规则 id，如 piano / cmn / jianpu"},
            "text": {"type": "string", "description": "完整谱面文本，含 # 表头与 | 小节线"},
        }, "required": ["system", "text"]},
    },
    {
        "name": "scoreir_decompile",
        "description": "把通用 IR 无损反编译回原来的字面谱文本。",
        "parameters": {"type": "object", "properties": {
            "bundle": {"type": "object"}}, "required": ["bundle"]},
    },
    {
        "name": "scoreir_add_rule",
        "description": "零代码接入一种全新乐谱：提交规则 JSON，立即生效，不需要改引擎。",
        "parameters": {"type": "object", "properties": {
            "rule": {"type": "object", "description": "规则对象，字段参考 rules/_template.json"},
        }, "required": ["rule"]},
    },
    {
        "name": "scoreir_validate",
        "description": "校验一份 IR：结构无损（逐字往返）与可选的乐理检查。",
        "parameters": {"type": "object", "properties": {
            "bundle": {"type": "object"},
            "theory": {"type": "boolean", "description": "是否同时做和声/终止式/声部进行检查"},
            "strictBars": {"type": "boolean", "description": "小节时值超出拍号时判为错误"},
        }, "required": ["bundle"]},
    },
    {
        "name": "scoreir_theory",
        "description": "只读乐理分析：调性、每小节罗马数字级数、终止式、平行五八度。",
        "parameters": {"type": "object", "properties": {
            "bundle": {"type": "object"},
            "strictBars": {"type": "boolean"},
        }, "required": ["bundle"]},
    },
    {
        "name": "scoreir_mutate",
        "description": "修改 IR 中某个节点（不覆盖原谱），返回新 IR。用 nodeId 指定节点。",
        "parameters": {"type": "object", "properties": {
            "bundle": {"type": "object"},
            "nodeId": {"type": "string"},
            "patch": {"type": "object", "description": "要改的 analysis 字段"},
        }, "required": ["bundle", "nodeId", "patch"]},
    },
    {
        "name": "scoreir_create",
        "description": "在 IR 层按种子谱料生成一段新谱，反编译成指定谱式的字面文本。",
        "parameters": {"type": "object", "properties": {
            "system": {"type": "string"},
            "steps": {"type": "integer", "description": "生成的事件数，默认 4"},
            "seed": {"type": "integer", "description": "随机种子，默认 7"},
        }, "required": ["system"]},
    },
    {
        "name": "scoreir_render",
        "description": "把 IR 渲染成统一乐谱图片，返回图片路径与小节数。",
        "parameters": {"type": "object", "properties": {
            "bundle": {"type": "object"},
            "format": {"type": "string", "enum": ["svg", "png"], "description": "默认 svg"},
        }, "required": ["bundle"]},
    },
    {
        "name": "scoreir_import_musicxml",
        "description": "把一段 MusicXML 字符串转成本项目的字面谱文本（OMR 输出可直接贴进来）。",
        "parameters": {"type": "object", "properties": {
            "musicxml": {"type": "string"},
            "system": {"type": "string", "description": "可选，留空自动判断"},
        }, "required": ["musicxml"]},
    },
    {
        "name": "scoreir_train_batch",
        "description": "从语料库取一批 JSONL 训练/评测样本。",
        "parameters": {"type": "object", "properties": {
            "task": {"type": "string", "enum": ["compile", "decompile", "continue",
                                                "translate", "rule_induction", "anchor_match"]},
            "limit": {"type": "integer", "description": "默认 2"},
        }, "required": ["task"]},
    },
    {
        "name": "scoreir_expand_macro",
        "description": "把宏指令（%pattern / %motif_ref / %repeat）展开成逐音符谱面文本，"
                       "并返回压缩比。宏写法用于一次输出 64–128 小节而不爆上下文。",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string", "description": "含宏指令的谱面文本"},
            "beats": {"type": "number", "description": "每小节拍数，默认 4"},
        }, "required": ["text"]},
    },
    {
        "name": "scoreir_render_pages",
        "description": "按 A4/Letter 分页输出（PNG 集 + 多页矢量 PDF），超长曲目不再是一张细条。",
        "parameters": {"type": "object", "properties": {
            "bundle": {"type": "object"},
            "page": {"type": "string", "enum": ["a4", "letter", "a4-landscape"]},
            "stem": {"type": "string"},
        }, "required": ["bundle"]},
    },
    {
        "name": "scoreir_skeleton_plan",
        "description": "阶段一：把曲式骨架（段落 / 调性 / 逐小节和弦）切成 8–16 小节的任务块，"
                       "返回每块的任务书与 Token 预算。",
        "parameters": {"type": "object", "properties": {
            "skeleton": {"type": "string", "description": "骨架文本，含 # section 与和弦行"},
            "block": {"type": "integer", "description": "每块小节数，默认 8"},
        }, "required": ["skeleton"]},
    },
    {
        "name": "scoreir_skeleton_assemble",
        "description": "阶段二收口：把各块填好的谱面拼成整曲，并检查块数、每块小节数与接缝处的"
                       "声部进行；不合格返回具体块与原因。",
        "parameters": {"type": "object", "properties": {
            "skeleton": {"type": "string"},
            "blocks": {"type": "array", "items": {"type": "string"},
                       "description": "各块谱面文本，按块序排列"},
            "system": {"type": "string", "description": "默认 piano"},
        }, "required": ["skeleton", "blocks"]},
    },
    {
        "name": "scoreir_theory_rules",
        "description": "跨文化乐理校验（theory_rules/*.json）：Raga 旋法、Tala 周期、"
                       "工尺偏音、古琴徽位与弦序等，按谱式自动匹配。",
        "parameters": {"type": "object", "properties": {
            "bundle": {"type": "object"},
            "system": {"type": "string", "description": "缺省用 bundle 自身谱式"},
        }, "required": ["bundle"]},
    },
    {
        "name": "scoreir_edit_and_verify",
        "description": "提交一版修改后的完整谱面文本，一次跑完编译 / 逐字往返 / 乐理校验 / 渲染。"
                       "校验不过会返回具体小节与原因，按提示改完再提交。只有收到 ok=true 才算改谱成功。",
        "parameters": {"type": "object", "properties": {
            "system": {"type": "string"},
            "text": {"type": "string"},
            "theory": {"type": "boolean", "description": "是否做乐理校验，默认 true"},
            "render": {"type": "boolean", "description": "是否同时出图，默认 false"},
            "format": {"type": "string", "enum": ["svg", "png"]},
        }, "required": ["system", "text"]},
    },
]


def tool_schemas() -> list[dict]:
    """OpenAI / 通用 function-calling 格式。"""
    return [{"type": "function", "function": d} for d in TOOL_DEFS]


def legacy_tool_defs() -> list[dict]:
    """bridge.ai_tools() 使用的简版定义，保持旧调用方兼容。"""
    return [dict(d) for d in TOOL_DEFS]


def tool_names() -> list[str]:
    return [d["name"] for d in TOOL_DEFS]


def _err(stage: str, exc: Exception | str) -> dict:
    msg = str(exc)
    hints = {
        "compile": "检查 system 是否为已注册规则 id，text 是否含合法表头与 | 小节线。",
        "roundtrip": "不要改动 surface 以外的排版；把被改动的行恢复成规则允许的字面。",
        "theory": "看 errors 里的小节号：删掉多余音符、调整 d= 时值，或修正上下声部。",
        "render": "确认 bundle 是 compile_text 返回的完整对象，且谱式支持图片输出。",
        "arg": "检查参数名与类型；bundle 应为对象而不是路径字符串。",
    }
    return {"ok": False, "stage": stage, "error": msg,
            "hint": hints.get(stage, "按返回的 error 修正参数或谱面后重试。")}


class ToolServer:
    """本地执行器：不联网、不加载模型，只跑确定性代码。"""

    def __init__(self, root: str | Path, registry: engine.RuleRegistry | None = None,
                 image_dir: str | Path | None = None):
        self.root = Path(root)
        self.registry = registry or engine.RuleRegistry(self.root / "rules")
        self.image_dir = Path(image_dir or self.root / "artifacts" / "rendered_scores")
        self.guard = AIResponseGuard(self.image_dir)

    # ------------------------------------------------------------ 辅助
    def _bundle(self, arg: Any) -> IRBundle:
        if isinstance(arg, dict):
            return IRBundle.from_dict(arg)
        if isinstance(arg, (str, Path)):
            return IRBundle.from_dict(json.loads(Path(arg).read_text(encoding="utf-8")))
        raise TypeError(f"bundle 必须是对象或文件路径，实际是 {type(arg).__name__}")

    def _guard_system(self, system: str) -> None:
        if system not in self.registry.rules:
            raise KeyError(f"谱式 {system} 未注册，可用：{', '.join(self.registry.rules)}")

    # ------------------------------------------------------------ 原子闭环
    def edit_and_verify(self, system: str, text: str, theory: bool = True,
                        render: bool = False, fmt: str = "svg") -> dict:
        """模型改完谱之后唯一该调的函数。校验不过就拒绝提交。"""
        try:
            self._guard_system(system)
            bundle = engine.compile_score(text, system, self.registry, title="ai-edit")
        except Exception as exc:
            return _err("compile", exc)

        rep = engine.roundtrip(text, system, self.registry)
        if not rep.get("ok") or rep.get("fallbackNodes"):
            return {**_err("roundtrip", "字面往返不一致或存在未结构化符号"),
                    "roundtrip": {k: rep.get(k) for k in
                                  ("ok", "structuredNodes", "fallbackNodes", "mismatches")}}

        ver = engine.validate(bundle, self.registry, theory=theory, strict_bars=True)
        if not ver["ok"]:
            return {**_err("theory", "；".join(ver["errors"])),
                    "errors": ver["errors"]}

        result: dict[str, Any] = {
            "ok": True,
            "sha256": rep.get("originalSha256"),
            "nodes": ver["nodeCount"],
            "warnings": ver["warnings"],
        }
        if theory:
            t = ver.get("theory", {})
            result["theory"] = {
                "key": t.get("key"),
                "cadences": t.get("cadences", [])[-3:],
                "stats": t.get("stats"),
            }
        # 每次提交用自己的哈希命名，避免后一版覆盖前一版的效果图
        stem = f"ai-edit-{(rep.get('originalSha256') or '')[:8]}"
        if render:
            try:
                result["image"] = self.guard.render_image_payload(
                    bundle.to_dict(), fmt=fmt, filename_stem=stem)
            except Exception as exc:
                return _err("render", exc)
        result["text"] = text
        return result

    # ------------------------------------------------------------ 分发
    def execute(self, name: str, arguments: dict | None = None) -> dict:
        args = arguments or {}
        name = {"scoreir_compile": "scoreir_compile_text"}.get(name, name)
        try:
            if name == "scoreir_list_rules":
                return {"ok": True, "rules": self.registry.list()}

            if name == "scoreir_compile_text":
                system, text = args["system"], args["text"]
                try:
                    self._guard_system(system)
                except KeyError as exc:
                    return _err("compile", exc)
                b = engine.compile_score(text, system, self.registry)
                return {"ok": True, "bundle": b.to_dict(), "nodes": len(b.nodes)}

            if name == "scoreir_decompile":
                return {"ok": True, "text": engine.decompile(self._bundle(args["bundle"]),
                                                             self.registry)}

            if name == "scoreir_add_rule":
                rule = args["rule"]
                errs = self.registry.validate_rule(rule)
                if errs:
                    return _err("arg", "规则不合法：" + "；".join(errs))
                out = self.root / "rules" / f"{rule['id']}.json"
                out.write_text(json.dumps(rule, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
                self.registry = engine.RuleRegistry(self.root / "rules")
                return {"ok": True, "rule": out.name, "systems": len(self.registry.rules)}

            if name == "scoreir_validate":
                b = self._bundle(args["bundle"])
                return {"ok": True, "report": engine.validate(
                    b, self.registry, theory=bool(args.get("theory", False)),
                    strict_bars=bool(args.get("strictBars", False)))}

            if name == "scoreir_theory":
                from . import theory as th
                b = self._bundle(args["bundle"])
                return {"ok": True, "report": th.analyze(
                    b, strict_bars=bool(args.get("strictBars", False)))}

            if name == "scoreir_mutate":
                b = self._bundle(args["bundle"])
                work = bridge.mutate_bundle(b, self.registry, args["nodeId"], args["patch"])
                return {"ok": True, "bundle": work.to_dict(),
                        "text": engine.decompile(work, self.registry),
                        "realizations": len(work.realizations)}

            if name == "scoreir_create":
                system = args["system"]
                try:
                    self._guard_system(system)
                except KeyError as exc:
                    return _err("compile", exc)
                seed = next((self.root / "corpus" / "scores" / system).glob("*.txt"), None)
                if seed is None:
                    return _err("compile", f"谱式 {system} 没有种子谱料")
                b = engine.compile_score(seed.read_text(encoding="utf-8"), system,
                                         self.registry, source_uri=str(seed))
                res = bridge.create(b, self.registry, steps=int(args.get("steps", 4)),
                                    seed=int(args.get("seed", 7)))
                return {"ok": True, **res}

            if name == "scoreir_render":
                data = self._bundle(args["bundle"]).to_dict()
                return {"ok": True, "image": self.guard.render_image_payload(
                    data, fmt=args.get("format", "svg"), filename_stem="ai-render")}

            if name == "scoreir_import_musicxml":
                from .omr import musicxml as mx
                text, doc = mx.convert(args["musicxml"], system=args.get("system"))
                return {"ok": True, "text": text, "title": doc.title,
                        "key": doc.key, "time": doc.time,
                        "system": args.get("system") or
                                  ("piano" if not doc.is_single_voice else "cmn")}

            if name == "scoreir_train_batch":
                task = args["task"]
                path = self.root / "corpus" / "train" / f"{task}.jsonl"
                if not path.exists():
                    return _err("arg", f"没有 {task}.jsonl，先跑 corpus-build")
                limit = int(args.get("limit", 2))
                lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()[:limit]]
                return {"ok": True, "task": task, "count": len(lines), "samples": lines}

            if name == "scoreir_expand_macro":
                from . import macro
                text, report = macro.expand_text(args["text"], beats=float(args.get("beats", 4)))
                return {"ok": not report.errors, "text": text,
                        "report": report.to_dict(),
                        "hint": "把展开后的文本交给 scoreir_edit_and_verify 校验"}

            if name == "scoreir_render_pages":
                from . import paginate
                from .render_piano import render_grand_png_pages
                from .visual_spec import UnifiedScoreStyle
                bundle = self._bundle(args["bundle"])
                spec = paginate.get_page(args.get("page", "a4"))
                stem = args.get("stem") or "page"
                res = render_grand_png_pages(bundle, UnifiedScoreStyle(),
                                             self.root / "artifacts" / "pages", spec, stem=stem)
                return {"ok": bool(res.get("pages")), **res}

            if name == "scoreir_skeleton_plan":
                from . import skeleton
                sk = skeleton.parse(args["skeleton"])
                blocks = skeleton.plan(sk, args.get("block"))
                return {"ok": bool(blocks), "skeleton": sk.to_dict(),
                        "blocks": blocks, "estimate": skeleton.estimate(blocks)}

            if name == "scoreir_skeleton_assemble":
                from . import skeleton
                sk = skeleton.parse(args["skeleton"])
                res = skeleton.assemble(args["blocks"], sk, self.registry, strict=True)
                res.pop("text", None)
                return res

            if name == "scoreir_theory_rules":
                from . import theory_rules
                bundle = self._bundle(args["bundle"])
                rs = theory_rules.TheoryRuleSet(self.root / "theory_rules")
                checks = rs.check(bundle, args.get("system") or bundle.profile)
                return {"ok": all(c.ok for c in checks),
                        "checks": [c.to_dict() for c in checks],
                        "summary": theory_rules.summarize(checks)}

            if name == "scoreir_edit_and_verify":
                return self.edit_and_verify(
                    args["system"], args["text"],
                    theory=bool(args.get("theory", True)),
                    render=bool(args.get("render", False)),
                    fmt=args.get("format", "svg"))

            return _err("arg", f"未知工具 {name}；可选：{', '.join(tool_names())}")
        except KeyError as exc:
            return _err("arg", f"缺少参数 {exc}")
        except Exception as exc:
            return _err("arg", f"{type(exc).__name__}: {exc}")

    def run(self, calls: list[dict]) -> list[dict]:
        """直接消费 OpenAI 风格 tool_calls 数组。"""
        out = []
        for call in calls:
            fn = call.get("function", {})
            name = fn.get("name") or call.get("name")
            raw = fn.get("arguments") or call.get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError as exc:
                out.append({"tool_call_id": call.get("id"), "name": name,
                            "result": _err("arg", f"arguments 不是合法 JSON：{exc}")})
                continue
            out.append({"tool_call_id": call.get("id"), "name": name,
                        "result": self.execute(name, args)})
        return out


def system_prompt() -> str:
    return (bridge.SYSTEM_PROMPT + "\n\n"
            "你可以调用工具直接操作乐谱。规则：\n"
            "1) 任何改谱都必须通过 scoreir_edit_and_verify 提交；只有收到 ok=true 才算完成。\n"
            "2) 收到 ok=false 时不要解释、不要重复原方案，按 hint 改完重新提交。\n"
            "3) 不要臆造规则里不存在的字段；先调 scoreir_list_rules 确认。\n"
            "4) 出图用 scoreir_render，或让 edit_and_verify 带 render=true。\n"
            + IMAGE_ONLY_SYSTEM_PROMPT)
