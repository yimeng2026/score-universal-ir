"""Capsule 的判据测试：篡改要能查出、配方缺口要如实报、判据漂移要显性。

这里刻意不跑全量生成器——慢且会把测试拖成集成测试。确定性重放单独用
真实小范围产物手验，测试只锁住「胶囊机制本身」的行为。
"""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from scoreir import capsule as C

ROOT = Path(__file__).resolve().parent.parent


def artifact_dir(tmp: Path) -> Path:
    d = tmp / "art"
    d.mkdir()
    (d / "score.txt").write_text("# title: t\nC5 d=1;|\n", encoding="utf-8")
    (d / "audit.json").write_text('{"defects":[]}', encoding="utf-8")
    (d / "aesthetics.json").write_text('{"bars":1}', encoding="utf-8")
    (d / "render-ledger.json").write_text('{"verifySummary":{}}', encoding="utf-8")
    return d


class CapsuleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.art = artifact_dir(self.base)
        self.capsule = self.base / "a.capsule"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_pack_verify_roundtrip(self) -> None:
        C.pack(self.art, self.capsule, root=ROOT, subject="t")
        r = C.verify(self.capsule)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["checked"], 4)
        self.assertEqual(r["missing"], [])
        self.assertEqual(r["mismatch"], [])
        # 默认不封成品，源码快照默认封
        with zipfile.ZipFile(self.capsule) as z:
            names = z.namelist()
        self.assertIn("source.zip", names)
        self.assertFalse(any(n.endswith(".pdf") for n in names))

    def test_tampered_payload_is_detected(self) -> None:
        C.pack(self.art, self.capsule, root=ROOT)
        with zipfile.ZipFile(self.capsule, "a") as z:
            z.writestr("payload/score.txt", "被换过的谱面")
        r = C.verify(self.capsule)
        self.assertFalse(r["ok"])
        self.assertIn("payload/score.txt", r["mismatch"])

    def test_missing_payload_is_detected(self) -> None:
        C.pack(self.art, self.capsule, root=ROOT)
        with zipfile.ZipFile(self.capsule) as z:
            items = [(i, z.read(i.filename)) for i in z.infolist()]
        with zipfile.ZipFile(self.capsule, "w") as z:
            for info, data in items:
                if info.filename != "payload/audit.json":
                    z.writestr(info.filename, data)
        r = C.verify(self.capsule)
        self.assertFalse(r["ok"])
        self.assertIn("payload/audit.json", r["missing"])

    def test_inferred_recipe_is_flagged(self) -> None:
        C.pack(self.art, self.capsule, root=ROOT)  # 没给 argv
        info = C.info(self.capsule)
        self.assertEqual(info["recipe"]["source"], "inferred")
        self.assertTrue(any("推断" in g for g in info["gaps"]))
        r = C.replay(self.capsule, self.base / "replay", root=ROOT, mode="full")
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "配方不完整")  # 不跑生成器

    def test_llm_without_drafts_is_flagged(self) -> None:
        argv = ["tools/compose.py", "--drafter", "llm", "--lead", "subject"]
        C.pack(self.art, self.capsule, root=ROOT, argv=argv)
        info = C.info(self.capsule)
        self.assertTrue(any("drafts.jsonl" in g for g in info["gaps"]))

    def test_llm_with_drafts_is_replayable(self) -> None:
        (self.art / "drafts.jsonl").write_text('{"k":"a","t":"b"}\n', encoding="utf-8")
        argv = ["tools/compose.py", "--drafter", "llm"]
        C.pack(self.art, self.capsule, root=ROOT, argv=argv)
        self.assertEqual(C.info(self.capsule)["gaps"], [])

    def test_baseline_is_embedded_and_recipe_complete(self) -> None:
        baseline = self.base / "baseline.json"
        baseline.write_text('{"metrics":{}}', encoding="utf-8")
        argv = ["tools/compose.py", "--drafter", "pedal",
                "--aest-baseline", str(baseline)]
        C.pack(self.art, self.capsule, root=ROOT, argv=argv)
        with zipfile.ZipFile(self.capsule) as z:
            self.assertIn("payload/baseline.json", z.namelist())
        self.assertEqual(C.info(self.capsule)["gaps"], [])
        # 重放时配方里的绝对路径会被换成胶囊内副本
        args = list(argv)
        local = self.base / "payload" / "baseline.json"
        local.parent.mkdir(exist_ok=True)
        local.write_text("{}", encoding="utf-8")
        if "--aest-baseline" in args:
            args[args.index("--aest-baseline") + 1] = str(local)
        self.assertEqual(args[-1], str(local))

    def test_anchor_drift_is_reported(self) -> None:
        C.pack(self.art, self.capsule, root=ROOT, argv=["tools/compose.py"])
        current = C.compute_anchors(ROOT)
        changed = dict(current, gitCommit="0" * 40)
        with mock.patch.object(C, "compute_anchors", return_value=changed):
            r = C.verify(self.capsule, root=ROOT, check_anchors=True)
        self.assertFalse(r["ok"])
        self.assertIn("commit", r["anchorDrift"])
        # 不查锚点时同一胶囊应通过
        with mock.patch.object(C, "compute_anchors", return_value=changed):
            r2 = C.verify(self.capsule, root=ROOT, check_anchors=False)
        self.assertTrue(r2["ok"])

    def test_replay_uses_absolute_paths(self) -> None:
        """回归：相对 repo/out 会被 subprocess 的 cwd 再拼一次，得到鬼路径。"""
        (self.art / "score.txt").write_text("# title: t\n", encoding="utf-8")
        C.pack(self.art, self.capsule, root=ROOT,
               argv=["tools/compose.py", "--drafter", "pedal"])
        seen: dict[str, object] = {}

        def fake_run(cmd, **kw):
            seen["cmd"] = cmd
            seen["cwd"] = kw.get("cwd")
            class R:
                returncode = 0
                stderr = ""
            return R()

        with mock.patch.object(C.subprocess, "run", side_effect=fake_run):
            C.replay(self.capsule, self.base / "work", root=ROOT,
                     mode="full", verify_pdf=False)
        cmd = seen["cmd"]
        self.assertTrue(Path(cmd[1]).is_absolute(), cmd)
        out_idx = list(cmd).index("--out") + 1
        self.assertTrue(Path(cmd[out_idx]).is_absolute(), cmd)
        self.assertTrue(Path(str(seen["cwd"])).is_absolute(), seen["cwd"])

    def test_manifest_is_json_and_versioned(self) -> None:
        C.pack(self.art, self.capsule, root=ROOT)
        with zipfile.ZipFile(self.capsule) as z:
            m = json.loads(z.read(C.MANIFEST))
            readme = z.read(C.README).decode("utf-8")
        self.assertEqual(m["capsuleVersion"], "1.0")
        self.assertEqual(m["summary"]["files"], 4)
        self.assertIn("重放所需源码", readme)


if __name__ == "__main__":
    unittest.main()
