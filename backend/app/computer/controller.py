"""Cross-platform native OS automation controller for Aether Computer Control.

Provides screen capture, mouse/keyboard injection, window management, UI inspection,
clipboard access, app launching, and system controls with zero mandatory third-party
GUI dependencies (using native Win32/PowerShell, macOS CoreGraphics/osascript, and
Linux X11/Wayland CLI utilities, while accelerating with mss/Pillow when installed).
"""
import base64
import ctypes
import ctypes.wintypes
import getpass
import importlib
import io
import json
import os
import platform
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import webbrowser
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psutil

from backend.app.coding.tools import _decode
from backend.app.computer.config import save_capture

IS_WINDOWS = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

_WIN_HELPERS_PS1 = Path(__file__).resolve().with_name("win_helpers.ps1")
_DPI_INITIALIZED = False


class ComputerControlError(RuntimeError):
    """Base exception for OS automation failures."""


class FailsafeTriggeredError(ComputerControlError):
    """Raised when the mouse cursor is moved to the top-left corner failsafe zone."""


class DisplayUnavailableError(ComputerControlError):
    """Raised when no graphical display session is available."""


@dataclass
class ScreenMapping:
    capture_id: str
    image_width: int
    image_height: int
    screen_left: int
    screen_top: int
    screen_width: int
    screen_height: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> Optional["ScreenMapping"]:
        if not isinstance(data, dict):
            return None
        try:
            return cls(
                capture_id=str(data.get("capture_id") or ""),
                image_width=int(data["image_width"]),
                image_height=int(data["image_height"]),
                screen_left=int(data.get("screen_left", 0)),
                screen_top=int(data.get("screen_top", 0)),
                screen_width=int(data["screen_width"]),
                screen_height=int(data["screen_height"]),
            )
        except (KeyError, TypeError, ValueError):
            return None


def map_to_physical(x: float, y: float, mapping: Optional[ScreenMapping]) -> Tuple[int, int]:
    """Convert screenshot pixel coordinates into physical OS virtual-desktop coordinates."""
    if mapping is None or mapping.image_width <= 0 or mapping.image_height <= 0:
        return int(round(x)), int(round(y))
    if mapping.screen_width <= 0 or mapping.screen_height <= 0:
        return int(round(x)), int(round(y))

    clamped_x = max(0.0, min(float(x), float(mapping.image_width)))
    clamped_y = max(0.0, min(float(y), float(mapping.image_height)))

    px = mapping.screen_left + (clamped_x / float(mapping.image_width)) * float(mapping.screen_width)
    py = mapping.screen_top + (clamped_y / float(mapping.image_height)) * float(mapping.screen_height)

    max_px = mapping.screen_left + mapping.screen_width - 1
    max_py = mapping.screen_top + mapping.screen_height - 1
    return (
        max(mapping.screen_left, min(max_px, int(round(px)))),
        max(mapping.screen_top, min(max_py, int(round(py)))),
    )


def map_from_physical(px: int, py: int, mapping: Optional[ScreenMapping]) -> Tuple[int, int]:
    """Convert physical OS coordinates into screenshot image coordinates."""
    if mapping is None or mapping.screen_width <= 0 or mapping.screen_height <= 0:
        return int(px), int(py)
    if mapping.image_width <= 0 or mapping.image_height <= 0:
        return int(px), int(py)

    ix = ((float(px) - float(mapping.screen_left)) / float(mapping.screen_width)) * float(mapping.image_width)
    iy = ((float(py) - float(mapping.screen_top)) / float(mapping.screen_height)) * float(mapping.image_height)
    return (
        max(0, min(mapping.image_width, int(round(ix)))),
        max(0, min(mapping.image_height, int(round(iy)))),
    )


# ---------------------------------------------------------------------------
# Environment / Display / DPI helpers
# ---------------------------------------------------------------------------

def _init_win_dpi() -> None:
    global _DPI_INITIALIZED
    if not IS_WINDOWS or _DPI_INITIALIZED:
        return
    _DPI_INITIALIZED = True
    try:
        user32 = ctypes.windll.user32
        try:
            # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
    except Exception:
        pass


def has_display() -> bool:
    if IS_WINDOWS:
        _init_win_dpi()
        try:
            return ctypes.windll.user32.GetSystemMetrics(0) > 0
        except Exception:
            return False
    if IS_MAC:
        # Check if WindowServer is reachable in user GUI session
        return bool(os.environ.get("TERM_PROGRAM") or os.environ.get("HOME")) and _mac_display_bounds() is not None
    # Linux / BSD
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _require_display() -> None:
    if not has_display():
        raise DisplayUnavailableError(
            "目前環境無可用圖形顯示器（headless 模式或未設定 DISPLAY / WAYLAND_DISPLAY），無法執行螢幕或滑鼠鍵盤操作；"
            "仍可使用 host_shell、host_file、process_manage 與 system_control。"
        )


def _mac_display_bounds() -> Optional[Tuple[int, int, int, int]]:
    if not IS_MAC:
        return None
    try:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGMainDisplayID.restype = ctypes.c_uint32
        did = cg.CGMainDisplayID()
        cg.CGDisplayPixelsWide.argtypes = [ctypes.c_uint32]
        cg.CGDisplayPixelsWide.restype = ctypes.c_size_t
        cg.CGDisplayPixelsHigh.argtypes = [ctypes.c_uint32]
        cg.CGDisplayPixelsHigh.restype = ctypes.c_size_t
        w = int(cg.CGDisplayPixelsWide(did))
        h = int(cg.CGDisplayPixelsHigh(did))
        if w > 0 and h > 0:
            return (0, 0, w, h)
    except Exception:
        pass
    return None


def get_monitors() -> List[Dict[str, Any]]:
    """Return list of monitors with {index, left, top, width, height, primary}."""
    try:
        import mss
        with mss.mss() as sct:
            mons = []
            for idx, m in enumerate(sct.monitors[1:]):
                mons.append({
                    "index": idx,
                    "left": int(m["left"]),
                    "top": int(m["top"]),
                    "width": int(m["width"]),
                    "height": int(m["height"]),
                    "primary": idx == 0,
                })
            if mons:
                return mons
    except Exception:
        pass

    if IS_WINDOWS:
        _init_win_dpi()
        monitors: List[Dict[str, Any]] = []
        try:
            user32 = ctypes.windll.user32

            class RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                            ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

            MONITORENUMPROC = ctypes.WINFUNCTYPE(
                ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(RECT), ctypes.c_long
            )

            def _cb(_hmon, _hdc, lprect, _lparam):
                r = lprect.contents
                idx = len(monitors)
                monitors.append({
                    "index": idx,
                    "left": int(r.left),
                    "top": int(r.top),
                    "width": int(r.right - r.left),
                    "height": int(r.bottom - r.top),
                    "primary": (r.left == 0 and r.top == 0),
                })
                return 1

            user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(_cb), 0)
            if monitors:
                return monitors
        except Exception:
            pass
        try:
            w = int(ctypes.windll.user32.GetSystemMetrics(0))
            h = int(ctypes.windll.user32.GetSystemMetrics(1))
            if w > 0 and h > 0:
                return [{"index": 0, "left": 0, "top": 0, "width": w, "height": h, "primary": True}]
        except Exception:
            pass

    if IS_MAC:
        b = _mac_display_bounds()
        if b:
            return [{"index": 0, "left": b[0], "top": b[1], "width": b[2], "height": b[3], "primary": True}]

    if IS_LINUX and has_display():
        if shutil.which("xdotool"):
            try:
                res = subprocess.run(["xdotool", "getdisplaygeometry"], capture_output=True, text=True, timeout=3)
                if res.returncode == 0:
                    parts = res.stdout.strip().split()
                    if len(parts) == 2:
                        return [{"index": 0, "left": 0, "top": 0, "width": int(parts[0]), "height": int(parts[1]), "primary": True}]
            except Exception:
                pass
    return []


def default_screen_mapping() -> Optional[ScreenMapping]:
    mons = get_monitors()
    if not mons:
        return None
    m = next((x for x in mons if x.get("primary")), mons[0])
    return ScreenMapping(
        capture_id="",
        image_width=m["width"],
        image_height=m["height"],
        screen_left=m["left"],
        screen_top=m["top"],
        screen_width=m["width"],
        screen_height=m["height"],
    )


def get_cursor_pos() -> Optional[Tuple[int, int]]:
    if IS_WINDOWS:
        _init_win_dpi()
        try:
            pt = ctypes.wintypes.POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                return (int(pt.x), int(pt.y))
        except Exception:
            return None
    elif IS_MAC:
        try:
            cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")

            class CGPoint(ctypes.Structure):
                _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

            cg.CGEventCreate.argtypes = [ctypes.c_void_p]
            cg.CGEventCreate.restype = ctypes.c_void_p
            cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
            cg.CGEventGetLocation.restype = CGPoint
            cg.CFRelease.argtypes = [ctypes.c_void_p]

            ev = cg.CGEventCreate(None)
            if ev:
                pt = cg.CGEventGetLocation(ev)
                cg.CFRelease(ev)
                return (int(round(pt.x)), int(round(pt.y)))
        except Exception:
            return None
    elif IS_LINUX and os.environ.get("DISPLAY") and shutil.which("xdotool"):
        try:
            res = subprocess.run(["xdotool", "getmouselocation", "--shell"], capture_output=True, text=True, timeout=2)
            if res.returncode == 0:
                vals: Dict[str, int] = {}
                for line in res.stdout.splitlines():
                    if "=" in line:
                        k, v = line.split("=", 1)
                        if k in ("X", "Y"):
                            vals[k] = int(v)
                if "X" in vals and "Y" in vals:
                    return (vals["X"], vals["Y"])
        except Exception:
            pass
    return None


def check_failsafe(enabled: bool = True) -> None:
    if not enabled:
        return
    pos = get_cursor_pos()
    if pos is not None and pos[0] <= 4 and pos[1] <= 4:
        raise FailsafeTriggeredError(
            f"偵測到滑鼠位於螢幕左上角安全保護區 ({pos[0]}, {pos[1]})，已觸發 Failsafe 緊急停止所有自動化操作。"
        )


