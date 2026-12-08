"""CLI extension for rendering ScoreIR v2 bundles into unified sheet music images."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .ai_output_guard import AIResponseGuard


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scoreir-render",
        description="Render Score Universal IR v2 JSON bundles into unified PNG/SVG sheet music.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_render = sub.add_parser("render", help="Render a single IR JSON file to PNG/SVG")
    p_render.add_argument("input_json", help="Path to ScoreIR v2 JSON file")
    p_render.add_argument("-o", "--out-dir", default="rendered_scores", help="Output directory")
    p_render.add_argument("-f", "--format", choices=["png", "svg"], default="png")
    p_render.add_argument("--stem", default=None, help="Optional output filename stem")

    p_batch = sub.add_parser("render-batch", help="Render all IR JSON files in a directory")
    p_batch.add_argument("input_dir", help="Directory containing *.json IR bundles")
    p_batch.add_argument("-o", "--out-dir", default="rendered_scores", help="Output directory")
    p_batch.add_argument("-f", "--format", choices=["png", "svg"], default="png")

    args = parser.parse_args(argv)
    guard = AIResponseGuard(output_dir=args.out_dir)

    if args.cmd == "render":
        data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        res = guard.render_image_payload(data, fmt=args.format, filename_stem=args.stem)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "render-batch":
        results = []
        for p in sorted(Path(args.input_dir).glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            results.append(guard.render_image_payload(data, fmt=args.format, filename_stem=p.stem))
        print(json.dumps({"rendered": len(results), "items": results}, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
