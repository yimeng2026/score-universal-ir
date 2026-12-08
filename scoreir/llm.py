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
class Entry:
    """一把 key 连同它自己的端点与模型。

    为什么端点必须跟着 key 走，而不是全局一个 baseUrl
    ------------------------------------------------
    「手上有几个 API」这件事的现实形态是**异构**的：不同中转站、不同厂商、不同版本
    路径（`/v1` 与裸域同时出现），模型名也各不相同。全局一个 baseUrl 逼着用户把所有
    key 都当成同一个网关的，一旦 mix 了别家的 key，报出来的错是 401 Invalid token ——
    看起来像「key 坏了」，实际是「请求发错了地方」。这种错最难查，因为它长得跟真的
    鉴权失败一模一样。
    """

    key: str = field(repr=False)
    base_url: str
    model: str = ""
    name: str = ""

    @property
    def host(self) -> str:
        return _host(self.base_url)

    @property
    def label(self) -> str:
        return self.name or self.host


def _host(url: str) -> str:
    u = url.split("://", 1)[-1]
    return u.split("/", 1)[0]


@dataclass
class Slot:
    id: str
    masked: str
    key: str = field(repr=False)   # repr 里不出现明文：意外 print(slot) 不会泄密
    base_url: str = DEFAULT_BASE
    model: str = ""
    name: str = ""
    fails: int = 0
    cooldown_until: float = 0.0
    dead: bool = False
    inflight: int = 0
    calls: int = 0
    ok: int = 0
    last_error: str = ""

    def ready(self, now: float) -> bool:
        return not self.dead and self.cooldown_until <= now

    @property
    def host(self) -> str:
        return _host(self.base_url)

    @property
    def label(self) -> str:
        return self.name or self.host


class KeyPool:
    """熔断 + 加权选择的密钥池。纯内存，无持久化 —— 进程重启即恢复。"""

    def __init__(self, entries: list, *, cooldown_base: float = 8.0,
                 cooldown_max: float = 300.0, default_base: str = DEFAULT_BASE,
                 default_model: str = ""):
        # 允许传裸字符串（老配置 / 只想临时试一把 key），补齐端点后用
        norm: list[Entry] = []
        for e in entries:
            if isinstance(e, Entry):
                norm.append(e)
            elif isinstance(e, str) and e:
                norm.append(Entry(key=e, base_url=default_base, model=default_model))
        self.slots = [
            Slot(f"key{i}", mask(e.key), e.key, base_url=e.base_url.rstrip("/"), model=e.model, name=e.name)
            for i, e in enumerate(norm, 1)
        ]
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
        return [{"id": s.id, "key": s.masked, "host": s.host, "dead": s.dead,
                 "fails": s.fails, "calls": s.calls, "ok": s.ok,
                 "cooldown": round(max(0.0, s.cooldown_until - time.time()), 1)}
                for s in self.slots]

    @property
    def alive(self) -> int:
        return sum(1 for s in self.slots if not s.dead)


class Config:
    """配置。`entries` 是真相，`keys` 是只读视图 —— 两者不能各存一份。

    旧调用方式 `Config(keys=[...])` 仍然可用：它会被折成同一网关上的一组 Entry。
    两条路都留着，是因为测试与外部脚本里到处是 `Config(keys=...)`，改签名只会
    制造一片假的"我改坏了"。
    """

    def __init__(self, base_url: str = DEFAULT_BASE, model: str = DEFAULT_MODEL,
                 entries: list[Entry] | None = None, temperature: float | None = None,
                 keys: list[str] | None = None):
        self.base_url = base_url
        self.model = model
        self.temperature = temperature
        self.entries: list[Entry] = list(entries or [])
        if keys and not self.entries:
            self.entries = [Entry(key=k, base_url=base_url.rstrip("/"), model="")
                            for k in keys if k]

    @property
    def keys(self) -> list[str]:
        """兼容旧接口：只需要 key 列表的地方（测试、日志）照常能用。"""
        return [e.key for e in self.entries]

    @property
    def ready(self) -> bool:
        return bool(self.entries) and bool(self.base_url)

    def redacted(self) -> dict:
        return {
            "model": self.model,
            "entries": [{"name": e.label, "host": e.host, "model": e.model or self.model,
                         "key": mask(e.key)} for e in self.entries],
        }


