"""
Horizon Logger — timestamped action logging to horizon.log
"""

import logging
import os
from datetime import datetime

LOG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "horizon.log")

logging.basicConfig(
    level=logging.WARNING,   # suppress COM/pyttsx3 debug spam
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
    ]
)

_logger = logging.getLogger("horizon")
_logger.setLevel(logging.DEBUG)  # Horizon's own logger stays verbose


def log(level: str, message: str):
    """Log a message at the given level: debug, info, warning, error, critical."""
    level = level.lower()
    getattr(_logger, level, _logger.info)(message)


def log_action(action: str, result: str = "", context: str = ""):
    """Convenience method for logging an executed action."""
    msg = f"ACTION: {action}"
    if result:
        msg += f" | RESULT: {result}"
    if context:
        msg += f" | CONTEXT: {context}"
    _logger.info(msg)


def log_error(action: str, error: Exception):
    """Log a failed action with its exception."""
    _logger.error(f"FAILED: {action} | ERROR: {type(error).__name__}: {error}")


def log_risk(action: str, reason: str):
    """Log a flagged risky action."""
    _logger.warning(f"RISK FLAGGED: {action} | REASON: {reason}")
