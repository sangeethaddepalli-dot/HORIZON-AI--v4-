"""
Horizon Memory Module — Short-term (session) + Long-term (SQLite) memory.
"""

import sqlite3
import json
import os
import time
from datetime import datetime
from horizon.logger import log

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "horizon_memory.db")


# ── Long-term memory (SQLite) ──────────────────────────────────────────────

def _get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db():
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                action TEXT,
                result TEXT,
                context TEXT,
                success INTEGER DEFAULT 1,
                tags TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS preferences (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ui_layouts (
                app_name TEXT PRIMARY KEY,
                layout_json TEXT,
                updated_at TEXT
            )
        """)
        conn.commit()


_init_db()


def remember(action: str, result: str, context: str = "", success: bool = True, tags: list = None):
    """Store an action and its outcome in long-term memory."""
    try:
        with _get_conn() as conn:
            conn.execute(
                "INSERT INTO memories (timestamp, action, result, context, success, tags) VALUES (?,?,?,?,?,?)",
                (
                    datetime.now().isoformat(),
                    action,
                    result,
                    context,
                    1 if success else 0,
                    json.dumps(tags or [])
                )
            )
            conn.commit()
        log("debug", f"Memory stored: {action[:60]}")
    except Exception as e:
        log("error", f"Memory store failed: {e}")


def recall(query: str, limit: int = 5) -> list:
    """Retrieve past memories relevant to a query (simple keyword match)."""
    try:
        with _get_conn() as conn:
            results = conn.execute(
                "SELECT * FROM memories WHERE action LIKE ? OR context LIKE ? ORDER BY id DESC LIMIT ?",
                (f"%{query}%", f"%{query}%", limit)
            ).fetchall()
        return [dict(r) for r in results]
    except Exception as e:
        log("error", f"Memory recall failed: {e}")
        return []


def recall_successful(action_keyword: str, limit: int = 3) -> list:
    """Recall past successful actions matching a keyword."""
    try:
        with _get_conn() as conn:
            results = conn.execute(
                "SELECT * FROM memories WHERE action LIKE ? AND success=1 ORDER BY id DESC LIMIT ?",
                (f"%{action_keyword}%", limit)
            ).fetchall()
        return [dict(r) for r in results]
    except Exception as e:
        log("error", f"recall_successful failed: {e}")
        return []


def set_preference(key: str, value):
    """Store a user preference."""
    try:
        with _get_conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO preferences (key, value, updated_at) VALUES (?,?,?)",
                (key, json.dumps(value), datetime.now().isoformat())
            )
            conn.commit()
    except Exception as e:
        log("error", f"set_preference failed: {e}")


def get_preference(key: str, default=None):
    """Retrieve a stored user preference."""
    try:
        with _get_conn() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default
    except Exception as e:
        log("error", f"get_preference failed: {e}")
        return default


def store_ui_layout(app_name: str, layout: dict):
    """Cache the learned UI layout for an application."""
    try:
        with _get_conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO ui_layouts (app_name, layout_json, updated_at) VALUES (?,?,?)",
                (app_name.lower(), json.dumps(layout), datetime.now().isoformat())
            )
            conn.commit()
    except Exception as e:
        log("error", f"store_ui_layout failed: {e}")


def get_ui_layout(app_name: str) -> dict:
    """Retrieve a cached UI layout for an app."""
    try:
        with _get_conn() as conn:
            row = conn.execute(
                "SELECT layout_json FROM ui_layouts WHERE app_name=?",
                (app_name.lower(),)
            ).fetchone()
        return json.loads(row["layout_json"]) if row else {}
    except Exception as e:
        log("error", f"get_ui_layout failed: {e}")
        return {}


# ── Short-term memory (session) ────────────────────────────────────────────

_session: dict = {
    "task": None,
    "subtasks": [],
    "completed": [],
    "failed": [],
    "screen_context": {},
    "attempts": {},
    "last_target": "",
    "last_action_type": "",
    "last_typed_text": ""
}


def set_task(task: str):
    _session["task"] = task
    _session["subtasks"] = []
    _session["completed"] = []
    _session["failed"] = []
    _session["attempts"] = {}


def set_subtasks(subtasks: list):
    _session["subtasks"] = subtasks


def mark_complete(subtask: str, result: str = ""):
    _session["completed"].append({"subtask": subtask, "result": result})
    if subtask in _session["subtasks"]:
        _session["subtasks"].remove(subtask)


def mark_failed(subtask: str, error: str = ""):
    _session["failed"].append({"subtask": subtask, "error": error})
    _session["attempts"][subtask] = _session["attempts"].get(subtask, 0) + 1


def get_attempt_count(subtask: str) -> int:
    return _session["attempts"].get(subtask, 0)


def set_screen_context(ctx: dict):
    _session["screen_context"] = ctx


def get_screen_context() -> dict:
    return _session["screen_context"]


def record_action_context(action_type: str, target: str = "", text: str = ""):
    """Store short-term context of what the agent just did to help resolve vague pronouns later."""
    _session["last_action_type"] = action_type
    if target:
        _session["last_target"] = target
    if text:
        _session["last_typed_text"] = text


def get_action_context() -> dict:
    return {
        "last_target": _session.get("last_target", ""),
        "last_action_type": _session.get("last_action_type", ""),
        "last_typed_text": _session.get("last_typed_text", "")
    }


def get_session() -> dict:
    return dict(_session)


def clear_session():
    global _session
    _session = {
        "task": None, "subtasks": [], "completed": [],
        "failed": [], "screen_context": {}, "attempts": {},
        "last_target": "", "last_action_type": "", "last_typed_text": ""
    }
