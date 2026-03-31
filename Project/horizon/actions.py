"""
Horizon Actions Module — Hands: mouse, keyboard, typing, scrolling.
"""

import time
import random
from horizon.logger import log, log_action, log_error
from horizon.safety import safety_check

try:
    import pyautogui
    pyautogui.FAILSAFE = True      # Move mouse to top-left corner to abort
    pyautogui.PAUSE = 0.05         # Small pause between actions
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False
    log("warning", "pyautogui not installed — mouse/keyboard actions unavailable")


def _require_pyautogui():
    if not _PYAUTOGUI:
        raise RuntimeError("pyautogui is not installed. Run: pip install pyautogui")


# ── Mouse ──────────────────────────────────────────────────────────────────

def move_to(x: int, y: int, duration: float = 0.3):
    """Move mouse to (x, y) with smooth motion."""
    _require_pyautogui()
    try:
        pyautogui.moveTo(x, y, duration=duration, tween=pyautogui.easeOutQuad)
        log_action("move_to", f"({x}, {y})")
    except Exception as e:
        log_error("move_to", e)
        raise


def click(x: int, y: int, button: str = "left", clicks: int = 1):
    """Click at (x, y). button: 'left', 'right', 'middle'."""
    _require_pyautogui()
    try:
        pyautogui.click(x, y, button=button, clicks=clicks, interval=0.1)
        log_action("click", f"({x}, {y}) btn={button} x{clicks}")
    except Exception as e:
        log_error("click", e)
        raise


def double_click(x: int, y: int):
    """Double-click at (x, y)."""
    click(x, y, clicks=2)


def right_click(x: int, y: int):
    """Right-click at (x, y)."""
    click(x, y, button="right")


def scroll(x: int, y: int, amount: int):
    """Scroll at (x, y). Positive = up, negative = down."""
    _require_pyautogui()
    try:
        pyautogui.scroll(amount, x=x, y=y)
        log_action("scroll", f"({x}, {y}) amount={amount}")
    except Exception as e:
        log_error("scroll", e)
        raise


def drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.5):
    """Click and drag from (x1, y1) to (x2, y2)."""
    _require_pyautogui()
    try:
        pyautogui.drag(x2 - x1, y2 - y1, duration=duration, tween=pyautogui.easeOutQuad)
        log_action("drag", f"({x1},{y1}) → ({x2},{y2})")
    except Exception as e:
        log_error("drag", e)
        raise


# ── Keyboard ───────────────────────────────────────────────────────────────

def type_text(text: str, delay: float = None, human_like: bool = True):
    """
    Type text character by character.
    human_like=True adds slight random timing variation.
    """
    _require_pyautogui()
    try:
        if human_like:
            for char in text:
                pyautogui.typewrite(char, interval=0)
                time.sleep(delay or random.uniform(0.04, 0.09))
        else:
            pyautogui.typewrite(text, interval=delay or 0.05)
        log_action("type_text", f"'{text[:40]}{'...' if len(text) > 40 else ''}'")
    except Exception as e:
        log_error("type_text", e)
        raise


def press_key(key: str):
    """
    Press a key or key combo. Supports combos like 'ctrl+c', 'alt+f4'.
    Examples: 'enter', 'escape', 'ctrl+a', 'win+d'
    """
    _require_pyautogui()
    try:
        if "+" in key:
            parts = key.split("+")
            pyautogui.hotkey(*parts)
        else:
            pyautogui.press(key)
        log_action("press_key", key)
    except Exception as e:
        log_error("press_key", e)
        raise


def hotkey(*keys):
    """Press multiple keys together (e.g. hotkey('ctrl', 'shift', 'esc'))."""
    _require_pyautogui()
    try:
        pyautogui.hotkey(*keys)
        log_action("hotkey", "+".join(keys))
    except Exception as e:
        log_error("hotkey", e)
        raise


def copy_text() -> str:
    """Select all and copy, return clipboard text."""
    _require_pyautogui()
    try:
        import pyperclip
        press_key("ctrl+a")
        time.sleep(0.1)
        press_key("ctrl+c")
        time.sleep(0.2)
        text = pyperclip.paste()
        log_action("copy_text", f"Copied {len(text)} chars")
        return text
    except Exception as e:
        log_error("copy_text", e)
        return ""


def paste_text(text: str):
    """Paste text via clipboard (faster than typing for long text)."""
    _require_pyautogui()
    try:
        import pyperclip
        pyperclip.copy(text)
        press_key("ctrl+v")
        log_action("paste_text", f"Pasted {len(text)} chars")
    except Exception as e:
        log_error("paste_text", e)
        raise


# ── Smart element interaction ──────────────────────────────────────────────

def click_element(label: str, context: str = "") -> bool:
    """
    Find a UI element by text label (with optional positional context) and click it.
    Returns True if element was found and clicked.
    """
    from horizon.vision import find_element
    element = find_element(label, context)
    if element:
        click(element["x"], element["y"])
        log_action("click_element", f"Label='{label}' at ({element['x']}, {element['y']})")
        return True
    log("warning", f"click_element: '{label}' not found on screen")
    return False


def move_to_element(label: str, context: str = "") -> bool:
    """
    Find a UI element and just move the cursor to it.
    Returns True if found.
    """
    from horizon.vision import find_element
    element = find_element(label, context)
    if element:
        move_to(element["x"], element["y"])
        log_action("move_to_element", f"Label='{label}' at ({element['x']}, {element['y']})")
        return True
    log("warning", f"move_to_element: '{label}' not found on screen")
    return False


def type_in_field(field_label: str, text: str) -> bool:
    """
    Find an input field by label, click it, and type text.
    Returns True if successful.
    """
    if click_element(field_label):
        time.sleep(0.2)
        press_key("ctrl+a")    # select all existing text
        time.sleep(0.1)
        type_text(text)
        return True
    return False


def get_screen_size() -> tuple:
    """Return (width, height) of the primary screen."""
    _require_pyautogui()
    return pyautogui.size()


def get_mouse_position() -> tuple:
    """Return current (x, y) mouse position."""
    _require_pyautogui()
    return pyautogui.position()
