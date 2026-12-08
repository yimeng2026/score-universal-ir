"""骨架 worker 适配器的测试。用假客户端，不联网。

钉的是两件容易出错的小事：代码围栏要剥掉（否则乐谱文本第一行是 ```，编译必失败），
任务里的拍号/小节数要真的进了提示（否则模型按默认 3/4 写，接缝校验才暴露，白烧一轮）。
"""

from __future__ import annotations

import unittest

from scoreir import workers


class FakeClient:
    def __init__(self, content: str):
        self.content = content
        self.calls: list[dict] = []

    def chat(self, messages, **kw):
        self.calls.append({"messages": messages, **kw})

        class R:
            pass
        r = R()
        r.content = self.content
        r.latency_ms = 12
        return r


TASK = {"section": "A", "bars": 4, "key": "D", "time": "4/4",
        "chords": ["D", "Bm", "G", "A"]}


class PromptTest(unittest.TestCase):
    def test_task_facts_reach_the_prompt(self) -> None:
        p = workers.build_prompt(TASK)
        for token in ("D", "4/4", "Bm", "A", 4):
            self.assertIn(str(token), p)
        self.assertIn("must" if False else "正好 4 个小节", p)
        self.assertIn("每小节 4 拍", p)

    def test_beats_follow_the_time_signature(self) -> None:
        self.assertEqual(workers._beats("6/8"), 6)
        self.assertEqual(workers._beats("3/4"), 3)
        self.assertEqual(workers._beats(""), 3)

    def test_missing_chords_falls_back_instead_of_crashing(self) -> None:
        p = workers.build_prompt({"bars": 2})
        self.assertIn("C", p)


class WorkerTest(unittest.TestCase):
    def test_code_fence_is_stripped(self) -> None:
        client = FakeClient("```\n# voice: rh\nD5 d=1/4 |\n```")
        out = workers.make_worker(client)(TASK)
        self.assertTrue(out.startswith("# voice: rh"), out)
        self.assertNotIn("```", out)

    def test_worker_passes_no_temperature_by_default(self) -> None:
        client = FakeClient("# voice: rh\nC5 d=1 |")
        workers.make_worker(client)(TASK)
        self.assertIsNone(client.calls[0]["temperature"])

    def test_output_ends_with_newline(self) -> None:
        client = FakeClient("# voice: rh\nC5 d=1 |")
        self.assertTrue(workers.make_worker(client)(TASK).endswith("\n"))


if __name__ == "__main__":
    unittest.main()
