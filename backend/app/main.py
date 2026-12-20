import os
import time
import asyncio
import subprocess
# Prevent Blackwell/RTX 50 CUDA shared object initialization failure in Ollama
if "OLLAMA_FLASH_ATTENTION" not in os.environ:
    os.environ["OLLAMA_FLASH_ATTENTION"] = "false"
import json
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Dict, Any, List, Optional
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from sse_starlette.sse import EventSourceResponse
from pydantic import BaseModel

from backend.app.config import settings, BASE_DIR, get_effective_workspace_dir, child_process_env, shell_command_in
from backend.app.storage.database import db
from backend.app.tools.registry import registry
from backend.app.llm.provider import UnifiedLLMClient, ModelConfig
from backend.app.agent.core import AgentOrchestrator
from backend.app.coding.agent import CodingAgent, resolve_approval, request_stop
from backend.app.computer import (
    ComputerAgent,
    ComputerToolset,
    DisplayUnavailableError,
    active_session_ids as active_computer_sessions,
    capture_screen as computer_capture_screen,
    delete_session_captures,
    diagnose_environment as computer_diagnose,
    emergency_stop_all as emergency_stop_computer,
    get_active_window as computer_active_window,
    get_capabilities as computer_capabilities,
    get_capture_path as computer_capture_path,
    get_computer_config,
    has_display as computer_has_display,
    overlay_manager,
    repair_environment as computer_repair,
    request_stop as request_computer_stop,
    resolve_approval as resolve_computer_approval,
    save_computer_config,
)
from backend.app.services.telegram_bridge import telegram_bridge
from backend.app.services import access, desktop_session, ollama_manager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Load persisted tool states & start Telegram Bridge if configured
    try:
        disabled = db.get_setting("disabled_tools") or []
        registry.load_persisted_state(disabled)
    except Exception as e:
        print(f"[ToolRegistry] Startup warning: {e}")
    try:
        await telegram_bridge.start()
    except Exception as e:
        print(f"[TelegramBridge] Startup warning: {e}")
    try:
        from backend.app.services.media import recover_interrupted_jobs
        recover_interrupted_jobs()
    except Exception as e:
        print(f"[Media] Startup warning: {e}")
    desktop_watch = asyncio.create_task(desktop_session.watch())
    # Using a local Ollama model should not require starting Ollama by hand: bring it up in the background
    # and pre-warm the configured model into VRAM/RAM so the first chat prompt responds immediately.
    ollama_start = None
    try:
        saved_cfg = db.get_setting("active_model_config") or {}
        if (saved_cfg.get("provider") or "ollama") == "ollama" and ollama_manager.autostart_enabled():
            async def _startup_ollama_and_warm():
                base_u = saved_cfg.get("base_url") or "http://127.0.0.1:11434"
                res = await ollama_manager.ensure_running(base_u)
                model_n = (saved_cfg.get("model") or "").strip()
                if model_n and res.get("status") in ("running", "started"):
                    await ollama_manager.warmup_model(
                        res.get("base_url") or base_u,
                        model_n,
                        saved_cfg.get("context_window") or 4096,
                    )

            ollama_start = asyncio.create_task(_startup_ollama_and_warm())
    except Exception as e:
        print(f"[Ollama] Startup warning: {e}")
    yield
    desktop_watch.cancel()
    if ollama_start and not ollama_start.done():
        ollama_start.cancel()
    try:
        emergency_stop_computer()
        overlay_manager.stop()
    except Exception as e:
        print(f"[ComputerControl] Shutdown warning: {e}")
    # Stop background coding servers & the Ollama this app started; frees ports & GPU memory
    try:
        from backend.app.coding.tools import stop_all_background_processes
        await asyncio.to_thread(stop_all_background_processes)
    except Exception as e:
        print(f"[BackgroundProcess] Shutdown warning: {e}")
    try:
        await asyncio.to_thread(ollama_manager.stop_started)
    except Exception as e:
        print(f"[Ollama] Shutdown warning: {e}")
    # Shutdown
    try:
        await telegram_bridge.stop()
    except Exception as e:
        print(f"[TelegramBridge] Shutdown warning: {e}")

app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)

# CORS: only the Vite dev server needs cross-origin access. A wildcard here let any website the user
# visited call this API from their browser (the request comes from localhost, so it skipped the PIN too).
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}
EXTRA_ORIGINS = {o.strip().rstrip("/").lower() for o in os.environ.get("AETHER_ALLOWED_ORIGINS", "").split(",") if o.strip()}
ALLOWED_ORIGINS = DEV_ORIGINS | EXTRA_ORIGINS

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ================= Web Access PIN enforcement =================
# The PIN used to be checked only by the frontend, so any remote client could call the terminal,
# file and git APIs directly. Enforce it server-side for every non-local /api request.
PIN_EXEMPT_PATHS = {"/api/health", "/api/auth/status", "/api/auth/verify-pin"}
# Remote requests while no PIN is set: everything except these is refused
REMOTE_SETUP_PATHS = {"/api/health", "/api/auth/status"}
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
PROXY_HEADERS = ("cf-connecting-ip", "x-forwarded-for", "x-real-ip", "forwarded")

def _host_name(value: str) -> str:
    """Hostname without the port from a Host-style header value ('[::1]:8000', 'localhost:8000')."""
    value = (value or "").strip().lower()
    if value.startswith("["):
        return value[1:value.find("]")] if "]" in value else value
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value

def _is_local_request(request: Request) -> bool:
    # Cloudflare Tunnel / reverse proxies connect from localhost, so a proxy header means remote
    if any(h in request.headers for h in PROXY_HEADERS):
        return False
    host = request.client.host if request.client else ""
    if host not in LOCAL_HOSTS:
        return False
    # A loopback connection asking for some other host name is a header-less proxy or DNS rebinding
    return _host_name(request.headers.get("host", "")) in LOCAL_HOSTS

def _request_authorized(request: Request) -> bool:
    """A remote request is allowed with a session token from /api/auth/verify-pin (header or cookie) or, for
    scripts, the PIN itself in x-access-pin."""
    token = request.headers.get("x-access-token") or request.cookies.get("aether_access_token")
    if access.token_valid(token):
        return True
    pin_header = request.headers.get("x-access-pin")
    return bool(pin_header) and access.check_pin(pin_header)

def _origin_allowed(request: Request) -> bool:
    """Reject browser requests made by another site (CSRF). Requests without an Origin header are not a browser
    calling across sites, so curl, the Telegram bridge and plain same-origin GETs are unaffected."""
    origin = request.headers.get("origin")
    if not origin:
        # Cross-site requests made without CORS (<img>, form GET) carry no Origin but do say where they come from
        return (request.headers.get("sec-fetch-site") or "").lower() not in ("cross-site", "same-site")
    origin = origin.strip().rstrip("/").lower()
    if origin in ALLOWED_ORIGINS:
        return True
    netloc = urlsplit(origin).netloc
    if not netloc:
        return False  # "null": sandboxed iframes, file:// and data: pages
    own_hosts = {h.strip().lower() for h in (
        request.headers.get("host", ""), *request.headers.get("x-forwarded-host", "").split(",")) if h.strip()}
    return netloc in own_hosts

@app.middleware("http")
async def enforce_web_access_pin(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and request.method != "OPTIONS":
        if not _origin_allowed(request):
            return JSONResponse(status_code=403, content={"detail": "Cross-origin request blocked"})
        if not _is_local_request(request):
            # The server listens on every interface so phones on the LAN can connect. Without a PIN that meant
            # anyone on the same Wi-Fi could use the terminal; remote use now needs a PIN set on the host first.
            if not access.pin_configured():
                if path not in REMOTE_SETUP_PATHS:
                    return JSONResponse(status_code=403, content={"detail": "remote_pin_required"})
            elif path not in PIN_EXEMPT_PATHS and not _request_authorized(request):
                return JSONResponse(status_code=401, content={"detail": "PIN required"})
    return await call_next(request)

# Files from the workspace and media folders are written by the agent or downloaded from the web. Served from this
# origin, an HTML or SVG file opened in a tab could call the local API; the sandbox CSP gives it an origin of its own.
USER_FILE_HEADERS = {
    "Content-Security-Policy": "sandbox allow-scripts allow-forms allow-modals allow-popups allow-downloads",
    "X-Content-Type-Options": "nosniff",
}

def _project_dir(project: Optional[str] = None) -> Path:
    """Folder that terminal and git commands run in: the named (or active) project, else the workspace root."""
    return get_effective_workspace_dir(project or None).resolve()

async def _run(cmd, **kwargs):
    """subprocess.run off the event loop; a blocking call here froze every chat stream while it ran."""
    return await asyncio.to_thread(subprocess.run, cmd, **kwargs)

# Request Models
class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str
    persona_id: Optional[str] = "assistant"
    model_config_override: Optional[ModelConfig] = None
    user_message_id: Optional[str] = None
    assistant_message_id: Optional[str] = None
    images: Optional[List[str]] = None
    mode: Optional[str] = "chat"
    project: Optional[str] = None
    code_execution_mode: Optional[str] = "auto"
    computer_execution_mode: Optional[str] = "confirm"
    language: Optional[str] = "zh-TW"
    speed_boost: bool = False

class ComputerPreviewPayload(BaseModel):
    monitor: int = 0
    grid: Optional[bool] = None

class ProjectCreatePayload(BaseModel):
    name: str
    template: Optional[str] = "python"
    custom_path: Optional[str] = None

class ProjectSelectPayload(BaseModel):
    name: Optional[str] = None

class TerminalExecPayload(BaseModel):
    command: str
    project: Optional[str] = None
    shell: Optional[str] = None
    cwd: Optional[str] = None

class SessionCreate(BaseModel):
    title: Optional[str] = "新對話"
    persona_id: Optional[str] = "assistant"
    mode: Optional[str] = "chat"
    project: Optional[str] = ""

class ToolToggle(BaseModel):
    enabled: bool

class TelegramConfigPayload(BaseModel):
    token: Optional[str] = ""
    chat_id: Optional[str] = ""
    enabled: bool = False

class TelegramTestPayload(BaseModel):
    token: Optional[str] = None
    chat_id: Optional[str] = None

class WorkspaceFileSavePayload(BaseModel):
    path: str
    content: str

class SwarmRequest(BaseModel):
    topic: str
    personas: List[str] = ["assistant", "coder", "researcher"]
    rounds: Optional[int] = 1
    model_config_override: Optional[ModelConfig] = None

class PinVerifyPayload(BaseModel):
    pin: str

class PinSetPayload(BaseModel):
    old_pin: Optional[str] = None
    new_pin: Optional[str] = None
    enabled: bool = True

class GitCommitPayload(BaseModel):
    message: str
    stage_all: bool = True
    project: Optional[str] = None

class GitPushPayload(BaseModel):
    remote: Optional[str] = "origin"
    branch: Optional[str] = None
    project: Optional[str] = None

class PromptEnhanceRequest(BaseModel):
    prompt: str
    temperature: Optional[float] = 0.7
    persona_id: Optional[str] = "assistant"
    language: Optional[str] = "zh-TW"
    use_ai: Optional[bool] = True
    model_config_override: Optional[ModelConfig] = None

# Health Check
@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "app": settings.app_name,
        "version": settings.version,
        "workspace": str(settings.workspace_dir)
    }

# AI Prompt Enhancer Endpoint (3.5 Preview)
@app.post("/api/prompt/enhance")
async def enhance_prompt_endpoint(req: PromptEnhanceRequest):
    raw_prompt = req.prompt.strip()
    if not raw_prompt:
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")

    from backend.app.services.prompt_enhancer import ai_enhance, template_enhance
    temp = float(req.temperature if req.temperature is not None else 0.7)
    enhanced, method = None, "template"
    if req.use_ai:
        cfg = req.model_config_override
        if not cfg:
            saved = db.get_setting("active_model_config")
            cfg = ModelConfig(**saved) if saved else None
        if cfg and cfg.model:
            enhanced = await ai_enhance(raw_prompt, cfg)
            if enhanced:
                method = "ai"
    if not enhanced:
        enhanced = template_enhance(raw_prompt, temp, req.language or "zh-TW")

    return {
        "success": True,
        "enhanced_prompt": enhanced,
        "original_prompt": raw_prompt,
        "temperature": temp,
        "method": method
    }

