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

    def test_truncated_reasoning_is_not_a_dead_key(self) -> None:
        """推理模型把预算全花在思考上时，正文为空但 finish_reason=length。

        这是**预算问题，不是 key 问题**。第一版实现把它归进「空回复」，结果一次探活
        把 15 把健康 key 里的 4 把判成坏的 —— 罚错了对象，健康 key 被冷却，而真正
        该改的 max_tokens 没人动。
        """
        body = json.dumps({"model": "gpt-5.5", "choices": [
            {"message": {"content": ""}, "finish_reason": "length"}]})
        self.client._post = lambda *a: (200, body)
        with self.assertRaises(llm.LLMError) as ctx:
            self.client.chat([{"role": "user", "content": "hi"}], max_tokens=6)
        self.assertIn("max_tokens", str(ctx.exception))
        slot = self.client.pool.slots[0]
        self.assertFalse(slot.dead, "截断不该把 key 判死")
        self.assertEqual(slot.fails, 0, "截断不该记成失败")
        self.assertEqual(slot.cooldown_until, 0, "截断不该让 key 进冷却")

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


class HeterogeneousTest(unittest.TestCase):
    """手上不止一个 API 站点时的行为。

    这是真实场景：六七个 key 来自不同中转站，端点、模型名、鉴权状态各不相同。
    全局一个 baseUrl 的写法会把别家的 key 发到这一家去，回来的是 401 Invalid token ——
    看起来像 key 坏了，实际是地址错了。这类错最难查，所以要测试盯住。
    """

    def test_each_key_goes_to_its_own_endpoint(self) -> None:
        cfg = llm.Config(entries=[
            llm.Entry(key=K1, base_url="https://a.example/v1", model="ma"),
            llm.Entry(key=K2, base_url="https://b.example/v1", model="mb"),
        ])
        client = llm.Client(cfg)
        urls, bodies = [], []

        def fake(url, headers, body, timeout):
            urls.append(url)
            bodies.append(body)
            return 200, ok_body("ok")

        client._post = fake
        client.chat([{"role": "user", "content": "hi"}])
        client.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(urls, ["https://a.example/v1/chat/completions",
                                "https://b.example/v1/chat/completions"])
        # 模型名也得跟着 key 走：用全局模型去问六家，五家会回 404 model_not_found
        self.assertEqual([b["model"] for b in bodies], ["ma", "mb"])

    def test_global_model_is_the_fallback_not_the_override(self) -> None:
        cfg = llm.Config(entries=[llm.Entry(key=K1, base_url="https://a.example/v1",
                                            model="")])
        cfg.model = "global-m"
        client = llm.Client(cfg)
        seen = {}

        def fake(url, headers, body, timeout):
            seen.update(body)
            return 200, ok_body("ok")

        client._post = fake
        client.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(seen["model"], "global-m")

    def test_explicit_model_argument_still_wins(self) -> None:
        cfg = llm.Config(entries=[llm.Entry(key=K1, base_url="https://a/v1", model="entry-m")])
        client = llm.Client(cfg)
        seen = {}

        def fake(url, headers, body, timeout):
            seen.update(body)
            return 200, ok_body("ok")

        client._post = fake
        client.chat([{"role": "user", "content": "hi"}], model="caller-m")
        self.assertEqual(seen["model"], "caller-m")

    def test_dead_key_does_not_take_the_others_down(self) -> None:
        cfg = llm.Config(entries=[
            llm.Entry(key=K1, base_url="https://a/v1"),
            llm.Entry(key=K2, base_url="https://b/v1"),
        ])
        client = llm.Client(cfg)
        calls = []

        def fake(url, headers, body, timeout):
            calls.append(url)
            if "a.example" in url or url.startswith("https://a/"):
                raise http_error(401, '{"error":{"message":"Invalid token"}}')
            return 200, ok_body("ok")

        client._post = fake
        r = client.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(r.content, "ok")
        self.assertEqual(len(calls), 2)          # 第一把 401 后立刻换第二把

    def test_providers_shape_is_flattened_with_names(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "keys.json"
            p.write_text(json.dumps({
                "model": "global",
                "providers": [
                    {"name": "站A", "baseUrl": "https://a.example/v1", "model": "ma",
                     "keys": [K1, K2]},
                    {"name": "站B", "baseUrl": "https://b.example", "keys": [K1]},
                ],
            }), encoding="utf-8")
            cfg = llm.load_config(p)
            self.assertEqual(len(cfg.entries), 3)
            self.assertEqual(cfg.entries[0].name, "站A")
            self.assertEqual(cfg.entries[0].host, "a.example")
            self.assertEqual(cfg.entries[0].model, "ma")
            self.assertEqual(cfg.entries[2].model, "")       # 站 B 没写 model → 用全局
            self.assertNotIn(K1, json.dumps(cfg.redacted(), ensure_ascii=False))

    def test_probe_gives_one_verdict_per_key_and_no_plaintext(self) -> None:
        cfg = llm.Config(entries=[
            llm.Entry(key=K1, base_url="https://good.example/v1"),
            llm.Entry(key=K2, base_url="https://dead.example/v1"),
            llm.Entry(key=K1, base_url="https://web.example", name="指到网页的"),
        ])
        client = llm.Client(cfg)

        def fake(url, headers, body, timeout):
            if "good" in url:
                return 200, ok_body("pong")
            if "dead" in url:
                raise http_error(401, '{"error":{"message":"Invalid token"}}')
            return 200, "<!DOCTYPE html><html>not an api</html>"

        client._post = fake
        rows = client.probe(pause=0)
        self.assertEqual([r["verdict"] for r in rows], ["ok", "invalid", "not-json"])
        self.assertEqual([r["host"] for r in rows],
                         ["good.example", "dead.example", "web.example"])
        self.assertNotIn(K1, json.dumps(rows, ensure_ascii=False))
        self.assertNotIn(K2, json.dumps(rows, ensure_ascii=False))

    def test_probe_counts_a_truncated_reply_as_usable(self) -> None:
        """探活判的是鉴权，不是「模型答得好不好」。

        HTTP 200 + 有 choices + finish_reason=length = 通过了鉴权，只是把预算花在
        推理上了。把它判成「空回复」会让一整片健康 key 被误杀。
        """
        client = llm.Client(llm.Config(entries=[llm.Entry(key=K1, base_url="https://x/v1")]))
        client._post = lambda *a: (200, json.dumps({
            "model": "gpt-5.5",
            "choices": [{"message": {"content": ""}, "finish_reason": "length"}]}))
        rows = client.probe(pause=0)
        self.assertEqual(rows[0]["verdict"], "ok")
        self.assertIn("鉴权通过", rows[0]["note"])

    def test_probe_survives_an_unreachable_host(self) -> None:
        client = llm.Client(llm.Config(entries=[llm.Entry(key=K1, base_url="https://x/v1")]))

        def fake(url, headers, body, timeout):
            raise TimeoutError("timed out")

        client._post = fake
        rows = client.probe(pause=0)
        self.assertEqual(rows[0]["verdict"], "unreachable")
        self.assertIn("TimeoutError", rows[0]["note"])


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
