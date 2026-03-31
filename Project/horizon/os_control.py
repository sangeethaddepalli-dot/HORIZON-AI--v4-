"""
Horizon OS Control Module — File system, processes, system settings, app launching.
"""

import os
import re
import subprocess
import datetime
import urllib.parse
import requests
from horizon.logger import log, log_action, log_error
from horizon.safety import safety_check


# ── Time ───────────────────────────────────────────────────────────────────

def get_system_time() -> str:
    return f"The current time is {datetime.datetime.now().strftime('%I:%M %p')}"


def get_system_date() -> str:
    return f"Today is {datetime.datetime.now().strftime('%A, %B %d %Y')}"


# ── Applications ───────────────────────────────────────────────────────────

KNOWN_APPS = {
    # Browsers & web
    "youtube music":          "start https://music.youtube.com",
    "youtube":                "start https://www.youtube.com",
    "google":                 "start https://www.google.com",
    "chrome":                 "start chrome",
    "edge":                   "start msedge",
    "firefox":                "start firefox",
    "outlook":                "start https://outlook.live.com",
    "gmail":                  "start https://mail.google.com",
    "whatsapp":               "start whatsapp:",
    # Social / messaging
    "instagram":              "start instagram:",
    "discord":                "start discord:",
    "telegram":               "start tg:",
    "twitter":                "start https://twitter.com",
    "facebook":               "start https://facebook.com",
    "linkedin":               "start https://linkedin.com",
    "reddit":                 "start https://reddit.com",
    "chatgpt":                "start https://chat.openai.com",
    "gemini":                 "start https://gemini.google.com",
    # Music / media
    "spotify":                "start spotify:",
    "netflix":                "start https://netflix.com",
    # System tools
    "file explorer":          "explorer",
    "files":                  "explorer",
    "file manager":           "explorer",
    "this pc":                "explorer",
    "my computer":            "explorer",
    "notepad":                "notepad",
    "calculator":             "calc",
    "paint":                  "mspaint",
    "task manager":           "taskmgr",
    "cmd":                    "start cmd",
    "command prompt":         "start cmd",
    "powershell":             "start powershell",
    "word":                   "start winword",
    "excel":                  "start excel",
    "powerpoint":             "start powerpnt",
    # Settings pages
    "settings":               "start ms-settings:",
    "bluetooth":              "start ms-settings:bluetooth",
    "wifi":                   "start ms-settings:network-wifi",
    "network":                "start ms-settings:network-status",
    "display":                "start ms-settings:display",
    "sound":                  "start ms-settings:sound",
    "apps":                   "start ms-settings:appsfeatures",
    "installed apps":         "start ms-settings:appsfeatures",
    # Control panel
    "control panel":          "control",
    "uninstall programs":     "control appwiz.cpl",
    "programs and features":  "control appwiz.cpl",
    "add or remove programs": "control appwiz.cpl",
    "device manager":         "devmgmt.msc",
    "disk management":        "diskmgmt.msc",
    "store":                  "start ms-windows-store:",
    "microsoft store":        "start ms-windows-store:",
}


def open_application(app_name: str) -> str:
    app_lower = app_name.lower().strip()

    # 1. Exact or partial match against known apps
    for key, cmd in KNOWN_APPS.items():
        if key in app_lower or app_lower in key:
            os.system(cmd)
            log_action("open_application", f"Opened '{key}'")
            return f"Opened {key}."

    # 2. Try UWP/Store app via URI protocol (e.g. instagram: / spotify:)
    try:
        uri_result = subprocess.run(
            ["powershell", "-Command", f"Start-Process '{app_lower}:'"],
            capture_output=True, text=True, timeout=3
        )
        if uri_result.returncode == 0:
            log_action("open_application", f"UWP URI launch: {app_lower}:")
            return f"Opened {app_name}."
    except Exception:
        pass

    # 3. Try to find and launch UWP apps from the AppX package list
    try:
        ps = (
            f"$pkg = Get-AppxPackage | Where-Object {{$_.Name -like '*{app_lower}*'}} | "
            "Select-Object -First 1; "
            "if ($pkg) { "
            "  $appid = (Get-AppxPackageManifest $pkg).Package.Applications.Application.Id; "
            "  Start-Process \"explorer.exe\" \"shell:AppsFolder\\$($pkg.PackageFamilyName)!$appid\" "
            "}"
        )
        result = subprocess.run(["powershell", "-Command", ps],
                                capture_output=True, text=True, timeout=8)
        if result.returncode == 0 and not result.stderr:
            log_action("open_application", f"UWP AppX launch: {app_name}")
            return f"Opened {app_name}."
    except Exception:
        pass

    # 4. Fallback: shell start
    try:
        os.system(f'start "" "{app_name}"')
        log_action("open_application", f"Shell start: {app_name}")
        return f"Attempted to open {app_name}."
    except Exception as e:
        log_error("open_application", e)
        return f"Could not open {app_name}."


