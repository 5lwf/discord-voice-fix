"""Admin (UAC) detection and self-elevation.

The GUI runs unprivileged. Actions that touch the Windows service layer
(install / remove / start / stop) are performed by re-launching this program
with a hidden CLI sub-command via ShellExecute "runas", which raises the UAC
prompt. The elevated worker writes its result to a file the GUI reads back.
"""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _worker_argv(action: str, extra: list[str]) -> tuple[str, str]:
    """Return (executable, argument_string) to launch the elevated worker."""
    args = ["_svc", action, *extra]
    if getattr(sys, "frozen", False):
        exe = sys.executable
        params = subprocess.list2cmdline(args)
    else:
        exe = sys.executable  # python.exe
        params = subprocess.list2cmdline(["-m", "dvf", *args])
    return exe, params


def run_elevated(action: str, extra: list[str], timeout: int = 120) -> dict:
    """Run an admin action in an elevated child; return its result dict.

    The child writes JSON to a temp result file. Returns
    {"ok": bool, "message": str, ...} or {"ok": False, "message": "cancelled"}
    if the user declines the UAC prompt.
    """
    result_file = Path(tempfile.gettempdir()) / f"dvf_result_{int(time.time()*1000)}.json"
    if result_file.exists():
        result_file.unlink()
    exe, params = _worker_argv(action, [*extra, "--result", str(result_file)])

    SW_HIDE = 0
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, SW_HIDE)
    if int(rc) <= 32:
        # 5 = ERROR_ACCESS_DENIED → user clicked "No" on the UAC prompt.
        if int(rc) == 5:
            return {"ok": False, "message": "You declined the admin prompt, so nothing was changed."}
        return {"ok": False, "message": f"Could not start the elevated helper (code {rc})."}

    deadline = time.time() + timeout
    while time.time() < deadline:
        if result_file.exists():
            try:
                data = json.loads(result_file.read_text("utf-8"))
            except Exception:
                time.sleep(0.2)
                continue
            try:
                result_file.unlink()
            except Exception:
                pass
            return data
        time.sleep(0.3)
    return {"ok": False, "message": "The elevated helper timed out."}
