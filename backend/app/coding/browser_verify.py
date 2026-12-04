"""Zero-dependency headless browser verification via Edge/Chrome DevTools Protocol (CDP).

Launches Microsoft Edge or Google Chrome in `--headless=new` mode with a temporary profile,
optionally serves a local project directory over an ephemeral loopback HTTP port so relative
ES modules, fetch calls, canvas APIs, and CSS work identically to a dev server, executes
interactive actions (click, key, type, wait, eval), checks DOM/Canvas health and JS assertions,
and captures console errors, uncaught exceptions, and failed network requests.
"""
import asyncio
import base64
import functools
import http.server
import json
import os
import platform
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import websockets


_KEY_CODES: Dict[str, tuple] = {
    "arrowup": ("ArrowUp", "ArrowUp", 38),
    "up": ("ArrowUp", "ArrowUp", 38),
    "arrowdown": ("ArrowDown", "ArrowDown", 40),
    "down": ("ArrowDown", "ArrowDown", 40),
    "arrowleft": ("ArrowLeft", "ArrowLeft", 37),
    "left": ("ArrowLeft", "ArrowLeft", 37),
    "arrowright": ("ArrowRight", "ArrowRight", 39),
    "right": ("ArrowRight", "ArrowRight", 39),
    "enter": ("Enter", "Enter", 13),
    "return": ("Enter", "Enter", 13),
    "space": (" ", "Space", 32),
    " ": (" ", "Space", 32),
    "escape": ("Escape", "Escape", 27),
    "esc": ("Escape", "Escape", 27),
    "tab": ("Tab", "Tab", 9),
    "backspace": ("Backspace", "Backspace", 8),
    "delete": ("Delete", "Delete", 46),
}