def close_application(app_name: str) -> str:
    """Kill a running application by name."""
    if not safety_check(f"close_application {app_name}"):
        return "Action cancelled by user."
    try:
        result = subprocess.run(
            ["taskkill", "/F", "/IM", f"{app_name}.exe"],
            capture_output=True, text=True
        )
        msg = f"Closed {app_name}." if result.returncode == 0 else f"Could not close {app_name}."
        log_action("close_application", msg)
        return msg
    except Exception as e:
        log_error("close_application", e)
        return f"Failed to close {app_name}: {e}"


# ── File System ────────────────────────────────────────────────────────────

def find_file(name: str, search_path: str = None) -> list:
    """Search for files matching a name pattern. Returns list of full paths."""
    if search_path is None:
        search_path = os.path.expanduser("~")
    matches = []
    name_lower = name.lower()
    try:
        for root, dirs, files in os.walk(search_path):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in
                       ("Windows", "Program Files", "ProgramData", "$Recycle.Bin")]
            for f in files:
                if name_lower in f.lower():
                    matches.append(os.path.join(root, f))
                    if len(matches) >= 10:
                        return matches
    except PermissionError:
        pass
    log_action("find_file", f"'{name}' → {len(matches)} results")
    return matches


def open_folder(folder_name: str, drive: str = None) -> str:
    """
    Find a folder by name and open it in File Explorer.
    Strictly respects the requested drive if provided.
    """
    from thefuzz import fuzz
    
    # ── Phase 1: Natural Language Cleaning ───────────────────────────────
    name_clean = folder_name.lower().strip()
    fillers = ["the ", "my ", "folder", " a ", " an ", "this ", "that ", " directory"]
    for f in fillers:
        name_clean = name_clean.replace(f, " ")
    name_clean = name_clean.strip()
    
    if not name_clean:
        name_clean = folder_name.lower().strip()

    # ── Phase 2: Build Research List (Drive-Strict) ──────────────────────
    search_roots = []
    if drive:
        d_clean = f"{drive[0].upper()}:\\"
        if os.path.exists(d_clean):
            search_roots = [d_clean] # ONLY search the requested drive
        else:
            return f"Drive '{drive}' not found on this system."
    else:
        # No drive specified, search everything
        search_roots = [os.path.expanduser("~"), r"C:\Windows\Web", r"C:\Users\Public", r"C:\\"]
        for d in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            dr = f"{d}:\\"
            if os.path.exists(dr) and dr not in search_roots:
                search_roots.append(dr)

    # ── Phase 3: Search with fuzzy scoring ────────────────────────────────
    candidates = []
    noise = ("windows", "$recycle.bin", "system volume information", "appdata", "program files", "program files (x86)", "common files", "microsoft", "temp")
    
    for root in search_roots:
        try:
            max_depth = 4 if root.startswith("C:") else 8
            c_root = root.rstrip("\\")
            depth_base = c_root.count(os.sep)
            
            for dirpath, dirs, _ in os.walk(root):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in noise]
                
                for d in dirs:
                    d_lower = d.lower()
                    
                    # Fuzzy match
                    score = fuzz.ratio(name_clean, d_lower) if len(name_clean) > 3 else fuzz.partial_ratio(name_clean, d_lower)
                    
                    # Bonus for exact or nearly exact word matches
                    if name_clean == d_lower: score += 100
                    # Special plurality case (wallpaper vs wallpapers)
                    elif name_clean + "s" == d_lower or d_lower + "s" == name_clean: score += 100
                    elif name_clean in d_lower: score += 40
                    
                    if score > 80:
                        full_path = os.path.join(dirpath, d)
                        depth = full_path.count(os.sep) - depth_base
                        final_score = score - (depth * 5)
                        candidates.append({"path": full_path, "score": final_score})
                        
                if dirpath.count(os.sep) - depth_base > max_depth:
                    dirs[:] = [] 
            
            # If we found something good on our priority root, we can stop
            if candidates and any(c["score"] > 120 for c in candidates):
                break
                
        except PermissionError: continue

    if not candidates:
        msg = f"Could not find folder matching '{name_clean}'"
        if drive: msg += f" on the {drive.upper()} drive"
        return msg + "."

    if not candidates:
        return f"Could not find folder '{folder_name}' anywhere on your accessible drives."

    # Pick the absolute best candidate
    best = sorted(candidates, key=lambda x: x["score"], reverse=True)[0]
    full_path = os.path.abspath(best["path"])
    
    if not os.path.isdir(full_path):
        return f"Found '{full_path}', but it's not a folder."
        
    try:
        # Native Windows command to open a path exactly as if double-clicked
        os.startfile(full_path)
        log_action("open_folder", full_path)
        return f"Folder opened successfully: {full_path}"
    except Exception as e:
        log_error("open_folder", e)
        return f"Failed to open '{full_path}': {e}"


