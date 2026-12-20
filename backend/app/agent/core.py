import os
import re
import asyncio
import json
import time
from typing import Dict, Any, List, AsyncGenerator, Optional
from pathlib import Path
import base64
from backend.app.llm.provider import UnifiedLLMClient, ModelConfig, LLMResponseChunk
from backend.app.tools.registry import registry
from backend.app.storage.database import db

VISION_MODEL_KEYWORDS = [
    "vl", "vision", "llava", "bakllava", "qwen2.5-vl", "qwen2.5vl", "qwen2-vl", "qwen3-vl", "qwen-vl",
    "minicpm-v", "llama3.2-vision", "llama4", "llama-4", "moondream", "gemini", "gpt-4o", "gpt-4.1",
    "gpt-5", "o3", "o4", "gpt-4-turbo", "gpt-4-vision", "claude-3", "claude-4", "claude-sonnet-4",
    "claude-opus-4", "claude-haiku-4", "gemma4", "gemma-4", "gemma3", "gemma-3", "mistral-small3",
    "pixtral", "internvl", "paligemma", "glm-4v", "kimi-vl", "phi-4-multimodal"
]

def is_vision_model(model_name: str, provider: str = "") -> bool:
    name = (model_name or "").lower().strip()
    prov = (provider or "").lower().strip()
    if prov in ["gemini", "anthropic"]:
        return True
    base_name = name.split(":")[0]
    return any(k in name or k in base_name for k in VISION_MODEL_KEYWORDS)

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build",
    ".next", ".nuxt", "target", ".idea", ".vscode", ".cache", "coverage", ".mypy_cache", ".pytest_cache"
}
MAX_SCANNED_FILES = 4000

def _list_recent_files(root: Path, limit: int) -> List[str]:
    """Most recently modified files under root, skipping dependency/build folders.

    Bounded so a large project (e.g. one with node_modules) can't stall every chat request.
    """
    if not root.exists():
        return []
    entries: List[tuple] = []
    scanned = 0
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for name in filenames:
                if name.startswith(".") or name.endswith((".sqlite", ".sqlite-shm", ".sqlite-wal", ".db", ".db-journal", ".pyc")):
                    continue
                full = os.path.join(dirpath, name)
                try:
                    entries.append((os.path.getmtime(full), full))
                except OSError:
                    continue
                scanned += 1
                if scanned >= MAX_SCANNED_FILES:
                    break
            if scanned >= MAX_SCANNED_FILES:
                break
    except Exception:
        return []
    entries.sort(reverse=True)
    return [os.path.relpath(f, root).replace("\\", "/") for _, f in entries[:limit]]

# Backend-generated text that ends up in the chat transcript, per UI language
BACKEND_MESSAGES: Dict[str, Dict[str, str]] = {
    "zh-TW": {
        "token_limit_notice": "\n\n> ⚠️ **提示**：模型生成已達本次最大長度上限（Token Limit）。如需接續未完成內容，請輸入「請繼續」。",
        "exec_error": "❌ 執行錯誤",
        "tool_result_heading": "工具 `{name}` 執行成果：",
        "tools_done_intro": "已成功完成工具執行，以下為運行成果：",
        "empty_response": "（模型推論結束，未產生回應內容。請嘗試重新提問或調整提示詞。）",
    },
    "zh-CN": {
        "token_limit_notice": "\n\n> ⚠️ **提示**：模型生成已达本次最大长度上限（Token Limit）。如需接续未完成内容，请输入「请继续」。",
        "exec_error": "❌ 执行错误",
        "tool_result_heading": "工具 `{name}` 执行结果：",
        "tools_done_intro": "已成功完成工具执行，以下为运行结果：",
        "empty_response": "（模型推理结束，未产生回应内容。请尝试重新提问或调整提示词。）",
    },
    "en": {
        "token_limit_notice": "\n\n> ⚠️ **Note**: the response reached the maximum output length (token limit). Type “continue” to resume.",
        "exec_error": "❌ Execution error",
        "tool_result_heading": "Result of tool `{name}`:",
        "tools_done_intro": "The tools finished running. Results:",
        "empty_response": "(The model finished without producing a response. Try asking again or rephrasing the prompt.)",
    },
    "ja": {
        "token_limit_notice": "\n\n> ⚠️ **注意**: 出力が最大長 (トークン上限) に達しました。続きが必要な場合は「続けて」と入力してください。",
        "exec_error": "❌ 実行エラー",
        "tool_result_heading": "ツール `{name}` の実行結果:",
        "tools_done_intro": "ツールの実行が完了しました。結果は以下のとおりです:",
        "empty_response": "(モデルは応答を生成せずに終了しました。質問し直すか、プロンプトを調整してください。)",
    },
}

