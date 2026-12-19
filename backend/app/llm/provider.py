import os
import re
import json
import ipaddress
import time
import uuid
import asyncio
import httpx
from typing import Dict, Any, List, Optional, AsyncGenerator
from urllib.parse import urlsplit
from pydantic import BaseModel

class ModelConfig(BaseModel):
    provider: str = "ollama"  # "ollama", "openai_compatible", "anthropic", "gemini"
    base_url: str = "http://localhost:11434"
    api_key: Optional[str] = None
    model: str = ""
    temperature: float = 0.7
    max_tokens: int = 8192
    context_window: int = 16384
    think: Optional[bool] = None
    speed_boost: bool = False

OLLAMA_KEEP_ALIVE = "30m"
_OLLAMA_BASE_CACHE: Dict[str, tuple] = {}
OLLAMA_BASE_CACHE_TTL = 30.0

# Shared keep-alive HTTP client pool keyed by (loop_id, use_direct, timeout_s, connect_s)
# so multi-step Agent loops reuse warm TCP/TLS connections across iterations.
_HTTP_POOL: Dict[tuple, tuple] = {}


def _get_http_client(base_url: str, timeout_s: float = 180.0, connect_s: float = 10.0) -> httpx.AsyncClient:
    loop = asyncio.get_running_loop()
    use_direct = bool(direct_connection_kwargs(base_url))
    key = (id(loop), use_direct, timeout_s, connect_s)
    for k, (lref, _cl) in list(_HTTP_POOL.items()):
        if lref.is_closed():
            _HTTP_POOL.pop(k, None)
    hit = _HTTP_POOL.get(key)
    if hit and not hit[1].is_closed:
        return hit[1]
    opts = {"trust_env": False} if use_direct else {}
    client = httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s, connect=connect_s),
        limits=httpx.Limits(max_keepalive_connections=16, max_connections=32, keepalive_expiry=60.0),
        **opts,
    )
    _HTTP_POOL[key] = (loop, client)
    return client

# Short-lived probe results, shared so concurrent model-list requests cost one round trip.
PROBE_TTL_OK = 8.0
PROBE_TTL_FAIL = 3.0
_PROBE_CACHE: Dict[tuple, tuple] = {}
_PROBE_INFLIGHT: Dict[tuple, "asyncio.Future"] = {}

_IMAGE_SIGNATURES = (
    ("iVBORw0KGgo", "image/png"),
    ("/9j/", "image/jpeg"),
    ("R0lGOD", "image/gif"),
    ("UklGR", "image/webp"),
    ("Qk", "image/bmp"),
)

def split_image_payload(img: Any) -> tuple:
    """Return (media_type, base64_data) for an attached image.

    Images arrive either as data URLs or as bare base64. Declaring every one as image/jpeg made Anthropic
    reject PNG screenshots outright, so read the type from the data URL or from the base64 signature.
    """
    text = str(img).strip()
    media_type = ""
    m = re.match(r"^data:(image/[a-zA-Z0-9+.\-]+);base64,", text)
    if m:
        media_type = m.group(1).lower()
        text = text[m.end():].strip()
    if not media_type:
        media_type = next((mt for sig, mt in _IMAGE_SIGNATURES if text.startswith(sig)), "image/jpeg")
    return media_type, text


def direct_connection_kwargs(url: str) -> Dict[str, Any]:
    """httpx options for reaching a model server.

    httpx follows proxy settings, and on Windows that includes the system proxy that VPN / proxy tools (Clash and
    the like) switch on. Requests to Ollama or LM Studio on this computer were then sent to the proxy; with the
    proxy app closed but the setting left on, every call failed with "All connection attempts failed". Servers on
    this machine or the local network are always reached directly.
    """
    text = (url or "").strip()
    host = (urlsplit(text if "://" in text else f"http://{text}").hostname or "").lower()
    local = host in ("localhost", "") or host.endswith(".local") or host.endswith(".localhost")
    if not local:
        try:
            ip = ipaddress.ip_address(host)
            local = ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified
        except ValueError:
            local = False
    return {"trust_env": False} if local else {}


OLLAMA_DEFAULT_PORT = 11434


def _normalize_ollama_base(url: str) -> str:
    """http://host:port[/path] with a host this machine can connect to.

    "localhost" is pinned to 127.0.0.1 (it tries IPv6 first while Ollama listens on IPv4 only), and 0.0.0.0 / ::
    (what people put in OLLAMA_HOST to share Ollama on the network) are listen addresses, not something a client
    can connect to on Windows.
    """
    text = (url or "").strip().rstrip("/")
    if not text:
        return ""
    if "://" not in text:
        text = f"http://{text}"
    parts = urlsplit(text)
    host = (parts.hostname or "127.0.0.1").lower()
    if host in ("localhost", "0.0.0.0", "::"):
        host = "127.0.0.1"
    try:
        port = parts.port or OLLAMA_DEFAULT_PORT
    except ValueError:
        port = OLLAMA_DEFAULT_PORT
    host_part = f"[{host}]" if ":" in host else host
    return f"{parts.scheme or 'http'}://{host_part}:{port}{parts.path.rstrip('/')}"


