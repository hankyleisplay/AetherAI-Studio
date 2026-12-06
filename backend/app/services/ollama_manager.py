"""Start, check and stop the local Ollama server, stream live logs, warm models, and pull models.

- When Ollama is not answering at a local address, Aether starts `ollama serve` in the background (no window)
  and captures its stdout/stderr into a live ring buffer exposed via SSE (`/api/ollama/logs/stream`).
- When Aether shuts down it stops the Ollama it started (an Ollama the user started is never touched).
- `warmup_model` pre-loads the active model into VRAM at startup or model switch so the first message replies instantly.
"""
import asyncio
from collections import deque
import json
import os
import platform
import shutil
import subprocess
import threading
import time
from typing import Any, AsyncGenerator, Deque, Dict, List, Optional, Set, Tuple
from urllib.parse import urlsplit

import httpx

from backend.app.config import DATA_DIR
from backend.app.llm.provider import direct_connection_kwargs, ollama_base_candidates

PID_FILE = DATA_DIR / "ollama_autostart.pid"
LOG_FILE = DATA_DIR / "ollama_autostart.log"
START_TIMEOUT_SECONDS = 25

# Ordered from largest to smallest: the first whose memory need fits is recommended
MODEL_CHOICES: List[Dict[str, Any]] = [
    {"name": "qwen3:14b", "size_gb": 9.3, "min_vram_gb": 12.0, "label": "Qwen3 14B"},
    {"name": "qwen3:8b", "size_gb": 5.2, "min_vram_gb": 7.0, "label": "Qwen3 8B"},
    {"name": "qwen3:4b", "size_gb": 2.5, "min_vram_gb": 3.5, "label": "Qwen3 4B"},
    {"name": "qwen3:1.7b", "size_gb": 1.4, "min_vram_gb": 0.0, "label": "Qwen3 1.7B"},
]

_lock = asyncio.Lock()
_started: Optional[subprocess.Popen] = None
_adopted_pid: Optional[int] = None

# Live log ring buffer & SSE subscribers
_LOG_BUFFER: Deque[Dict[str, Any]] = deque(maxlen=250)
_LOG_LOCK = threading.Lock()
_LOG_SUBSCRIBERS: Set[Tuple[asyncio.AbstractEventLoop, "asyncio.Queue[Dict[str, Any]]"]] = set()

# Warmup state
_WARMED_KEY: Optional[Tuple[str, str, int]] = None
_WARMING_UP: bool = False
_ACTIVE_MODEL: str = ""