def find_browser_executable() -> Optional[str]:
    override = os.environ.get("AETHER_BROWSER_PATH", "").strip()
    if override and os.path.isfile(override):
        return override
    for name in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    sys_name = platform.system()
    candidates: List[str] = []
    if sys_name == "Windows":
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        local = os.environ.get("LOCALAPPDATA", "")
        candidates += [
            os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"),
        ]
    elif sys_name == "Darwin":
        candidates += [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    else:
        candidates += [
            "/usr/bin/google-chrome",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/usr/bin/microsoft-edge",
        ]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _kill_process_tree(pid: int) -> None:
    if pid <= 0:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return
        import psutil
        proc = psutil.Process(pid)
        for ch in proc.children(recursive=True):
            try:
                ch.kill()
            except Exception:
                pass
        proc.kill()
    except Exception:
        pass


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return


class _TempStaticServer:
    """Ephemeral HTTP static server bound to 127.0.0.1:0 serving a directory."""

    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        handler = functools.partial(_QuietHandler, directory=str(root_dir))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = int(self.server.server_address[1])
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass


def _resolve_key_spec(raw_key: str) -> Dict[str, Any]:
    low = (raw_key or "").strip().lower()
    if low in _KEY_CODES:
        key, code, vk = _KEY_CODES[low]
        return {"key": key, "code": code, "vk": vk, "text": "\r" if key == "Enter" else (" " if key == " " else "")}
    ch = (raw_key or " ")[0]
    upper = ch.upper()
    if "A" <= upper <= "Z":
        return {"key": ch, "code": f"Key{upper}", "vk": ord(upper), "text": ch}
    if "0" <= ch <= "9":
        return {"key": ch, "code": f"Digit{ch}", "vk": ord(ch), "text": ch}
    return {"key": ch, "code": "", "vk": ord(upper), "text": ch}


def _format_exception(exc_details: Dict[str, Any]) -> str:
    text = exc_details.get("text") or "Uncaught exception"
    exc_obj = exc_details.get("exception") or {}
    desc = exc_obj.get("description") or exc_obj.get("value") or ""
    line = exc_details.get("lineNumber")
    col = exc_details.get("columnNumber")
    loc = f" (line {line + 1}:{col + 1})" if isinstance(line, int) and isinstance(col, int) else ""
    if desc and desc != text:
        first_line = str(desc).splitlines()[0]
        return f"{text}: {first_line}{loc}"
    return f"{text}{loc}"


async def _cdp_verify_async(
    target_url: str,
    wait_ms: int,
    actions: Optional[List[Dict[str, Any]]],
    assert_js: Optional[str],
    screenshot_path: Optional[Path],
    viewport_width: int,
    viewport_height: int,
    timeout_s: float,
) -> Dict[str, Any]:
    browser_exe = find_browser_executable()
    if not browser_exe:
        return {
            "ok": False,
            "error": "No headless Chromium/Edge/Chrome browser found on this machine. Set AETHER_BROWSER_PATH if installed in a custom location.",
        }

    cdp_port = _pick_free_port()
    tmp_profile = Path(tempfile.mkdtemp(prefix="aether_cdp_"))
    args = [
        browser_exe,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--mute-audio",
        "--disable-background-networking",
        "--proxy-bypass-list=<-loopback>",
        f"--remote-debugging-port={cdp_port}",
        f"--user-data-dir={tmp_profile}",
        "about:blank",
    ]
    kwargs: Dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )

    proc = subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        **kwargs,
    )

    console_logs: List[str] = []
    console_errors: List[str] = []
    exceptions: List[str] = []
    failed_requests: List[str] = []
    action_results: List[str] = []

    try:
        # Poll CDP /json endpoint until page WebSocket debugger URL appears
        ws_url = ""
        deadline = time.monotonic() + min(12.0, timeout_s)
        async with httpx.AsyncClient(timeout=2.0, trust_env=False) as http:
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    return {"ok": False, "error": f"Headless browser exited early (code {proc.returncode})."}
                try:
                    resp = await http.get(f"http://127.0.0.1:{cdp_port}/json")
                    if resp.status_code == 200:
                        targets = resp.json()
                        page = next(
                            (t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")),
                            None,
                        )
                        if page:
                            ws_url = page["webSocketDebuggerUrl"]
                            break
                except Exception:
                    pass
                await asyncio.sleep(0.15)

        if not ws_url:
            return {"ok": False, "error": "Timed out waiting for headless browser CDP debugger socket."}

        async with websockets.connect(ws_url, max_size=20 * 1024 * 1024, proxy=None) as ws:
            msg_seq = 0
            pending: Dict[int, asyncio.Future] = {}
            load_event = asyncio.Event()
            req_urls: Dict[str, str] = {}

            async def reader_loop() -> None:
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        if "id" in msg:
                            fut = pending.pop(msg["id"], None)
                            if fut and not fut.done():
                                fut.set_result(msg)
                            continue
                        method = msg.get("method", "")
                        params = msg.get("params") or {}
                        if method == "Page.loadEventFired":
                            load_event.set()
                        elif method == "Runtime.exceptionThrown":
                            exceptions.append(_format_exception(params.get("exceptionDetails") or {}))
                        elif method == "Runtime.consoleAPICalled":
                            ctype = params.get("type", "log")
                            parts = []
                            for a in params.get("args") or []:
                                val = a.get("value")
                                if val is not None:
                                    parts.append(str(val))
                                elif a.get("description"):
                                    parts.append(str(a["description"]))
                            txt = " ".join(parts).strip()
                            if txt:
                                if ctype in ("error", "assert"):
                                    console_errors.append(txt[:300])
                                elif len(console_logs) < 30:
                                    console_logs.append(f"[{ctype}] {txt[:200]}")
                        elif method == "Network.requestWillBeSent":
                            rid = params.get("requestId")
                            u = (params.get("request") or {}).get("url")
                            if rid and u:
                                req_urls[rid] = u
                        elif method == "Network.loadingFailed":
                            rid = params.get("requestId", "")
                            u = req_urls.get(rid, rid)
                            err_txt = params.get("errorText") or "loadingFailed"
                            # Ignore favicon 404/aborts unless real script/asset failed
                            if "favicon.ico" not in u and err_txt != "net::ERR_ABORTED":
                                failed_requests.append(f"{u}: {err_txt}")
                        elif method == "Network.responseReceived":
                            r_obj = params.get("response") or {}
                            st = int(r_obj.get("status") or 0)
                            u = r_obj.get("url") or ""
                            if st >= 400 and "favicon.ico" not in u:
                                failed_requests.append(f"{u}: HTTP {st}")
                except Exception:
                    for fut in list(pending.values()):
                        if not fut.done():
                            fut.set_exception(RuntimeError("CDP connection closed"))

            reader_task = asyncio.create_task(reader_loop())

            async def cdp(method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
                nonlocal msg_seq
                msg_seq += 1
                cid = msg_seq
                fut = asyncio.get_running_loop().create_future()
                pending[cid] = fut
                await ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
                res = await asyncio.wait_for(fut, timeout=10.0)
                if "error" in res:
                    raise RuntimeError(res["error"].get("message", str(res["error"])))
                return res.get("result") or {}

            async def eval_js(expression: str) -> Any:
                res = await cdp(
                    "Runtime.evaluate",
                    {
                        "expression": expression,
                        "returnByValue": True,
                        "awaitPromise": True,
                        "userGesture": True,
                    },
                )
                if "exceptionDetails" in res:
                    msg = _format_exception(res["exceptionDetails"])
                    exceptions.append(msg)
                    raise RuntimeError(msg)
                return (res.get("result") or {}).get("value")

            try:
                await cdp("Page.enable")
                await cdp("Runtime.enable")
                await cdp("Network.enable")
                await cdp(
                    "Emulation.setDeviceMetricsOverride",
                    {
                        "width": int(viewport_width),
                        "height": int(viewport_height),
                        "deviceScaleFactor": 1,
                        "mobile": False,
                    },
                )

                nav = await cdp("Page.navigate", {"url": target_url})
                if nav.get("errorText"):
                    return {
                        "ok": False,
                        "url": target_url,
                        "error": f"Navigation failed: {nav['errorText']}",
                        "exceptions": exceptions,
                        "console_errors": console_errors,
                        "failed_requests": failed_requests,
                    }

                try:
                    await asyncio.wait_for(load_event.wait(), timeout=min(12.0, timeout_s))
                except asyncio.TimeoutError:
                    pass

                if wait_ms > 0:
                    await asyncio.sleep(min(max(wait_ms, 0), 10000) / 1000.0)

                # Execute interactive steps
                for idx, act in enumerate(actions or [], 1):
                    if not isinstance(act, dict):
                        continue
                    atype = str(act.get("type") or "").strip().lower()
                    try:
                        if atype == "wait":
                            ms = min(max(int(act.get("ms") or 200), 0), 5000)
                            await asyncio.sleep(ms / 1000.0)
                            action_results.append(f"#{idx} wait {ms}ms -> ok")
                        elif atype == "click":
                            sel = str(act.get("selector") or "").strip()
                            if not sel:
                                raise ValueError("click requires 'selector'")
                            res_click = await eval_js(
                                f"""(() => {{
                                    const el = document.querySelector({json.dumps(sel)});
                                    if (!el) return {{found: false}};
                                    el.scrollIntoView({{block: 'center', inline: 'center'}});
                                    const r = el.getBoundingClientRect();
                                    el.click();
                                    return {{found: true, x: r.left + r.width / 2, y: r.top + r.height / 2}};
                                }})()"""
                            )
                            if not res_click or not res_click.get("found"):
                                raise RuntimeError(f"Element not found: {sel}")
                            action_results.append(f"#{idx} click({sel}) -> ok")
                        elif atype == "key":
                            spec = _resolve_key_spec(str(act.get("key") or ""))
                            down_p: Dict[str, Any] = {
                                "type": "rawKeyDown",
                                "key": spec["key"],
                                "windowsVirtualKeyCode": spec["vk"],
                                "nativeVirtualKeyCode": spec["vk"],
                            }
                            if spec["code"]:
                                down_p["code"] = spec["code"]
                            if spec["text"]:
                                down_p["text"] = spec["text"]
                                down_p["unmodifiedText"] = spec["text"]
                            await cdp("Input.dispatchKeyEvent", down_p)
                            up_p = dict(down_p)
                            up_p["type"] = "keyUp"
                            await cdp("Input.dispatchKeyEvent", up_p)
                            action_results.append(f"#{idx} key({spec['key']}) -> ok")
                        elif atype == "type":
                            sel = str(act.get("selector") or "").strip()
                            txt = str(act.get("text") or "")
                            if sel:
                                ok_f = await eval_js(
                                    f"""(() => {{
                                        const el = document.querySelector({json.dumps(sel)});
                                        if (!el) return false;
                                        el.focus();
                                        return true;
                                    }})()"""
                                )
                                if not ok_f:
                                    raise RuntimeError(f"Element not found: {sel}")
                            await cdp("Input.insertText", {"text": txt})
                            action_results.append(f"#{idx} type({len(txt)} chars) -> ok")
                        elif atype == "eval":
                            js = str(act.get("js") or "")
                            val = await eval_js(js)
                            val_s = json.dumps(val, ensure_ascii=False) if val is not None else "undefined"
                            action_results.append(f"#{idx} eval -> {val_s[:240]}")
                        else:
                            action_results.append(f"#{idx} unknown action '{atype}' (skipped)")
                    except Exception as act_err:
                        action_results.append(f"#{idx} {atype} FAILED: {act_err}")
                        raise

                # Collect DOM + Canvas diagnostic snapshot
                dom_summary = await eval_js(
                    """(() => {
                        const title = document.title || '';
                        const body = document.body;
                        const text = body ? (body.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 500) : '';
                        const canvases = Array.from(document.querySelectorAll('canvas')).map((c, idx) => {
                            let nonUniform = null;
                            try {
                                const ctx = c.getContext('2d');
                                if (ctx && c.width > 0 && c.height > 0) {
                                    const w = Math.min(c.width, 64), h = Math.min(c.height, 64);
                                    const d = ctx.getImageData(0, 0, w, h).data;
                                    const r0 = d[0], g0 = d[1], b0 = d[2], a0 = d[3];
                                    let diff = false;
                                    for (let i = 4; i < d.length; i += 4) {
                                        if (d[i] !== r0 || d[i+1] !== g0 || d[i+2] !== b0 || d[i+3] !== a0) {
                                            diff = true; break;
                                        }
                                    }
                                    nonUniform = diff;
                                }
                            } catch {}
                            return {index: idx, id: c.id || '', width: c.width, height: c.height, rendered: nonUniform};
                        });
                        return {title, text, htmlLength: document.documentElement ? document.documentElement.outerHTML.length : 0, canvases};
                    })()"""
                )

                assert_passed = None
                assert_value = None
                if assert_js and assert_js.strip():
                    assert_value = await eval_js(assert_js)
                    assert_passed = bool(assert_value)

                if screenshot_path is not None:
                    shot = await cdp("Page.captureScreenshot", {"format": "png"})
                    b64 = shot.get("data")
                    if b64:
                        screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                        screenshot_path.write_bytes(base64.b64decode(b64))

                ok = (
                    len(exceptions) == 0
                    and (assert_passed is None or assert_passed)
                )
                return {
                    "ok": ok,
                    "url": target_url,
                    "browser": Path(browser_exe).name,
                    "title": (dom_summary or {}).get("title", ""),
                    "dom_text": (dom_summary or {}).get("text", ""),
                    "html_length": (dom_summary or {}).get("htmlLength", 0),
                    "canvases": (dom_summary or {}).get("canvases", []),
                    "console_logs": console_logs,
                    "console_errors": console_errors,
                    "exceptions": exceptions,
                    "failed_requests": failed_requests,
                    "action_results": action_results,
                    "assert_js": assert_js,
                    "assert_passed": assert_passed,
                    "assert_value": assert_value,
                    "screenshot": str(screenshot_path) if screenshot_path else None,
                }
            except Exception as inner_err:
                return {
                    "ok": False,
                    "url": target_url,
                    "browser": Path(browser_exe).name,
                    "error": str(inner_err),
                    "console_logs": console_logs,
                    "console_errors": console_errors,
                    "exceptions": exceptions,
                    "failed_requests": failed_requests,
                    "action_results": action_results,
                }
            finally:
                reader_task.cancel()
    finally:
        _kill_process_tree(proc.pid)
        try:
            shutil.rmtree(tmp_profile, ignore_errors=True)
        except Exception:
            pass


def verify_page(
    root_dir: Path,
    path: Optional[str] = None,
    url: Optional[str] = None,
    wait_ms: int = 600,
    actions: Optional[List[Dict[str, Any]]] = None,
    assert_js: Optional[str] = None,
    screenshot_path: Optional[Path] = None,
    viewport_width: int = 1280,
    viewport_height: int = 800,
    timeout_s: float = 25.0,
) -> Dict[str, Any]:
    """Run headless browser verification against a workspace file (via temp HTTP server) or URL."""
    srv: Optional[_TempStaticServer] = None
    target_url = (url or "").strip()
    try:
        if not target_url:
            if not path:
                return {"ok": False, "error": "Specify either 'path' (e.g. 'index.html') or 'url'."}
            resolved = (root_dir / path).resolve()
            if not resolved.is_relative_to(root_dir.resolve()):
                return {"ok": False, "error": f"Path '{path}' escapes project root."}
            if not resolved.exists() or not resolved.is_file():
                return {"ok": False, "error": f"File '{path}' does not exist."}
            srv = _TempStaticServer(root_dir.resolve())
            rel_posix = resolved.relative_to(root_dir.resolve()).as_posix().lstrip("/")
            target_url = f"{srv.base_url}/{rel_posix}"

        return asyncio.run(
            _cdp_verify_async(
                target_url=target_url,
                wait_ms=wait_ms,
                actions=actions,
                assert_js=assert_js,
                screenshot_path=screenshot_path,
                viewport_width=viewport_width,
                viewport_height=viewport_height,
                timeout_s=timeout_s,
            )
        )
    finally:
        if srv is not None:
            srv.close()
