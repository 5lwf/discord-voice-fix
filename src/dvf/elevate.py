"""Admin (UAC) detection and one-time self-elevation.

The guided fix auto-cycles strategies, so instead of prompting for admin on every
step we elevate the whole app ONCE: when an admin action is needed and we aren't
elevated, we relaunch ourselves elevated with an intent flag and hand off. From
then on all service work happens in-process with no further prompts.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra: list[str]) -> bool:
    """Relaunch this program elevated (UAC), passing `extra` args. The new,
    elevated process shows its window normally. Returns True if the elevated
    process was launched (caller should then exit), False if the user declined
    or it failed."""
    if getattr(sys, "frozen", False):
        exe = sys.executable
        params = subprocess.list2cmdline(extra)
    else:
        exe = sys.executable  # python.exe
        params = subprocess.list2cmdline(["-m", "dvf", *extra])

    SW_SHOWNORMAL = 1
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None,
                                             SW_SHOWNORMAL)
    return int(rc) > 32