OLLAMA_LOG_I18N: Dict[str, Dict[str, str]] = {
    "zh-TW": {
        "starting_engine": "[Aether] 正在啟動本機 Ollama 引擎 ({host})...",
        "start_failed": "[Aether] 啟動 Ollama 失敗：{error}",
        "ready": "[Aether] Ollama 引擎已就緒於 {base_url}",
        "warmup_start": "[Aether] 正在預熱載入模型 {model} (ctx={num_ctx}) 至記憶體...",
        "warmup_unreachable": "[Aether] 無法連線 Ollama，略過模型 {model} 預熱",
        "warmup_done": "[Aether] 模型 {model} 預熱完成，已常駐記憶體 ({elapsed}s)",
        "warmup_http_error": "[Aether] 模型 {model} 預熱返回 HTTP {status_code}",
        "warmup_error": "[Aether] 模型 {model} 預熱異常：{error}",
        "stopped": "[Aether] 已關閉 Aether 啟動的 Ollama 引擎",
        "pull_start": "[Aether] 開始下載模型 {model}...",
        "pull_failed": "[Aether] 下載 {model} 失敗 ({status_code}): {body}",
        "pull_error": "[Aether] 下載 {model} 發生錯誤: {error}",
        "pull_done": "[Aether] 模型 {model} 下載與校驗完成",
    },
    "zh-CN": {
        "starting_engine": "[Aether] 正在启动本地 Ollama 引擎 ({host})...",
        "start_failed": "[Aether] 启动 Ollama 失败：{error}",
        "ready": "[Aether] Ollama 引擎已就绪于 {base_url}",
        "warmup_start": "[Aether] 正在预热加载模型 {model} (ctx={num_ctx}) 至内存...",
        "warmup_unreachable": "[Aether] 无法连接 Ollama，跳过模型 {model} 预热",
        "warmup_done": "[Aether] 模型 {model} 预热完成，已常驻内存 ({elapsed}s)",
        "warmup_http_error": "[Aether] 模型 {model} 预热返回 HTTP {status_code}",
        "warmup_error": "[Aether] 模型 {model} 预热异常：{error}",
        "stopped": "[Aether] 已关闭 Aether 启动的 Ollama 引擎",
        "pull_start": "[Aether] 开始下载模型 {model}...",
        "pull_failed": "[Aether] 下载 {model} 失败 ({status_code}): {body}",
        "pull_error": "[Aether] 下载 {model} 发生错误: {error}",
        "pull_done": "[Aether] 模型 {model} 下载与校验完成",
    },
    "en": {
        "starting_engine": "[Aether] Starting local Ollama engine ({host})...",
        "start_failed": "[Aether] Failed to start Ollama: {error}",
        "ready": "[Aether] Ollama engine ready at {base_url}",
        "warmup_start": "[Aether] Warming up model {model} (ctx={num_ctx}) into memory...",
        "warmup_unreachable": "[Aether] Cannot reach Ollama; skipping warmup for {model}",
        "warmup_done": "[Aether] Model {model} warmed up and resident in memory ({elapsed}s)",
        "warmup_http_error": "[Aether] Model {model} warmup returned HTTP {status_code}",
        "warmup_error": "[Aether] Model {model} warmup error: {error}",
        "stopped": "[Aether] Stopped the Ollama engine started by Aether",
        "pull_start": "[Aether] Starting download for model {model}...",
        "pull_failed": "[Aether] Failed to download {model} ({status_code}): {body}",
        "pull_error": "[Aether] Error downloading {model}: {error}",
        "pull_done": "[Aether] Model {model} downloaded and verified",
    },
    "ja": {
        "starting_engine": "[Aether] ローカル Ollama エンジンを起動しています ({host})...",
        "start_failed": "[Aether] Ollama の起動に失敗しました：{error}",
        "ready": "[Aether] Ollama エンジンの準備が完了しました ({base_url})",
        "warmup_start": "[Aether] モデル {model} (ctx={num_ctx}) をメモリへプリロード中...",
        "warmup_unreachable": "[Aether] Ollama に接続できないため {model} のウォームアップをスキップしました",
        "warmup_done": "[Aether] モデル {model} のウォームアップが完了しメモリに常駐しました ({elapsed}s)",
        "warmup_http_error": "[Aether] モデル {model} のウォームアップが HTTP {status_code} を返しました",
        "warmup_error": "[Aether] モデル {model} のウォームアップ例外：{error}",
        "stopped": "[Aether] Aether が起動した Ollama エンジンを停止しました",
        "pull_start": "[Aether] モデル {model} のダウンロードを開始しています...",
        "pull_failed": "[Aether] {model} のダウンロードに失敗しました ({status_code}): {body}",
        "pull_error": "[Aether] {model} のダウンロード中にエラーが発生しました: {error}",
        "pull_done": "[Aether] モデル {model} のダウンロードと検証が完了しました",
    },
}


def format_log_entry(entry: Any, lang: str = "zh-TW") -> Dict[str, Any]:
    """Render a structured or raw log entry into the requested language."""
    if isinstance(entry, str):
        return {"text": entry, "key": None}
    key = entry.get("key")
    if key:
        table = OLLAMA_LOG_I18N.get(lang) or OLLAMA_LOG_I18N["zh-TW"]
        tpl = table.get(key) or OLLAMA_LOG_I18N["en"].get(key) or entry.get("raw") or key
        try:
            text = tpl.format(**(entry.get("params") or {}))
        except Exception:
            text = tpl
        return {"text": text, "key": key}
    return {"text": str(entry.get("raw") or ""), "key": None}


def _emit_log_entry(entry: Dict[str, Any], write_to_file: bool = True) -> None:
    text = format_log_entry(entry, "zh-TW")["text"].rstrip("\r\n")
    if not text:
        return
    with _LOG_LOCK:
        _LOG_BUFFER.append(entry)
        subs = list(_LOG_SUBSCRIBERS)
    if write_to_file:
        try:
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(LOG_FILE, "a", encoding="utf-8", errors="replace") as f:
                f.write(text + "\n")
        except OSError:
            pass
    for loop, q in subs:
        try:
            loop.call_soon_threadsafe(q.put_nowait, entry)
        except Exception:
            pass


def _emit_event(key: str, write_to_file: bool = True, **params: Any) -> None:
    _emit_log_entry({"key": key, "params": params}, write_to_file=write_to_file)


