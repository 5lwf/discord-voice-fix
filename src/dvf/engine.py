"""Locate / download the zapret engine and manage persistence.

winws2.exe is a normal console program, not a Windows service binary, so we do
NOT register it as a service (the SCM would kill it for never reporting READY).
Instead we run it the proven way — the exact process the manual launcher starts —
under a hidden Scheduled Task as SYSTEM that fires at boot (and logon), so the
Discord voice fix is always on with no window and nothing to keep open.

These mutations require admin; the app elevates itself once (see elevate.py).
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
import urllib.request
import xml.sax.saxutils as _xml
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from . import SERVICE_NAME, __app_name__
from . import config as cfg
from .strategies import build_winws_arguments, list_strategies

_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
TASK_NAME = "DiscordVoiceFix"


def _run(cmd, shell=False, timeout=30) -> subprocess.CompletedProcess:
    """Run a command, never blocking the caller forever.

    stdin=DEVNULL is essential: in a PyInstaller --windowed (noconsole) app there
    are no standard handles, and a child process that inherits an invalid stdin
    handle fails or hangs. Redirecting all three streams keeps subprocess working
    in the frozen GUI exactly as it does from a console."""
    try:
        return subprocess.run(cmd, shell=shell, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL,
                              creationflags=_NO_WINDOW, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="timed out")


def kill_stray_winws() -> None:
    """Terminate any loose winws2.exe (e.g. left over from a manual run or a
    previous strategy). Only one can own the WinDivert driver at a time, so a
    stray one makes every new start conflict. MUST run elevated to be effective."""
    _run(["taskkill", "/F", "/IM", "winws2.exe"], timeout=15)
    # taskkill returns before the process (and its WinDivert handle) is fully
    # gone; starting the next strategy too early can make it fail to open the
    # driver. Wait until it has actually exited.
    for _ in range(20):
        if not _winws_running():
            break
        time.sleep(0.25)
    time.sleep(0.5)


_probes_left = 2   # capture winws2's own error for the first couple of failures


def _probe_winws_error(engine_dir: Path, strategy: str) -> str:
    """When a strategy won't stay running under the task we can't see why
    (it runs hidden as SYSTEM). Start winws2 directly for a few seconds and
    return its last output lines, so the log says what actually went wrong."""
    global _probes_left
    if _probes_left <= 0:
        return ""
    _probes_left -= 1
    winws = engine_dir / "bin" / "winws2.exe"
    try:
        cmd = f'"{winws}" {build_winws_arguments(engine_dir, strategy)}'
        p = subprocess.Popen(cmd, cwd=str(engine_dir / "bin"), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             creationflags=_NO_WINDOW)
        try:
            out, _ = p.communicate(timeout=4)
            note = f"exit code {p.returncode}"
        except subprocess.TimeoutExpired:
            p.kill()
            out, _ = p.communicate(timeout=5)
            note = "ran fine when started directly (task problem?)"
        kill_stray_winws()
        lines = [l.strip() for l in out.decode("utf-8", "replace").splitlines() if l.strip()]
        return f"{note}: " + " | ".join(lines[-3:])
    except Exception as e:
        return f"probe failed: {e!r}"


def log_event(text: str) -> None:
    """Append a line to log.txt in the app folder, so a failed run can be
    sent to support instead of guessed at. Never raises."""
    try:
        path = cfg.app_data_dir() / "log.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 200_000:
            path.write_text("", encoding="utf-8")
        with open(path, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except Exception:
        pass


# Files the engine's launchers create on every run (service.bat load_user_lists).
# Every strategy passes them to winws2, which exits if one is missing — and a
# fresh download doesn't ship them. Contents match what the batch `echo` writes.
_USER_LISTS = {
    "ipset-exclude-user.txt": "203.0.113.113/32\r\n",
    "list-general-user.txt": "# Never leave this file empty\r\ndomain.example.abc\r\n",
    "list-exclude-user.txt": "domain.example.abc\r\n",
}


def prepare_engine(engine_dir: Path) -> None:
    """Do the setup the engine's own launcher does before starting winws2:
    create the user list files (load_user_lists) and turn on TCP timestamps
    (tcp_enable), which some strategies rely on. MUST run elevated (netsh)."""
    lists = engine_dir / "lists"
    lists.mkdir(exist_ok=True)
    for name, text in _USER_LISTS.items():
        p = lists / name
        if not p.exists():
            p.write_bytes(text.encode("ascii"))
    q = _run(["netsh", "interface", "tcp", "show", "global"], timeout=10)
    ts = [l for l in q.stdout.splitlines() if "timestamps" in l.lower()]
    if not any("enabled" in l.lower() for l in ts):
        _run(["netsh", "interface", "tcp", "set", "global", "timestamps=enabled"],
             timeout=15)


# Set when something on this PC (not the network) stops winws2 from running,
# so the app can tell the user what it is instead of a generic message.
pc_problem = ""


def _service_state(name: str):
    """State number of a Windows service (4 = running), or None if the service
    doesn't exist. Reads the number, so it works on any Windows language."""
    q = _run(["sc", "query", name], timeout=10)
    m = re.search(r":\s+(\d)\s+[A-Z_]+", q.stdout)
    return int(m.group(1)) if m else None


