"""
Horizon Vision Module — Eyes: screenshot capture, OCR, UI element detection.
"""

import os
import re
import sys
from horizon.logger import log

# ── Graceful imports (vision is optional if packages not installed) ─────────

try:
    import pyautogui
    import PIL.Image as PILImage
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False
    log("warning", "pyautogui not installed — screenshot capture unavailable")

try:
    import cv2
    import numpy as np
    _CV2 = True
except ImportError:
    _CV2 = False
    log("warning", "opencv not installed — image processing unavailable")

try:
    import pytesseract
    # Common Windows Tesseract install path
    _TESSERACT_PATHS = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for _p in _TESSERACT_PATHS:
        if os.path.exists(_p):
            pytesseract.pytesseract.tesseract_cmd = _p
            break
    _TESSERACT = True
    _TESSERACT = True
except ImportError:
    _TESSERACT = False
    log("warning", "pytesseract not installed — OCR unavailable")

try:
    from pywinauto import Desktop
    _PYWINAUTO = True
except ImportError:
    _PYWINAUTO = False
    log("warning", "pywinauto not installed — UI element detection unavailable")


# ── Screenshot ─────────────────────────────────────────────────────────────

def capture_screenshot() -> "PILImage.Image | None":
    """Capture the current screen as a PIL Image."""
    if not _PYAUTOGUI:
        log("error", "Cannot capture screenshot: pyautogui not installed")
        return None
    try:
        img = pyautogui.screenshot()
        log("debug", "Screenshot captured")
        return img
    except Exception as e:
        log("error", f"Screenshot failed: {e}")
        return None


def save_screenshot(path: str = "horizon_screen.png") -> str:
    """Save the current screenshot to disk. Returns the path."""
    img = capture_screenshot()
    if img:
        img.save(path)
        log("info", f"Screenshot saved: {path}")
        return path
    return ""


# ── OCR ────────────────────────────────────────────────────────────────────

def ocr_screen(image=None) -> str:
    """
    Extract all visible text from the screen (or a provided image).
    Returns plain text string.
    """
    if not _TESSERACT:
        log("error", "OCR unavailable: pytesseract not installed")
        return ""
    if image is None:
        image = capture_screenshot()
    if image is None:
        return ""
    try:
        text = pytesseract.image_to_string(image)
        log("debug", f"OCR extracted {len(text)} chars")
        return text
    except Exception as e:
        log("error", f"OCR failed: {e}")
        return ""


def ocr_region(x: int, y: int, w: int, h: int) -> str:
    """Run OCR on a specific screen region."""
    if not _PYAUTOGUI or not _TESSERACT:
        return ""
    try:
        img = pyautogui.screenshot(region=(x, y, w, h))
        return pytesseract.image_to_string(img).strip()
    except Exception as e:
        log("error", f"OCR region failed: {e}")
        return ""


# ── UI Element Detection ───────────────────────────────────────────────────

def find_element(label: str, context: str = "", image=None) -> dict | None:
    """
    Find a UI element with a powerful multi-level fallback search:
    Level 1: Context-specific (e.g., Taskbar)
    Level 2: Active Window
    Level 3: Global Taskbar Fallback
    Level 4: All Visible Windows
    Strategy: Native UIA + Fuzzy matching (Strategy A), then OCR (Strategy B)
    """
    if label in ["it", "them", "that", "this", "the button"]:
        log("warning", f"Vague pronoun '{label}' made it to vision engine.")
        
    label_lower = label.lower().strip()
    context_lower = context.lower() if context else ""
    candidates = []

    def _search_windows(windows, strategy_tag):
        for window in windows:
            if not window.exists(): continue
            try:
                # Optimized: only check descendents if window seems relevant or is taskbar
                for elem in window.descendants():
                    try:
                        txt = elem.window_text() or elem.element_info.name
                        if not txt: continue
                        
                        from thefuzz import fuzz
                        score = fuzz.partial_ratio(label_lower, txt.lower())
                        # Exact match or high fuzzy score
                        if score > 85 or (label_lower in txt.lower() and len(label_lower) > 2):
                            rect = elem.rectangle()
                            if rect.width() > 0 and rect.height() > 0:
                                candidates.append({
                                    "x": rect.mid_point().x,
                                    "y": rect.mid_point().y,
                                    "text": txt,
                                    "conf": score,
                                    "strategy": strategy_tag
                                })
                    except: continue
                # If we found high-confidence matches in this tier, stop searching deeper tiers
                if any(c["conf"] > 95 for c in candidates): return True
            except: continue
        return False

    if _PYWINAUTO:
        from pywinauto import Desktop
        desktop = Desktop(backend="uia")
        
        # Level 1: Context-specific
        if "taskbar" in context_lower or "bottom" in context_lower:
            _search_windows(desktop.windows(class_name_re="Shell_TrayWnd|Shell_SecondaryTrayWnd"), "uia_taskbar")
            
        # Level 2: Active Window (Fallback 1)
        if not candidates:
            _search_windows(desktop.windows(visible_only=True, active_only=True), "uia_active")
            
        # Level 3: Global Taskbar (Fallback 2 - Common global target)
        if not candidates:
            _search_windows(desktop.windows(class_name_re="Shell_TrayWnd|Shell_SecondaryTrayWnd"), "uia_taskbar_fallback")
            
        # Level 4: All Windows (Fallback 3 - Slow but thorough)
        if not candidates:
            _search_windows(desktop.windows(visible_only=True), "uia_global")

    # Strategy 2: Fuzzy OCR (if Native UI found nothing)
    if not candidates and _TESSERACT:
        try:
            from thefuzz import fuzz
            if image is None: image = capture_screenshot()
            if image:
                data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
                w, h = image.size
                min_y, max_y = 0, h
                
                if "taskbar" in context_lower or "bottom" in context_lower:
                    min_y = h - 120
                
                for i, word in enumerate(data["text"]):
                    if not word.strip(): continue
                    y_mid = data["top"][i] + data["height"][i] // 2
                    if y_mid < min_y or y_mid > max_y: continue
                    
                    score = fuzz.partial_ratio(label_lower, word.lower())
                    if score > 80:
                        candidates.append({
                            "x": data["left"][i] + data["width"][i] // 2,
                            "y": y_mid,
                            "text": word,
                            "conf": score,
                            "strategy": "ocr"
                        })
        except: pass

    if not candidates: return None
    
    # Pick highest confidence
    best = sorted(candidates, key=lambda c: c["conf"], reverse=True)[0]
    log("info", f"Found '{label}' via {best['strategy']} (conf: {best['conf']})")
    return best