def _emit_log(line: str, write_to_file: bool = True) -> None:
    """Append a raw line (e.g. Ollama stdout) to the live log buffer and active SSE subscribers."""
    clean = (line or "").rstrip("\r\n")
    if not clean:
        return
    _emit_log_entry({"raw": clean}, write_to_file=write_to_file)


def _pump_ollama_output(proc: subprocess.Popen) -> None:
    """Drain `ollama serve` stdout/stderr in a daemon thread so the pipe never blocks."""
    stream = proc.stdout
    if stream is None:
        return
    try:
        for raw_line in iter(stream.readline, ""):
            if not raw_line:
                break
            _emit_log(raw_line, write_to_file=True)
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


def get_recent_log_events(limit: int = 80, lang: str = "zh-TW") -> List[Dict[str, Any]]:
    """Return recent log events rendered in `lang`."""
    with _LOG_LOCK:
        if _LOG_BUFFER:
            entries = list(_LOG_BUFFER)[-limit:]
            return [format_log_entry(e, lang) for e in entries]
    try:
        if LOG_FILE.exists():
            lines = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
            return [{"text": ln, "key": None} for ln in lines[-limit:]]
    except OSError:
        pass
    return []


def get_recent_logs(limit: int = 80, lang: str = "zh-TW") -> List[str]:
    """Return recent lines as formatted strings."""
    return [ev["text"] for ev in get_recent_log_events(limit, lang=lang)]


async def subscribe_log_events(lang: str = "zh-TW") -> AsyncGenerator[Dict[str, Any], None]:
    """Yield live log events ({text, key}) localized to `lang`."""
    loop = asyncio.get_running_loop()
    q: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=256)
    entry = (loop, q)
    with _LOG_LOCK:
        _LOG_SUBSCRIBERS.add(entry)
    try:
        while True:
            item = await q.get()
            yield format_log_entry(item, lang)
    finally:
        with _LOG_LOCK:
            _LOG_SUBSCRIBERS.discard(entry)


async def subscribe_logs(lang: str = "zh-TW") -> AsyncGenerator[str, None]:
    """Yield live log lines as strings."""
    async for ev in subscribe_log_events(lang=lang):
        yield ev["text"]


def get_runtime_status() -> Dict[str, Any]:
    """Report current Ollama runtime & warmup state for Background Tasks UI."""
    running = (_started is not None and _started.poll() is None) or (
        _adopted_pid is not None and _process_alive(_adopted_pid)
    )
    with _LOG_LOCK:
        log_count = len(_LOG_BUFFER)
    return {
        "running": running,
        "warming_up": _WARMING_UP,
        "active_model": _ACTIVE_MODEL,
        "warmed": _WARMED_KEY is not None,
        "log_count": log_count,
    }


def autostart_enabled() -> bool:
    return os.environ.get("AETHER_OLLAMA_AUTOSTART", "1").strip().lower() not in ("0", "false", "no", "off")


def _is_local(base_url: str) -> bool:
    return bool(direct_connection_kwargs(base_url))


def find_ollama_executable() -> Optional[str]:
    override = os.environ.get("AETHER_OLLAMA_PATH")
    if override and os.path.isfile(override):
        return override
    found = shutil.which("ollama")
    if found:
        return found
    candidates: List[str] = []
    system = platform.system()
    if system == "Windows":
        local = os.environ.get("LOCALAPPDATA", "")
        candidates += [
            os.path.join(local, "Programs", "Ollama", "ollama.exe"),
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Ollama", "ollama.exe"),
        ]
    elif system == "Darwin":
        candidates += [
            "/Applications/Ollama.app/Contents/Resources/ollama",
            "/opt/homebrew/bin/ollama",
            "/usr/local/bin/ollama",
        ]
    else:
        candidates += ["/usr/local/bin/ollama", "/usr/bin/ollama"]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


async def reachable_base(base_url: str, timeout: float = 2.0) -> Optional[str]:
    """The first address (configured, then OLLAMA_HOST) where Ollama answers, or None."""
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=min(timeout, 1.5)),
        **direct_connection_kwargs(base_url),
    ) as client:
        for base in ollama_base_candidates(base_url):
            try:
                r = await client.get(f"{base}/api/version")
                if r.status_code == 200:
                    return base
            except httpx.HTTPError:
                continue
    return None


def _listen_address(base_url: str) -> str:
    """host:port for OLLAMA_HOST so the server listens where Aether is configured to connect."""
    base = ollama_base_candidates(base_url)[0]
    parts = urlsplit(base)
    host = parts.hostname or "127.0.0.1"
    if ":" in host:
        host = f"[{host}]"
    return f"{host}:{parts.port or 11434}"