# Active Model Config API
@app.get("/api/models/active")
async def get_active_model_config():
    saved = db.get_setting("active_model_config")
    if saved:
        if saved.get("max_tokens") == 4096:
            saved["max_tokens"] = 8192
            db.set_setting("active_model_config", saved)
        cfg = ModelConfig(**saved)
    else:
        cfg = ModelConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="",
            temperature=0.7,
            max_tokens=8192
        )

    # Auto-probe local Ollama: sync actual installed models, never load fake models!
    if cfg.provider == "ollama":
        try:
            # Never let a slow or restarting Ollama hold up loading the saved config.
            probe = await asyncio.wait_for(UnifiedLLMClient(cfg).test_connection(), timeout=2.5)
            models = probe.get("models") or []
            if probe.get("success") and models:
                if not cfg.model or cfg.model not in models:
                    cfg.model = models[0]
                    db.set_setting("active_model_config", cfg.model_dump())
            elif probe.get("success") and not models:
                # Connected to Ollama, but no models installed!
                if cfg.model:
                    cfg.model = ""
                    db.set_setting("active_model_config", cfg.model_dump())
            elif not probe.get("success"):
                # Ollama is not connected; clear fake default if any
                if cfg.model in ["llama3:latest", "local-model"]:
                    cfg.model = ""
                    db.set_setting("active_model_config", cfg.model_dump())
        except Exception:
            pass

    return cfg.model_dump()

@app.post("/api/models/active")
async def save_active_model_config(config: ModelConfig):
    db.set_setting("active_model_config", config.model_dump())
    if config.provider == "ollama" and (config.model or "").strip():
        base_u = config.base_url or "http://127.0.0.1:11434"
        if ollama_manager.autostart_enabled() or await ollama_manager.reachable_base(base_u, timeout=0.8):
            asyncio.create_task(
                ollama_manager.warmup_model(
                    base_u,
                    config.model,
                    config.context_window or 4096,
                )
            )
    return {"status": "saved", "config": config.model_dump()}

# Model Testing & Discovery
@app.post("/api/models/test")
async def test_model_connection(config: ModelConfig):
    if config.provider == "ollama":
        # Start Ollama if it is installed but not running, instead of reporting "no models"
        await ollama_manager.ensure_running(config.base_url)
    client = UnifiedLLMClient(config)
    result = await client.test_connection()
    return result

# ================= Local Ollama: start, status and model downloads =================

class OllamaPullPayload(BaseModel):
    model: str
    base_url: Optional[str] = None

def _active_ollama_base(override: Optional[str] = None) -> str:
    saved = db.get_setting("active_model_config") or {}
    return override or saved.get("base_url") or "http://127.0.0.1:11434"

@app.get("/api/ollama/logs")
async def ollama_logs(limit: int = 120, lang: str = "zh-TW"):
    return {
        "lines": ollama_manager.get_recent_logs(max(1, min(limit, 250)), lang=lang),
        "status": ollama_manager.get_runtime_status(),
    }


@app.get("/api/ollama/logs/stream")
async def ollama_logs_stream(lang: str = "zh-TW"):
    async def log_gen():
        for ev in ollama_manager.get_recent_log_events(60, lang=lang):
            yield {"event": "line", "data": json.dumps({"text": ev["text"], "key": ev.get("key")}, ensure_ascii=False)}
        yield {"event": "status", "data": json.dumps(ollama_manager.get_runtime_status(), ensure_ascii=False)}
        async for ev in ollama_manager.subscribe_log_events(lang=lang):
            yield {"event": "line", "data": json.dumps({"text": ev["text"], "key": ev.get("key")}, ensure_ascii=False)}
            if ev.get("key") or str(ev.get("text", "")).startswith("[Aether]"):
                yield {"event": "status", "data": json.dumps(ollama_manager.get_runtime_status(), ensure_ascii=False)}

    return EventSourceResponse(log_gen())


@app.get("/api/ollama/status")
async def ollama_status(base_url: Optional[str] = None):
    """Start Ollama if needed and report what the first-run setup card needs: installed, running, models."""
    base = _active_ollama_base(base_url)
    state = await ollama_manager.ensure_running(base)
    models: List[str] = []
    if state["status"] in ("running", "started"):
        try:
            models = await ollama_manager.installed_models(state["base_url"])
        except Exception as e:
            state = {**state, "status": "failed", "error": f"讀取模型清單失敗：{e}"}
    recommended = None
    choices: List[Dict[str, Any]] = []
    if not models:
        from backend.app.services.hardware import get_hardware_info
        hardware = await asyncio.to_thread(get_hardware_info)
        recommended = ollama_manager.recommend_model(hardware)
        choices = ollama_manager.MODEL_CHOICES
    return {
        **state,
        "models": models,
        "recommended": recommended,
        "choices": choices,
        "runtime": ollama_manager.get_runtime_status(),
    }

@app.post("/api/ollama/pull")
async def ollama_pull(payload: OllamaPullPayload):
    import re
    name = (payload.model or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._\-/]*(:[A-Za-z0-9._\-]+)?", name):
        raise HTTPException(status_code=400, detail="模型名稱格式不正確")
    state = await ollama_manager.ensure_running(_active_ollama_base(payload.base_url))
    if state["status"] not in ("running", "started"):
        raise HTTPException(status_code=409, detail=state.get("error") or f"Ollama 無法使用（{state['status']}）")
    base = state["base_url"]

    async def progress():
        ok = False
        try:
            async for ev in ollama_manager.pull_model(base, name):
                if ev.get("status") == "error":
                    yield {"event": "error", "data": json.dumps(ev, ensure_ascii=False)}
                    return
                ok = ok or ev.get("status") == "success"
                yield {"event": "progress", "data": json.dumps(ev, ensure_ascii=False)}
        except Exception as e:
            yield {"event": "error", "data": json.dumps({"error": f"下載中斷：{e}"}, ensure_ascii=False)}
            return
        models = await ollama_manager.installed_models(base)
        # The short-lived model-list cache still says "no models"; reading the config next would clear the choice
        from backend.app.llm.provider import clear_probe_cache
        clear_probe_cache()
        # First model on this computer: make it the active one so chatting works right away
        saved = db.get_setting("active_model_config") or {}
        if (saved.get("provider") or "ollama") == "ollama" and (not saved.get("model") or saved.get("model") not in models):
            cfg = ModelConfig(**{**saved, "provider": "ollama", "base_url": saved.get("base_url") or base, "model": name})
            db.set_setting("active_model_config", cfg.model_dump())
        yield {"event": "done", "data": json.dumps({"model": name, "models": models, "success": ok}, ensure_ascii=False)}

    return EventSourceResponse(progress())

# Hardware capability check for max_tokens / context_window settings
@app.post("/api/models/hardware-check")
async def hardware_check(config: ModelConfig):
    from backend.app.services.hardware import evaluate_generation_settings
    return await evaluate_generation_settings(
        provider=config.provider,
        model=config.model,
        base_url=config.base_url,
        context_window=config.context_window,
        max_tokens=config.max_tokens,
    )

async def generate_ai_session_title(session_id: str, prompt_snippet: str, config: ModelConfig) -> str:
    """Generate a concise, insightful conversation title (4-8 Chinese characters) using AI."""
    import re
    try:
        title_config = config.model_copy(update={"max_tokens": 40, "temperature": 0.3})
        client = UnifiedLLMClient(title_config)
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一個專業的對話主題命名助手。請針對使用者的提問或對話內容，提煉出一個極具代表性、精簡精準的對話標題。\n"
                    "【命名原則】：\n"
                    "1. 長度嚴格限制在 4 到 8 個繁體中文字以內。\n"
                    "2. 嚴禁輸出任何引號、前綴（如「標題：」）、標點符號或任何解釋說明。\n"
                    "3. 直接輸出純文字標題名稱。"
                )
            },
            {
                "role": "user",
                "content": f"使用者提問內容：\n{prompt_snippet[:200]}\n\n請輸出 4-8 字主題標題："
            }
        ]
        title_text = ""
        async for chunk in client.stream_chat(messages):
            if chunk.type == "token" and chunk.content:
                title_text += chunk.content
        clean_title = title_text.strip().replace('"', '').replace("'", '').replace("《", "").replace("》", "").replace("「", "").replace("」", "").replace("標題：", "").replace("標題:", "").strip()
        clean_title = re.sub(r'[，。！？\.,!?]+$', '', clean_title).strip()
        if clean_title:
            if len(clean_title) > 15:
                clean_title = clean_title[:15]
            db.update_session(session_id, title=clean_title)
            return clean_title
    except Exception as e:
        print(f"[AISessionTitle] Failed to generate title: {e}")
    clean_fallback = prompt_snippet.strip()[:10]
    if clean_fallback:
        db.update_session(session_id, title=clean_fallback)
        return clean_fallback
    return ""

