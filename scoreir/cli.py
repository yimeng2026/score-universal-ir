"""score-universal-ir 命令行入口。

两件事：
  A 无损编解码：rules / rule-add / compile / decompile / roundtrip / validate
  B AI 桥接：tokenize / corpus-build / train / create / tools / schema
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import engine, bridge
from .ai_output_guard import AIResponseGuard
from .model import IR_VERSION, IRBundle

ROOT = Path(__file__).resolve().parent.parent
RULES_DIR = ROOT / "rules"
SCHEMA_DIR = ROOT / "schema"


def registry() -> engine.RuleRegistry:
    return engine.RuleRegistry(RULES_DIR)


def load_bundle(path: str) -> IRBundle:
    return IRBundle.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def write(path: str | None, text: str) -> None:
    if path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        print(json.dumps({"out": str(p)}, ensure_ascii=False))
    else:
        print(text)


def rule_schema() -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:scoreir:rule.schema.json",
        "title": "ScoreIR notation rule",
        "type": "object",
        "required": ["id", "version", "displayName", "decoder", "encoder"],
        "properties": {
            "id": {"type": "string", "pattern": "^[a-z0-9_-]+$"},
            "version": {"type": "string"},
            "displayName": {"type": "string"},
            "family": {"type": "string"},
            "description": {"type": "string"},
            "nodeType": {"type": "string"},
            "line": {"type": "object", "properties": {
                "commentPrefix": {"type": "string"}, "barline": {"type": "string"},
                "attribute": {"type": "string"},
                "voiceKey": {"type": "string",
                             "description": "可选：把哪个头字段当作声部段标记（如 voice/hand）"},
            }},
            "vocabularies": {"type": "object"},
            "decoder": {"type": "object", "properties": {
                "strategy": {"type": "string", "enum": ["regex", "vocab", "composite", "passthrough"]},
                "pattern": {"type": "string"}, "fields": {"type": "array"},
                "parts": {"type": "array"}, "derive": {"type": "array"}, "vocab": {"type": "string"},
                "stack": {"type": "object", "description": "可选：纵向叠置（和弦）记号，如 {separator: \"+\"}",
                          "properties": {"separator": {"type": "string"}}},
            }},
            "encoder": {"type": "object", "properties": {
                "template": {"type": "string"}, "inverse": {"type": "object"},
            }},
            "anchors": {"type": "object"},
            "aiHints": {"type": "object"},
            "render": {
                "type": "object",
                "description": "可选视觉契约：新增谱式零代码渲染（见 schema/rule_render_extension.schema.json）",
                "properties": {
                    "rendererKind": {"type": "string", "enum": ["staff", "jianpu", "tab", "jianzipu", "grid_symbol", "graphic", "grand"]},
                    "badgeLabel": {"type": "string"},
                    "requiredHeaderFields": {"type": "array", "items": {"type": "string"}},
                    "requiredEventFields": {"type": "array", "items": {"type": "string"}},
                    "omittedDebugFields": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
    }


def ir_schema() -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:scoreir:ir.schema.json",
        "title": "ScoreIR bundle v2",
        "type": "object",
        "required": ["irVersion", "profile", "rule", "sources", "nodes"],
        "properties": {
            "irVersion": {"type": "string", "const": IR_VERSION},
            "profile": {"type": "string"}, "createdAt": {"type": "string"},
            "rule": {"type": "object"}, "sources": {"type": "array"},
            "nodes": {"type": "array", "items": {"type": "object", "required": ["id", "type", "analysis"]}},
            "realizations": {"type": "array"}, "metadata": {"type": "object"},
        },
    }


def main() -> None:
    p = argparse.ArgumentParser(prog="scoreir", description="通用乐谱 IR：无损编解码 + AI 语料桥接（零依赖）")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("about", help="说明两件事的架构与命令分组")
    sub.add_parser("rules", help="列出全部记谱法规则")
    q = sub.add_parser("rule-add", help="零代码接入一种新乐谱"); q.add_argument("file")
    c = sub.add_parser("compile", help="A: 乐谱 -> 通用 IR"); c.add_argument("file"); c.add_argument("--system", required=True); c.add_argument("--out")
    d = sub.add_parser("decompile", help="A: 通用 IR -> 乐谱"); d.add_argument("bundle"); d.add_argument("--out")
    r = sub.add_parser("roundtrip", help="A: 双向无损校验"); r.add_argument("file"); r.add_argument("--system", required=True)
    v = sub.add_parser("validate", help="A: 校验 bundle"); v.add_argument("bundle")
    v.add_argument("--theory", action="store_true", help="同时做乐理校验")
    v.add_argument("--strict-bars", action="store_true", help="小节超拍判为错误")
    t = sub.add_parser("tokenize", help="B: 统一 token 化"); t.add_argument("bundle"); t.add_argument("--out")
    sub.add_parser("corpus-build", help="B: 构建语料库 / IR / JSONL")
    tr = sub.add_parser("train", help="B: 查看某类训练样本"); tr.add_argument("--task", required=True); tr.add_argument("--limit", type=int, default=2)
    mu = sub.add_parser("mutate", help="B: AI 修改 IR 节点并还原为乐谱"); mu.add_argument("bundle"); mu.add_argument("--node", required=True); mu.add_argument("--set", required=True, dest="patch"); mu.add_argument("--out")
    cr = sub.add_parser("create", help="B: 在 IR 层创作并输出任意谱式"); cr.add_argument("--system", required=True); cr.add_argument("--steps", type=int, default=4); cr.add_argument("--seed", type=int, default=7); cr.add_argument("--out")
    sub.add_parser("tools", help="B: 输出给大模型的工具定义")
    s = sub.add_parser("schema", help="输出规则 / IR 的 JSON Schema"); s.add_argument("--kind", default="rule", choices=["rule", "ir"])
    rd = sub.add_parser("render", help="C: IR -> 统一乐谱图片"); rd.add_argument("bundle"); rd.add_argument("-o", "--out-dir", default="artifacts/rendered_scores"); rd.add_argument("-f", "--format", choices=["png", "svg"], default="png"); rd.add_argument("--stem")
    rb = sub.add_parser("render-batch", help="C: 批量渲染目录下全部 IR"); rb.add_argument("dir"); rb.add_argument("-o", "--out-dir", default="artifacts/rendered_scores"); rb.add_argument("-f", "--format", choices=["png", "svg"], default="png")
    th = sub.add_parser("theory", help="A+: 乐理校验（和声 / 终止式 / 声部进行）")
    th.add_argument("bundle"); th.add_argument("--strict-bars", action="store_true")
    sub.add_parser("omr-status", help="D: 查看可用的 OMR 后端")
    ig = sub.add_parser("ingest", help="D: 图片 / MusicXML 批量导入（三重门禁）")
    ig.add_argument("paths", nargs="+")
    ig.add_argument("--system", help="强制目标谱式，默认自动判断")
    ig.add_argument("--backend", default="file", help="file / oemer / audiveris")
    ig.add_argument("--dry-run", action="store_true", help="只体检不落盘")
    mx = sub.add_parser("musicxml", help="D: 单个 MusicXML → 字面谱文本")
    mx.add_argument("file"); mx.add_argument("--system"); mx.add_argument("--out")

    rp = sub.add_parser("render-pages", help="C: 出版级 A4/Letter 分页输出（PNG 集 + 多页 PDF）")
    rp.add_argument("bundle"); rp.add_argument("-o", "--out-dir", default="artifacts/pages")
    rp.add_argument("--page", default="a4", help="a4 / letter / a4-landscape")
    rp.add_argument("--stem"); rp.add_argument("--width", type=int)
    au = sub.add_parser("audit", help="C: 审计渲染产物，把几何缺陷数出来")
    au.add_argument("paths", nargs="+"); au.add_argument("--json", action="store_true")
    au.add_argument("--verbose", "-v", action="store_true")
    tu = sub.add_parser("tune", help="C: 版面常数的坐标下降（以审计缺陷为损失）")
    tu.add_argument("bundle"); tu.add_argument("--page", default="a4")
    tu.add_argument("--rounds", type=int, default=3)
    tu.add_argument("--apply", action="store_true", help="把胜出的常数写回源码")
    tu.add_argument("--skip-tests", action="store_true")
    pr = sub.add_parser("propose", help="C: 提案-验证循环（模型提案，审计判决）")
    pr.add_argument("bundle"); pr.add_argument("--page", default="a4")
    pr.add_argument("--profile", default="plain", choices=["plain", "enhanced"])
    pr.add_argument("--model", default=None)
    pr.add_argument("--rounds", type=int, default=8)
    pr.add_argument("--patience", type=int, default=3)
    pr.add_argument("--ledger", default=None)
    pr.add_argument("--json", action="store_true")
    mo = sub.add_parser("motifs", help="B: 动机统计（连贯性：原型 / 模进 / 碎片 / 倒影 + 覆盖率）")
    mo.add_argument("scores", nargs="+"); mo.add_argument("--voice", default="rh")
    mo.add_argument("--json", action="store_true")
    sm = sub.add_parser("sem", help="C: 语义审计（连音线 / 圆滑线 / 发卡线 / 换气点）")
    sm.add_argument("scores", nargs="+")
    sm.add_argument("-v", "--verbose", action="store_true")
    sm.add_argument("--json", action="store_true")
    fs = sub.add_parser("forms", help="F: 曲类档位（篇幅 / 内容 / 风格 / 种类）")
    fs.add_argument("--json", action="store_true")
    st = sub.add_parser("structure", help="F: 结构审计（按档位挑判据，判据默认全关）")
    st.add_argument("scores", nargs="*")
    st.add_argument("--spec", help="强制指定档位（覆盖谱面声明）")
    st.add_argument("--json", action="store_true")
    lc = sub.add_parser("llm-check", help="E: 逐把体检 API 密钥（串行一次，报告各自可用性）")
    lc.add_argument("--config", default=None, help="配置文件路径（默认 ~/.scoreir/keys.json）")
    lc.add_argument("--timeout", type=float, default=40.0)
    pf = sub.add_parser("profile", help="两档方案：普通用户 / 改造后用户")
    pf.add_argument("name", nargs="?", choices=["plain", "enhanced"])
    mm = sub.add_parser("expand-macro", help="A: 展开宏指令（pattern / motif_ref / repeat）")
    mm.add_argument("file"); mm.add_argument("--system", required=True)
    mm.add_argument("--beats", type=float); mm.add_argument("--out")
    tr2 = sub.add_parser("theory-rules", help="A++: 跨文化乐理规则（theory_rules/*.json）")
    tr2.add_argument("bundle", nargs="?"); tr2.add_argument("--system")
    sk = sub.add_parser("skeleton", help="B: 骨架-填充管线")
    sk_sub = sk.add_subparsers(dest="sk_cmd", required=True)
    skp = sk_sub.add_parser("plan", help="把骨架切成任务块"); skp.add_argument("file")
    skp.add_argument("--block", type=int); skp.add_argument("-o", "--out-dir", default="artifacts/blocks")
    ska = sk_sub.add_parser("assemble", help="拼接各块并检查接缝"); ska.add_argument("file")
    ska.add_argument("dir"); ska.add_argument("-o", "--out"); ska.add_argument("--system", default="piano")
    skr = sk_sub.add_parser("run", help="并行填充 + 拼接（一条龙）")
    skr.add_argument("file")
    skr.add_argument("--worker", default="scoreir.skeleton:demo_worker",
                     help="pkg.mod:func，签名 worker(task)->str；默认是确定性占位填充器")
    skr.add_argument("-j", "--jobs", type=int, default=None, help="并发度，默认自动（≤8）")
    skr.add_argument("--block", type=int); skr.add_argument("--retries", type=int, default=0)
    skr.add_argument("-o", "--out")
    sub.add_parser("demo", help="跑通三件事的全流程")

    a = p.parse_args()
    reg = registry()

    if a.cmd == "about":
        print(json.dumps({
            "repo": "score-universal-ir", "irVersion": IR_VERSION,
            "A_lossless_codec": ["rules", "rule-add", "compile", "decompile", "roundtrip", "validate"],
            "B_ai_bridge": ["tokenize", "corpus-build", "train", "create", "tools", "schema"],
            "C_unified_image_output": ["render", "render-batch"],
            "D_ingress": ["theory", "omr-status", "musicxml", "ingest"],
            "F_structure": ["forms", "structure"],
            "coreInvariant": "surface 原字面 + analysis 结构化语义 + anchor 跨谱式锚点；compile/decompile 确定性且 sha256 可校验；渲染只读 IR，不改写谱面",
            "extend": "新增任意乐谱只需 rules/<id>.json（含可选 render 段），零代码改动",
        }, ensure_ascii=False, indent=2))
    elif a.cmd == "rules":
        print(json.dumps(reg.list(), ensure_ascii=False, indent=2))
    elif a.cmd == "rule-add":
        data = json.loads(Path(a.file).read_text(encoding="utf-8"))
        errs = reg.validate_rule(data)
        if errs:
            print(json.dumps({"ok": False, "errors": errs}, ensure_ascii=False)); return
        out = RULES_DIR / f"{data['id']}.json"
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"ok": True, "rule": out.name, "systems": len(reg.list()) + 1}, ensure_ascii=False))
    elif a.cmd == "compile":
        text = Path(a.file).read_text(encoding="utf-8")
        b = engine.compile_score(text, a.system, reg, source_uri=a.file)
        write(a.out, json.dumps(b.to_dict(), ensure_ascii=False, indent=2))
        if a.out:
            print(json.dumps({"system": a.system, "nodes": len(b.nodes)}, ensure_ascii=False))
    elif a.cmd == "decompile":
        write(a.out, engine.decompile(load_bundle(a.bundle), reg))
    elif a.cmd == "roundtrip":
        text = Path(a.file).read_text(encoding="utf-8")
        rep = engine.roundtrip(text, a.system, reg)
        rep.pop("restored", None)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif a.cmd == "validate":
        print(json.dumps(engine.validate(load_bundle(a.bundle), reg,
                                        theory=a.theory, strict_bars=a.strict_bars),
                        ensure_ascii=False, indent=2))
    elif a.cmd == "theory":
        from . import theory as th
        r = th.analyze(load_bundle(a.bundle), strict_bars=a.strict_bars)
        print(json.dumps(r, ensure_ascii=False, indent=2))
    elif a.cmd == "omr-status":
        from .omr import backends as bk
        print("\n".join(bk.status_lines()))
    elif a.cmd == "ingest":
        from .omr import backends as bk, ingest as ig
        rep = ig.ingest(ig.collect(a.paths), ROOT, reg,
                        backend=bk.get_backend(a.backend),
                        system=a.system, write=not a.dry_run)
        if not a.dry_run:
            ig.write_report(rep, ROOT / "artifacts" / "omr" / "ingest-report.json")
        for item in rep["items"]:
            item.pop("text", None)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif a.cmd == "musicxml":
        from .omr import musicxml as mx
        text, doc = mx.convert(Path(a.file), system=a.system)
        write(a.out, text)
        if a.out:
            print(json.dumps({"title": doc.title, "key": doc.key, "time": doc.time},
                             ensure_ascii=False))
    elif a.cmd == "render-pages":
        from . import paginate
        from .render_piano import render_grand_png_pages
        from .visual_spec import UnifiedScoreStyle
        spec = paginate.get_page(a.page)
        bundle = load_bundle(a.bundle)
        res = render_grand_png_pages(bundle, UnifiedScoreStyle(), Path(a.out_dir), spec,
                                     stem=a.stem or Path(a.bundle).stem, dpi_width=a.width)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif a.cmd == "expand-macro":
        from . import macro
        text = Path(a.file).read_text(encoding="utf-8")
        beats = a.beats or 4.0
        out, report = macro.expand_text(text, beats=beats)
        write(a.out, out)
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    elif a.cmd == "theory-rules":
        from . import theory_rules
        rs = theory_rules.TheoryRuleSet(ROOT / "theory_rules")
        if not a.bundle:
            print(json.dumps({k: {"title": v.get("title"), "appliesTo": v.get("appliesTo")}
                              for k, v in rs.rules.items()}, ensure_ascii=False, indent=2))
        else:
            bundle = load_bundle(a.bundle)
            checks = rs.check(bundle, a.system or bundle.profile)
            print(theory_rules.summarize(checks))
            print(json.dumps([c.to_dict() for c in checks], ensure_ascii=False, indent=2))
    elif a.cmd == "skeleton":
        from . import skeleton
        sk = skeleton.parse(a.file)
        if a.sk_cmd == "plan":
            blocks = skeleton.plan(sk, a.block)
            paths = skeleton.write_tasks(sk, a.out_dir, a.block)
            print(json.dumps({"skeleton": sk.to_dict(), "blocks": blocks,
                              "tasks": paths, "estimate": skeleton.estimate(blocks)},
                             ensure_ascii=False, indent=2))
        elif a.sk_cmd == "run":
            worker = skeleton.worker_from_spec(a.worker)
            res = skeleton.run(sk, worker, registry=reg, block=a.block,
                               max_workers=a.jobs, retries=a.retries)
            write(a.out, res.pop("text"))
            if a.out:
                res["out"] = a.out
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            files = sorted(Path(a.dir).glob("*.txt"))
            res = skeleton.assemble([f.read_text(encoding="utf-8") for f in files],
                                    sk, reg, strict=True)
            write(a.out, res.pop("text"))
            print(json.dumps(res, ensure_ascii=False, indent=2))
    elif a.cmd == "tokenize":
        write(a.out, " ".join(bridge.tokenize(load_bundle(a.bundle))))
    elif a.cmd == "corpus-build":
        print(json.dumps(bridge.build_corpus(ROOT, reg), ensure_ascii=False, indent=2))
    elif a.cmd == "train":
        path = ROOT / "corpus" / "train" / f"{a.task}.jsonl"
        rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
        print(json.dumps(rows[:a.limit], ensure_ascii=False, indent=2))
    elif a.cmd == "mutate":
        work = bridge.mutate_bundle(load_bundle(a.bundle), reg, a.node, json.loads(a.patch))
        text = engine.decompile(work, reg)
        if a.out:
            Path(a.out).write_text(json.dumps(work.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({"out": a.out, "node": a.node, "realizations": len(work.realizations)}, ensure_ascii=False))
        print(text)
    elif a.cmd == "create":
        seed_path = next((ROOT / "corpus" / "scores" / a.system).glob("*.txt"), None)
        if not seed_path:
            print(json.dumps({"error": "该谱式无种子谱料"}, ensure_ascii=False)); return
        b = engine.compile_score(seed_path.read_text(encoding="utf-8"), a.system, reg, source_uri=str(seed_path))
        result = bridge.create(b, reg, steps=a.steps, seed=a.seed)
        write(a.out, result["text"])
        if a.out:
            print(json.dumps({"system": a.system, "steps": a.steps, "seed": a.seed}, ensure_ascii=False))
    elif a.cmd == "tools":
        from .ai_output_guard import IMAGE_ONLY_SYSTEM_PROMPT, ai_image_tools
        from .toolserver import tool_schemas
        print(json.dumps({
            "systemPrompt": bridge.SYSTEM_PROMPT,
            "imageOnlySystemPrompt": IMAGE_ONLY_SYSTEM_PROMPT,
            "tools": bridge.ai_tools(),
            "toolSchemas": tool_schemas(),
            "imageTools": ai_image_tools(),
        }, ensure_ascii=False, indent=2))
    elif a.cmd == "schema":
        print(json.dumps(rule_schema() if a.kind == "rule" else ir_schema(), ensure_ascii=False, indent=2))
    elif a.cmd == "render":
        data = json.loads(Path(a.bundle).read_text(encoding="utf-8"))
        res = AIResponseGuard(a.out_dir).render_image_payload(data, fmt=a.format, filename_stem=a.stem)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif a.cmd == "render-batch":
        guard = AIResponseGuard(a.out_dir)
        items = []
        for p in sorted(Path(a.dir).glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            items.append(guard.render_image_payload(data, fmt=a.format, filename_stem=p.stem))
        print(json.dumps({"rendered": len(items), "items": items}, ensure_ascii=False, indent=2))
    elif a.cmd == "audit":
        from . import audit as _audit
        argv = list(a.paths) + (["--json"] if a.json else [])
        if a.verbose:
            argv.append("--verbose")
        raise SystemExit(_audit.main(argv))
    elif a.cmd == "tune":
        from . import loop
        argv = [a.bundle, "--page", a.page, "--rounds", str(a.rounds)]
        if a.apply:
            argv.append("--apply")
        if a.skip_tests:
            argv.append("--skip-tests")
        raise SystemExit(loop.main(argv))
    elif a.cmd == "propose":
        from . import propose
        argv = [a.bundle, "--page", a.page, "--profile", a.profile,
                "--rounds", str(a.rounds), "--patience", str(a.patience)]
        if a.model:
            argv += ["--model", a.model]
        if a.ledger:
            argv += ["--ledger", a.ledger]
        if a.json:
            argv.append("--json")
        raise SystemExit(propose.main(argv))
    elif a.cmd == "profile":
        from . import llm, profiles
        if a.name:
            prof, notes = profiles.resolve(a.name)
            print(f"生效方案：{prof.name}（{prof.key}）")
            for n in notes:
                print(f"  · {n}")
            if a.name == "enhanced":
                cfg = llm.load_config()
                print(f"  端点：{cfg.base_url}　密钥：{len(cfg.keys)} 把 {[llm.mask(k) for k in cfg.keys]}")
        else:
            print(profiles.describe())
            cfg = llm.load_config()
            print(f"当前环境：密钥 {len(cfg.keys)} 把，"
                  f"{'可直接使用 enhanced' if cfg.ready else '只能使用 plain'}")
        raise SystemExit(0)
    elif a.cmd == "motifs":
        # 不要在这里 import json：函数内任何 import 都会让 json 变成局部名，
        # 于是上面那些分支的 json.dumps 全部 UnboundLocalError。
        from . import motifs
        out = []
        for path in a.scores:
            rep = motifs.report(Path(path).read_text(encoding="utf-8"), a.voice)
            out.append({"path": str(path), **rep})
            if not a.json:
                print(f"{Path(path).name}  {motifs.line(rep)}")
        if a.json:
            print(json.dumps(out, ensure_ascii=False, indent=2))
        raise SystemExit(0)
    elif a.cmd == "sem":
        from . import audit_sem
        argv = list(a.scores)
        if a.verbose:
            argv.append("-v")
        if a.json:
            argv.append("--json")
        raise SystemExit(audit_sem.main(argv))
    elif a.cmd == "forms":
        from . import forms as fm
        if a.json:
            print(json.dumps([s.as_dict() for s in fm.ALL],
                             ensure_ascii=False, indent=2))
        else:
            print(fm.describe())
        raise SystemExit(0)
    elif a.cmd == "structure":
        from . import structure
        argv = list(a.scores)
        if a.spec:
            argv += ["--spec", a.spec]
        if a.json:
            argv.append("--json")
        if not a.scores:
            argv.append("--forms")
        raise SystemExit(structure.main(argv))
    elif a.cmd == "llm-check":
        from . import llm
        cfg = llm.load_config(a.config)
        if not cfg.entries:
            print("没有读到任何密钥。配置路径：~/.scoreir/keys.json 或 SCOREIR_LLM_KEYS")
            raise SystemExit(2)
        print(f"逐把体检 {len(cfg.entries)} 个 API（串行、每把只试一次，避免触发网关惩罚）")
        client = llm.Client(cfg, timeout=a.timeout)
        rows = client.probe(pause=0.4 if len(cfg.entries) > 1 else 0)
        mark = {"ok": "可用", "invalid": "密钥无效", "rate-limited": "被限流",
                "no-such-endpoint": "地址不对", "not-json": "不是 API（返回网页）",
                "empty": "空回复", "unreachable": "连不上", "http-error": "HTTP 错误"}
        for r in rows:
            status = r.get("status") if r.get("status") is not None else "—"
            print(f"  {r['id']:5s} {r['key']:14s} {r['host']:26s} "
                  f"{mark.get(r['verdict'], r['verdict']):14s} {str(status):4s} "
                  f"{r['ms']:5d}ms  {r['note'][:60]}")
        good = [r for r in rows if r["verdict"] == "ok"]
        print(f"\n可用 {len(good)}/{len(rows)} 把")
        if not good:
            print("没有一把能通。先核对地址是否带 /v1、密钥是否已过期或被吊销 —— "
                  "清一色的「密钥无效」通常不是 key 坏了，而是请求发到了错的网关。")
        raise SystemExit(0 if good else 1)
    elif a.cmd == "demo":
        print("A — 无损双向编解码")
        for path in sorted((ROOT / "corpus" / "scores").glob("*/*.txt")):
            rep = engine.roundtrip(path.read_text(encoding="utf-8"), path.parent.name, reg)
            print(f"  {path.parent.name:12s} {path.name:16s} ok={rep['ok']} structured={rep['structuredNodes']:2d} fallback={rep['fallbackNodes']}")
        print("B — AI 语料桥接")
        print(" ", json.dumps(bridge.build_corpus(ROOT, reg), ensure_ascii=False))
        print("C — 统一乐谱图片输出")
        guard = AIResponseGuard(ROOT / "artifacts" / "rendered_scores")
        for path in sorted((ROOT / "corpus" / "ir").glob("*.json")):
            res = guard.render_image_payload(
                json.loads(path.read_text(encoding="utf-8")), fmt="svg", filename_stem=path.stem)
            print(f"  {res['rule_id']:12s} {path.stem:26s} {res['format']:3s} measures={res['measures']:2d} title={res['title']}")


if __name__ == "__main__":
    main()