def _installed_pkg(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def get_capabilities() -> Dict[str, Any]:
    home = Path.home()
    disp = has_display()
    monitors = get_monitors() if disp else []
    primary = next((m for m in monitors if m.get("primary")), monitors[0]) if monitors else None

    optional_libs = {
        "pillow": _installed_pkg("PIL"),
        "mss": _installed_pkg("mss"),
        "pyautogui": _installed_pkg("pyautogui"),
    }

    if IS_WINDOWS:
        native_tools = {
            "win32_ctypes": True,
            "gdi_capture": True,
            "amsi_safe": True,
            "powershell": bool(shutil.which("powershell") or shutil.which("pwsh")),
            "ui_automation": _WIN_HELPERS_PS1.is_file(),
        }
    elif IS_MAC:
        native_tools = {
            "coregraphics": True,
            "osascript": bool(shutil.which("osascript")),
            "screencapture": bool(shutil.which("screencapture")),
            "cliclick": bool(shutil.which("cliclick")),
        }
    else:
        native_tools = {
            "xdotool": bool(shutil.which("xdotool")),
            "ydotool": bool(shutil.which("ydotool")),
            "wmctrl": bool(shutil.which("wmctrl")),
            "scrot": bool(shutil.which("scrot")),
            "grim": bool(shutil.which("grim")),
            "xclip": bool(shutil.which("xclip")),
            "xsel": bool(shutil.which("xsel")),
            "wl-paste": bool(shutil.which("wl-paste")),
        }

    optional_libs["tkinter"] = _installed_pkg("tkinter")

    warnings: List[str] = []
    if not disp:
        warnings.append("No graphical display detected (headless). Screen capture & GUI input are unavailable; shell/files/processes still work.")
    elif IS_LINUX:
        if not (native_tools.get("xdotool") or native_tools.get("ydotool") or optional_libs["pyautogui"]):
            warnings.append("Linux GUI automation requires xdotool (X11) or ydotool (Wayland).")
        if not (optional_libs["mss"] or native_tools.get("scrot") or native_tools.get("grim")):
            warnings.append("Linux screenshot requires mss+Pillow, scrot (X11), or grim (Wayland).")

    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "hostname": socket.gethostname(),
        "username": getpass.getuser(),
        "home_dir": str(home),
        "folders": {
            "home": str(home),
            "desktop": str(home / "Desktop"),
            "downloads": str(home / "Downloads"),
            "documents": str(home / "Documents"),
        },
        "display_available": disp,
        "monitors": monitors,
        "screen_width": primary["width"] if primary else None,
        "screen_height": primary["height"] if primary else None,
        "optional_libs": optional_libs,
        "native_tools": native_tools,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# PowerShell helper runner (Windows)
# ---------------------------------------------------------------------------

def _run_ps_helper(action: str, **params: Any) -> Dict[str, Any]:
    ps_exe = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    if not ps_exe:
        raise ComputerControlError("找不到 PowerShell 執行檔。")
    base_args = [ps_exe, "-NoProfile", "-File", str(_WIN_HELPERS_PS1), "-Action", action]
    for k, v in params.items():
        if v is None:
            continue
        if isinstance(v, bool):
            if v:
                base_args.append(f"-{k}")
        else:
            base_args.extend([f"-{k}", str(v)])

    creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(base_args, capture_output=True, timeout=20, creationflags=creation)
    out = _decode(res.stdout).strip()
    err = _decode(res.stderr).strip()
    if not out and ("execution policy" in err.lower() or "unauthorizedaccess" in err.lower()):
        bypass_args = [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(_WIN_HELPERS_PS1), "-Action", action]
        bypass_args.extend(base_args[5:])
        res = subprocess.run(bypass_args, capture_output=True, timeout=20, creationflags=creation)
        out = _decode(res.stdout).strip()
        err = _decode(res.stderr).strip()

    if not out:
        raise ComputerControlError(err or f"PowerShell helper '{action}' 無輸出。")
    last_line = out.splitlines()[-1].strip()
    try:
        data = json.loads(last_line)
    except json.JSONDecodeError as e:
        raise ComputerControlError(f"PowerShell helper '{action}' JSON 解析失敗: {e} | {out[:300]}")
    if not data.get("success"):
        raise ComputerControlError(data.get("error") or f"PowerShell helper '{action}' 執行失敗。")
    return data


# ---------------------------------------------------------------------------
# Screen Capture + Pure-Python PNG / GDI Engine + Grid Rendering
# ---------------------------------------------------------------------------

def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _encode_bgra_to_png_pure(
    bgra: bytes,
    width: int,
    height: int,
    max_width: int = 1280,
    grid: bool = True,
    cursor_ratio_xy: Optional[Tuple[float, float]] = None,
) -> Tuple[bytes, int, int]:
    """Encode a top-down 32-bit BGRA bitmap into a valid PNG using only Python stdlib."""
    if width <= 0 or height <= 0:
        raise ComputerControlError("無效的截圖尺寸。")
    expected_len = width * height * 4
    if len(bgra) < expected_len:
        raise ComputerControlError("截圖像素緩衝區不完整。")

    if max_width > 0 and width > max_width:
        scale = max_width / float(width)
        out_w = max(1, int(round(width * scale)))
        out_h = max(1, int(round(height * scale)))
    else:
        out_w, out_h = width, height

    x_map = [min(width - 1, int(x * width / out_w)) for x in range(out_w)]
    y_map = [min(height - 1, int(y * height / out_h)) for y in range(out_h)]

    row_stride = out_w * 3
    rgb = bytearray(row_stride * out_h)
    src_stride = width * 4
    mv = memoryview(bgra)
    for dy, sy in enumerate(y_map):
        s_row_off = sy * src_stride
        d_row_off = dy * row_stride
        for dx, sx in enumerate(x_map):
            si = s_row_off + sx * 4
            di = d_row_off + dx * 3
            rgb[di] = mv[si + 2]      # R
            rgb[di + 1] = mv[si + 1]  # G
            rgb[di + 2] = mv[si]      # B

    if grid:
        # Subtle cyan coordinate lines every 200px (alpha ~0.28 blended)
        for gx in range(200, out_w, 200):
            for y in range(out_h):
                di = y * row_stride + gx * 3
                rgb[di] = (rgb[di] * 184 + 0 * 72) >> 8
                rgb[di + 1] = (rgb[di + 1] * 184 + 220 * 72) >> 8
                rgb[di + 2] = (rgb[di + 2] * 184 + 255 * 72) >> 8
        for gy in range(200, out_h, 200):
            r_off = gy * row_stride
            for x in range(out_w):
                di = r_off + x * 3
                rgb[di] = (rgb[di] * 184 + 0 * 72) >> 8
                rgb[di + 1] = (rgb[di + 1] * 184 + 220 * 72) >> 8
                rgb[di + 2] = (rgb[di + 2] * 184 + 255 * 72) >> 8

        if cursor_ratio_xy is not None:
            cx = int(round(cursor_ratio_xy[0] * out_w))
            cy = int(round(cursor_ratio_xy[1] * out_h))
            if 0 <= cx < out_w and 0 <= cy < out_h:
                for d in range(-10, 11):
                    px = cx + d
                    py = cy + d
                    if 0 <= px < out_w:
                        di = cy * row_stride + px * 3
                        rgb[di], rgb[di + 1], rgb[di + 2] = 255, 75, 95
                    if 0 <= py < out_h:
                        di = py * row_stride + cx * 3
                        rgb[di], rgb[di + 1], rgb[di + 2] = 255, 75, 95

    raw_rows = bytearray()
    for y in range(out_h):
        raw_rows.append(0)  # PNG filter type 0 (None)
        start = y * row_stride
        raw_rows.extend(rgb[start:start + row_stride])

    ihdr = struct.pack(">IIBBBBB", out_w, out_h, 8, 2, 0, 0, 0)
    compressed = zlib.compress(bytes(raw_rows), level=5)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )
    return png_bytes, out_w, out_h


def _win_capture_gdi_bgra(left: int, top: int, width: int, height: int) -> bytes:
    """Capture desktop rectangle into a top-down 32-bit BGRA buffer via Win32 GDI (zero PowerShell/AMSI)."""
    _init_win_dpi()
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", ctypes.c_uint32),
            ("biWidth", ctypes.c_int32),
            ("biHeight", ctypes.c_int32),
            ("biPlanes", ctypes.c_uint16),
            ("biBitCount", ctypes.c_uint16),
            ("biCompression", ctypes.c_uint32),
            ("biSizeImage", ctypes.c_uint32),
            ("biXPelsPerMeter", ctypes.c_int32),
            ("biYPelsPerMeter", ctypes.c_int32),
            ("biClrUsed", ctypes.c_uint32),
            ("biClrImportant", ctypes.c_uint32),
        ]

    SRCCOPY_CAPTUREBLT = 0x40CC0020
    hdc_screen = user32.GetDC(None)
    if not hdc_screen:
        raise ComputerControlError("Win32 GetDC(None) 失敗。")
    hdc_mem = None
    hbm = None
    old_obj = None
    try:
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        if not hdc_mem:
            raise ComputerControlError("Win32 CreateCompatibleDC 失敗。")
        hbm = gdi32.CreateCompatibleBitmap(hdc_screen, int(width), int(height))
        if not hbm:
            raise ComputerControlError("Win32 CreateCompatibleBitmap 失敗。")
        old_obj = gdi32.SelectObject(hdc_mem, hbm)
        ok = gdi32.BitBlt(
            hdc_mem, 0, 0, int(width), int(height),
            hdc_screen, int(left), int(top), SRCCOPY_CAPTUREBLT,
        )
        if not ok:
            # Fallback without CAPTUREBLT on locked/restricted surfaces
            ok = gdi32.BitBlt(
                hdc_mem, 0, 0, int(width), int(height),
                hdc_screen, int(left), int(top), 0x00CC0020,
            )
        if not ok:
            raise ComputerControlError("Win32 BitBlt 截圖失敗。")

        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = int(width)
        bmi.biHeight = -int(height)  # negative height = top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0  # BI_RGB

        buf_size = int(width) * int(height) * 4
        buf = ctypes.create_string_buffer(buf_size)
        lines = gdi32.GetDIBits(hdc_mem, hbm, 0, int(height), buf, ctypes.byref(bmi), 0)
        if lines == 0:
            raise ComputerControlError("Win32 GetDIBits 像素讀取失敗。")
        return buf.raw
    finally:
        if hdc_mem and old_obj:
            gdi32.SelectObject(hdc_mem, old_obj)
        if hbm:
            gdi32.DeleteObject(hbm)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(None, hdc_screen)