def _process_alive(pid: int) -> bool:
    try:
        import psutil
        p = psutil.Process(pid)
        if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
            return False
        return "ollama" in p.name().lower() or any("ollama" in part.lower() for part in p.cmdline())
    except Exception:
        return False


def _adopt_previous() -> None:
    """An Ollama started by an earlier Aether that was killed (not shut down) is still ours to stop later."""
    global _adopted_pid
    if _started is not None or _adopted_pid is not None or not PID_FILE.exists():
        return
    try:
        pid = int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        pid = 0
    if pid and _process_alive(pid):
        _adopted_pid = pid
    else:
        PID_FILE.unlink(missing_ok=True)


def _log_tail(lines: int = 6) -> str:
    recent = get_recent_logs(lines)
    return "\n".join(recent[-lines:]) if recent else ""


async def ensure_running(base_url: str, wait: bool = True) -> Dict[str, Any]:
    """Make sure Ollama answers at `base_url`, starting it if needed."""
    global _started
    found = await reachable_base(base_url)
    if found:
        return {"status": "running", "base_url": found, "started_by_aether": started_by_aether()}
    if not _is_local(base_url):
        return {
            "status": "remote",
            "base_url": base_url,
            "error": "Ollama 端點不在這台電腦上，無法自動啟動，請到該主機開啟 Ollama。",
        }
    if not autostart_enabled():
        return {"status": "disabled", "base_url": base_url}

    async with _lock:
        found = await reachable_base(base_url)
        if found:
            return {"status": "running", "base_url": found, "started_by_aether": started_by_aether()}

        if _started is None or _started.poll() is not None:
            exe = find_ollama_executable()
            if not exe:
                return {
                    "status": "not_installed",
                    "base_url": base_url,
                    "download_url": "https://ollama.com/download",
                }
            env = dict(os.environ)
            env["OLLAMA_HOST"] = _listen_address(base_url)
            env.setdefault("OLLAMA_FLASH_ATTENTION", "false")
            kwargs: Dict[str, Any] = {}
            if os.name == "nt":
                kwargs["creationflags"] = (
                    getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                )
            else:
                kwargs["start_new_session"] = True
            try:
                LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
                _emit_event("starting_engine", host=env["OLLAMA_HOST"])
                _started = subprocess.Popen(
                    [exe, "serve"],
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    **kwargs,
                )
                PID_FILE.write_text(str(_started.pid))
                threading.Thread(target=_pump_ollama_output, args=(_started,), daemon=True).start()
                print(f"[Ollama] 已在背景啟動 Ollama（PID {_started.pid}，{env['OLLAMA_HOST']}）")
            except OSError as e:
                _started = None
                _emit_event("start_failed", error=str(e))
                return {"status": "failed", "base_url": base_url, "error": f"無法啟動 Ollama：{e}"}

        if not wait:
            return {"status": "starting", "base_url": base_url}

        deadline = time.monotonic() + START_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            await asyncio.sleep(0.4)
            found = await reachable_base(base_url, timeout=1.0)
            if found:
                try:
                    from backend.app.llm.provider import clear_probe_cache
                    clear_probe_cache()
                except Exception:
                    pass
                _emit_event("ready", base_url=found)
                return {"status": "started", "base_url": found, "started_by_aether": True}
            if _started is not None and _started.poll() is not None:
                tail = _log_tail()
                _forget_started()
                return {
                    "status": "failed",
                    "base_url": base_url,
                    "error": "Ollama 啟動後立即結束" + (f"：\n{tail}" if tail else ""),
                }
        return {
            "status": "failed",
            "base_url": base_url,
            "error": f"Ollama 在 {START_TIMEOUT_SECONDS} 秒內沒有回應" + (f"：\n{_log_tail()}" if _log_tail() else ""),
        }