# Chat Streaming Endpoint (SSE)
@app.post("/api/chat/stream")
async def chat_stream(request: ChatRequest, raw_request: Request):
    # Determine session
    req_mode = request.mode if request.mode in ("chat", "code", "computer") else "chat"
    req_project = (request.project or "") if req_mode == "code" else ""
    default_title = "開啟電腦操控" if req_mode == "computer" else ("開啟 Code 對話" if req_mode == "code" else "新對話")
    session_id = request.session_id
    needs_ai_title = False
    if not session_id:
        needs_ai_title = True
        new_sess = db.create_session(
            title=default_title,
            persona_id=request.persona_id or "assistant",
            mode=req_mode,
            project=req_project,
        )
        session_id = new_sess["id"]
    else:
        # Verify session exists
        sess = db.get_session(session_id)
        if not sess:
            needs_ai_title = True
            db.create_session(
                title=default_title,
                persona_id=request.persona_id or "assistant",
                session_id=session_id,
                mode=req_mode,
                project=req_project,
            )
        else:
            if sess.get("mode") != req_mode or (req_mode == "code" and req_project and sess.get("project") != req_project):
                db.update_session(session_id, mode=req_mode, project=req_project if req_mode == "code" else None)
            if sess.get("title") in ("新對話", "開啟新對話", "開啟 Code 對話", "開啟電腦操控", "New Session", "新会话") or not sess.get("title"):
                needs_ai_title = True

    if req_mode == "computer":
        cc_cfg = get_computer_config()
        if not cc_cfg.get("enabled", True):
            async def disabled_computer_gen():
                yield {"event": "session_info", "data": json.dumps({"session_id": session_id}, ensure_ascii=False)}
                yield {"event": "error", "data": json.dumps({"error": "❌ 電腦全域操控目前已在「設定 → 安全」中停用。"}, ensure_ascii=False)}
            return EventSourceResponse(disabled_computer_gen())
        if not _is_local_request(raw_request) and not cc_cfg.get("allow_remote", False):
            async def remote_blocked_gen():
                yield {"event": "session_info", "data": json.dumps({"session_id": session_id}, ensure_ascii=False)}
                yield {
                    "event": "error",
                    "data": json.dumps({
                        "error": "❌ 基於安全防護，遠端連線預設禁止操控本機電腦。若確有需求，請在本機端開啟「設定 → 外網與操控安全」授權遠端電腦操控。"
                    }, ensure_ascii=False)
                }
            return EventSourceResponse(remote_blocked_gen())

    # Determine Model Config
    if request.model_config_override:
        active_config = request.model_config_override
    else:
        saved = db.get_setting("active_model_config")
        if saved:
            if saved.get("max_tokens") == 4096:
                saved["max_tokens"] = 8192
            active_config = ModelConfig(**saved)
        else:
            active_config = ModelConfig(
                provider="ollama",
                base_url="http://localhost:11434",
                model="",
                max_tokens=8192
            )

    if active_config.provider == "ollama":
        # Skip the extra /api/version round-trip if we already confirmed Ollama is up recently
        from backend.app.llm.provider import _OLLAMA_BASE_CACHE
        c_key = (active_config.base_url or "").strip().rstrip("/")
        cached = _OLLAMA_BASE_CACHE.get(c_key)
        if not cached or cached[0] <= time.time():
            await ollama_manager.ensure_running(active_config.base_url)

    # Validate that an active model is configured
    if not active_config.model or not active_config.model.strip():
        # Check if local provider has any installed models
        try:
            probe = await UnifiedLLMClient(active_config).test_connection()
            models = probe.get("models") or []
            if probe.get("success") and models:
                active_config.model = models[0]
                db.set_setting("active_model_config", active_config.model_dump())
        except Exception:
            pass

    if not active_config.model or not active_config.model.strip():
        async def no_model_generator():
            yield {
                "event": "session_info",
                "data": json.dumps({"session_id": session_id}, ensure_ascii=False)
            }
            yield {
                "event": "error",
                "data": json.dumps({
                    "error": "❌ 尚未安裝或選取任何 AI 模型。若使用 Ollama，請先在終端機執行 'ollama pull <模型名稱>'（例如 ollama pull llama3 或 ollama pull qwen2.5:7b）下載模型，或至右上角「設定」配置端點或 API Key。"
                }, ensure_ascii=False)
            }
        return EventSourceResponse(no_model_generator())

    # Code & Computer Mode Context Window Expansion & Max Tokens Relaxation
    if req_mode in ("code", "computer"):
        cw = active_config.context_window or (8192 if active_config.provider == "ollama" else 16384)
        mt = active_config.max_tokens or 4096
        if active_config.provider == "ollama":
            # Keep the user's num_ctx (validated by the hardware check in Settings): changing num_ctx
            # between chat and code/computer mode forces Ollama to reload the whole model on every switch.
            active_config.context_window = max(cw, 4096)
            active_config.max_tokens = min(max(mt, 4096), active_config.context_window)
        else:
            active_config.context_window = max(cw, 32768)
            active_config.max_tokens = max(mt, 16384)

    effective_speed_boost = bool(request.speed_boost or getattr(active_config, "speed_boost", False))
    if effective_speed_boost != getattr(active_config, "speed_boost", False):
        active_config = active_config.model_copy(update={"speed_boost": effective_speed_boost})

    if req_mode == "code":
        # Code mode runs the dedicated autonomous coding agent (own tools, transcript and approvals)
        coding_agent = CodingAgent(
            config=active_config,
            session_id=session_id,
            project=request.project,
            execution_mode=request.code_execution_mode or "auto",
            language=request.language or "zh-TW",
            speed_boost=effective_speed_boost
        )

        def run_agent():
            return coding_agent.run_stream(
                user_prompt=request.message,
                user_message_id=request.user_message_id,
                assistant_message_id=request.assistant_message_id,
                images=request.images
            )
    elif req_mode == "computer":
        cc_cfg = get_computer_config()
        computer_agent = ComputerAgent(
            config=active_config,
            session_id=session_id,
            execution_mode=request.computer_execution_mode or cc_cfg.get("default_execution_mode", "confirm"),
            language=request.language or "zh-TW",
            speed_boost=effective_speed_boost,
        )

        def run_agent():
            return computer_agent.run_stream(
                user_prompt=request.message,
                user_message_id=request.user_message_id,
                assistant_message_id=request.assistant_message_id,
                images=request.images,
            )
    else:
        orchestrator = AgentOrchestrator(
            config=active_config,
            persona_id=request.persona_id or "assistant",
            mode=request.mode or "chat",
            project=request.project,
            code_execution_mode=request.code_execution_mode or "auto",
            language=request.language or "zh-TW",
            speed_boost=effective_speed_boost
        )

        def run_agent():
            return orchestrator.run_stream(
                session_id=session_id,
                user_prompt=request.message,
                user_message_id=request.user_message_id,
                assistant_message_id=request.assistant_message_id,
                images=request.images
            )

    async def event_generator():
        # First event sends session info
        yield {
            "event": "session_info",
            "data": json.dumps({"session_id": session_id}, ensure_ascii=False)
        }
        try:
            async for ev in run_agent():
                ev_type = ev.get("type", "message")
                yield {
                    "event": ev_type,
                    "data": json.dumps(ev, ensure_ascii=False)
                }

            # Derive instant title for Ollama (avoids post-turn LLM latency and KV-cache eviction); use AI title for cloud providers
            if needs_ai_title:
                if active_config.provider == "ollama":
                    import re as _re
                    clean_snippet = _re.sub(r"\s+", " ", (request.message or "").strip())
                    ai_title = clean_snippet[:14] + ("…" if len(clean_snippet) > 14 else "")
                    if ai_title:
                        db.update_session(session_id, title=ai_title)
                else:
                    ai_title = await generate_ai_session_title(session_id, request.message, active_config)
                if ai_title:
                    yield {
                        "event": "session_title",
                        "data": json.dumps({"session_id": session_id, "title": ai_title}, ensure_ascii=False)
                    }
        except Exception as e:
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e)}, ensure_ascii=False)
            }

    return EventSourceResponse(event_generator())

# Code agent control: approvals (Accept Edit mode), stop, and resetting the agent's memory
class CodeApprovalPayload(BaseModel):
    request_id: str
    approved: bool
    feedback: Optional[str] = ""

@app.post("/api/code/approve")
async def code_approve(payload: CodeApprovalPayload):
    if not resolve_approval(payload.request_id, payload.approved, payload.feedback or ""):
        raise HTTPException(status_code=404, detail="No pending approval with this id")
    return {"status": "ok"}

@app.post("/api/code/stop/{session_id}")
async def code_stop(session_id: str):
    return {"status": "stopping" if request_stop(session_id) else "idle"}

@app.delete("/api/code/session/{session_id}")
async def code_reset(session_id: str):
    db.delete_agent_session(session_id)
    return {"status": "reset"}

# ================= Computer Control API =================

@app.get("/api/computer/capabilities")
async def computer_get_capabilities(request: Request):
    caps = await asyncio.to_thread(computer_capabilities)
    return {
        **caps,
        "config": get_computer_config(),
        "active_sessions": active_computer_sessions(),
        "is_local": _is_local_request(request),
    }

@app.get("/api/computer/config")
async def computer_get_config(request: Request):
    return {**get_computer_config(), "is_local": _is_local_request(request)}

@app.post("/api/computer/config")
async def computer_save_config(payload: Dict[str, Any], request: Request):
    try:
        updated = save_computer_config(payload, is_local=_is_local_request(request))
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    return {**updated, "is_local": _is_local_request(request)}

@app.get("/api/computer/tools")
async def list_computer_tools():
    disabled = set(db.get_setting("disabled_computer_tools") or [])
    toolset = ComputerToolset(session_id="_list", state={})
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "parameters": list(spec.parameters.keys()),
            "required": spec.required,
            "mutating_mode": spec.mutating_mode,
            "mutating": spec.mutating_mode != "read_only",
            "enabled": spec.name not in disabled,
        }
        for spec in toolset.specs.values()
    ]

@app.post("/api/computer/tools/{name}/toggle")
async def toggle_computer_tool(name: str, payload: ToolToggle):
    if name not in ComputerToolset(session_id="_list", state={}).specs:
        raise HTTPException(status_code=404, detail=f"Unknown computer tool: {name}")
    disabled = set(db.get_setting("disabled_computer_tools") or [])
    if payload.enabled:
        disabled.discard(name)
    else:
        disabled.add(name)
    db.set_setting("disabled_computer_tools", sorted(disabled))
    return {"name": name, "enabled": payload.enabled}

@app.post("/api/computer/preview")
async def computer_preview(request: Request, payload: Optional[ComputerPreviewPayload] = None):
    cc_cfg = get_computer_config()
    if not cc_cfg.get("enabled", True):
        raise HTTPException(status_code=403, detail="Computer control is disabled")
    if not _is_local_request(request) and not cc_cfg.get("allow_remote", False):
        raise HTTPException(status_code=403, detail="Remote computer control is disabled")
    monitor = payload.monitor if payload else 0
    grid = cc_cfg.get("show_coordinate_grid", True) if (payload is None or payload.grid is None) else bool(payload.grid)
    try:
        shot = await asyncio.to_thread(
            computer_capture_screen,
            session_id="preview",
            monitor=monitor,
            max_width=int(cc_cfg.get("screenshot_max_width", 1280)),
            grid=grid,
        )
        aw = await asyncio.to_thread(computer_active_window)
        return {
            "success": True,
            "display_available": True,
            "screenshot_url": shot["url"],
            "capture_id": shot["capture_id"],
            "image_width": shot["image_width"],
            "image_height": shot["image_height"],
            "screen_width": shot["screen_width"],
            "screen_height": shot["screen_height"],
            "cursor_x": shot.get("cursor_x"),
            "cursor_y": shot.get("cursor_y"),
            "active_window": aw,
        }
    except DisplayUnavailableError as e:
        return {
            "success": False,
            "display_available": False,
            "error_code": "display_unavailable",
            "repairable": False,
            "error": str(e),
        }
    except Exception as e:
        err_str = str(e)
        low = err_str.lower()
        code = "amsi_blocked" if ("scriptcontainedmaliciouscontent" in low or "amsi" in low) else "capture_failed"
        return {
            "success": False,
            "display_available": computer_has_display(),
            "error_code": code,
            "repairable": True,
            "error": err_str,
        }

@app.get("/api/computer/diagnose")
async def computer_get_diagnose():
    return await asyncio.to_thread(computer_diagnose)

@app.post("/api/computer/repair")
async def computer_run_repair(request: Request):
    return await asyncio.to_thread(computer_repair, is_local=_is_local_request(request))

@app.get("/api/computer/screenshot/{capture_id}")
async def computer_get_screenshot(capture_id: str):
    path = computer_capture_path(capture_id)
    if not path:
        raise HTTPException(status_code=404, detail="Screenshot not found")
    mt = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(str(path), media_type=mt, headers=USER_FILE_HEADERS)

@app.post("/api/computer/approve")
async def computer_approve(payload: CodeApprovalPayload):
    if not resolve_computer_approval(payload.request_id, payload.approved, payload.feedback or ""):
        raise HTTPException(status_code=404, detail="No pending approval with this id")
    return {"status": "ok"}

@app.post("/api/computer/stop/{session_id}")
async def computer_stop(session_id: str):
    return {"status": "stopping" if request_computer_stop(session_id) else "idle"}

@app.post("/api/computer/emergency-stop")
async def computer_emergency_stop():
    stopped = emergency_stop_computer()
    return {"status": "stopped", "stopped_sessions": stopped}

@app.delete("/api/computer/session/{session_id}")
async def computer_reset(session_id: str):
    db.delete_agent_session(session_id)
    delete_session_captures(session_id)
    return {"status": "reset"}

# ================= Image & video generation =================
class MediaImageRequest(BaseModel):
    prompt: str
    provider: Optional[str] = None
    aspect: Optional[str] = "1:1"
    negative_prompt: Optional[str] = ""
    seed: Optional[int] = None

class MediaVideoRequest(BaseModel):
    prompt: str
    provider: Optional[str] = None
    aspect: Optional[str] = "16:9"
    seconds: Optional[int] = 8

@app.get("/api/media/config")
async def get_media_config():
    from backend.app.services import media
    return {**media.get_config(include_secrets=False),
            "image_providers": media.IMAGE_PROVIDERS, "video_providers": media.VIDEO_PROVIDERS}

@app.post("/api/media/config")
async def save_media_config(payload: Dict[str, Any]):
    from backend.app.services import media
    return media.save_config(payload)

@app.post("/api/media/image")
async def create_image(req: MediaImageRequest):
    from backend.app.services import media
    try:
        item = await media.generate_image(req.prompt, req.provider, req.aspect or "1:1", req.negative_prompt or "", req.seed)
    except media.MediaError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return media.public_item(item)

@app.post("/api/media/video")
async def create_video(req: MediaVideoRequest):
    from backend.app.services import media
    try:
        item = media.start_video(req.prompt, req.provider, req.aspect or "16:9", req.seconds or 8)
    except media.MediaError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return media.public_item(item)

@app.get("/api/media")
async def list_media_items(kind: Optional[str] = None):
    from backend.app.services import media
    return [media.public_item(i) for i in db.list_media(kind=kind)]

@app.get("/api/media/file/{media_id}")
async def get_media_file(media_id: str):
    from backend.app.services import media
    item = db.get_media(media_id)
    if not item or not item.get("file_name"):
        raise HTTPException(status_code=404, detail="Media not found")
    path = (media.media_dir() / item["file_name"]).resolve()
    if media.media_dir() not in path.parents or not path.exists():
        raise HTTPException(status_code=404, detail="Media file missing")
    return FileResponse(str(path), headers=USER_FILE_HEADERS)

@app.get("/api/media/{media_id}")
async def get_media_item(media_id: str):
    from backend.app.services import media
    item = db.get_media(media_id)
    if not item:
        raise HTTPException(status_code=404, detail="Media not found")
    return media.public_item(item)

