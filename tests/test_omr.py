"""入口层：MusicXML 解析、字面化、批量导入门禁。"""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from scoreir import engine
from scoreir.omr import backends, ingest, musicxml

ROOT = Path(__file__).resolve().parents[1]
REG = engine.RuleRegistry(ROOT / "rules")

GOOD = """<?xml version="1.0"?><score-partwise version="4.0">
<work><work-title>门禁测试</work-title></work>
<part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
<part id="P1">
<measure number="1"><attributes><divisions>2</divisions>
<key><fifths>0</fifths><mode>major</mode></key>
<time><beats>3</beats><beat-type>4</beat-type></time></attributes>
<note><pitch><step>C</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice></note>
<note><chord/><pitch><step>E</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice></note>
<note><chord/><pitch><step>G</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice></note>
<note><rest/><duration>2</duration><voice>1</voice></note>
<note><pitch><step>F</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice></note>
<backup><duration>6</duration></backup>
<note><pitch><step>C</step><octave>3</octave></pitch><duration>6</duration><voice>2</voice><staff>2</staff></note>
</measure></part></score-partwise>"""

SINGLE = """<?xml version="1.0"?><score-partwise version="4.0">
<work><work-title>单声部</work-title></work>
<part-list><score-part id="P1"><part-name>Voice</part-name></score-part></part-list>
<part id="P1"><measure number="1"><attributes><divisions>1</divisions>
<key><fifths>-3</fifths><mode>minor</mode></key>
<time><beats>4</beats><beat-type>4</beat-type></time></attributes>
<note><pitch><step>D</step><alter>1</alter><octave>5</octave></pitch><duration>1</duration><voice>1</voice></note>
<note><pitch><step>E</step><octave>5</octave></pitch><duration>3</duration><voice>1</voice><dot/></note>
</measure></part></score-partwise>"""


class ParseTest(unittest.TestCase):
    def test_chord_and_rest_and_staff(self) -> None:
        doc = musicxml.parse(GOOD)
        self.assertEqual(doc.title, "门禁测试")
        self.assertEqual(doc.time, "3/4")
        self.assertEqual(doc.key, "C major")
        measure = doc.parts[0].measures[0]
        self.assertIn("rh", measure)
        self.assertIn("lh", measure)
        self.assertEqual(measure["rh"][0].pitches, ["C5", "E5", "G5"])
        self.assertTrue(measure["rh"][1].is_rest)
        self.assertEqual(measure["lh"][0].pitches, ["C3"])

    def test_alter_and_flat_key(self) -> None:
        doc = musicxml.parse(SINGLE)
        self.assertEqual(doc.key, "C minor")
        first = doc.parts[0].measures[0]["rh"][0]
        self.assertEqual(first.pitches, ["D#5"])

    def test_duration_is_authoritative_over_type(self) -> None:
        # 附点二分：divisions=1 时 duration=3，即 3 拍
        doc = musicxml.parse(SINGLE)
        second = doc.parts[0].measures[0]["rh"][1]
        self.assertEqual(second.dur, 3)

    def test_single_voice_uses_cmn(self) -> None:
        text, doc = musicxml.convert(SINGLE)
        self.assertNotIn("# voice:", text, "单声部不应输出声部段")
        self.assertNotIn("# voices:", text)


class ToTextTest(unittest.TestCase):
    def test_text_roundtrips_losslessly(self) -> None:
        text, _ = musicxml.convert(GOOD)
        rep = engine.roundtrip(text, "piano", REG)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["fallbackNodes"], 0, "休止符必须结构化，不能落字面保低层")
        self.assertIn("R d=", text)

    def test_rest_node_type_in_ir(self) -> None:
        text, _ = musicxml.convert(GOOD)
        bundle = engine.compile_score(text, "piano", REG)
        types = {n.type for n in bundle.nodes}
        self.assertIn("rest", types)
        rest = next(n for n in bundle.nodes if n.type == "rest")
        self.assertEqual(rest.analysis["d"], "1/4")

    def test_mxl_archive_is_unpacked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mxl = Path(tmp) / "score.mxl"
            with zipfile.ZipFile(mxl, "w") as zf:
                zf.writestr("META-INF/container.xml", "<container/>")
                zf.writestr("score.xml", GOOD)
            out = backends._unmxl(mxl)
            self.assertEqual(musicxml.parse(out).title, "门禁测试")


class IngestGateTest(unittest.TestCase):
    def _run(self, xml_text: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            (src / "piece.musicxml").write_text(xml_text, encoding="utf-8")
            root = Path(tmp) / "root"
            report = ingest.ingest(ingest.collect([str(src)]), root, REG, write=True)
            report["_scores"] = sorted(str(p.relative_to(root))
                                       for p in (root / "corpus" / "scores").rglob("*.txt"))
            report["_quarantine"] = sorted(str(p.relative_to(root))
                                           for p in (root / "corpus" / "quarantine").rglob("*.txt"))
            return report

    def test_good_score_is_ingested(self) -> None:
        report = self._run(GOOD)
        self.assertEqual(report["passed"], 1)
        self.assertTrue(any("scores" in p for p in report["_scores"]))

    def test_overflowing_bar_is_quarantined(self) -> None:
        broken = GOOD.replace(
            '<note><rest/><duration>2</duration><voice>1</voice></note>',
            '<note><rest/><duration>2</duration><voice>1</voice></note>'
            '<note><pitch><step>A</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice></note>')
        report = self._run(broken)
        self.assertEqual(report["passed"], 0)
        item = report["items"][0]
        self.assertTrue(any("超过拍号" in e for e in item["errors"]), item["errors"])
        self.assertTrue(item["dest"].startswith("corpus/quarantine")
                        or item["dest"].startswith("corpus\\quarantine"))

    def test_dry_run_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "piece.musicxml"
            src.write_text(GOOD, encoding="utf-8")
            root = Path(tmp) / "root"
            report = ingest.ingest([src], root, REG, write=False)
            self.assertEqual(report["passed"], 1)
            self.assertFalse((root / "corpus" / "scores").exists())


class BackendRegistryTest(unittest.TestCase):
    def test_file_backend_always_available(self) -> None:
        self.assertTrue(backends.get_backend("file").available())

    def test_unknown_backend_raises(self) -> None:
        with self.assertRaises(KeyError):
            backends.get_backend("nope")

    def test_file_backend_rejects_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "a.png"
            img.write_bytes(b"\x89PNG")
            with self.assertRaises(RuntimeError):
                backends.get_backend("file").transcribe(img, Path(tmp))


if __name__ == "__main__":
    unittest.main()