async def warmup_model(base_url: str, model: str, context_window: int = 4096) -> bool:
    """Pre-load the active Ollama model into VRAM/RAM so the first chat prompt responds immediately."""
    global _WARMED_KEY, _WARMING_UP, _ACTIVE_MODEL
    model = (model or "").strip()
    if not model:
        return False
    num_ctx = context_window if context_window and context_window > 0 else 4096
    key = (base_url.rstrip("/"), model, num_ctx)
    if _WARMED_KEY == key:
        return True

    _WARMING_UP = True
    _ACTIVE_MODEL = model
    _emit_event("warmup_start", model=model, num_ctx=num_ctx)
    t0 = time.monotonic()
    try:
        found = await reachable_base(base_url, timeout=2.0)
        if not found:
            _WARMING_UP = False
            _emit_event("warmup_unreachable", model=model)
            return False
        timeout = httpx.Timeout(90.0, connect=3.0)
        async with httpx.AsyncClient(timeout=timeout, **direct_connection_kwargs(found)) as client:
            resp = await client.post(
                f"{found}/api/chat",
                json={
                    "model": model,
                    "messages": [],
                    "keep_alive": "30m",
                    "options": {"num_ctx": num_ctx},
                },
            )
            if resp.status_code == 200:
                elapsed = f"{time.monotonic() - t0:.1f}"
                _WARMED_KEY = (found.rstrip("/"), model, num_ctx)
                _WARMING_UP = False
                _emit_event("warmup_done", model=model, elapsed=elapsed)
                return True
            _WARMING_UP = False
            _emit_event("warmup_http_error", model=model, status_code=resp.status_code)
            return False
    except Exception as e:
        _WARMING_UP = False
        _emit_event("warmup_error", model=model, error=str(e))
        return False
    finally:
        _WARMING_UP = False


def started_by_aether() -> bool:
    _adopt_previous()
    return (_started is not None and _started.poll() is None) or (_adopted_pid is not None and _process_alive(_adopted_pid))


def _forget_started() -> None:
    global _started, _adopted_pid, _WARMED_KEY
    _started = None
    _adopted_pid = None
    _WARMED_KEY = None
    PID_FILE.unlink(missing_ok=True)


def stop_started() -> bool:
    """Stop the Ollama this app started (with the model runners it spawned). Returns True if one was stopped."""
    _adopt_previous()
    pid = _started.pid if _started is not None and _started.poll() is None else _adopted_pid
    if not pid:
        _forget_started()
        return False
    try:
        import psutil
        parent = psutil.Process(pid)
        procs = parent.children(recursive=True) + [parent]
        for p in procs:
            try:
                p.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(procs, timeout=5)
        for p in alive:
            try:
                p.kill()
            except psutil.Error:
                pass
        _emit_event("stopped")
        print("[Ollama] 已關閉 Aether 啟動的 Ollama")
        return True
    except Exception as e:
        print(f"[Ollama] 關閉 Ollama 時發生問題：{e}")
        return False
    finally:
        _forget_started()


def recommend_model(hardware: Dict[str, Any]) -> Dict[str, Any]:
    """Pick the largest model that fits: GPU memory when there is a GPU, otherwise a share of system RAM."""
    if hardware.get("gpu_detected") and hardware.get("vram_total_gb"):
        budget = float(hardware["vram_total_gb"])
        basis, memory_gb = "gpu", budget
    else:
        memory_gb = float(hardware.get("ram_total_gb") or 0)
        budget = min(memory_gb / 4, 4.0)
        basis = "cpu"
    choice = next(m for m in MODEL_CHOICES if budget >= m["min_vram_gb"])
    return {**choice, "basis": basis, "memory_gb": round(memory_gb)}


async def installed_models(base_url: str) -> List[str]:
    async with httpx.AsyncClient(timeout=5.0, **direct_connection_kwargs(base_url)) as client:
        r = await client.get(f"{base_url}/api/tags")
        r.raise_for_status()
        return [m.get("name") for m in r.json().get("models", []) if m.get("name")]


async def pull_model(base_url: str, name: str) -> AsyncGenerator[Dict[str, Any], None]:
    """Download a model, yielding {"status", "completed", "total", "percent"} as Ollama reports progress."""
    _emit_event("pull_start", model=name)
    timeout = httpx.Timeout(None, connect=5.0)
    async with httpx.AsyncClient(timeout=timeout, **direct_connection_kwargs(base_url)) as client:
        async with client.stream("POST", f"{base_url}/api/pull", json={"model": name, "stream": True}) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", errors="replace")
                _emit_event("pull_failed", model=name, status_code=resp.status_code, body=body[:200])
                yield {"status": "error", "error": f"Ollama 回應 {resp.status_code}：{body[:300]}"}
                return
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if data.get("error"):
                    _emit_event("pull_error", model=name, error=str(data["error"]))
                    yield {"status": "error", "error": data["error"]}
                    return
                total = data.get("total") or 0
                completed = data.get("completed") or 0
                status = data.get("status", "")
                if status == "success":
                    _emit_event("pull_done", model=name)
                yield {
                    "status": status,
                    "completed": completed,
                    "total": total,
                    "percent": round(completed * 100 / total, 1) if total else None,
                }
