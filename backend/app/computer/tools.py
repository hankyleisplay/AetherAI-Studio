"""Full-computer control toolset for ComputerAgent.

Covers GUI observation/interaction, window management, UI accessibility inspection,
application/URL launching, clipboard, unrestricted host shell & file manager,
process management, and OS system controls, with built-in safety guardrails.
"""
import fnmatch
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import psutil

from backend.app.coding.tools import _decode, _kill_tree, _shell_command, truncate_middle
from backend.app.computer import controller
from backend.app.computer.config import get_computer_config
from backend.app.computer.overlay import overlay_manager
from backend.app.config import child_process_env

IS_WINDOWS = platform.system() == "Windows"
MAX_HOST_READ_CHARS = 16000
MAX_SEARCH_RESULTS = 100
SEARCH_SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "$Recycle.Bin",
    "System Volume Information", "Windows", "WinSxS", "Library", ".Trash", ".cache",
}

_BLOCKED_SHELL_PATTERNS = (
    "rm -rf /",
    "rm -rf /*",
    "rm -fr /",
    "rm -fr /*",
    "mkfs.",
    "mkfs ",
    "format c:",
    "diskpart",
    "dd if=/dev/",
    ":(){ :|:& };:",
    "bcdedit /delete",
    "reg delete hklm\\system",
    "remove-item -recurse -force c:\\",
    "remove-item -force -recurse c:\\",
    "rd /s /q c:\\",
    "rmdir /s /q c:\\",
)

_HIGH_RISK_SHELL_RE = re.compile(
    r"(?i)\b(?:"
    r"(?:shutdown|reboot|restart-computer|stop-computer|remove-item|taskkill|reg\s+delete|net\s+user|icacls|set-executionpolicy|diskutil\s+erase)\b"
    r"|rm\s+-[a-z]*[rf][a-z]*\b"
    r"|del\s+/[fsq]\b"
    r"|rmdir\s+/s\b"
    r"|kill\s+-9(?:\s|$|[;&|])"
    r"|chmod\s+777\s+/"
    r"|format\s+[a-z]:(?:\s|$|[\\/])"
    r")"
)

_PROTECTED_PROCESS_NAMES = {
    "system", "system idle process", "registry", "smss.exe", "csrss.exe",
    "wininit.exe", "services.exe", "lsass.exe", "winlogon.exe", "systemd", "launchd", "init",
}


@dataclass
class ComputerToolResult:
    ok: bool
    output: str
    display: Dict[str, Any] = field(default_factory=dict)
    screenshot: Optional[Dict[str, Any]] = None


@dataclass
class ComputerToolSpec:
    name: str
    description: str
    parameters: Dict[str, Any]
    required: List[str]
    mutating_mode: str  # "read_only" | "mutating" | "mixed"
    mutating_fn: Callable[[Dict[str, Any]], bool]
    high_risk_fn: Callable[[Dict[str, Any]], bool]
    fn: Callable[..., ComputerToolResult]

    def is_mutating(self, args: Dict[str, Any]) -> bool:
        try:
            return bool(self.mutating_fn(args or {}))
        except Exception:
            return self.mutating_mode != "read_only"

    def is_high_risk(self, args: Dict[str, Any]) -> bool:
        try:
            return bool(self.high_risk_fn(args or {}))
        except Exception:
            return False

    def schema(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {"type": "object", "properties": self.parameters, "required": self.required},
            },
        }


def _resolve_host_path(raw_path: str) -> Path:
    text = (raw_path or "").strip()
    home = Path.home()
    if not text or text in ("~", "home", "HOME"):
        return home.resolve()
    low = text.lower()
    shortcuts = {
        "desktop": home / "Desktop",
        "桌面": home / "Desktop",
        "downloads": home / "Downloads",
        "下載": home / "Downloads",
        "documents": home / "Documents",
        "文件": home / "Documents",
        "pictures": home / "Pictures",
        "music": home / "Music",
        "videos": home / "Videos",
    }
    if low in shortcuts:
        return shortcuts[low].resolve()
    for prefix, base in shortcuts.items():
        if low.startswith(prefix + "/") or low.startswith(prefix + "\\"):
            rest = text[len(prefix) + 1:]
            return (base / rest).resolve()
    expanded = os.path.expandvars(os.path.expanduser(text))
    p = Path(expanded)
    if not p.is_absolute():
        p = home / p
    return p.resolve()


def _is_protected_delete_path(target: Path) -> bool:
    resolved = target.resolve()
    home = Path.home().resolve()
    if resolved == home:
        return True
    # Root drive check (e.g. "/" or "C:\")
    if resolved == resolved.parent:
        return True
    norm = str(resolved).replace("\\", "/").rstrip("/").lower()
    protected_prefixes = {
        "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/boot", "/dev", "/proc", "/sys", "/var",
        "/tmp", "/home", "/root",
        "/system", "/library", "/applications",
        "c:/windows", "c:/program files", "c:/program files (x86)", "c:/programdata", "c:/users",
    }
    if norm in protected_prefixes:
        return True
    if norm.startswith("c:/windows/") or norm.startswith("/system/"):
        return True
    return False


def _is_catastrophic_shell(command: str) -> Optional[str]:
    low = re.sub(r"\s+", " ", (command or "").strip().lower())
    for pat in _BLOCKED_SHELL_PATTERNS:
        if pat in low:
            return pat
    return None