def load_config(path: str | Path | None = None) -> Config:
    """读取顺序：显式路径 → 环境变量 → `~/.scoreir/keys.json`。

    刻意**不读仓库内任何文件**：配置文件一旦落在工作区里，早晚会被 `git add .` 带进去。

    支持三种写法，越往下越能表达异构端点：

        {"baseUrl": "...", "model": "...", "apiKeys": ["sk-...", "sk-..."]}     # 老写法，同一网关
        {"baseUrl": "...", "model": "...", "entries": [{"key": "...", "baseUrl": "...", "model": "..."}]}
        {"providers": [{"name": "站A", "baseUrl": "...", "model": "...", "keys": ["...", "..."]}]}
    """
    cfg = Config()
    p = Path(path or os.environ.get("SCOREIR_LLM_CONFIG")
             or Path(os.path.expanduser("~")) / ".scoreir" / "keys.json")
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            cfg.base_url = raw.get("baseUrl") or raw.get("base_url") or cfg.base_url
            cfg.model = raw.get("model") or cfg.model
            cfg.temperature = raw.get("temperature", cfg.temperature)

            entries: list[Entry] = []
            for prov in raw.get("providers") or []:            # 多站：一站一组 key
                base = (prov.get("baseUrl") or prov.get("base_url") or cfg.base_url).rstrip("/")
                model = prov.get("model") or ""
                name = prov.get("name") or _host(base)
                for k in prov.get("keys") or []:
                    if k:
                        entries.append(Entry(key=k, base_url=base, model=model, name=name))
            for e in raw.get("entries") or []:                 # 逐 key 指定端点
                if isinstance(e, str):
                    entries.append(Entry(key=e, base_url=cfg.base_url, model=""))
                elif e.get("key"):
                    entries.append(Entry(
                        key=e["key"],
                        base_url=(e.get("baseUrl") or e.get("base_url") or cfg.base_url).rstrip("/"),
                        model=e.get("model") or "",
                        name=e.get("name") or ""))
            for k in raw.get("apiKeys") or raw.get("keys") or []:   # 老写法
                if k:
                    entries.append(Entry(key=k, base_url=cfg.base_url, model=""))
            cfg.entries = entries
        except (json.JSONDecodeError, OSError, AttributeError, TypeError):
            pass
    if os.environ.get("SCOREIR_LLM_BASE_URL"):
        cfg.base_url = os.environ["SCOREIR_LLM_BASE_URL"]
    if os.environ.get("SCOREIR_LLM_MODEL"):
        cfg.model = os.environ["SCOREIR_LLM_MODEL"]
    env_keys = os.environ.get("SCOREIR_LLM_KEYS", "")
    if env_keys:
        cfg.entries = [Entry(key=k.strip(), base_url=cfg.base_url.rstrip("/"), model="")
                       for k in env_keys.split(",") if k.strip()]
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
        self.pool = KeyPool(self.cfg.entries, default_base=self.cfg.base_url.rstrip("/"),
                            default_model=self.cfg.model)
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
        want = model or self.cfg.model
        temp = self.cfg.temperature if temperature is None else temperature
        if temp is not None and any(want.startswith(p) for p in OMIT_TEMPERATURE):
            temp = None                      # 这些模型传 temperature 会 400，主动省略

        last: str = "没有可用 key"
        tried = 0
        while True:
            slot = self.pool.pick()
            if slot is None:
                raise LLMError(f"所有密钥都在冷却或已失效：{last}")
            tried += 1
            slot.inflight += 1
            started = time.time()

            # 端点与模型**跟着这把 key 走**：异构池里每家的模型名不同，用一个全局
            # model 去问六家，五家会回 404 model_not_found，而那个错看起来像「站点不支持」。
            model_here = model or slot.model or self.cfg.model
            body: dict = {"model": model_here, "messages": messages, "max_tokens": max_tokens}
            if temp is not None:
                body["temperature"] = temp
            body.update(extra or {})

            try:
                status, text = self._post(
                    slot.base_url.rstrip("/") + "/chat/completions",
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
            if not content.strip() and choice.get("finish_reason") == "length":
                # 推理模型把预算全花在思考上，正文为空。这是**预算问题，不是 key 问题**：
                # 罚 key 会让一片健康 key 被打凉，而真正该改的是 max_tokens。
                last = (f"输出被截断（finish_reason=length，max_tokens={max_tokens} 不足）")
                if tried >= max(1, len(self.pool)):
                    raise LLMError("模型把 token 预算全用在推理上，正文为空 —— "
                                   f"提高 max_tokens（当前 {max_tokens}）或换非推理模型")
                continue
            if not content.strip():
                # HTTP 200 但正文为空且没有截断标记：网关的常见故障模式，按失败计
                # （否则解析层会拿到空串去猜）
                self.pool.mark(slot, False, status, "空回复")
                last = "空回复"
                if tried >= max(1, len(self.pool)):
                    raise LLMError("网关返回空内容（HTTP 200）")
                continue

            self.pool.mark(slot, True)
            return Reply(content=content, model=data.get("model") or model_here,
                         key_id=slot.id, latency_ms=int((time.time() - started) * 1000),
                         attempts=tried, usage=data.get("usage") or {})

    # ---------------------------------------------------------------- 体检
    def probe(self, *, pause: float = 0.5, max_tokens: int = 16) -> list[dict]:
        """逐把 key 只试一次，报告它到底能不能用。

        为什么需要这个：手上六七个 API 的时候，最耗时间的不是写代码，而是搞不清
        「哪一把是活的、哪一把是错的地址」。整条流水线跑一遍再猜，一次要几分钟；
        体检一次十几秒，而且**串行 + 每把只试一次**，不会自己触发网关的「多次无效
        token」惩罚（那个惩罚是累加的，并发探活等于自杀）。

        判的是**鉴权**，不是「模型答得好不好」。所以 HTTP 200 + 有 choices 就算通过：
        推理模型常把小预算全花在思考上、正文为空（finish_reason=length），那不是
        key 坏了，是探活的预算给少了。把它算作失败会误报一整片「空回复」——
        实测 15 把里就有 4 把被这样误杀。

        返回值里只有掩码与主机名，永远不含明文 key。
        """
        out: list[dict] = []
        for slot in self.pool.slots:
            started = time.time()
            model_here = slot.model or self.cfg.model
            body = {"model": model_here, "max_tokens": max_tokens,
                    "messages": [{"role": "user", "content": "ping"}]}
            rec = {"id": slot.id, "key": slot.masked, "host": slot.host,
                   "name": slot.name, "model": model_here}
            try:
                status, text = self._post(
                    slot.base_url.rstrip("/") + "/chat/completions",
                    {"Authorization": f"Bearer {slot.key}", "Content-Type": "application/json"},
                    body, min(self.timeout, 40.0))
                rec["status"] = status
                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    rec["verdict"] = "not-json"          # 常见：地址指到了网页，返回 HTML
                    rec["note"] = text[:80].replace("\n", " ")
                else:
                    choices = data.get("choices") or []
                    msg = (choices[0].get("message") or {}) if choices else {}
                    content = _content_text(msg.get("content"))
                    reason = choices[0].get("finish_reason") if choices else None
                    if content.strip():
                        rec["verdict"] = "ok"
                        rec["note"] = (data.get("model") or "")[:40]
                    elif choices and reason == "length":
                        rec["verdict"] = "ok"            # 鉴权通过，只是预算被推理吃掉了
                        rec["note"] = "空正文但鉴权通过（推理占满 token）"
                    else:
                        rec["verdict"] = "empty"         # 真·空回复：网关故障
                        rec["note"] = f"finish_reason={reason}"
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:160]
                rec["status"] = exc.code
                if exc.code in FATAL_STATUS:
                    rec["verdict"] = "invalid"
                elif exc.code == 429:
                    rec["verdict"] = "rate-limited"
                elif exc.code == 404:
                    rec["verdict"] = "no-such-endpoint"   # /v1 漏了或多写了，就是这个
                else:
                    rec["verdict"] = "http-error"
                rec["note"] = detail.replace("\n", " ")
            except Exception as exc:
                rec["status"] = None
                rec["verdict"] = "unreachable"
                rec["note"] = f"{type(exc).__name__}: {exc}"[:120]
            rec["ms"] = int((time.time() - started) * 1000)
            out.append(rec)
            if pause:
                time.sleep(pause)
        return out