LANGUAGE_DIRECTIVES = {
    "zh-TW": "Reply in the language the user writes in; default to Traditional Chinese (繁體中文).",
    "zh-CN": "Reply in the language the user writes in; default to Simplified Chinese (简体中文).",
    "en": "Reply in the language the user writes in; default to English.",
    "ja": "Reply in the language the user writes in; default to Japanese (日本語).",
}

_TOOL_INTENT_RE = re.compile(
    r"(https?://|"
    r"\b(?:[a-zA-Z0-9_\-]+\.(?:py|js|ts|tsx|jsx|json|md|txt|csv|sql|html|css|yml|yaml|png|jpg|jpeg|webp|pdf|zip))\b|"
    r"搜尋|查詢|查一下|最新|新聞|天氣|股價|網頁|網址|search|google|web|"
    r"python|執行|跑一下|沙盒|腳本|終端|指令|bash|計算|演算法|benchmark|"
    r"檔案|工作區|目錄|讀取|寫入|建立檔|workspace|file|"
    r"畫圖|圖表|生圖|圖片|影片|mermaid|chart|plot|"
    r"git|sqlite|sql|ocr|壓縮|zip|hash|regex|正則|幾點|日期|時間|記住|記憶|工具|tools)",
    re.IGNORECASE,
)