def open_file(path: str) -> str:
    """Open a file with its default application."""
    if not os.path.exists(path):
        return f"File not found: {path}"
    if not safety_check(f"open_file {path}"):
        return "Action cancelled."
    try:
        os.startfile(path)
        log_action("open_file", path)
        return f"Opened: {os.path.basename(path)}"
    except Exception as e:
        log_error("open_file", e)
        return f"Failed to open file: {e}"


def list_directory(path: str = ".") -> list:
    """List contents of a directory."""
    try:
        return os.listdir(os.path.expanduser(path))
    except Exception as e:
        log_error("list_directory", e)
        return []


def read_file(path: str) -> str:
    """Read and return text content of a file."""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception as e:
        log_error("read_file", e)
        return f"Could not read file: {e}"


# ── Processes ──────────────────────────────────────────────────────────────

def get_running_processes() -> list:
    """Return list of currently running process names."""
    try:
        result = subprocess.run(["tasklist"], capture_output=True, text=True)
        lines = result.stdout.strip().split("\n")[3:]
        procs = []
        for line in lines:
            parts = line.split()
            if parts:
                procs.append(parts[0])
        return list(set(procs))
    except Exception as e:
        log_error("get_running_processes", e)
        return []


def kill_process(name: str) -> str:
    """Kill a process by name (requires user confirmation)."""
    if not safety_check(f"kill process: {name}"):
        return "Cancelled."
    try:
        result = subprocess.run(["taskkill", "/F", "/IM", name], capture_output=True, text=True)
        return f"Process {name} terminated." if result.returncode == 0 else f"Could not kill {name}."
    except Exception as e:
        log_error("kill_process", e)
        return f"Error: {e}"


# ── System Control ─────────────────────────────────────────────────────────