def ensure_bfe() -> bool:
    """WinDivert needs Windows' Base Filtering Engine (BFE). "Lite" / debloated
    Windows builds often turn it off, and then every strategy dies with
    "error opening filter: no more endpoints available from the endpoint
    mapper". Turn it back on if needed. MUST run elevated."""
    global pc_problem
    state = _service_state("BFE")
    if state == 4:
        return True
    if state is None:
        log_event("Base Filtering Engine (BFE) service is missing from this Windows")
        pc_problem = "bfe_missing"
        return False
    log_event(f"Base Filtering Engine (BFE) not running (state {state}) -> turning it on")
    _run(["sc", "config", "BFE", "start=", "auto"], timeout=15)
    _run(["sc", "start", "BFE"], timeout=20)
    for _ in range(20):
        if _service_state("BFE") == 4:
            log_event("BFE is running now")
            return True
        time.sleep(0.5)
    log_event("could not start BFE")
    pc_problem = "bfe_off"
    return False


def _winws_running() -> bool:
    q = _run(["tasklist", "/FI", "IMAGENAME eq winws2.exe", "/NH"], timeout=10)
    return "winws2.exe" in q.stdout


def _task_xml(engine_dir: Path, strategy: str) -> str:
    """Scheduled-task definition: run winws2.exe (with the strategy's args) as
    SYSTEM, hidden, at boot and at logon, never time-limited."""
    winws = str(engine_dir / "bin" / "winws2.exe")
    workdir = str(engine_dir / "bin")
    args = build_winws_arguments(engine_dir, strategy)
    cmd_x = _xml.escape(winws)
    args_x = _xml.escape(args, {'"': "&quot;"})
    work_x = _xml.escape(workdir)
    desc_x = _xml.escape(f"{__app_name__} — keeps Discord voice working (zapret DPI bypass).")
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
        f"  <RegistrationInfo><Description>{desc_x}</Description></RegistrationInfo>\n"
        "  <Triggers>\n"
        "    <BootTrigger><Enabled>true</Enabled></BootTrigger>\n"
        "    <LogonTrigger><Enabled>true</Enabled></LogonTrigger>\n"
        "  </Triggers>\n"
        '  <Principals><Principal id="Author">\n'
        "    <UserId>S-1-5-18</UserId>\n"
        "    <RunLevel>HighestAvailable</RunLevel>\n"
        "  </Principal></Principals>\n"
        "  <Settings>\n"
        "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\n"
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\n"
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\n"
        "    <AllowHardTerminate>true</AllowHardTerminate>\n"
        "    <StartWhenAvailable>true</StartWhenAvailable>\n"
        "    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\n"
        "    <Enabled>true</Enabled>\n"
        "    <Hidden>true</Hidden>\n"
        "    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>\n"
        "    <RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure>\n"
        "  </Settings>\n"
        '  <Actions Context="Author">\n'
        f"    <Exec><Command>{cmd_x}</Command><Arguments>{args_x}</Arguments>"
        f"<WorkingDirectory>{work_x}</WorkingDirectory></Exec>\n"
        "  </Actions>\n"
        "</Task>\n"
    )