def find_all_elements(image=None) -> list:
    """Extract all detected text elements with positions from the screen."""
    if not _TESSERACT:
        return []
    if image is None:
        image = capture_screenshot()
    if image is None:
        return []
    try:
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        elements = []
        for i, word in enumerate(data["text"]):
            if word.strip() and int(data["conf"][i]) > 40:
                elements.append({
                    "text": word,
                    "x": data["left"][i] + data["width"][i] // 2,
                    "y": data["top"][i] + data["height"][i] // 2,
                    "conf": data["conf"][i]
                })
        return elements
    except Exception as e:
        log("error", f"find_all_elements failed: {e}")
        return []


def get_active_window_title() -> str:
    """Get the title of the currently focused window."""
    try:
        import subprocess
        result = subprocess.run(
            ["powershell", "-Command",
             "(Get-Process | Where-Object {$_.MainWindowTitle -ne ''} | Sort-Object CPU -Desc | Select-Object -First 1).MainWindowTitle"],
            capture_output=True, text=True
        )
        title = result.stdout.strip()
        log("debug", f"Active window: {title}")
        return title
    except Exception as e:
        log("error", f"get_active_window_title failed: {e}")
        return ""


def get_visible_icons() -> list:
    """Uses pywinauto UIA to detect visible clickable icons/buttons on screen."""
    if not _PYWINAUTO:
        return []
    try:
        desktop = Desktop(backend="uia")
        # Get the currently active window
        active = desktop.windows(visible_only=True, active_only=True)
        if not active:
            return []
        
        window = active[0]
        icons = []
        
        # Look for buttons, list items, and tabs (common icon containers)
        descendants = window.descendants(control_type="Button") + \
                      window.descendants(control_type="ListItem") + \
                      window.descendants(control_type="TabItem")
                      
        for elem in descendants:
            name = elem.window_text()
            if name:
                icons.append(name)
                
        # Deduplicate and limit
        icons = list(set(icons))
        return icons[:30]
    except Exception as e:
        log("error", f"get_visible_icons failed: {e}")
        return []


def get_taskbar_apps() -> list:
    """Uses pywinauto to extract pinned and running apps from the Windows taskbar."""
    if not _PYWINAUTO:
        return []
    try:
        desktop = Desktop(backend="uia")
        tray = desktop.window(class_name="Shell_TrayWnd")
        apps = []
        for btn in tray.descendants(control_type="Button"):
            text = btn.window_text()
            if text:
                # Strip invisible zero-width characters and newlines
                clean = text.replace('\u200e', '').split('\n')[0].strip()
                if clean and clean not in ["Start", "Show Hidden Icons", "Show Desktop", "Network", "Volume", "Power", "Clock", "Search"]:
                    apps.append(clean)
        return apps
    except Exception as e:
        log("error", f"get_taskbar_apps failed: {e}")
        return []


def get_screen_context() -> dict:
    """
    Full screen analysis: captures screenshot, runs OCR, finds all elements.
    Returns a structured context dict.
    """
    img = capture_screenshot()
    text = ocr_screen(img) if img else ""
    elements = find_all_elements(img) if img else []
    window = get_active_window_title()
    icons = get_visible_icons()

    ctx = {
        "active_window": window,
        "screen_text": text[:2000],  # cap at 2k chars for LLM context
        "elements": elements[:50],   # cap elements
        "visible_icons": icons,
        "has_vision": _PYAUTOGUI and _TESSERACT
    }
    log("debug", f"Screen context: window='{window}', {len(elements)} elements, {len(text)} chars, {len(icons)} icons")
    return ctx