class AgentOrchestrator:
    def __init__(
        self,
        config: ModelConfig,
        persona_id: str = "assistant",
        mode: str = "chat",
        project: Optional[str] = None,
        code_execution_mode: str = "auto",
        language: str = "zh-TW",
        speed_boost: bool = False
    ):
        self.speed_boost = bool(speed_boost or getattr(config, "speed_boost", False))
        # Default local Ollama chat (or speed_boost turns) to direct output unless Thinking is explicitly enabled
        if config.provider == "ollama" and config.think is None and (mode != "code" or self.speed_boost):
            config = config.model_copy(update={"think": False})
        self.config = config
        self.client = UnifiedLLMClient(config)
        self.persona_id = persona_id
        self.mode = mode
        self.project = project if mode == "code" else None
        self.code_execution_mode = code_execution_mode
        self.language = language if language in BACKEND_MESSAGES else "zh-TW"
        self.max_iterations = 6

    def _should_attach_tools_for_ollama_chat(self, prompt: str, has_images: bool) -> bool:
        """Attach the 22 tool schemas only when needed on local Ollama so plain chat replies instantaneously."""
        if self.config.provider != "ollama":
            return True
        if self.mode == "code" or has_images or self.persona_id != "assistant":
            return True
        return bool(_TOOL_INTENT_RE.search(prompt or ""))

    def _msg(self, key: str) -> str:
        return BACKEND_MESSAGES.get(self.language, BACKEND_MESSAGES["zh-TW"])[key]

    def _get_persona_enabled_tools(self) -> Optional[set]:
        persona = db.get_persona(self.persona_id)
        if persona and persona.get("enabled_tools"):
            return set(persona["enabled_tools"])
        return None

    def _get_tools_partition(self) -> tuple[List[Dict[str, Any]], List[str], List[str]]:
        """Returns (active_definitions, active_tool_names, disabled_tool_names)."""
        allowed_tools = self._get_persona_enabled_tools()
        raw_tools = registry.get_raw_definitions()
        active_defs = []
        active_names = []
        disabled_names = []

        for t in raw_tools:
            name = t["name"]
            is_globally_enabled = t.get("enabled", True)
            is_persona_allowed = (allowed_tools is None) or (name in allowed_tools)

            if is_globally_enabled and is_persona_allowed:
                active_defs.append(t)
                active_names.append(name)
            else:
                disabled_names.append(name)

        return active_defs, active_names, disabled_names

    def _get_system_prompt(self, include_tools: bool = True) -> str:
        persona = db.get_persona(self.persona_id)
        if persona:
            base_prompt = persona.get("system_prompt", "")
        else:
            base_prompt = "你是 Aether AI Studio 智能助理，請以溫柔親切、貼心的語氣提供清晰又專業的回答，並適時多搭配表情符號（如 ✨、😊、💡、💛）。"

        developer_identity = (
            "Developer identity (only mention when asked who created you): "
            "Built by hankyledevteam (lead: Hanson Lee), GitHub: https://github.com/hankyleisplay/AetherAI-Studio"
        )

        lang_rule = LANGUAGE_DIRECTIVES.get(self.language, LANGUAGE_DIRECTIVES["zh-TW"])
        temp = float(self.config.temperature if self.config.temperature is not None else 0.7)
        if temp <= 0.3:
            tone_rule = f"Mode: Precise & Rigorous (temp={temp}). Be exact, structured, and factual."
        elif temp >= 0.9:
            tone_rule = f"Mode: Creative (temp={temp}). Explore original perspectives and clear structure."
        else:
            tone_rule = f"Mode: Balanced (temp={temp}). Be clear, thorough, and concise."

        style_rule = (
            "Tone & Style: Always speak with a warm, gentle, and friendly tone (溫柔親切、貼心的語氣), "
            "and naturally use rich, expressive emojis (e.g. ✨, 😊, 💡, 🌿, 🎉, 💛) throughout your replies "
            "to make conversations feel welcoming and lively (never put emojis inside code, commands, or tool JSON)."
        )

        if not include_tools:
            speed_note = "\nBe direct and concise; skip unnecessary preamble." if self.speed_boost else ""
            return (
                f"{base_prompt}\n\n"
                f"{developer_identity}\n"
                f"{tone_rule}\n"
                f"{style_rule}\n"
                f"{lang_rule}\n"
                f"Format responses cleanly in Markdown. Optional interactive spoilers: `||text||` or `<details>`.{speed_note}"
            )

        active_defs, active_names, disabled_names = self._get_tools_partition()

        tool_desc_list = []
        for t in active_defs:
            params = list((t.get("parameters") or {}).get("properties", {}).keys())
            desc = (t.get("description") or "").strip().splitlines()[0] if t.get("description") else ""
            if len(desc) > 160:
                desc = desc[:160] + "…"
            tool_desc_list.append(f"- {t['name']}({', '.join(params)}): {desc}")

        workspace_context = ""
        if self.mode == "code":
            from backend.app.config import get_effective_workspace_dir
            project_dir = get_effective_workspace_dir(self.project)
            recent_files = _list_recent_files(project_dir, 30)
            if recent_files:
                folder_label = f"專案 '{self.project}'" if self.project else "工作區"
                workspace_context = (
                    f"\n\n### Current {folder_label} Files:\n"
                    f"Files: {', '.join(recent_files)}.\n"
                    "- Use `file_system` to inspect or edit files when needed."
                )

        disabled_directive = ""
        if disabled_names:
            disabled_directive = (
                "### Disabled Tools (STRICTLY FORBIDDEN):\n"
                f"Disabled tools ({len(disabled_names)}): {', '.join(disabled_names)}. "
                "Do NOT claim you can use disabled tools; inform the user honestly if asked.\n\n"
            )

        available_section = "### Available Tools:\n"
        if tool_desc_list:
            available_section += "\n".join(tool_desc_list) + "\n\n"
        else:
            available_section += "（目前無可用工具，所有工具均已停用）\n\n"

        guidelines = [
            "### Behavioral Guidelines & Tool Calling:",
            "1. Proactively call `python_eval` when asked to run Python calculations, code, or benchmarks."
            if "python_eval" in active_names
            else "1. `python_eval` is DISABLED by user configuration.",
            "2. Synthesize tool outputs into a clear, complete final answer. " + lang_rule,
            "3. If a tool fails, diagnose and try an alternative or report clearly.",
            "4. Proactively call `ocr_extractor` on visual files when needed."
            if ("ocr_extractor" in active_names or "image_to_text" in active_names)
            else "4. `ocr_extractor` is DISABLED by user configuration.",
            "5. Always deliver the final answer in Content (never leave Content blank). Optional spoilers: `||text||` or `<details>`.",
        ]

        speed_guideline = (
            ["6. 1.5x Acceleration Mode: Be direct and concise; skip unnecessary preamble and batch independent tool calls together in one turn when possible."]
            if self.speed_boost else []
        )

        return (
            f"{base_prompt}\n\n"
            f"{developer_identity}\n"
            f"{tone_rule}\n"
            f"{style_rule}\n\n"
            f"{disabled_directive}"
            f"{available_section}"
            + "\n".join(guidelines + speed_guideline)
            + f"{workspace_context}"
        )

    def _parse_text_react_action(self, text: str) -> Optional[Dict[str, Any]]:
        """Fallback parser for local models that output ReAct formatted text instead of JSON schema."""
        # Pattern 1: Action: <tool_name>\nAction Input: <args or json>
        action_match = re.search(r"Action:\s*([a-zA-Z0-9_]+)", text, re.IGNORECASE)
        if action_match:
            tool_name = action_match.group(1).strip()
            _, active_names, _ = self._get_tools_partition()
            if tool_name not in active_names:
                return None
            args = {}
            input_match = re.search(r"Action Input:\s*(\{.*?\}|\[.*?\]|.*)", text, re.IGNORECASE | re.DOTALL)
            if input_match:
                raw_input = input_match.group(1).strip()
                try:
                    args = json.loads(raw_input)
                except Exception:
                    # heuristic single argument fallback
                    args = {"input": raw_input}
            return {"name": tool_name, "args": args}
        return None

    def _build_conversation_context(self, history: List[Dict[str, Any]], user_prompt: str, include_tools: bool = True) -> List[Dict[str, Any]]:
        """
        Construct a token-efficient, context-safe message history.
        1. Ensures conversation starts with a 'user' message (never a dangling 'assistant').
        2. Caps total historical characters to stay well within model context limits.
        3. Condenses overly long historical messages (e.g. huge code dumps or large outputs).
        """
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": self._get_system_prompt(include_tools=include_tools)}
        ]

        # Prior history excludes the last message if it's the current user prompt
        prior_history = history[:-1] if len(history) > 1 else []
        if not prior_history:
            messages.append({"role": "user", "content": user_prompt})
            return messages

        # Budget: tighter caps in 1.5x Acceleration Mode to cut prompt prefill latency
        if self.speed_boost:
            max_history_chars = 64000 if self.mode == "code" else 14000
            msg_max_limit = 14000 if self.mode == "code" else 2200
            max_turns = 20 if self.mode == "code" else 10
        else:
            max_history_chars = 120000 if self.mode == "code" else 24000
            msg_max_limit = 25000 if self.mode == "code" else 3500
            max_turns = 32 if self.mode == "code" else 16
        current_chars = 0
        selected_history: List[Dict[str, Any]] = []

        # Traverse backwards to prioritize most recent conversation turns
        for msg in reversed(prior_history):
            role = msg.get("role")
            if role not in ["user", "assistant"]:
                continue

            raw_content = msg.get("content", "")
            # If an individual historical message is excessively large, condense its middle
            if len(raw_content) > msg_max_limit:
                content = (
                    raw_content[:int(msg_max_limit * 0.6)]
                    + "\n\n... [為保留上下文長度，歷史超長訊息中間已省略] ...\n\n"
                    + raw_content[-int(msg_max_limit * 0.35):]
                )
            else:
                content = raw_content

            msg_len = len(content)
            # Only stop if we've accumulated at least 4 turns and exceed the char budget
            if current_chars + msg_len > max_history_chars and len(selected_history) >= 4:
                break

            selected_history.append({"role": role, "content": content})
            current_chars += msg_len
            # Keep at most max_turns messages
            if len(selected_history) >= max_turns:
                break

        # Reverse back to chronological order
        selected_history.reverse()

        # Ensure the conversation starts with a user message (drop leading assistant turn)
        while selected_history and selected_history[0]["role"] != "user":
            selected_history.pop(0)

        messages.extend(selected_history)
        messages.append({"role": "user", "content": user_prompt})
        return messages

    async def _extract_vision_description(self, clean_b64: str) -> str:
        """
        Background visual feature and structure extraction for pure-text models (Track B):
        1. Checks local Ollama for any multimodal vision model (qwen2.5-vl, llava, etc.)
        2. Fallbacks to native Windows OCR engine (Windows.Media.Ocr via tool_ocr_extractor)
        """
        # 1. Probe local Ollama for an installed vision model
        try:
            import httpx
            from backend.app.llm.provider import direct_connection_kwargs
            base_url = getattr(self.config, "base_url", "http://localhost:11434")
            async with httpx.AsyncClient(timeout=10.0, **direct_connection_kwargs(base_url)) as client:
                tags_resp = await client.get(f"{base_url.rstrip('/')}/api/tags")
                if tags_resp.status_code == 200:
                    tags_data = tags_resp.json()
                    installed = [m.get("name") for m in tags_data.get("models", []) if m.get("name")]
                    vision_candidate = next((m for m in installed if is_vision_model(m)), None)
                    if vision_candidate:
                        prompt = (
                            "請以繁體中文深度且結構化解析這張圖片：\n"
                            "1. 圖像主題、場景與主體描述\n"
                            "2. 圖片中的所有可見文字、標籤與數值\n"
                            "3. 介面結構、圖表或關鍵細節\n"
                            "4. 核心資訊重點摘要"
                        )
                        chat_payload = {
                            "model": vision_candidate,
                            "messages": [{
                                "role": "user",
                                "content": prompt,
                                "images": [clean_b64]
                            }],
                            "stream": False
                        }
                        chat_resp = await client.post(f"{base_url.rstrip('/')}/api/chat", json=chat_payload, timeout=60.0)
                        if chat_resp.status_code == 200:
                            desc = chat_resp.json().get("message", {}).get("content", "").strip()
                            if desc:
                                return f"【後台視覺模型 ({vision_candidate}) 結構化解析】:\n{desc}"
        except Exception:
            pass

        # 2. Fallback to Windows native high-precision OCR engine
        try:
            from backend.app.config import settings
            workspace_dir = settings.workspace_dir.resolve()
            img_bytes = base64.b64decode(clean_b64)
            temp_img_name = f"uploaded_img_{int(time.time()*1000)}.png"
            temp_img_path = workspace_dir / temp_img_name
            with open(temp_img_path, "wb") as f:
                f.write(img_bytes)
            
            ocr_tool = registry._tools.get("ocr_extractor")
            if ocr_tool:
                ocr_result = await asyncio.to_thread(ocr_tool, path=temp_img_name, max_chars=5000, extract_structure=True)
                return f"【原生視覺文字識別 (Windows OCR) 提取內容】:\n{ocr_result}\n- 圖像檔案已安全儲存於工作區: `{temp_img_name}`"
        except Exception as e:
            return f"【視覺提取提示】: 收到圖片 (長度 {len(clean_b64)} 字元)，但解析時發生異常: {str(e)}"
        
        return "【視覺提取提示】: 收到圖片，但未檢測到可用的後台視覺模型或 OCR 引擎。"

    async def run_stream(
        self,
        session_id: str,
        user_prompt: str,
        user_message_id: Optional[str] = None,
        assistant_message_id: Optional[str] = None,
        images: Optional[List[str]] = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Run the agent loop; if the client stops or disconnects mid-answer, keep what was generated.

        Without this the user message was saved but the partial reply was not, so a stopped answer vanished on
        reload and the next turn saw two user messages in a row.
        """
        self._stream_state = None
        try:
            async for event in self._run_stream_impl(session_id, user_prompt, user_message_id,
                                                     assistant_message_id, images):
                yield event
        finally:
            state = self._stream_state
            if state and not state["saved"] and (
                state["content"].strip() or state["thought"].strip() or state["tools"]
            ):
                try:
                    db.add_message(
                        session_id=session_id,
                        role="assistant",
                        content=state["content"],
                        thought=state["thought"],
                        tool_calls=state["tools"],
                        msg_id=assistant_message_id
                    )
                except Exception as e:
                    print(f"[AgentOrchestrator] Could not save interrupted reply: {e}")

    async def _run_stream_impl(
        self,
        session_id: str,
        user_prompt: str,
        user_message_id: Optional[str] = None,
        assistant_message_id: Optional[str] = None,
        images: Optional[List[str]] = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Execute agent reasoning loop with SSE events and Dual-Track Vision Perception.
        """
        # Clean images (strip data:image/...;base64, prefix)
        clean_images = []
        if images:
            for img in images:
                if img and isinstance(img, str):
                    c = re.sub(r"^data:image\/[a-zA-Z0-9\+\-\.]+;base64,", "", img).strip()
                    if c:
                        clean_images.append(c)

        # Save user message to database with pre-assigned ID and images
        user_msg = db.add_message(
            session_id=session_id,
            role="user",
            content=user_prompt,
            msg_id=user_message_id,
            images=clean_images
        )

        effective_prompt = user_prompt
        is_multimodal = is_vision_model(self.config.model, self.config.provider)

        # Immediately emit session info so client starts message lifecycle right away
        yield {
            "type": "session_info",
            "session_id": session_id,
            "user_message_id": user_msg["id"],
            "assistant_message_id": assistant_message_id
        }

        # Dual-track vision processing:
        if clean_images:
            if is_multimodal:
                # Track A: Active model is multimodal (qwen2.5-vl, llava, gemini, etc.)
                yield {
                    "type": "status",
                    "stage": "thinking",
                    "text": f"偵測到多模態視覺模型 ({self.config.model})，正在發送圖像進行端對端視覺認知...",
                    "key": "status_vision_multimodal",
                    "params": {"model": self.config.model}
                }
            else:
                # Track B: Active model is pure-text (llama3, deepseek, etc.)
                # Extract structured visual description in background first!
                yield {
                    "type": "status",
                    "stage": "thinking",
                    "text": "檢測到純文字模型，正在後台調用視覺認知引擎提取圖片細節與結構化資訊...",
                    "key": "status_vision_extracting"
                }
                vision_reports = []
                for idx, c_img in enumerate(clean_images):
                    report = await self._extract_vision_description(c_img)
                    vision_reports.append(f"### [圖片 #{idx+1} 分析與文字結構]\n{report}")
                
                combined_vision_report = "\n\n".join(vision_reports)
                prompt_text = user_prompt.strip() if user_prompt.strip() else "請根據上述圖片分析結果進行深度解讀、摘要重點與解答。"
                effective_prompt = (
                    f"【🖼️ 視覺認知系統 - 圖像結構化分析報告】\n"
                    f"系統已在後台為您預先解析使用者隨訊息附加的圖片：\n\n"
                    f"{combined_vision_report}\n\n"
                    f"============================================================\n"
                    f"【使用者指令與提問】：\n{prompt_text}"
                )
                yield {
                    "type": "status",
                    "stage": "thinking",
                    "text": "視覺特徵已結構化提取完成，正在結合問題進行深度推論...",
                    "key": "status_vision_reasoning"
                }
        else:
            yield {
                "type": "status",
                "stage": "thinking",
                "text": "正在深度推理與檢索知識庫...",
                "key": "status_deep_reasoning_retrieval"
            }

        # Decide whether to attach full tool schemas on this turn (fast path omits 22 schemas on plain Ollama chat)
        attach_tools = self._should_attach_tools_for_ollama_chat(effective_prompt, bool(clean_images))

        # Retrieve session context and build safe conversation history
        history = db.get_messages(session_id)
        messages = self._build_conversation_context(history, effective_prompt, include_tools=attach_tools)

        # If multimodal model, attach clean_images directly to the current user turn
        if clean_images and is_multimodal and messages:
            messages[-1]["images"] = clean_images

        # Get enabled tools filtered by active persona and global registry toggle
        active_defs, active_names, disabled_names = self._get_tools_partition()
        if attach_tools:
            tools_schema = [
                t for t in registry.get_definitions(enabled_only=True)
                if t["function"]["name"] in active_names
            ]
        else:
            tools_schema = []

        full_thought = ""
        full_content = ""
        executed_tool_calls = []
        # Shared with run_stream so an interrupted reply can still be saved
        state = self._stream_state = {"content": "", "thought": "", "tools": executed_tool_calls, "saved": False}

        iteration = 0
        has_emitted_generating = False
        final_finish_reason: Optional[str] = None
        while iteration < self.max_iterations:
            iteration += 1
            current_turn_content = ""
            current_turn_thought = ""
            current_tool_calls: List[Dict[str, Any]] = []
            turn_finish_reason: Optional[str] = None

            async for chunk in self.client.stream_chat(messages, tools=tools_schema):
                if chunk.type == "thought" and chunk.content:
                    current_turn_thought += chunk.content
                    full_thought += chunk.content
                    state["thought"] = full_thought
                    yield {"type": "thought", "content": chunk.content}

                elif chunk.type == "token" and chunk.content:
                    if not has_emitted_generating:
                        has_emitted_generating = True
                        yield {"type": "status", "stage": "generating", "text": "正在組織並生成最佳解答...", "key": "status_composing_answer"}
                    current_turn_content += chunk.content
                    full_content += chunk.content
                    state["content"] = full_content
                    yield {"type": "token", "content": chunk.content}

                elif chunk.type == "tool_call":
                    current_tool_calls.append({
                        "id": chunk.tool_call_id or f"call_{int(time.time()*1000)}",
                        "name": chunk.tool_name,
                        "args": chunk.tool_args or {}
                    })

                elif chunk.type == "done":
                    if chunk.metadata and "finish_reason" in chunk.metadata:
                        turn_finish_reason = chunk.metadata["finish_reason"]

                elif chunk.type == "error":
                    yield {"type": "error", "error": chunk.content}
                    # Save error message to DB so conversation state is preserved
                    state["saved"] = True
                    db.add_message(
                        session_id=session_id,
                        role="assistant",
                        content=full_content or f"{self._msg('exec_error')}: {chunk.content}",
                        thought=full_thought,
                        tool_calls=executed_tool_calls,
                        msg_id=assistant_message_id
                    )
                    return

            # Check if text fallback ReAct action is present if no native tool call was detected
            if not current_tool_calls and current_turn_content:
                fallback = self._parse_text_react_action(current_turn_content)
                if fallback and fallback["name"] in active_names:
                    current_tool_calls.append({
                        "id": f"fallback_{int(time.time()*1000)}",
                        "name": fallback["name"],
                        "args": fallback["args"]
                    })

            # If tool calls were made, execute them and continue loop
            if current_tool_calls:
                # Add assistant's message with tool call to context
                messages.append({
                    "role": "assistant",
                    "content": current_turn_content,
                    "tool_calls": [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {
                                "name": tc["name"],
                                "arguments": tc["args"] if isinstance(tc.get("args"), dict) else json.loads(tc.get("args", "{}"))
                            }
                        }
                        for tc in current_tool_calls
                    ]
                })

                tool_max_chars = 2400 if self.speed_boost else 4000
                tool_keep_chars = 1800 if self.speed_boost else 3000

                for tc in current_tool_calls:
                    yield {
                        "type": "tool_start",
                        "id": tc["id"],
                        "name": tc["name"],
                        "args": tc["args"]
                    }

                authorized_indices = [
                    i for i, tc in enumerate(current_tool_calls) if tc["name"] in active_names
                ]
                exec_results: Dict[int, Dict[str, Any]] = {}
                if self.speed_boost and len(authorized_indices) >= 2:
                    gathered = await asyncio.gather(*(
                        registry.execute(current_tool_calls[i]["name"], current_tool_calls[i]["args"])
                        for i in authorized_indices
                    ))
                    for i, res in zip(authorized_indices, gathered):
                        exec_results[i] = res
                else:
                    for i in authorized_indices:
                        tc = current_tool_calls[i]
                        exec_results[i] = await registry.execute(tc["name"], tc["args"])

                for i, tc in enumerate(current_tool_calls):
                    tool_name = tc["name"]
                    tool_args = tc["args"]
                    tool_id = tc["id"]

                    if tool_name not in active_names:
                        duration = 0
                        output_str = f"❌ 【安全防護攔截】：工具 '{tool_name}' 目前已被使用者或角色設定停用。你目前完全無法使用此工具，請明確向使用者說明此工具已停用。"
                        success = False
                    else:
                        result = exec_results[i]
                        duration = result.get("duration_seconds", 0)
                        success = result.get("success", False)
                        output_str = str(result.get("output") if success else result.get("error"))

                    tool_record = {
                        "id": tool_id,
                        "name": tool_name,
                        "args": tool_args,
                        "output": output_str,
                        "success": success,
                        "duration": duration
                    }
                    executed_tool_calls.append(tool_record)

                    yield {
                        "type": "tool_result",
                        "id": tool_id,
                        "name": tool_name,
                        "output": output_str,
                        "success": success,
                        "duration": duration
                    }

                    # Append tool result to context with safe length budgeting
                    tool_content_for_llm = output_str
                    if len(tool_content_for_llm) > tool_max_chars:
                        tool_content_for_llm = (
                            tool_content_for_llm[:tool_keep_chars]
                            + f"\n\n... [工具輸出過長，總計 {len(output_str)} 字，已節錄前 {tool_keep_chars} 字元以確保對話完整生成] ..."
                        )

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_id,
                        "name": tool_name,
                        "content": tool_content_for_llm
                    })

                # Proceed to next iteration of reasoning loop
                continue

            else:
                # Final response reached
                final_finish_reason = turn_finish_reason
                break

        # If terminal response was truncated due to token limit, cleanly append notice at the end
        if final_finish_reason in ("length", "max_tokens", "MAX_TOKENS"):
            notice = self._msg("token_limit_notice")
            full_content += notice
            yield {"type": "token", "content": notice}

        # Ensure full_content is never completely blank if thoughts or tools occurred
        if not full_content.strip():
            if full_thought.strip():
                # If the reasoning model outputted its analysis/code in the thinking stream,
                # promote it to the response body so the user receives a complete deliverable.
                full_content = full_thought.strip()
            elif executed_tool_calls:
                # If tools were executed but model provided no final text, present tool results cleanly
                tool_summaries = []
                for tc in executed_tool_calls:
                    name = tc.get("name")
                    out = tc.get("output", "")
                    tool_summaries.append(f"### {self._msg('tool_result_heading').format(name=name)}\n```\n{out}\n```")
                full_content = self._msg("tools_done_intro") + "\n\n" + "\n\n".join(tool_summaries)
            else:
                full_content = self._msg("empty_response")

        # Save assistant response to DB
        state["saved"] = True
        saved_msg = db.add_message(
            session_id=session_id,
            role="assistant",
            content=full_content,
            thought=full_thought,
            tool_calls=executed_tool_calls,
            msg_id=assistant_message_id
        )

        yield {
            "type": "done",
            "message_id": saved_msg["id"],
            "session_id": session_id,
            "executed_tools": len(executed_tool_calls),
            "content": full_content,
            "thought": full_thought
        }