# ---------------------------------------------------------------- engine lookup
def is_engine_dir(path: Path) -> bool:
    try:
        return (path / "bin" / "winws2.exe").exists() and any(
            path.glob("general*.bat"))
    except Exception:
        return False


def find_engine() -> Path | None:
    """Preference: saved config -> bundled ./engine -> app-data engine -> a
    zapret folder the user already has in common spots."""
    c = cfg.load_config()
    saved = c.get("engine_dir")
    if saved and is_engine_dir(Path(saved)):
        return Path(saved)
    candidates = [
        cfg.bundled_dir() / "engine",
        cfg.default_engine_dir(),
        Path.home() / "zapret",
        Path.home() / "Downloads" / "zapret",
    ]
    for p in candidates:
        if is_engine_dir(p):
            return p
    return None


def set_engine(path: Path) -> None:
    c = cfg.load_config()
    c["engine_dir"] = str(path)
    cfg.save_config(c)


# ------------------------------------------------------------------- downloading
def _latest_release_asset() -> tuple[str, str]:
    """Return (filename, download_url) of the .zip asset of the latest release."""
    req = urllib.request.Request(cfg.GITHUB_API_LATEST,
                                 headers={"User-Agent": "DiscordVoiceFix",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8"))
    for asset in data.get("assets", []):
        name = asset.get("name", "")
        url = asset.get("browser_download_url", "")
        if name.lower().endswith(".zip") and url:
            host = urlparse(url).hostname or ""
            if host not in cfg.ALLOWED_DOWNLOAD_HOSTS:
                raise RuntimeError(f"Refusing download from unexpected host: {host}")
            return name, url
    raise RuntimeError("No .zip asset found in the latest engine release.")


def download_engine(progress=None) -> Path:
    """Download + extract the official engine into the app-data engine folder.
    Returns the engine directory. `progress(fraction_or_None, text)` optional."""
    def say(frac, text):
        if progress:
            progress(frac, text)

    say(None, "Checking latest engine release…")
    name, url = _latest_release_asset()

    host = urlparse(url).hostname or ""
    if host not in cfg.ALLOWED_DOWNLOAD_HOSTS:
        raise RuntimeError(f"Refusing download from unexpected host: {host}")

    tmp = Path(tempfile.mkdtemp(prefix="dvf_engine_"))
    zip_path = tmp / name
    say(0.0, f"Downloading {name}…")
    req = urllib.request.Request(url, headers={"User-Agent": "DiscordVoiceFix"})
    with urllib.request.urlopen(req, timeout=60) as r:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        with open(zip_path, "wb") as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                say(done / total if total else None,
                    f"Downloading {name}… {done // 1024} KB")

    say(None, "Extracting…")
    extract_root = tmp / "x"
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(extract_root)

    # The archive has a single top-level folder; find the real engine root.
    src = extract_root
    if not is_engine_dir(src):
        subs = [p for p in extract_root.iterdir() if p.is_dir()]
        for p in subs:
            if is_engine_dir(p):
                src = p
                break
        else:
            raise RuntimeError("Downloaded archive did not contain a valid engine.")

    dest = cfg.default_engine_dir()
    if dest.exists():
        import shutil
        shutil.rmtree(dest, ignore_errors=True)
    import shutil
    shutil.copytree(src, dest)
    set_engine(dest)
    say(1.0, "Engine ready.")
    return dest


# -------------------------------------------------------------- service status
@dataclass
class ServiceStatus:
    installed: bool
    running: bool
    strategy: str | None


def _task_exists() -> bool:
    q = _run(["schtasks", "/query", "/tn", TASK_NAME], timeout=10)
    return q.returncode == 0


def _cleanup_old_service() -> None:
    """Remove the Windows service earlier versions of this app created, so a
    machine that ran a previous build is left clean."""
    _run(["sc", "stop", SERVICE_NAME], timeout=15)
    _run(["sc", "delete", SERVICE_NAME], timeout=15)


def service_status() -> ServiceStatus:
    """'installed' = a strategy was successfully applied (we record it only on
    success and clear it on removal) or the task is visible; 'running' = winws2
    is live. A non-admin app can't query a SYSTEM task (access denied), so the
    saved strategy is what keeps the home screen correct after a reboot."""
    strategy = cfg.load_config().get("active_strategy")
    installed = bool(strategy) or _task_exists()
    running = _winws_running()
    return ServiceStatus(installed, running, strategy)


# ----------------------------------------------------- task mutations (admin)
def install_service(engine_dir: Path, strategy: str) -> dict:
    """Install + start the hidden scheduled task for `strategy`, then confirm
    winws2 is actually running. MUST run elevated. (Name kept for the GUI.)"""
    global pc_problem
    if not is_engine_dir(engine_dir):
        return {"ok": False, "message": "Engine folder is missing or incomplete.",
                "started": False}
    if strategy not in list_strategies(engine_dir):
        return {"ok": False, "message": f"Strategy '{strategy}' not found in engine.",
                "started": False}

    try:
        prepare_engine(engine_dir)
        ensure_bfe()
        xml_text = _task_xml(engine_dir, strategy)
    except Exception as e:
        log_event(f"setup failed for {strategy}: {e!r}")
        return {"ok": False, "message": f"Could not prepare strategy: {e}", "started": False}
    log_event(f"trying: {strategy}")

    # Clear previous task / stray winws / old-style service so only one winws runs.
    _run(["schtasks", "/end", "/tn", TASK_NAME], timeout=15)
    _run(["schtasks", "/delete", "/tn", TASK_NAME, "/f"], timeout=15)
    kill_stray_winws()
    _cleanup_old_service()

    xml_path = Path(tempfile.gettempdir()) / "dvf_task.xml"
    xml_path.write_text(xml_text, encoding="utf-16")
    c = _run(["schtasks", "/create", "/tn", TASK_NAME, "/xml", str(xml_path), "/f"],
             timeout=20)
    try:
        xml_path.unlink()
    except Exception:
        pass
    if c.returncode != 0:
        log_event(f"task register failed for {strategy}: {(c.stdout + c.stderr).strip()}")
        return {"ok": False,
                "message": f"Couldn't register task: {c.stdout} {c.stderr}".strip(),
                "started": False}

    # Fire it now and confirm winws2 actually comes up.
    _run(["schtasks", "/run", "/tn", TASK_NAME], timeout=20)
    started = False
    for _ in range(10):
        if _winws_running():
            started = True
            break
        time.sleep(0.6)
    # It has to STAY up: with a bad argument or a missing file winws2 starts and
    # then exits within a second or two, which a single check would miss.
    if started:
        for _ in range(4):
            time.sleep(1.0)
            if not _winws_running():
                started = False
                break

    if started:
        cfg.save_config({**cfg.load_config(), "active_strategy": strategy})
        msg = "Running, and set to start automatically with Windows."
        log_event(f"started OK: {strategy}")
    else:
        # This strategy didn't come up; leave nothing behind before the next try.
        _run(["schtasks", "/end", "/tn", TASK_NAME], timeout=15)
        _run(["schtasks", "/delete", "/tn", TASK_NAME, "/f"], timeout=15)
        kill_stray_winws()
        why = _probe_winws_error(engine_dir, strategy)
        msg = "This strategy didn't start."
        log_event(f"did NOT stay running: {strategy}" + (f" -> {why}" if why else ""))
        if "endpoint mapper" in why:
            pc_problem = pc_problem or "bfe_off"
    return {"ok": started, "message": msg, "strategy": strategy, "started": started}


def remove_service() -> dict:
    """Stop + delete the task and kill winws. MUST run elevated."""
    _run(["schtasks", "/end", "/tn", TASK_NAME], timeout=15)
    _run(["schtasks", "/delete", "/tn", TASK_NAME, "/f"], timeout=15)
    kill_stray_winws()
    _cleanup_old_service()
    cfg.save_config({**cfg.load_config(), "active_strategy": None})
    return {"ok": True, "message": "Removed. Discord is back to its normal networking."}


def start_service() -> dict:
    s = _run(["schtasks", "/run", "/tn", TASK_NAME], timeout=20)
    ok = s.returncode == 0
    return {"ok": ok, "message": "Started." if ok else f"Could not start: {s.stdout} {s.stderr}".strip()}


def stop_service() -> dict:
    _run(["schtasks", "/end", "/tn", TASK_NAME], timeout=15)
    kill_stray_winws()
    return {"ok": True, "message": "Stopped."}