@app.delete("/api/media/{media_id}")
async def delete_media_item(media_id: str):
    from backend.app.services import media
    item = db.get_media(media_id)
    if not item:
        raise HTTPException(status_code=404, detail="Media not found")
    job = media._running_jobs.pop(media_id, None)
    if job:
        job.cancel()
    if item.get("file_name"):
        path = (media.media_dir() / item["file_name"]).resolve()
        if media.media_dir() in path.parents and path.exists():
            path.unlink()
    db.delete_media(media_id)
    return {"status": "deleted"}

# Code agent toolset (separate from the 22 chat tools): list and enable/disable
@app.get("/api/code/tools")
async def list_code_tools():
    from backend.app.coding.tools import CodingToolset
    disabled = set(db.get_setting("disabled_code_tools") or [])
    toolset = CodingToolset(settings.base_workspace_dir, {})
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "parameters": list(spec.parameters.keys()),
            "required": spec.required,
            "mutating": spec.mutating,
            "enabled": spec.name not in disabled,
        }
        for spec in toolset.specs.values()
    ]

@app.post("/api/code/tools/{name}/toggle")
async def toggle_code_tool(name: str, payload: ToolToggle):
    from backend.app.coding.tools import CodingToolset
    if name not in CodingToolset(settings.base_workspace_dir, {}).specs:
        raise HTTPException(status_code=404, detail=f"Unknown code tool: {name}")
    disabled = set(db.get_setting("disabled_code_tools") or [])
    if payload.enabled:
        disabled.discard(name)
    else:
        disabled.add(name)
    db.set_setting("disabled_code_tools", sorted(disabled))
    return {"name": name, "enabled": payload.enabled}

# Sessions Endpoints
@app.get("/api/sessions")
async def list_sessions():
    return db.list_sessions()

@app.post("/api/sessions")
async def create_session(data: SessionCreate):
    req_mode = data.mode if data.mode in ("chat", "code", "computer") else "chat"
    return db.create_session(
        title=data.title or "新對話",
        persona_id=data.persona_id or "assistant",
        mode=req_mode,
        project=(data.project or "") if req_mode == "code" else "",
    )

@app.get("/api/sessions/search")
async def search_sessions_endpoint(q: str = ""):
    if not q.strip():
        return db.list_sessions()
    return db.search_sessions(q.strip())

@app.get("/api/sessions/{session_id}")
async def get_session_detail(session_id: str):
    sess = db.get_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    messages = db.get_messages(session_id)
    return {"session": sess, "messages": messages}

@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str):
    db.delete_session(session_id)
    return {"status": "deleted", "id": session_id}

# Tools Endpoints
@app.get("/api/tools")
async def list_tools():
    disabled = db.get_setting("disabled_tools") or []
    registry.load_persisted_state(disabled)
    return registry.get_raw_definitions()

@app.post("/api/tools/{name}/toggle")
async def toggle_tool(name: str, payload: ToolToggle):
    registry.set_tool_enabled(name, payload.enabled)
    disabled = [k for k, v in registry._definitions.items() if not v.enabled]
    db.set_setting("disabled_tools", disabled)
    return {"status": "updated", "success": True, "name": name, "enabled": payload.enabled}

@app.post("/api/tools/batch/toggle-all")
async def batch_toggle_tools(payload: ToolToggle):
    for name in registry._definitions.keys():
        registry.set_tool_enabled(name, payload.enabled)
    disabled = [k for k, v in registry._definitions.items() if not v.enabled]
    db.set_setting("disabled_tools", disabled)
    return {"status": "updated", "success": True, "all_enabled": payload.enabled}

# Personas Endpoints
@app.get("/api/personas")
async def list_personas():
    return db.list_personas()

@app.post("/api/personas")
async def save_persona(persona: Dict[str, Any]):
    db.save_persona(persona)
    return {"status": "saved", "persona": persona}

@app.delete("/api/personas/{persona_id}")
async def delete_persona(persona_id: str):
    try:
        success = db.delete_persona(persona_id)
        if not success:
            raise HTTPException(status_code=404, detail="找不到該角色")
        return {"status": "deleted", "id": persona_id, "success": True}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

# File Upload Endpoint
@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...)):
    try:
        upload_dir = settings.workspace_dir / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        # Sanitize filename
        safe_name = Path(file.filename or "uploaded_file").name or "uploaded_file"
        target_path = upload_dir / safe_name
        # Uploading another file with the same name used to replace the first one silently
        counter = 1
        while target_path.exists():
            stem, suffix = Path(safe_name).stem, Path(safe_name).suffix
            target_path = upload_dir / f"{stem} ({counter}){suffix}"
            counter += 1
        safe_name = target_path.name
        content = await file.read()
        target_path.write_bytes(content)
        
        rel_path = f"uploads/{safe_name}"
        return {
            "success": True,
            "filename": safe_name,
            "path": rel_path,
            "size": len(content),
            "message": f"檔案已成功上傳至工作區 '{rel_path}'，Agent 可直接讀取與分析。"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")

# Session Export Endpoint (Markdown or JSON)
@app.get("/api/sessions/{session_id}/export")
async def export_session(session_id: str, format: str = "markdown"):
    sess = db.get_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    messages = db.get_messages(session_id)

    if format == "json":
        return {"session": sess, "messages": messages}

    # Generate Markdown export
    lines = [
        f"# {sess['title']}",
        f"- **建立時間**: {sess['created_at']}",
        f"- **智能體人格**: {sess.get('persona_id', 'assistant')}",
        "",
        "---",
        ""
    ]
    for m in messages:
        role_label = "👤 使用者" if m["role"] == "user" else "💧 Aether AI Studio (AetherAgent)"
        lines.append(f"### {role_label}")
        if m.get("thought"):
            lines.append(f"> 💭 **思維鏈過程**:\n> {str(m['thought']).replace(chr(10), chr(10) + '> ')}")
            lines.append("")
        if m.get("tool_calls"):
            lines.append("**🛠️ 工具執行記錄**:")
            for tc in m["tool_calls"]:
                lines.append(f"- `{tc.get('name')}`: {str(tc.get('output') or '')[:100]}...")
            lines.append("")
        lines.append(m.get("content") or "")
        lines.append("")
        lines.append("---")
        lines.append("")

    md_content = "\n".join(lines)
    return Response(
        content=md_content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="chat_{session_id[:8]}.md"'}
    )

# Session Rename / Update
@app.put("/api/sessions/{session_id}")
async def update_session(session_id: str, payload: Dict[str, Any]):
    title = payload.get("title")
    persona_id = payload.get("persona_id")
    mode = payload.get("mode")
    project = payload.get("project")
    db.update_session(session_id, title=title, persona_id=persona_id, mode=mode, project=project)
    return {"status": "updated", "id": session_id}

# On-Demand AI Session Title Generation
@app.post("/api/sessions/{session_id}/ai_title")
async def generate_session_ai_title_endpoint(session_id: str):
    sess = db.get_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    messages = db.get_messages(session_id)
    if not messages:
        raise HTTPException(status_code=400, detail="No messages in session")
    user_msgs = [m["content"] for m in messages if m["role"] == "user"]
    context = "\n".join(user_msgs[:2]) if user_msgs else (messages[0].get("content") or "")
    saved = db.get_setting("active_model_config")
    active_config = ModelConfig(**saved) if saved else ModelConfig(provider="ollama", base_url="http://localhost:11434", model="llama3:latest")
    new_title = await generate_ai_session_title(session_id, context, active_config)
    if not new_title:
        new_title = context[:12]
        db.update_session(session_id, title=new_title)
    return {"status": "success", "session_id": session_id, "title": new_title}

# Memories Endpoints
@app.get("/api/memories")
async def get_memories():
    return db.list_memories()

@app.delete("/api/memories/{mem_id}")
async def delete_memory(mem_id: str):
    db.delete_memory(mem_id)
    return {"status": "deleted", "id": mem_id}

# Telegram Bridge Endpoints
@app.get("/api/telegram/status")
async def get_telegram_status():
    return telegram_bridge.get_status()

@app.post("/api/telegram/config")
async def save_telegram_config(config: TelegramConfigPayload):
    existing = db.get_setting("telegram_config") or {}
    data = config.model_dump()
    if not data.get("token") and existing.get("token"):
        data["token"] = existing["token"]
    db.set_setting("telegram_config", data)
    if data.get("enabled"):
        await telegram_bridge.restart()
    else:
        await telegram_bridge.stop()
    return {"status": "saved", "bridge": telegram_bridge.get_status()}

@app.post("/api/telegram/test")
async def test_telegram_endpoint(payload: TelegramTestPayload):
    existing = db.get_setting("telegram_config") or {}
    token = payload.token or existing.get("token", "")
    chat_id = payload.chat_id if payload.chat_id is not None else existing.get("chat_id")
    return await telegram_bridge.test_connection(token, chat_id)

# ================= Full-Text Session Search & Bookmarks =================

@app.post("/api/messages/{message_id}/bookmark")
async def toggle_message_bookmark_endpoint(message_id: str):
    is_bookmarked = db.toggle_message_bookmark(message_id)
    return {"id": message_id, "is_bookmarked": is_bookmarked}

@app.get("/api/bookmarks")
async def get_bookmarks_endpoint():
    return db.get_bookmarked_messages()

@app.delete("/api/messages/{message_id}")
async def delete_message_endpoint(message_id: str):
    db.delete_message(message_id)
    return {"status": "deleted", "id": message_id}

# ================= Workspace File Explorer & Artifacts =================

WORKSPACE_SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env",
    "target", "dist", "build", "out", ".next", ".nuxt", ".cache", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "coverage", ".idea", ".vscode", "vendor", "bin", "obj",
}
MAX_PREVIEW_BYTES = 512 * 1024


def _fast_count_files(root: Path, cap: int = 2000, time_budget_s: float = 0.12) -> tuple[int, bool]:
    """Count non-hidden files under root while pruning heavy dependency/build folders."""
    count = 0
    deadline = time.monotonic() + time_budget_s
    try:
        for _dirpath, dirnames, filenames in os.walk(str(root)):
            dirnames[:] = [d for d in dirnames if d not in WORKSPACE_SKIP_DIRS and not d.startswith(".")]
            for name in filenames:
                if not name.startswith("."):
                    count += 1
                    if count >= cap:
                        return cap, True
            if time.monotonic() > deadline:
                return count, True
    except Exception:
        return count, False
    return count, False


def _resolve_workspace_base(project: Optional[str] = None) -> Path:
    return get_effective_workspace_dir(project).resolve() if project else settings.workspace_dir.resolve()


