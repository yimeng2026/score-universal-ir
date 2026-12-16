# -*- coding: utf-8 -*-
"""合规乐评试点管线的纯函数测试。

覆盖：双语弱标注、标题掩码、维基评价章节切分/清洗、manifest 校验与去正文、
rubric 锚点一致性、提交的 manifest 范围。sklearn 相关测试在缺依赖时 skip，
保证仓库 CI（只装 requirements*.txt）也能收集通过。
"""
from __future__ import annotations

import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.reviews import labels as L  # noqa: E402
from tools.reviews import collect_wikipedia as CW  # noqa: E402
from tools.reviews import build_manifest as BM  # noqa: E402
from tools.reviews import render_docs as RD  # noqa: E402
from tools.reviews.common import (  # noqa: E402
    review_id, sha256_text, RUBRIC_PATH, SOURCES_PATH, MANIFEST_CSV,
)


def make_record(**over):
    excerpt = over.pop("excerpt", "柔和的钢琴旋律与弦乐层次，非常好听。")
    rec = {
        "review_id": review_id("wikipedia-zh", "unit", "1"),
        "source": "wikipedia-zh",
        "url": "https://zh.wikipedia.org/wiki/Unit_Album",
        "license": "CC-BY-SA-4.0",
        "retrieved_at": "2026-12-16T10:00:00Z",
        "artist": "某位歌手",
        "album": "Unit Album",
        "aspect": ["melody", "orchestration"],
        "polarity": "positive",
        "excerpt": excerpt,
        "excerpt_sha256": sha256_text(excerpt),
        "language": "zh",
        "source_item_id": "123#评价-0",
        "label_method": "weak-rule-v1",
    }
    rec.update(over)
    return rec


class TestAspectLabeling(unittest.TestCase):
    def test_zh_melody_and_orchestration(self):
        aspects = L.map_aspects("柔和的钢琴旋律与弦乐层次非常优美")
        self.assertIn("melody", aspects)
        self.assertIn("orchestration", aspects)

    def test_en_melody_orch_rhythm(self):
        aspects = L.map_aspects(
            "a mellow piano melody with a brass section and a steady beat")
        self.assertIn("melody", aspects)
        self.assertIn("orchestration", aspects)
        self.assertIn("rhythm", aspects)

    def test_en_timbre(self):
        aspects = L.map_aspects("harsh distorted guitar timbre throughout")
        self.assertIn("timbre", aspects)

    def test_emotion_word_is_not_negative_polarity(self):
        # 悲伤情绪词归 emotion，但描述悲伤音乐可以是中性/正面评价
        label, trace = L.polarity("a sad and haunting melody")
        self.assertIn("emotion", L.map_aspects("a sad and haunting melody"))
        self.assertEqual(label, "neutral", trace)

    def test_negation_flips_bad_to_positive_en(self):
        label, trace = L.polarity("not a bad album at all")
        self.assertEqual(label, "positive", trace)
        self.assertTrue(any("bad" in f for f in trace["flipped"]))

    def test_zh_negation_flips_negative_term(self):
        label, trace = L.polarity("这张专辑的旋律並不乏味")
        self.assertEqual(label, "positive", trace)

    def test_work_title_masked(self):
        title = "《經典饒舌爭霸戰》是一張專輯"
        self.assertIn("vocals", L.map_aspects(title))  # 未掩码确实误中
        masked = L.mask_work_titles(title)
        self.assertNotIn("《", masked)
        self.assertEqual(L.label_text(title)["aspect"], [])


class TestWikipediaExtraction(unittest.TestCase):
    FIXTURE = (
        "测试专辑\n"
        "《测试专辑》是歌手甲在2020年发行的专辑。\n"
        "评价\n"
        "乐评人认为该专辑的旋律优美，弦乐与铜管的配器层次丰富，"
        "人声演唱也极具感染力。[1]\n"
        "奖项\n"
        "该专辑获得了某个不存在的虚构奖项。\n"
    )

    def test_find_reception_boundary(self):
        blocks = CW.find_reception_blocks(self.FIXTURE)
        self.assertEqual(len(blocks), 1)
        self.assertIn("评价", blocks[0]["heading"])
        self.assertIn("旋律", blocks[0]["body"])
        self.assertNotIn("奖项", blocks[0]["body"])

    def test_split_and_clean(self):
        blocks = CW.find_reception_blocks(self.FIXTURE)
        sents = CW.split_sentences(blocks[0]["body"], "zh")
        self.assertTrue(sents)
        for s in sents:
            self.assertNotIn("[1]", s)
            self.assertFalse(s.startswith(("「", "『", "“", '"')))

    def test_clean_strips_edge_quotes_and_citations(self):
        out = CW.clean_sentence("「旋律优美[1] 。」")
        self.assertNotIn("[1]", out)
        self.assertFalse(out.startswith(("「", "『", "“", '"')))
        self.assertFalse(out.endswith(("」", "’", "”", '"')))
        self.assertIn("旋律优美", out)

    def test_looks_like_music_article(self):
        self.assertTrue(CW.looks_like_music_article(
            "测试专辑", "这是一张2020年发行的音乐专辑，由歌手甲演唱。"))


