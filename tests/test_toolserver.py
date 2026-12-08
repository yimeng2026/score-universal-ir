"""工具调用层：定义可被模型消费、执行结果不抛异常、改谱必须过验。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from scoreir import bridge
from scoreir.toolserver import ToolServer, tool_names, tool_schemas

ROOT = Path(__file__).resolve().parents[1]


class SchemaTest(unittest.TestCase):
    def test_function_calling_shape(self) -> None:
        for schema in tool_schemas():
            self.assertEqual(schema["type"], "function")
            fn = schema["function"]
            self.assertIn("name", fn)
            self.assertIn("description", fn)
            self.assertEqual(fn["parameters"]["type"], "object")

    def test_bridge_and_toolserver_share_one_definition(self) -> None:
        self.assertEqual([t["name"] for t in bridge.ai_tools()], tool_names())

    def test_every_tool_has_unique_name(self) -> None:
        self.assertEqual(len(tool_names()), len(set(tool_names())))


class ExecuteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ts = ToolServer(ROOT)
        cls.text = (ROOT / "corpus" / "scores" / "piano" / "december-rain-v2.txt").read_text(encoding="utf-8")

    def test_list_rules(self) -> None:
        res = self.ts.execute("scoreir_list_rules")
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(len(res["rules"]), 11)

    def test_compile_and_decompile(self) -> None:
        res = self.ts.execute("scoreir_compile_text", {"system": "piano", "text": self.text})
        self.assertTrue(res["ok"])
        back = self.ts.execute("scoreir_decompile", {"bundle": res["bundle"]})
        self.assertEqual(back["text"], self.text)

    def test_unknown_tool_does_not_raise(self) -> None:
        res = self.ts.execute("scoreir_nope", {})
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "arg")
        self.assertIn("hint", res)

    def test_missing_argument_reports_arg_stage(self) -> None:
        res = self.ts.execute("scoreir_compile_text", {"system": "piano"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "arg")

    def test_unknown_system_reports_compile_stage(self) -> None:
        res = self.ts.execute("scoreir_compile_text", {"system": "nope", "text": "# x\n"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "compile")

    def test_bad_bundle_type_is_contained(self) -> None:
        res = self.ts.execute("scoreir_validate", {"bundle": 42})
        self.assertFalse(res["ok"])
        self.assertIn("hint", res)

    def test_musicxml_import(self) -> None:
        xml = ("<score-partwise version='4.0'><part-list><score-part id='P1'/></part-list>"
               "<part id='P1'><measure number='1'><attributes><divisions>1</divisions>"
               "<time><beats>2</beats><beat-type>4</beat-type></time></attributes>"
               "<note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration>"
               "<voice>1</voice></note></measure></part></score-partwise>")
        res = self.ts.execute("scoreir_import_musicxml", {"musicxml": xml})
        self.assertTrue(res["ok"])
        self.assertEqual(res["system"], "cmn")
        self.assertIn("C4", res["text"])


class VerifyLoopTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ts = ToolServer(ROOT)
        cls.text = (ROOT / "corpus" / "scores" / "piano" / "december-rain-v2.txt").read_text(encoding="utf-8")

    def _overflowing(self) -> str:
        lines = self.text.splitlines()
        at = lines.index("# voice: rh") + 1
        return "\n".join(lines[:at] + ["A4 d=1/4"] + lines[at:]) + "\n"

    def test_overflowing_version_is_rejected(self) -> None:
        res = self.ts.edit_and_verify("piano", self._overflowing())
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "theory")
        self.assertIn("超过拍号", " ".join(res["errors"]))

    def test_valid_version_passes_with_receipt(self) -> None:
        res = self.ts.edit_and_verify("piano", self.text)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["sha256"]), 64)
        self.assertEqual(res["theory"]["key"]["tonic"], "A")

    def test_render_produces_file(self) -> None:
        res = self.ts.edit_and_verify("piano", self.text, render=True, fmt="svg")
        self.assertTrue(res["ok"])
        self.assertTrue(Path(res["image"]["file_path"]).exists())

    def test_receipts_differ_between_versions(self) -> None:
        a = self.ts.edit_and_verify("piano", self.text)
        b = self.ts.edit_and_verify("piano", self.text.replace("A4 d=1/8", "A4 d=1/4", 1))
        self.assertNotEqual(a.get("sha256"), b.get("sha256"))


class RunTest(unittest.TestCase):
    def test_run_consumes_openai_style_calls(self) -> None:
        ts = ToolServer(ROOT)
        calls = [
            {"id": "c1", "function": {"name": "scoreir_list_rules", "arguments": "{}"}},
            {"id": "c2", "function": {"name": "scoreir_nope", "arguments": "{}"}},
            {"id": "c3", "function": {"name": "scoreir_list_rules", "arguments": "{bad json"}},
        ]
        out = ts.run(calls)
        self.assertEqual([o["tool_call_id"] for o in out], ["c1", "c2", "c3"])
        self.assertTrue(out[0]["result"]["ok"])
        self.assertFalse(out[1]["result"]["ok"])
        self.assertEqual(out[2]["result"]["stage"], "arg")

    def test_results_are_json_serializable(self) -> None:
        ts = ToolServer(ROOT)
        res = ts.execute("scoreir_list_rules")
        json.dumps(res, ensure_ascii=False)


if __name__ == "__main__":
    unittest.main()