@app.get("/api/workspace/files")
async def list_workspace_files(
    subpath: str = "",
    q: str = "",
    recursive: bool = False,
    limit: int = 300,
    offset: int = 0,
    structured: bool = False,
    project: Optional[str] = None,
):
    base = _resolve_workspace_base(project)
    clean_sub = (subpath or "").strip().strip("/\\")
    target_dir = (base / clean_sub).resolve() if clean_sub else base
    if not target_dir.is_relative_to(base):
        raise HTTPException(status_code=403, detail="Access denied: Path escapes workspace")

    rel_sub = "" if target_dir == base else target_dir.relative_to(base).as_posix()
    parent_path = None if target_dir == base else ("" if "/" not in rel_sub else rel_sub.rsplit("/", 1)[0])
    limit = max(1, min(int(limit or 300), 1000))
    offset = max(0, int(offset or 0))

    if not target_dir.exists() or not target_dir.is_dir():
        if structured:
            return {
                "items": [],
                "total": 0,
                "has_more": False,
                "truncated": False,
                "current_path": rel_sub,
                "parent_path": parent_path,
                "root_name": base.name,
            }
        return []

    query = (q or "").strip().lower()

    def _entry_record(full_path: Path, is_dir: bool, stat_obj: os.stat_result) -> Dict[str, Any]:
        return {
            "name": full_path.name,
            "path": full_path.relative_to(base).as_posix(),
            "size": 0 if is_dir else int(stat_obj.st_size),
            "is_dir": is_dir,
            "mtime": int(stat_obj.st_mtime),
            "extension": "" if is_dir else full_path.suffix.lower().lstrip("."),
        }

    def _collect() -> Dict[str, Any]:
        if query:
            matches: List[Dict[str, Any]] = []
            scanned = 0
            timed_out = False
            hit_cap = False
            max_matches = max(offset + limit + 200, 1000)
            deadline = time.monotonic() + 1.5
            for root, dirs, files in os.walk(str(target_dir)):
                dirs[:] = [d for d in dirs if d not in WORKSPACE_SKIP_DIRS and not d.startswith(".")]
                root_path = Path(root)
                for d in dirs:
                    scanned += 1
                    full_d = root_path / d
                    rel_d = full_d.relative_to(base).as_posix()
                    if query in d.lower() or query in rel_d.lower():
                        try:
                            matches.append(_entry_record(full_d, True, full_d.stat()))
                        except OSError:
                            continue
                for f in files:
                    if f.startswith("."):
                        continue
                    scanned += 1
                    full_f = root_path / f
                    rel_f = full_f.relative_to(base).as_posix()
                    if query in f.lower() or query in rel_f.lower():
                        try:
                            matches.append(_entry_record(full_f, False, full_f.stat()))
                        except OSError:
                            continue
                    if scanned >= 15000 or len(matches) >= max_matches:
                        hit_cap = True
                        break
                if hit_cap or scanned >= 15000:
                    hit_cap = True
                    break
                if time.monotonic() > deadline:
                    timed_out = True
                    break
            matches.sort(key=lambda x: (not x["is_dir"], x["path"].lower()))
            total = len(matches)
            page = matches[offset:offset + limit]
            has_more = offset + limit < total
            return {
                "items": page,
                "total": total,
                "has_more": has_more,
                "truncated": bool(timed_out or hit_cap or has_more),
            }

        if structured and not recursive:
            entries: List[Dict[str, Any]] = []
            with os.scandir(str(target_dir)) as it:
                for entry in it:
                    name = entry.name
                    if name.startswith("."):
                        continue
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                        if is_dir and name in WORKSPACE_SKIP_DIRS:
                            continue
                        st = entry.stat(follow_symlinks=False)
                        entries.append(_entry_record(Path(entry.path), is_dir, st))
                    except OSError:
                        continue
            entries.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
            total = len(entries)
            page = entries[offset:offset + limit]
            return {
                "items": page,
                "total": total,
                "has_more": offset + limit < total,
                "truncated": False,
            }

        # Bounded recursive listing for explicit recursive=True or legacy callers
        collected: List[Dict[str, Any]] = []
        collect_cap = max(offset + limit + 1, 500 if not structured else offset + limit + 1)
        timed_out = False
        hit_cap = False
        deadline = time.monotonic() + 1.5
        for root, dirs, files in os.walk(str(target_dir)):
            dirs[:] = [d for d in dirs if d not in WORKSPACE_SKIP_DIRS and not d.startswith(".")]
            root_path = Path(root)
            for d in dirs:
                full_d = root_path / d
                try:
                    collected.append(_entry_record(full_d, True, full_d.stat()))
                except OSError:
                    continue
                if len(collected) >= collect_cap:
                    hit_cap = True
                    break
            if hit_cap:
                break
            for f in files:
                if f.startswith("."):
                    continue
                full_f = root_path / f
                try:
                    collected.append(_entry_record(full_f, False, full_f.stat()))
                except OSError:
                    continue
                if len(collected) >= collect_cap:
                    hit_cap = True
                    break
            if hit_cap:
                break
            if time.monotonic() > deadline:
                timed_out = True
                break
        collected.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
        total = len(collected)
        page = collected[offset:offset + limit]
        has_more = offset + limit < total
        return {
            "items": page,
            "total": total,
            "has_more": has_more,
            "truncated": bool(timed_out or hit_cap or has_more),
        }

    try:
        result = await asyncio.to_thread(_collect)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    if structured:
        return {
            **result,
            "current_path": rel_sub,
            "parent_path": parent_path,
            "root_name": base.name,
        }
    return result["items"]


