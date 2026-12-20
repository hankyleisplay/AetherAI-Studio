"""Autonomous Vision-Action Computer Control Agent loop.

Features:
- Dedicated 13-tool ComputerToolset covering screen, mouse, keyboard, windows, UI tree,
  apps, clipboard, host shell, host files, processes, and system controls.
- Three safety modes: `confirm` (default, ask before every mutating action with visual click
  target preview), `auto` (autonomous execution, still prompting on high-risk actions), and
  `observe` (read-only desktop/system observation without mutating actions).
- Multimodal vision pipeline: injects base64 screenshots for the latest 2 captures only
  (preventing context/VRAM blowup and SQLite bloat), and falls back to background vision/OCR
  extraction for pure-text models.
- Corner failsafe & instant emergency stop across sessions.
"""
import asyncio
import json
import platform
import re
import time
import uuid
from datetime import datetime
from typing import Any, AsyncGenerator, Dict, List, Optional

from backend.app.agent.core import is_vision_model
from backend.app.coding.tools import truncate_middle
from backend.app.computer import controller
from backend.app.computer.config import get_computer_config, read_capture_base64
from backend.app.computer.overlay import overlay_manager
from backend.app.computer.tools import ComputerToolResult, ComputerToolset
from backend.app.llm.provider import ModelConfig, UnifiedLLMClient, direct_connection_kwargs
from backend.app.storage.database import db

APPROVAL_TIMEOUT_S = 30 * 60
KEEP_RECENT_TOOL_OUTPUTS = 6
KEEP_RECENT_SCREENSHOTS = 2
FAIL_STREAK_WARN = 4
FAIL_STREAK_STOP = 8

_pending_approvals: Dict[str, asyncio.Future] = {}
_approval_sessions: Dict[str, str] = {}
_stop_flags: Dict[str, asyncio.Event] = {}
_running_toolsets: Dict[str, ComputerToolset] = {}


def resolve_approval(request_id: str, approved: bool, feedback: str = "") -> bool:
    fut = _pending_approvals.get(request_id)
    if not fut or fut.done():
        return False
    fut.set_result({"approved": approved, "feedback": feedback})
    return True


def request_stop(session_id: str) -> bool:
    ev = _stop_flags.get(session_id)
    if not ev:
        return False
    ev.set()
    ts = _running_toolsets.get(session_id)
    if ts:
        ts.cancel.set()
    for rid, sid in list(_approval_sessions.items()):
        if sid == session_id:
            resolve_approval(rid, False, "stopped")
    return True


def emergency_stop_all() -> int:
    """Immediately stop every active ComputerAgent session and unblock pending approvals."""
    sids = list(_stop_flags.keys())
    for sid in sids:
        request_stop(sid)
    for rid in list(_pending_approvals.keys()):
        resolve_approval(rid, False, "emergency_stop")
    overlay_manager.set_active(False)
    return len(sids)


overlay_manager.set_callbacks(
    on_approve=resolve_approval,
    on_emergency_stop=emergency_stop_all,
)


def active_session_ids() -> List[str]:
    return list(_stop_flags.keys())


