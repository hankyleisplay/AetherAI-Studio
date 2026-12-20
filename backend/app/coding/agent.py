"""
Autonomous coding agent loop for Code mode.

Differences from the chat orchestrator, and why:
- Full transcript per session (assistant tool calls + tool results), so the next user message continues the
  work instead of starting over with only the visible text.
- Dedicated coding toolset (search / ranged read / exact edit / shell / todos) instead of 22 general tools.
- Up to MAX_STEPS tool rounds per turn, ending when the model answers without calling a tool.
- Context budget management: old tool outputs are trimmed, then oldest turns dropped, before each LLM call.
- Accept Edit mode is a real gate: mutating tools pause until the user approves or rejects in the UI.
- Repeated identical tool calls are flagged so small local models don't loop forever.
"""
import asyncio
import json
import platform
import re
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional

from backend.app.coding.tools import CodingToolset, ToolResult, list_background_processes, shell_info, truncate_middle
from backend.app.config import get_effective_workspace_dir
from backend.app.llm.provider import ModelConfig, UnifiedLLMClient
from backend.app.storage.database import db

MAX_STEPS = 50
APPROVAL_TIMEOUT_S = 30 * 60
KEEP_RECENT_TOOL_OUTPUTS = 6
FAIL_STREAK_WARN = 4   # consecutive failed tool calls before the model is told to stop and re-plan
FAIL_STREAK_STOP = 8   # ... before the turn is ended so a stuck model doesn't burn every step
PROJECT_INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", ".aether.md", "AETHER.md")

# Pending approvals and stop requests, shared with the HTTP endpoints
_pending_approvals: Dict[str, asyncio.Future] = {}
_approval_sessions: Dict[str, str] = {}
_stop_flags: Dict[str, asyncio.Event] = {}
_running_toolsets: Dict[str, CodingToolset] = {}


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
    # Abort a command that is running right now
    ts = _running_toolsets.get(session_id)
    if ts:
        ts.cancel.set()
    # Unblock an approval wait so the loop can notice the stop
    for rid, sid in list(_approval_sessions.items()):
        if sid == session_id:
            resolve_approval(rid, False, "stopped")
    return True


TEXT = {
    "zh-TW": {"lang": "Reply in the language the user writes in; default to Traditional Chinese (繁體中文).",
              "max_steps": "\n\n> ⚠️ 已達單回合最多 {n} 個步驟，任務暫停。輸入「繼續」即可接著完成。",
              "stuck": "\n\n> ⚠️ Agent 連續 {n} 次工具操作失敗，看起來卡住了，已暫停。請補充說明或換個方式描述需求後再試。",
              "stopped": "\n\n> ⏹️ 已依你的要求停止。",
              "rejected": "使用者拒絕了這個操作。",
              "empty": "（模型沒有產生回覆。）"},
    "zh-CN": {"lang": "Reply in the language the user writes in; default to Simplified Chinese (简体中文).",
              "max_steps": "\n\n> ⚠️ 已达单回合最多 {n} 个步骤，任务暂停。输入「继续」即可接着完成。",
              "stuck": "\n\n> ⚠️ Agent 连续 {n} 次工具操作失败，看起来卡住了，已暂停。请补充说明或换个方式描述需求后再试。",
              "stopped": "\n\n> ⏹️ 已按你的要求停止。",
              "rejected": "用户拒绝了这个操作。",
              "empty": "（模型没有产生回复。）"},
    "en": {"lang": "Reply in the language the user writes in; default to English.",
           "max_steps": "\n\n> ⚠️ Reached the limit of {n} steps for one turn. Say \"continue\" to keep going.",
           "stuck": "\n\n> ⚠️ The agent's last {n} tool calls all failed, so it looks stuck and has paused. Add details or rephrase the request and try again.",
           "stopped": "\n\n> ⏹️ Stopped as requested.",
           "rejected": "The user rejected this action.",
           "empty": "(The model returned no response.)"},
    "ja": {"lang": "Reply in the language the user writes in; default to Japanese (日本語).",
           "max_steps": "\n\n> ⚠️ 1 ターンの上限 {n} ステップに達したため一時停止しました。「続けて」と入力すると再開します。",
           "stuck": "\n\n> ⚠️ ツール操作が {n} 回連続で失敗したため、エージェントは一時停止しました。補足説明を加えるか、依頼を言い換えて再試行してください。",
           "stopped": "\n\n> ⏹️ 指示により停止しました。",
           "rejected": "ユーザーがこの操作を拒否しました。",
           "empty": "（モデルは応答を返しませんでした。）"},
}