def _process_image_with_pillow(
    raw_bytes: bytes,
    max_width: int = 1280,
    grid: bool = True,
    cursor_ratio_xy: Optional[Tuple[float, float]] = None,
) -> Tuple[bytes, int, int]:
    from PIL import Image, ImageDraw

    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    w, h = img.size
    if max_width > 0 and w > max_width:
        scale = max_width / float(w)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        w, h = img.size

    if grid:
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        line_color = (0, 220, 255, 70)
        bg_color = (10, 10, 14, 155)
        txt_color = (130, 240, 255, 235)

        for x in range(200, w, 200):
            draw.line([(x, 0), (x, h)], fill=line_color, width=1)
            draw.rectangle([(x + 2, 2), (x + 40, 16)], fill=bg_color)
            draw.text((x + 4, 3), str(x), fill=txt_color)
        for y in range(200, h, 200):
            draw.line([(0, y), (w, y)], fill=line_color, width=1)
            draw.rectangle([(2, y + 2), (40, y + 16)], fill=bg_color)
            draw.text((4, y + 3), str(y), fill=txt_color)

        if cursor_ratio_xy is not None:
            cx = int(round(cursor_ratio_xy[0] * w))
            cy = int(round(cursor_ratio_xy[1] * h))
            if 0 <= cx <= w and 0 <= cy <= h:
                cur_col = (255, 75, 95, 230)
                draw.ellipse([(cx - 7, cy - 7), (cx + 7, cy + 7)], outline=cur_col, width=2)
                draw.line([(cx - 11, cy), (cx + 11, cy)], fill=cur_col, width=2)
                draw.line([(cx, cy - 11), (cx, cy + 11)], fill=cur_col, width=2)

        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80, optimize=True)
    return buf.getvalue(), w, h


def capture_screen(
    session_id: str = "default",
    monitor: int = 0,
    region: Optional[Tuple[int, int, int, int]] = None,
    max_width: int = 1280,
    grid: bool = True,
) -> Dict[str, Any]:
    _require_display()

    raw_bytes: Optional[bytes] = None
    out_ext = "jpg"
    out_media_type = "image/jpeg"
    capture_backend = "native"
    screen_left, screen_top, screen_width, screen_height = 0, 0, 0, 0
    img_w, img_h = 0, 0
    cursor = get_cursor_pos()

    # 1. Try mss + Pillow (fast cross-platform)
    if _installed_pkg("mss") and _installed_pkg("PIL"):
        try:
            import mss
            from PIL import Image

            with mss.mss() as sct:
                if region and region[2] > 0 and region[3] > 0:
                    cap_rect = {
                        "left": int(region[0]),
                        "top": int(region[1]),
                        "width": int(region[2]),
                        "height": int(region[3]),
                    }
                elif monitor == -1:
                    cap_rect = sct.monitors[0]
                else:
                    idx = max(1, min(int(monitor) + 1, len(sct.monitors) - 1))
                    cap_rect = sct.monitors[idx]

                shot = sct.grab(cap_rect)
                pil_img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                tmp_buf = io.BytesIO()
                pil_img.save(tmp_buf, format="PNG")
                screen_left = int(cap_rect["left"])
                screen_top = int(cap_rect["top"])
                screen_width = int(cap_rect["width"])
                screen_height = int(cap_rect["height"])
                cur_ratio = None
                if cursor and screen_width > 0 and screen_height > 0:
                    cur_ratio = (
                        (cursor[0] - screen_left) / float(screen_width),
                        (cursor[1] - screen_top) / float(screen_height),
                    )
                raw_bytes, img_w, img_h = _process_image_with_pillow(
                    tmp_buf.getvalue(), max_width=max_width, grid=grid, cursor_ratio_xy=cur_ratio
                )
                capture_backend = "mss+pillow"
        except Exception:
            raw_bytes = None

    # 2. Pure-Python Win32 GDI capture on Windows (ZERO PowerShell / ZERO AMSI)
    if raw_bytes is None and IS_WINDOWS:
        mons = get_monitors()
        if region and region[2] > 0 and region[3] > 0:
            screen_left, screen_top, screen_width, screen_height = map(int, region)
        elif monitor == -1 and mons:
            min_x = min(m["left"] for m in mons)
            min_y = min(m["top"] for m in mons)
            max_x = max(m["left"] + m["width"] for m in mons)
            max_y = max(m["top"] + m["height"] for m in mons)
            screen_left, screen_top = min_x, min_y
            screen_width, screen_height = max_x - min_x, max_y - min_y
        elif mons:
            idx = max(0, min(int(monitor), len(mons) - 1))
            m = mons[idx]
            screen_left, screen_top = int(m["left"]), int(m["top"])
            screen_width, screen_height = int(m["width"]), int(m["height"])
        else:
            _init_win_dpi()
            screen_left, screen_top = 0, 0
            screen_width = int(ctypes.windll.user32.GetSystemMetrics(0) or 1920)
            screen_height = int(ctypes.windll.user32.GetSystemMetrics(1) or 1080)

        bgra = _win_capture_gdi_bgra(screen_left, screen_top, screen_width, screen_height)
        cur_ratio = (
            (cursor[0] - screen_left) / float(screen_width),
            (cursor[1] - screen_top) / float(screen_height),
        ) if (cursor and screen_width > 0 and screen_height > 0) else None

        if _installed_pkg("PIL"):
            from PIL import Image
            pil_img = Image.frombytes("RGB", (screen_width, screen_height), bgra, "raw", "BGRX")
            tmp_buf = io.BytesIO()
            pil_img.save(tmp_buf, format="PNG")
            raw_bytes, img_w, img_h = _process_image_with_pillow(
                tmp_buf.getvalue(), max_width=max_width, grid=grid, cursor_ratio_xy=cur_ratio
            )
            out_ext, out_media_type = "jpg", "image/jpeg"
            capture_backend = "win32_gdi+pillow"
        else:
            raw_bytes, img_w, img_h = _encode_bgra_to_png_pure(
                bgra, screen_width, screen_height, max_width=max_width, grid=grid, cursor_ratio_xy=cur_ratio
            )
            out_ext, out_media_type = "png", "image/png"
            capture_backend = "win32_gdi_pure_png"

    # 3. macOS / Linux native CLI fallbacks
    if raw_bytes is None:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tmp_path = Path(tf.name)
        try:
            if IS_MAC:
                cmd = ["screencapture", "-x", "-t", "jpg"]
                if region and region[2] > 0 and region[3] > 0:
                    cmd.extend(["-R", f"{int(region[0])},{int(region[1])},{int(region[2])},{int(region[3])}"])
                cmd.append(str(tmp_path))
                subprocess.run(cmd, check=True, capture_output=True, timeout=10)
                b = _mac_display_bounds() or (0, 0, 1440, 900)
                if region and region[2] > 0 and region[3] > 0:
                    screen_left, screen_top, screen_width, screen_height = map(int, region)
                else:
                    screen_left, screen_top, screen_width, screen_height = b
                file_bytes = tmp_path.read_bytes()
                if _installed_pkg("PIL"):
                    cur_ratio = (
                        (cursor[0] - screen_left) / float(screen_width),
                        (cursor[1] - screen_top) / float(screen_height),
                    ) if cursor else None
                    raw_bytes, img_w, img_h = _process_image_with_pillow(
                        file_bytes, max_width=max_width, grid=grid, cursor_ratio_xy=cur_ratio
                    )
                else:
                    if max_width > 0 and shutil.which("sips"):
                        subprocess.run(["sips", "-Z", str(max_width), str(tmp_path)], capture_output=True, timeout=10)
                    raw_bytes = tmp_path.read_bytes()
                    img_w, img_h = screen_width, screen_height
                capture_backend = "screencapture"
            else:
                captured = False
                if os.environ.get("WAYLAND_DISPLAY") and shutil.which("grim"):
                    cmd = ["grim"]
                    if region and region[2] > 0 and region[3] > 0:
                        cmd.extend(["-g", f"{int(region[0])},{int(region[1])} {int(region[2])}x{int(region[3])}"])
                    cmd.append(str(tmp_path))
                    subprocess.run(cmd, check=True, capture_output=True, timeout=10)
                    captured = True
                    capture_backend = "grim"
                elif shutil.which("scrot"):
                    subprocess.run(["scrot", "-o", str(tmp_path)], check=True, capture_output=True, timeout=10)
                    captured = True
                    capture_backend = "scrot"
                elif shutil.which("gnome-screenshot"):
                    subprocess.run(["gnome-screenshot", "-f", str(tmp_path)], check=True, capture_output=True, timeout=10)
                    captured = True
                    capture_backend = "gnome-screenshot"
                elif shutil.which("import"):
                    subprocess.run(["import", "-window", "root", str(tmp_path)], check=True, capture_output=True, timeout=10)
                    captured = True
                    capture_backend = "imagemagick"

                if not captured:
                    raise ComputerControlError("找不到 Linux 截圖工具（請安裝 mss+Pillow、scrot 或 grim）。")

                mons = get_monitors()
                m0 = mons[0] if mons else {"left": 0, "top": 0, "width": 1920, "height": 1080}
                screen_left, screen_top, screen_width, screen_height = (
                    m0["left"], m0["top"], m0["width"], m0["height"]
                )
                file_bytes = tmp_path.read_bytes()
                if _installed_pkg("PIL"):
                    cur_ratio = (
                        (cursor[0] - screen_left) / float(screen_width),
                        (cursor[1] - screen_top) / float(screen_height),
                    ) if cursor else None
                    raw_bytes, img_w, img_h = _process_image_with_pillow(
                        file_bytes, max_width=max_width, grid=grid, cursor_ratio_xy=cur_ratio
                    )
                else:
                    raw_bytes = file_bytes
                    img_w, img_h = screen_width, screen_height
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    meta = {
        "image_width": img_w,
        "image_height": img_h,
        "screen_left": screen_left,
        "screen_top": screen_top,
        "screen_width": screen_width,
        "screen_height": screen_height,
        "cursor_x": cursor[0] if cursor else None,
        "cursor_y": cursor[1] if cursor else None,
        "capture_backend": capture_backend,
    }
    saved = save_capture(session_id=session_id, image_bytes=raw_bytes, meta=meta, ext=out_ext)
    mapping = ScreenMapping(
        capture_id=saved["capture_id"],
        image_width=img_w,
        image_height=img_h,
        screen_left=screen_left,
        screen_top=screen_top,
        screen_width=screen_width,
        screen_height=screen_height,
    )
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    return {
        **saved,
        "b64": b64,
        "media_type": out_media_type,
        "capture_backend": capture_backend,
        "mapping": mapping,
    }


# ---------------------------------------------------------------------------
# Mouse & Keyboard (64-bit safe Win32 SendInput + macOS CoreGraphics + Linux)
# ---------------------------------------------------------------------------

