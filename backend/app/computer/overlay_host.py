"""Standalone native Tkinter overlay host for Aether Computer Control.

Provides zero-AMSI, zero-third-party-dependency desktop collaboration visuals:
- Fullscreen click-through animated glowing border & corner HUD brackets
- Independent smooth-gliding Agent virtual cursor ("✦ Aether") with trails & click ripples
- Floating keystroke badge and on-screen target crosshair for pending approvals
- Top-center active collaboration pill with clickable Emergency Stop
- Bottom-center floating approval HUD (Approve / Reject / E-Stop) that never steals focus
  or closes Aether's main window
"""
import ctypes
import json
import math
import platform
import queue
import sys
import threading
import time
import tkinter as tk
from typing import Any, Dict, List, Optional, Tuple

IS_WINDOWS = platform.system() == "Windows"
CHROMA_BG = "#010203"

# Win32 constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1


def _init_dpi() -> None:
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _get_virtual_bounds(root: tk.Tk) -> Tuple[int, int, int, int]:
    if IS_WINDOWS:
        try:
            u = ctypes.windll.user32
            vx = int(u.GetSystemMetrics(76))
            vy = int(u.GetSystemMetrics(77))
            vw = int(u.GetSystemMetrics(78))
            vh = int(u.GetSystemMetrics(79))
            if vw > 0 and vh > 0:
                return vx, vy, vw, vh
        except Exception:
            pass
    return 0, 0, max(1, int(root.winfo_screenwidth())), max(1, int(root.winfo_screenheight()))


def _top_hwnd(win: tk.Misc) -> int:
    wid = int(win.winfo_id())
    if IS_WINDOWS:
        try:
            parent = int(ctypes.windll.user32.GetParent(wid))
            if parent:
                return parent
        except Exception:
            pass
    return wid


def _apply_win_styles(win: tk.Toplevel, click_through: bool) -> None:
    if not IS_WINDOWS:
        return
    try:
        win.update_idletasks()
        hwnd = _top_hwnd(win)
        u = ctypes.windll.user32
        ex = int(u.GetWindowLongW(hwnd, GWL_EXSTYLE))
        flags = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        if click_through:
            flags |= WS_EX_LAYERED | WS_EX_TRANSPARENT
        u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | flags)
        u.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
        try:
            u.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
        except Exception:
            pass
    except Exception:
        pass


def _emit(event: Dict[str, Any]) -> None:
    try:
        sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def _ease_out_cubic(t: float) -> float:
    return 1.0 - pow(max(0.0, 1.0 - t), 3)