def control_system(command: str) -> str:
    cmd = command.lower().strip()
    try:
        if "dark" in cmd:
            subprocess.run(["powershell", "-Command",
                "New-ItemProperty -Path HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize "
                "-Name AppsUseLightTheme -Value 0 -Type Dword -Force; "
                "New-ItemProperty -Path HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize "
                "-Name SystemUsesLightTheme -Value 0 -Type Dword -Force"], capture_output=True)
            return "Switched to Dark Mode."
        elif "light" in cmd:
            subprocess.run(["powershell", "-Command",
                "New-ItemProperty -Path HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize "
                "-Name AppsUseLightTheme -Value 1 -Type Dword -Force; "
                "New-ItemProperty -Path HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize "
                "-Name SystemUsesLightTheme -Value 1 -Type Dword -Force"], capture_output=True)
            return "Switched to Light Mode."
        elif "volume" in cmd and any(c.isdigit() for c in cmd):
            match = re.search(r'\d+', cmd)
            if match:
                target = min(int(match.group()), 100)
                presses = target // 2
                ps = (f"$obj = new-object -com wscript.shell; "
                      f"1..50 | % {{ $obj.SendKeys([char]174) }}; "
                      f"if ({presses} -gt 0) {{ 1..{presses} | % {{ $obj.SendKeys([char]175) }} }}")
                subprocess.run(["powershell", "-Command", ps], capture_output=True)
                return f"Volume set to {target}%."
        elif "volume up" in cmd:
            subprocess.run(["powershell", "-Command",
                "$o=new-object -com wscript.shell; $o.SendKeys([char]175)"], capture_output=True)
            return "Volume increased."
        elif "volume down" in cmd:
            subprocess.run(["powershell", "-Command",
                "$o=new-object -com wscript.shell; $o.SendKeys([char]174)"], capture_output=True)
            return "Volume decreased."
        elif "mute" in cmd:
            subprocess.run(["powershell", "-Command",
                "$o=new-object -com wscript.shell; $o.SendKeys([char]173)"], capture_output=True)
            return "Audio muted/unmuted."
        elif "brightness" in cmd:
            match = re.search(r'\d+', cmd)
            if match:
                level = int(match.group())
                ps = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{level})"
                subprocess.run(["powershell", "-Command", ps], capture_output=True)
                return f"Brightness set to {level}%."
            return "No brightness level found."
        elif "sleep" in cmd:
            subprocess.run(["powershell", "-Command",
                "Add-Type -AssemblyName System.Windows.Forms; "
                "[System.Windows.Forms.Application]::SetSuspendState('Suspend',$false,$false)"],
                capture_output=True)
            return "Going to sleep."
        elif "shutdown" in cmd:
            if safety_check("shutdown computer"):
                os.system("shutdown /s /t 5")
                return "Shutting down in 5 seconds."
            return "Shutdown cancelled."
        elif "restart" in cmd or "reboot" in cmd:
            if safety_check("restart computer"):
                os.system("shutdown /r /t 5")
                return "Restarting in 5 seconds."
            return "Restart cancelled."
        elif "lock" in cmd:
            subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"])
            return "PC locked."
        else:
            return f"Command not recognized: {command}"
    except Exception as e:
        log_error("control_system", e)
        return f"System command failed: {e}"


# ── Internet ───────────────────────────────────────────────────────────────

def search_internet(query: str) -> str:
    try:
        url = "https://api.duckduckgo.com/"
        response = requests.get(url, params={"q": query, "format": "json"}, timeout=8)
        data = response.json()
        result = data.get("Abstract") or (
            data.get("RelatedTopics", [{}])[0].get("Text") if data.get("RelatedTopics") else None
        )
        return result or "No result found."
    except Exception as e:
        log_error("search_internet", e)
        return f"Search failed: {e}"


def search_on_browser(query: str) -> str:
    try:
        url = f"https://www.google.com/search?q={urllib.parse.quote(query)}"
        os.system(f'start "" "{url}"')
        log_action("search_on_browser", query)
        return f"Searched for: {query}"
    except Exception as e:
        log_error("search_on_browser", e)
        return f"Browser search failed: {e}"


def system_info() -> dict:
    """Return basic system info."""
    try:
        result = subprocess.run(
            ["powershell", "-Command",
             "Get-ComputerInfo | Select-Object CsName,OsName,OsVersion | ConvertTo-Json"],
            capture_output=True, text=True
        )
        import json
        return json.loads(result.stdout)
    except Exception as e:
        log_error("system_info", e)
        return {}


def read_screen() -> str:
    """Take a screenshot and return all readable text AND visible app icons on screen."""
    try:
        from horizon.vision import get_screen_context
        ctx = get_screen_context()
        text = ctx.get("screen_text", "").strip()
        window = ctx.get("active_window", "unknown")
        icons = ctx.get("visible_icons", [])
        
        info = [f"Active window: {window}."]
        
        if icons:
            info.append(f"Visible app icons/buttons: {', '.join(icons)}")
            
        if text:
            info.append(f"Text on screen: {text[:600]}")
        else:
            info.append("No readable text detected. Tesseract may be missing or nothing is readable.")
            
        return " | ".join(info)
    except Exception as e:
        log_error("read_screen", e)
        return f"Could not read screen: {e}"


def read_taskbar() -> str:
    """Read the visible apps currently on the Windows taskbar."""
    try:
        from horizon.vision import get_taskbar_apps
        apps = get_taskbar_apps()
        if not apps:
            return "No apps detected on the taskbar. They might be hidden or UI automation failed."
        return f"Apps on taskbar: {', '.join(apps)}"
    except Exception as e:
        log_error("read_taskbar", e)
        return f"Could not read taskbar: {e}"