@app.get("/api/workspace/file")
async def get_workspace_file(path: str, raw: bool = False, project: Optional[str] = None):
    base = _resolve_workspace_base(project)
    target = (base / path).resolve()
    if not target.is_relative_to(base):
        raise HTTPException(status_code=403, detail="Access denied: Path escapes workspace")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail=f"File '{path}' not found")

    ext = target.suffix.lower()
    img_exts = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"]
    if ext in img_exts or raw:
        return FileResponse(str(target), headers=USER_FILE_HEADERS)

    try:
        stat = target.stat()
        with open(target, "rb") as fh:
            raw_bytes = fh.read(MAX_PREVIEW_BYTES + 1)
        truncated = len(raw_bytes) > MAX_PREVIEW_BYTES
        content = raw_bytes[:MAX_PREVIEW_BYTES].decode("utf-8", errors="replace")
        return {
            "name": target.name,
            "path": target.relative_to(base).as_posix(),
            "size": stat.st_size,
            "mtime": int(stat.st_mtime),
            "extension": ext.lstrip("."),
            "content": content,
            "truncated": truncated,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading file: {str(e)}")


@app.post("/api/workspace/file")
async def save_workspace_file(payload: WorkspaceFileSavePayload, project: Optional[str] = None):
    base = _resolve_workspace_base(project)
    target = (base / payload.path).resolve()
    if not target.is_relative_to(base):
        raise HTTPException(status_code=403, detail="Access denied: Path escapes workspace")
    try:
        existed = target.exists() and target.is_file()
        before_text = ""
        if existed and target.stat().st_size <= MAX_PREVIEW_BYTES:
            try:
                before_text = target.read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload.content, encoding="utf-8")
        rel_saved = target.relative_to(base).as_posix()
        try:
            from backend.app.services import local_review
            local_review.record_agent_edit(
                base, rel_saved, before_text, payload.content,
                status="modified" if existed else "created",
            )
        except Exception:
            pass
        return {"status": "saved", "path": rel_saved, "size": len(payload.content)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving file: {str(e)}")


@app.delete("/api/workspace/file")
async def delete_workspace_file(path: str, project: Optional[str] = None):
    base = _resolve_workspace_base(project)
    target = (base / path).resolve()
    if not target.is_relative_to(base):
        raise HTTPException(status_code=403, detail="Access denied: Path escapes workspace")
    if not target.exists():
        raise HTTPException(status_code=404, detail="Path not found")
    try:
        if target.is_file():
            target.unlink()
        elif target.is_dir():
            import shutil
            shutil.rmtree(target)
        return {"status": "deleted", "path": path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error deleting: {str(e)}")

# ================= Multi-Agent Swarm Collaborative Debate =================

@app.post("/api/chat/swarm")
async def swarm_stream(request: SwarmRequest):
    if request.model_config_override:
        active_config = request.model_config_override
    else:
        saved = db.get_setting("active_model_config")
        if saved:
            active_config = ModelConfig(**saved)
        else:
            active_config = ModelConfig(
                provider="ollama",
                base_url="http://localhost:11434",
                model="llama3:latest"
            )

    client = UnifiedLLMClient(active_config)
    selected_personas = []
    for pid in request.personas:
        p = db.get_persona(pid)
        if p:
            selected_personas.append(p)
    if not selected_personas:
        p = db.get_persona("assistant")
        if p:
            selected_personas.append(p)

    async def swarm_generator():
        yield {
            "event": "swarm_start",
            "data": json.dumps({
                "topic": request.topic,
                "personas": [{"id": p["id"], "name": p["name"], "icon": p.get("icon", "Bot")} for p in selected_personas]
            })
        }

        debate_transcript = []
        rounds = max(1, min(request.rounds or 1, 3))

        # Create lightweight client configs for debate turns and summary to ensure swift responsiveness
        turn_config = active_config.model_copy(update={"max_tokens": 384, "temperature": min(active_config.temperature, 0.7)})
        turn_client = UnifiedLLMClient(turn_config)

        summary_config = active_config.model_copy(update={"max_tokens": 768, "temperature": 0.5})
        summary_client = UnifiedLLMClient(summary_config)

        for r in range(1, rounds + 1):
            for persona in selected_personas:
                pid = persona["id"]
                pname = persona["name"]
                picon = persona.get("icon", "Bot")
                psystem = persona.get("system_prompt", "")

                yield {
                    "event": "swarm_turn_start",
                    "data": json.dumps({
                        "round": r,
                        "persona_id": pid,
                        "persona_name": pname,
                        "persona_icon": picon
                    })
                }

                context_str = "\n\n".join([f"[{item['persona_name']} (輪次 {item['round']})]:\n{item['content']}" for item in debate_transcript[-4:]])
                prompt = (
                    f"【多智能體協同架構會議 / 圓桌論壇】\n"
                    f"會議核心議題: {request.topic}\n"
                    f"當前輪次: 第 {r} 輪 (共 {rounds} 輪)\n\n"
                )
                if context_str:
                    prompt += f"先前發言摘要與交鋒:\n{context_str}\n\n請針對同僚發言提出關鍵技術剖析、架構質疑或實施方案。"
                else:
                    prompt += "請對此議題提出第一輪的關鍵觀點、架構分析與解決路線。"

                messages = [
                    {"role": "system", "content": f"{psystem}\n【圓桌發言限制】請以高信息密度的繁體中文切入核心要點，不贅述背景與客套寒暄，發言篇幅控制在 150～200 字以內。"},
                    {"role": "user", "content": prompt}
                ]

                turn_content = ""
                async for chunk in turn_client.stream_chat(messages):
                    if chunk.type == "token" and chunk.content:
                        turn_content += chunk.content
                        yield {
                            "event": "token",
                            "data": json.dumps({"content": chunk.content})
                        }
                    elif chunk.type == "error":
                        yield {
                            "event": "error",
                            "data": json.dumps({"error": chunk.content})
                        }

                debate_transcript.append({
                    "round": r,
                    "persona_id": pid,
                    "persona_name": pname,
                    "content": turn_content
                })

                yield {
                    "event": "swarm_turn_done",
                    "data": json.dumps({
                        "round": r,
                        "persona_id": pid,
                        "persona_name": pname,
                        "content": turn_content
                    })
                }

        yield {
            "event": "swarm_summary_start",
            "data": json.dumps({"title": "Aether 智庫共識結論與行動路徑圖"})
        }

        all_transcript = "\n\n".join([f"### {t['persona_name']} (輪次 {t['round']}):\n{t['content']}" for t in debate_transcript])
        summary_messages = [
            {
                "role": "system",
                "content": "你是 Aether 智庫主席。請根據會議中各位專家的深度交鋒與技術觀點，進行高度結構化的總結，產出核心技術共識、關鍵爭議點與具體可執行的工程落地方案（總篇幅控制在 250 字內）。"
            },
            {
                "role": "user",
                "content": f"議題: {request.topic}\n\n各位專家發言記錄:\n{all_transcript}\n\n請輸出結構化共識報告與實施路徑："
            }
        ]

        summary_content = ""
        async for chunk in summary_client.stream_chat(summary_messages):
            if chunk.type == "token" and chunk.content:
                summary_content += chunk.content
                yield {
                    "event": "token",
                    "data": json.dumps({"content": chunk.content})
                }

        yield {
            "event": "swarm_done",
            "data": json.dumps({"status": "completed"})
        }

    return EventSourceResponse(swarm_generator())



# Projects & Code Mode Endpoints
@app.get('/api/projects/browse-folder')
@app.post('/api/projects/browse-folder')
async def browse_folder():
    """Opens a native graphical folder picker dialog on the host system."""
    import asyncio
    def _pick():
        # First try Tkinter
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes('-topmost', True)
            root.focus_force()
            selected = filedialog.askdirectory(title="選擇專案資料夾 (Select Project Directory)")
            root.destroy()
            if selected:
                p = Path(selected).resolve()
                return {"status": "ok", "path": str(p), "name": p.name}
            return {"status": "canceled", "path": None, "name": None}
        except Exception as e:
            print(f"[BrowseFolder] Tkinter failed: {e}")

        # Fallback to PowerShell FolderBrowserDialog on Windows
        if os.name == "nt":
            import subprocess
            ps_script = """
            Add-Type -AssemblyName System.Windows.Forms
            $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
            $dialog.Description = '請選擇專案資料夾 (Aether Code Project)'
            $dialog.ShowNewFolderButton = $true
            $form = New-Object System.Windows.Forms.Form
            $form.TopMost = $true
            $res = $dialog.ShowDialog($form)
            if ($res -eq [System.Windows.Forms.DialogResult]::OK) {
                Write-Output $dialog.SelectedPath
            }
            """
            try:
                out = subprocess.check_output(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                    text=True,
                    timeout=60
                ).strip()
                if out:
                    p = Path(out).resolve()
                    return {"status": "ok", "path": str(p), "name": p.name}
                return {"status": "canceled", "path": None, "name": None}
            except Exception as e:
                print(f"[BrowseFolder] PowerShell failed: {e}")
        return {"status": "error", "error": "無法開啟系統檔案選取視窗", "path": None, "name": None}

    return await asyncio.to_thread(_pick)

@app.get('/api/projects')
async def list_projects():
    base = settings.base_workspace_dir.resolve()
    projects_dir = base / 'projects'
    hidden = set(db.get_setting('hidden_projects') or [])
    projects_meta = db.get_setting('projects_metadata') or {}
    active_proj = db.get_setting('active_project')

    def _scan_projects() -> List[Dict[str, Any]]:
        projects_dir.mkdir(parents=True, exist_ok=True)
        project_list: List[Dict[str, Any]] = []
        seen_names = set()

        # 1. Prioritize custom projects registered in projects_metadata
        for name, meta in projects_meta.items():
            if name in hidden:
                continue
            p_path = Path(meta.get('path', '')).resolve()
            if p_path.exists() and p_path.is_dir():
                seen_names.add(name)
                try:
                    f_count, f_capped = _fast_count_files(p_path, cap=2000, time_budget_s=0.12)
                    stat = p_path.stat()
                    mtime = int(stat.st_mtime)
                except Exception:
                    f_count, f_capped, mtime = 0, False, 0
                project_list.append({
                    'name': name,
                    'path': str(p_path),
                    'full_path': str(p_path),
                    'custom': meta.get('custom', True),
                    'file_count': f_count,
                    'file_count_capped': f_capped,
                    'updated_at': mtime
                })

        # 2. Add projects under default workspace/projects
        try:
            for entry in os.scandir(str(projects_dir)):
                if entry.is_dir() and not entry.name.startswith('.') and entry.name not in seen_names and entry.name not in hidden:
                    seen_names.add(entry.name)
                    p_path = Path(entry.path).resolve()
                    f_count, f_capped = _fast_count_files(p_path, cap=2000, time_budget_s=0.12)
                    stat = p_path.stat()
                    project_list.append({
                        'name': entry.name,
                        'path': f'projects/{entry.name}',
                        'full_path': str(p_path),
                        'custom': False,
                        'file_count': f_count,
                        'file_count_capped': f_capped,
                        'updated_at': int(stat.st_mtime)
                    })
        except Exception as e:
            print(f'[Projects] Scan warning: {e}')

        project_list.sort(key=lambda x: x['updated_at'], reverse=True)
        return project_list

    project_list = await asyncio.to_thread(_scan_projects)
    if active_proj and not any(p['name'] == active_proj for p in project_list):
        active_proj = None
    return {
        'projects': project_list,
        'active_project': active_proj,
        'workspace_path': str(settings.workspace_dir.resolve())
    }

@app.post('/api/projects')
async def create_project(payload: ProjectCreatePayload):
    import re
    clean_name = re.sub(r'[^a-zA-Z0-9_\-]', '', (payload.name or '').strip())
    base = settings.base_workspace_dir.resolve()
    
    is_custom = bool(payload.custom_path and payload.custom_path.strip())
    if is_custom:
        target = Path(payload.custom_path.strip()).resolve()
        if not clean_name:
            clean_name = re.sub(r'[^a-zA-Z0-9_\-]', '', target.name) or f"project_{int(time.time())}"
    else:
        if not clean_name:
            raise HTTPException(status_code=400, detail='無效的專案名稱。請使用英文字母、數字或底線/連字號。')
        target = (base / 'projects' / clean_name).resolve()
        
    target.mkdir(parents=True, exist_ok=True)
    tpl = (payload.template or 'python').lower()
    
    # Check if target already has user files (don't overwrite existing code)
    has_existing_files = any(f for f in target.iterdir() if not f.name.startswith('.'))
    if not has_existing_files and not (target / "README.md").exists():
        if tpl == "python":
            (target / "main.py").write_text("# -*- coding: utf-8 -*-\n\"\"\"\nPython Project Initialized by Aether Code Agent\n\"\"\"\n\ndef main():\n    print(\"Hello from Aether Code Agent 🚀\")\n\nif __name__ == \"__main__\":\n    main()\n", encoding="utf-8")
            (target / "requirements.txt").write_text("# Project Dependencies\n", encoding="utf-8")
            (target / "README.md").write_text(f"# {clean_name}\n\n自主工程專案已就緒。由 Aether Code Agent 支援。\n", encoding="utf-8")
        elif tpl in ("web", "frontend", "html"):
            (target / "index.html").write_text(f"<!DOCTYPE html>\n<html lang=\"zh-TW\">\n<head>\n  <meta charset=\"UTF-8\">\n  <title>{clean_name}</title>\n  <link rel=\"stylesheet\" href=\"style.css\">\n</head>\n<body>\n  <div id=\"app\">\n    <h1>🚀 {clean_name} Web Project</h1>\n  </div>\n  <script src=\"app.js\"></script>\n</body>\n</html>\n", encoding="utf-8")
            (target / "style.css").write_text("body { font-family: system-ui, sans-serif; background: #0b101e; color: #e2e8f0; margin: 2rem; }\n", encoding="utf-8")
            (target / "app.js").write_text("console.log(\"🚀 Project initialized by Aether Code Agent\");\n", encoding="utf-8")
            (target / "README.md").write_text(f"# {clean_name}\n\n前端網頁工程專案。\n", encoding="utf-8")
        elif tpl in ("node", "javascript", "js"):
            (target / "package.json").write_text("{\n  \"name\": \"" + clean_name.lower() + "\",\n  \"version\": \"1.0.0\",\n  \"main\": \"index.js\",\n  \"scripts\": {\n    \"start\": \"node index.js\"\n  }\n}\n", encoding="utf-8")
            (target / "index.js").write_text("console.log(\"Hello from Aether Code Agent in Node.js 🚀\");\n", encoding="utf-8")
            (target / "README.md").write_text(f"# {clean_name}\n\nNode.js 工程專案。\n", encoding="utf-8")
        else:
            (target / "README.md").write_text(f"# {clean_name}\n\n專案工作區已建立。\n", encoding="utf-8")

    db.set_setting('active_project', clean_name)
    hidden = [h for h in (db.get_setting('hidden_projects') or []) if h != clean_name]
    db.set_setting('hidden_projects', hidden)
    projects_meta = db.get_setting('projects_metadata') or {}
    projects_meta[clean_name] = {'path': str(target), 'custom': is_custom}
    db.set_setting('projects_metadata', projects_meta)
    return {
        'status': 'created',
        'project': clean_name,
        'path': str(target),
        'template': tpl
    }

@app.post('/api/projects/select')
async def select_project(payload: ProjectSelectPayload):
    name = (payload.name or '').strip()
    if name:
        base = settings.base_workspace_dir.resolve()
        projects_meta = db.get_setting('projects_metadata') or {}
        if name in projects_meta:
            target = Path(projects_meta[name].get('path', '')).resolve()
        else:
            target = (base / 'projects' / name).resolve()
        if not target.exists() or not target.is_dir():
            raise HTTPException(status_code=404, detail=f"專案 '{name}' 不存在")
        db.set_setting('active_project', name)
    else:
        db.set_setting('active_project', None)
    return {'status': 'selected', 'active_project': name or None}

@app.delete('/api/projects/{name}')
async def delete_project(name: str, delete_files: bool = False):
    """Remove a project from the list. Files stay on disk unless delete_files is set, and even then only
    projects inside the app's own workspace/projects folder are deleted, never a linked folder elsewhere."""
    import shutil
    clean_name = name.strip()
    projects_dir = (settings.base_workspace_dir / 'projects').resolve()
    projects_meta = db.get_setting('projects_metadata') or {}
    meta = projects_meta.pop(clean_name, None)
    db.set_setting('projects_metadata', projects_meta)

    path = Path(meta['path']).resolve() if meta and meta.get('path') else (projects_dir / clean_name).resolve()
    files_deleted = False
    if delete_files:
        if projects_dir not in path.parents:
            raise HTTPException(status_code=400, detail='Only projects inside the workspace projects folder can have their files deleted.')
        if path.exists():
            shutil.rmtree(path)
            files_deleted = True

    hidden = set(db.get_setting('hidden_projects') or [])
    if path.exists():
        hidden.add(clean_name)
    else:
        hidden.discard(clean_name)
    db.set_setting('hidden_projects', sorted(hidden))

    if db.get_setting('active_project') == clean_name:
        db.set_setting('active_project', None)
    return {'status': 'deleted', 'name': clean_name, 'files_deleted': files_deleted}

@app.get('/api/projects/active')
async def get_active_project():
    active = db.get_setting('active_project')
    base = settings.base_workspace_dir.resolve()
    projects_meta = db.get_setting('projects_metadata') or {}
    if active and active in projects_meta:
        target_path = projects_meta[active].get('path', str(base))
    else:
        target_path = str(base / 'projects' / active) if active else str(base)
    return {
        'active_project': active,
        'path': target_path
    }

@app.post('/api/terminal/exec')
async def execute_terminal_command(payload: TerminalExecPayload):
    cmd = (payload.command or '').strip()
    if not cmd:
        return {'stdout': '', 'stderr': 'No command provided', 'exit_code': 1, 'duration_ms': 0}
    dangerous = ['rm -rf /', 'mkfs', ':(){ :|:& };:', 'dd if=/dev/']
    for d in dangerous:
        if d in cmd:
            return {'stdout': '', 'stderr': f'Command rejected: contains dangerous pattern \'{d}\'', 'exit_code': 126, 'duration_ms': 0}
    project_name = payload.project or db.get_setting('active_project')
    target_cwd = _resolve_terminal_cwd(project_name, payload.cwd)
    start_time = time.time()
    env = child_process_env(project_dir=target_cwd)
    try:
        res = await _run(
            shell_command_in(cmd, str(target_cwd)),
            shell=True,
            capture_output=True,
            timeout=30,
            cwd=str(target_cwd),
            env=env
        )
        duration_ms = round((time.time() - start_time) * 1000, 1)
        def _decode(b):
            if not b:
                return ''
            for enc in ('utf-8', 'cp950', 'gbk', 'latin1'):
                try:
                    return b.decode(enc)
                except Exception:
                    continue
            return b.decode('utf-8', errors='replace')
        out = _decode(res.stdout).strip()
        err = _decode(res.stderr).strip()
        return {
            'stdout': out,
            'stderr': err,
            'exit_code': res.returncode,
            'duration_ms': duration_ms,
            'cwd': str(target_cwd),
            'project': project_name
        }
    except subprocess.TimeoutExpired:
        duration_ms = round((time.time() - start_time) * 1000, 1)
        return {
            'stdout': '',
            'stderr': 'Command timed out after 30 seconds.',
            'exit_code': 124,
            'duration_ms': duration_ms,
            'cwd': str(target_cwd),
            'project': project_name
        }
    except Exception as e:
        duration_ms = round((time.time() - start_time) * 1000, 1)
        return {
            'stdout': '',
            'stderr': f'Execution failed: {str(e)}',
            'exit_code': 1,
            'duration_ms': duration_ms,
            'cwd': str(target_cwd),
            'project': project_name
        }

# ================= Web Access PIN Security =================

@app.get('/api/auth/status')
async def auth_status(request: Request):
    configured = access.pin_configured()
    if _is_local_request(request):
        return {"pin_protected": configured, "authenticated": True, "remote_setup_required": False}
    if not configured:
        return {"pin_protected": False, "authenticated": False, "remote_setup_required": True}
    return {"pin_protected": True, "authenticated": _request_authorized(request), "remote_setup_required": False}

PIN_MAX_FAILURES = 5
PIN_LOCK_SECONDS = 60
_pin_failures: Dict[str, Dict[str, float]] = {}

def _pin_client_key(request: Request) -> str:
    forwarded = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0]
    return (forwarded or (request.client.host if request.client else "") or "unknown").strip()

@app.post('/api/auth/verify-pin')
async def verify_pin(payload: PinVerifyPayload, request: Request, response: Response):
    if not access.pin_configured():
        if not _is_local_request(request):
            raise HTTPException(status_code=403, detail="remote_pin_required")
        return {"status": "ok", "authenticated": True, "token": "open"}
    # A short PIN is guessable in seconds without a limit on attempts
    key = _pin_client_key(request)
    now = time.time()
    entry = _pin_failures.get(key)
    if entry and entry["locked_until"] > now:
        wait = int(entry["locked_until"] - now) + 1
        raise HTTPException(status_code=429, detail=f"嘗試次數過多，請 {wait} 秒後再試", headers={"Retry-After": str(wait)})
    if access.check_pin(payload.pin):
        _pin_failures.pop(key, None)
        # A random session token, not the PIN: the browser keeps it, so it must not reveal the PIN
        token = access.issue_token()
        # Cookie covers requests the frontend can't add headers to (<img src>, downloads)
        response.set_cookie("aether_access_token", token, httponly=True, samesite="lax", max_age=access.SESSION_TTL_SECONDS)
        return {"status": "ok", "authenticated": True, "token": token}
    if len(_pin_failures) > 2000:
        _pin_failures.clear()
    entry = _pin_failures.setdefault(key, {"count": 0, "locked_until": 0.0})
    entry["count"] += 1
    if entry["count"] >= PIN_MAX_FAILURES:
        entry["count"] = 0
        entry["locked_until"] = now + PIN_LOCK_SECONDS
    raise HTTPException(status_code=401, detail="PIN 碼錯誤，請重新輸入")

@app.post('/api/auth/set-pin')
async def set_pin(payload: PinSetPayload):
    if access.pin_configured() and not access.check_pin(payload.old_pin):
        raise HTTPException(status_code=403, detail="原 PIN 碼驗證失敗，無法修改")
    if not payload.enabled or not payload.new_pin:
        access.set_pin(None)
        return {"status": "disabled", "pin_protected": False}
    new_pin_clean = payload.new_pin.strip()
    if len(new_pin_clean) < 4:
        raise HTTPException(status_code=400, detail="PIN 碼長度至少需 4 位數")
    # Signs out every device; they log in again with the new PIN
    access.set_pin(new_pin_clean)
    return {"status": "updated", "pin_protected": True}

# ================= Desktop window lifetime =================

@app.post('/api/desktop/heartbeat')
async def desktop_heartbeat():
    desktop_session.heartbeat()
    return {"status": "ok", "desktop_mode": desktop_session.enabled()}

@app.post('/api/desktop/closing')
async def desktop_closing():
    desktop_session.closing()
    return {"status": "ok"}

# ================= Web Filesystem Tree Browser (for Remote & Mobile) =================

@app.get('/api/system/fs-browse')
async def browse_filesystem(path: Optional[str] = None):
    """
    In-browser directory tree browser for mobile / remote control without GUI dialog.
    """
    if not path or not path.strip():
        if os.name == 'nt':
            import string
            drives = []
            for letter in string.ascii_uppercase:
                drive_str = f"{letter}:\\"
                if os.path.exists(drive_str):
                    drives.append({
                        "name": f"{letter}:",
                        "path": drive_str,
                        "is_dir": True
                    })
            return {"current": "", "parent": None, "items": drives}
        else:
            path = "/"

    target = Path(path).resolve()
    if not target.exists() or not target.is_dir():
        raise HTTPException(status_code=404, detail="Directory not found")

    items = []
    try:
        for entry in os.scandir(str(target)):
            if entry.is_dir(follow_symlinks=False):
                name = entry.name
                if name.startswith('$') or name in ('System Volume Information', 'Recovery', '.git', 'node_modules', '__pycache__'):
                    continue
                try:
                    items.append({
                        "name": name,
                        "path": str(Path(entry.path).resolve()),
                        "is_dir": True
                    })
                except Exception:
                    continue
    except PermissionError:
        pass
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    items.sort(key=lambda x: x["name"].lower())
    parent_path = str(target.parent) if target.parent != target else None
    return {
        "current": str(target),
        "parent": parent_path,
        "items": items
    }

# ================= Streaming Terminal & Process Management =================

active_terminal_processes: Dict[str, Any] = {}


def _resolve_terminal_cwd(project_name: Optional[str], requested_cwd: Optional[str]) -> Path:
    base_dir = _project_dir(project_name)
    if requested_cwd:
        try:
            cand = Path(requested_cwd).expanduser()
            if not cand.is_absolute():
                cand = base_dir / cand
            resolved = cand.resolve()
            if resolved.exists() and resolved.is_dir():
                return resolved
        except Exception:
            pass
    return base_dir


@app.post('/api/terminal/stream')
async def stream_terminal_command(payload: TerminalExecPayload):
    import uuid
    from backend.app.services.terminal_env import resolve_powershell_exe

    cmd = (payload.command or '').strip()
    if not cmd:
        raise HTTPException(status_code=400, detail="No command provided")
    dangerous = ['rm -rf /', 'mkfs', ':(){ :|:& };:', 'dd if=/dev/']
    for d in dangerous:
        if d in cmd:
            raise HTTPException(status_code=400, detail=f"Command rejected: contains dangerous pattern '{d}'")

    project_name = payload.project or db.get_setting('active_project')
    target_cwd = _resolve_terminal_cwd(project_name, payload.cwd)
    shell_kind = (payload.shell or '').strip().lower()

    env = child_process_env(
        project_dir=target_cwd,
        TERM="xterm-256color",
        COLORTERM="truecolor",
        FORCE_COLOR="1",
        CLICOLOR_FORCE="1",
        PY_COLORS="1",
        CARGO_TERM_COLOR="always",
    )

    use_powershell = os.name == 'nt' and shell_kind in ('', 'powershell', 'pwsh', 'ps1', 'auto')
    if use_powershell:
        ps_exe, shell_label = resolve_powershell_exe(env)
    elif os.name == 'nt' and shell_kind == 'cmd':
        ps_exe, shell_label = 'cmd.exe', 'cmd'
    else:
        ps_exe, shell_label = '', os.path.basename(env.get('SHELL', 'sh'))

    proc_id = str(uuid.uuid4())
    cwd_marker = f"__AETHER_CWD_{uuid.uuid4().hex[:8]}="

    async def terminal_generator():
        start_time = time.time()
        proc = None
        final_cwd = str(target_cwd)
        yield {
            "event": "start",
            "data": json.dumps({"command": cmd, "cwd": str(target_cwd), "proc_id": proc_id, "shell": shell_label})
        }
        try:
            if use_powershell:
                cwd_str = str(target_cwd)
                safe_cwd = cwd_str.replace("'", "''")
                ps_lines = [
                    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
                    "$OutputEncoding = [System.Text.Encoding]::UTF8",
                    "if ($PSStyle) { $PSStyle.OutputRendering = 'Ansi' }",
                ]
                if cwd_str.startswith("\\\\"):
                    ps_lines.append(f"Set-Location -LiteralPath '{safe_cwd}'")
                ps_lines.extend([
                    "$global:LASTEXITCODE = 0",
                    cmd,
                    "$__aether_ok = $?",
                    "$__aether_ec = if ($null -ne $LASTEXITCODE -and $LASTEXITCODE -ne 0) { $LASTEXITCODE } elseif (-not $__aether_ok) { 1 } else { 0 }",
                    f"[Console]::Out.WriteLine('{cwd_marker}' + (Get-Location).Path)",
                    "exit $__aether_ec",
                ])
                ps_cmd = "\n".join(ps_lines)
                proc = subprocess.Popen(
                    [ps_exe, "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    cwd=None if cwd_str.startswith("\\\\") else cwd_str,
                    env=env,
                    text=True,
                    encoding='utf-8',
                    errors='replace',
                    bufsize=1,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                proc = subprocess.Popen(
                    shell_command_in(cmd, str(target_cwd)),
                    shell=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    cwd=str(target_cwd),
                    env=env,
                    text=True,
                    encoding='utf-8',
                    errors='replace',
                    bufsize=1,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            active_terminal_processes[proc_id] = proc

            loop = asyncio.get_event_loop()
            while True:
                line = await loop.run_in_executor(None, proc.stdout.readline)
                if not line:
                    if proc.poll() is not None:
                        break
                    await asyncio.sleep(0.05)
                    continue
                stripped_line = line.rstrip("\r\n")
                if stripped_line.startswith(cwd_marker):
                    tracked = stripped_line[len(cwd_marker):].strip()
                    if tracked:
                        final_cwd = tracked
                    continue
                yield {
                    "event": "line",
                    "data": json.dumps({"text": line})
                }

            rc = proc.wait()
            duration_ms = round((time.time() - start_time) * 1000, 1)
            yield {
                "event": "done",
                "data": json.dumps({"exit_code": rc, "duration_ms": duration_ms, "proc_id": proc_id, "cwd": final_cwd, "shell": shell_label})
            }
        except Exception as e:
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e)})
            }
        finally:
            active_terminal_processes.pop(proc_id, None)
            # The client closed the terminal or the stream was cancelled: don't leave the command running
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass

    return EventSourceResponse(terminal_generator())