if IS_WINDOWS:
    _ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", ctypes.c_ulong),
            ("wParamL", ctypes.c_ushort),
            ("wParamH", ctypes.c_ushort),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", _MOUSEINPUT),
            ("ki", _KEYBDINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.c_ulong),
            ("union", _INPUT_UNION),
        ]

    _INPUT_MOUSE = 0
    _INPUT_KEYBOARD = 1

    _MOUSEEVENTF_MOVE = 0x0001
    _MOUSEEVENTF_LEFTDOWN = 0x0002
    _MOUSEEVENTF_LEFTUP = 0x0004
    _MOUSEEVENTF_RIGHTDOWN = 0x0008
    _MOUSEEVENTF_RIGHTUP = 0x0010
    _MOUSEEVENTF_MIDDLEDOWN = 0x0020
    _MOUSEEVENTF_MIDDLEUP = 0x0040
    _MOUSEEVENTF_WHEEL = 0x0800
    _MOUSEEVENTF_HWHEEL = 0x01000
    _MOUSEEVENTF_VIRTUALDESK = 0x4000
    _MOUSEEVENTF_ABSOLUTE = 0x8000

    _KEYEVENTF_EXTENDEDKEY = 0x0001
    _KEYEVENTF_KEYUP = 0x0002
    _KEYEVENTF_UNICODE = 0x0004

    _WIN_VK_MAP: Dict[str, int] = {
        "backspace": 0x08, "bs": 0x08,
        "tab": 0x09,
        "enter": 0x0D, "return": 0x0D,
        "shift": 0x10, "lshift": 0xA0, "rshift": 0xA1,
        "ctrl": 0x11, "control": 0x11, "lctrl": 0xA2, "rctrl": 0xA3,
        "alt": 0x12, "option": 0x12, "menu": 0x12, "lalt": 0xA4, "ralt": 0xA5,
        "pause": 0x13, "capslock": 0x14, "caps": 0x14,
        "esc": 0x1B, "escape": 0x1B,
        "space": 0x20, " ": 0x20,
        "pageup": 0x21, "page_up": 0x21, "pgup": 0x21,
        "pagedown": 0x22, "page_down": 0x22, "pgdn": 0x22,
        "end": 0x23, "home": 0x24,
        "left": 0x25, "arrowleft": 0x25,
        "up": 0x26, "arrowup": 0x26,
        "right": 0x27, "arrowright": 0x27,
        "down": 0x28, "arrowdown": 0x28,
        "printscreen": 0x2C, "prtsc": 0x2C,
        "insert": 0x2D, "ins": 0x2D,
        "delete": 0x2E, "del": 0x2E,
        "win": 0x5B, "lwin": 0x5B, "super": 0x5B, "meta": 0x5B, "cmd": 0x5B, "command": 0x5B, "rwin": 0x5C,
        "apps": 0x5D,
        "numlock": 0x90, "scrolllock": 0x91,
        "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF,
        "medianext": 0xB0, "mediaprev": 0xB1, "mediastop": 0xB2, "mediaplaypause": 0xB3,
        ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0,
        "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
    }
    for _i in range(1, 25):
        _WIN_VK_MAP[f"f{_i}"] = 0x6F + _i
    for _ch in "abcdefghijklmnopqrstuvwxyz":
        _WIN_VK_MAP[_ch] = ord(_ch.upper())
    for _d in "0123456789":
        _WIN_VK_MAP[_d] = ord(_d)

    _WIN_EXTENDED_VKS = {
        0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E,
        0x5B, 0x5C, 0x5D, 0xA3, 0xA5,
    }

    def _win_send_inputs(inputs: List[_INPUT]) -> None:
        if not inputs:
            return
        arr = (_INPUT * len(inputs))(*inputs)
        sent = ctypes.windll.user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(_INPUT))
        if sent == 0:
            raise ComputerControlError("Win32 SendInput failed (可能受到 UAC/UIPI 高權限視窗阻擋)。")

    def _win_move_abs(px: int, py: int) -> None:
        _init_win_dpi()
        user32 = ctypes.windll.user32
        vx = user32.GetSystemMetrics(76)
        vy = user32.GetSystemMetrics(77)
        vw = max(1, user32.GetSystemMetrics(78) or user32.GetSystemMetrics(0) or 1920)
        vh = max(1, user32.GetSystemMetrics(79) or user32.GetSystemMetrics(1) or 1080)
        nx = max(0, min(65535, int(round((px - vx) * 65535.0 / max(1, vw - 1)))))
        ny = max(0, min(65535, int(round((py - vy) * 65535.0 / max(1, vh - 1)))))
        inp = _INPUT(
            type=_INPUT_MOUSE,
            union=_INPUT_UNION(mi=_MOUSEINPUT(
                dx=nx, dy=ny, mouseData=0,
                dwFlags=_MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK,
                time=0, dwExtraInfo=0,
            )),
        )
        _win_send_inputs([inp])
        user32.SetCursorPos(int(px), int(py))

    def _win_mouse_btn(button: str, down: bool) -> _INPUT:
        b = button.lower().strip()
        if b == "right":
            flag = _MOUSEEVENTF_RIGHTDOWN if down else _MOUSEEVENTF_RIGHTUP
        elif b == "middle":
            flag = _MOUSEEVENTF_MIDDLEDOWN if down else _MOUSEEVENTF_MIDDLEUP
        else:
            flag = _MOUSEEVENTF_LEFTDOWN if down else _MOUSEEVENTF_LEFTUP
        return _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(
            dx=0, dy=0, mouseData=0, dwFlags=flag, time=0, dwExtraInfo=0
        )))

    def _win_vk_event(vk: int, key_up: bool = False) -> _INPUT:
        flags = _KEYEVENTF_KEYUP if key_up else 0
        if vk in _WIN_EXTENDED_VKS:
            flags |= _KEYEVENTF_EXTENDEDKEY
        return _INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(
            wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0
        )))


def _normalize_key(key: str) -> str:
    k = (key or "").strip().lower().replace("-", "_").replace(" ", "")
    aliases = {
        "return": "enter", "control": "ctrl", "command": "cmd",
        "super": "win", "meta": "win", "option": "alt",
        "escape": "esc", "del": "delete", "ins": "insert",
        "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
        "page_up": "pageup", "pgup": "pageup", "page_down": "pagedown", "pgdn": "pagedown",
    }
    return aliases.get(k, k)


def mouse_move(px: int, py: int, failsafe: bool = True) -> None:
    _require_display()
    check_failsafe(failsafe)
    if IS_WINDOWS:
        _win_move_abs(px, py)
    elif IS_MAC:
        if shutil.which("cliclick"):
            subprocess.run(["cliclick", f"m:{int(px)},{int(py)}"], check=True, timeout=5)
        else:
            _mac_mouse_event(5, px, py, 0)  # kCGEventMouseMoved = 5
    else:
        if shutil.which("xdotool"):
            subprocess.run(["xdotool", "mousemove", "--sync", str(int(px)), str(int(py))], check=True, timeout=5)
        elif shutil.which("ydotool"):
            subprocess.run(["ydotool", "mousemove", "--absolute", "-x", str(int(px)), "-y", str(int(py))], check=True, timeout=5)
        elif _installed_pkg("pyautogui"):
            import pyautogui
            pyautogui.moveTo(px, py)
        else:
            raise ComputerControlError("找不到滑鼠控制工具（xdotool/ydotool/pyautogui）。")


def mouse_down(px: int, py: int, button: str = "left", failsafe: bool = True) -> None:
    _require_display()
    check_failsafe(failsafe)
    if IS_WINDOWS:
        _win_move_abs(px, py)
        _win_send_inputs([_win_mouse_btn(button, True)])
    elif IS_MAC:
        b = button.lower()
        ev_type = 3 if b == "right" else (25 if b == "middle" else 1)
        _mac_mouse_event(ev_type, px, py, 1 if b == "right" else (2 if b == "middle" else 0))
    else:
        btn_num = {"left": "1", "middle": "2", "right": "3"}.get(button.lower(), "1")
        if shutil.which("xdotool"):
            subprocess.run(["xdotool", "mousemove", "--sync", str(int(px)), str(int(py)), "mousedown", btn_num], check=True, timeout=5)
        else:
            raise ComputerControlError("Linux 環境需要 xdotool 支援 mouse_down。")


def mouse_up(px: int, py: int, button: str = "left", failsafe: bool = True) -> None:
    _require_display()
    check_failsafe(failsafe)
    if IS_WINDOWS:
        _win_move_abs(px, py)
        _win_send_inputs([_win_mouse_btn(button, False)])
    elif IS_MAC:
        b = button.lower()
        ev_type = 4 if b == "right" else (26 if b == "middle" else 2)
        _mac_mouse_event(ev_type, px, py, 1 if b == "right" else (2 if b == "middle" else 0))
    else:
        btn_num = {"left": "1", "middle": "2", "right": "3"}.get(button.lower(), "1")
        if shutil.which("xdotool"):
            subprocess.run(["xdotool", "mousemove", "--sync", str(int(px)), str(int(py)), "mouseup", btn_num], check=True, timeout=5)
        else:
            raise ComputerControlError("Linux 環境需要 xdotool 支援 mouse_up。")


def _restore_physical_cursor(orig_pos: Optional[Tuple[int, int]]) -> None:
    if orig_pos is None:
        return
    try:
        if IS_WINDOWS:
            _win_move_abs(orig_pos[0], orig_pos[1])
        else:
            mouse_move(orig_pos[0], orig_pos[1], failsafe=False)
    except Exception:
        pass


def mouse_click(
    px: int,
    py: int,
    button: str = "left",
    clicks: int = 1,
    failsafe: bool = True,
    restore_cursor: bool = False,
) -> None:
    _require_display()
    check_failsafe(failsafe)
    orig_pos = get_cursor_pos() if restore_cursor else None
    clicks = max(1, min(3, int(clicks)))
    try:
        if IS_WINDOWS:
            _win_move_abs(px, py)
            time.sleep(0.02)
            for i in range(clicks):
                _win_send_inputs([_win_mouse_btn(button, True), _win_mouse_btn(button, False)])
                if i < clicks - 1:
                    time.sleep(0.06)
        elif IS_MAC:
            for i in range(clicks):
                mouse_down(px, py, button=button, failsafe=failsafe)
                time.sleep(0.02)
                mouse_up(px, py, button=button, failsafe=False)
                if i < clicks - 1:
                    time.sleep(0.06)
        else:
            btn_num = {"left": "1", "middle": "2", "right": "3"}.get(button.lower(), "1")
            if shutil.which("xdotool"):
                subprocess.run(
                    ["xdotool", "mousemove", "--sync", str(int(px)), str(int(py)), "click", "--repeat", str(clicks), btn_num],
                    check=True, timeout=5,
                )
            elif _installed_pkg("pyautogui"):
                import pyautogui
                pyautogui.click(px, py, clicks=clicks, button=button)
            else:
                raise ComputerControlError("找不到滑鼠點擊工具（xdotool/pyautogui）。")
    finally:
        if restore_cursor and orig_pos is not None:
            _restore_physical_cursor(orig_pos)