def ollama_base_candidates(configured: str) -> List[str]:
    """Addresses to try for Ollama: the configured one, then OLLAMA_HOST (Ollama's own setting) if it differs."""
    candidates = [_normalize_ollama_base(configured), _normalize_ollama_base(os.environ.get("OLLAMA_HOST", ""))]
    raw = (configured or "").strip().rstrip("/")
    if raw:
        candidates.append(raw)
    seen: List[str] = []
    for c in candidates:
        if c and c not in seen:
            seen.append(c)
    return seen or [f"http://127.0.0.1:{OLLAMA_DEFAULT_PORT}"]


def ollama_unreachable_message(configured: str, detail: str = "") -> str:
    tried = "、".join(ollama_base_candidates(configured))
    lines = [
        f"❌ 無法連線到 Ollama（嘗試過：{tried}）。",
        "請依序確認：",
        "1. Ollama 已經在執行（Windows 工作列右下角有 Ollama 圖示，或在終端機執行 `ollama serve`）。",
        "2. 右上角「設定」裡的端點位址與連接埠正確（預設為 http://127.0.0.1:11434）。",
    ]
    env_host = os.environ.get("OLLAMA_HOST")
    if env_host:
        lines.append(f"3. 偵測到環境變數 OLLAMA_HOST={env_host}，請確認它和設定中的位址一致。")
    if detail:
        lines.append(f"\n原始錯誤：{detail}")
    return "\n".join(lines)


def clear_probe_cache() -> None:
    """Forget cached model lists, e.g. after a model was downloaded (the cache would still say "no models")."""
    _PROBE_CACHE.clear()


class LLMResponseChunk(BaseModel):
    type: str  # "token", "thought", "tool_call", "done", "error"
    content: Optional[str] = None
    tool_name: Optional[str] = None
    tool_args: Optional[Dict[str, Any]] = None
    tool_call_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