@app.post('/api/terminal/kill')
async def kill_terminal_command(payload: Optional[Dict[str, str]] = None):
    proc_id = (payload or {}).get("proc_id")
    killed = 0
    if proc_id and proc_id in active_terminal_processes:
        p = active_terminal_processes.pop(proc_id, None)
        if p:
            try:
                p.kill()
                killed += 1
            except Exception:
                pass
    else:
        for pid, p in list(active_terminal_processes.items()):
            try:
                p.kill()
                killed += 1
            except Exception:
                pass
        active_terminal_processes.clear()
    return {"status": "ok", "killed": killed}


@app.get('/api/terminal/context')
async def terminal_prompt_context(project: Optional[str] = None, cwd: Optional[str] = None):
    from backend.app.services.terminal_env import get_terminal_context
    project_name = project or db.get_setting('active_project')
    target_cwd = _resolve_terminal_cwd(project_name, cwd)
    env = child_process_env(project_dir=target_cwd)
    return await asyncio.to_thread(get_terminal_context, target_cwd, env)


@app.get('/api/terminal/complete')
async def terminal_autocomplete(line: str = "", project: Optional[str] = None, cwd: Optional[str] = None):
    from backend.app.services.terminal_env import get_terminal_completions
    project_name = project or db.get_setting('active_project')
    target_cwd = _resolve_terminal_cwd(project_name, cwd)
    env = child_process_env(project_dir=target_cwd)
    return await asyncio.to_thread(get_terminal_completions, line, target_cwd, env)

# ================= Local Workspace Review (Independent of Git) =================

@app.get('/api/review/changes')
async def get_local_review_changes(project: Optional[str] = None):
    from backend.app.services import local_review
    target_project = project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    return await asyncio.to_thread(local_review.scan_changes, target_dir, target_project)


@app.get('/api/review/diff')
async def get_local_review_diff(path: str, project: Optional[str] = None):
    from backend.app.services import local_review
    target_project = project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    try:
        return await asyncio.to_thread(local_review.get_file_diff, target_dir, path)
    except ValueError as e:
        raise HTTPException(status_code=403, detail=str(e))


@app.post('/api/review/reset')
async def reset_local_review_baseline(project: Optional[str] = None):
    from backend.app.services import local_review
    target_project = project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    return await asyncio.to_thread(local_review.reset_baseline, target_dir)


# ================= Git Visual Control & Auto-Commit =================

