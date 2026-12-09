"""Comprehensive tests for Subsystem C: Unified Score Image Renderer & AI Guard."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scoreir import (
    IMAGE_ONLY_SYSTEM_PROMPT,
    NOTATION_PROFILES,
    AIResponseGuard,
    UnifiedScoreRenderer,
    ai_image_tools,
    build_render_model,
)
from scoreir.renderer import HAS_PIL

ROOT = Path(__file__).resolve().parent.parent


def _sample_bundle(rule_id: str) -> dict:
    samples = {
        "cmn": {
            "irVersion": "2.0.0",
            "profile": "cmn",
            "rule": {"id": "cmn", "version": "1.0.0"},
            "sources": [],
            "metadata": {
                "title": "小星星主题变奏 (CMN)",
                "composer": "W. A. Mozart",
                "key": "C Major",
                "time": "4/4",
                "tempo": "♩=100",
                "clef": "Treble",
            },
            "nodes": [
                {"id": "n1", "type": "note", "surface": "C4", "analysis": {"pitch": "C4", "duration": "q", "dynamic": "mf"}},
                {"id": "n2", "type": "note", "surface": "C4", "analysis": {"pitch": "C4", "duration": "q"}},
                {"id": "n3", "type": "note", "surface": "G4", "analysis": {"pitch": "G4", "duration": "q"}},
                {"id": "n4", "type": "note", "surface": "G4", "analysis": {"pitch": "G4", "duration": "q"}},
                {"id": "b1", "type": "bar", "surface": "|", "analysis": {}},
                {"id": "n5", "type": "note", "surface": "A4", "analysis": {"pitch": "A4", "duration": "q"}},
                {"id": "n6", "type": "note", "surface": "A4", "analysis": {"pitch": "A4", "duration": "q"}},
                {"id": "n7", "type": "note", "surface": "G4", "analysis": {"pitch": "G4", "duration": "h"}},
                {"id": "b2", "type": "bar", "surface": "|", "analysis": {}},
            ],
        },
        "jianpu": {
            "irVersion": "2.0.0",
            "profile": "jianpu",
            "rule": {"id": "jianpu", "version": "1.0.0"},
            "sources": [],
            "metadata": {
                "title": "茉莉花 (简谱)",
                "composer": "中国民歌",
                "key": "1=C",
                "time": "4/4",
                "tempo": "♩=84",
            },
            "nodes": [
                {"id": "j1", "type": "note", "surface": "3", "analysis": {"degree": "3", "octave": 0, "duration": "q", "lyric": "好"}},
                {"id": "j2", "type": "note", "surface": "3", "analysis": {"degree": "3", "octave": 0, "duration": "e", "lyric": "一"}},
                {"id": "j3", "type": "note", "surface": "5", "analysis": {"degree": "5", "octave": 0, "duration": "e", "lyric": "朵"}},
                {"id": "j4", "type": "note", "surface": "6", "analysis": {"degree": "6", "octave": 0, "duration": "e", "lyric": "美"}},
                {"id": "j5", "type": "note", "surface": "1'", "analysis": {"degree": "1", "octave": 1, "duration": "e", "lyric": "丽"}},
                {"id": "b1", "type": "bar", "surface": "|", "analysis": {}},
                {"id": "j6", "type": "note", "surface": "6", "analysis": {"degree": "6", "octave": 0, "duration": "h", "lyric": "花"}},
                {"id": "b2", "type": "bar", "surface": "|", "analysis": {}},
            ],
        },
        "tab": {
            "irVersion": "2.0.0",
            "profile": "tab",
            "rule": {"id": "tab", "version": "1.0.0"},
            "sources": [],
            "metadata": {
                "title": "Fingerstyle Etude No. 1",
                "tuning": "E A D G B E",
                "time": "4/4",
                "tempo": "♩=92",
            },
            "nodes": [
                {"id": "t1", "type": "note", "surface": "s6f0", "analysis": {"string": 6, "fret": 0, "duration": "q"}},
                {"id": "t2", "type": "note", "surface": "s4f2", "analysis": {"string": 4, "fret": 2, "duration": "e", "technique": "h"}},
                {"id": "t3", "type": "note", "surface": "s3f0", "analysis": {"string": 3, "fret": 0, "duration": "e"}},
                {"id": "t4", "type": "note", "surface": "s2f1", "analysis": {"string": 2, "fret": 1, "duration": "q"}},
                {"id": "b1", "type": "bar", "surface": "|", "analysis": {}},
            ],
        },
        "jianzipu": {
            "irVersion": "2.0.0",
            "profile": "jianzipu",
            "rule": {"id": "jianzipu", "version": "1.0.0"},
            "sources": [],
            "metadata": {
                "title": "仙翁操 (古琴减字谱)",
                "tuning": "正调 (C D F G A c d)",
                "mode": "宫音",
            },
            "nodes": [
                {"id": "g1", "type": "gesture", "surface": "散挑七", "analysis": {"leftFinger": "散", "hui": "", "technique": "挑", "string": "七"}},
                {"id": "g2", "type": "gesture", "surface": "大九勾六", "analysis": {"leftFinger": "大", "hui": "九", "technique": "勾", "string": "六"}},
                {"id": "g3", "type": "gesture", "surface": "名十抹五", "analysis": {"leftFinger": "名", "hui": "十", "technique": "抹", "string": "五"}},
                {"id": "b1", "type": "bar", "surface": "|", "analysis": {}},
            ],
        },
    }
    if rule_id in samples:
        return samples[rule_id]
    return {
        "irVersion": "2.0.0",
        "profile": rule_id,
        "rule": {"id": rule_id, "version": "1.0.0"},
        "sources": [],
        "metadata": {"title": f"Sample ({rule_id})", "tempo": "♩=90"},
        "nodes": [
            {"id": "e1", "type": "note", "surface": "上", "analysis": {"syllable": "上", "duration": "q"}},
            {"id": "e2", "type": "note", "surface": "尺", "analysis": {"syllable": "尺", "duration": "q"}},
            {"id": "b1", "type": "bar", "surface": "|", "analysis": {}},
        ],
    }


class TestUnifiedRenderer(unittest.TestCase):
    def test_all_10_profiles_render_svg_and_png(self):
        renderer = UnifiedScoreRenderer()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for rule_id in NOTATION_PROFILES:
                bundle = _sample_bundle(rule_id)
                svg = renderer.render_svg(bundle, tmp_path / f"{rule_id}.svg")
                self.assertIn("<svg", svg)
                self.assertIn("<metadata><scoreir", svg)

                if HAS_PIL:
                    import shutil
                    has_rasterizer = any(
                        shutil.which(x) for x in ("inkscape", "rsvg-convert", "convert", "magick")
                    )
                    kind = build_render_model(bundle).profile.renderer_kind
                    if kind == "grand" and not has_rasterizer:
                        continue
                    png_path = renderer.render_png(bundle, tmp_path / f"{rule_id}.png")
                    self.assertTrue(png_path.exists())
                    self.assertGreater(png_path.stat().st_size, 2000)

    def test_debug_fields_stripped_from_render_model(self):
        bundle = _sample_bundle("cmn")
        bundle["nodes"].append(
            {"id": "hdr", "type": "header", "surface": "", "analysis": {"_line": 99, "sha256": "deadbeef", "key": "G Major"}}
        )
        model = build_render_model(bundle)
        joined = " ".join(model.metadata_chips)
        self.assertNotIn("_line", joined)
        self.assertNotIn("deadbeef", joined)

    def test_ai_guard_blocks_raw_ir_and_auto_recovers(self):
        with tempfile.TemporaryDirectory() as tmp:
            guard = AIResponseGuard(output_dir=tmp)
            leaked = '{"irVersion": "2.0.0", "nodes": []}'
            check = guard.validate_text_response(leaked)
            self.assertFalse(check.valid)

            bundle = _sample_bundle("jianpu")
            recovered = guard.enforce_or_recover(json.dumps(bundle), fmt="png")
            self.assertEqual(recovered["type"], "image")
            self.assertTrue(Path(recovered["file_path"]).exists())
            self.assertIn(recovered["mime_type"], ("image/png", "image/svg+xml"))

    def test_system_prompt_and_tools(self):
        self.assertIn("仅输出乐谱图片", IMAGE_ONLY_SYSTEM_PROMPT)
        tools = ai_image_tools()
        names = [t["function"]["name"] for t in tools]
        self.assertIn("scoreir_render_score_image", names)
        self.assertIn("scoreir_translate_and_render", names)

    def test_legacy_key_value_headers_are_understood(self):
        """Real corpora use {type: header, analysis: {key, value}} — not flat metadata."""
        bundle = {
            "irVersion": "2.0.0",
            "profile": "jianzipu",
            "rule": {"id": "jianzipu", "version": "1.0.0"},
            "sources": [],
            "metadata": {"title": "xianweng", "lineCount": 9},
            "nodes": [
                {"id": "m1", "type": "header", "system": "meta", "surface": "# title: 仙翁操片段", "analysis": {"key": "title", "value": "仙翁操片段"}},
                {"id": "m2", "type": "header", "system": "meta", "surface": "^tuning=正调", "analysis": {"key": "tuning", "value": "正调"}},
                {"id": "g1", "type": "gesture", "surface": "大九勾四", "analysis": {"leftFinger": "大", "hui": "九", "technique": "勾", "string": "四"}},
            ],
        }
        model = build_render_model(bundle)
        self.assertEqual(model.title, "仙翁操片段")
        self.assertTrue(any("定弦" in c for c in model.metadata_chips))

    def test_barlineless_corpus_is_regrouped_into_measures(self):
        bundle = {
            "irVersion": "2.0.0",
            "profile": "jianzipu",
            "rule": {"id": "jianzipu", "version": "1.0.0"},
            "sources": [],
            "metadata": {"title": "无小节线测试"},
            "nodes": [
                {"id": f"g{i}", "type": "gesture", "surface": "大九勾四",
                 "analysis": {"leftFinger": "大", "hui": "九", "technique": "勾", "string": "四"}}
                for i in range(9)
            ],
        }
        model = build_render_model(bundle)
        self.assertGreater(len(model.measures), 1)

    def test_rule_render_block_overrides_profile(self):
        bundle = _sample_bundle("gongche")
        bundle["rule"]["render"] = {
            "rendererKind": "graphic",
            "badgeLabel": "CUSTOM · 自定义谱",
            "requiredHeaderFields": ["title"],
            "requiredEventFields": ["shape"],
        }
        model = build_render_model(bundle)
        self.assertEqual(model.profile.renderer_kind, "graphic")
        self.assertEqual(model.profile.badge_label, "CUSTOM · 自定义谱")

    def test_real_corpus_bundles_render_without_losing_title(self):
        ir_dir = ROOT / "corpus" / "ir"
        if not ir_dir.exists():
            self.skipTest("corpus/ir not built yet")
        renderer = UnifiedScoreRenderer()
        with tempfile.TemporaryDirectory() as tmp:
            for path in sorted(ir_dir.glob("*.json")):
                bundle = json.loads(path.read_text(encoding="utf-8"))
                model = build_render_model(bundle)
                self.assertTrue(model.title and model.title != "Untitled Score", f"{path.name} lost title")
                self.assertGreaterEqual(len(model.measures), 1)
                svg = renderer.render_svg(bundle)
                self.assertIn("<svg", svg)


if __name__ == "__main__":
    unittest.main()
