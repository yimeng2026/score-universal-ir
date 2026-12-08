"""LLM 客户端：多密钥池 + 熔断退避 + OpenAI 兼容的 chat/completions。

为什么值得从参考仓库（bloombloomgarden 的 `provider-pool.ts`）借鉴架构
------------------------------------------------------------------
那套池子解决的问题和我们一模一样的：手上有几把 key，任何一把都可能 401 / 429 /
超时，而你不希望一次坏 key 把整条流水线拖死。它给出的三件事比"轮询数组"强得多：

1. **per-key 熔断退避**：401 直接永久拉黑（这把 key 已经死了，再试只是浪费配额），
   429 / 5xx / 超时按指数冷却。没有这一条，坏 key 会被反复选中，把调用预算烧在
   必然失败的重试上。
2. **按（在途数 → 累计失败数）挑 key**，不是简单轮询：并发时轮询会把所有压力压到
   同一把 key 上，恰好触发限流。
3. **某些模型不接受 temperature**（claude / kimi 系在 OpenAI 兼容网关上常见），
   必须主动省略该字段而不是传 0。这一条不写，接一个换一个模型就 400。

与参考实现的差别：这里是 Python、同步、无数据库、无状态端点。密钥只从**仓库之外**
读取（`~/.scoreir/keys.json` 或环境变量），日志与快照一律只出掩码。

安全约定（和参考实现一致，且是这个仓库的硬线）
----------------------------------------------
- key 绝不写进日志、异常、快照、产物。
- key 绝不进 git。这个仓库已经有过一次「PAT 明文进历史」，不能有第二次。
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_BASE = "https://api.relayrouter.app/v1"
DEFAULT_MODEL = "gpt-5.5"

# 这些模型在网关上不接受 temperature（传了就 400）。实测来自参考仓库的
# POOL_RELAY_OMIT_TEMPERATURE_MODELS，这里是前缀匹配，比逐字匹配耐改。
OMIT_TEMPERATURE = ("claude-opus", "claude-sonnet", "claude-haiku", "kimi-k3")

FATAL_STATUS = {401, 403}          # 这把 key 已经死了，永久拉黑


def mask(key: str) -> str:
    return f"{key[:6]}…len{len(key)}"


@dataclass
class Slot:
    id: str
    masked: str
    key: str = field(repr=False)   # repr 里不出现明文：意外 print(slot) 不会泄密
    fails: int = 0
    cooldown_until: float = 0.0
    dead: bool = False
    inflight: int = 0
    calls: int = 0
    ok: int = 0
    last_error: str = ""

    def ready(self, now: float) -> bool:
        return not self.dead and self.cooldown_until <= now


class KeyPool:
    """熔断 + 加权选择的密钥池。纯内存，无持久化 —— 进程重启即恢复。"""

    def __init__(self, keys: list[str], *, cooldown_base: float = 8.0,
                 cooldown_max: float = 300.0):
        self.slots = [Slot(f"key{i}", mask(k), k) for i, k in enumerate(keys, 1)]
        self.cooldown_base = cooldown_base
        self.cooldown_max = cooldown_max

    def __len__(self) -> int:
        return len(self.slots)

    def pick(self) -> Slot | None:
        now = time.time()
        ready = [s for s in self.slots if s.ready(now)]
        if not ready:
            return None
        # 在途最少优先，其次累计失败最少：并发时才不会把压力压到同一把 key 上
        return min(ready, key=lambda s: (s.inflight, s.fails, s.calls))

    def mark(self, slot: Slot, ok: bool, status: int | None = None, error: str = "") -> None:
        slot.calls += 1
        if ok:
            slot.fails = 0
            slot.cooldown_until = 0.0
            slot.ok += 1
            return
        slot.fails += 1
        slot.last_error = error[:200]
        if status in FATAL_STATUS:
            slot.dead = True                      # 死了就是死了，不再参与调度
            return
        wait = min(self.cooldown_max, self.cooldown_base * (2 ** (slot.fails - 1)))
        slot.cooldown_until = time.time() + wait

    def snapshot(self) -> list[dict]:
        return [{"id": s.id, "key": s.masked, "dead": s.dead, "fails": s.fails,
                 "calls": s.calls, "ok": s.ok, "cooldown": round(max(0.0, s.cooldown_until - time.time()), 1)}
                for s in self.slots]

    @property
    def alive(self) -> int:
        return sum(1 for s in self.slots if not s.dead)


@dataclass
class Config:
    base_url: str = DEFAULT_BASE
    model: str = DEFAULT_MODEL
    keys: list[str] = field(default_factory=list)
    temperature: float | None = None

    @property
    def ready(self) -> bool:
        return bool(self.keys) and bool(self.base_url)

    def redacted(self) -> dict:
        return {"baseUrl": self.base_url, "model": self.model,
                "keys": [mask(k) for k in self.keys]}


def load_config(path: str | Path | None = None) -> Config:
    """读取顺序：显式路径 → 环境变量 → `~/.scoreir/keys.json`。

    刻意**不读仓库内任何文件**：配置文件一旦落在工作区里，早晚会被 `git add .` 带进去。
    """
    cfg = Config()
    p = Path(path or os.environ.get("SCOREIR_LLM_CONFIG")
             or Path(os.path.expanduser("~")) / ".scoreir" / "keys.json")
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            cfg.base_url = raw.get("baseUrl") or raw.get("base_url") or cfg.base_url
            cfg.model = raw.get("model") or cfg.model
            cfg.keys = [k for k in (raw.get("apiKeys") or raw.get("keys") or []) if k]
            cfg.temperature = raw.get("temperature", cfg.temperature)
        except (json.JSONDecodeError, OSError):
            pass
    if os.environ.get("SCOREIR_LLM_BASE_URL"):
        cfg.base_url = os.environ["SCOREIR_LLM_BASE_URL"]
    if os.environ.get("SCOREIR_LLM_MODEL"):
        cfg.model = os.environ["SCOREIR_LLM_MODEL"]
    env_keys = os.environ.get("SCOREIR_LLM_KEYS", "")
    if env_keys:
        cfg.keys = [k.strip() for k in env_keys.split(",") if k.strip()]
    return cfg


class LLMError(RuntimeError):
    pass


@dataclass
class Reply:
    content: str
    model: str
    key_id: str
    latency_ms: int
    attempts: int
    usage: dict = field(default_factory=dict)


def _content_text(raw) -> str:
    """把 message.content 压成字符串。

    OpenAI 兼容网关上的 content 有三种形态：纯字符串、分段数组（多模态 / 推理模型）、
    null（全部内容跑到 reasoning_content 里去了）。只处理第一种，接一个新模型就断。
    """
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        out = []
        for part in raw:
            if isinstance(part, dict):
                if part.get("text"):
                    out.append(str(part["text"]))
                elif part.get("content"):
                    out.append(str(part["content"]))
            elif isinstance(part, str):
                out.append(part)
        return "".join(out)
    return ""


class Client:
    """一次 `chat()` 内部完成：挑 key → 发请求 → 成功返回 / 失败换 key 重试。"""

    def __init__(self, cfg: Config | None = None, *, timeout: float = 90.0):
        self.cfg = cfg or load_config()
        self.pool = KeyPool(self.cfg.keys)
        self.timeout = timeout

    @property
    def available(self) -> bool:
        return self.cfg.ready and self.pool.alive > 0

    def _post(self, url: str, headers: dict, body: dict, timeout: float):
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")

    def chat(self, messages: list[dict], *, model: str | None = None,
             temperature: float | None = None, max_tokens: int = 1024,
             extra: dict | None = None) -> Reply:
        if not self.cfg.ready:
            raise LLMError("没有可用的密钥配置（~/.scoreir/keys.json 或 SCOREIR_LLM_KEYS）")
        model = model or self.cfg.model
        temp = self.cfg.temperature if temperature is None else temperature
        if temp is not None and any(model.startswith(p) for p in OMIT_TEMPERATURE):
            temp = None                      # 这些模型传 temperature 会 400，主动省略

        body: dict = {"model": model, "messages": messages, "max_tokens": max_tokens}
        if temp is not None:
            body["temperature"] = temp
        body.update(extra or {})

        last: str = "没有可用 key"
        tried = 0
        while True:
            slot = self.pool.pick()
            if slot is None:
                raise LLMError(f"所有密钥都在冷却或已失效：{last}")
            tried += 1
            slot.inflight += 1
            started = time.time()
            try:
                status, text = self._post(
                    self.cfg.base_url.rstrip("/") + "/chat/completions",
                    {"Authorization": f"Bearer {slot.key}", "Content-Type": "application/json"},
                    body, self.timeout)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:300]
                self.pool.mark(slot, False, exc.code, detail)
                last = f"HTTP {exc.code}: {detail}"
                if exc.code in FATAL_STATUS:
                    continue                 # 换下一把
                if tried >= max(1, len(self.pool)):
                    raise LLMError(last) from None
                continue
            except Exception as exc:                      # 超时 / 连接断
                self.pool.mark(slot, False, None, f"{type(exc).__name__}: {exc}")
                last = f"{type(exc).__name__}: {exc}"
                if tried >= max(1, len(self.pool)):
                    raise LLMError(last) from None
                continue
            finally:
                slot.inflight -= 1

            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                self.pool.mark(slot, False, status, "响应不是 JSON")
                last = f"响应不是 JSON：{text[:120]}"
                if tried >= max(1, len(self.pool)):
                    raise LLMError(last) from None
                continue

            choice = (data.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            content = _content_text(msg.get("content"))
            if not content.strip():
                # HTTP 200 但正文为空：网关的常见故障模式，按失败计（否则解析层会拿到空串）
                self.pool.mark(slot, False, status, "空回复")
                last = "空回复"
                if tried >= max(1, len(self.pool)):
                    raise LLMError("网关返回空内容（HTTP 200）")
                continue

            self.pool.mark(slot, True)
            return Reply(content=content, model=data.get("model") or model,
                         key_id=slot.id, latency_ms=int((time.time() - started) * 1000),
                         attempts=tried, usage=data.get("usage") or {})