@app.get('/api/git/status')
async def get_git_status(project: Optional[str] = None):
    target_project = project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)

    git_dir = target_dir / '.git'
    if not git_dir.exists():
        return {
            "is_git": False,
            "branch": None,
            "status": "not_a_repo",
            "modified": [],
            "untracked": [],
            "clean": True,
            "total_changes": 0,
            "truncated": False,
            "additions": 0,
            "deletions": 0,
            "files": [],
            "path": str(target_dir)
        }

    MAX_GIT_FILES = 300
    try:
        branch_res = await _run(
            ["git", "branch", "--show-current"],
            capture_output=True, text=True, cwd=str(target_dir), timeout=5
        )
        branch = branch_res.stdout.strip() or "main"

        status_res = await _run(
            ["git", "status", "--porcelain=v1"],
            capture_output=True, text=True, cwd=str(target_dir), timeout=5
        )
        lines = [l for l in status_res.stdout.splitlines() if l.strip()]
        modified = []
        untracked = []
        status_map: Dict[str, str] = {}
        for l in lines[:MAX_GIT_FILES]:
            prefix = l[:2]
            fpath = l[3:].strip()
            if prefix.startswith('?') or prefix.endswith('?'):
                untracked.append(fpath)
                status_map[fpath] = "untracked"
            else:
                modified.append(fpath)
                status_map[fpath] = prefix.strip() or "M"

        # Compute line additions/deletions across unstaged + staged changes
        file_stats: Dict[str, Dict[str, int]] = {}
        total_added = 0
        total_deleted = 0
        for diff_args in (["git", "diff", "--numstat"], ["git", "diff", "--cached", "--numstat"]):
            ns_res = await _run(diff_args, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(target_dir), timeout=5)
            for dl in (ns_res.stdout or "").splitlines():
                parts = dl.split("\t")
                if len(parts) >= 3:
                    a_str, d_str, p_str = parts[0], parts[1], parts[2].strip()
                    a_val = int(a_str) if a_str.isdigit() else 0
                    d_val = int(d_str) if d_str.isdigit() else 0
                    total_added += a_val
                    total_deleted += d_val
                    if p_str in status_map:
                        entry = file_stats.setdefault(p_str, {"added": 0, "removed": 0})
                        entry["added"] += a_val
                        entry["removed"] += d_val

        files_detail = []
        for fpath, st in status_map.items():
            st_counts = file_stats.get(fpath, {"added": 0, "removed": 0})
            files_detail.append({
                "path": fpath,
                "status": st,
                "added": st_counts["added"],
                "removed": st_counts["removed"],
            })

        return {
            "is_git": True,
            "branch": branch,
            "modified": modified,
            "untracked": untracked,
            "clean": len(lines) == 0,
            "total_changes": len(lines),
            "truncated": len(lines) > MAX_GIT_FILES,
            "additions": total_added,
            "deletions": total_deleted,
            "files": files_detail,
            "path": str(target_dir)
        }
    except Exception as e:
        return {
            "is_git": True,
            "branch": "error",
            "error": str(e),
            "modified": [],
            "untracked": [],
            "clean": True,
            "total_changes": 0,
            "truncated": False,
            "additions": 0,
            "deletions": 0,
            "files": []
        }


@app.get('/api/git/diff')
async def get_git_diff(project: Optional[str] = None, path: Optional[str] = None):
    MAX_DIFF_CHARS = 200_000
    target_project = project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    if not (target_dir / '.git').exists():
        return {"diff": "", "path": path or "", "truncated": False}
    cmd = ["git", "diff", "HEAD"]
    if path:
        cmd.extend(["--", path])
    try:
        res = await _run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(target_dir), timeout=8)
        diff_text = res.stdout or ""
        if not diff_text and path:
            # Fallback for unstaged or untracked file diff
            res2 = await _run(["git", "diff", "--", path], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(target_dir), timeout=8)
            diff_text = res2.stdout or ""
        truncated = len(diff_text) > MAX_DIFF_CHARS
        if truncated:
            diff_text = diff_text[:MAX_DIFF_CHARS] + "\n\n... [Diff truncated after 200,000 characters to keep UI responsive] ..."
        return {"diff": diff_text, "path": path or "", "truncated": truncated}
    except Exception as e:
        return {"diff": f"Error reading diff: {e}", "path": path or "", "truncated": False}

@app.post('/api/git/commit')
async def git_commit(payload: GitCommitPayload):
    target_project = payload.project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)

    if not (target_dir / '.git').exists():
        raise HTTPException(status_code=400, detail=f"Not a git repository: {target_dir}")
    try:
        if payload.stage_all:
            add_res = await _run(["git", "add", "-A"], capture_output=True, text=True, cwd=str(target_dir), timeout=30)
            if add_res.returncode != 0:
                raise HTTPException(status_code=400, detail=add_res.stderr or add_res.stdout or "git add failed")
        res = await _run(
            ["git", "commit", "-m", payload.message],
            capture_output=True, text=True, cwd=str(target_dir), timeout=30
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="git timed out") from None
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="git is not installed") from None
    if res.returncode != 0:
        raise HTTPException(status_code=400, detail=res.stderr or res.stdout or "Commit failed")
    return {"status": "ok", "output": res.stdout.strip()}

@app.post('/api/git/push')
async def git_push(payload: Optional[GitPushPayload] = None):
    p = payload or GitPushPayload()
    target_project = p.project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)

    cmd = ["git", "push"]
    if p.remote and p.branch:
        cmd.extend([p.remote, p.branch])
    try:
        res = await _run(cmd, capture_output=True, text=True, cwd=str(target_dir), timeout=60)
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="git push timed out") from None
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="git is not installed") from None
    if res.returncode != 0:
        raise HTTPException(status_code=400, detail=res.stderr or res.stdout or "Push failed")
    return {"status": "ok", "output": res.stdout.strip() or res.stderr.strip()}

@app.post('/api/git/ai-commit-msg')
async def git_ai_commit_msg(payload: Optional[Dict[str, str]] = None):
    project = (payload or {}).get("project") or db.get_setting('active_project')
    target_dir = _project_dir(project)

    diff = ""
    try:
        diff_res = await _run(["git", "diff", "HEAD"], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", cwd=str(target_dir), timeout=10)
        diff = (diff_res.stdout or "")[:3000].strip()
        if not diff:
            diff_res2 = await _run(["git", "status", "--porcelain=v1"], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", cwd=str(target_dir), timeout=10)
            diff = (diff_res2.stdout or "")[:2000].strip()
    except Exception:
        diff = ""

    if not diff:
        return {"commit_message": "chore: 更新工作區檔案"}

    saved = db.get_setting("active_model_config")
    active_config = ModelConfig(**saved) if saved else ModelConfig(provider="ollama", base_url="http://localhost:11434", model="llama3:latest")
    client = UnifiedLLMClient(active_config.model_copy(update={"max_tokens": 100, "temperature": 0.3}))
    prompt = f"請根據以下 Git Diff 或變更內容，產出一句簡短有力的 Conventional Commits 繁體中文 Commit 訊息（如 'feat: 新增資料夾選取器與終端串流' 或 'fix: 修復工作區路徑隔離'），只輸出該訊息本身，不要附帶其他說明：\n\n{diff}"
    try:
        msg = ""
        async for chunk in client.stream_chat([{"role": "user", "content": prompt}]):
            if chunk.type == "token" and chunk.content:
                msg += chunk.content
            elif chunk.type == "error":
                raise RuntimeError(chunk.content or "LLM error")
        msg_lines = [ln for ln in msg.strip().replace('"', '').replace("`", "").splitlines() if ln.strip()]
        if not msg_lines:
            raise RuntimeError("empty commit message")
        return {"commit_message": msg_lines[0].strip()}
    except Exception:
        return {"commit_message": "feat: 更新專案代碼與架構"}


class GitInitPayload(BaseModel):
    project: Optional[str] = None
    default_branch: str = "main"
    create_gitignore: bool = True


@app.post('/api/git/init')
async def git_init_repo(payload: Optional[GitInitPayload] = None):
    p = payload or GitInitPayload()
    target_project = p.project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    branch = (p.default_branch or "main").strip() or "main"

    if (target_dir / '.git').exists():
        return {"status": "ok", "already_initialized": True, "branch": branch, "created_gitignore": False}

    try:
        res = await _run(["git", "init", "-b", branch], capture_output=True, text=True, cwd=str(target_dir), timeout=15)
        if res.returncode != 0:
            res = await _run(["git", "init"], capture_output=True, text=True, cwd=str(target_dir), timeout=15)
            if res.returncode != 0:
                raise HTTPException(status_code=500, detail=res.stderr or res.stdout or "git init failed")
            await _run(["git", "branch", "-M", branch], capture_output=True, text=True, cwd=str(target_dir), timeout=10)

        created_gitignore = False
        gitignore_path = target_dir / '.gitignore'
        if p.create_gitignore and not gitignore_path.exists():
            gitignore_path.write_text(
                "node_modules/\n.venv/\nvenv/\n__pycache__/\n*.pyc\n.env\n*.log\n.DS_Store\n",
                encoding="utf-8"
            )
            created_gitignore = True
        return {
            "status": "ok",
            "already_initialized": False,
            "branch": branch,
            "created_gitignore": created_gitignore,
            "path": str(target_dir),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"git init failed: {e}")


# ================= Shared Workspace Services (SQLite DB & Live Servers) =================

class DbCreatePayload(BaseModel):
    name: str
    init_sql: Optional[str] = ""
    project: Optional[str] = None


class DbQueryPayload(BaseModel):
    path: str
    sql: str
    max_rows: Optional[int] = 100
    project: Optional[str] = None


@app.get('/api/workspace/db/list')
async def workspace_db_list(project: Optional[str] = None):
    from backend.app.services import project_db
    target_project = project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    items = await asyncio.to_thread(project_db.list_databases, target_dir)
    return {"databases": items, "project": target_project}


@app.post('/api/workspace/db/create')
async def workspace_db_create(payload: DbCreatePayload):
    from backend.app.services import project_db
    target_project = payload.project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    try:
        return await asyncio.to_thread(project_db.create_database, target_dir, payload.name, payload.init_sql or "")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/api/workspace/db/inspect')
async def workspace_db_inspect(path: str, project: Optional[str] = None):
    from backend.app.services import project_db
    target_project = project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    try:
        return await asyncio.to_thread(project_db.inspect_database, target_dir, path)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/api/workspace/db/query')
async def workspace_db_query(payload: DbQueryPayload):
    from backend.app.services import project_db
    target_project = payload.project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    try:
        return await asyncio.to_thread(
            project_db.query_database, target_dir, payload.path, payload.sql, payload.max_rows or 100
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


class ServerStartPayload(BaseModel):
    command: str
    name: Optional[str] = ""
    cwd: Optional[str] = "."
    port: Optional[int] = None
    project: Optional[str] = None


class ServerStopPayload(BaseModel):
    task_id: str


@app.get('/api/workspace/servers')
async def workspace_servers_list(project: Optional[str] = None):
    from backend.app.coding.tools import list_background_processes
    target_project = project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    servers = await asyncio.to_thread(list_background_processes, target_dir)
    return {"servers": servers, "project": target_project}


@app.post('/api/workspace/servers/start')
async def workspace_servers_start(payload: ServerStartPayload):
    from backend.app.coding.tools import start_managed_background_process
    cmd = (payload.command or "").strip()
    if not cmd:
        raise HTTPException(status_code=400, detail="Server command is required")
    target_project = payload.project or db.get_setting('active_project')
    target_dir = _project_dir(target_project)
    sub = (payload.cwd or ".").strip() or "."
    workdir = (target_dir / sub).resolve()
    try:
        workdir.relative_to(target_dir.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="cwd escapes project root")
    if not workdir.is_dir():
        raise HTTPException(status_code=400, detail=f"Directory not found: {sub}")
    try:
        info = await asyncio.to_thread(
            start_managed_background_process,
            cmd,
            workdir,
            payload.port,
            2.5,
            payload.name or "",
            "user",
            target_dir,
        )
        return info
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/api/workspace/servers/stop')
async def workspace_servers_stop(payload: ServerStopPayload):
    from backend.app.coding.tools import stop_managed_background_process
    try:
        return await asyncio.to_thread(stop_managed_background_process, payload.task_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get('/api/workspace/servers/{task_id}/logs')
async def workspace_server_logs(task_id: str, tail: int = 80):
    from backend.app.coding.tools import get_background_process_logs
    try:
        return await asyncio.to_thread(get_background_process_logs, task_id, tail)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))

# Serve Frontend static assets if built
FRONTEND_DIST = (BASE_DIR.parent / "frontend" / "dist").resolve()
if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    if not FRONTEND_DIST.exists():
        raise HTTPException(status_code=404, detail="Frontend dist not built yet. Run 'npm run build' in frontend/.")
    if full_path:
        file_path = (FRONTEND_DIST / full_path).resolve()
        if file_path.is_relative_to(FRONTEND_DIST) and file_path.exists() and file_path.is_file():
            if file_path.suffix.lower() == ".html":
                return FileResponse(
                    str(file_path),
                    headers={
                        "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                        "Pragma": "no-cache",
                        "Expires": "0"
                    }
                )
            return FileResponse(str(file_path))
    index_file = FRONTEND_DIST / "index.html"
    if index_file.exists():
        return FileResponse(
            str(index_file),
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    raise HTTPException(status_code=404, detail="index.html not found in frontend/dist.")