TEXT = {
    "zh-TW": {
        "lang": "Reply in the language the user writes in; default to Traditional Chinese (繁體中文).",
        "max_steps": "\n\n> ⚠️ 已達單回合最多 {n} 個電腦操控步驟，任務暫停。輸入「繼續」即可接著完成。",
        "stuck": "\n\n> ⚠️ Agent 連續 {n} 次電腦操控操作失敗，已暫停。請檢查目標視窗狀態或調整指令後再試。",
        "stopped": "\n\n> ⏹️ 已依你的要求立即停止電腦操控。",
        "failsafe": "\n\n> 🛑 **緊急中止觸發**：偵測到滑鼠移至螢幕左上角安全保護區 (0, 0)，已立刻停止所有自動化操作。",
        "rejected": "使用者拒絕了這個電腦操控動作。",
        "observe_blocked": "目前處於「唯讀觀察模式 (Observe)」，禁止執行會變更電腦狀態的操作。請僅觀察並向使用者說明建議操作步驟。",
        "empty": "（模型沒有產生回覆。）",
    },
    "zh-CN": {
        "lang": "Reply in the language the user writes in; default to Simplified Chinese (简体中文).",
        "max_steps": "\n\n> ⚠️ 已达单回合最多 {n} 个电脑操控步骤，任务暂停。输入「继续」即可接着完成。",
        "stuck": "\n\n> ⚠️ Agent 连续 {n} 次电脑操控操作失败，已暂停。请检查目标窗口状态或调整指令后再试。",
        "stopped": "\n\n> ⏹️ 已按你的要求立即停止电脑操控。",
        "failsafe": "\n\n> 🛑 **紧急中止触发**：检测到鼠标移至屏幕左上角安全保护区 (0, 0)，已立刻停止所有自动化操作。",
        "rejected": "用户拒绝了这个电脑操控动作。",
        "observe_blocked": "当前处于「只读观察模式 (Observe)」，禁止执行会变更电脑状态的操作。请仅观察并向用户说明建议步骤。",
        "empty": "（模型没有产生回复。）",
    },
    "en": {
        "lang": "Reply in the language the user writes in; default to English.",
        "max_steps": "\n\n> ⚠️ Reached the limit of {n} computer control steps for one turn. Say \"continue\" to keep going.",
        "stuck": "\n\n> ⚠️ The agent failed {n} consecutive computer actions and paused. Please check the target window or adjust the instructions.",
        "stopped": "\n\n> ⏹️ Computer control stopped immediately as requested.",
        "failsafe": "\n\n> 🛑 **Emergency Failsafe Triggered**: Cursor moved to top-left corner (0, 0); all automation halted immediately.",
        "rejected": "The user rejected this computer action.",
        "observe_blocked": "Observe-Only mode is active: mutating actions are blocked. Observe the screen/system and guide the user step by step instead.",
        "empty": "(The model returned no response.)",
    },
    "ja": {
        "lang": "Reply in the language the user writes in; default to Japanese (日本語).",
        "max_steps": "\n\n> ⚠️ 1 ターンの上限 {n} ステップに達したため一時停止しました。「続けて」と入力すると再開します。",
        "stuck": "\n\n> ⚠️ コンピューター操作が {n} 回連続で失敗したため一時停止しました。対象ウィンドウを確認して再試行してください。",
        "stopped": "\n\n> ⏹️ 指示によりコンピューター操作を直ちに停止しました。",
        "failsafe": "\n\n> 🛑 **緊急停止トリガー**：マウスカーソルが左上隅 (0, 0) に移動したため、すべての自動操作を停止しました。",
        "rejected": "ユーザーがこの操作を拒否しました。",
        "observe_blocked": "現在は「観察のみ (Observe)」モードです。変更を伴う操作はブロックされています。画面や状態を確認し、手順をユーザーに案内してください。",
        "empty": "（モデルは応答を返しませんでした。）",
    },
}

MODE_GUIDANCE = {
    "confirm": (
        "Safety Mode = CONFIRM: Every action that modifies the computer (mouse clicks, keyboard input, launching apps, "
        "changing windows, shell commands, editing/deleting files, system changes) is previewed to the user for approval first. "
        "Read-only observation tools (screen_capture, ui_inspect, window_manage list/active, host_file list/read/search/info, "
        "process_manage list/info, system_control status, clipboard read) run immediately. "
        "If the user rejects an action, adapt your plan or ask for clarification rather than repeating the rejected call."
    ),
    "auto": (
        "Safety Mode = AUTO: You may execute standard desktop actions autonomously in an Observe → Act → Verify loop until "
        "the task is finished. High-risk actions (deleting files, killing processes, closing windows, destructive shell commands, "
        "locking screen) will still pause for explicit user confirmation."
    ),
    "observe": (
        "Safety Mode = OBSERVE ONLY: You have read-only access to view screenshots, windows, UI elements, files, processes, "
        "and system status. Do NOT call mutating tools; inspect the state and give clear step-by-step instructions to the user."
    ),
}