def _lerp_hex(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> str:
    t = max(0.0, min(1.0, t))
    r = int(round(c1[0] + (c2[0] - c1[0]) * t))
    g = int(round(c1[1] + (c2[1] - c1[1]) * t))
    b = int(round(c1[2] + (c2[2] - c1[2]) * t))
    return f"#{r:02x}{g:02x}{b:02x}"


class OverlayApp:
    def __init__(self) -> None:
        _init_dpi()
        self.root = tk.Tk()
        self.root.withdraw()
        self.vx, self.vy, self.vw, self.vh = _get_virtual_bounds(self.root)
        self.cmd_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()

        # State
        self.active = False
        self.mode = "confirm"
        self.status_text = ""
        self.flash_kind: Optional[str] = None
        self.flash_until = 0.0
        self.phase = 0.0
        self.running = True

        # Virtual Agent cursor state
        cx0 = self.vw // 2
        cy0 = self.vh // 2
        self.cur_visible = False
        self.cur_x = float(cx0)
        self.cur_y = float(cy0)
        self.cur_start_x = float(cx0)
        self.cur_start_y = float(cy0)
        self.cur_target_x = float(cx0)
        self.cur_target_y = float(cy0)
        self.cur_move_start = 0.0
        self.cur_move_dur = 0.22
        self.cur_label = ""
        self.trails: List[Tuple[float, float, float]] = []
        self.ripples: List[Dict[str, Any]] = []
        self.drag_anim: Optional[Dict[str, Any]] = None
        self.badge_text = ""
        self.badge_until = 0.0

        # Approval state
        self.approval: Optional[Dict[str, Any]] = None

        # Toast state
        self.toast_until = 0.0
        self.toast_text = ""

        # Build windows
        self._build_canvas_window()
        self._build_pill_window()
        self._build_approval_window()

        self._reader = threading.Thread(target=self._stdin_loop, daemon=True)
        self._reader.start()

        self.root.after(20, self._tick)

    def _to_canvas(self, px: float, py: float) -> Tuple[float, float]:
        return float(px) - self.vx, float(py) - self.vy

    def _build_canvas_window(self) -> None:
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.geometry(f"{self.vw}x{self.vh}+{self.vx}+{self.vy}")
        win.configure(bg=CHROMA_BG)
        win.attributes("-topmost", True)
        if IS_WINDOWS:
            win.attributes("-transparentcolor", CHROMA_BG)
        else:
            win.attributes("-alpha", 0.0)
        self.canvas = tk.Canvas(
            win,
            width=self.vw,
            height=self.vh,
            bg=CHROMA_BG,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)
        win.withdraw()
        self.canvas_win = win

    def _build_pill_window(self) -> None:
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.configure(bg="#111115")
        win.attributes("-topmost", True)
        frame = tk.Frame(win, bg="#111115", highlightbackground="#7c3aed", highlightthickness=1, padx=12, pady=6)
        frame.pack(fill="both", expand=True)
        self.pill_dot = tk.Label(frame, text="✦", fg="#22d3ee", bg="#111115", font=("Segoe UI", 10, "bold"))
        self.pill_dot.pack(side="left", padx=(0, 6))
        self.pill_label = tk.Label(frame, text="Aether 協作操控中", fg="#f4f4f5", bg="#111115", font=("Segoe UI", 9, "bold"))
        self.pill_label.pack(side="left", padx=(0, 10))
        self.pill_stop_btn = tk.Button(
            frame,
            text="■ 緊急停止",
            command=lambda: _emit({"event": "emergency_stop"}),
            bg="#4c0519",
            fg="#fda4af",
            activebackground="#881337",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=9,
            pady=2,
            cursor="hand2",
            font=("Segoe UI", 8, "bold"),
        )
        self.pill_stop_btn.pack(side="left")
        win.withdraw()
        self.pill_win = win
        self.pill_frame = frame

    def _build_approval_window(self) -> None:
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.configure(bg="#0d0d12")
        win.attributes("-topmost", True)
        frame = tk.Frame(win, bg="#0d0d12", highlightbackground="#f59e0b", highlightthickness=2, padx=16, pady=12)
        frame.pack(fill="both", expand=True)

        self.app_risk_lbl = tk.Label(
            frame,
            text="⚠ 高風險操作警告：請確認後再允許執行",
            fg="#fecdd3",
            bg="#4c0519",
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=3,
            anchor="w",
        )
        self.app_title_lbl = tk.Label(
            frame,
            text="Aether 請求確認操作",
            fg="#fde68a",
            bg="#0d0d12",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self.app_title_lbl.pack(fill="x", pady=(0, 4))

        self.app_summary_lbl = tk.Label(
            frame,
            text="",
            fg="#e4e4e7",
            bg="#18181f",
            font=("Consolas", 9),
            justify="left",
            wraplength=460,
            anchor="w",
            padx=10,
            pady=7,
        )
        self.app_summary_lbl.pack(fill="x", pady=(0, 6))

        hint_lbl = tk.Label(
            frame,
            text="主視窗不會被關閉，可在此直接核准或拒絕（不搶焦點）",
            fg="#a1a1aa",
            bg="#0d0d12",
            font=("Segoe UI", 8),
            anchor="w",
        )
        hint_lbl.pack(fill="x", pady=(0, 8))

        btn_row = tk.Frame(frame, bg="#0d0d12")
        btn_row.pack(fill="x")

        tk.Button(
            btn_row,
            text="✓ 允許執行",
            command=self._on_approve_yes,
            bg="#065f46",
            fg="#d1fae5",
            activebackground="#047857",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=14,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            btn_row,
            text="✕ 拒絕",
            command=self._on_approve_no,
            bg="#27272a",
            fg="#e4e4e7",
            activebackground="#3f3f46",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=14,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            btn_row,
            text="■ 急停全部",
            command=lambda: _emit({"event": "emergency_stop"}),
            bg="#4c0519",
            fg="#fda4af",
            activebackground="#881337",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=12,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right")

        win.withdraw()
        self.approval_win = win
        self.approval_frame = frame

    def _on_approve_yes(self) -> None:
        if not self.approval:
            return
        rid = self.approval.get("request_id")
        self.approval = None
        self.approval_win.withdraw()
        _emit({"event": "approve", "request_id": rid, "approved": True})

    def _on_approve_no(self) -> None:
        if not self.approval:
            return
        rid = self.approval.get("request_id")
        self.approval = None
        self.approval_win.withdraw()
        _emit({"event": "approve", "request_id": rid, "approved": False, "feedback": "rejected from desktop HUD"})

    def _position_pill(self) -> None:
        self.pill_win.update_idletasks()
        pw = max(220, self.pill_win.winfo_reqwidth())
        ph = max(32, self.pill_win.winfo_reqheight())
        x = self.vx + (self.vw - pw) // 2
        y = self.vy + 14
        self.pill_win.geometry(f"{pw}x{ph}+{x}+{y}")

    def _position_approval(self) -> None:
        self.approval_win.update_idletasks()
        aw = max(420, min(540, self.approval_win.winfo_reqwidth()))
        ah = max(130, self.approval_win.winfo_reqheight())
        x = self.vx + (self.vw - aw) // 2
        y = self.vy + self.vh - ah - 68
        self.approval_win.geometry(f"{aw}x{ah}+{x}+{y}")

    def _show_canvas(self) -> None:
        if self.canvas_win.state() != "normal":
            self.canvas_win.deiconify()
            _apply_win_styles(self.canvas_win, click_through=True)

    def _show_pill(self, text: str, border_hex: str = "#7c3aed") -> None:
        self.pill_label.configure(text=text[:72])
        self.pill_frame.configure(highlightbackground=border_hex)
        self._position_pill()
        if self.pill_win.state() != "normal":
            self.pill_win.deiconify()
            _apply_win_styles(self.pill_win, click_through=False)

    def _stdin_loop(self) -> None:
        while True:
            line = sys.stdin.readline()
            if not line:
                self.cmd_q.put({"cmd": "quit"})
                break
            raw = line.strip()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
                if isinstance(msg, dict):
                    self.cmd_q.put(msg)
            except Exception:
                continue

    def _handle_cmd(self, msg: Dict[str, Any]) -> None:
        cmd = msg.get("cmd")
        now = time.time()

        if cmd == "quit":
            self.running = False
            self.root.quit()
            return

        if cmd == "set_active":
            self.active = bool(msg.get("active"))
            self.mode = str(msg.get("mode") or "confirm")
            self.status_text = str(msg.get("status") or "")
            if self.active:
                self._show_canvas()
                label = f"Aether 協作操控中  ·  {self.status_text}" if self.status_text else "Aether 協作操控中"
                self._show_pill(label, border_hex="#f59e0b" if self.approval else "#7c3aed")
            else:
                self.cur_visible = False
                self.approval = None
                self.drag_anim = None
                self.ripples.clear()
                self.trails.clear()
                self.canvas.delete("all")
                self.canvas_win.withdraw()
                self.approval_win.withdraw()
                if now >= self.toast_until:
                    self.pill_win.withdraw()
            return

        if cmd == "set_status":
            self.status_text = str(msg.get("status") or "")
            flash = msg.get("flash")
            if flash:
                self.flash_kind = str(flash)
                self.flash_until = now + 0.55
            if self.active:
                label = f"Aether 協作操控中  ·  {self.status_text}" if self.status_text else "Aether 協作操控中"
                self._show_pill(label, border_hex="#22d3ee" if flash == "scan" else ("#f59e0b" if self.approval else "#7c3aed"))
            return

        if cmd == "cursor_move":
            tx, ty = self._to_canvas(msg.get("x", 0), msg.get("y", 0))
            self.cur_visible = True
            self.cur_start_x, self.cur_start_y = self.cur_x, self.cur_y
            self.cur_target_x, self.cur_target_y = tx, ty
            self.cur_move_start = now
            self.cur_move_dur = 0.22
            self.cur_label = str(msg.get("label") or "")
            self._show_canvas()
            return

        if cmd == "cursor_click":
            tx, ty = self._to_canvas(msg.get("x", 0), msg.get("y", 0))
            btn = str(msg.get("button") or "left").lower()
            clicks = int(msg.get("clicks") or 1)
            self.cur_visible = True
            self.cur_start_x, self.cur_start_y = self.cur_x, self.cur_y
            self.cur_target_x, self.cur_target_y = tx, ty
            self.cur_move_start = now
            self.cur_move_dur = 0.16
            self.cur_label = "右鍵" if btn == "right" else ("雙擊" if clicks >= 2 else "點擊")
            color = "#f59e0b" if btn == "right" else "#22d3ee"
            self.ripples.append({"x": tx, "y": ty, "start": now, "dur": 0.58, "color": color})
            if clicks >= 2:
                self.ripples.append({"x": tx, "y": ty, "start": now + 0.14, "dur": 0.58, "color": "#a78bfa"})
            self._show_canvas()
            return

        if cmd == "cursor_drag":
            x1, y1 = self._to_canvas(msg.get("x1", 0), msg.get("y1", 0))
            x2, y2 = self._to_canvas(msg.get("x2", 0), msg.get("y2", 0))
            self.cur_visible = True
            self.cur_start_x, self.cur_start_y = x1, y1
            self.cur_x, self.cur_y = x1, y1
            self.cur_target_x, self.cur_target_y = x2, y2
            self.cur_move_start = now
            self.cur_move_dur = 0.36
            self.cur_label = "拖曳中"
            self.drag_anim = {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "until": now + 0.95}
            self.ripples.append({"x": x1, "y": y1, "start": now, "dur": 0.45, "color": "#22d3ee"})
            self._show_canvas()
            return

        if cmd == "key_badge":
            self.badge_text = str(msg.get("text") or "")[:48]
            self.badge_until = now + 1.5
            self._show_canvas()
            return

        if cmd == "approval_show":
            self.approval = {
                "request_id": msg.get("request_id"),
                "title": str(msg.get("title") or "Aether 請求確認操作"),
                "summary": str(msg.get("summary") or ""),
                "high_risk": bool(msg.get("high_risk")),
                "x": self._to_canvas(msg["x"], msg["y"])[0] if msg.get("x") is not None and msg.get("y") is not None else None,
                "y": self._to_canvas(msg["x"], msg["y"])[1] if msg.get("x") is not None and msg.get("y") is not None else None,
                "to_x": self._to_canvas(msg["to_x"], msg["to_y"])[0] if msg.get("to_x") is not None and msg.get("to_y") is not None else None,
                "to_y": self._to_canvas(msg["to_x"], msg["to_y"])[1] if msg.get("to_x") is not None and msg.get("to_y") is not None else None,
            }
            if self.approval["high_risk"]:
                self.app_risk_lbl.pack(fill="x", pady=(0, 6), before=self.app_title_lbl)
                self.approval_frame.configure(highlightbackground="#f43f5e")
            else:
                self.app_risk_lbl.pack_forget()
                self.approval_frame.configure(highlightbackground="#f59e0b")

            self.app_title_lbl.configure(text=self.approval["title"])
            self.app_summary_lbl.configure(text=self.approval["summary"][:280])
            self._position_approval()
            self.approval_win.deiconify()
            _apply_win_styles(self.approval_win, click_through=False)
            self._show_canvas()
            if self.active:
                self._show_pill("等待你的確認（主視窗維持開啟）", border_hex="#f59e0b")
            return

        if cmd == "approval_hide":
            rid = msg.get("request_id")
            if self.approval and (rid is None or self.approval.get("request_id") == rid):
                self.approval = None
                self.approval_win.withdraw()
                if self.active:
                    label = f"Aether 協作操控中  ·  {self.status_text}" if self.status_text else "Aether 協作操控中"
                    self._show_pill(label, border_hex="#7c3aed")
            return

        if cmd == "toast":
            title = str(msg.get("title") or "Aether AI Studio")
            body = str(msg.get("message") or "")
            self.toast_text = f"{title}：{body}" if body else title
            self.toast_until = now + 3.2
            self._show_pill(self.toast_text, border_hex="#22d3ee")
            return

    def _draw_frame(self, now: float) -> None:
        c = self.canvas
        c.delete("all")
        w, h = self.vw, self.vh

        # Animate virtual cursor position
        if self.cur_visible:
            t = (now - self.cur_move_start) / max(0.05, self.cur_move_dur)
            if t < 1.0:
                et = _ease_out_cubic(t)
                self.cur_x = self.cur_start_x + (self.cur_target_x - self.cur_start_x) * et
                self.cur_y = self.cur_start_y + (self.cur_target_y - self.cur_start_y) * et
                self.trails.append((self.cur_x, self.cur_y, now))
            else:
                self.cur_x = self.cur_target_x
                self.cur_y = self.cur_target_y

        # Full-screen glowing border & corner HUD brackets
        if self.active or self.approval:
            pulse = 0.5 + 0.5 * math.sin(self.phase)
            if self.approval:
                outer = _lerp_hex((180, 83, 9), (251, 191, 36), pulse)
                inner = "#fde68a"
            elif self.flash_kind == "scan" and now < self.flash_until:
                outer = "#22d3ee"
                inner = "#a5f3fc"
            else:
                outer = _lerp_hex((109, 40, 217), (34, 211, 238), pulse)
                inner = _lerp_hex((139, 92, 246), (52, 211, 153), pulse)

            c.create_rectangle(2, 2, w - 3, h - 3, outline=outer, width=6)
            c.create_rectangle(5, 5, w - 6, h - 6, outline=inner, width=2)

            # Corner brackets
            bl = 44
            for bx, by, sx, sy in ((10, 10, 1, 1), (w - 10, 10, -1, 1), (10, h - 10, 1, -1), (w - 10, h - 10, -1, -1)):
                c.create_line(bx, by, bx + sx * bl, by, fill=inner, width=4)
                c.create_line(bx, by, bx, by + sy * bl, fill=inner, width=4)

            # Scan sweep line during screen capture
            if self.flash_kind == "scan" and now < self.flash_until:
                frac = 1.0 - (self.flash_until - now) / 0.55
                sy_line = int(frac * h)
                c.create_line(0, sy_line, w, sy_line, fill="#22d3ee", width=4)

        # Approval pulsing crosshair target
        if self.approval and self.approval.get("x") is not None and self.approval.get("y") is not None:
            ax, ay = float(self.approval["x"]), float(self.approval["y"])
            rp = 16 + 10 * (0.5 + 0.5 * math.sin(self.phase * 2.2))
            ac = "#fb7185" if self.approval.get("high_risk") else "#fbbf24"
            c.create_oval(ax - rp, ay - rp, ax + rp, ay + rp, outline=ac, width=3)
            c.create_oval(ax - 5, ay - 5, ax + 5, ay + 5, fill=ac, outline="#ffffff", width=1)
            c.create_line(ax - rp - 8, ay, ax + rp + 8, ay, fill=ac, width=2)
            c.create_line(ax, ay - rp - 8, ax, ay + rp + 8, fill=ac, width=2)
            if self.approval.get("to_x") is not None and self.approval.get("to_y") is not None:
                tx, ty = float(self.approval["to_x"]), float(self.approval["to_y"])
                c.create_line(ax, ay, tx, ty, fill=ac, width=3, dash=(8, 5))
                c.create_oval(tx - 10, ty - 10, tx + 10, ty + 10, outline="#34d399", width=3)

        # Drag line animation
        if self.drag_anim and now < self.drag_anim["until"]:
            da = self.drag_anim
            c.create_line(da["x1"], da["y1"], da["x2"], da["y2"], fill="#22d3ee", width=3, dash=(8, 5))
            c.create_oval(da["x2"] - 8, da["y2"] - 8, da["x2"] + 8, da["y2"] + 8, outline="#34d399", width=3)

        # Motion trails
        self.trails = [(tx, ty, ts) for (tx, ty, ts) in self.trails if now - ts < 0.28]
        for tx, ty, ts in self.trails[-10:]:
            age = (now - ts) / 0.28
            r = max(1.5, 5.0 * (1.0 - age))
            col = _lerp_hex((34, 211, 238), (109, 40, 217), age)
            c.create_oval(tx - r, ty - r, tx + r, ty + r, fill=col, outline="")

        # Click ripples
        alive_ripples = []
        for rp in self.ripples:
            age = (now - rp["start"]) / rp["dur"]
            if age < 0:
                alive_ripples.append(rp)
                continue
            if age < 1.0:
                rad = 6.0 + 38.0 * _ease_out_cubic(age)
                lw = max(1, int(round(4 * (1.0 - age))))
                c.create_oval(rp["x"] - rad, rp["y"] - rad, rp["x"] + rad, rp["y"] + rad, outline=rp["color"], width=lw)
                alive_ripples.append(rp)
        self.ripples = alive_ripples

        # Agent virtual cursor + floating badge
        if self.cur_visible:
            x, y = self.cur_x, self.cur_y
            pts = [x, y, x, y + 24, x + 7, y + 18, x + 13, y + 29, x + 17, y + 27, x + 11, y + 16, x + 20, y + 15]
            c.create_polygon(pts, fill="#7c3aed", outline="#22d3ee", width=2)
            label = f"✦ Aether · {self.cur_label}" if self.cur_label else "✦ Aether"
            bx, by = x + 20, y + 20
            bw = max(72, len(label) * 9 + 14)
            c.create_rectangle(bx, by, bx + bw, by + 22, fill="#0d0d12", outline="#8b5cf6", width=1)
            c.create_text(bx + 8, by + 11, text=label, anchor="w", fill="#f4f4f5", font=("Segoe UI", 8, "bold"))

        # Keystroke badge near cursor
        if self.badge_text and now < self.badge_until:
            bx = (self.cur_x + 22) if self.cur_visible else (w // 2 - 80)
            by = (self.cur_y - 32) if self.cur_visible else (h - 140)
            txt = f"⌨ {self.badge_text}"
            bw = max(84, min(360, len(txt) * 10 + 18))
            c.create_rectangle(bx, by, bx + bw, by + 26, fill="#111115", outline="#22d3ee", width=2)
            c.create_text(bx + 10, by + 13, text=txt, anchor="w", fill="#cffafe", font=("Consolas", 9, "bold"))

    def _tick(self) -> None:
        if not self.running:
            return
        while True:
            try:
                msg = self.cmd_q.get_nowait()
                self._handle_cmd(msg)
            except queue.Empty:
                break

        now = time.time()
        self.phase += 0.22

        if not self.active and not self.approval and now >= self.toast_until and self.pill_win.state() == "normal":
            self.pill_win.withdraw()

        if self.active or self.approval or self.cur_visible or self.ripples or now < self.badge_until:
            self._draw_frame(now)
        elif self.canvas_win.state() == "normal":
            self.canvas.delete("all")
            self.canvas_win.withdraw()

        self.root.after(33, self._tick)

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    OverlayApp().run()
