"""Comprehensive unit and integration tests for Computer Control mode."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
SITE_PACKAGES = PROJECT_ROOT / "backend" / "site-packages"
if SITE_PACKAGES.is_dir() and str(SITE_PACKAGES) not in sys.path:
    sys.path.insert(0, str(SITE_PACKAGES))

from backend.app.computer import (  # noqa: E402
    ComputerAgent,
    ComputerToolset,
    FailsafeTriggeredError,
    ScreenMapping,
    check_failsafe,
    delete_session_captures,
    get_capture_path,
    get_computer_config,
    map_from_physical,
    map_to_physical,
    save_capture,
    save_computer_config,
)
from backend.app.computer.agent import KEEP_RECENT_SCREENSHOTS  # noqa: E402
from backend.app.llm.provider import LLMResponseChunk, ModelConfig  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.services import access  # noqa: E402
from backend.app.storage.database import db  # noqa: E402


class TestCoordinateAndFailsafe(unittest.TestCase):
    def test_multi_monitor_hidpi_mapping(self):
        mapping = ScreenMapping(
            capture_id="cap_map_test",
            image_width=1280,
            image_height=720,
            screen_left=1920,
            screen_top=100,
            screen_width=3840,
            screen_height=2160,
        )
        # Origin & center
        self.assertEqual(map_to_physical(0, 0, mapping), (1920, 100))
        self.assertEqual(map_to_physical(640, 360, mapping), (3840, 1180))
        # Upper-right clamp
        self.assertEqual(map_to_physical(1280, 720, mapping), (5759, 2259))
        # Out-of-bounds clamped
        self.assertEqual(map_to_physical(-50, 9999, mapping), (1920, 2259))

        # Inverse mapping (physical -> screenshot)
        self.assertEqual(map_from_physical(3840, 1180, mapping), (640, 360))
        self.assertEqual(map_from_physical(1920, 100, mapping), (0, 0))
        self.assertEqual(map_from_physical(0, 0, mapping), (0, 0))

    def test_corner_failsafe(self):
        with patch("backend.app.computer.controller.get_cursor_pos", return_value=(0, 0)):
            with self.assertRaises(FailsafeTriggeredError):
                check_failsafe(True)
            # Disabled failsafe does not raise even at (0, 0)
            check_failsafe(False)

        with patch("backend.app.computer.controller.get_cursor_pos", return_value=(4, 4)):
            with self.assertRaises(FailsafeTriggeredError):
                check_failsafe(True)

        with patch("backend.app.computer.controller.get_cursor_pos", return_value=(500, 500)):
            check_failsafe(True)


class TestConfigAndSecurity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._prev_cfg = db.get_setting("computer_control_config")
        self._prev_pin = db.get_setting(access.PIN_SETTING)
        self._prev_pin_sessions = db.get_setting(access.SESSIONS_SETTING)

    def tearDown(self):
        db.set_setting("computer_control_config", self._prev_cfg)
        db.set_setting(access.PIN_SETTING, self._prev_pin)
        db.set_setting(access.SESSIONS_SETTING, self._prev_pin_sessions)
        access._verified_cache.clear()

    def test_config_clamping_and_local_guard(self):
        updated = save_computer_config(
            {
                "enabled": True,
                "allow_remote": False,
                "max_steps": 999,
                "screenshot_max_width": 200,
                "default_execution_mode": "invalid_mode",
            },
            is_local=True,
        )
        self.assertEqual(updated["max_steps"], 60)
        self.assertEqual(updated["screenshot_max_width"], 800)
        self.assertEqual(updated["default_execution_mode"], "confirm")

        updated_low = save_computer_config({"max_steps": 1, "screenshot_max_width": 5000}, is_local=True)
        self.assertEqual(updated_low["max_steps"], 5)
        self.assertEqual(updated_low["screenshot_max_width"], 1920)
        self.assertEqual(get_computer_config()["max_steps"], 5)

        # Remote calls cannot flip allow_remote or enabled
        with self.assertRaises(PermissionError):
            save_computer_config({"allow_remote": True}, is_local=False)
        with self.assertRaises(PermissionError):
            save_computer_config({"enabled": False}, is_local=False)

    async def test_http_remote_config_guard(self):
        save_computer_config({"enabled": True, "allow_remote": False}, is_local=True)
        access.set_pin("1234")
        remote_headers = {"x-forwarded-for": "1.2.3.4", "x-access-pin": "1234"}

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            res_forbidden = await client.post(
                "/api/computer/config",
                json={"allow_remote": True},
                headers=remote_headers,
            )
            self.assertEqual(res_forbidden.status_code, 403)

            res_ok = await client.post(
                "/api/computer/config",
                json={"max_steps": 22},
                headers=remote_headers,
            )
            self.assertEqual(res_ok.status_code, 200)
            body = res_ok.json()
            self.assertFalse(body["is_local"])
            self.assertEqual(body["max_steps"], 22)


class TestComputerToolset(unittest.TestCase):
    def test_host_file_crud_and_protection(self):
        ts = ComputerToolset(session_id="test_toolset", state={})
        with tempfile.TemporaryDirectory() as tmpdir:
            file_path = os.path.join(tmpdir, "hello.txt")

            w_res = ts.execute("host_file", {"action": "write", "path": file_path, "content": "alpha\nbeta\n"})
            self.assertTrue(w_res.ok, w_res.output)

            r_res = ts.execute("host_file", {"action": "read", "path": file_path})
            self.assertTrue(r_res.ok, r_res.output)
            self.assertIn("alpha", r_res.output)
            self.assertIn("beta", r_res.output)

            l_res = ts.execute("host_file", {"action": "list", "path": tmpdir})
            self.assertTrue(l_res.ok, l_res.output)
            self.assertIn("hello.txt", l_res.output)

            s_res = ts.execute("host_file", {"action": "search", "path": tmpdir, "pattern": "*.txt"})
            self.assertTrue(s_res.ok, s_res.output)
            self.assertIn("hello.txt", s_res.output)

            i_res = ts.execute("host_file", {"action": "info", "path": file_path})
            self.assertTrue(i_res.ok, i_res.output)
            info = json.loads(i_res.output)
            self.assertTrue(info["is_file"])

            d_res = ts.execute("host_file", {"action": "delete", "path": file_path})
            self.assertTrue(d_res.ok, d_res.output)
            self.assertFalse(os.path.exists(file_path))

        # Protected paths cannot be deleted
        root_del = ts.execute("host_file", {"action": "delete", "path": "/"})
        self.assertFalse(root_del.ok)
        home_del = ts.execute("host_file", {"action": "delete", "path": str(Path.home())})
        self.assertFalse(home_del.ok)

    def test_host_shell_safety_and_other_tools(self):
        ts = ComputerToolset(session_id="test_toolset_2", state={})
        with tempfile.TemporaryDirectory() as tmpdir:
            ok_res = ts.execute("host_shell", {"command": "echo AETHER_SHELL_OK", "cwd": tmpdir})
            self.assertTrue(ok_res.ok, ok_res.output)
            self.assertIn("AETHER_SHELL_OK", ok_res.output)

            blocked = ts.execute("host_shell", {"command": "rm -rf /", "cwd": tmpdir})
            self.assertFalse(blocked.ok)

        self.assertTrue(ts.specs["host_shell"].is_high_risk({"command": "rm -rf ./tmp"}))
        self.assertTrue(ts.specs["host_shell"].is_high_risk({"command": "rm -fr /tmp/x"}))
        self.assertTrue(ts.specs["host_shell"].is_high_risk({"command": "chmod 777 /etc"}))
        self.assertTrue(ts.specs["host_shell"].is_high_risk({"command": "kill -9 9999"}))
        self.assertFalse(ts.specs["host_shell"].is_high_risk({"command": "echo hi"}))

        proc_list = ts.execute("process_manage", {"action": "list", "limit": 5})
        self.assertTrue(proc_list.ok, proc_list.output)
        self_kill = ts.execute("process_manage", {"action": "kill", "pid": os.getpid()})
        self.assertFalse(self_kill.ok)

        sys_st = ts.execute("system_control", {"action": "status"})
        self.assertTrue(sys_st.ok, sys_st.output)
        status_json = json.loads(sys_st.output)
        self.assertIn("os", status_json)

        todo_res = ts.execute(
            "todo_write",
            {
                "todos": [
                    {"content": "Step 1", "status": "completed"},
                    {"content": "Step 2", "status": "in_progress"},
                ]
            },
        )
        self.assertTrue(todo_res.ok, todo_res.output)
        self.assertEqual(todo_res.display.get("kind"), "todos")
        self.assertEqual(len(ts.state["todos"]), 2)

        wait_res = ts.execute("wait", {"seconds": 0.05, "capture_after": False})
        self.assertTrue(wait_res.ok, wait_res.output)

        self.assertEqual(ts.canonical_name("screenshot"), "screen_capture")
        self.assertEqual(ts.canonical_name("click"), "mouse_action")
        self.assertEqual(ts.canonical_name("type_text"), "keyboard_action")
        self.assertEqual(ts.canonical_name("run_command"), "host_shell")


class TestCapturesAndEndpoints(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._prev_cfg = db.get_setting("computer_control_config")
        self._prev_disabled = db.get_setting("disabled_computer_tools")
        self._prev_pin = db.get_setting(access.PIN_SETTING)
        self._prev_pin_sessions = db.get_setting(access.SESSIONS_SETTING)
        self._created_sessions = []

    def tearDown(self):
        for sid in self._created_sessions:
            db.delete_session(sid)
        db.set_setting("computer_control_config", self._prev_cfg)
        db.set_setting("disabled_computer_tools", self._prev_disabled)
        db.set_setting(access.PIN_SETTING, self._prev_pin)
        db.set_setting(access.SESSIONS_SETTING, self._prev_pin_sessions)
        access._verified_cache.clear()
        delete_session_captures("test_cap_sess")

    async def test_capture_storage_and_screenshot_endpoint(self):
        jpg_bytes = b"\xff\xd8\xff\xe0TEST_JPEG_DATA"
        png_bytes = b"\x89PNG\r\n\x1a\nTEST_PNG_DATA"
        shot_jpg = save_capture("test_cap_sess", jpg_bytes, {"image_width": 320, "image_height": 200}, ext="jpg")
        shot_png = save_capture("test_cap_sess", png_bytes, {"image_width": 640, "image_height": 400}, ext="png")

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            r1 = await client.get(f"/api/computer/screenshot/{shot_jpg['capture_id']}")
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.content, jpg_bytes)
            self.assertEqual(r1.headers.get("content-type"), "image/jpeg")

            r2 = await client.get(f"/api/computer/screenshot/{shot_png['capture_id']}")
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.content, png_bytes)
            self.assertEqual(r2.headers.get("content-type"), "image/png")

            r_missing = await client.get("/api/computer/screenshot/deadbeef000011112222")
            self.assertEqual(r_missing.status_code, 404)

            r_trav = await client.get("/api/computer/screenshot/..%2Fetc%2Fpasswd")
            self.assertEqual(r_trav.status_code, 404)
            r_trav_win = await client.get("/api/computer/screenshot/..%5C..%5Cetc%5Cpasswd")
            self.assertEqual(r_trav_win.status_code, 404)
            self.assertIsNone(get_capture_path("../etc/passwd"))

            removed = delete_session_captures("test_cap_sess")
            self.assertEqual(removed, 2)
            r_gone = await client.get(f"/api/computer/screenshot/{shot_jpg['capture_id']}")
            self.assertEqual(r_gone.status_code, 404)

    async def test_capabilities_tools_sessions_and_remote_stream_block(self):
        save_computer_config({"enabled": True, "allow_remote": False}, is_local=True)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            caps = await client.get("/api/computer/capabilities")
            self.assertEqual(caps.status_code, 200)
            caps_data = caps.json()
            self.assertIn("os", caps_data)
            self.assertIn("config", caps_data)
            self.assertIn("display_available", caps_data)
            self.assertTrue(caps_data["is_local"])

            tools_res = await client.get("/api/computer/tools")
            self.assertEqual(tools_res.status_code, 200)
            tools_list = tools_res.json()
            self.assertEqual(len(tools_list), 13)

            t_off = await client.post("/api/computer/tools/wait/toggle", json={"enabled": False})
            self.assertEqual(t_off.status_code, 200)
            self.assertFalse(t_off.json()["enabled"])
            wait_info = next(x for x in (await client.get("/api/computer/tools")).json() if x["name"] == "wait")
            self.assertFalse(wait_info["enabled"])

            t_on = await client.post("/api/computer/tools/wait/toggle", json={"enabled": True})
            self.assertEqual(t_on.status_code, 200)
            self.assertTrue(t_on.json()["enabled"])

            sess_res = await client.post(
                "/api/sessions",
                json={"title": "PC Session Test", "persona_id": "assistant", "mode": "computer"},
            )
            self.assertEqual(sess_res.status_code, 200)
            sess_data = sess_res.json()
            sid = sess_data["id"]
            self._created_sessions.append(sid)
            self.assertEqual(sess_data["mode"], "computer")

            fetched = await client.get(f"/api/sessions/{sid}")
            self.assertEqual(fetched.status_code, 200)
            self.assertEqual(fetched.json()["session"]["mode"], "computer")

            # Remote /api/chat/stream with mode=computer must be blocked when allow_remote=False
            access.set_pin("1234")
            stream_res = await client.post(
                "/api/chat/stream",
                json={"session_id": sid, "message": "check pc", "mode": "computer"},
                headers={"x-forwarded-for": "1.2.3.4", "x-access-pin": "1234"},
            )
            self.assertEqual(stream_res.status_code, 200)
            self.assertIn("遠端連線預設禁止操控本機電腦", stream_res.text)


class TestComputerAgentLoop(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._prev_cfg = db.get_setting("computer_control_config")
        self._prev_disabled = db.get_setting("disabled_computer_tools")
        db.set_setting("disabled_computer_tools", [])
        save_computer_config({"enabled": True, "auto_screenshot_after_action": False}, is_local=True)
        self._sessions = []
        self._capture_sessions = []

    def tearDown(self):
        for sid in self._sessions:
            db.delete_session(sid)
        for csid in self._capture_sessions:
            delete_session_captures(csid)
        db.set_setting("computer_control_config", self._prev_cfg)
        db.set_setting("disabled_computer_tools", self._prev_disabled)

    def _new_session(self, title="Agent Loop Test") -> str:
        s = db.create_session(title=title, persona_id="assistant", mode="computer")
        self._sessions.append(s["id"])
        return s["id"]

    async def test_observe_mode_blocks_mutating_allows_readonly(self):
        sid = self._new_session("Observe Test")
        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "should_not_exist.txt")
            step = {"i": 0}

            async def fake_stream(_self, _messages, tools=None):
                step["i"] += 1
                if step["i"] == 1:
                    yield LLMResponseChunk(
                        type="tool_call",
                        tool_call_id="c1",
                        tool_name="system_control",
                        tool_args={"action": "status"},
                    )
                    yield LLMResponseChunk(
                        type="tool_call",
                        tool_call_id="c2",
                        tool_name="host_file",
                        tool_args={"action": "write", "path": target, "content": "blocked"},
                    )
                else:
                    yield LLMResponseChunk(type="token", content="Observation complete.")

            agent = ComputerAgent(
                config=ModelConfig(provider="openai", base_url="http://127.0.0.1:1", api_key="k", model="gpt-4o"),
                session_id=sid,
                execution_mode="observe",
                language="en",
            )
            events = []
            with patch("backend.app.computer.agent.UnifiedLLMClient.stream_chat", new=fake_stream):
                async for ev in agent.run_stream("Inspect system"):
                    events.append(ev)

            self.assertFalse(any(e.get("type") == "approval_request" for e in events))
            results = {e["id"]: e for e in events if e.get("type") == "tool_result"}
            self.assertTrue(results["c1"]["success"])
            self.assertFalse(results["c2"]["success"])
            self.assertIn("Observe", results["c2"]["output"])
            self.assertFalse(os.path.exists(target))

    async def test_confirm_mode_approve_and_reject(self):
        sid = self._new_session("Confirm Test")
        with tempfile.TemporaryDirectory() as tmpdir:
            approved_path = os.path.join(tmpdir, "approved.txt")
            rejected_path = os.path.join(tmpdir, "rejected.txt")
            step = {"i": 0}

            async def fake_stream(_self, _messages, tools=None):
                step["i"] += 1
                if step["i"] == 1:
                    yield LLMResponseChunk(
                        type="tool_call",
                        tool_call_id="call_ok",
                        tool_name="host_file",
                        tool_args={"action": "write", "path": approved_path, "content": "approved_ok"},
                    )
                elif step["i"] == 2:
                    yield LLMResponseChunk(
                        type="tool_call",
                        tool_call_id="call_no",
                        tool_name="host_file",
                        tool_args={"action": "write", "path": rejected_path, "content": "should_skip"},
                    )
                else:
                    yield LLMResponseChunk(type="token", content="All done.")

            agent = ComputerAgent(
                config=ModelConfig(provider="openai", base_url="http://127.0.0.1:1", api_key="k", model="gpt-4o"),
                session_id=sid,
                execution_mode="confirm",
                language="en",
            )
            events = []
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
            ) as client:
                with patch("backend.app.computer.agent.UnifiedLLMClient.stream_chat", new=fake_stream):
                    async for ev in agent.run_stream("Write two files"):
                        events.append(ev)
                        if ev.get("type") == "approval_request":
                            self.assertEqual(ev.get("endpoint"), "computer")
                            is_first = ev.get("tool_id") == "call_ok"
                            resp = await client.post(
                                "/api/computer/approve",
                                json={
                                    "request_id": ev["request_id"],
                                    "approved": is_first,
                                    "feedback": "" if is_first else "skip second write",
                                },
                            )
                            self.assertEqual(resp.status_code, 200)

            self.assertTrue(os.path.exists(approved_path))
            self.assertEqual(Path(approved_path).read_text(encoding="utf-8"), "approved_ok")
            self.assertFalse(os.path.exists(rejected_path))

            resolved = {e["tool_id"]: e for e in events if e.get("type") == "approval_resolved"}
            self.assertTrue(resolved["call_ok"]["approved"])
            self.assertFalse(resolved["call_no"]["approved"])

            results = {e["id"]: e for e in events if e.get("type") == "tool_result"}
            self.assertTrue(results["call_ok"]["success"])
            self.assertFalse(results["call_no"]["success"])
            self.assertIn("skip second write", results["call_no"]["output"])

    async def test_auto_mode_high_risk_prompt_and_emergency_stop(self):
        sid = self._new_session("Auto & Emergency Test")
        with tempfile.TemporaryDirectory() as tmpdir:
            normal_file = os.path.join(tmpdir, "auto_created.txt")
            step = {"i": 0}

            async def fake_stream(_self, _messages, tools=None):
                step["i"] += 1
                if step["i"] == 1:
                    # Normal mutating action: auto mode executes without prompting
                    yield LLMResponseChunk(
                        type="tool_call",
                        tool_call_id="call_auto",
                        tool_name="host_file",
                        tool_args={"action": "write", "path": normal_file, "content": "hello auto"},
                    )
                elif step["i"] == 2:
                    # High-risk delete: auto mode MUST still prompt for confirmation
                    yield LLMResponseChunk(
                        type="tool_call",
                        tool_call_id="call_risk",
                        tool_name="host_file",
                        tool_args={"action": "delete", "path": normal_file},
                    )
                else:
                    yield LLMResponseChunk(type="token", content="Unexpected continuation.")

            agent = ComputerAgent(
                config=ModelConfig(provider="openai", base_url="http://127.0.0.1:1", api_key="k", model="gpt-4o"),
                session_id=sid,
                execution_mode="auto",
                language="en",
            )
            events = []
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
            ) as client:
                with patch("backend.app.computer.agent.UnifiedLLMClient.stream_chat", new=fake_stream):
                    async for ev in agent.run_stream("Write then delete file"):
                        events.append(ev)
                        if ev.get("type") == "approval_request":
                            self.assertTrue(ev.get("high_risk"))
                            self.assertEqual(ev.get("tool_id"), "call_risk")
                            estop = await client.post("/api/computer/emergency-stop")
                            self.assertEqual(estop.status_code, 200)
                            self.assertGreaterEqual(estop.json()["stopped_sessions"], 1)

            # Normal auto write succeeded without an approval_request for call_auto
            approvals = [e for e in events if e.get("type") == "approval_request"]
            self.assertEqual(len(approvals), 1)
            self.assertEqual(approvals[0]["tool_id"], "call_risk")

            # Emergency stop prevented deletion and ended cleanly with stopped token
            self.assertTrue(os.path.exists(normal_file))
            results = {e["id"]: e for e in events if e.get("type") == "tool_result"}
            self.assertTrue(results["call_auto"]["success"])
            self.assertFalse(results["call_risk"]["success"])
            tokens = "".join(e.get("content", "") for e in events if e.get("type") == "token")
            self.assertIn("stopped immediately", tokens)

    def test_for_llm_keeps_only_latest_screenshots(self):
        self.assertEqual(KEEP_RECENT_SCREENSHOTS, 2)
        sid = self._new_session("ForLLM Screenshot Test")
        self._capture_sessions.append("test_for_llm_caps")

        agent = ComputerAgent(
            config=ModelConfig(provider="openai", base_url="http://127.0.0.1:1", api_key="k", model="gpt-4o"),
            session_id=sid,
            execution_mode="confirm",
        )
        self.assertTrue(agent.is_multimodal)

        cids = []
        msgs = [{"role": "user", "content": "Start"}]
        for idx in range(4):
            shot = save_capture(
                "test_for_llm_caps",
                f"IMG_{idx}".encode("ascii"),
                {"image_width": 800, "image_height": 600},
                ext="jpg",
            )
            cids.append(shot["capture_id"])
            msgs.append({"role": "assistant", "content": f"Step {idx}"})
            msgs.append({
                "role": "user",
                "content": f"[Desktop Screenshot Observation] capture_id={shot['capture_id']}",
                "_capture_id": shot["capture_id"],
                "_synthetic_screen": True,
            })

        prepared = agent._for_llm(msgs)
        screen_turns = [m for m in prepared if "Desktop Screenshot" in m.get("content", "") or "capture_id=" in m.get("content", "")]
        self.assertEqual(len(screen_turns), 4)

        # Internal metadata stripped
        for m in prepared:
            self.assertFalse(any(k.startswith("_") for k in m.keys()))

        # Older 2 screenshots omit base64 images
        for m in screen_turns[:2]:
            self.assertNotIn("images", m)
            self.assertIn("omitted to preserve context window", m["content"])

        # Latest 2 screenshots include base64 images
        for m in screen_turns[2:]:
            self.assertIn("images", m)
            self.assertEqual(len(m["images"]), 1)


class TestCollaborationAndRepair(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._prev_cfg = db.get_setting("computer_control_config")

    def tearDown(self):
        db.set_setting("computer_control_config", self._prev_cfg)

    def test_new_collaboration_config_flags(self):
        cfg = save_computer_config(
            {
                "virtual_cursor_coop": False,
                "screen_overlay_animation": True,
                "floating_approval_hud": False,
            },
            is_local=True,
        )
        self.assertFalse(cfg["virtual_cursor_coop"])
        self.assertTrue(cfg["screen_overlay_animation"])
        self.assertFalse(cfg["floating_approval_hud"])

        reloaded = get_computer_config()
        self.assertFalse(reloaded["virtual_cursor_coop"])
        self.assertTrue(reloaded["screen_overlay_animation"])
        self.assertFalse(reloaded["floating_approval_hud"])

    def test_pure_python_png_encoder(self):
        from backend.app.computer.controller import _encode_bgra_to_png_pure

        w, h = 440, 240
        # Simple solid BGRA image (blue-green gradient)
        bgra = bytes([40, 120, 200, 255] * (w * h))
        png_bytes, out_w, out_h = _encode_bgra_to_png_pure(
            bgra, w, h, max_width=220, grid=True, cursor_ratio_xy=(0.5, 0.5)
        )
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(out_w, 220)
        self.assertEqual(out_h, 120)
        self.assertIn(b"IHDR", png_bytes)
        self.assertIn(b"IDAT", png_bytes)
        self.assertIn(b"IEND", png_bytes)

    def test_aether_self_window_protection(self):
        from backend.app.computer.controller import ComputerControlError, is_aether_window, set_window_state

        self.assertTrue(is_aether_window({"title": "Aether AI Studio", "pid": 99999}))
        self.assertTrue(is_aether_window({"title": "http://localhost:8000", "pid": 99999}))
        self.assertTrue(is_aether_window({"title": "Other Window", "pid": os.getpid()}))
        self.assertFalse(is_aether_window({"title": "Notepad", "pid": 99999}))

        with patch(
            "backend.app.computer.controller._find_window",
            return_value={"id": 12345, "title": "Aether AI Studio", "pid": 99999},
        ):
            with self.assertRaises(ComputerControlError):
                set_window_state("Aether AI Studio", "close")
            with self.assertRaises(ComputerControlError):
                set_window_state("Aether AI Studio", "minimize")

    def test_collaborative_cursor_restoration(self):
        from backend.app.computer import controller

        restored_calls = []
        with patch.object(controller, "has_display", return_value=True), \
             patch.object(controller, "get_cursor_pos", return_value=(150, 260)), \
             patch.object(controller, "_restore_physical_cursor", side_effect=lambda p: restored_calls.append(p)), \
             patch("backend.app.computer.controller.shutil.which", return_value="/usr/bin/xdotool"), \
             patch("backend.app.computer.controller.subprocess.run"):
            controller.mouse_click(700, 500, button="left", clicks=1, failsafe=True, restore_cursor=True)
        self.assertEqual(restored_calls, [(150, 260)])

    def test_overlay_manager_serialization_and_dispatch(self):
        from backend.app.computer.overlay import OverlayManager

        om = OverlayManager()
        serialized = om.serialize_command({"cmd": "cursor_click", "x": 100, "y": 200, "label": "點擊"})
        self.assertTrue(serialized.endswith("\n"))
        parsed = json.loads(serialized)
        self.assertEqual(parsed["cmd"], "cursor_click")
        self.assertEqual(parsed["label"], "點擊")

        got_approve = []
        got_stop = []
        om.set_callbacks(
            on_approve=lambda rid, ok, fb: got_approve.append((rid, ok, fb)),
            on_emergency_stop=lambda: got_stop.append(True),
        )
        om.dispatch_event({"event": "approve", "request_id": "req_123", "approved": True, "feedback": ""})
        om.dispatch_event({"event": "emergency_stop"})
        self.assertEqual(got_approve, [("req_123", True, "")])
        self.assertEqual(got_stop, [True])

    async def test_diagnose_repair_and_amsi_preview_classification(self):
        save_computer_config({"enabled": True, "allow_remote": False}, is_local=True)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            diag_res = await client.get("/api/computer/diagnose")
            self.assertEqual(diag_res.status_code, 200)
            diag = diag_res.json()
            self.assertIn("checks", diag)
            self.assertIn("summary", diag)
            self.assertIn("can_auto_repair", diag)

            # AMSI error must NOT be misclassified as headless/no-display when display is available
            with patch("backend.app.main.computer_has_display", return_value=True), \
                 patch(
                     "backend.app.main.computer_capture_screen",
                     side_effect=RuntimeError("FullyQualifiedErrorId : ScriptContainedMaliciousContent"),
                 ):
                prev_res = await client.post("/api/computer/preview", json={"monitor": 0})
                self.assertEqual(prev_res.status_code, 200)
                body = prev_res.json()
                self.assertFalse(body["success"])
                self.assertTrue(body["display_available"])
                self.assertEqual(body["error_code"], "amsi_blocked")
                self.assertTrue(body["repairable"])

            # Repair endpoint returns structured result (mock subprocess so tests stay offline/hermetic)
            fake_proc = type("FakeRes", (), {"returncode": 0, "stdout": b"", "stderr": b""})()
            with patch("backend.app.computer.controller.subprocess.run", return_value=fake_proc):
                rep_res = await client.post("/api/computer/repair")
                self.assertEqual(rep_res.status_code, 200)
                rep = rep_res.json()
                self.assertIn("steps", rep)
                self.assertIn("diagnosis", rep)
                self.assertIn("capabilities", rep)

    def test_system_prompts_include_gentle_tone_and_emojis(self):
        from backend.app.agent.core import AgentOrchestrator
        from backend.app.coding.agent import CodingAgent

        cfg = ModelConfig(provider="ollama", model="test-model", api_url="http://127.0.0.1:11434")

        computer_prompt = ComputerAgent(cfg, session_id="prompt_test_cc")._system_prompt()
        self.assertIn("溫柔親切的語氣", computer_prompt)
        self.assertIn("emojis", computer_prompt)

        coding_prompt = CodingAgent(cfg, session_id="prompt_test_code")._system_prompt()
        self.assertIn("溫柔親切的語氣", coding_prompt)
        self.assertIn("emojis", coding_prompt)

        orchestrator = AgentOrchestrator(cfg, persona_id="assistant", language="zh-TW")
        no_tools_prompt = orchestrator._get_system_prompt(include_tools=False)
        with_tools_prompt = orchestrator._get_system_prompt(include_tools=True)
        for prompt in (no_tools_prompt, with_tools_prompt):
            self.assertIn("溫柔親切、貼心的語氣", prompt)
            self.assertIn("emojis", prompt)

        fallback_prompt = AgentOrchestrator(
            cfg, persona_id="__missing_persona__", language="zh-TW"
        )._get_system_prompt(include_tools=False)
        self.assertIn("溫柔親切、貼心的語氣", fallback_prompt)
        self.assertIn("表情符號", fallback_prompt)

        db._seed_default_personas()
        for pid in ("assistant", "coder", "researcher", "sysadmin"):
            persona = db.get_persona(pid)
            self.assertIsNotNone(persona, f"Missing persona: {pid}")
            self.assertIn("溫柔、親切", persona["system_prompt"])
            self.assertIn("表情符號", persona["system_prompt"])


if __name__ == "__main__":
    unittest.main()
