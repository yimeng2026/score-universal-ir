"""密钥池与客户端的行为测试。全部离线：`_post` 被替换成假响应。

这些测试守的不是"能不能调通"，而是**失败时的行为**：
一把 401 的 key 会不会被反复选中、429 会不会退避、空回复会不会被当成成功、
明文 key 会不会出现在快照里。这四种错误在真实网络里都发生过，且都不会自己变好。
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from scoreir import llm

K1 = "sk-" + "a" * 48
K2 = "sk-" + "b" * 48


def http_error(code: int, body: str = '{"error":{"message":"x"}}') -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x/v1/chat/completions", code, "err", {},
                                  io.BytesIO(body.encode()))


def ok_body(content, model: str = "gpt-5.5") -> str:
    return json.dumps({"model": model, "choices": [{"message": {"content": content}}],
                       "usage": {"prompt_tokens": 10, "completion_tokens": 5,
                                 "total_tokens": 15}})


class PoolTest(unittest.TestCase):
    def test_pick_prefers_the_least_used(self) -> None:
        pool = llm.KeyPool([K1, K2])
        first = pool.pick()
        first.calls += 1
        self.assertIsNot(pool.pick(), first)

    def test_401_retires_the_key_for_good(self) -> None:
        pool = llm.KeyPool([K1, K2])
        slot = pool.pick()
        pool.mark(slot, False, 401, "Invalid token")
        self.assertTrue(slot.dead)
        # 退避与冷却都熬过去了，死 key 也不能回来
        slot.cooldown_until = 0
        self.assertIsNot(pool.pick(), slot)

    def test_429_cools_down_with_backoff(self) -> None:
        pool = llm.KeyPool([K1], cooldown_base=10)
        slot = pool.pick()
        pool.mark(slot, False, 429, "rate limited")
        first = slot.cooldown_until
        self.assertGreater(first, 0)
        pool.mark(slot, False, 429, "rate limited")     # 第二次退避更久
        self.assertGreater(slot.cooldown_until, first)

    def test_all_cooling_means_no_slot(self) -> None:
        pool = llm.KeyPool([K1])
        pool.mark(pool.pick(), False, 500, "boom")
        self.assertIsNone(pool.pick())

    def test_snapshot_never_contains_plaintext(self) -> None:
        pool = llm.KeyPool([K1, K2])
        blob = json.dumps(pool.snapshot(), ensure_ascii=False)
        self.assertNotIn(K1, blob)
        self.assertNotIn(K2, blob)
        self.assertNotIn(K1[6:20], blob)

    def test_slot_repr_never_contains_plaintext(self) -> None:
        self.assertNotIn(K1, repr(llm.KeyPool([K1]).pick()))


class ContentTest(unittest.TestCase):
    def test_plain_string(self) -> None:
        self.assertEqual(llm._content_text("{}"), "{}")

    def test_parts_array(self) -> None:
        # 推理模型 / 多模态网关会把 content 拆成分段数组
        self.assertEqual(llm._content_text([{"type": "text", "text": "a"},
                                            {"type": "text", "text": "b"}]), "ab")

    def test_none_is_empty(self) -> None:
        self.assertEqual(llm._content_text(None), "")


class ClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = llm.Config(base_url="https://x/v1", model="gpt-5.5", keys=[K1, K2])
        self.client = llm.Client(self.cfg, timeout=1)

    def test_rotates_to_the_next_key_after_401(self) -> None:
        seen: list[str] = []

        def fake(url, headers, body, timeout):
            seen.append(headers["Authorization"])
            if len(seen) == 1:
                raise http_error(401)
            return 200, ok_body("收到了")

        self.client._post = fake
        reply = self.client.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(reply.content, "收到了")
        self.assertEqual(reply.attempts, 2)
        self.assertEqual(self.client.pool.alive, 1, "401 的那把应该被判死")

    def test_empty_content_is_a_failure_not_a_success(self) -> None:
        # HTTP 200 + 空正文是网关的常见故障；当成成功的话，解析层会拿到空串去猜
        self.client._post = lambda *a: (200, ok_body(""))
        with self.assertRaises(llm.LLMError):
            self.client.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(self.client.pool.slots[0].ok, 0)

    def test_temperature_is_omitted_for_models_that_reject_it(self) -> None:
        bodies: list[dict] = []

        def fake(url, headers, body, timeout):
            bodies.append(body)
            return 200, ok_body("{}")

        self.client._post = fake
        self.client.chat([{"role": "user", "content": "hi"}],
                         model="claude-opus-5-5", temperature=0.2)
        self.assertNotIn("temperature", bodies[0])
        self.client.chat([{"role": "user", "content": "hi"}], temperature=0.2)
        self.assertEqual(bodies[1]["temperature"], 0.2)

    def test_no_keys_raises_before_any_network(self) -> None:
        client = llm.Client(llm.Config(keys=[]))
        with self.assertRaises(llm.LLMError):
            client.chat([{"role": "user", "content": "hi"}])


class ConfigTest(unittest.TestCase):
    def test_reads_the_file_and_hides_keys_in_summary(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "keys.json"
            p.write_text(json.dumps({"baseUrl": "https://y/v1", "model": "m1",
                                     "apiKeys": [K1, K2]}), encoding="utf-8")
            cfg = llm.load_config(p)
            self.assertEqual(cfg.base_url, "https://y/v1")
            self.assertEqual(len(cfg.keys), 2)
            self.assertNotIn(K1, json.dumps(cfg.redacted(), ensure_ascii=False))

    def test_env_overrides_file(self) -> None:
        with mock.patch.dict(os.environ, {"SCOREIR_LLM_KEYS": f"{K1},{K2}",
                                          "SCOREIR_LLM_MODEL": "m2"}, clear=False):
            cfg = llm.load_config(Path("/nonexistent/keys.json"))
            self.assertEqual(cfg.model, "m2")
            self.assertEqual(len(cfg.keys), 2)


if __name__ == "__main__":
    unittest.main()