class TestManifestValidation(unittest.TestCase):
    def test_valid_record_passes(self):
        self.assertEqual(BM.validate_record(make_record()), [])

    def test_bad_enum_and_sha(self):
        bad = make_record(polarity="ecstatic", excerpt_sha256="a" * 64)
        errs = BM.validate_record(bad)
        self.assertTrue(any("polarity" in e for e in errs))
        self.assertTrue(any("sha256" in e for e in errs))

    def test_missing_field(self):
        rec = make_record()
        del rec["url"]
        self.assertTrue(any("url" in e for e in BM.validate_record(rec)))

    def test_merge_and_manifest_rows_exclude_body(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "norm.jsonl"
            r1 = make_record(review_id=review_id("wikipedia-zh", "u", "1"))
            r2 = make_record(
                review_id=review_id("musiccaps", "u", "2"),
                source="musiccaps", language="en",
                url="https://hf-mirror.com/datasets/google/MusicCaps",
                excerpt="mellow piano melody and soft vocals",
                aspect=["melody", "vocals"], polarity="neutral",
                artist=None, album=None)
            r2["excerpt_sha256"] = sha256_text(r2["excerpt"])
            p.write_text(
                json.dumps(r1, ensure_ascii=False) + "\n"
                + json.dumps(r2, ensure_ascii=False) + "\n",
                encoding="utf-8")
            records, errors = BM.merge_inputs([p])
            self.assertEqual(errors, [])
            self.assertEqual(len(records), 2)
            rows = BM.records_to_manifest_rows(records)
            self.assertEqual(len(rows), 2)
            self.assertEqual(set(rows[0]) & {"excerpt", "text", "body"}, set())
            self.assertIn("excerpt_sha256", rows[0])
            self.assertIn("excerpt_chars", rows[0])
            self.assertEqual(rows[1]["aspect"], "melody;vocals")


class TestCommittedArtifacts(unittest.TestCase):
    def test_rubric_anchors_valid(self):
        rubric = json.loads(RUBRIC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(rubric["aspects"]), 8)
        warnings = RD.validate_rubric(rubric)
        self.assertEqual(warnings, [])

    def test_sources_registry_complete(self):
        doc = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
        ids = {s["id"] for s in doc["sources"]}
        self.assertIn("musiccaps", ids)
        self.assertIn("wikipedia-zh", ids)
        accepted = [s for s in doc["sources"] if s.get("included_in_pilot")]
        self.assertEqual({s["id"] for s in accepted},
                         {"musiccaps", "wikipedia-zh"})
        for s in accepted:
            self.assertTrue(s["license"]["spdx"])
            self.assertTrue(s["license"].get("attribution"))

    @unittest.skipUnless(MANIFEST_CSV.exists(), "manifest 尚未生成")
    def test_committed_manifest_scope_and_header(self):
        with MANIFEST_CSV.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            self.assertEqual(reader.fieldnames, BM.MANIFEST_FIELDS)
            rows = list(reader)
        self.assertGreaterEqual(len(rows), 2000)
        self.assertLessEqual(len(rows), 3000)
        # 去正文：任何单元格都不应出现长摘录（manifest 只存哈希与字符数）
        for r in rows[:50]:
            self.assertEqual(len(r["excerpt_sha256"]), 64)
            self.assertNotIn("excerpt", r)
            for v in r.values():
                self.assertLess(len(v), 2000)

    def test_schema_is_valid_json(self):
        schema = json.loads(
            (ROOT / "reviews" / "schema" / "review.schema.json").read_text("utf-8"))
        self.assertIn("properties", schema)
        self.assertEqual(
            set(schema["properties"]["aspect"]["items"]["enum"]),
            {"melody", "harmony", "rhythm", "orchestration",
             "mixing", "timbre", "emotion", "vocals"})


class TestBaselineSmoke(unittest.TestCase):
    def test_head_fit_predict_tiny(self):
        try:
            import sklearn  # noqa: F401
            import numpy as np
        except ImportError:
            self.skipTest("scikit-learn 未安装（CI 无该依赖时允许跳过）")
        from tools.reviews.train_baseline import build_head
        texts = ["soft piano melody", "brass and strings orchestration",
                 "heavy drum beat groove", "warm distorted guitar timbre"] * 4
        y = np.array([[1, 0, 0, 0, 0, 0, 0, 0],
                      [0, 0, 0, 1, 0, 0, 0, 0],
                      [0, 0, 1, 0, 0, 0, 0, 0],
                      [0, 0, 0, 0, 0, 1, 0, 0]] * 4)
        for lang in ("en", "zh"):
            vec, C, _ = build_head(lang)
            from sklearn.multiclass import OneVsRestClassifier
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import Pipeline
            pipe = Pipeline([
                ("feat", vec),
                ("clf", OneVsRestClassifier(LogisticRegression(
                    C=C, solver="liblinear", max_iter=500))),
            ])
            pipe.fit(texts, y)
            pred = pipe.predict(texts[:2])
            self.assertEqual(pred.shape, (2, 8))


if __name__ == "__main__":
    unittest.main(verbosity=2)