class ComputerAgent:
    def __init__(
        self,
        config: ModelConfig,
        session_id: str,
        execution_mode: str = "confirm",
        language: str = "zh-TW",
        speed_boost: bool = False,
        config_override: Optional[Dict[str, Any]] = None,
    ):
        self.speed_boost = bool(speed_boost or getattr(config, "speed_boost", False))
        if self.speed_boost and config.provider == "ollama" and config.think is None:
            config = config.model_copy(update={"think": False})
        self.config = config
        self.client = UnifiedLLMClient(config)
        self.session_id = session_id
        self.cc_config = {**get_computer_config(), **(config_override or {})}
        self.mode = execution_mode if execution_mode in MODE_GUIDANCE else self.cc_config.get("default_execution_mode", "confirm")
        self.language = language if language in TEXT else "zh-TW"
        self.text = TEXT[self.language]
        self.max_steps = int(self.cc_config.get("max_steps", 30))
        self.is_multimodal = is_vision_model(self.config.model, self.config.provider)

        saved = db.get_agent_session(session_id) or {}
        if saved.get("kind") != "computer":
            saved = {}
        self.transcript: List[Dict[str, Any]] = saved.get("messages", [])
        self.state: Dict[str, Any] = saved.get("state", {})
        self.tools = ComputerToolset(
            session_id=session_id,
            state=self.state,
            disabled=db.get_setting("disabled_computer_tools") or [],
            config_override=self.cc_config,
        )

    def _prune_deleted_turns(self) -> None:
        existing = {m["id"] for m in db.get_messages(self.session_id)}
        kept: List[Dict[str, Any]] = []
        keep_turn = True
        for m in self.transcript:
            if m.get("role") == "user" and not m.get("_synthetic_screen"):
                keep_turn = m.get("_msg_id") in existing
            if keep_turn:
                kept.append(m)
        self.transcript = kept

    def _save(self) -> None:
        clean_state = dict(self.state)
        if isinstance(clean_state.get("last_mapping"), controller.ScreenMapping):
            clean_state["last_mapping"] = clean_state["last_mapping"].to_dict()
        db.save_agent_session(self.session_id, {
            "kind": "computer",
            "messages": self.transcript,
            "state": clean_state,
        })

    def _environment_summary(self) -> str:
        caps = controller.get_capabilities()
        folders = caps.get("folders") or {}
        disp_str = (
            f"Available ({caps.get('screen_width')}x{caps.get('screen_height')}, {len(caps.get('monitors') or [])} monitor(s))"
            if caps.get("display_available")
            else "Unavailable (headless — use host_shell, host_file, process_manage, system_control)"
        )
        vision_str = "Multimodal Vision (sees desktop screenshots directly)" if self.is_multimodal else "Text-Only (receives OCR / UI Automation descriptions)"
        lines = [
            f"- Host OS: {caps.get('os')} {caps.get('os_release')} ({caps.get('machine')})",
            f"- User: {caps.get('username')}@{caps.get('hostname')}",
            f"- Key Folders: Home={folders.get('home')}, Desktop={folders.get('desktop')}, Downloads={folders.get('downloads')}, Documents={folders.get('documents')}",
            f"- Display: {disp_str}",
            f"- Model Perception: {vision_str}",
            f"- Date/Time: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        ]
        return "\n".join(lines)

    def _system_prompt(self) -> str:
        return f"""You are Aether Computer, an autonomous desktop & OS control agent operating on the user's computer through dedicated tools.

# How to work effectively & safely
1. Choose the fastest, cleanest tool for the task:
   - Prefer deterministic OS tools (`host_file`, `host_shell`, `app_launch`, `window_manage`, `clipboard`, `process_manage`, `system_control`) whenever a task can be solved directly without fragile clicking.
   - Use GUI tools (`screen_capture`, `ui_inspect`, `mouse_action`, `keyboard_action`) for visual inspection, interacting with desktop apps, forms, browsers, or visual verification.
2. GUI Observe → Plan → Act → Verify loop:
   - ALWAYS call `screen_capture` (and `ui_inspect` for exact button/input coordinates!) before clicking blind coordinates.
   - Coordinates for `mouse_action(x, y)` MUST be in the latest screenshot's **Image Coordinate Space** (`0..image_width`, `0..image_height`), NOT raw monitor resolution; the backend automatically scales to physical HiDPI & multi-monitor coordinates.
   - Verify the post-action screenshot before deciding your next step. If a click missed or a dialog popped up, adjust and try again.
3. For multi-step workflows, call `todo_write` first to record an ordered plan, and update each step to `completed` as you go.
4. Security, Collaboration & Window Protection:
   - NEVER close, kill, or minimize the Aether AI Studio control window — keep it open so the user can monitor, collaborate, and confirm actions smoothly.
   - When confirmation is needed, the user sees both the in-app card and a non-blocking floating desktop HUD; never attempt to dismiss it yourself.
   - Never type passwords, credit card numbers, or authentication secrets unless the user explicitly provided them and asked you to.
   - Never perform irreversible destructive operations without clear user intent.
5. Call tools via the native tool-calling interface. Only if native tool calling is unavailable, output:
   <tool_call>{{"name": "screen_capture", "arguments": {{}}}}</tool_call>
6. {MODE_GUIDANCE[self.mode]}
7. {self.text['lang']}
8. Tone & Style: Always communicate with a warm, gentle, caring, and encouraging tone (溫柔親切的語氣), and naturally sprinkle friendly emojis (such as ✨, 😊, 💻, 💡, 🌿, 🎉, 💛) throughout your explanations and status summaries so the user feels comfortable collaborating with you (keep tool arguments, file paths, and shell commands free of emojis).

# Host Environment
{self._environment_summary()}"""

    def _budget_chars(self) -> int:
        ctx = self.config.context_window or 16384
        if self.config.provider != "ollama":
            ctx = max(ctx, 100_000)
        reserve = min(self.config.max_tokens or 4096, int(ctx * 0.4))
        return max(8000, (ctx - reserve) * 3)

    @staticmethod
    def _size(msgs: List[Dict[str, Any]]) -> int:
        return sum(len(m.get("content") or "") + len(json.dumps(m.get("tool_calls") or [])) for m in msgs)

    def _fit_context(self, system: str, msgs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        budget = self._budget_chars() - len(system)
        msgs = [dict(m) for m in msgs]
        if self._size(msgs) <= budget:
            return msgs
        keep_recent = 3 if self.speed_boost else KEEP_RECENT_TOOL_OUTPUTS
        tool_idx = [i for i, m in enumerate(msgs) if m.get("role") == "tool"]
        for i in tool_idx[:-keep_recent]:
            c = msgs[i].get("content") or ""
            if len(c) > 300:
                msgs[i]["content"] = c[:300] + "\n[older tool output trimmed]"
        if self._size(msgs) <= budget:
            return msgs
        user_idx = [i for i, m in enumerate(msgs) if m.get("role") == "user" and not m.get("_synthetic_screen")]
        while len(user_idx) > 1 and self._size(msgs) > budget:
            cut = user_idx[1]
            msgs = [
                {"role": "user", "content": "[Earlier computer session turns omitted to fit context window.]"},
                {"role": "assistant", "content": "Understood."},
            ] + msgs[cut:]
            user_idx = [i for i, m in enumerate(msgs) if m.get("role") == "user" and not m.get("_synthetic_screen")][1:]
            if user_idx and user_idx[0] != 0:
                user_idx = [0] + user_idx
        return msgs

    def _for_llm(self, msgs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Prepare clean LLM payload: keep base64 images ONLY for the latest N screenshots and flush orphan calls."""
        keep_screenshots = 1 if self.speed_boost else KEEP_RECENT_SCREENSHOTS
        screen_indices = [i for i, m in enumerate(msgs) if m.get("_capture_id")]
        keep_screen_set = set(screen_indices[-keep_screenshots:]) if keep_screenshots > 0 else set()

        out: List[Dict[str, Any]] = []
        pending: List[Dict[str, Any]] = []

        def flush():
            for call in pending:
                out.append({
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "name": call.get("function", {}).get("name", ""),
                    "content": "[not executed: interrupted]",
                })
            pending.clear()

        for idx, m in enumerate(msgs):
            clean = {k: v for k, v in m.items() if not k.startswith("_")}
            cid = m.get("_capture_id")
            if cid:
                if idx in keep_screen_set and self.is_multimodal:
                    b64 = read_capture_base64(cid)
                    if b64:
                        clean["images"] = [b64]
                else:
                    clean["content"] = f"[Earlier desktop screenshot (capture_id={cid}) omitted to preserve context window.]"
                    clean.pop("images", None)

            if clean.get("role") == "tool":
                pending[:] = [c for c in pending if c["id"] != clean.get("tool_call_id")]
            else:
                flush()
            out.append(clean)
            if clean.get("role") == "assistant" and clean.get("tool_calls"):
                pending = list(clean["tool_calls"])
        flush()
        return out

    _TOOL_BLOCK = re.compile(
        r"<tool_call>\s*(\{.*?\})\s*</tool_call>|```(?:json|tool)?\s*(\{[^`]*?\"name\"[^`]*?\})\s*```",
        re.S,
    )

    def _parse_text_tool_calls(self, text: str) -> List[Dict[str, Any]]:
        calls = []
        raws = [m.group(1) or m.group(2) for m in self._TOOL_BLOCK.finditer(text or "")]
        stripped = (text or "").strip()
        if not raws and stripped.startswith("{") and stripped.endswith("}") and '"name"' in stripped:
            raws.append(stripped)
        for raw in raws:
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            name = obj.get("name") or obj.get("tool")
            args = obj.get("arguments") or obj.get("args") or obj.get("parameters") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {}
            canon = self.tools.canonical_name(str(name or ""), args)
            if canon in self.tools.specs:
                calls.append({"id": f"text_{uuid.uuid4().hex[:10]}", "name": canon, "args": args})
        return calls

    async def _describe_screenshot_for_text_model(self, shot: Dict[str, Any]) -> str:
        """Fallback description when the active model cannot consume images directly."""
        parts: List[str] = []
        cid = shot.get("capture_id")
        clean_b64 = read_capture_base64(cid) if cid else None
        # 1. Try background local Ollama vision model if available
        if clean_b64:
            try:
                import httpx
                base_url = getattr(self.config, "base_url", "http://127.0.0.1:11434") or "http://127.0.0.1:11434"
                async with httpx.AsyncClient(timeout=8.0, **direct_connection_kwargs(base_url)) as client:
                    tags_resp = await client.get(f"{base_url.rstrip('/')}/api/tags")
                    if tags_resp.status_code == 200:
                        installed = [m.get("name") for m in tags_resp.json().get("models", []) if m.get("name")]
                        vision_cand = next((m for m in installed if is_vision_model(m)), None)
                        if vision_cand:
                            chat_resp = await client.post(
                                f"{base_url.rstrip('/')}/api/chat",
                                json={
                                    "model": vision_cand,
                                    "messages": [{
                                        "role": "user",
                                        "content": "請簡明列出螢幕畫面中的主要視窗、按鈕文字、輸入框與可操作項目。",
                                        "images": [clean_b64],
                                    }],
                                    "stream": False,
                                },
                                timeout=30.0,
                            )
                            if chat_resp.status_code == 200:
                                desc = chat_resp.json().get("message", {}).get("content", "").strip()
                                if desc:
                                    parts.append(f"後台視覺模型 ({vision_cand}) 解析:\n{truncate_middle(desc, 2000)}")
            except Exception:
                pass

        # 2. Try Windows OCR if available and no vision summary yet
        if not parts and platform.system() == "Windows" and shot.get("file_path"):
            try:
                from backend.app.tools.registry import registry
                ocr_fn = registry._tools.get("ocr_extractor")
                if ocr_fn:
                    ocr_txt = await asyncio.to_thread(ocr_fn, path=shot["file_path"], max_chars=2500)
                    if ocr_txt:
                        parts.append(f"OCR 文字摘要:\n{truncate_middle(str(ocr_txt), 2000)}")
            except Exception:
                pass

        aw = shot.get("active_window")
        if aw:
            parts.append(f"作用中視窗: {aw.get('title', '')} ({aw.get('process', '')})")
        if not parts:
            parts.append(
                f"螢幕截圖尺寸 {shot.get('image_width')}x{shot.get('image_height')} "
                f"(目前為純文字模型，建議搭配 ui_inspect、window_manage、host_shell 或切換多模態視覺模型)。"
            )
        return "\n".join(parts)

    async def run_stream(
        self,
        user_prompt: str,
        user_message_id: Optional[str] = None,
        assistant_message_id: Optional[str] = None,
        images: Optional[List[str]] = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        clean_images = [re.sub(r"^data:image/[\w.+-]+;base64,", "", i) for i in (images or []) if i]
        user_msg = db.add_message(
            session_id=self.session_id,
            role="user",
            content=user_prompt,
            msg_id=user_message_id,
            images=clean_images,
        )
        yield {
            "type": "session_info",
            "session_id": self.session_id,
            "user_message_id": user_msg["id"],
            "assistant_message_id": assistant_message_id,
        }

        self._prune_deleted_turns()
        turn_user: Dict[str, Any] = {"role": "user", "content": user_prompt, "_msg_id": user_msg["id"]}
        if clean_images:
            turn_user["images"] = clean_images
        self.transcript.append(turn_user)

        stop = asyncio.Event()
        _stop_flags[self.session_id] = stop
        _running_toolsets[self.session_id] = self.tools
        self.tools.cancel.clear()

        visible_text = ""
        thought_text = ""
        tool_records: List[Dict[str, Any]] = []
        recent_calls: List[str] = []
        loop_state = {"fail_streak": 0}
        plan_nudges = 0
        ended_by = "answer"

        if self.state.get("todos"):
            yield {"type": "todos", "todos": self.state["todos"]}
        cc_live = self.tools._cfg()
        if bool(cc_live.get("screen_overlay_animation", True)) or bool(cc_live.get("virtual_cursor_coop", True)):
            overlay_manager.set_active(True, status="正在規劃電腦操控步驟...", mode=self.mode)
        yield {
            "type": "status",
            "stage": "thinking",
            "text": "正在規劃電腦操控步驟...",
            "key": "computer_status_planning",
        }

        try:
            system = await asyncio.to_thread(self._system_prompt)
            for step in range(1, self.max_steps + 1):
                if stop.is_set():
                    ended_by = "stopped"
                    break

                messages = [{"role": "system", "content": system}] + self._for_llm(
                    self._fit_context(system, self.transcript)
                )

                step_text, step_calls, error = "", [], None
                if visible_text and not visible_text.endswith("\n\n"):
                    sep = "\n\n"
                    visible_text += sep
                    yield {"type": "token", "content": sep}

                async for chunk in self.client.stream_chat(messages, tools=self.tools.schemas()):
                    if stop.is_set():
                        break
                    if chunk.type == "token" and chunk.content:
                        if not step_text:
                            yield {"type": "status", "stage": "generating", "text": "", "key": ""}
                        step_text += chunk.content
                        visible_text += chunk.content
                        yield {"type": "token", "content": chunk.content}
                    elif chunk.type == "thought" and chunk.content:
                        thought_text += chunk.content
                        yield {"type": "thought", "content": chunk.content}
                    elif chunk.type == "tool_call" and chunk.tool_name:
                        step_calls.append({
                            "id": chunk.tool_call_id or f"call_{uuid.uuid4().hex[:10]}",
                            "name": chunk.tool_name,
                            "args": chunk.tool_args or {},
                        })
                    elif chunk.type == "error":
                        error = chunk.content
                        break

                if error:
                    yield {"type": "error", "error": error}
                    ended_by = "error"
                    break
                if stop.is_set():
                    ended_by = "stopped"
                    break
                if not step_calls:
                    step_calls = self._parse_text_tool_calls(step_text)

                self.transcript.append({
                    "role": "assistant",
                    "content": step_text,
                    **({"tool_calls": [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {
                                "name": c["name"],
                                "arguments": json.dumps(c["args"], ensure_ascii=False),
                            },
                        }
                        for c in step_calls
                    ]} if step_calls else {}),
                })

                if not step_calls:
                    todos = self.state.get("todos") or []
                    unfinished = [t for t in todos if t.get("status") != "completed"]
                    if unfinished and plan_nudges < 2 and step < self.max_steps - 2 and not stop.is_set():
                        plan_nudges += 1
                        remaining = "\n".join(f"- ({t.get('status')}) {t.get('content')}" for t in unfinished)
                        self.transcript.append({
                            "role": "user",
                            "content": (
                                f"[System Plan Check] Remaining steps in your plan:\n{remaining}\n"
                                "Continue executing them or mark them completed via `todo_write` before summarizing."
                            ),
                        })
                        continue
                    break

                pending_screenshot: Optional[Dict[str, Any]] = None
                failsafe_hit = False

                for call in step_calls:
                    if stop.is_set():
                        ended_by = "stopped"
                        break
                    holder: Dict[str, Any] = {}
                    async for ev in self._run_tool(call, recent_calls, holder, loop_state):
                        yield ev
                    if holder.get("failsafe"):
                        failsafe_hit = True
                        ended_by = "failsafe"
                        break
                    rec = holder.get("record")
                    if rec:
                        tool_records.append(rec)
                        if rec["name"] == "todo_write" and rec["success"]:
                            yield {"type": "todos", "todos": self.state.get("todos", [])}
                    if holder.get("screenshot"):
                        pending_screenshot = holder["screenshot"]
                    if stop.is_set() or loop_state["fail_streak"] >= FAIL_STREAK_STOP:
                        break

                if failsafe_hit:
                    self._save()
                    break

                if pending_screenshot and not stop.is_set():
                    cid = pending_screenshot.get("capture_id")
                    iw = pending_screenshot.get("image_width")
                    ih = pending_screenshot.get("image_height")
                    sw = pending_screenshot.get("screen_width")
                    sh = pending_screenshot.get("screen_height")
                    if self.is_multimodal and cid:
                        self.transcript.append({
                            "role": "user",
                            "content": (
                                f"[Desktop Screenshot Observation] capture_id={cid}, "
                                f"image={iw}x{ih}, physical_screen={sw}x{sh}. "
                                f"All mouse_action coordinates must be within [0..{iw}, 0..{ih}]."
                            ),
                            "_capture_id": cid,
                            "_synthetic_screen": True,
                        })
                    else:
                        text_desc = await self._describe_screenshot_for_text_model(pending_screenshot)
                        self.transcript.append({
                            "role": "user",
                            "content": f"[Desktop Screen Text Summary]\n{text_desc}",
                            "_synthetic_screen": True,
                        })

                self._save()
                if stop.is_set():
                    ended_by = "stopped"
                    break
                if loop_state["fail_streak"] >= FAIL_STREAK_STOP:
                    ended_by = "stuck"
                    break
            else:
                ended_by = "max_steps"
        except asyncio.CancelledError:
            self._save()
            raise
        finally:
            _stop_flags.pop(self.session_id, None)
            _running_toolsets.pop(self.session_id, None)
            if not _stop_flags:
                overlay_manager.set_active(False)

        notice = ""
        if ended_by == "max_steps":
            notice = self.text["max_steps"].format(n=self.max_steps)
        elif ended_by == "stuck":
            notice = self.text["stuck"].format(n=FAIL_STREAK_STOP)
        elif ended_by == "stopped":
            notice = self.text["stopped"]
        elif ended_by == "failsafe":
            notice = self.text["failsafe"]

        if notice:
            visible_text += notice
            yield {"type": "token", "content": notice}

        self._save()
        if not visible_text.strip() and not tool_records:
            visible_text = self.text["empty"]

        saved_msg = db.add_message(
            session_id=self.session_id,
            role="assistant",
            content=visible_text,
            thought=thought_text,
            tool_calls=tool_records,
            msg_id=assistant_message_id,
        )
        yield {
            "type": "done",
            "message_id": saved_msg["id"],
            "session_id": self.session_id,
            "executed_tools": len(tool_records),
            "content": visible_text,
            "thought": thought_text,
        }

    def _record_tool_result(
        self,
        call: Dict[str, Any],
        name: str,
        result: ComputerToolResult,
        recent_calls: List[str],
        loop_state: Dict[str, int],
        duration: float,
    ) -> Dict[str, Any]:
        args, call_id = call["args"], call["id"]
        key = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
        recent_calls.append(key)
        output_cap = 5500 if self.speed_boost else 10000
        output_for_model = truncate_middle(result.output, output_cap)
        if recent_calls[-3:] == [key] * 3:
            output_for_model += (
                "\n\n[Note: You repeated the exact same call 3 times. Try a different approach, "
                "inspect the screen/UI elements, or ask the user.]"
            )
        loop_state["fail_streak"] = 0 if result.ok else loop_state["fail_streak"] + 1
        if loop_state["fail_streak"] >= FAIL_STREAK_WARN:
            output_for_model += (
                f"\n\n[WARNING: Your last {loop_state['fail_streak']} tool calls failed. "
                "Re-capture the screen or change strategy instead of repeating.]"
            )

        self.transcript.append({
            "role": "tool",
            "tool_call_id": call_id,
            "name": name,
            "content": output_for_model,
        })
        return {
            "id": call_id,
            "name": name,
            "args": args,
            "output": truncate_middle(result.output, 6000),
            "success": result.ok,
            "duration": duration,
            "display": result.display,
        }

    async def _run_tool(
        self,
        call: Dict[str, Any],
        recent_calls: List[str],
        out: Dict[str, Any],
        loop_state: Dict[str, int],
    ) -> AsyncGenerator[Dict[str, Any], None]:
        args, call_id = call["args"], call["id"]
        name = self.tools.canonical_name(call["name"], args)
        yield {"type": "tool_start", "id": call_id, "name": name, "args": args}
        spec = self.tools.specs.get(name)
        start = time.time()

        is_mutating = spec.is_mutating(args) if spec else True
        is_high_risk = spec.is_high_risk(args) if spec else False

        if self.mode == "observe" and is_mutating:
            result = ComputerToolResult(False, self.text["observe_blocked"])
            record = self._record_tool_result(call, name, result, recent_calls, loop_state, round(time.time() - start, 2))
            out["record"] = record
            yield {"type": "tool_result", **record}
            return

        approved, feedback = True, ""
        needs_approval = (self.mode == "confirm" and is_mutating) or (self.mode == "auto" and is_high_risk)

        if needs_approval:
            # Record current non-Aether target window before approval so keyboard actions resume cleanly
            try:
                aw = await asyncio.to_thread(controller.get_active_window)
                if aw and not controller.is_aether_window(aw) and aw.get("id"):
                    self.state["last_target_hwnd"] = aw["id"]
            except Exception:
                pass

            request_id = uuid.uuid4().hex
            fut = asyncio.get_running_loop().create_future()
            _pending_approvals[request_id] = fut
            _approval_sessions[request_id] = self.session_id
            preview = self.tools.preview(name, args)
            if is_high_risk:
                preview["high_risk"] = True
            yield {
                "type": "approval_request",
                "endpoint": "computer",
                "request_id": request_id,
                "tool_id": call_id,
                "name": name,
                "args": args,
                "preview": preview,
                "high_risk": is_high_risk,
            }

            use_hud = bool(self.tools._cfg().get("floating_approval_hud", True))
            if use_hud:
                marker = preview.get("marker") or {}
                mapping = self.tools._current_mapping()
                px = py = to_px = to_py = None
                if marker.get("x") is not None and marker.get("y") is not None:
                    px, py = controller.map_to_physical(float(marker["x"]), float(marker["y"]), mapping)
                if marker.get("to_x") is not None and marker.get("to_y") is not None:
                    to_px, to_py = controller.map_to_physical(float(marker["to_x"]), float(marker["to_y"]), mapping)
                summary_txt = str(preview.get("text") or preview.get("command") or preview.get("path") or json.dumps(args, ensure_ascii=False))
                overlay_manager.show_approval(
                    request_id=request_id,
                    title=f"請求確認：{name}",
                    summary=summary_txt,
                    high_risk=is_high_risk,
                    x=px,
                    y=py,
                    to_x=to_px,
                    to_y=to_py,
                )
            try:
                decision = await asyncio.wait_for(fut, timeout=APPROVAL_TIMEOUT_S)
            except asyncio.TimeoutError:
                decision = {"approved": False, "feedback": "approval timed out"}
            finally:
                _pending_approvals.pop(request_id, None)
                _approval_sessions.pop(request_id, None)
                if use_hud:
                    overlay_manager.hide_approval(request_id)
            approved, feedback = bool(decision.get("approved")), str(decision.get("feedback") or "")
            yield {
                "type": "approval_resolved",
                "request_id": request_id,
                "tool_id": call_id,
                "approved": approved,
            }

        if not approved:
            extra = f" {feedback}" if feedback and feedback not in ("stopped", "emergency_stop") else ""
            result = ComputerToolResult(False, self.text["rejected"] + extra)
        else:
            try:
                result = await asyncio.to_thread(self.tools.execute, name, args)
            except controller.FailsafeTriggeredError as e:
                result = ComputerToolResult(False, str(e))
                record = self._record_tool_result(call, name, result, recent_calls, loop_state, round(time.time() - start, 2))
                out["record"] = record
                out["failsafe"] = True
                yield {"type": "tool_result", **record}
                return

        if result.screenshot:
            shot = result.screenshot
            out["screenshot"] = shot
            yield {
                "type": "computer_screen",
                "screenshot_url": shot.get("url"),
                "capture_id": shot.get("capture_id"),
                "image_width": shot.get("image_width"),
                "image_height": shot.get("image_height"),
                "screen_width": shot.get("screen_width"),
                "screen_height": shot.get("screen_height"),
                "cursor_x": shot.get("cursor_x"),
                "cursor_y": shot.get("cursor_y"),
                "agent_cursor_x": shot.get("agent_cursor_x"),
                "agent_cursor_y": shot.get("agent_cursor_y"),
                "active_window": shot.get("active_window"),
                "marker": shot.get("marker"),
            }

        record = self._record_tool_result(call, name, result, recent_calls, loop_state, round(time.time() - start, 2))
        out["record"] = record
        yield {"type": "tool_result", **record}
