"""Aether Computer Control package."""
from backend.app.computer.agent import (
    ComputerAgent,
    active_session_ids,
    emergency_stop_all,
    request_stop,
    resolve_approval,
)
from backend.app.computer.config import (
    DEFAULT_COMPUTER_CONFIG,
    delete_session_captures,
    get_capture_meta,
    get_capture_path,
    get_computer_config,
    read_capture_base64,
    save_capture,
    save_computer_config,
)
from backend.app.computer.controller import (
    ComputerControlError,
    DisplayUnavailableError,
    FailsafeTriggeredError,
    ScreenMapping,
    capture_screen,
    check_failsafe,
    get_active_window,
    get_capabilities,
    map_from_physical,
    map_to_physical,
)
from backend.app.computer.tools import ComputerToolResult, ComputerToolset

__all__ = [
    "ComputerAgent",
    "ComputerToolset",
    "ComputerToolResult",
    "ComputerControlError",
    "DisplayUnavailableError",
    "FailsafeTriggeredError",
    "ScreenMapping",
    "DEFAULT_COMPUTER_CONFIG",
    "active_session_ids",
    "capture_screen",
    "check_failsafe",
    "delete_session_captures",
    "emergency_stop_all",
    "get_active_window",
    "get_capabilities",
    "get_capture_meta",
    "get_capture_path",
    "get_computer_config",
    "map_from_physical",
    "map_to_physical",
    "read_capture_base64",
    "request_stop",
    "resolve_approval",
    "save_capture",
    "save_computer_config",
]