def mouse_drag(
    px1: int,
    py1: int,
    px2: int,
    py2: int,
    button: str = "left",
    duration: float = 0.25,
    failsafe: bool = True,
    restore_cursor: bool = False,
) -> None:
    _require_display()
    check_failsafe(failsafe)
    orig_pos = get_cursor_pos() if restore_cursor else None
    steps = 12
    step_sleep = max(0.01, min(1.0, float(duration)) / steps)
    mouse_down(px1, py1, button=button, failsafe=failsafe)
    try:
        for i in range(1, steps + 1):
            check_failsafe(failsafe)
            ix = int(round(px1 + (px2 - px1) * (i / float(steps))))
            iy = int(round(py1 + (py2 - py1) * (i / float(steps))))
            mouse_move(ix, iy, failsafe=failsafe)
            time.sleep(step_sleep)
    finally:
        mouse_up(px2, py2, button=button, failsafe=False)
        if restore_cursor and orig_pos is not None:
            _restore_physical_cursor(orig_pos)


def mouse_scroll(
    px: int,
    py: int,
    delta_y: int = 0,
    delta_x: int = 0,
    failsafe: bool = True,
    restore_cursor: bool = False,
) -> None:
    _require_display()
    check_failsafe(failsafe)
    orig_pos = get_cursor_pos() if restore_cursor else None
    try:
        if IS_WINDOWS:
            _win_move_abs(px, py)
            inputs: List[_INPUT] = []
            if delta_y:
                # Standard computer-use convention: delta_y > 0 scrolls down (negative Win32 wheel delta)
                wheel_val = ctypes.c_ulong(int(-delta_y * 120) & 0xFFFFFFFF).value
                inputs.append(_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(
                    dx=0, dy=0, mouseData=wheel_val, dwFlags=_MOUSEEVENTF_WHEEL, time=0, dwExtraInfo=0
                ))))
            if delta_x:
                hwheel_val = ctypes.c_ulong(int(delta_x * 120) & 0xFFFFFFFF).value
                inputs.append(_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(
                    dx=0, dy=0, mouseData=hwheel_val, dwFlags=_MOUSEEVENTF_HWHEEL, time=0, dwExtraInfo=0
                ))))
            _win_send_inputs(inputs)
        elif IS_MAC:
            mouse_move(px, py, failsafe=failsafe)
            cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            cg.CGEventCreateScrollWheelEvent.restype = ctypes.c_void_p
            cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
            cg.CFRelease.argtypes = [ctypes.c_void_p]
            ev = cg.CGEventCreateScrollWheelEvent(None, 0, 2, int(-delta_y), int(-delta_x))
            if ev:
                cg.CGEventPost(0, ev)
                cg.CFRelease(ev)
        else:
            if shutil.which("xdotool"):
                subprocess.run(["xdotool", "mousemove", "--sync", str(int(px)), str(int(py))], check=True, timeout=5)
                if delta_y:
                    btn = "5" if delta_y > 0 else "4"
                    subprocess.run(["xdotool", "click", "--repeat", str(abs(int(delta_y))), btn], check=True, timeout=5)
            elif _installed_pkg("pyautogui"):
                import pyautogui
                pyautogui.moveTo(px, py)
                if delta_y:
                    pyautogui.scroll(int(-delta_y * 120))
            else:
                raise ComputerControlError("找不到滑鼠滾輪工具。")
    finally:
        if restore_cursor and orig_pos is not None:
            _restore_physical_cursor(orig_pos)


def _mac_mouse_event(ev_type: int, px: int, py: int, button_code: int) -> None:
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")

    class CGPoint(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

    cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, CGPoint, ctypes.c_uint32]
    cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
    cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    cg.CFRelease.argtypes = [ctypes.c_void_p]

    ev = cg.CGEventCreateMouseEvent(None, ev_type, CGPoint(float(px), float(py)), button_code)
    if not ev:
        raise ComputerControlError("CoreGraphics CGEventCreateMouseEvent failed")
    cg.CGEventPost(0, ev)
    cg.CFRelease(ev)


def keyboard_type(text: str, failsafe: bool = True) -> None:
    _require_display()
    check_failsafe(failsafe)
    if not text:
        return
    if IS_WINDOWS:
        normalized = text.replace("\r\n", "\n")
        inputs: List[_INPUT] = []
        for ch in normalized:
            if ch == "\n":
                inputs.append(_win_vk_event(0x0D, False))
                inputs.append(_win_vk_event(0x0D, True))
            elif ch == "\t":
                inputs.append(_win_vk_event(0x09, False))
                inputs.append(_win_vk_event(0x09, True))
            else:
                raw_u16 = ch.encode("utf-16-le")
                for idx in range(0, len(raw_u16), 2):
                    code_unit = int.from_bytes(raw_u16[idx:idx + 2], "little")
                    inputs.append(_INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(
                        wVk=0, wScan=code_unit, dwFlags=_KEYEVENTF_UNICODE, time=0, dwExtraInfo=0
                    ))))
                    inputs.append(_INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(
                        wVk=0, wScan=code_unit, dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
                    ))))
        # Send in chunks so large pastes stay snappy and safe
        for i in range(0, len(inputs), 64):
            _win_send_inputs(inputs[i:i + 64])
            if i + 64 < len(inputs):
                time.sleep(0.01)
    elif IS_MAC:
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        subprocess.run(["osascript", "-e", f'tell application "System Events" to keystroke "{escaped}"'], check=True, timeout=10)
    else:
        if shutil.which("xdotool"):
            subprocess.run(["xdotool", "type", "--clearmodifiers", "--delay", "12", text], check=True, timeout=15)
        elif shutil.which("ydotool"):
            subprocess.run(["ydotool", "type", text], check=True, timeout=15)
        elif _installed_pkg("pyautogui"):
            import pyautogui
            pyautogui.write(text, interval=0.01)
        else:
            raise ComputerControlError("找不到鍵盤輸入工具（xdotool/ydotool/pyautogui）。")


def keyboard_key_down(key: str, failsafe: bool = True) -> None:
    _require_display()
    check_failsafe(failsafe)
    nk = _normalize_key(key)
    if IS_WINDOWS:
        vk = _WIN_VK_MAP.get(nk)
        if vk is None:
            raise ComputerControlError(f"未知的按鍵名稱: '{key}'")
        _win_send_inputs([_win_vk_event(vk, False)])
    elif shutil.which("xdotool"):
        subprocess.run(["xdotool", "keydown", _xdotool_key(nk)], check=True, timeout=5)
    else:
        raise ComputerControlError("此平台不支援 key_down。")


def keyboard_key_up(key: str, failsafe: bool = True) -> None:
    _require_display()
    check_failsafe(failsafe)
    nk = _normalize_key(key)
    if IS_WINDOWS:
        vk = _WIN_VK_MAP.get(nk)
        if vk is None:
            raise ComputerControlError(f"未知的按鍵名稱: '{key}'")
        _win_send_inputs([_win_vk_event(vk, True)])
    elif shutil.which("xdotool"):
        subprocess.run(["xdotool", "keyup", _xdotool_key(nk)], check=True, timeout=5)
    else:
        raise ComputerControlError("此平台不支援 key_up。")


def keyboard_press(key: str, failsafe: bool = True) -> None:
    keyboard_hotkey([key], failsafe=failsafe)


def keyboard_hotkey(keys: List[str], failsafe: bool = True) -> None:
    _require_display()
    check_failsafe(failsafe)
    norm_keys = [_normalize_key(k) for k in keys if str(k).strip()]
    if not norm_keys:
        raise ComputerControlError("未提供按鍵清單。")

    if IS_WINDOWS:
        vks: List[int] = []
        for nk in norm_keys:
            vk = _WIN_VK_MAP.get(nk)
            if vk is None:
                raise ComputerControlError(f"未知的按鍵名稱: '{nk}'")
            vks.append(vk)
        seq = [_win_vk_event(vk, False) for vk in vks] + [_win_vk_event(vk, True) for vk in reversed(vks)]
        _win_send_inputs(seq)
    elif IS_MAC:
        mods = []
        main_key = norm_keys[-1]
        for k in norm_keys[:-1]:
            if k in ("cmd", "win"):
                mods.append("command down")
            elif k == "ctrl":
                mods.append("control down")
            elif k == "alt":
                mods.append("option down")
            elif k == "shift":
                mods.append("shift down")
        using = f" using {{{', '.join(mods)}}}" if mods else ""
        subprocess.run(["osascript", "-e", f'tell application "System Events" to keystroke "{main_key}"{using}'], check=True, timeout=5)
    else:
        if shutil.which("xdotool"):
            combo = "+".join(_xdotool_key(k) for k in norm_keys)
            subprocess.run(["xdotool", "key", "--clearmodifiers", combo], check=True, timeout=5)
        elif _installed_pkg("pyautogui"):
            import pyautogui
            pyautogui.hotkey(*norm_keys)
        else:
            raise ComputerControlError("找不到快捷鍵工具（xdotool/pyautogui）。")


def _xdotool_key(nk: str) -> str:
    m = {
        "enter": "Return", "esc": "Escape", "tab": "Tab", "space": "space",
        "backspace": "BackSpace", "delete": "Delete", "insert": "Insert",
        "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next",
        "up": "Up", "down": "Down", "left": "Left", "right": "Right",
        "ctrl": "ctrl", "alt": "alt", "shift": "shift", "win": "Super_L",
        "capslock": "Caps_Lock", "printscreen": "Print",
    }
    if nk in m:
        return m[nk]
    if nk.startswith("f") and nk[1:].isdigit():
        return nk.upper()
    return nk


# ---------------------------------------------------------------------------
# Window Management & UI Inspection
# ---------------------------------------------------------------------------

