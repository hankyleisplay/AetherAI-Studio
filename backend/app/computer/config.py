"""Configuration and screenshot storage for Computer Control mode."""
import base64
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.config import settings
from backend.app.storage.database import db

CAPTURES_DIR = settings.data_dir / "computer_captures"
MAX_STORED_CAPTURES = 120
COMPUTER_CONFIG_KEY = "computer_control_config"
VALID_EXECUTION_MODES = ("confirm", "auto", "observe")
_CAPTURE_ID_RE = re.compile(r"^[a-f0-9]{16,32}$")

DEFAULT_COMPUTER_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "allow_remote": False,
    "default_execution_mode": "confirm",
    "corner_failsafe": True,
    "auto_screenshot_after_action": True,
    "show_coordinate_grid": True,
    "virtual_cursor_coop": True,
    "screen_overlay_animation": True,
    "floating_approval_hud": True,
    "max_steps": 30,
    "screenshot_max_width": 1280,
}

_CAPTURE_LOCK = threading.Lock()
_CAPTURE_INDEX: Dict[str, Dict[str, Any]] = {}


def _sanitize_config(raw: Dict[str, Any]) -> Dict[str, Any]:
    merged = {**DEFAULT_COMPUTER_CONFIG, **(raw or {})}
    mode = str(merged.get("default_execution_mode") or "confirm").strip().lower()
    if mode not in VALID_EXECUTION_MODES:
        mode = "confirm"
    try:
        max_steps = int(merged.get("max_steps", 30))
    except (TypeError, ValueError):
        max_steps = 30
    max_steps = max(5, min(60, max_steps))

    try:
        max_width = int(merged.get("screenshot_max_width", 1280))
    except (TypeError, ValueError):
        max_width = 1280
    max_width = max(800, min(1920, max_width))

    return {
        "enabled": bool(merged.get("enabled", True)),
        "allow_remote": bool(merged.get("allow_remote", False)),
        "default_execution_mode": mode,
        "corner_failsafe": bool(merged.get("corner_failsafe", True)),
        "auto_screenshot_after_action": bool(merged.get("auto_screenshot_after_action", True)),
        "show_coordinate_grid": bool(merged.get("show_coordinate_grid", True)),
        "virtual_cursor_coop": bool(merged.get("virtual_cursor_coop", True)),
        "screen_overlay_animation": bool(merged.get("screen_overlay_animation", True)),
        "floating_approval_hud": bool(merged.get("floating_approval_hud", True)),
        "max_steps": max_steps,
        "screenshot_max_width": max_width,
    }


def get_computer_config() -> Dict[str, Any]:
    saved = db.get_setting(COMPUTER_CONFIG_KEY)
    return _sanitize_config(saved if isinstance(saved, dict) else {})


def save_computer_config(payload: Dict[str, Any], is_local: bool = True) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        payload = {}
    current = get_computer_config()
    if not is_local:
        if "allow_remote" in payload and bool(payload["allow_remote"]) != bool(current["allow_remote"]):
            raise PermissionError("Only localhost can change remote-access or master enable settings.")
        if "enabled" in payload and bool(payload["enabled"]) != bool(current["enabled"]):
            raise PermissionError("Only localhost can change remote-access or master enable settings.")
    updated = _sanitize_config({**current, **payload})
    db.set_setting(COMPUTER_CONFIG_KEY, updated)
    return updated


def _prune_captures_locked() -> None:
    if len(_CAPTURE_INDEX) <= MAX_STORED_CAPTURES:
        return
    ordered = sorted(_CAPTURE_INDEX.items(), key=lambda kv: kv[1].get("created_at", 0.0))
    excess = len(_CAPTURE_INDEX) - MAX_STORED_CAPTURES
    for cid, entry in ordered[:excess]:
        _CAPTURE_INDEX.pop(cid, None)
        try:
            p = Path(entry["path"])
            if p.is_file():
                p.unlink()
        except OSError:
            pass


def save_capture(
    session_id: str,
    image_bytes: bytes,
    meta: Optional[Dict[str, Any]] = None,
    ext: str = "jpg",
) -> Dict[str, Any]:
    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    clean_ext = "png" if str(ext).lower().lstrip(".") == "png" else "jpg"
    capture_id = uuid.uuid4().hex[:24]
    target = (CAPTURES_DIR / f"{capture_id}.{clean_ext}").resolve()
    target.write_bytes(image_bytes)

    clean_meta = dict(meta or {})
    entry = {
        "capture_id": capture_id,
        "session_id": session_id or "default",
        "path": str(target),
        "ext": clean_ext,
        "created_at": time.time(),
        "meta": clean_meta,
    }
    with _CAPTURE_LOCK:
        _CAPTURE_INDEX[capture_id] = entry
        _prune_captures_locked()

    return {
        "capture_id": capture_id,
        "url": f"/api/computer/screenshot/{capture_id}",
        "file_path": str(target),
        **clean_meta,
    }


def get_capture_path(capture_id: str) -> Optional[Path]:
    cid = (capture_id or "").strip().lower()
    if not _CAPTURE_ID_RE.fullmatch(cid):
        return None
    captures_root = CAPTURES_DIR.resolve()
    with _CAPTURE_LOCK:
        entry = _CAPTURE_INDEX.get(cid)
        if entry:
            p = Path(entry["path"]).resolve()
            if captures_root in p.parents and p.is_file():
                return p
    for suffix in (".jpg", ".png"):
        cand = (captures_root / f"{cid}{suffix}").resolve()
        if captures_root in cand.parents and cand.is_file():
            return cand
    return None


def get_capture_meta(capture_id: str) -> Optional[Dict[str, Any]]:
    cid = (capture_id or "").strip().lower()
    if not _CAPTURE_ID_RE.fullmatch(cid):
        return None
    with _CAPTURE_LOCK:
        entry = _CAPTURE_INDEX.get(cid)
        if not entry:
            return None
        return dict(entry.get("meta") or {})


def read_capture_base64(capture_id: str) -> Optional[str]:
    path = get_capture_path(capture_id)
    if not path:
        return None
    try:
        return base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return None


def delete_session_captures(session_id: str) -> int:
    if not session_id:
        return 0
    removed = 0
    with _CAPTURE_LOCK:
        target_ids = [cid for cid, entry in _CAPTURE_INDEX.items() if entry.get("session_id") == session_id]
        for cid in target_ids:
            entry = _CAPTURE_INDEX.pop(cid, None)
            if entry:
                try:
                    p = Path(entry["path"])
                    if p.is_file():
                        p.unlink()
                    removed += 1
                except OSError:
                    pass
    return removed