class UnifiedLLMClient:
    def __init__(self, config: ModelConfig):
        self.config = config

    DEFAULT_PROVIDER_MODELS: Dict[str, List[str]] = {
        "ollama": [],
        "openai_compatible": [],
        "lm_studio": [],
        "deepseek": ["deepseek-chat", "deepseek-reasoner"],
        "openai": ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "o3-mini", "o1"],
        "anthropic": ["claude-3-7-sonnet-latest", "claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022", "claude-3-opus-20240229"],
        "gemini": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash", "gemini-flash-latest", "gemini-pro-latest"],
        "groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "deepseek-r1-distill-llama-70b", "mixtral-8x7b-32768", "gemma2-9b-it"]
    }

    async def test_connection(self) -> Dict[str, Any]:
        """Probe the provider, sharing one in-flight request and a few seconds of cache between callers.

        The UI asks for the model list from several places at once (page load, settings, the active-config
        endpoint); without this every caller paid the full connect timeout when the server was down or busy.
        """
        cfg = self.config
        key = (cfg.provider, (cfg.base_url or "").rstrip("/"), cfg.api_key or "")
        now = time.time()
        hit = _PROBE_CACHE.get(key)
        if hit and hit[0] > now:
            return dict(hit[1])
        task = _PROBE_INFLIGHT.get(key)
        if task is None:
            task = asyncio.ensure_future(self._probe())
            _PROBE_INFLIGHT[key] = task

            def _done(t: "asyncio.Future", key=key) -> None:
                _PROBE_INFLIGHT.pop(key, None)
                if not t.cancelled() and t.exception() is None:
                    result = t.result()
                    ttl = PROBE_TTL_OK if result.get("success") else PROBE_TTL_FAIL
                    _PROBE_CACHE[key] = (time.time() + ttl, result)

            task.add_done_callback(_done)
        return dict(await asyncio.shield(task))

    async def _probe(self) -> Dict[str, Any]:
        """Test connection and return latency + available models if discoverable."""
        start = time.time()
        timeout = httpx.Timeout(5.0, connect=1.0)
        provider = self.config.provider
        fallback_models = self.DEFAULT_PROVIDER_MODELS.get(provider, [self.config.model] if self.config.model else [])

        # Anthropic and Gemini use fixed public endpoints and keep the user's proxy; the others go to base_url
        uses_base_url = provider not in ("anthropic", "gemini")
        client_opts = direct_connection_kwargs(self.config.base_url) if uses_base_url else {}
        async with httpx.AsyncClient(timeout=timeout, **client_opts) as client:
            try:
                if provider == "ollama":
                    urls_to_try = [f"{b}/api/tags" for b in ollama_base_candidates(self.config.base_url)]

                    last_err = ""
                    for url in urls_to_try:
                        try:
                            resp = await client.get(url)
                            latency = round((time.time() - start) * 1000, 1)
                            if resp.status_code == 200:
                                data = resp.json()
                                models = [m.get("name") for m in data.get("models", []) if m.get("name")]
                                return {
                                    "success": True,
                                    "latency_ms": latency,
                                    "models": models,
                                    "installed_count": len(models),
                                    "provider": "ollama"
                                }
                            last_err = f"Ollama HTTP {resp.status_code}"
                        except Exception as e:
                            last_err = str(e)

                    # Try `ollama list` CLI if daemon isn't responding or on another port
                    try:
                        import subprocess
                        res = await asyncio.to_thread(
                            subprocess.run,
                            ["ollama", "list"],
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=2
                        )
                        if res.returncode == 0 and res.stdout:
                            lines = [ln.strip() for ln in res.stdout.strip().splitlines() if ln.strip()]
                            cli_models = []
                            for ln in lines[1:]:
                                parts = ln.split()
                                if parts:
                                    cli_models.append(parts[0])
                            if cli_models:
                                # The models exist, but chat goes over HTTP to the address above, which failed.
                                # Reporting success here made the model list look fine while every message failed.
                                latency = round((time.time() - start) * 1000, 1)
                                return {
                                    "success": False,
                                    "latency_ms": latency,
                                    "models": cli_models,
                                    "installed_count": len(cli_models),
                                    "error": ollama_unreachable_message(self.config.base_url, last_err),
                                    "provider": "ollama"
                                }
                    except Exception:
                        pass

                    return {
                        "success": False,
                        "error": ollama_unreachable_message(self.config.base_url, last_err),
                        "models": [],
                        "provider": "ollama"
                    }

                elif provider in ["openai_compatible", "lm_studio", "deepseek", "groq", "openai"]:
                    base = self.config.base_url.rstrip("/")
                    urls_to_try = [f"{base}/models"]
                    if not base.endswith("/v1"):
                        urls_to_try.append(f"{base}/v1/models")
                    headers = {}
                    if self.config.api_key:
                        headers["Authorization"] = f"Bearer {self.config.api_key}"

                    for url in urls_to_try:
                        try:
                            resp = await client.get(url, headers=headers)
                            latency = round((time.time() - start) * 1000, 1)
                            if resp.status_code == 200:
                                data = resp.json()
                                raw_models = data.get("data", [])
                                models = [m.get("id") for m in raw_models if isinstance(m, dict) and m.get("id")]
                                if models:
                                    # Keep curated models first if present
                                    prioritized = [m for m in fallback_models if m in models] + [m for m in models if m not in fallback_models]
                                    return {"success": True, "latency_ms": latency, "models": prioritized, "provider": provider}
                        except Exception:
                            pass

                    latency = round((time.time() - start) * 1000, 1)
                    if provider in ["openai_compatible", "lm_studio"]:
                        return {
                            "success": False,
                            "latency_ms": latency,
                            "models": [],
                            "error": f"無法連線至 {provider} 服務或尚未載入模型",
                            "provider": provider
                        }
                    else:
                        has_key = bool(self.config.api_key and self.config.api_key.strip())
                        return {
                            "success": has_key,
                            "latency_ms": latency,
                            "models": fallback_models if has_key else [],
                            "error": None if has_key else f"尚未填寫 {provider} API Key",
                            "provider": provider
                        }

                elif provider == "anthropic":
                    latency = round((time.time() - start) * 1000, 1)
                    has_key = bool(self.config.api_key and self.config.api_key.strip())
                    return {
                        "success": has_key,
                        "latency_ms": latency,
                        "models": fallback_models if has_key else [],
                        "error": None if has_key else "尚未填寫 Anthropic API Key",
                        "provider": "anthropic"
                    }

                elif provider == "gemini":
                    api_key = self.config.api_key or ""
                    latency = round((time.time() - start) * 1000, 1)
                    if api_key:
                        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
                        try:
                            resp = await client.get(url)
                            latency = round((time.time() - start) * 1000, 1)
                            if resp.status_code == 200:
                                data = resp.json()
                                raw_models = data.get("models", [])
                                valid_models = []
                                for m in raw_models:
                                    methods = m.get("supportedGenerationMethods", [])
                                    if "generateContent" in methods:
                                        name = m.get("name", "").replace("models/", "")
                                        valid_models.append(name)
                                return {"success": True, "latency_ms": latency, "models": valid_models, "provider": "gemini"}
                            elif resp.status_code in (400, 403):
                                return {
                                    "success": False,
                                    "error": "Gemini API Key 無效或未授權",
                                    "models": [],
                                    "provider": "gemini"
                                }
                        except Exception as e:
                            return {
                                "success": False,
                                "error": f"Gemini 連線異常: {str(e)}",
                                "models": [],
                                "provider": "gemini"
                            }
                    return {
                        "success": False,
                        "latency_ms": latency,
                        "models": [],
                        "error": "尚未填寫 Gemini API Key",
                        "provider": "gemini"
                    }

                return {"success": False, "error": f"Unknown provider: {provider}", "models": fallback_models}
            except Exception as e:
                return {"success": False, "error": f"Connection failed: {str(e)}", "models": fallback_models}

    async def stream_chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None
    ) -> AsyncGenerator[LLMResponseChunk, None]:
        """Stream responses, thoughts, and tool calls unified across providers."""
        if self.config.provider == "ollama":
            async for chunk in self._stream_ollama(messages, tools):
                yield chunk
        elif self.config.provider == "anthropic":
            async for chunk in self._stream_anthropic(messages, tools):
                yield chunk
        elif self.config.provider == "gemini":
            async for chunk in self._stream_gemini(messages, tools):
                yield chunk
        else:
            # Default to OpenAI compatible format (OpenAI, DeepSeek, Groq, LM Studio, vLLM, etc.)
            async for chunk in self._stream_openai_compatible(messages, tools):
                yield chunk

    async def _stream_openai_compatible(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None
    ) -> AsyncGenerator[LLMResponseChunk, None]:
        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        # Support multimodal image payloads for OpenAI-compatible providers
        formatted_messages = []
        for m in messages:
            m_copy = dict(m)
            if m.get("images") and m.get("role") == "user":
                parts = [{"type": "text", "text": m.get("content", "")}]
                for img in m["images"]:
                    media_type, clean_b64 = split_image_payload(img)
                    parts.append({
                        "type": "image_url",
                        "image_url": {"url": f"data:{media_type};base64,{clean_b64}"}
                    })
                m_copy["content"] = parts
                m_copy.pop("images", None)
            formatted_messages.append(m_copy)

        temp = float(self.config.temperature if self.config.temperature is not None else 0.7)
        payload: Dict[str, Any] = {
            "model": self.config.model,
            "messages": formatted_messages,
            "temperature": temp,
            "stream": True
        }
        if temp <= 0.3:
            payload["top_p"] = 0.2
        elif temp >= 0.9:
            payload["top_p"] = 0.95
        if self.config.max_tokens:
            payload["max_tokens"] = self.config.max_tokens
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        tool_calls_accumulator: Dict[int, Dict[str, Any]] = {}
        in_thought_tag = False
        thought_buffer = ""

        timeout = httpx.Timeout(120.0, connect=10.0)
        from contextlib import nullcontext
        async with nullcontext(_get_http_client(self.config.base_url, 120.0, 10.0)) as client:
            try:
                async with client.stream("POST", url, headers=headers, json=payload) as response:
                    if response.status_code != 200:
                        err_text = await response.aread()
                        yield LLMResponseChunk(type="error", content=f"API Error ({response.status_code}): {err_text.decode('utf-8', errors='ignore')}")
                        return

                    last_finish_reason: Optional[str] = None
                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        data_str = line[6:].strip()
                        if data_str == "[DONE]":
                            break

                        try:
                            data = json.loads(data_str)
                        except Exception:
                            continue

                        choices = data.get("choices", [])
                        if not choices:
                            continue

                        finish_reason = choices[0].get("finish_reason")
                        if finish_reason:
                            last_finish_reason = finish_reason

                        delta = choices[0].get("delta", {})

                        # 1. Check reasoning / thought tokens (DeepSeek R1 / OpenAI o1/o3 style)
                        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                        if reasoning:
                            yield LLMResponseChunk(type="thought", content=reasoning)

                        # 2. Check content tokens
                        content = delta.get("content")
                        if content:
                            # Handle embedded <think>...</think> tags if present in standard content
                            if "<think>" in content:
                                parts = content.split("<think>")
                                if parts[0]:
                                    yield LLMResponseChunk(type="token", content=parts[0])
                                in_thought_tag = True
                                thought_buffer = parts[1]
                                if "</think>" in thought_buffer:
                                    t_parts = thought_buffer.split("</think>")
                                    yield LLMResponseChunk(type="thought", content=t_parts[0])
                                    in_thought_tag = False
                                    if t_parts[1]:
                                        yield LLMResponseChunk(type="token", content=t_parts[1])
                                else:
                                    yield LLMResponseChunk(type="thought", content=thought_buffer)
                            elif in_thought_tag:
                                if "</think>" in content:
                                    t_parts = content.split("</think>")
                                    yield LLMResponseChunk(type="thought", content=t_parts[0])
                                    in_thought_tag = False
                                    if t_parts[1]:
                                        yield LLMResponseChunk(type="token", content=t_parts[1])
                                else:
                                    yield LLMResponseChunk(type="thought", content=content)
                            else:
                                yield LLMResponseChunk(type="token", content=content)

                        # 3. Check tool calls streaming
                        tool_calls = delta.get("tool_calls")
                        if tool_calls:
                            for tc in tool_calls:
                                idx = tc.get("index", 0)
                                if idx not in tool_calls_accumulator:
                                    tool_calls_accumulator[idx] = {
                                        "id": tc.get("id", f"call_{idx}_{int(time.time())}"),
                                        "name": "",
                                        "arguments": ""
                                    }
                                if tc.get("id"):
                                    tool_calls_accumulator[idx]["id"] = tc.get("id")
                                fn = tc.get("function", {})
                                if fn.get("name"):
                                    tool_calls_accumulator[idx]["name"] += fn.get("name")
                                if fn.get("arguments"):
                                    tool_calls_accumulator[idx]["arguments"] += fn.get("arguments")

                # Dispatch accumulated tool calls
                for idx, tc_data in tool_calls_accumulator.items():
                    name = tc_data["name"]
                    args_str = tc_data["arguments"]
                    try:
                        args = json.loads(args_str) if args_str else {}
                    except Exception:
                        args = {"raw_input": args_str}
                    yield LLMResponseChunk(
                        type="tool_call",
                        tool_name=name,
                        tool_args=args,
                        tool_call_id=tc_data["id"]
                    )

                yield LLMResponseChunk(
                    type="done",
                    metadata={"finish_reason": last_finish_reason or "stop"}
                )

            except Exception as e:
                yield LLMResponseChunk(type="error", content=f"Network/Stream error: {str(e)}")

    async def _stream_ollama(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None
    ) -> AsyncGenerator[LLMResponseChunk, None]:
        # Sanitize messages for Ollama: Ollama requires function.arguments to be an object (dict), not a JSON string
        sanitized_messages = []
        for m in messages:
            m_copy = dict(m)
            if "images" in m_copy and isinstance(m_copy["images"], list):
                m_copy["images"] = [split_image_payload(img)[1] for img in m_copy["images"] if img]
            if "tool_calls" in m_copy and isinstance(m_copy["tool_calls"], list):
                new_tcs = []
                for tc in m_copy["tool_calls"]:
                    tc_copy = dict(tc)
                    if "function" in tc_copy and isinstance(tc_copy["function"], dict):
                        fn_copy = dict(tc_copy["function"])
                        raw_args = fn_copy.get("arguments")
                        if isinstance(raw_args, str):
                            try:
                                fn_copy["arguments"] = json.loads(raw_args)
                            except Exception:
                                fn_copy["arguments"] = {}
                        tc_copy["function"] = fn_copy
                    new_tcs.append(tc_copy)
                m_copy["tool_calls"] = new_tcs
            sanitized_messages.append(m_copy)

        temp = float(self.config.temperature if self.config.temperature is not None else 0.7)
        options = {
            "temperature": temp
        }
        if temp <= 0.3:
            # Precise & Rigorous: Low entropy, strict sampling
            options["top_p"] = 0.2
            options["top_k"] = 20
        elif temp >= 0.9:
            # Creative & Visionary: High exploration sampling
            options["top_p"] = 0.95
            options["top_k"] = 100
        else:
            options["top_p"] = 0.9
            options["top_k"] = 40
        # Smart num_ctx and num_predict management for Ollama:
        # Default to safe 4096 or user-specified window to prevent GPU VRAM blowout
        ctx_size = getattr(self.config, "context_window", None)
        if ctx_size and ctx_size > 0:
            options["num_ctx"] = ctx_size
        else:
            options["num_ctx"] = 4096

        if self.config.max_tokens:
            options["num_predict"] = min(self.config.max_tokens, options["num_ctx"])
        else:
            options["num_predict"] = min(4096, options["num_ctx"])

        if getattr(self.config, "speed_boost", False):
            options["num_batch"] = 512
            options["top_k"] = min(int(options.get("top_k", 40)), 25)

        payload = {
            "model": self.config.model,
            "messages": sanitized_messages,
            "stream": True,
            "options": options,
            # Keep the model resident between turns; Ollama's 5-minute default unloads it and
            # the next message pays a full multi-second reload from disk.
            "keep_alive": OLLAMA_KEEP_ALIVE
        }
        if self.config.think is not None:
            payload["think"] = bool(self.config.think)
        elif getattr(self.config, "speed_boost", False):
            payload["think"] = False
        if tools:
            # Ollama accepts tools schema directly in recent versions
            payload["tools"] = tools

        from contextlib import nullcontext
        async with nullcontext(_get_http_client(self.config.base_url, 180.0, 10.0)) as client:
            # Reuse recently verified base URL to skip an extra /api/version round-trip per message
            cache_key = (self.config.base_url or "").strip().rstrip("/")
            now = time.time()
            cached_base = _OLLAMA_BASE_CACHE.get(cache_key)
            url = ""
            last_err = ""
            if cached_base and cached_base[0] > now:
                url = f"{cached_base[1]}/api/chat"
            else:
                for base in ollama_base_candidates(self.config.base_url):
                    try:
                        await client.get(f"{base}/api/version", timeout=httpx.Timeout(5.0, connect=3.0))
                        _OLLAMA_BASE_CACHE[cache_key] = (time.time() + OLLAMA_BASE_CACHE_TTL, base)
                        url = f"{base}/api/chat"
                        break
                    except httpx.TransportError as e:
                        last_err = str(e) or type(e).__name__
            if not url:
                yield LLMResponseChunk(type="error", content=ollama_unreachable_message(self.config.base_url, last_err))
                return
            try:
                # Helper to process an Ollama stream response
                async def _consume_stream(resp):
                    in_thought_tag = False
                    thought_buffer = ""

                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                        except Exception:
                            continue

                        msg = data.get("message", {})
                        
                        # 1. Capture thinking / reasoning tokens from Ollama (gemma4, deepseek-r1, etc.)
                        thinking = msg.get("thinking")
                        if thinking:
                            yield LLMResponseChunk(type="thought", content=thinking)

                        # 2. Ollama native tool calls
                        tool_calls = msg.get("tool_calls", [])
                        if tool_calls:
                            for tc in tool_calls:
                                fn = tc.get("function", {})
                                yield LLMResponseChunk(
                                    type="tool_call",
                                    tool_name=fn.get("name"),
                                    tool_args=fn.get("arguments", {}),
                                    tool_call_id=f"ollama_{uuid.uuid4().hex[:12]}"
                                )

                        # 3. Capture regular content (and parse embedded <think>...</think> if present)
                        content = msg.get("content", "")
                        if content:
                            if "<think>" in content:
                                parts = content.split("<think>")
                                if parts[0]:
                                    yield LLMResponseChunk(type="token", content=parts[0])
                                in_thought_tag = True
                                thought_buffer = parts[1]
                                if "</think>" in thought_buffer:
                                    t_parts = thought_buffer.split("</think>")
                                    yield LLMResponseChunk(type="thought", content=t_parts[0])
                                    in_thought_tag = False
                                    if t_parts[1]:
                                        yield LLMResponseChunk(type="token", content=t_parts[1])
                                else:
                                    yield LLMResponseChunk(type="thought", content=thought_buffer)
                            elif in_thought_tag:
                                if "</think>" in content:
                                    t_parts = content.split("</think>")
                                    yield LLMResponseChunk(type="thought", content=t_parts[0])
                                    in_thought_tag = False
                                    if t_parts[1]:
                                        yield LLMResponseChunk(type="token", content=t_parts[1])
                                else:
                                    yield LLMResponseChunk(type="thought", content=content)
                            else:
                                yield LLMResponseChunk(type="token", content=content)

                        if data.get("done"):
                            done_reason = data.get("done_reason") or "stop"
                            yield LLMResponseChunk(
                                type="done",
                                metadata={"finish_reason": done_reason}
                            )
                            break

                async with client.stream("POST", url, json=payload) as response:
                    if response.status_code == 200:
                        async for c in _consume_stream(response):
                            yield c
                        return

                    # Error handling and resilient self-healing fallback
                    err_text = await response.aread()
                    err_str = err_text.decode('utf-8', errors='ignore')
                    err_lower = err_str.lower()

                    is_runner_crash = any(kw in err_lower for kw in [
                        "0xc0000409", "llama-server", "terminated", "cuda error",
                        "ctx_other", "gemma4assistant", "failed to initialize the context",
                        "out of memory", "buffer overrun", "shared object initialization"
                    ])

                    # Attempt self-healing retries for runner crash or 400/500 errors
                    if is_runner_crash or response.status_code in (400, 500):
                        if is_runner_crash:
                            # Ollama needs time to reap the dead llama-server before accepting a new instance
                            await asyncio.sleep(1.5)

                        fallback_options = dict(options)
                        fallback_options["num_ctx"] = min(options.get("num_ctx", 4096), 4096)
                        fallback_options["num_predict"] = min(options.get("num_predict", 2048), 2048)

                        payload_retry = {**payload, "options": fallback_options}
                        payload_retry.pop("think", None)
                        
                        # Retry 1: Safe context footprint (and stripped `think` in case older Ollama rejects it)
                        try:
                            async with client.stream("POST", url, json=payload_retry) as retry_resp:
                                if retry_resp.status_code == 200:
                                    async for c in _consume_stream(retry_resp):
                                        yield c
                                    return
                        except Exception:
                            pass

                        # Retry 2: If tools were provided, strip tools and use safe context
                        if tools:
                            if is_runner_crash:
                                await asyncio.sleep(1.5)
                            payload_no_tools = {**payload_retry}
                            payload_no_tools.pop("tools", None)
                            try:
                                async with client.stream("POST", url, json=payload_no_tools) as retry2_resp:
                                    if retry2_resp.status_code == 200:
                                        async for c in _consume_stream(retry2_resp):
                                            yield c
                                        return
                            except Exception:
                                pass

                    # If all retries failed, provide user-friendly diagnostic guidance
                    if is_runner_crash:
                        msg = (
                            f"❌ Ollama 顯存不足或 llama-server 執行異常 (500)。\n\n"
                            f"【原因診斷】：模型權重過大、GPU 顯存 (VRAM) 空間不足，或上下文 (Context Window) 超出硬體限制導致 llama-server 崩潰。\n"
                            f"【自動救援】：系統已嘗試以安全模式 (num_ctx=4096) 自動重試仍未能啟動。\n"
                            f"【建議解法】：\n"
                            f"1. 請至右上角「設定」將「上下文容量 (Context Window)」調小為 4096 或 2048。\n"
                            f"2. 若為 NVIDIA RTX 50 系列顯卡 (Blackwell)，系統已自動設置 OLLAMA_FLASH_ATTENTION=false。\n"
                            f"3. 可在終端機執行 `ollama stop {self.config.model}` 釋放顯存後重新發送。\n\n"
                            f"原始錯誤細節：{err_str}"
                        )
                        yield LLMResponseChunk(type="error", content=msg)
                        return

                    yield LLMResponseChunk(type="error", content=f"Ollama Error ({response.status_code}): {err_str}")
                    return

            except Exception as e:
                _OLLAMA_BASE_CACHE.pop((self.config.base_url or "").strip().rstrip("/"), None)
                yield LLMResponseChunk(type="error", content=f"Ollama stream error: {str(e)}")

    async def _stream_anthropic(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None
    ) -> AsyncGenerator[LLMResponseChunk, None]:
        # Anthropic standard endpoint
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self.config.api_key or "",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        }
        
        # Format messages for Anthropic (extract system message)
        system_prompt = ""
        anthropic_msgs = []
        def _append(role: str, blocks: List[Dict[str, Any]]):
            # Anthropic only accepts alternating user/assistant turns; merge consecutive same-role turns
            if anthropic_msgs and anthropic_msgs[-1]["role"] == role:
                anthropic_msgs[-1]["content"].extend(blocks)
            else:
                anthropic_msgs.append({"role": role, "content": blocks})

        for m in messages:
            role = m.get("role")
            text = m.get("content") or ""
            if role == "system":
                system_prompt += text + "\n"
            elif role == "tool":
                # Tool results must go back as tool_result blocks inside a user turn
                _append("user", [{
                    "type": "tool_result",
                    "tool_use_id": m.get("tool_call_id") or "",
                    "content": text or "(empty)"
                }])
            elif role == "assistant":
                blocks: List[Dict[str, Any]] = []
                if text:
                    blocks.append({"type": "text", "text": text})
                for tc in m.get("tool_calls") or []:
                    fn = tc.get("function", {})
                    args = fn.get("arguments", {})
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except Exception:
                            args = {"raw": args}
                    blocks.append({
                        "type": "tool_use",
                        "id": tc.get("id") or f"toolu_{uuid.uuid4().hex[:12]}",
                        "name": fn.get("name"),
                        "input": args if isinstance(args, dict) else {"value": args}
                    })
                if blocks:
                    _append("assistant", blocks)
            else:
                blocks = []
                for img in m.get("images") or []:
                    media_type, clean_b64 = split_image_payload(img)
                    blocks.append({
                        "type": "image",
                        "source": {"type": "base64", "media_type": media_type, "data": clean_b64}
                    })
                blocks.append({"type": "text", "text": text or " "})
                _append("user", blocks)

        temp = max(0.0, min(1.0, float(self.config.temperature if self.config.temperature is not None else 0.7)))
        payload: Dict[str, Any] = {
            "model": self.config.model or "claude-3-5-sonnet-20241022",
            "messages": anthropic_msgs,
            "max_tokens": self.config.max_tokens or 4096,
            "temperature": temp,
            "stream": True
        }
        if system_prompt:
            payload["system"] = system_prompt.strip()

        # Tools formatting for Anthropic
        if tools:
            anthropic_tools = []
            for t in tools:
                fn = t.get("function", {})
                anthropic_tools.append({
                    "name": fn.get("name"),
                    "description": fn.get("description", ""),
                    "input_schema": fn.get("parameters", {"type": "object", "properties": {}})
                })
            payload["tools"] = anthropic_tools

        timeout = httpx.Timeout(120.0, connect=10.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                async with client.stream("POST", url, headers=headers, json=payload) as response:
                    if response.status_code != 200:
                        err_text = await response.aread()
                        yield LLMResponseChunk(type="error", content=f"Anthropic Error ({response.status_code}): {err_text.decode('utf-8', errors='ignore')}")
                        return

                    current_tool_id = None
                    current_tool_name = None
                    current_tool_args_str = ""
                    last_stop_reason = None

                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        data_str = line[6:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            ev = json.loads(data_str)
                        except Exception:
                            continue

                        ev_type = ev.get("type")
                        if ev_type == "content_block_start":
                            cb = ev.get("content_block", {})
                            if cb.get("type") == "tool_use":
                                current_tool_id = cb.get("id")
                                current_tool_name = cb.get("name")
                                current_tool_args_str = ""
                        elif ev_type == "content_block_delta":
                            delta = ev.get("delta", {})
                            if delta.get("type") == "text_delta":
                                yield LLMResponseChunk(type="token", content=delta.get("text", ""))
                            elif delta.get("type") == "input_json_delta":
                                current_tool_args_str += delta.get("partial_json", "")
                        elif ev_type == "content_block_stop":
                            if current_tool_name:
                                try:
                                    args = json.loads(current_tool_args_str) if current_tool_args_str else {}
                                except Exception:
                                    args = {"raw": current_tool_args_str}
                                yield LLMResponseChunk(
                                    type="tool_call",
                                    tool_name=current_tool_name,
                                    tool_args=args,
                                    tool_call_id=current_tool_id
                                )
                                current_tool_name = None
                        elif ev_type == "message_delta":
                            delta = ev.get("delta", {})
                            if delta.get("stop_reason"):
                                last_stop_reason = delta.get("stop_reason")
                        elif ev_type == "message_stop":
                            yield LLMResponseChunk(
                                type="done",
                                metadata={"finish_reason": "length" if last_stop_reason == "max_tokens" else "stop"}
                            )

            except Exception as e:
                yield LLMResponseChunk(type="error", content=f"Anthropic stream error: {str(e)}")

    async def _stream_gemini(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None
    ) -> AsyncGenerator[LLMResponseChunk, None]:
        # Google Gemini REST streamGenerateContent
        raw_model = self.config.model or "gemini-2.5-flash"
        clean_model = raw_model.replace("models/", "").strip()

        # Automatic aliases for expired, experimental or renamed model identifiers
        model_aliases = {
            "gemini-2.0-flash-exp": "gemini-2.5-flash",
            "gemini-2.0-flash-exp-001": "gemini-2.5-flash",
            "gemini-2.0-flash": "gemini-2.5-flash",
            "gemini-1.5-flash-latest": "gemini-flash-latest",
            "gemini-1.5-pro-latest": "gemini-pro-latest",
            "gemini-1.5-flash": "gemini-flash-latest",
            "gemini-1.5-pro": "gemini-pro-latest",
        }
        model_name = model_aliases.get(clean_model, clean_model)
        api_key = self.config.api_key or ""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:streamGenerateContent?key={api_key}&alt=sse"

        # Transform messages to Gemini format (merging consecutive same-role turns)
        contents = []
        system_instruction = None

        def _append_gemini(g_role: str, g_parts: List[Dict[str, Any]]):
            if not g_parts:
                return
            if contents and contents[-1]["role"] == g_role:
                contents[-1]["parts"].extend(g_parts)
            else:
                contents.append({"role": g_role, "parts": g_parts})

        for m in messages:
            role = m.get("role")
            text = m.get("content", "")
            if role == "system":
                system_instruction = {"parts": [{"text": text}]}
            elif role == "assistant":
                parts = []
                if text:
                    parts.append({"text": text})
                if m.get("tool_calls"):
                    for tc in m["tool_calls"]:
                        fn = tc.get("function", {})
                        args = fn.get("arguments", {})
                        if isinstance(args, str):
                            try:
                                args = json.loads(args)
                            except Exception:
                                args = {"raw": args}
                        parts.append({
                            "functionCall": {
                                "name": fn.get("name"),
                                "args": args
                            }
                        })
                _append_gemini("model", parts)
            elif role == "tool":
                _append_gemini("user", [{
                    "text": f"[工具執行結果 (來自 {m.get('name', 'tool')} )]:\n{text}"
                }])
            else:
                user_parts: List[Dict[str, Any]] = []
                if text:
                    user_parts.append({"text": text})
                if m.get("images"):
                    for img in m["images"]:
                        media_type, clean_b64 = split_image_payload(img)
                        user_parts.append({
                            "inline_data": {
                                "mime_type": media_type,
                                "data": clean_b64
                            }
                        })
                if not user_parts:
                    user_parts.append({"text": " "})
                _append_gemini("user", user_parts)

        temp = float(self.config.temperature if self.config.temperature is not None else 0.7)
        generation_cfg: Dict[str, Any] = {
            "temperature": temp
        }
        if temp <= 0.3:
            generation_cfg["topP"] = 0.2
        elif temp >= 0.9:
            generation_cfg["topP"] = 0.95

        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_cfg
        }
        if system_instruction:
            payload["systemInstruction"] = system_instruction

        # Add tools function declarations if provided
        if tools:
            func_decls = []
            for t in tools:
                fn = t.get("function", {})
                func_decls.append({
                    "name": fn.get("name"),
                    "description": fn.get("description", ""),
                    "parameters": fn.get("parameters", {"type": "object", "properties": {}})
                })
            if func_decls:
                payload["tools"] = [{"functionDeclarations": func_decls}]

        timeout = httpx.Timeout(120.0, connect=10.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                async with client.stream("POST", url, json=payload) as response:
                    if response.status_code != 200:
                        err_text = await response.aread()
                        err_str = err_text.decode('utf-8', errors='ignore')
                        if response.status_code == 404:
                            yield LLMResponseChunk(
                                type="error",
                                content=f"Gemini 模型 '{raw_model}' 在目前 API 版本中不存在或已過期 (HTTP 404)。\n"
                                        f"建議切換為現行可用模型：'gemini-2.5-flash'、'gemini-flash-latest' 或 'gemini-pro-latest'。\n"
                                        f"API 回應: {err_str}"
                            )
                        else:
                            yield LLMResponseChunk(type="error", content=f"Gemini Error ({response.status_code}): {err_str}")
                        return

                    last_finish_reason = "stop"
                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        data_str = line[6:].strip()
                        try:
                            data = json.loads(data_str)
                        except Exception:
                            continue

                        candidates = data.get("candidates", [])
                        if candidates:
                            fr = candidates[0].get("finishReason")
                            if fr in ("MAX_TOKENS", "LENGTH"):
                                last_finish_reason = "length"
                            parts = candidates[0].get("content", {}).get("parts", [])
                            for p in parts:
                                # Check if part is reasoning / thought
                                if p.get("thought"):
                                    yield LLMResponseChunk(type="thought", content=p.get("text", ""))
                                elif "text" in p:
                                    yield LLMResponseChunk(type="token", content=p["text"])

                                if "functionCall" in p:
                                    fc = p["functionCall"]
                                    yield LLMResponseChunk(
                                        type="tool_call",
                                        tool_name=fc.get("name"),
                                        tool_args=fc.get("args", {}),
                                        tool_call_id=f"gemini_{uuid.uuid4().hex[:12]}"
                                    )

                    yield LLMResponseChunk(
                        type="done",
                        metadata={"finish_reason": last_finish_reason}
                    )
            except Exception as e:
                yield LLMResponseChunk(type="error", content=f"Gemini stream error: {str(e)}")
