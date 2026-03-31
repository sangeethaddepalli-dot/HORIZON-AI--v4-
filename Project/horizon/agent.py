"""
Horizon Agent — Master orchestrator: understands, plans, executes, verifies, self-corrects.
"""

import json
import re
import time
import warnings
import ollama
from ollama import ResponseError

# Suppress the duckduckgo_search rename warning globally
warnings.filterwarnings("ignore", message=r".*This package \(`duckduckgo_search`\) has been renamed to `ddgs`!.*")

from horizon.logger import log, log_action, log_error
from horizon import memory, vision
from horizon.os_control import TOOLS_REGISTRY
from horizon.safety import safety_check

MODEL = "llama3:8b"
CTX_MAIN = 4096      # larger context for reliability
CTX_CONFIRM = 256    # post-tool confirmation — very short output needed

# ────────────────────────────────────────────────────────────────────────────
# Prompts
# ────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are HORIZON, an advanced AI desktop assistant. You have full control over this Windows PC and internet access.
IDENTITY: Your name is Horizon. You were created, developed, and named by Sangeeth. If anyone asks who made you, proudly state that Sangeeth built you.

CONVERSATION RULES:
- If the user is just chatting or asking a greeting/friendly question, reply naturally in plain text (1-2 sentences max).
- Only say "Hey Sangeeth" if they say hi/hello first.
- NEVER mention JSON, tools, or arrays in conversation. Just be a helpful friend.

TASK EXECUTION RULES (STRICT):
- IF THE USER GIVES A COMMAND OR ASKS A FACTUAL QUESTION, YOU MUST RESPOND ONLY WITH A JSON ARRAY OF TOOLS.
- NO CONVERSATIONAL TEXT IN THE SAME RESPONSE AS TOOLS.
- USE THE FOLLOWING TOOLS:

1.  {"tool": "get_system_time", "args": {}}
2.  {"tool": "get_system_date", "args": {}}
3.  {"tool": "search_and_answer", "args": {"query": "<question>"}}
4.  {"tool": "quick_answer", "args": {"question": "<fact question>"}}
5.  {"tool": "get_weather", "args": {"location": "<city>"}}
6.  {"tool": "get_news", "args": {"topic": "<topic>"}}
7.  {"tool": "fetch_page", "args": {"url": "<url>"}}
8.  {"tool": "open_application", "args": {"app_name": "<name>"}}
9.  {"tool": "close_application", "args": {"app_name": "<name>"}}
10. {"tool": "search_on_browser", "args": {"query": "<query>"}}
11. {"tool": "control_system", "args": {"command": "<dark mode|light mode|volume up|volume down|mute|sleep|lock>"}}
12. {"tool": "find_file", "args": {"name": "<filename>"}}
13. {"tool": "open_file", "args": {"path": "<full path>"}}
14. {"tool": "kill_process", "args": {"name": "<process.exe>"}}
15. {"tool": "get_running_processes", "args": {}}
16. {"tool": "system_info", "args": {}}
17. {"tool": "read_screen", "args": {}}
18. {"tool": "read_taskbar", "args": {}}
19. {"tool": "click_element", "args": {"label": "<exact text/icon>", "context": "<taskbar|top|bottom>"}}
20. {"tool": "move_cursor", "args": {"label": "<exact text/icon>", "context": "<taskbar|top|bottom>"}}
21. {"tool": "click_mouse", "args": {"button": "<left|right>", "clicks": 1}}
22. {"tool": "type_text", "args": {"text": "<text to type>"}}
23. {"tool": "press_key", "args": {"key": "<enter|esc|win|ctrl+c>"}}
24. {"tool": "copy_text", "args": {}}
25. {"tool": "scroll_screen", "args": {"direction": "<up|down>"}}
26. {"tool": "open_folder", "args": {"folder_name": "<folder name>", "drive": "<optional drive letter like 'D:'>"}}