class ComputerToolset:
    def __init__(
        self,
        session_id: str,
        state: Dict[str, Any],
        disabled: Optional[List[str]] = None,
        config_override: Optional[Dict[str, Any]] = None,
    ):
        self.session_id = session_id
        self.state = state
        self.disabled = set(disabled or [])
        self._config_override = config_override
        self.cancel = threading.Event()
        self.specs: Dict[str, ComputerToolSpec] = {}
        self._register_all()

    def _cfg(self) -> Dict[str, Any]:
        cfg = get_computer_config()
        if self._config_override:
            cfg = {**cfg, **self._config_override}
        return cfg

    def _current_mapping(self) -> Optional[controller.ScreenMapping]:
        raw = self.state.get("last_mapping")
        mapping = controller.ScreenMapping.from_dict(raw)
        if mapping is None and controller.has_display():
            mapping = controller.default_screen_mapping()
        return mapping

    def _save_mapping(self, shot: Dict[str, Any]) -> None:
        m = shot.get("mapping")
        if isinstance(m, controller.ScreenMapping):
            self.state["last_mapping"] = m.to_dict()
        elif isinstance(m, dict):
            self.state["last_mapping"] = dict(m)
        self.state["last_screenshot_url"] = shot.get("url")
        self.state["last_capture_id"] = shot.get("capture_id")

    def _maybe_post_screenshot(self, capture_after: Optional[bool], delay: float = 0.35) -> Optional[Dict[str, Any]]:
        cfg = self._cfg()
        should = cfg.get("auto_screenshot_after_action", True) if capture_after is None else bool(capture_after)
        if not should or not controller.has_display():
            return None
        end = time.time() + delay
        while time.time() < end:
            if self.cancel.is_set():
                return None
            time.sleep(min(0.05, max(0.0, end - time.time())))
        try:
            shot = controller.capture_screen(
                session_id=self.session_id,
                monitor=0,
                max_width=int(cfg.get("screenshot_max_width", 1280)),
                grid=bool(cfg.get("show_coordinate_grid", True)),
            )
            self._save_mapping(shot)
            return shot
        except Exception:
            return None

    def schemas(self) -> List[Dict[str, Any]]:
        return [s.schema() for name, s in self.specs.items() if name not in self.disabled]

    def canonical_name(self, raw_name: str, args: Optional[Dict[str, Any]] = None) -> str:
        name = (raw_name or "").strip().lower()
        if name in self.specs:
            return name
        aliases = {
            "screenshot": "screen_capture",
            "take_screenshot": "screen_capture",
            "capture_screen": "screen_capture",
            "click": "mouse_action",
            "mouse_click": "mouse_action",
            "mouse_move": "mouse_action",
            "scroll": "mouse_action",
            "drag": "mouse_action",
            "type": "keyboard_action",
            "type_text": "keyboard_action",
            "keyboard_type": "keyboard_action",
            "hotkey": "keyboard_action",
            "press_key": "keyboard_action",
            "list_windows": "window_manage",
            "focus_window": "window_manage",
            "windows": "window_manage",
            "inspect_ui": "ui_inspect",
            "open_app": "app_launch",
            "open_url": "app_launch",
            "launch_app": "app_launch",
            "run_command": "host_shell",
            "shell": "host_shell",
            "bash": "host_shell",
            "powershell": "host_shell",
            "read_file": "host_file",
            "write_file": "host_file",
            "list_dir": "host_file",
            "file_manager": "host_file",
            "processes": "process_manage",
            "list_processes": "process_manage",
            "system_info": "system_control",
            "system_status": "system_control",
            "sleep": "wait",
        }
        return aliases.get(name, name)

    def _register(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        required: List[str],
        mutating_mode: str,
        fn: Callable[..., ComputerToolResult],
        mutating_fn: Optional[Callable[[Dict[str, Any]], bool]] = None,
        high_risk_fn: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> None:
        if mutating_fn is None:
            mutating_fn = (lambda _a, m=mutating_mode: m != "read_only")
        if high_risk_fn is None:
            high_risk_fn = (lambda _a: False)
        self.specs[name] = ComputerToolSpec(
            name=name,
            description=description,
            parameters=parameters,
            required=required,
            mutating_mode=mutating_mode,
            mutating_fn=mutating_fn,
            high_risk_fn=high_risk_fn,
            fn=fn,
        )

    def execute(self, name: str, args: Dict[str, Any]) -> ComputerToolResult:
        canon = self.canonical_name(name, args)
        if canon in self.disabled:
            return ComputerToolResult(False, f"工具 '{canon}' 目前已被使用者停用，無法執行。")
        spec = self.specs.get(canon)
        if not spec:
            return ComputerToolResult(False, f"未知的電腦操控工具 '{name}'。")
        try:
            return spec.fn(**(args or {}))
        except controller.FailsafeTriggeredError:
            raise
        except controller.DisplayUnavailableError as e:
            return ComputerToolResult(False, f"顯示器不可用：{e}")
        except TypeError as e:
            return ComputerToolResult(False, f"工具 '{canon}' 參數錯誤：{e}")
        except Exception as e:
            return ComputerToolResult(False, f"工具 '{canon}' 執行失敗：{e}")

    def preview(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        canon = self.canonical_name(name, args)
        a = args or {}
        last_url = self.state.get("last_screenshot_url")
        mapping = self._current_mapping()
        img_w = mapping.image_width if mapping else None
        img_h = mapping.image_height if mapping else None

        if canon == "mouse_action":
            act = str(a.get("action") or "click")
            x = a.get("x")
            y = a.get("y")
            to_x = a.get("to_x")
            to_y = a.get("to_y")
            btn = a.get("button") or "left"
            if act == "drag":
                summary = f"滑鼠拖曳 ({btn}): ({x}, {y}) → ({to_x}, {to_y})"
            elif act == "scroll":
                summary = f"滑鼠滾動 at ({x}, {y}): delta_y={a.get('delta_y', 0)}, delta_x={a.get('delta_x', 0)}"
            else:
                summary = f"滑鼠 {act} ({btn}) at ({x}, {y})"
            marker: Dict[str, Any] = {}
            if x is not None and y is not None:
                marker["x"] = x
                marker["y"] = y
            if to_x is not None and to_y is not None:
                marker["to_x"] = to_x
                marker["to_y"] = to_y
            return {
                "kind": "computer",
                "action": act,
                "text": summary,
                "screenshot_url": last_url,
                "image_width": img_w,
                "image_height": img_h,
                "marker": marker or None,
            }

        if canon == "keyboard_action":
            act = str(a.get("action") or "type")
            if act == "type":
                txt = str(a.get("text") or "")
                shown = txt if len(txt) <= 160 else txt[:160] + "…"
                summary = f"鍵盤輸入文字：{shown}"
            elif act == "hotkey":
                ks = a.get("keys") or []
                summary = f"按下快捷鍵：{' + '.join(str(k) for k in ks)}"
            else:
                summary = f"鍵盤動作 {act}：{a.get('key') or a.get('keys') or ''}"
            return {
                "kind": "computer",
                "action": act,
                "text": summary,
                "screenshot_url": last_url,
                "image_width": img_w,
                "image_height": img_h,
            }

        if canon == "host_shell":
            cwd = str(_resolve_host_path(a.get("cwd") or "~"))
            return {
                "kind": "command",
                "command": str(a.get("command") or ""),
                "cwd": cwd,
            }

        if canon == "host_file":
            act = str(a.get("action") or "")
            p = a.get("path") or ""
            dest = a.get("destination") or ""
            extra = f" → {dest}" if dest else ""
            return {"kind": "action", "text": f"host_file [{act}] {p}{extra}"}

        if canon == "window_manage":
            return {"kind": "action", "text": f"window_manage [{a.get('action')}] target={a.get('target')}"}

        if canon == "app_launch":
            return {"kind": "action", "text": f"app_launch [{a.get('action')}] {a.get('target')}"}

        if canon == "clipboard":
            txt = str(a.get("text") or "")
            shown = txt if len(txt) <= 120 else txt[:120] + "…"
            return {"kind": "action", "text": f"寫入剪貼簿：{shown}"}

        if canon == "process_manage":
            return {"kind": "action", "text": f"結束處理程序 PID={a.get('pid')}"}

        if canon == "system_control":
            return {"kind": "action", "text": f"系統控制 [{a.get('action')}] {a.get('value') or a.get('message') or ''}".strip()}

        return {"kind": "action", "text": f"{canon} {json.dumps(a, ensure_ascii=False)[:200]}"}

    # ------------------------------------------------------------------
    # Tool registration & implementations
    # ------------------------------------------------------------------

    def _register_all(self) -> None:
        # 1. screen_capture
        self._register(
            name="screen_capture",
            description="Capture the current desktop screenshot (full screen, monitor index, or region) with optional coordinate grid overlay.",
            parameters={
                "monitor": {"type": "integer", "description": "Monitor index (0=primary, -1=all monitors combined). Default: 0."},
                "region": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Optional [left, top, width, height] region in physical screen pixels.",
                },
                "grid": {"type": "boolean", "description": "Overlay subtle coordinate grid every 200px (default follows setting)."},
            },
            required=[],
            mutating_mode="read_only",
            fn=self._screen_capture,
        )

        # 2. mouse_action
        self._register(
            name="mouse_action",
            description="Control the desktop mouse cursor using screenshot pixel coordinates (x, y). Supports move, click, double_click, triple_click, right_click, middle_click, drag, down, up, scroll.",
            parameters={
                "action": {
                    "type": "string",
                    "enum": ["move", "click", "double_click", "triple_click", "right_click", "middle_click", "drag", "down", "up", "scroll"],
                    "description": "Mouse operation to perform.",
                },
                "x": {"type": "number", "description": "Target X coordinate in the latest screenshot coordinate space."},
                "y": {"type": "number", "description": "Target Y coordinate in the latest screenshot coordinate space."},
                "to_x": {"type": "number", "description": "Destination X coordinate (required for 'drag')."},
                "to_y": {"type": "number", "description": "Destination Y coordinate (required for 'drag')."},
                "button": {"type": "string", "enum": ["left", "right", "middle"], "description": "Mouse button (default: 'left')."},
                "delta_y": {"type": "integer", "description": "Vertical scroll steps (positive = scroll down, negative = scroll up)."},
                "delta_x": {"type": "integer", "description": "Horizontal scroll steps."},
                "capture_after": {"type": "boolean", "description": "Whether to take a verification screenshot after the action."},
            },
            required=["action"],
            mutating_mode="mutating",
            fn=self._mouse_action,
        )

        # 3. keyboard_action
        self._register(
            name="keyboard_action",
            description="Type Unicode text (supports Chinese/Japanese/English/symbols) or press single keys and hotkeys (e.g. ['ctrl', 'c'], ['alt', 'tab'], ['win', 'r']).",
            parameters={
                "action": {
                    "type": "string",
                    "enum": ["type", "press", "hotkey", "key_down", "key_up"],
                    "description": "Keyboard operation to perform.",
                },
                "text": {"type": "string", "description": "Text to type (for action='type')."},
                "key": {"type": "string", "description": "Single key name (for 'press', 'key_down', 'key_up'), e.g. 'enter', 'tab', 'esc', 'f5'."},
                "keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Ordered key combination list (for 'hotkey'), e.g. ['ctrl', 's'] or ['ctrl', 'shift', 'esc'].",
                },
                "capture_after": {"type": "boolean", "description": "Whether to capture a verification screenshot afterward."},
            },
            required=["action"],
            mutating_mode="mutating",
            fn=self._keyboard_action,
        )

        # 4. window_manage
        self._register(
            name="window_manage",
            description="List open desktop windows, inspect active window, or focus/minimize/maximize/restore/move_resize/close a window by title, process name, or window ID.",
            parameters={
                "action": {
                    "type": "string",
                    "enum": ["list", "active", "focus", "minimize", "maximize", "restore", "move_resize", "close"],
                    "description": "Window operation.",
                },
                "target": {"type": "string", "description": "Window title substring, process name, or numeric window ID (for focus/minimize/maximize/restore/move_resize/close)."},
                "x": {"type": "integer", "description": "Window X position (for move_resize)."},
                "y": {"type": "integer", "description": "Window Y position (for move_resize)."},
                "width": {"type": "integer", "description": "Window width (for move_resize)."},
                "height": {"type": "integer", "description": "Window height (for move_resize)."},
            },
            required=["action"],
            mutating_mode="mixed",
            mutating_fn=lambda a: str(a.get("action") or "").lower() not in ("list", "active"),
            high_risk_fn=lambda a: str(a.get("action") or "").lower() == "close",
            fn=self._window_manage,
        )

        # 5. ui_inspect
        self._register(
            name="ui_inspect",
            description="Inspect interactive UI elements (buttons, inputs, menus, tabs, links) of the foreground or named window, returning labels and exact screenshot (image_x, image_y) coordinates.",
            parameters={
                "window_title": {"type": "string", "description": "Optional window title substring (defaults to active foreground window)."},
                "max_elements": {"type": "integer", "description": "Max UI elements to return (default: 60)."},
            },
            required=[],
            mutating_mode="read_only",
            fn=self._ui_inspect,
        )

        # 6. app_launch
        self._register(
            name="app_launch",
            description="Launch a desktop application (e.g. notepad, calc, chrome, code, explorer, settings), open a URL in the default browser, or open a local file with its default app.",
            parameters={
                "action": {
                    "type": "string",
                    "enum": ["open_app", "open_url", "open_file"],
                    "description": "Launch operation.",
                },
                "target": {"type": "string", "description": "App name/path, http(s) URL, or local file path."},
                "args": {"type": "array", "items": {"type": "string"}, "description": "Optional command-line arguments (for open_app)."},
                "capture_after": {"type": "boolean", "description": "Capture desktop screenshot after launching."},
            },
            required=["action", "target"],
            mutating_mode="mutating",
            fn=self._app_launch,
        )

        # 7. clipboard
        self._register(
            name="clipboard",
            description="Read or write the host computer system clipboard text (UTF-8 / CJK supported).",
            parameters={
                "action": {"type": "string", "enum": ["read", "write"], "description": "Clipboard operation."},
                "text": {"type": "string", "description": "Text to copy to clipboard (required for 'write')."},
            },
            required=["action"],
            mutating_mode="mixed",
            mutating_fn=lambda a: str(a.get("action") or "").lower() == "write",
            fn=self._clipboard,
        )

        # 8. host_shell
        self._register(
            name="host_shell",
            description="Execute a PowerShell (Windows) or bash (macOS/Linux) command anywhere on the host computer with timeout and cancellation support.",
            parameters={
                "command": {"type": "string", "description": "Command string to execute."},
                "cwd": {"type": "string", "description": "Working directory (e.g. '~', 'Desktop', 'Downloads', or full path). Default: user home."},
                "timeout": {"type": "integer", "description": "Timeout in seconds (default: 60, max: 180)."},
                "background": {"type": "boolean", "description": "If true, start command detached in background without waiting for exit."},
            },
            required=["command"],
            mutating_mode="mutating",
            high_risk_fn=lambda a: bool(_HIGH_RISK_SHELL_RE.search(str(a.get("command") or ""))),
            fn=self._host_shell,
        )

        # 9. host_file
        self._register(
            name="host_file",
            description="Manage files anywhere on the host computer (Desktop, Downloads, Documents, home, or absolute paths). Supports list, read, search, info, write, mkdir, copy, move, delete.",
            parameters={
                "action": {
                    "type": "string",
                    "enum": ["list", "read", "search", "info", "write", "mkdir", "copy", "move", "delete"],
                    "description": "File operation.",
                },
                "path": {"type": "string", "description": "Target file or directory path (supports ~, Desktop, Downloads, Documents, or absolute paths)."},
                "content": {"type": "string", "description": "File content (for action='write')."},
                "destination": {"type": "string", "description": "Destination path (for 'copy' or 'move')."},
                "pattern": {"type": "string", "description": "Glob filename pattern (for 'search', e.g. '*.pdf')."},
                "offset": {"type": "integer", "description": "1-based start line for 'read' (default: 1)."},
                "limit": {"type": "integer", "description": "Max lines for 'read' (default: 300)."},
            },
            required=["action"],
            mutating_mode="mixed",
            mutating_fn=lambda a: str(a.get("action") or "").lower() not in ("list", "read", "search", "info"),
            high_risk_fn=lambda a: str(a.get("action") or "").lower() == "delete",
            fn=self._host_file,
        )

        # 10. process_manage
        self._register(
            name="process_manage",
            description="Inspect running system processes (CPU/memory/PID) or terminate a process by PID.",
            parameters={
                "action": {"type": "string", "enum": ["list", "info", "kill"], "description": "Process operation."},
                "filter": {"type": "string", "description": "Optional process name substring filter (for 'list')."},
                "pid": {"type": "integer", "description": "Process ID (required for 'info' and 'kill')."},
                "sort_by": {"type": "string", "enum": ["memory", "cpu", "name"], "description": "Sort key for 'list' (default: memory)."},
                "limit": {"type": "integer", "description": "Max processes to return (default: 25)."},
            },
            required=["action"],
            mutating_mode="mixed",
            mutating_fn=lambda a: str(a.get("action") or "").lower() == "kill",
            high_risk_fn=lambda a: str(a.get("action") or "").lower() == "kill",
            fn=self._process_manage,
        )

        # 11. system_control
        self._register(
            name="system_control",
            description="Inspect host status/monitors or control system volume, media playback, desktop notifications, or lock screen.",
            parameters={
                "action": {
                    "type": "string",
                    "enum": [
                        "status", "monitors", "volume_get", "volume_set", "volume_up",
                        "volume_down", "volume_mute", "media_play_pause", "media_next",
                        "media_prev", "notify", "lock_screen",
                    ],
                    "description": "System control action.",
                },
                "value": {"type": "integer", "description": "Volume percentage 0-100 (for volume_set)."},
                "title": {"type": "string", "description": "Notification title (for notify)."},
                "message": {"type": "string", "description": "Notification body message (for notify)."},
            },
            required=["action"],
            mutating_mode="mixed",
            mutating_fn=lambda a: str(a.get("action") or "").lower() not in ("status", "monitors", "volume_get"),
            high_risk_fn=lambda a: str(a.get("action") or "").lower() == "lock_screen",
            fn=self._system_control,
        )

        # 12. wait
        self._register(
            name="wait",
            description="Pause for a short duration (0.2 to 30 seconds) while an application loads or an operation finishes, optionally taking a screenshot afterward.",
            parameters={
                "seconds": {"type": "number", "description": "Duration in seconds (default: 1.5, max: 30)."},
                "capture_after": {"type": "boolean", "description": "Capture desktop screenshot after waiting (default: true)."},
            },
            required=[],
            mutating_mode="read_only",
            fn=self._wait,
        )

        # 13. todo_write
        self._register(
            name="todo_write",
            description="Create or update the step-by-step execution plan shown in the UI. Always mark completed steps promptly.",
            parameters={
                "todos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string"},
                            "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
                        },
                        "required": ["content", "status"],
                    },
                    "description": "Ordered list of plan steps.",
                }
            },
            required=["todos"],
            mutating_mode="read_only",
            fn=self._todo_write,
        )

    # ------------------------------------------------------------------
    # Tool implementations
    # ------------------------------------------------------------------

    def _screen_capture(
        self,
        monitor: int = 0,
        region: Optional[List[int]] = None,
        grid: Optional[bool] = None,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        cfg = self._cfg()
        if bool(cfg.get("screen_overlay_animation", True)):
            overlay_manager.set_status("正在擷取桌面畫面...", flash="scan")
        use_grid = bool(cfg.get("show_coordinate_grid", True)) if grid is None else bool(grid)
        reg_tuple: Optional[Tuple[int, int, int, int]] = None
        if isinstance(region, (list, tuple)) and len(region) == 4:
            reg_tuple = (int(region[0]), int(region[1]), int(region[2]), int(region[3]))

        shot = controller.capture_screen(
            session_id=self.session_id,
            monitor=int(monitor or 0),
            region=reg_tuple,
            max_width=int(cfg.get("screenshot_max_width", 1280)),
            grid=use_grid,
        )
        self._save_mapping(shot)
        active_win = controller.get_active_window()
        win_label = f"{active_win.get('title', '')} ({active_win.get('process', '')})" if active_win else "unknown"
        cursor_str = (
            f"({shot['cursor_x']}, {shot['cursor_y']})"
            if shot.get("cursor_x") is not None and shot.get("cursor_y") is not None
            else "unknown"
        )
        out = (
            f"已擷取螢幕畫面 (capture_id={shot['capture_id']})\n"
            f"- 圖片座標尺寸 (Image Coords): {shot['image_width']} x {shot['image_height']} (請使用此範圍內的 x, y 座標)\n"
            f"- 實體螢幕區域 (Physical): left={shot['screen_left']}, top={shot['screen_top']}, {shot['screen_width']} x {shot['screen_height']}\n"
            f"- 游標位置: {cursor_str} | 作用中視窗: {win_label}"
        )
        display: Dict[str, Any] = {
            "kind": "computer",
            "action": "screen_capture",
            "screenshot_url": shot["url"],
            "image_width": shot["image_width"],
            "image_height": shot["image_height"],
            "screen_width": shot["screen_width"],
            "screen_height": shot["screen_height"],
        }
        if self.state.get("agent_cursor_img"):
            ax, ay = self.state["agent_cursor_img"]
            display["agent_cursor_x"] = ax
            display["agent_cursor_y"] = ay
            shot["agent_cursor_x"] = ax
            shot["agent_cursor_y"] = ay
        return ComputerToolResult(True, out, display=display, screenshot={**shot, "active_window": active_win})

    def _mouse_action(
        self,
        action: str = "click",
        x: Optional[float] = None,
        y: Optional[float] = None,
        to_x: Optional[float] = None,
        to_y: Optional[float] = None,
        button: str = "left",
        delta_y: int = 0,
        delta_x: int = 0,
        capture_after: Optional[bool] = None,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        cfg = self._cfg()
        failsafe = bool(cfg.get("corner_failsafe", True))
        coop = bool(cfg.get("virtual_cursor_coop", True))
        anim = bool(cfg.get("screen_overlay_animation", True))
        act = str(action or "click").strip().lower()
        mapping = self._current_mapping()

        if x is None or y is None:
            cur = controller.get_cursor_pos()
            if cur is None:
                return ComputerToolResult(False, "請提供 x 與 y 座標。")
            px, py = cur
            img_x, img_y = controller.map_from_physical(px, py, mapping)
        else:
            img_x, img_y = float(x), float(y)
            px, py = controller.map_to_physical(img_x, img_y, mapping)

        marker: Dict[str, Any] = {"x": img_x, "y": img_y}
        self.state["agent_cursor_img"] = (img_x, img_y)
        agent_cursor_out: Tuple[float, float] = (img_x, img_y)

        if anim or coop:
            if act == "drag" and to_x is not None and to_y is not None:
                px2_anim, py2_anim = controller.map_to_physical(float(to_x), float(to_y), mapping)
                overlay_manager.set_status("Aether 虛擬滑鼠正在拖曳...")
                overlay_manager.cursor_drag(px, py, px2_anim, py2_anim)
                agent_cursor_out = (float(to_x), float(to_y))
                self.state["agent_cursor_img"] = agent_cursor_out
            elif act == "move":
                overlay_manager.set_status(f"移動至 ({int(round(img_x))}, {int(round(img_y))})")
                overlay_manager.cursor_move(px, py, label="移動")
            elif act == "scroll":
                overlay_manager.set_status("正在捲動畫面...")
                overlay_manager.cursor_move(px, py, label="捲動")
            elif act in ("click", "double_click", "triple_click", "right_click", "middle_click"):
                btn_lbl = "right" if act == "right_click" else ("middle" if act == "middle_click" else button)
                cnt_lbl = 3 if act == "triple_click" else (2 if act == "double_click" else 1)
                overlay_manager.set_status(f"虛擬滑鼠操作 ({int(round(img_x))}, {int(round(img_y))})")
                overlay_manager.cursor_click(px, py, button=btn_lbl, clicks=cnt_lbl)
            time.sleep(0.22)

        if act == "move":
            if coop:
                # Collaborative mode keeps Agent's virtual cursor separate without hijacking human's physical mouse
                desc = f"Aether 虛擬滑鼠已移至 ({int(round(img_x))}, {int(round(img_y))}) [physical ({px}, {py})]"
            else:
                controller.mouse_move(px, py, failsafe=failsafe)
                desc = f"移動滑鼠至 ({int(round(img_x))}, {int(round(img_y))}) [physical ({px}, {py})]"
        elif act == "click":
            controller.mouse_click(px, py, button=button, clicks=1, failsafe=failsafe, restore_cursor=coop)
            desc = f"滑鼠 {button} 單擊 ({int(round(img_x))}, {int(round(img_y))}) [physical ({px}, {py})]"
        elif act == "double_click":
            controller.mouse_click(px, py, button=button, clicks=2, failsafe=failsafe, restore_cursor=coop)
            desc = f"滑鼠 {button} 雙擊 ({int(round(img_x))}, {int(round(img_y))})"
        elif act == "triple_click":
            controller.mouse_click(px, py, button=button, clicks=3, failsafe=failsafe, restore_cursor=coop)
            desc = f"滑鼠 {button} 三連擊 ({int(round(img_x))}, {int(round(img_y))})"
        elif act == "right_click":
            controller.mouse_click(px, py, button="right", clicks=1, failsafe=failsafe, restore_cursor=coop)
            desc = f"滑鼠右鍵點擊 ({int(round(img_x))}, {int(round(img_y))})"
        elif act == "middle_click":
            controller.mouse_click(px, py, button="middle", clicks=1, failsafe=failsafe, restore_cursor=coop)
            desc = f"滑鼠中鍵點擊 ({int(round(img_x))}, {int(round(img_y))})"
        elif act == "down":
            controller.mouse_down(px, py, button=button, failsafe=failsafe)
            desc = f"按下滑鼠 {button} 鍵於 ({int(round(img_x))}, {int(round(img_y))})"
        elif act == "up":
            controller.mouse_up(px, py, button=button, failsafe=failsafe)
            desc = f"放開滑鼠 {button} 鍵於 ({int(round(img_x))}, {int(round(img_y))})"
        elif act == "drag":
            if to_x is None or to_y is None:
                return ComputerToolResult(False, "drag 操作必須提供 to_x 與 to_y。")
            px2, py2 = controller.map_to_physical(float(to_x), float(to_y), mapping)
            marker["to_x"] = float(to_x)
            marker["to_y"] = float(to_y)
            controller.mouse_drag(px, py, px2, py2, button=button, failsafe=failsafe, restore_cursor=coop)
            desc = f"滑鼠拖曳 ({int(round(img_x))}, {int(round(img_y))}) → ({int(round(float(to_x)))}, {int(round(float(to_y)))})"
        elif act == "scroll":
            controller.mouse_scroll(
                px, py, delta_y=int(delta_y or 0), delta_x=int(delta_x or 0), failsafe=failsafe, restore_cursor=coop
            )
            desc = f"滑鼠滾動於 ({int(round(img_x))}, {int(round(img_y))}) delta_y={delta_y}, delta_x={delta_x}"
        else:
            return ComputerToolResult(False, f"不支援的 mouse_action: '{action}'")

        shot = self._maybe_post_screenshot(capture_after, delay=0.35)
        display: Dict[str, Any] = {
            "kind": "computer",
            "action": act,
            "marker": marker,
            "agent_cursor_x": agent_cursor_out[0],
            "agent_cursor_y": agent_cursor_out[1],
        }
        if shot:
            display.update({
                "screenshot_url": shot["url"],
                "image_width": shot["image_width"],
                "image_height": shot["image_height"],
                "screen_width": shot["screen_width"],
                "screen_height": shot["screen_height"],
            })
            shot["marker"] = marker
            shot["agent_cursor_x"] = agent_cursor_out[0]
            shot["agent_cursor_y"] = agent_cursor_out[1]
            shot["active_window"] = controller.get_active_window()
        return ComputerToolResult(True, desc, display=display, screenshot=shot)

    def _keyboard_action(
        self,
        action: str = "type",
        text: Optional[str] = None,
        key: Optional[str] = None,
        keys: Optional[List[str]] = None,
        capture_after: Optional[bool] = None,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        cfg = self._cfg()
        failsafe = bool(cfg.get("corner_failsafe", True))
        anim = bool(cfg.get("screen_overlay_animation", True))
        act = str(action or "type").strip().lower()

        # If Aether control window currently has focus, restore focus to the last non-Aether target window
        target_hwnd = self.state.get("last_target_hwnd")
        if target_hwnd and controller.has_display():
            try:
                cur_win = controller.get_active_window()
                if controller.is_aether_window(cur_win):
                    controller.focus_window(str(target_hwnd))
                    time.sleep(0.12)
            except Exception:
                pass

        if act == "type":
            if text is None:
                return ComputerToolResult(False, "type 操作需要 text 參數。")
            shown = str(text) if len(str(text)) <= 24 else str(text)[:24] + "…"
            if anim:
                overlay_manager.set_status("正在輸入文字...")
                overlay_manager.key_badge(f"輸入：{shown}")
            controller.keyboard_type(str(text), failsafe=failsafe)
            desc = f"已輸入 {len(str(text))} 個字元。"
        elif act == "press":
            target_key = key or (keys[0] if isinstance(keys, list) and keys else "")
            if not target_key:
                return ComputerToolResult(False, "press 操作需要 key 參數。")
            if anim:
                overlay_manager.key_badge(str(target_key).upper())
            controller.keyboard_press(str(target_key), failsafe=failsafe)
            desc = f"已按下按鍵: {target_key}"
        elif act == "hotkey":
            combo = keys if isinstance(keys, list) and keys else ([k.strip() for k in str(key or "").split("+") if k.strip()])
            if not combo:
                return ComputerToolResult(False, "hotkey 操作需要 keys 參數，例如 ['ctrl', 'c']。")
            if anim:
                overlay_manager.key_badge(" + ".join(str(k).upper() for k in combo))
            controller.keyboard_hotkey(combo, failsafe=failsafe)
            desc = f"已執行快捷鍵: {' + '.join(combo)}"
        elif act == "key_down":
            if not key:
                return ComputerToolResult(False, "key_down 需要 key 參數。")
            if anim:
                overlay_manager.key_badge(f"按住 {str(key).upper()}")
            controller.keyboard_key_down(str(key), failsafe=failsafe)
            desc = f"按住按鍵: {key}"
        elif act == "key_up":
            if not key:
                return ComputerToolResult(False, "key_up 需要 key 參數。")
            controller.keyboard_key_up(str(key), failsafe=failsafe)
            desc = f"放開按鍵: {key}"
        else:
            return ComputerToolResult(False, f"不支援的 keyboard_action: '{action}'")

        shot = self._maybe_post_screenshot(capture_after, delay=0.35)
        display: Dict[str, Any] = {"kind": "computer", "action": act}
        if shot:
            display.update({
                "screenshot_url": shot["url"],
                "image_width": shot["image_width"],
                "image_height": shot["image_height"],
            })
            shot["active_window"] = controller.get_active_window()
        return ComputerToolResult(True, desc, display=display, screenshot=shot)

    def _window_manage(
        self,
        action: str = "list",
        target: Optional[str] = None,
        x: Optional[int] = None,
        y: Optional[int] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        act = str(action or "list").strip().lower()
        mapping = self._current_mapping()
        if bool(self._cfg().get("screen_overlay_animation", True)):
            overlay_manager.set_status(f"視窗管理：{act}")

        if act == "list":
            wins = controller.list_windows(mapping=mapping)
            if not wins:
                return ComputerToolResult(True, "目前未偵測到可見視窗。")
            lines = [f"共 {len(wins)} 個可見視窗："]
            for w in wins[:40]:
                flags = []
                if w.get("active"):
                    flags.append("ACTIVE")
                if w.get("maximized"):
                    flags.append("MAX")
                if w.get("minimized"):
                    flags.append("MIN")
                if controller.is_aether_window(w):
                    flags.append("AETHER-PROTECTED")
                flag_s = f" [{','.join(flags)}]" if flags else ""
                lines.append(
                    f"- id={w.get('id')} | {w.get('process', '')} | \"{w.get('title', '')}\"{flag_s} "
                    f"({w.get('left', 0)},{w.get('top', 0)} {w.get('width', 0)}x{w.get('height', 0)})"
                )
            return ComputerToolResult(True, "\n".join(lines))

        if act == "active":
            w = controller.get_active_window()
            if not w:
                return ComputerToolResult(True, "目前無作用中視窗。")
            return ComputerToolResult(True, json.dumps(w, ensure_ascii=False, indent=2))

        if not target:
            return ComputerToolResult(False, f"window_manage '{act}' 需要 target 參數（視窗標題、程式名稱或 ID）。")

        if act == "focus":
            w = controller.focus_window(target)
            if not controller.is_aether_window(w) and w.get("id"):
                self.state["last_target_hwnd"] = w["id"]
            shot = self._maybe_post_screenshot(None, delay=0.4)
            display = {"kind": "computer", "action": "window_focus"}
            if shot:
                display["screenshot_url"] = shot["url"]
                shot["active_window"] = w
            return ComputerToolResult(True, f"已切換焦點至視窗：{w.get('title')} ({w.get('process')})", display=display, screenshot=shot)

        if act in ("minimize", "maximize", "restore", "close"):
            w = controller.set_window_state(target, act)
            shot = self._maybe_post_screenshot(None, delay=0.4)
            display = {"kind": "computer", "action": f"window_{act}"}
            if shot:
                display["screenshot_url"] = shot["url"]
                shot["active_window"] = controller.get_active_window()
            return ComputerToolResult(True, f"已對視窗「{w.get('title')}」執行 {act}。", display=display, screenshot=shot)

        if act == "move_resize":
            if None in (x, y, width, height):
                return ComputerToolResult(False, "move_resize 需要 x, y, width, height 四個參數。")
            w = controller.move_resize_window(target, int(x), int(y), int(width), int(height))  # type: ignore[arg-type]
            shot = self._maybe_post_screenshot(None, delay=0.35)
            display = {"kind": "computer", "action": "window_move_resize"}
            if shot:
                display["screenshot_url"] = shot["url"]
            return ComputerToolResult(True, f"已調整視窗「{w.get('title')}」位置與大小為 ({x},{y}) {width}x{height}。", display=display, screenshot=shot)

        return ComputerToolResult(False, f"不支援的 window_manage 操作: '{action}'")

    def _ui_inspect(
        self,
        window_title: Optional[str] = None,
        max_elements: int = 60,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        if bool(self._cfg().get("screen_overlay_animation", True)):
            overlay_manager.set_status("正在探測視窗 UI 元件...")
        mapping = self._current_mapping()
        res = controller.inspect_ui_elements(
            window_title=window_title,
            mapping=mapping,
            max_elements=max(10, min(120, int(max_elements or 60))),
        )
        elements = res.get("elements") or []
        lines = [f"視窗：{res.get('window_title') or '(active)'} — 偵測到 {len(elements)} 個互動元素："]
        for i, el in enumerate(elements, 1):
            coord = (
                f"img=({el['image_x']}, {el['image_y']})"
                if "image_x" in el and "image_y" in el
                else f"phys=({el.get('center_x')}, {el.get('center_y')})"
            )
            lines.append(f"{i}. [{el.get('type')}] \"{el.get('name', '')}\" -> {coord}")
        if res.get("note"):
            lines.append(f"Note: {res['note']}")
        if res.get("raw"):
            lines.append(res["raw"])
        return ComputerToolResult(True, "\n".join(lines))

    def _app_launch(
        self,
        action: str = "open_app",
        target: str = "",
        args: Optional[List[str]] = None,
        capture_after: Optional[bool] = None,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        act = str(action or "open_app").strip().lower()
        if bool(self._cfg().get("screen_overlay_animation", True)):
            overlay_manager.set_status(f"正在開啟：{target}")
        if act == "open_url":
            opened = controller.open_url(target)
            desc = f"已在預設瀏覽器開啟網址：{opened}"
        elif act == "open_file":
            opened = controller.open_file(str(_resolve_host_path(target)))
            desc = f"已以預設程式開啟檔案：{opened}"
        elif act == "open_app":
            opened = controller.launch_app(target, args=args)
            desc = f"已啟動應用程式：{opened}"
        else:
            return ComputerToolResult(False, f"不支援的 app_launch 操作: '{action}'")

        shot = self._maybe_post_screenshot(capture_after, delay=0.8)
        display: Dict[str, Any] = {"kind": "computer", "action": act}
        if shot:
            display["screenshot_url"] = shot["url"]
            shot["active_window"] = controller.get_active_window()
        return ComputerToolResult(True, desc, display=display, screenshot=shot)

    def _clipboard(self, action: str = "read", text: Optional[str] = None, **_kwargs: Any) -> ComputerToolResult:
        act = str(action or "read").strip().lower()
        if act == "read":
            content = controller.clipboard_read()
            if not content:
                return ComputerToolResult(True, "(剪貼簿目前為空)")
            return ComputerToolResult(True, truncate_middle(content, 8000))
        if act == "write":
            if text is None:
                return ComputerToolResult(False, "clipboard write 需要 text 參數。")
            controller.clipboard_write(str(text))
            return ComputerToolResult(True, f"已寫入 {len(str(text))} 字元至系統剪貼簿。")
        return ComputerToolResult(False, f"不支援的 clipboard 操作: '{action}'")

    def _host_shell(
        self,
        command: str = "",
        cwd: Optional[str] = None,
        timeout: int = 60,
        background: bool = False,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        cmd_str = (command or "").strip()
        if not cmd_str:
            return ComputerToolResult(False, "command 不能為空。")
        if bool(self._cfg().get("screen_overlay_animation", True)):
            overlay_manager.set_status(f"執行指令：{cmd_str[:32]}")
        blocked = _is_catastrophic_shell(cmd_str)
        if blocked:
            return ComputerToolResult(False, f"安全攔截：指令包含高破壞性危險模式 '{blocked}'，已拒絕執行。")

        work_dir = _resolve_host_path(cwd or "~")
        if not work_dir.is_dir():
            return ComputerToolResult(False, f"工作目錄不存在：{work_dir}")

        shell_cmd = _shell_command(cmd_str)
        env = child_process_env(work_dir)
        create_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

        if background:
            if IS_WINDOWS:
                create_flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            proc = subprocess.Popen(
                shell_cmd,
                cwd=str(work_dir),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=create_flags,
                start_new_session=(not IS_WINDOWS),
            )
            return ComputerToolResult(
                True,
                f"已於背景啟動指令 (PID={proc.pid}, cwd={work_dir})：{cmd_str}",
                display={"kind": "command", "command": cmd_str, "cwd": str(work_dir), "exit_code": 0},
            )

        timeout_s = max(5, min(180, int(timeout or 60)))
        start_t = time.time()
        proc = subprocess.Popen(
            shell_cmd,
            cwd=str(work_dir),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=create_flags,
            start_new_session=(not IS_WINDOWS),
        )
        timed_out = False
        cancelled = False
        while proc.poll() is None:
            if self.cancel.is_set():
                cancelled = True
                _kill_tree(proc.pid)
                break
            if time.time() - start_t > timeout_s:
                timed_out = True
                _kill_tree(proc.pid)
                break
            time.sleep(0.08)

        try:
            raw_out, raw_err = proc.communicate(timeout=3)
        except Exception:
            raw_out, raw_err = b"", b""

        out_txt = _decode(raw_out).strip()
        err_txt = _decode(raw_err).strip()
        dur = round(time.time() - start_t, 2)
        exit_code = None if (timed_out or cancelled) else proc.returncode

        parts = []
        if out_txt:
            parts.append(out_txt)
        if err_txt:
            parts.append(f"[stderr]\n{err_txt}")
        if cancelled:
            parts.append("[指令已依要求中止]")
        elif timed_out:
            parts.append(f"[指令逾時 ({timeout_s}s) 已中止]")
        if not parts:
            parts.append(f"(完成，exit_code={exit_code})")

        combined = truncate_middle("\n".join(parts), 12000)
        ok = (not timed_out) and (not cancelled) and (exit_code == 0)
        return ComputerToolResult(
            ok,
            combined,
            display={
                "kind": "command",
                "command": cmd_str,
                "cwd": str(work_dir),
                "exit_code": exit_code,
                "timed_out": timed_out,
                "duration": dur,
            },
        )

    def _host_file(
        self,
        action: str = "list",
        path: str = "",
        content: Optional[str] = None,
        destination: Optional[str] = None,
        pattern: Optional[str] = None,
        offset: int = 1,
        limit: int = 300,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        act = str(action or "list").strip().lower()
        target = _resolve_host_path(path)

        if act == "info":
            if not target.exists():
                return ComputerToolResult(False, f"路徑不存在：{target}")
            st = target.stat()
            info = {
                "path": str(target),
                "is_dir": target.is_dir(),
                "is_file": target.is_file(),
                "size_bytes": st.st_size,
                "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
            }
            return ComputerToolResult(True, json.dumps(info, ensure_ascii=False, indent=2))

        if act == "list":
            if not target.exists():
                return ComputerToolResult(False, f"目錄不存在：{target}")
            if not target.is_dir():
                return ComputerToolResult(False, f"'{target}' 不是目錄。")
            entries = []
            try:
                children = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            except PermissionError as e:
                return ComputerToolResult(False, f"無權限存取目錄 '{target}'：{e}")
            for item in children[:200]:
                try:
                    kind = "[DIR] " if item.is_dir() else "[FILE]"
                    sz = f" ({item.stat().st_size} B)" if item.is_file() else ""
                    entries.append(f"{kind} {item.name}{sz}")
                except OSError:
                    continue
            extra = f"\n... (共 {len(children)} 筆，僅顯示前 200 筆)" if len(children) > 200 else ""
            header = f"目錄：{target}\n"
            return ComputerToolResult(True, header + ("\n".join(entries) if entries else "(空目錄)") + extra)

        if act == "read":
            if not target.exists() or not target.is_file():
                return ComputerToolResult(False, f"找不到檔案：{target}")
            if target.stat().st_size > 2 * 1024 * 1024:
                return ComputerToolResult(False, f"檔案過大 ({target.stat().st_size} bytes)，請改用 host_shell 分段檢視。")
            raw = target.read_bytes()
            if b"\x00" in raw[:2048]:
                return ComputerToolResult(False, f"'{target.name}' 為二進位檔案，無法以文字讀取。")
            lines = raw.decode("utf-8", errors="replace").splitlines()
            start_idx = max(0, int(offset or 1) - 1)
            lim = max(1, min(1000, int(limit or 300)))
            selected = lines[start_idx:start_idx + lim]
            numbered = [f"{start_idx + i + 1}: {ln}" for i, ln in enumerate(selected)]
            body = truncate_middle("\n".join(numbered), MAX_HOST_READ_CHARS)
            return ComputerToolResult(True, f"檔案：{target} (行 {start_idx + 1}..{start_idx + len(selected)} / 共 {len(lines)} 行)\n{body}")

        if act == "search":
            if not target.exists() or not target.is_dir():
                return ComputerToolResult(False, f"搜尋起始目錄不存在：{target}")
            pat = (pattern or "*").strip()
            matches: List[str] = []
            scanned = 0
            for root_dir, dirnames, filenames in os.walk(target):
                if self.cancel.is_set():
                    break
                dirnames[:] = [d for d in dirnames if d not in SEARCH_SKIP_DIRS]
                for fn in filenames:
                    scanned += 1
                    if fnmatch.fnmatch(fn.lower(), pat.lower()):
                        matches.append(os.path.join(root_dir, fn))
                        if len(matches) >= MAX_SEARCH_RESULTS:
                            break
                if len(matches) >= MAX_SEARCH_RESULTS or scanned >= 25000:
                    break
            if not matches:
                return ComputerToolResult(True, f"在 {target} 中未找到符合 '{pat}' 的檔案（已掃描 {scanned} 個項目）。")
            return ComputerToolResult(
                True,
                f"在 {target} 找到 {len(matches)} 個符合 '{pat}' 的檔案：\n" + "\n".join(matches),
            )

        if act == "write":
            if content is None:
                return ComputerToolResult(False, "host_file write 需要 content 參數。")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(content), encoding="utf-8")
            return ComputerToolResult(True, f"已成功寫入 {len(str(content))} 字元至 {target}。")

        if act == "mkdir":
            target.mkdir(parents=True, exist_ok=True)
            return ComputerToolResult(True, f"已建立目錄：{target}")

        if act in ("copy", "move"):
            if not destination:
                return ComputerToolResult(False, f"host_file {act} 需要 destination 參數。")
            if not target.exists():
                return ComputerToolResult(False, f"來源不存在：{target}")
            dest_path = _resolve_host_path(destination)
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            if act == "copy":
                if target.is_dir():
                    shutil.copytree(target, dest_path, dirs_exist_ok=True)
                else:
                    shutil.copy2(target, dest_path)
                return ComputerToolResult(True, f"已複製 {target} → {dest_path}")
            else:
                shutil.move(str(target), str(dest_path))
                return ComputerToolResult(True, f"已移動 {target} → {dest_path}")

        if act == "delete":
            if _is_protected_delete_path(target):
                return ComputerToolResult(False, f"安全攔截：禁止刪除受保護的根目錄、家目錄或系統目錄 '{target}'。")
            if not target.exists():
                return ComputerToolResult(False, f"找不到目標：{target}")
            if target.is_file() or target.is_symlink():
                target.unlink()
                return ComputerToolResult(True, f"已刪除檔案：{target}")
            shutil.rmtree(target)
            return ComputerToolResult(True, f"已刪除目錄：{target}")

        return ComputerToolResult(False, f"不支援的 host_file 操作: '{action}'")

    def _process_manage(
        self,
        action: str = "list",
        filter: Optional[str] = None,
        pid: Optional[int] = None,
        sort_by: str = "memory",
        limit: int = 25,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        act = str(action or "list").strip().lower()
        if act == "list":
            rows = []
            flt = (filter or "").strip().lower()
            for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "status"]):
                try:
                    info = p.info
                    pname = info.get("name") or ""
                    if flt and flt not in pname.lower():
                        continue
                    mem_mb = round((info["memory_info"].rss if info.get("memory_info") else 0) / (1024 * 1024), 1)
                    rows.append({
                        "pid": info["pid"],
                        "name": pname,
                        "cpu": float(info.get("cpu_percent") or 0.0),
                        "mem_mb": mem_mb,
                        "status": info.get("status") or "",
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            key_fn = (
                (lambda r: r["cpu"]) if sort_by == "cpu"
                else (lambda r: r["name"].lower()) if sort_by == "name"
                else (lambda r: r["mem_mb"])
            )
            rows.sort(key=key_fn, reverse=(sort_by != "name"))
            cap = max(1, min(80, int(limit or 25)))
            lines = [f"系統處理程序清單 (顯示前 {min(len(rows), cap)} / 共 {len(rows)} 筆，依 {sort_by} 排序)："]
            for r in rows[:cap]:
                lines.append(f"- PID {r['pid']:>6} | {r['name']:<28} | RAM {r['mem_mb']:>7.1f} MB | CPU {r['cpu']:>5.1f}% | {r['status']}")
            return ComputerToolResult(True, "\n".join(lines))

        if act == "info":
            if pid is None:
                return ComputerToolResult(False, "process_manage info 需要 pid 參數。")
            p = psutil.Process(int(pid))
            detail = {
                "pid": p.pid,
                "name": p.name(),
                "status": p.status(),
                "cmdline": p.cmdline()[:10],
                "memory_mb": round(p.memory_info().rss / (1024 * 1024), 2),
                "cpu_percent": p.cpu_percent(interval=0.1),
            }
            return ComputerToolResult(True, json.dumps(detail, ensure_ascii=False, indent=2))

        if act == "kill":
            if pid is None:
                return ComputerToolResult(False, "process_manage kill 需要 pid 參數。")
            target_pid = int(pid)
            protected_pids = {0, 1, 4, os.getpid(), os.getppid()}
            if target_pid in protected_pids:
                return ComputerToolResult(False, f"安全攔截：禁止結束系統核心或 Aether 自身程序 (PID={target_pid})。")
            p = psutil.Process(target_pid)
            pname = (p.name() or "").lower()
            if pname in _PROTECTED_PROCESS_NAMES:
                return ComputerToolResult(False, f"安全攔截：禁止結束關鍵系統程序 '{p.name()}' (PID={target_pid})。")
            p.terminate()
            try:
                p.wait(timeout=3)
            except psutil.TimeoutExpired:
                p.kill()
            return ComputerToolResult(True, f"已結束處理程序 '{p.name()}' (PID={target_pid})。")

        return ComputerToolResult(False, f"不支援的 process_manage 操作: '{action}'")

    def _system_control(
        self,
        action: str = "status",
        value: Optional[int] = None,
        title: Optional[str] = None,
        message: Optional[str] = None,
        **_kwargs: Any,
    ) -> ComputerToolResult:
        act = str(action or "status").strip().lower()
        if act == "status":
            st = controller.get_system_status()
            return ComputerToolResult(True, json.dumps(st, ensure_ascii=False, indent=2))
        if act == "monitors":
            mons = controller.get_monitors()
            return ComputerToolResult(True, json.dumps({"display_available": controller.has_display(), "monitors": mons}, ensure_ascii=False, indent=2))
        if act in ("volume_get", "volume_set", "volume_up", "volume_down", "volume_mute"):
            sub = act.replace("volume_", "")
            res = controller.control_volume(sub, level=value)
            return ComputerToolResult(True, json.dumps(res, ensure_ascii=False))
        if act in ("media_play_pause", "media_next", "media_prev"):
            sub = act.replace("media_", "")
            res = controller.control_media(sub)
            return ComputerToolResult(True, json.dumps(res, ensure_ascii=False))
        if act == "notify":
            res = controller.send_notification(title or "Aether AI Studio", message or "")
            return ComputerToolResult(True, f"已發送桌面通知：{title or 'Aether AI Studio'} - {message or ''}")
        if act == "lock_screen":
            controller.lock_screen()
            return ComputerToolResult(True, "已鎖定電腦螢幕。")
        return ComputerToolResult(False, f"不支援的 system_control 操作: '{action}'")

    def _wait(self, seconds: float = 1.5, capture_after: bool = True, **_kwargs: Any) -> ComputerToolResult:
        dur = max(0.1, min(30.0, float(seconds or 1.5)))
        end = time.time() + dur
        while time.time() < end:
            if self.cancel.is_set():
                return ComputerToolResult(False, "等待已中止。")
            time.sleep(min(0.1, max(0.0, end - time.time())))
        shot = self._maybe_post_screenshot(bool(capture_after), delay=0.0)
        display: Dict[str, Any] = {"kind": "computer", "action": "wait"}
        if shot:
            display["screenshot_url"] = shot["url"]
            shot["active_window"] = controller.get_active_window()
        return ComputerToolResult(True, f"已等待 {dur:.1f} 秒。", display=display, screenshot=shot)

    def _todo_write(self, todos: Optional[List[Dict[str, Any]]] = None, **_kwargs: Any) -> ComputerToolResult:
        items = []
        for item in (todos or []):
            if not isinstance(item, dict):
                continue
            c = str(item.get("content") or "").strip()
            st = str(item.get("status") or "pending").strip().lower()
            if st not in ("pending", "in_progress", "completed"):
                st = "pending"
            if c:
                items.append({"content": c, "status": st})
        self.state["todos"] = items
        done_cnt = sum(1 for x in items if x["status"] == "completed")
        return ComputerToolResult(
            True,
            f"已更新執行計畫：{done_cnt}/{len(items)} 已完成。",
            display={"kind": "todos", "todos": items},
        )
