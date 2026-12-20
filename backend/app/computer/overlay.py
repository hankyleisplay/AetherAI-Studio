"""Thread-safe lifecycle manager for Aether's native desktop collaboration overlay."""
import json
import platform
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

IS_WINDOWS = platform.system() == "Windows"
_HOST_SCRIPT = Path(__file__).resolve().with_name("overlay_host.py")


class OverlayManager:
    """Manages the standalone overlay_host.py Tkinter subprocess with graceful headless fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._reader: Optional[threading.Thread] = None
        self._on_approve: Optional[Callable[[str, bool, str], Any]] = None
        self._on_emergency_stop: Optional[Callable[[], Any]] = None
        self._virtual_cursor: Optional[Tuple[int, int]] = None
        self._disabled_for_env = False

    def set_callbacks(
        self,
        on_approve: Optional[Callable[[str, bool, str], Any]] = None,
        on_emergency_stop: Optional[Callable[[], Any]] = None,
    ) -> None:
        with self._lock:
            self._on_approve = on_approve
            self._on_emergency_stop = on_emergency_stop

    def _can_launch(self) -> bool:
        if self._disabled_for_env or not _HOST_SCRIPT.is_file():
            return False
        try:
            from backend.app.computer.controller import has_display
            if not has_display():
                return False
        except Exception:
            return False
        try:
            __import__("tkinter")
        except ImportError:
            self._disabled_for_env = True
            return False
        return True

    def _python_executable(self) -> str:
        exe = Path(sys.executable)
        if IS_WINDOWS:
            pw = exe.with_name("pythonw.exe")
            if pw.is_file():
                return str(pw)
        return str(exe)

    def _ensure_started_locked(self) -> bool:
        if self._proc is not None and self._proc.poll() is None:
            return True
        if not self._can_launch():
            return False
        try:
            creation = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
            self._proc = subprocess.Popen(
                [self._python_executable(), str(_HOST_SCRIPT)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creation,
            )
            self._reader = threading.Thread(target=self._read_events, args=(self._proc,), daemon=True)
            self._reader.start()
            return True
        except Exception:
            self._proc = None
            return False

    def _read_events(self, proc: subprocess.Popen) -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                raw = line.strip()
                if not raw:
                    continue
                try:
                    ev = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                self.dispatch_event(ev)
        except Exception:
            pass

    def dispatch_event(self, ev: Dict[str, Any]) -> None:
        """Handle an event dict emitted by overlay_host.py (public for unit tests)."""
        if not isinstance(ev, dict):
            return
        etype = ev.get("event")
        with self._lock:
            on_approve = self._on_approve
            on_stop = self._on_emergency_stop
        if etype == "approve" and on_approve:
            rid = str(ev.get("request_id") or "")
            approved = bool(ev.get("approved"))
            feedback = str(ev.get("feedback") or "")
            if rid:
                on_approve(rid, approved, feedback)
        elif etype == "emergency_stop" and on_stop:
            on_stop()

    @staticmethod
    def serialize_command(payload: Dict[str, Any]) -> str:
        return json.dumps(payload, ensure_ascii=False) + "\n"

    def _send(self, payload: Dict[str, Any], spawn: bool = True) -> bool:
        with self._lock:
            if not spawn and (self._proc is None or self._proc.poll() is not None):
                return False
            if not self._ensure_started_locked():
                return False
            assert self._proc is not None and self._proc.stdin is not None
            try:
                self._proc.stdin.write(self.serialize_command(payload))
                self._proc.stdin.flush()
                return True
            except Exception:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
                self._proc = None
                return False

    def set_active(self, active: bool, status: str = "", mode: str = "confirm") -> bool:
        if not active:
            self._virtual_cursor = None
        return self._send({"cmd": "set_active", "active": bool(active), "status": status, "mode": mode}, spawn=bool(active))

    def set_status(self, status: str, flash: Optional[str] = None) -> bool:
        payload: Dict[str, Any] = {"cmd": "set_status", "status": status}
        if flash:
            payload["flash"] = flash
        return self._send(payload, spawn=False)

    def cursor_move(self, x: int, y: int, label: str = "") -> bool:
        self._virtual_cursor = (int(x), int(y))
        return self._send({"cmd": "cursor_move", "x": int(x), "y": int(y), "label": label})

    def cursor_click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> bool:
        self._virtual_cursor = (int(x), int(y))
        return self._send({
            "cmd": "cursor_click",
            "x": int(x),
            "y": int(y),
            "button": button,
            "clicks": int(clicks),
        })

    def cursor_drag(self, x1: int, y1: int, x2: int, y2: int) -> bool:
        self._virtual_cursor = (int(x2), int(y2))
        return self._send({"cmd": "cursor_drag", "x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2)})

    def key_badge(self, text: str) -> bool:
        return self._send({"cmd": "key_badge", "text": str(text)[:48]})

    def show_approval(
        self,
        request_id: str,
        title: str,
        summary: str,
        high_risk: bool = False,
        x: Optional[int] = None,
        y: Optional[int] = None,
        to_x: Optional[int] = None,
        to_y: Optional[int] = None,
    ) -> bool:
        payload: Dict[str, Any] = {
            "cmd": "approval_show",
            "request_id": request_id,
            "title": title,
            "summary": summary,
            "high_risk": bool(high_risk),
        }
        if x is not None and y is not None:
            payload["x"] = int(x)
            payload["y"] = int(y)
        if to_x is not None and to_y is not None:
            payload["to_x"] = int(to_x)
            payload["to_y"] = int(to_y)
        return self._send(payload)

    def hide_approval(self, request_id: Optional[str] = None) -> bool:
        return self._send({"cmd": "approval_hide", "request_id": request_id}, spawn=False)

    def show_toast(self, title: str, message: str) -> bool:
        return self._send({"cmd": "toast", "title": title, "message": message})

    def get_virtual_cursor(self) -> Optional[Tuple[int, int]]:
        return self._virtual_cursor

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
            self._virtual_cursor = None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.write(self.serialize_command({"cmd": "quit"}))
                proc.stdin.flush()
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass


overlay_manager = OverlayManager()