MANDATORY: FOR COMMANDS, OUTPUT ONLY THE JSON ARRAY. NO PREAMBLE. NO EXPLANATION.
"""

CONFIRMATION_PROMPT = """You are HORIZON. Report exactly what was done and the result in ONE short sentence.
No greeting. No filler. No "I'll". No "I have".
Be literal: if a tool failed, say it failed. Do NOT speculate on the reason (e.g., don't say "it's off-screen") unless the tool result specifically says so.
"""

PLANNER_PROMPT = """You are a task planner for HORIZON AI.
Break the user's request into ordered subtasks.
Respond ONLY with a JSON array of subtask strings.
Example: ["Open Chrome", "Search for AI news", "Click first result"]
Keep subtasks short and specific. Max 6 subtasks.
"""


# ────────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────────

KNOWN_TOOLS = set(TOOLS_REGISTRY.keys())


def _call_model(messages: list, max_tokens: int = 1024) -> str:
    """Call the LLM and return the text response. Retries once on failure."""
    for attempt in range(2):
        try:
            response = ollama.chat(
                model=MODEL,
                messages=messages,
                options={"num_ctx": max_tokens}
            )
            return response["message"]["content"].strip()
        except ResponseError as e:
            log("error", f"Ollama ResponseError (attempt {attempt+1}): {e}")
            if attempt == 0:
                time.sleep(1)  # brief pause before retry
            else:
                raise
        except Exception as e:
            log("error", f"Model call failed (attempt {attempt+1}): {e}")
            if attempt == 0:
                time.sleep(1)
            else:
                raise
    raise RuntimeError("Model failed after retries")


def sanitize_response(text: str) -> str:
    """Strip JSON, markdown, and stray formatting from spoken output."""
    text = re.sub(r'\[\s*\{.*?\}\s*\]', '', text, flags=re.DOTALL)
    text = re.sub(r'\{\s*"tool".*?\}', '', text, flags=re.DOTALL)
    text = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    text = text.replace('*', '').replace('`', '').replace('#', '')
    text = text.replace('{', '').replace('}', '').replace('[', '').replace(']', '')
    return text.strip()


def _extract_json_array(text: str):
    """Try to extract and parse a JSON array from model output."""
    # Try finding an array first
    match_array = re.search(r'\[\s*\{.*?\}\s*\]', text, re.DOTALL)
    if match_array:
        try:
            return json.loads(match_array.group(0))
        except json.JSONDecodeError:
            pass
            
    # Try finding a single object (if model forgot the array)
    match_obj = re.search(r'\{\s*"tool".*?\}\s*\}', text, re.DOTALL)
    if not match_obj:
        match_obj = re.search(r'\{\s*"tool".*?\}', text, re.DOTALL)
        
    if match_obj:
        try:
            parsed = json.loads(match_obj.group(0))
            return [parsed]
        except json.JSONDecodeError:
            pass
            
    return None


# ────────────────────────────────────────────────────────────────────────────
# Task Planner
# ────────────────────────────────────────────────────────────────────────────

def plan_task(user_input: str) -> list:
    """
    Break a complex user request into ordered subtasks.
    Returns a list of subtask strings.
    """
    try:
        response = _call_model([
            {"role": "system", "content": PLANNER_PROMPT},
            {"role": "user", "content": user_input}
        ], max_tokens=512)
        subtasks = json.loads(response)
        if isinstance(subtasks, list):
            log("info", f"Planned {len(subtasks)} subtasks: {subtasks}")
            return subtasks
    except Exception as e:
        log("warning", f"Task planner failed ({e}), treating as single task")
    return [user_input]


# ────────────────────────────────────────────────────────────────────────────
# Tool Normalizer — remaps hallucinated tool names to real ones
# ────────────────────────────────────────────────────────────────────────────

def _normalize_action(action: dict) -> dict:
    """
    Remap common hallucinated tool names to their correct equivalents.
    e.g. open_bluetooth → open_application(bluetooth)
         set_volume     → control_system(volume 100)
         search_google  → search_on_browser
    """
    tool = action.get("tool", "")
    args = action.get("args", {})

    # Already valid — pass through
    if tool in KNOWN_TOOLS:
        return action

    # open_<appname> → open_application(app_name=<appname>)
    if tool.startswith("open_"):
        app = tool[5:].replace("_", " ")   # open_bluetooth → "bluetooth"
        return {"tool": "open_application", "args": {"app_name": app}}

    # close_<appname> → close_application
    if tool.startswith("close_"):
        app = tool[6:].replace("_", " ")
        return {"tool": "close_application", "args": {"app_name": app}}

    # set_volume / adjust_volume → control_system
    if "volume" in tool:
        val = args.get("level") or args.get("value") or args.get("volume") or "up"
        return {"tool": "control_system", "args": {"command": f"volume {val}"}}

    # set_brightness / adjust_brightness → control_system
    if "brightness" in tool:
        val = args.get("level") or args.get("value") or args.get("brightness") or "50"
        return {"tool": "control_system", "args": {"command": f"brightness {val}"}}

    # search_google / web_search / internet_search → search_on_browser
    if "search" in tool and "browser" not in tool and "internet" not in tool:
        q = args.get("query") or args.get("term") or ""
        return {"tool": "search_on_browser", "args": {"query": q}}

    # play_<song/music> → open YouTube Music and search
    if tool.startswith("play_") or tool == "play_music":
        song = args.get("song") or args.get("query") or tool[5:].replace("_", " ")
        return {"tool": "search_on_browser", "args": {"query": f"{song} site:youtube.com"}}

    # No mapping found — return unchanged (will be filtered out as unknown)
    log("warning", f"No normalization found for tool: {tool}")
    return action


# ────────────────────────────────────────────────────────────────────────────
# Tool Executor
# ────────────────────────────────────────────────────────────────────────────

def _execute_tools(actions: list) -> list:
    """
    Execute a list of tool action dicts.
    Returns list of result strings.
    """
    results = []
    for action in actions:
        tool_name = action.get("tool")
        args = action.get("args", {})

        if tool_name not in KNOWN_TOOLS:
            results.append(f"Unknown tool: {tool_name}")
            log("warning", f"Unknown tool requested: {tool_name}")
            continue

        if not safety_check(f"{tool_name} {args}"):
            results.append(f"{tool_name}: cancelled by safety check")
            continue

        try:
            log_action(tool_name, str(args))
            func = TOOLS_REGISTRY[tool_name]
            result = func(**args)
            results.append(f"{tool_name}: {result}")
            memory.remember(
                action=f"{tool_name}({args})",
                result=str(result),
                context=tool_name,
                success=True
            )
        except TypeError as te:
            msg = f"{tool_name}: wrong args — {te}"
            results.append(msg)
            log_error(tool_name, te)
            memory.remember(f"{tool_name}({args})", str(te), success=False)
        except Exception as e:
            msg = f"{tool_name}: error — {e}"
            results.append(msg)
            log_error(tool_name, e)
            memory.remember(f"{tool_name}({args})", str(e), success=False)

    return results


# ────────────────────────────────────────────────────────────────────────────
# Fast Intent Router — bypasses LLM for obvious commands
# ────────────────────────────────────────────────────────────────────────────

# Apps that map to open_application
_KNOWN_APP_NAMES = list(__import__('horizon.os_control', fromlist=['KNOWN_APPS']).KNOWN_APPS.keys())

def _fast_intent(text: str):
    """
    Pattern-match obvious commands and return a tool action list directly.
    Returns list of action dicts, or None if no fast match found.
    """
    t = text.lower().strip()

    # taskbar read - check BEFORE screen
    if "taskbar" in t and not re.search(r'\b(?:open|launch|start|close|quit|move|click|type|press)\b', t):
        if re.search(r'(?:can you|what(?:\s+do you)?|tell me|show me|what.{0,5}s)\s+.{0,30}(?:see|apps|read|taskbar)', t) or \
           re.search(r'(?:read|describe|look at|analyse|analyze)\s+.{0,10}taskbar', t) or \
           re.search(r'what.{0,10}(?:on|in|is).{0,10}taskbar', t):
            return [{"tool": "read_taskbar", "args": {}}]

    # screen read — check FIRST (broad match, many phrasings)
    if re.search(r'(?:can you|what(?:\s+do you)?|tell me|show me|what.{0,5}s)\s+.{0,25}(?:see|screen|display)', t) or \
       re.search(r'(?:read|describe|look at|analyse|analyze)\s+.{0,10}(?:screen|display)', t) or \
       re.search(r'what.{0,10}(?:on|in).{0,5}(?:my\s+)?screen', t) or \
       re.search(r'whats on (?:my )?screen|what is on (?:my )?screen', t):
        return [{"tool": "read_screen", "args": {}}]

    # open <X> folder / open <X> folder in files  →  open_folder
    m = re.match(r'^(?:open|show|navigate to|go to)\s+(.+?)\s+folder(?:\s+in\s+.+)?$', t)
    if m:
        folder = m.group(1).strip()
        return [{"tool": "open_folder", "args": {"folder_name": folder}}]

    # open <app> — pass full target phrase to open_application
    m = re.match(r'^(?:open|launch|start|show|go to)\s+(.+)$', t)
    if m:
        target = m.group(1).strip()
        # If target ends with "folder" but no folder pattern matched, still use open_folder
        if target.endswith("folder") or "folder" in target:
            folder = re.sub(r'\s*folder.*$', '', target).strip()
            return [{"tool": "open_folder", "args": {"folder_name": folder}}]
        return [{"tool": "open_application", "args": {"app_name": target}}]

    # close <app>
    m = re.match(r'^(?:close|quit|kill|exit)\s+(.+)$', t)
    if m:
        return [{"tool": "close_application", "args": {"app_name": m.group(1).strip()}}]

    # play <song>
    m = re.match(r'^play\s+(.+?)(?:\s+on\s+\w+)?$', t)
    if m:
        song = m.group(1).strip()
        return [{"tool": "search_on_browser", "args": {"query": f"{song} official music video"}}]

    # search for X and Y separately → open two tabs
    m = re.match(r'^(?:search\s+(?:for\s+)?)(.+?)\s+and\s+(.+?)\s+separate', t)
    if m:
        q1, q2 = m.group(1).strip(), m.group(2).strip()
        return [
            {"tool": "search_on_browser", "args": {"query": q1}},
            {"tool": "search_on_browser", "args": {"query": q2}},
        ]

    # search for <query>
    m = re.match(r'^(?:search\s+(?:for\s+)?|look\s+up\s+)(.+)$', t)
    if m:
        return [{"tool": "search_on_browser", "args": {"query": m.group(1).strip()}}]

    # what can you see / read my screen / what's on screen
    if re.search(r'(?:what|can you|show me).{0,20}(?:see|screen|display|on screen)', t) or \
       re.search(r'read.{0,10}(?:screen|display)', t):
        return [{"tool": "read_screen", "args": {}}]

    # set volume to <number>  /  volume <number>
    m = re.match(r'^(?:set\s+)?volume\s+(?:to\s+)?(\d+)', t)
    if m:
        return [{"tool": "control_system", "args": {"command": f"volume {m.group(1)}"}}]

    # volume up / down / mute
    if re.search(r'volume\s+up|increase\s+volume|louder', t):
        return [{"tool": "control_system", "args": {"command": "volume up"}}]
    if re.search(r'volume\s+down|decrease\s+volume|quieter|lower\s+volume', t):
        return [{"tool": "control_system", "args": {"command": "volume down"}}]
    if re.search(r'\bmute\b|silence', t):
        return [{"tool": "control_system", "args": {"command": "mute"}}]

    # brightness <number>
    m = re.match(r'^(?:set\s+)?brightness\s+(?:to\s+)?(\d+)', t)
    if m:
        return [{"tool": "control_system", "args": {"command": f"brightness {m.group(1)}"}}]

    # dark / light mode
    if re.search(r'dark\s+mode|switch\s+to\s+dark|enable\s+dark', t):
        return [{"tool": "control_system", "args": {"command": "dark mode"}}]
    if re.search(r'light\s+mode|switch\s+to\s+light|enable\s+light', t):
        return [{"tool": "control_system", "args": {"command": "light mode"}}]

    # sleep / lock / shutdown / restart
    if re.search(r'\bsleep\b|hibernate|suspend', t):
        return [{"tool": "control_system", "args": {"command": "sleep"}}]
    if re.search(r'\block\b|lock\s+(?:the\s+)?(?:pc|screen|computer)', t):
        return [{"tool": "control_system", "args": {"command": "lock"}}]
    if re.search(r'shut\s*down|power\s+off|turn\s+off', t):
        return [{"tool": "control_system", "args": {"command": "shutdown"}}]
    if re.search(r'\brestart\b|\breboot\b', t):
        return [{"tool": "control_system", "args": {"command": "restart"}}]

    # weather
    m = re.match(r'^(?:what.{0,15}weather|weather\s+(?:in|for|at)|how.{0,10}weather)\s*(?:in|for|at)?\s*(.+)?$', t)
    if m:
        loc = (m.group(1) or "").strip()
        return [{"tool": "get_weather", "args": {"location": loc}}]
    if re.search(r'\bweather\b', t):
        loc = re.sub(r'.*(in|for|at)\s+', '', t).strip()
        return [{"tool": "get_weather", "args": {"location": loc}}]

    # news
    m = re.match(r'^(?:latest\s+)?news\s+(?:on|about|for)?\s*(.+)?$', t)
    if m:
        topic = (m.group(1) or "top news").strip()
        return [{"tool": "get_news", "args": {"topic": topic}}]
    if re.search(r'\bnews\b', t) and re.search(r'latest|recent|today|current|headline', t):
        topic = re.sub(r'(latest|recent|today.s|current|headline.?|news)', '', t).strip() or "top news"
        return [{"tool": "get_news", "args": {"topic": topic}}]

    # fetch a URL
    m = re.match(r'^(?:fetch|read|open url|go to url)\s+(https?://\S+|www\.\S+)', t)
    if m:
        return [{"tool": "fetch_page", "args": {"url": m.group(1)}}]

    # what time / what's the time
    if re.search(r'\btime\b', t) and re.search(r'what|tell|show|current', t):
        return [{"tool": "get_system_time", "args": {}}]

    # what date / today's date
    if re.search(r'\bdate\b|\btoday\b', t) and re.search(r'what|tell|show|current', t):
        return [{"tool": "get_system_date", "args": {}}]

    return None  # no fast match — let LLM handle it


# ────────────────────────────────────────────────────────────────────────────
# Main Agent Loop
# ────────────────────────────────────────────────────────────────────────────

def run_agent_loop(user_text: str, context_messages: list = None) -> tuple:
    """
    Main entry point. Understands → Plans → Executes → Verifies → Reports.
    Returns (reply_text, updated_context_messages).
    """
    if context_messages is None:
        context_messages = []

    try:
        # Load long-term context
        memories = memory.recall(user_text, limit=3)
        past_msgs = [{"role": "system", "content": f"Past memory: {m['action']} -> {m['result']}"} for m in memories]
        
        # Inject dynamic short-term memory to resolve pronouns
        sys_prompt = SYSTEM_PROMPT
        act_ctx = memory.get_action_context()
        if act_ctx["last_target"] or act_ctx["last_typed_text"]:
            sys_prompt += f"\n\n[SHORT-TERM CONTEXT]\nLast Target Handled: '{act_ctx['last_target']}'\nLast Text Typed: '{act_ctx['last_typed_text']}'\nIf the user says 'click it' or 'open it', they mean the Last Target."

        system_found = False
        for m in context_messages:
            if m.get("role") == "system":
                m["content"] = sys_prompt
                system_found = True
                break
                
        if not system_found:
            context_messages = [{"role": "system", "content": sys_prompt}] + past_msgs + context_messages
            
        context_messages.append({"role": "user", "content": user_text})

        # ── Step 0: Fast intent match (bypasses LLM) ────────────────────────
        fast_actions = _fast_intent(user_text)
        if fast_actions:
            log("info", f"Fast intent matched: {fast_actions}")
            tool_results = _execute_tools(fast_actions)

            # Tools that return raw info (OCR, web search) bypass the confirmation LLM
            # to avoid hallucination over large text blocks
            bypass_tools = {"read_screen", "read_taskbar", "search_and_answer", "quick_answer", "get_news", "fetch_page"}
            is_bypass = any(a.get("tool") in bypass_tools for a in fast_actions)
            if is_bypass:
                raw = tool_results[0] if tool_results else "No results."
                context_messages.append({"role": "assistant", "content": raw})
                return raw, context_messages

            final_messages = [
                {"role": "system", "content": CONFIRMATION_PROMPT},
                {"role": "user", "content": "Results: " + " | ".join(tool_results)}
            ]
            final_text = _call_model(final_messages, max_tokens=CTX_CONFIRM)
            final_text = sanitize_response(final_text)
            if not final_text:
                final_text = tool_results[-1].split(": ", 1)[-1]
            context_messages.append({"role": "assistant", "content": final_text})
            return final_text, context_messages

        # ── Step 1: Understand + Route via LLM ───────────────────────────────
        response = _call_model(context_messages, max_tokens=CTX_MAIN)
        content = response

        actions_json = _extract_json_array(content)

        # ── Step 2a: Tool-based execution path ────────────────────────────
        if actions_json:
            # Normalize hallucinated tool names before filtering
            normalized = [_normalize_action(a) for a in actions_json]
            valid_actions = [a for a in normalized if a.get("tool") in KNOWN_TOOLS]

            if not valid_actions:
                # Still all unknown after normalization — treat as conversation
                context_messages.append({"role": "assistant", "content": content})
                clean = sanitize_response(content)
                return clean or "Sure, what else can I do?", context_messages

            tool_results = _execute_tools(valid_actions)

            # Tools that return raw info (OCR, web search) bypass the confirmation LLM
            # to avoid hallucination over large text blocks
            bypass_tools = {"read_screen", "read_taskbar", "search_and_answer", "quick_answer", "get_news", "fetch_page"}
            is_bypass = any(a.get("tool") in bypass_tools for a in valid_actions)
            if is_bypass:
                raw = tool_results[0] if tool_results else "No results."
                # Strip the 'tool_name:' prefix from the raw result so it reads cleanly
                if ": " in raw:
                    raw = raw.split(": ", 1)[-1]
                context_messages.append({"role": "assistant", "content": raw})
                return raw, context_messages

            # ── Step 3: Confirm result ─────────────────────────────────────
            final_messages = [
                {"role": "system", "content": CONFIRMATION_PROMPT},
                {"role": "user", "content": "Results: " + " | ".join(tool_results)}
            ]
            context_messages.append({"role": "assistant", "content": content})

            final_text = _call_model(final_messages, max_tokens=CTX_CONFIRM)
            final_text = sanitize_response(final_text)
            if not final_text:
                final_text = tool_results[-1].split(": ", 1)[-1]

            context_messages.append({"role": "assistant", "content": final_text})
            return final_text, context_messages

        # ── Step 2c: Pure conversational reply ────────────────────────────
        context_messages.append({"role": "assistant", "content": content})
        clean = sanitize_response(content)
        return clean or "I've processed your request.", context_messages

    except Exception as e:
        log_error("run_agent_loop", e)
        return "My brain hit an error. Check horizon.log for details.", context_messages