def list_windows(mapping: Optional[ScreenMapping] = None) -> List[Dict[str, Any]]:
    _require_display()
    windows: List[Dict[str, Any]] = []

    if IS_WINDOWS:
        _init_win_dpi()
        user32 = ctypes.windll.user32
        fg_hwnd = user32.GetForegroundWindow()

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def _enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title:
                return True
            rect = ctypes.wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w <= 1 or h <= 1:
                return True
            pid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            proc_name = ""
            try:
                proc_name = psutil.Process(int(pid.value)).name()
            except Exception:
                pass
            minimized = bool(user32.IsIconic(hwnd))
            maximized = bool(user32.IsZoomed(hwnd))
            item: Dict[str, Any] = {
                "id": int(hwnd),
                "title": title,
                "pid": int(pid.value),
                "process": proc_name,
                "left": int(rect.left),
                "top": int(rect.top),
                "width": int(w),
                "height": int(h),
                "minimized": minimized,
                "maximized": maximized,
                "active": (hwnd == fg_hwnd),
            }
            if mapping:
                ix, iy = map_from_physical(rect.left + w // 2, rect.top + h // 2, mapping)
                item["center_image_x"] = ix
                item["center_image_y"] = iy
            windows.append(item)
            return True

        user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
        return windows

    if IS_MAC:
        script = (
            'tell application "System Events"\n'
            'set outList to {}\n'
            'repeat with p in (every process whose background only is false)\n'
            'set pName to name of p\n'
            'set isFront to frontmost of p\n'
            'repeat with w in (windows of p)\n'
            'set end of outList to pName & "|||" & (name of w) & "|||" & (isFront as string)\n'
            'end repeat\n'
            'end repeat\n'
            'return outList\n'
            'end tell'
        )
        try:
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
            for idx, item in enumerate(res.stdout.strip().split(", ")):
                parts = item.split("|||")
                if len(parts) >= 2:
                    windows.append({
                        "id": idx + 1,
                        "process": parts[0].strip(),
                        "title": parts[1].strip(),
                        "active": len(parts) > 2 and parts[2].strip().lower() == "true",
                    })
        except Exception:
            pass
        return windows

    if shutil.which("wmctrl"):
        try:
            res = subprocess.run(["wmctrl", "-lpG"], capture_output=True, text=True, timeout=5)
            for line in res.stdout.splitlines():
                parts = line.split(None, 8)
                if len(parts) >= 9:
                    windows.append({
                        "id": parts[0],
                        "pid": int(parts[2]) if parts[2].isdigit() else None,
                        "left": int(parts[3]),
                        "top": int(parts[4]),
                        "width": int(parts[5]),
                        "height": int(parts[6]),
                        "title": parts[8].strip(),
                    })
        except Exception:
            pass
    return windows


_LAST_NON_AETHER_HWND: Optional[int] = None
_AETHER_TITLE_MARKERS = ("aether ai studio", "aetherai-studio", "aether ai", "localhost:8000", "127.0.0.1:8000")


def is_aether_window(win: Optional[Dict[str, Any]]) -> bool:
    """Return True if the window belongs to Aether AI Studio's control interface."""
    if not isinstance(win, dict):
        return False
    try:
        if win.get("pid") and int(win["pid"]) == os.getpid():
            return True
    except (TypeError, ValueError):
        pass
    title = str(win.get("title") or "").strip().lower()
    if any(marker in title for marker in _AETHER_TITLE_MARKERS):
        return True
    return False


def get_last_non_aether_window() -> Optional[Dict[str, Any]]:
    """Return the most recently observed non-Aether active window, if still valid."""
    global _LAST_NON_AETHER_HWND
    if not IS_WINDOWS or not has_display():
        return None
    if _LAST_NON_AETHER_HWND:
        user32 = ctypes.windll.user32
        hwnd = int(_LAST_NON_AETHER_HWND)
        if user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(max(1, length + 1))
            user32.GetWindowTextW(hwnd, buf, length + 1)
            return {"id": hwnd, "title": buf.value.strip()}
        _LAST_NON_AETHER_HWND = None
    return None


def get_active_window() -> Optional[Dict[str, Any]]:
    global _LAST_NON_AETHER_HWND
    if not has_display():
        return None
    if IS_WINDOWS:
        _init_win_dpi()
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(max(1, length + 1))
        user32.GetWindowTextW(hwnd, buf, length + 1)
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        try:
            proc_name = psutil.Process(int(pid.value)).name()
        except Exception:
            pass
        rect = ctypes.wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        info = {
            "id": int(hwnd),
            "title": buf.value.strip(),
            "pid": int(pid.value),
            "process": proc_name,
            "left": int(rect.left),
            "top": int(rect.top),
            "width": int(rect.right - rect.left),
            "height": int(rect.bottom - rect.top),
            "active": True,
        }
        if info["title"] and not is_aether_window(info):
            _LAST_NON_AETHER_HWND = int(hwnd)
        return info
    wins = list_windows()
    active = next((w for w in wins if w.get("active")), wins[0] if wins else None)
    return active


def _find_window(target: str) -> Dict[str, Any]:
    wins = list_windows()
    t_str = str(target).strip()
    if t_str.isdigit():
        t_id = int(t_str)
        exact = next((w for w in wins if w.get("id") == t_id or w.get("pid") == t_id), None)
        if exact:
            return exact
    low = t_str.lower()
    for w in wins:
        if low in (w.get("title") or "").lower() or low in (w.get("process") or "").lower():
            return w
    raise ComputerControlError(f"找不到符合 '{target}' 的視窗。")


def focus_window(target: str) -> Dict[str, Any]:
    w = _find_window(target)
    if IS_WINDOWS:
        user32 = ctypes.windll.user32
        hwnd = int(w["id"])
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        # Windows blocks SetForegroundWindow unless foreground lock is bypassed via AttachThreadInput
        fg = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return w
    if IS_MAC:
        proc = w.get("process") or w.get("title")
        subprocess.run(["osascript", "-e", f'tell application "{proc}" to activate'], check=True, timeout=5)
        return w
    if shutil.which("wmctrl"):
        subprocess.run(["wmctrl", "-ia", str(w["id"])], check=True, timeout=5)
        return w
    raise ComputerControlError("找不到切換視窗的工具（wmctrl）。")


def set_window_state(target: str, state: str) -> Dict[str, Any]:
    w = _find_window(target)
    st = state.lower().strip()
    if is_aether_window(w) and st in ("close", "minimize"):
        raise ComputerControlError(
            "安全保護：禁止關閉或最小化 Aether AI Studio 控制視窗，請保持視窗開啟以進行人機協作與確認。"
        )
    if IS_WINDOWS:
        user32 = ctypes.windll.user32
        hwnd = int(w["id"])
        if st == "minimize":
            user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        elif st == "maximize":
            user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        elif st == "restore":
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        elif st == "close":
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        else:
            raise ComputerControlError(f"不支援的視窗狀態: '{state}'")
        return w
    if shutil.which("wmctrl"):
        wid = str(w["id"])
        if st == "close":
            subprocess.run(["wmctrl", "-ic", wid], check=True, timeout=5)
        elif st == "maximize":
            subprocess.run(["wmctrl", "-ir", wid, "-b", "add,maximized_vert,maximized_horz"], check=True, timeout=5)
        elif st == "restore":
            subprocess.run(["wmctrl", "-ir", wid, "-b", "remove,maximized_vert,maximized_horz"], check=True, timeout=5)
        elif st == "minimize" and shutil.which("xdotool"):
            subprocess.run(["xdotool", "windowminimize", wid], check=True, timeout=5)
        return w
    raise ComputerControlError("此平台暫不支援視窗狀態切換。")


def move_resize_window(target: str, x: int, y: int, width: int, height: int) -> Dict[str, Any]:
    w = _find_window(target)
    if IS_WINDOWS:
        user32 = ctypes.windll.user32
        hwnd = int(w["id"])
        if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
            user32.ShowWindow(hwnd, 9)
        user32.MoveWindow(hwnd, int(x), int(y), max(100, int(width)), max(80, int(height)), True)
        return w
    if shutil.which("wmctrl"):
        subprocess.run(
            ["wmctrl", "-ir", str(w["id"]), "-e", f"0,{int(x)},{int(y)},{max(100, int(width))},{max(80, int(height))}"],
            check=True, timeout=5,
        )
        return w
    raise ComputerControlError("此平台暫不支援視窗移動調整。")


def _win_inspect_children_ctypes(hwnd: int, max_elements: int = 60) -> List[Dict[str, Any]]:
    """Pure-Python Win32 EnumChildWindows fallback (zero PowerShell / zero AMSI)."""
    elements: List[Dict[str, Any]] = []
    if not IS_WINDOWS or not hwnd:
        return elements
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(child_hwnd, _lp):
        if len(elements) >= max_elements:
            return False
        if not user32.IsWindowVisible(child_hwnd):
            return True
        rect = ctypes.wintypes.RECT()
        user32.GetWindowRect(child_hwnd, ctypes.byref(rect))
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w < 4 or h < 4:
            return True
        tlen = user32.GetWindowTextLengthW(child_hwnd)
        tbuf = ctypes.create_unicode_buffer(max(1, tlen + 1))
        user32.GetWindowTextW(child_hwnd, tbuf, tlen + 1)
        cbuf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(child_hwnd, cbuf, 128)
        name = tbuf.value.strip()
        cls_name = cbuf.value.strip()
        if not name and not cls_name:
            return True
        cx = int(rect.left + w // 2)
        cy = int(rect.top + h // 2)
        elements.append({
            "name": name,
            "type": cls_name or "Control",
            "left": int(rect.left),
            "top": int(rect.top),
            "width": w,
            "height": h,
            "center_x": cx,
            "center_y": cy,
        })
        return True

    try:
        user32.EnumChildWindows(ctypes.c_void_p(hwnd), WNDENUMPROC(_cb), 0)
    except Exception:
        pass
    return elements


def inspect_ui_elements(
    window_title: Optional[str] = None,
    mapping: Optional[ScreenMapping] = None,
    max_elements: int = 60,
) -> Dict[str, Any]:
    _require_display()
    if IS_WINDOWS:
        _init_win_dpi()
        target_hwnd = 0
        target_title = ""
        if window_title:
            try:
                fw = _find_window(window_title)
                target_hwnd = int(fw.get("id") or 0)
                target_title = str(fw.get("title") or "")
            except Exception:
                target_hwnd = 0
        if not target_hwnd:
            target_hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
            if target_hwnd:
                tlen = ctypes.windll.user32.GetWindowTextLengthW(target_hwnd)
                tbuf = ctypes.create_unicode_buffer(max(1, tlen + 1))
                ctypes.windll.user32.GetWindowTextW(target_hwnd, tbuf, tlen + 1)
                target_title = tbuf.value.strip()

        elements: List[Dict[str, Any]] = []
        note = ""
        try:
            info = _run_ps_helper(
                "InspectUI",
                WindowTitle=window_title or "",
                Hwnd=target_hwnd,
                MaxElements=int(max_elements),
            )
            elements = info.get("elements") or []
            target_title = info.get("window_title") or target_title
        except Exception as ps_err:
            # Graceful AMSI/policy-safe fallback via Win32 EnumChildWindows
            elements = _win_inspect_children_ctypes(target_hwnd, max_elements=int(max_elements))
            note = f"UI Automation 不可用，已改用原生 Win32 控件樹 fallback（{str(ps_err)[:120]}）。"

        if mapping:
            for el in elements:
                if "center_x" in el and "center_y" in el:
                    ix, iy = map_from_physical(int(el["center_x"]), int(el["center_y"]), mapping)
                    el["image_x"] = ix
                    el["image_y"] = iy
        res: Dict[str, Any] = {"window_title": target_title, "elements": elements}
        if note:
            res["note"] = note
        return res
    if IS_MAC:
        script = (
            'tell application "System Events" to tell (first process whose frontmost is true) '
            'to get {name, role, position, size} of every UI element of front window'
        )
        try:
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
            return {"window_title": window_title or "Front Window", "raw": res.stdout.strip()[:4000], "elements": []}
        except Exception as e:
            return {"window_title": "", "elements": [], "note": str(e)}
    return {"window_title": "", "elements": [], "note": "Linux UI element tree inspection not available natively; use screen_capture."}


# ---------------------------------------------------------------------------
# App / URL / File Launching & Clipboard
# ---------------------------------------------------------------------------

_WIN_APP_ALIASES: Dict[str, str] = {
    "notepad": "notepad.exe",
    "calc": "calc.exe",
    "calculator": "calc.exe",
    "mspaint": "mspaint.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "powershell": "powershell.exe",
    "pwsh": "pwsh.exe",
    "wt": "wt.exe",
    "terminal": "wt.exe",
    "chrome": "chrome",
    "edge": "msedge",
    "msedge": "msedge",
    "code": "code",
    "vscode": "code",
    "taskmgr": "taskmgr.exe",
    "settings": "ms-settings:",
}


def open_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean.startswith(("http://", "https://")):
        raise ComputerControlError("網址必須以 http:// 或 https:// 開頭。")
    ok = webbrowser.open(clean, new=2)
    if not ok and IS_WINDOWS:
        os.startfile(clean)  # type: ignore[attr-defined]
    return clean


def launch_app(target: str, args: Optional[List[str]] = None) -> str:
    clean = (target or "").strip()
    if not clean:
        raise ComputerControlError("未指定應用程式名稱或路徑。")

    arg_list = [str(a) for a in (args or [])]
    if IS_WINDOWS:
        mapped = _WIN_APP_ALIASES.get(clean.lower(), clean)
        if mapped.endswith(":") and not arg_list:
            os.startfile(mapped)  # type: ignore[attr-defined]
            return mapped
        exe = shutil.which(mapped) or mapped
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            subprocess.Popen([exe, *arg_list], creationflags=flags, close_fds=True)
        except OSError:
            if not arg_list:
                os.startfile(mapped)  # type: ignore[attr-defined]
            else:
                raise
        return mapped

    if IS_MAC:
        subprocess.Popen(["open", "-a", clean, *arg_list], start_new_session=True)
        return clean

    exe = shutil.which(clean) or clean
    subprocess.Popen([exe, *arg_list], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return exe


def open_file(path: str) -> str:
    p = Path(os.path.expanduser(path)).resolve()
    if not p.exists():
        raise ComputerControlError(f"找不到檔案或目錄: '{p}'")
    if IS_WINDOWS:
        os.startfile(str(p))  # type: ignore[attr-defined]
    elif IS_MAC:
        subprocess.Popen(["open", str(p)], start_new_session=True)
    else:
        subprocess.Popen(["xdg-open", str(p)], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return str(p)


def clipboard_read() -> str:
    if IS_WINDOWS:
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            if user32.OpenClipboard(None):
                try:
                    handle = user32.GetClipboardData(13)  # CF_UNICODETEXT
                    if handle:
                        ptr = kernel32.GlobalLock(handle)
                        if ptr:
                            try:
                                return ctypes.wstring_at(ptr)
                            finally:
                                kernel32.GlobalUnlock(handle)
                    return ""
                finally:
                    user32.CloseClipboard()
        except Exception:
            pass
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
            capture_output=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.stdout.decode("utf-8", errors="replace")

    if IS_MAC:
        res = subprocess.run(["pbpaste"], capture_output=True, timeout=5)
        return res.stdout.decode("utf-8", errors="replace")

    for cmd in (["wl-paste", "-n"], ["xclip", "-o", "-selection", "clipboard"], ["xsel", "-ob"]):
        if shutil.which(cmd[0]):
            res = subprocess.run(cmd, capture_output=True, timeout=5)
            if res.returncode == 0:
                return res.stdout.decode("utf-8", errors="replace")
    raise ComputerControlError("找不到剪貼簿讀取工具（wl-paste / xclip / xsel）。")


def clipboard_write(text: str) -> None:
    if IS_WINDOWS:
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            data = (text or "").encode("utf-16-le") + b"\x00\x00"
            h_mem = kernel32.GlobalAlloc(0x0042, len(data))  # GHND
            if h_mem:
                ptr = kernel32.GlobalLock(h_mem)
                if ptr:
                    ctypes.memmove(ptr, data, len(data))
                    kernel32.GlobalUnlock(h_mem)
                    if user32.OpenClipboard(None):
                        try:
                            user32.EmptyClipboard()
                            user32.SetClipboardData(13, h_mem)
                            return
                        finally:
                            user32.CloseClipboard()
                kernel32.GlobalFree(h_mem)
        except Exception:
            pass
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", "$input | Set-Clipboard"],
            input=(text or "").encode("utf-8"), timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return

    if IS_MAC:
        subprocess.run(["pbcopy"], input=(text or "").encode("utf-8"), check=True, timeout=5)
        return

    for cmd in (["wl-copy"], ["xclip", "-i", "-selection", "clipboard"], ["xsel", "-ib"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, input=(text or "").encode("utf-8"), check=True, timeout=5)
            return
    raise ComputerControlError("找不到剪貼簿寫入工具（wl-copy / xclip / xsel）。")


# ---------------------------------------------------------------------------
# System Status & Controls
# ---------------------------------------------------------------------------

def get_system_status() -> Dict[str, Any]:
    cpu_pct = psutil.cpu_percent(interval=0.15)
    mem = psutil.virtual_memory()
    uptime_s = int(max(0, time.time() - psutil.boot_time()))
    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            disks.append({
                "mount": part.mountpoint,
                "fstype": part.fstype,
                "total_gb": round(usage.total / (1024 ** 3), 2),
                "free_gb": round(usage.free / (1024 ** 3), 2),
                "percent": usage.percent,
            })
        except Exception:
            continue

    battery = None
    try:
        bat = psutil.sensors_battery()
        if bat is not None:
            battery = {
                "percent": round(bat.percent, 1),
                "plugged": bool(bat.power_plugged),
                "secs_left": bat.secsleft if bat.secsleft >= 0 else None,
            }
    except Exception:
        pass

    disp = has_display()
    return {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "hostname": socket.gethostname(),
        "username": getpass.getuser(),
        "uptime_hours": round(uptime_s / 3600.0, 2),
        "cpu_percent": cpu_pct,
        "cpu_cores_logical": psutil.cpu_count(logical=True),
        "memory_used_gb": round(mem.used / (1024 ** 3), 2),
        "memory_total_gb": round(mem.total / (1024 ** 3), 2),
        "memory_percent": mem.percent,
        "battery": battery,
        "disks": disks,
        "display_available": disp,
        "monitors": get_monitors() if disp else [],
        "active_window": get_active_window() if disp else None,
    }


def control_volume(action: str, level: Optional[int] = None) -> Dict[str, Any]:
    act = action.lower().strip()
    if IS_WINDOWS:
        winmm = ctypes.windll.winmm
        if act == "get":
            vol = ctypes.c_ulong(0)
            rc = winmm.waveOutGetVolume(0, ctypes.byref(vol))
            if rc != 0:
                raise ComputerControlError(f"waveOutGetVolume 失敗 (code={rc})")
            raw_left = vol.value & 0xFFFF
            pct = int(round((raw_left / 65535.0) * 100.0))
            return {"level": pct, "muted": raw_left == 0}
        if act == "set":
            lvl = max(0, min(100, int(50 if level is None else level)))
            ch = int(round((lvl / 100.0) * 65535.0)) & 0xFFFF
            packed = (ch << 16) | ch
            rc = winmm.waveOutSetVolume(0, ctypes.c_ulong(packed))
            if rc != 0:
                raise ComputerControlError(f"waveOutSetVolume 失敗 (code={rc})")
            return {"level": lvl, "ok": True}
        if act == "up":
            keyboard_press("volumeup", failsafe=False)
            return {"action": "up", "ok": True}
        if act == "down":
            keyboard_press("volumedown", failsafe=False)
            return {"action": "down", "ok": True}
        if act == "mute":
            keyboard_press("volumemute", failsafe=False)
            return {"action": "mute", "ok": True}
    elif IS_MAC:
        if act == "get":
            res = subprocess.run(["osascript", "-e", "output volume of (get volume settings)"], capture_output=True, text=True, timeout=5)
            return {"level": int(res.stdout.strip() or 0)}
        if act == "set":
            lvl = max(0, min(100, int(50 if level is None else level)))
            subprocess.run(["osascript", "-e", f"set volume output volume {lvl}"], check=True, timeout=5)
            return {"level": lvl}
        if act == "mute":
            subprocess.run(["osascript", "-e", "set volume with output muted"], check=True, timeout=5)
            return {"muted": True}
    elif IS_LINUX and shutil.which("pactl"):
        if act == "set":
            lvl = max(0, min(100, int(50 if level is None else level)))
            subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{lvl}%"], check=True, timeout=5)
            return {"level": lvl}
        if act == "up":
            subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+5%"], check=True, timeout=5)
            return {"action": "up"}
        if act == "down":
            subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-5%"], check=True, timeout=5)
            return {"action": "down"}
        if act == "mute":
            subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"], check=True, timeout=5)
            return {"action": "mute"}
    raise ComputerControlError(f"此平台或不支援的音量操作: {action}")


def control_media(action: str) -> Dict[str, Any]:
    act = action.lower().strip()
    if IS_WINDOWS:
        key_map = {
            "play_pause": "mediaplaypause",
            "next": "medianext",
            "prev": "mediaprev",
            "stop": "mediastop",
        }
        k = key_map.get(act)
        if not k:
            raise ComputerControlError(f"未知媒體控制動作: {action}")
        keyboard_press(k, failsafe=False)
        return {"action": act, "ok": True}
    if IS_LINUX and shutil.which("playerctl"):
        cmd_map = {"play_pause": "play-pause", "next": "next", "prev": "previous", "stop": "stop"}
        sub = cmd_map.get(act)
        if sub:
            subprocess.run(["playerctl", sub], check=True, timeout=5)
            return {"action": act, "ok": True}
    raise ComputerControlError(f"此平台暫不支援媒體鍵控制: {action}")


def send_notification(title: str, message: str) -> Dict[str, Any]:
    if IS_WINDOWS:
        try:
            from backend.app.computer.overlay import overlay_manager
            if overlay_manager.show_toast(title or "Aether AI Studio", message or ""):
                return {"ok": True, "backend": "overlay_toast"}
        except Exception:
            pass
        return {"ok": True, "backend": "noop", "note": f"{title or 'Aether AI Studio'}: {message or ''}"}
    if IS_MAC:
        t_esc = (title or "Aether AI Studio").replace('"', '\\"')
        m_esc = (message or "").replace('"', '\\"')
        subprocess.run(["osascript", "-e", f'display notification "{m_esc}" with title "{t_esc}"'], check=True, timeout=5)
        return {"ok": True}
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", title or "Aether AI Studio", message or ""], check=True, timeout=5)
        return {"ok": True}
    raise ComputerControlError("找不到桌面通知工具（notify-send）。")


def lock_screen() -> Dict[str, Any]:
    if IS_WINDOWS:
        if not ctypes.windll.user32.LockWorkStation():
            raise ComputerControlError("LockWorkStation 呼叫失敗。")
        return {"locked": True}
    if IS_MAC:
        subprocess.run(["pmset", "displaysleepnow"], check=True, timeout=5)
        return {"locked": True}
    if shutil.which("loginctl"):
        subprocess.run(["loginctl", "lock-session"], check=True, timeout=5)
        return {"locked": True}
    raise ComputerControlError("找不到螢幕鎖定命令。")


# ---------------------------------------------------------------------------
# Environment Diagnostics & One-Click Auto-Repair
# ---------------------------------------------------------------------------

def diagnose_environment() -> Dict[str, Any]:
    """Run structured health checks across display, capture backends, overlay, and config."""
    from backend.app.computer.config import get_computer_config

    cfg = get_computer_config()
    disp = has_display()
    has_mss = _installed_pkg("mss")
    has_pil = _installed_pkg("PIL")
    has_tk = _installed_pkg("tkinter")
    checks: List[Dict[str, Any]] = []

    checks.append({
        "id": "master_enabled",
        "label": "電腦操控總開關",
        "status": "ok" if cfg.get("enabled", True) else "warn",
        "detail": "已啟用" if cfg.get("enabled", True) else "目前在設定中處於停用狀態，一鍵修復可重新開啟。",
        "fixable": not bool(cfg.get("enabled", True)),
    })

    checks.append({
        "id": "display",
        "label": "圖形顯示器連線",
        "status": "ok" if disp else "error",
        "detail": (
            f"已偵測到 {len(get_monitors())} 個顯示器"
            if disp
            else "未偵測到可用圖形顯示器（headless 環境）。CLI / 檔案 / 程序工具仍可正常運作。"
        ),
        "fixable": False,
    })

    if IS_WINDOWS:
        cap_detail = (
            "mss + Pillow 高速截圖已就緒（零 PowerShell / 零 AMSI 攔截）"
            if (has_mss and has_pil)
            else "已內建純 Python Win32 GDI 備援截圖（無 AMSI 問題）；建議一鍵安裝 mss + Pillow 提升效能與畫質。"
        )
        checks.append({
            "id": "capture_backend",
            "label": "桌面擷取引擎 (Windows)",
            "status": "ok" if (has_mss and has_pil) else ("warn" if disp else "ok"),
            "detail": cap_detail,
            "fixable": not (has_mss and has_pil),
        })
    elif IS_MAC:
        has_sc = bool(shutil.which("screencapture"))
        checks.append({
            "id": "capture_backend",
            "label": "桌面擷取引擎 (macOS)",
            "status": "ok" if (has_mss and has_pil) or has_sc else "error",
            "detail": "mss + Pillow 已就緒" if (has_mss and has_pil) else ("screencapture 可用" if has_sc else "缺少截圖工具"),
            "fixable": not (has_mss and has_pil),
        })
    else:
        has_linux_cap = bool((has_mss and has_pil) or shutil.which("scrot") or shutil.which("grim"))
        checks.append({
            "id": "capture_backend",
            "label": "桌面擷取引擎 (Linux)",
            "status": "ok" if has_linux_cap else ("warn" if disp else "ok"),
            "detail": (
                "mss + Pillow / scrot / grim 已就緒"
                if has_linux_cap
                else "建議安裝 mss + Pillow 或 scrot / grim。"
            ),
            "fixable": not (has_mss and has_pil),
        })

    checks.append({
        "id": "overlay_tk",
        "label": "原生協作游標與懸浮確認列 (Tkinter)",
        "status": "ok" if (has_tk and disp) else ("warn" if disp else "ok"),
        "detail": (
            "原生 Tkinter 透明覆蓋層可用（支援全螢幕光暈、獨立虛擬滑鼠、免關視窗懸浮確認列）"
            if (has_tk and disp)
            else ("缺少 Tkinter，仍可使用網頁端即時監看與動畫" if disp else "無頭環境不啟用桌面覆蓋層")
        ),
        "fixable": False,
    })

    if IS_WINDOWS:
        checks.append({
            "id": "amsi_safe",
            "label": "Windows Defender AMSI 相容性",
            "status": "ok",
            "detail": "已移除所有 PowerShell C# Add-Type/PInvoke/ComImport，截圖與鍵鼠全改由原生 Win32/GDI 執行。",
            "fixable": False,
        })

    can_auto_repair = any(c.get("fixable") for c in checks)
    has_error = any(c.get("status") == "error" for c in checks)
    has_warn = any(c.get("status") == "warn" for c in checks)
    overall_ok = (not has_error) and (not has_warn)

    if overall_ok:
        summary = "所有電腦操控元件狀態正常，可直接開始使用。"
    elif has_error and not disp:
        summary = "未偵測到圖形顯示器（headless 環境）；系統指令、檔案管理與程序監控仍可用。"
    elif can_auto_repair:
        summary = "偵測到可自動修復或最佳化的項目，點擊「一鍵修復」即可自動處理。"
    else:
        summary = "部分元件處於降級模式，但核心功能仍可運作。"

    return {
        "ok": overall_ok,
        "display_available": disp,
        "os": platform.system(),
        "checks": checks,
        "can_auto_repair": can_auto_repair,
        "summary": summary,
    }


def repair_environment(is_local: bool = True) -> Dict[str, Any]:
    """Perform safe one-click repair: re-enable config if local, install mss+Pillow, and verify capture."""
    from backend.app.computer.config import get_computer_config, save_computer_config

    steps: List[Dict[str, Any]] = []
    fixed = False
    cfg = get_computer_config()

    # 1. Re-enable master toggle if local and currently disabled
    if is_local and not cfg.get("enabled", True):
        try:
            save_computer_config({"enabled": True}, is_local=True)
            cfg = get_computer_config()
            fixed = True
            steps.append({"step": "enable_master", "ok": True, "detail": "已重新啟用電腦全域操控開關。"})
        except Exception as e:
            steps.append({"step": "enable_master", "ok": False, "detail": f"重新啟用失敗：{e}"})

    # 2. Install mss + Pillow if missing
    missing_pkgs: List[str] = []
    if not _installed_pkg("mss"):
        missing_pkgs.append("mss>=9.0.1")
    if not _installed_pkg("PIL"):
        missing_pkgs.append("Pillow>=10.0.0")

    if missing_pkgs:
        site_pkgs = Path(__file__).resolve().parents[2] / "site-packages"
        install_cmd = [sys.executable, "-m", "pip", "install", "--quiet"]
        if site_pkgs.is_dir():
            install_cmd.extend(["--target", str(site_pkgs)])
        install_cmd.extend(missing_pkgs)
        try:
            res = subprocess.run(
                install_cmd,
                capture_output=True,
                timeout=90,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0,
            )
            if res.returncode != 0 and not site_pkgs.is_dir():
                res = subprocess.run(
                    [sys.executable, "-m", "pip", "install", "--quiet", "--user", *missing_pkgs],
                    capture_output=True,
                    timeout=90,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0,
                )
            importlib.invalidate_caches()
            if site_pkgs.is_dir() and str(site_pkgs) not in sys.path:
                sys.path.insert(0, str(site_pkgs))
            if res.returncode == 0:
                fixed = True
                steps.append({
                    "step": "install_deps",
                    "ok": True,
                    "detail": f"已成功安裝加速套件：{', '.join(missing_pkgs)}。",
                })
            else:
                err_txt = _decode(res.stderr).strip() or _decode(res.stdout).strip()
                steps.append({
                    "step": "install_deps",
                    "ok": False,
                    "detail": (
                        f"自動安裝 {', '.join(missing_pkgs)} 失敗（仍可使用純 Python Win32 GDI 備援）："
                        f"{err_txt[:180]}"
                    ),
                })
        except Exception as e:
            steps.append({
                "step": "install_deps",
                "ok": False,
                "detail": f"自動安裝時發生例外（仍可使用備援引擎）：{e}",
            })
    else:
        steps.append({"step": "install_deps", "ok": True, "detail": "mss 與 Pillow 已安裝，無需重複安裝。"})

    # 3. Verify live screen capture if display is available
    preview: Optional[Dict[str, Any]] = None
    disp = has_display()
    if disp:
        try:
            shot = capture_screen(
                session_id="preview",
                monitor=0,
                max_width=int(cfg.get("screenshot_max_width", 1280)),
                grid=bool(cfg.get("show_coordinate_grid", True)),
            )
            aw = get_active_window()
            preview = {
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
            fixed = True
            steps.append({
                "step": "verify_capture",
                "ok": True,
                "detail": f"桌面截圖驗證成功（{shot['screen_width']}x{shot['screen_height']}，引擎：{shot.get('capture_backend', 'native')}）。",
            })
        except Exception as e:
            steps.append({"step": "verify_capture", "ok": False, "detail": f"截圖驗證失敗：{e}"})
    else:
        steps.append({
            "step": "verify_capture",
            "ok": False,
            "detail": "目前環境無圖形顯示器（headless 模式），跳過桌面截圖驗證。",
        })

    diagnosis = diagnose_environment()
    success = bool(preview and preview.get("success")) or (not disp and all(s["ok"] for s in steps if s["step"] != "verify_capture"))
    return {
        "success": success,
        "fixed": fixed,
        "steps": steps,
        "diagnosis": diagnosis,
        "capabilities": get_capabilities(),
        "preview": preview,
    }