MODE_GUIDANCE = {
    "auto": "You are running autonomously: make the changes, run the commands and tests yourself, and keep going until "
            "the task is done. Only stop to ask the user when a decision genuinely needs them.",
    "accept_edit": "Every file change and command you request is shown to the user for approval before it runs. "
                   "If an action is rejected, do not retry it unchanged: adjust your approach or ask what they want.",
    "turbo": "Turbo mode: minimise narration. Skip the todo list for small tasks, make the change directly, verify it, "
             "and finish with a two-line summary.",
}


class CodingAgent:
    def __init__(self, config: ModelConfig, session_id: str, project: Optional[str] = None,
                 execution_mode: str = "auto", language: str = "zh-TW", speed_boost: bool = False):
        self.speed_boost = bool(speed_boost or getattr(config, "speed_boost", False))
        if self.speed_boost and config.provider == "ollama" and config.think is None:
            config = config.model_copy(update={"think": False})
        self.config = config
        self.client = UnifiedLLMClient(config)
        self.session_id = session_id
        self.root = get_effective_workspace_dir(project)
        self.project = project
        self.mode = execution_mode if execution_mode in MODE_GUIDANCE else "auto"
        self.language = language if language in TEXT else "zh-TW"
        self.text = TEXT[self.language]

        saved = db.get_agent_session(session_id) or {}
        # A different project root means a different codebase: start a fresh transcript
        if saved.get("root") and saved.get("root") != str(self.root):
            saved = {}
        self.transcript: List[Dict[str, Any]] = saved.get("messages", [])
        self.state: Dict[str, Any] = saved.get("state", {})
        self.tools = CodingToolset(self.root, self.state, disabled=db.get_setting("disabled_code_tools") or [])

    # ------------------------------------------------------------ persistence
    def _prune_deleted_turns(self):
        """Drop turns whose user message was deleted in the UI (edit / regenerate)."""
        existing = {m["id"] for m in db.get_messages(self.session_id)}
        kept: List[Dict[str, Any]] = []
        keep_turn = True
        for m in self.transcript:
            if m.get("role") == "user":
                keep_turn = m.get("_msg_id") in existing
            if keep_turn:
                kept.append(m)
        self.transcript = kept

    def _save(self):
        db.save_agent_session(self.session_id, {
            "root": str(self.root), "messages": self.transcript, "state": self.state,
        })

    # ------------------------------------------------------------ prompt
    def _environment(self) -> str:
        shell = shell_info()["name"]
        lines = [
            f"- Project root: {self.root}",
            f"- OS: {platform.system()} {platform.release()} | Shell for run_command: {shell}",
            f"- Date: {datetime.now().strftime('%Y-%m-%d')}",
        ]
        try:
            res = subprocess.run(["git", "status", "--short", "--branch"], cwd=str(self.root), capture_output=True,
                                 timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if res.returncode == 0:
                st = res.stdout.decode("utf-8", errors="replace").strip().splitlines()
                lines.append(f"- Git: {st[0] if st else ''}; {max(0, len(st) - 1)} changed file(s)")
            else:
                lines.append("- Git: not a repository")
        except Exception:
            pass
        try:
            from backend.app.services import project_db
            dbs = project_db.list_databases(self.root)
            if dbs:
                lines.append("- Project Databases: " + ", ".join(f"{d['path']} ({d['table_count']} tables)" for d in dbs[:8]))
            else:
                lines.append("- Project Databases: none yet (create with `db_create`)")
        except Exception:
            pass
        try:
            servers = [s for s in list_background_processes(self.root) if s.get("running")]
            if servers:
                lines.append("- Running Servers: " + ", ".join(f"{s['task_id']} ({s.get('url') or s['command']})" for s in servers[:6]))
            else:
                lines.append("- Running Servers: none")
        except Exception:
            pass
        tree = self.tools.execute("list_dir", {"path": ".", "depth": 1}).output
        tree_cap = 1400 if self.speed_boost else 3000
        return "\n".join(lines) + "\n\nTop-level contents:\n" + truncate_middle(tree, tree_cap)

    def _project_instructions(self) -> str:
        instr_cap = 3500 if self.speed_boost else 6000
        for name in PROJECT_INSTRUCTION_FILES:
            p = self.root / name
            if p.is_file():
                try:
                    body = p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                return f"\n\n# Project instructions ({name})\n{truncate_middle(body, instr_cap)}"
        return ""

    def _system_prompt(self) -> str:
        speed_note = (
            "\n- 1.5x Acceleration Mode: Work at maximum efficiency — batch independent "
            "read_file/glob/grep/list_dir calls in the same turn, skip redundant narration and todo lists "
            "for straightforward tasks, make decisive edits, and finish with a concise summary."
            if self.speed_boost else ""
        )
        return f"""You are Aether Code, an autonomous software engineering agent working directly in the user's project through tools.

# How to work
1. Understand before changing: use glob / grep / list_dir to locate the relevant code, then read_file the parts you need. Never guess file contents or APIs.
2. For tasks with several steps, call todo_write with a clear ordered plan first. Execute EVERY step strictly in order: right after finishing each step, call todo_write to mark it `completed` and advance the next step to `in_progress`. Never write a final answer while any planned step is still `pending` or `in_progress`.
3. Make focused changes with edit_file (exact string replacement) or multi_edit for several changes to one file. Use write_file only for new files or full rewrites. Match the surrounding code style.
4. Verify your work: check_syntax right after editing (supports Python, JS, JSON, and inline <script> in .html).
   - For HTML/CSS/JS pages, interactive browser games, or web apps: use `browser_verify` (passing `path="index.html"` or a running server `url`, plus interactive `actions` like click/key/wait/eval and `assert_js`) to run real headless browser verification instead of leaving manual verification to the user.
   - For build/test suites: run them with `run_command`. Use git (status / diff) to review what you changed; web_search and web_fetch when you need documentation.
5. Keep going until all steps in your plan are `completed` and verified. When you are done, reply WITHOUT calling a tool: summarise what changed (files and why) and how you verified it. Be concise.

# Workspace Services (Shared with User)
- The user's Workspace Drawer has live **Services** panels (**Database** and **Servers**) that mirror your state in real time:
  - **SQLite Databases**: Use `db_list`, `db_create(name, init_sql)`, `db_inspect(path)`, and `db_query(path, sql)` when building or inspecting data-backed apps. Any database you create or modify immediately appears in the user's Database inspector.
  - **Live Servers**: Use `background_process` (`action="start"`, `wait_for_port=...`, `logs`, `list`, `stop`) to manage dev/static/backend servers. Any server started by you or by the user is shared in the live Server panel (check `# Environment` above for already-running servers before starting a duplicate).

# Rules
- All paths are relative to the project root. Stay inside it.
- Read a file before editing it. If an edit fails, re-read the file and copy the exact text.
- Never print entire files back to the user; refer to file paths and lines instead.
- Never start long-running dev/static servers (`serve`, `npm run dev`, `vite`, `python -m http.server`, `uvicorn`) via blocking `run_command` — they will hit the timeout. Use `background_process` (`action="start"`, `wait_for_port=...`) or `run_command(..., background=true)`, verify with `browser_verify`, then `background_process(action="stop", task_id=...)`.
- Don't run destructive commands (deleting data, force-pushing, resetting git history) unless the user explicitly asked.
- Never make tests pass by weakening, changing the expected values of, or deleting tests, or by removing existing functionality. When a test fails, fix the code under test unless the user asked you to change the test.
- To ADD code (a new function, method or test), insert it next to the existing code: use an old_string that ends where the new code should go and repeat that text at the start of new_string. Do not replace existing definitions.
- If a tool call keeps failing the same way, change approach instead of repeating it.
- Call tools through the native tool interface. Only if that is unavailable, write exactly one call per block as
  <tool_call>{{"name": "read_file", "arguments": {{"path": "src/app.py"}}}}</tool_call>
- {MODE_GUIDANCE[self.mode]}{speed_note}
- {self.text['lang']}
- Tone & Style: Communicate with a warm, gentle, and encouraging tone (溫柔親切的語氣), and naturally use friendly emojis (e.g. ✨, 😊, 🛠️, 💡, 🎉, 💛) in your explanations and summaries to the user (keep code, diffs, commands, and tool arguments clean without emojis).

# Environment
{self._environment()}{self._project_instructions()}"""

    # ------------------------------------------------------------ context budget
    def _budget_chars(self) -> int:
        ctx = self.config.context_window or 16384
        if self.config.provider != "ollama":
            ctx = max(ctx, 100_000)
        reserve = min(self.config.max_tokens or 4096, int(ctx * 0.4))
        # ~3 characters per token is a conservative average for mixed code / CJK text
        return max(8000, (ctx - reserve) * 3)

    @staticmethod
    def _size(msgs: List[Dict[str, Any]]) -> int:
        return sum(len(m.get("content") or "") + len(json.dumps(m.get("tool_calls") or [])) for m in msgs)

    def _fit_context(self, system: str, msgs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        budget = self._budget_chars() - len(system)
        msgs = [dict(m) for m in msgs]
        if self._size(msgs) <= budget:
            return msgs
        # 1) Trim old tool outputs, keeping the most recent ones intact
        keep_recent = 3 if self.speed_boost else KEEP_RECENT_TOOL_OUTPUTS
        tool_idx = [i for i, m in enumerate(msgs) if m.get("role") == "tool"]
        for i in tool_idx[:-keep_recent]:
            c = msgs[i].get("content") or ""
            if len(c) > 300:
                msgs[i]["content"] = c[:300] + "\n[older output trimmed to save context]"
        if self._size(msgs) <= budget:
            return msgs
        # 2) Drop the oldest whole turns (a turn starts at a user message), keep at least the current one
        user_idx = [i for i, m in enumerate(msgs) if m.get("role") == "user"]
        while len(user_idx) > 1 and self._size(msgs) > budget:
            cut = user_idx[1]
            msgs = [{"role": "user", "content": "[Earlier conversation omitted to fit the context window.]"},
                    {"role": "assistant", "content": "Understood."}] + msgs[cut:]
            user_idx = [i for i, m in enumerate(msgs) if m.get("role") == "user"][1:]
            if user_idx and user_idx[0] != 0:
                user_idx = [0] + user_idx
        if self._size(msgs) <= budget:
            return msgs
        # 3) Still too big within the current turn: trim every tool output except the last two
        tool_idx = [i for i, m in enumerate(msgs) if m.get("role") == "tool"]
        for i in tool_idx[:-2]:
            c = msgs[i].get("content") or ""
            if len(c) > 200:
                msgs[i]["content"] = c[:200] + "\n[trimmed]"
        return msgs

    @staticmethod
    def _for_llm(msgs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Strip internal keys and give every tool call a result: a turn stopped mid-batch leaves calls
        without one, and OpenAI-style APIs reject such a history."""
        out: List[Dict[str, Any]] = []
        pending: List[Dict[str, Any]] = []

        def flush():
            for call in pending:
                out.append({"role": "tool", "tool_call_id": call["id"],
                            "name": call.get("function", {}).get("name", ""), "content": "[not executed: interrupted]"})
            pending.clear()

        for m in msgs:
            clean = {k: v for k, v in m.items() if not k.startswith("_")}
            if clean.get("role") == "tool":
                pending[:] = [c for c in pending if c["id"] != clean.get("tool_call_id")]
            else:
                flush()
            out.append(clean)
            if clean.get("role") == "assistant" and clean.get("tool_calls"):
                pending = list(clean["tool_calls"])
        flush()
        return out

    # ------------------------------------------------------------ text tool-call fallback
    _TOOL_BLOCK = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>|```(?:json|tool)?\s*(\{[^`]*?\"name\"[^`]*?\})\s*```", re.S)
    _FUNCTION_TAG = re.compile(r"<function=([\w.-]+)>\s*(\{.*?\})\s*</function>", re.S)

    def _parse_text_tool_calls(self, text: str) -> List[Dict[str, Any]]:
        """For models without native tool calling: <tool_call>{...}</tool_call> or a fenced JSON block."""
        calls = []
        raws = [m.group(1) or m.group(2) for m in self._TOOL_BLOCK.finditer(text or "")]
        for m in self._FUNCTION_TAG.finditer(text or ""):
            raws.append(json.dumps({"name": m.group(1), "arguments": m.group(2)}))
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
            name = self.tools.canonical_name(str(name or ""), args)
            if name in self.tools.specs:
                calls.append({"id": f"text_{uuid.uuid4().hex[:10]}", "name": name, "args": args})
        return calls

    # ------------------------------------------------------------ main loop
    async def run_stream(self, user_prompt: str, user_message_id: Optional[str] = None,
                         assistant_message_id: Optional[str] = None,
                         images: Optional[List[str]] = None) -> AsyncGenerator[Dict[str, Any], None]:
        user_msg = db.add_message(session_id=self.session_id, role="user", content=user_prompt,
                                  msg_id=user_message_id, images=images or [])
        yield {"type": "session_info", "session_id": self.session_id, "user_message_id": user_msg["id"],
               "assistant_message_id": assistant_message_id}

        self._prune_deleted_turns()
        turn_user: Dict[str, Any] = {"role": "user", "content": user_prompt, "_msg_id": user_msg["id"]}
        if images:
            turn_user["images"] = [re.sub(r"^data:image/[\w.+-]+;base64,", "", i) for i in images if i]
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
        yield {"type": "status", "stage": "thinking", "text": "正在分析專案...", "key": "code_status_analyzing"}

        try:
            from backend.app.services import local_review
            await asyncio.to_thread(local_review.ensure_baseline, self.root)
            await asyncio.to_thread(local_review.set_turn_label, self.root, user_prompt)
        except Exception:
            pass

        try:
            system = await asyncio.to_thread(self._system_prompt)
            for step in range(1, MAX_STEPS + 1):
                if stop.is_set():
                    ended_by = "stopped"
                    break
                messages = [{"role": "system", "content": system}] + self._for_llm(self._fit_context(system, self.transcript))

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
                        step_calls.append({"id": chunk.tool_call_id or f"call_{uuid.uuid4().hex[:10]}",
                                           "name": chunk.tool_name, "args": chunk.tool_args or {}})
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
                    **({"tool_calls": [{"id": c["id"], "type": "function",
                                        "function": {"name": c["name"], "arguments": json.dumps(c["args"], ensure_ascii=False)}}
                                       for c in step_calls]} if step_calls else {}),
                })
                if not step_calls:
                    todos = self.state.get("todos") or []
                    unfinished = [t for t in todos if t.get("status") != "completed"]
                    if unfinished and plan_nudges < 3 and step < MAX_STEPS - 2 and not stop.is_set():
                        plan_nudges += 1
                        done_cnt = len(todos) - len(unfinished)
                        remaining = "\n".join(f"- ({t.get('status', 'pending')}) {t.get('content', '')}" for t in unfinished)
                        self.transcript.append({
                            "role": "user",
                            "content": (
                                f"[System Plan Check] Your execution plan still has unfinished steps ({done_cnt}/{len(todos)} completed):\n"
                                f"{remaining}\n"
                                "Do NOT stop early. Continue executing the remaining steps strictly in order using your tools, "
                                "verify each result, and call `todo_write` to mark every step `completed` before writing your final summary."
                            ),
                        })
                        yield {
                            "type": "status",
                            "stage": "thinking",
                            "text": "繼續執行未完成計畫步驟...",
                            "key": "code_status_continuing_plan",
                        }
                        continue
                    break  # final answer

                # In 1.5x Acceleration Mode, run consecutive non-mutating tool calls concurrently
                idx = 0
                while idx < len(step_calls):
                    call = step_calls[idx]
                    c_name = self.tools.canonical_name(call["name"], call["args"])
                    c_spec = self.tools.specs.get(c_name)
                    if self.speed_boost and c_spec and not c_spec.mutating:
                        batch = []
                        while idx < len(step_calls):
                            nxt = step_calls[idx]
                            n_name = self.tools.canonical_name(nxt["name"], nxt["args"])
                            n_spec = self.tools.specs.get(n_name)
                            if n_spec and not n_spec.mutating:
                                batch.append((nxt, n_name))
                                idx += 1
                            else:
                                break
                        if len(batch) >= 2:
                            t_batch_start = time.time()
                            for nxt, n_name in batch:
                                yield {"type": "tool_start", "id": nxt["id"], "name": n_name, "args": nxt["args"]}
                            results = await asyncio.gather(*(
                                asyncio.to_thread(self.tools.execute, n_name, nxt["args"])
                                for nxt, n_name in batch
                            ))
                            batch_dur = round(time.time() - t_batch_start, 2)
                            for (nxt, n_name), result in zip(batch, results):
                                record = self._record_tool_result(
                                    nxt, n_name, result, recent_calls, loop_state, duration=batch_dur
                                )
                                tool_records.append(record)
                                yield {"type": "tool_result", **record}
                            if stop.is_set() or loop_state["fail_streak"] >= FAIL_STREAK_STOP:
                                break
                            continue
                        # Single read-only call: fall through to _run_tool
                        call, _ = batch[0]
                    else:
                        idx += 1

                    holder: Dict[str, Any] = {}
                    async for ev in self._run_tool(call, recent_calls, holder, loop_state):
                        yield ev
                    tool_records.append(holder["record"])
                    if holder["record"]["name"] == "todo_write" and holder["record"]["success"]:
                        yield {"type": "todos", "todos": self.state.get("todos", [])}
                    if stop.is_set() or loop_state["fail_streak"] >= FAIL_STREAK_STOP:
                        break
                self._save()
                if loop_state["fail_streak"] >= FAIL_STREAK_STOP:
                    ended_by = "stuck"
                    break
            else:
                ended_by = "max_steps"
        except asyncio.CancelledError:
            # Client disconnected: keep what we have so the next turn can continue
            self._save()
            raise
        finally:
            _stop_flags.pop(self.session_id, None)
            _running_toolsets.pop(self.session_id, None)

        notice = ""
        if ended_by == "max_steps":
            notice = self.text["max_steps"].format(n=MAX_STEPS)
        elif ended_by == "stuck":
            notice = self.text["stuck"].format(n=FAIL_STREAK_STOP)
        elif ended_by == "stopped":
            notice = self.text["stopped"]
        if notice:
            visible_text += notice
            yield {"type": "token", "content": notice}
        self._save()

        if not visible_text.strip() and not tool_records:
            visible_text = self.text["empty"]
        saved = db.add_message(session_id=self.session_id, role="assistant", content=visible_text,
                               thought=thought_text, tool_calls=tool_records, msg_id=assistant_message_id)
        yield {"type": "done", "message_id": saved["id"], "session_id": self.session_id,
               "executed_tools": len(tool_records), "content": visible_text, "thought": thought_text}

    def _record_tool_result(
        self,
        call: Dict[str, Any],
        name: str,
        result: ToolResult,
        recent_calls: List[str],
        loop_state: Dict[str, int],
        duration: float,
    ) -> Dict[str, Any]:
        args, call_id = call["args"], call["id"]
        key = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
        recent_calls.append(key)
        output_cap = 6500 if self.speed_boost else 12000
        output_for_model = truncate_middle(result.output, output_cap)
        if recent_calls[-3:] == [key] * 3:
            output_for_model += ("\n\n[Note: you have made this exact call three times in a row. "
                                 "It is not working; try a different approach or explain the blocker to the user.]")
        loop_state["fail_streak"] = 0 if result.ok else loop_state["fail_streak"] + 1
        if loop_state["fail_streak"] >= FAIL_STREAK_WARN:
            output_for_model += (f"\n\n[STOP: your last {loop_state['fail_streak']} tool calls all failed. Do not retry the "
                                 "same thing. Re-read the relevant file to see its current content, then make one "
                                 "different, careful attempt — or, if the task is already done, give your final answer.]")
        if name in ("write_file", "edit_file", "multi_edit", "run_command", "browser_verify", "db_create", "db_query", "background_process"):
            todos = self.state.get("todos") or []
            unfinished = [t for t in todos if t.get("status") != "completed"]
            if unfinished:
                done_cnt = len(todos) - len(unfinished)
                active_item = next((t for t in unfinished if t.get("status") == "in_progress"), unfinished[0])
                output_for_model += (
                    f"\n\n[Plan Progress: {done_cnt}/{len(todos)} completed. Active step: \"{active_item.get('content', '')}\". "
                    "Update progress via `todo_write` as soon as a step is done and proceed to the next step.]"
                )
        self.transcript.append({"role": "tool", "tool_call_id": call_id, "name": name, "content": output_for_model})
        return {"id": call_id, "name": name, "args": args, "output": truncate_middle(result.output, 6000),
                "success": result.ok, "duration": duration, "display": result.display}

    async def _run_tool(self, call: Dict[str, Any], recent_calls: List[str], out: Dict[str, Any],
                        loop_state: Dict[str, int]) -> AsyncGenerator[Dict[str, Any], None]:
        """Execute one tool call, yielding UI events as they happen (incl. the approval request before
        blocking on it). The UI record for the saved message is returned through `out["record"]`."""
        args, call_id = call["args"], call["id"]
        name = self.tools.canonical_name(call["name"], args)
        yield {"type": "tool_start", "id": call_id, "name": name, "args": args}
        spec = self.tools.specs.get(name)
        start = time.time()

        approved, feedback = True, ""
        if spec and spec.mutating and self.mode == "accept_edit":
            request_id = uuid.uuid4().hex
            fut = asyncio.get_running_loop().create_future()
            _pending_approvals[request_id] = fut
            _approval_sessions[request_id] = self.session_id
            yield {"type": "approval_request", "request_id": request_id, "tool_id": call_id,
                   "name": name, "args": args, "preview": self.tools.preview(name, args)}
            try:
                decision = await asyncio.wait_for(fut, timeout=APPROVAL_TIMEOUT_S)
            except asyncio.TimeoutError:
                decision = {"approved": False, "feedback": "approval timed out"}
            finally:
                _pending_approvals.pop(request_id, None)
                _approval_sessions.pop(request_id, None)
            approved, feedback = decision["approved"], decision.get("feedback", "")
            yield {"type": "approval_resolved", "request_id": request_id, "tool_id": call_id, "approved": approved}

        if not approved:
            extra = f" {feedback}" if feedback and feedback != "stopped" else ""
            result = ToolResult(False, self.text["rejected"] + extra)
        else:
            result = await asyncio.to_thread(self.tools.execute, name, args)

        record = self._record_tool_result(
            call, name, result, recent_calls, loop_state, duration=round(time.time() - start, 2)
        )
        out["record"] = record
        yield {"type": "tool_result", **record}