# ── Direct Mouse & Keyboard Control ───────────────────────────────────────

def scroll_screen(direction: str) -> str:
    """Scroll 'up' or 'down' on the active display."""
    try:
        from horizon.actions import scroll, get_screen_size
        size = get_screen_size()
        cx, cy = size[0] // 2, size[1] // 2
        amount = -500 if direction.lower() == "down" else 500
        scroll(cx, cy, amount)
        return f"Scrolled {direction}."
    except Exception as e:
        log_error("scroll_screen", e)
        return f"Scroll failed: {e}"

def click_mouse_tool(button: str = "left", clicks: int = 1) -> str:
    try:
        from horizon.actions import click, get_mouse_position
        x, y = get_mouse_position()
        click(x, y, button=button, clicks=clicks)
        return f"Clicked {button} mouse button {clicks} times at current cursor position."
    except Exception as e:
        return f"Mouse click failed: {e}"

def click_element_tool(label: str, context: str = "") -> str:
    try:
        from horizon.actions import click_element
        from horizon.memory import record_action_context, get_action_context
        
        if label.lower() in ["it", "that", "this", "the button", "there"]:
            label = get_action_context().get("last_target", "")
            if not label:
                return "Failed. I don't know what you are referring to."
                
        success = click_element(label, context)
        if success:
            record_action_context("click", target=label)
            return f"Successfully clicked '{label}'"
        return f"Could not find '{label}' on screen."
    except Exception as e:
        return f"Click failed: {e}"

def move_cursor_tool(label: str, context: str = "") -> str:
    try:
        from horizon.actions import move_to_element
        from horizon.memory import record_action_context, get_action_context
        
        if label.lower() in ["it", "that", "this", "the button", "there", "icon", "the icon"]:
            stored = get_action_context().get("last_target", "")
            if stored:
                label = stored
                
        success = move_to_element(label, context)
        if success:
            record_action_context("move", target=label)
            return f"Moved cursor to '{label}'"
        return f"Could not find '{label}' on screen."
    except Exception as e:
        return f"Move failed: {e}"

def type_text_tool(text: str) -> str:
    try:
        from horizon.actions import type_text
        from horizon.memory import record_action_context
        type_text(text)
        record_action_context("type", text=text)
        return f"Typed text."
    except Exception as e:
        return f"Typing failed: {e}"

def press_key_tool(key: str) -> str:
    try:
        from horizon.actions import press_key
        press_key(key)
        return f"Pressed the '{key}' key."
    except Exception as e:
        return f"Key press failed: {e}"

def copy_text_tool() -> str:
    try:
        from horizon.actions import copy_text
        txt = copy_text()
        return f"Copied {len(txt)} chars of text." if txt else "Nothing copied."
    except Exception as e:
        return f"Copying failed: {e}"


# ── Unified Tool Registry (for agent) ─────────────────────────────────────

from horizon.internet import (
    search_and_answer, get_weather, get_news, fetch_page, quick_answer
)

TOOLS_REGISTRY = {
    # System
    "get_system_time":       get_system_time,
    "get_system_date":       get_system_date,
    "control_system":        control_system,
    "system_info":           system_info,
    # Apps & files
    "open_application":      open_application,
    "close_application":     close_application,
    "find_file":             find_file,
    "open_file":             open_file,
    "open_folder":           open_folder,
    "read_file":             read_file,
    "list_directory":        list_directory,
    # Processes
    "kill_process":          kill_process,
    "get_running_processes": get_running_processes,
    # Browser / legacy search
    "search_on_browser":     search_on_browser,
    "search_internet":       search_internet,
    # Real internet access
    "search_and_answer":     search_and_answer,   # search + read results
    "get_weather":           get_weather,          # weather for any location
    "get_news":              get_news,             # latest news headlines
    "fetch_page":            fetch_page,           # read any URL
    "quick_answer":          quick_answer,         # instant fact lookup
    # Vision
    "read_screen":           read_screen,
    "read_taskbar":          read_taskbar,
    # Mouse & Keyboard Control
    "click_element":         click_element_tool,
    "click_mouse":           click_mouse_tool,
    "move_cursor":           move_cursor_tool,
    "type_text":             type_text_tool,
    "press_key":             press_key_tool,
    "copy_text":             copy_text_tool,
    "scroll_screen":         scroll_screen,
}
