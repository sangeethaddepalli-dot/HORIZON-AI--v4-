"""
Horizon Safety Module — Risk detection and confirmation gate.
"""

import re
from horizon.logger import log, log_risk


# ── Risk patterns ──────────────────────────────────────────────────────────

RISKY_PATTERNS = [
    (r"\bdelete\b|\bremove\b|\brmdir\b|\berase\b",           "File deletion"),
    (r"\bformat\b",                                            "Disk formatting"),
    (r"\bshutdown\b|\bpoweroff\b|\bpower off\b",              "System shutdown"),
    (r"\brestart\b|\breboot\b",                                "System restart"),
    (r"\bregistry\b|\bregedit\b",                              "Registry modification"),
    (r"\buninstall\b",                                         "Software uninstall"),
    (r"\bkill\b.*\bprocess\b|\btaskkill\b",                   "Process termination"),
    (r"\bformat\s+[a-z]:\b",                                   "Drive format"),
    (r"\bdrop\s+table\b|\btruncate\b",                        "Database destruction"),
    (r"\brm\s+-rf\b",                                          "Recursive file deletion"),
]

ALWAYS_SAFE = [
    "open", "search", "volume", "brightness", "screenshot",
    "type", "click", "scroll", "move", "read", "time", "weather"
]


def is_risky(action: str) -> tuple[bool, str]:
    """
    Check if an action is potentially risky.
    Returns (is_risky: bool, reason: str)
    """
    action_lower = action.lower()

    # Fast-pass for known safe actions
    for safe in ALWAYS_SAFE:
        if safe in action_lower:
            return False, ""

    for pattern, reason in RISKY_PATTERNS:
        if re.search(pattern, action_lower, re.IGNORECASE):
            log_risk(action, reason)
            return True, reason

    return False, ""


def confirm(message: str) -> bool:
    """
    Ask the user to confirm a risky action.
    Returns True if confirmed, False if rejected.
    """
    print(f"\n⚠️  HORIZON Safety Check: {message}")
    response = input("   Confirm? (y/n): ").strip().lower()
    confirmed = response in ("y", "yes")
    log("info", f"Safety confirmation for '{message}': {'APPROVED' if confirmed else 'REJECTED'}")
    return confirmed


def safety_check(action: str) -> bool:
    """
    Full safety gate: check risk then confirm if needed.
    Returns True if action is safe to proceed.
    """
    risky, reason = is_risky(action)
    if risky:
        return confirm(f"{reason} detected: '{action}'")
    return True
