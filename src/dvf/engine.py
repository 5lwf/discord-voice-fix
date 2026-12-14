"""Locate / download the zapret engine and manage the Windows service.

Service mutations (install/remove/start/stop) require admin and are invoked via
the elevated worker (see elevate.py and __main__.py).
"""
from __future__ import annotations

import json
import subprocess
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from . import SERVICE_NAME, SERVICE_DISPLAY, __app_name__
from . import config as cfg
from .strategies import build_service_binpath, list_strategies

_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW


def _run(cmd, shell=False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, shell=shell, capture_output=True, text=True,
                          creationflags=_NO_WINDOW)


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


def service_status() -> ServiceStatus:
    q = _run(["sc", "query", SERVICE_NAME])
    if q.returncode != 0 or "1060" in (q.stdout + q.stderr):
        return ServiceStatus(False, False, None)
    installed = "SERVICE_NAME" in q.stdout or "STATE" in q.stdout
    running = "RUNNING" in q.stdout
    strategy = None
    r = _run(["reg", "query",
              rf"HKLM\System\CurrentControlSet\Services\{SERVICE_NAME}",
              "/v", "zapret-discord-youtube"])
    if r.returncode == 0:
        for line in r.stdout.splitlines():
            if "zapret-discord-youtube" in line:
                parts = line.split("REG_SZ")
                if len(parts) == 2:
                    strategy = parts[1].strip()
    return ServiceStatus(installed, running, strategy)


# --------------------------------------------------- service mutations (admin)
def install_service(engine_dir: Path, strategy: str) -> dict:
    """Create + start the service for `strategy`. MUST run elevated."""
    if not is_engine_dir(engine_dir):
        return {"ok": False, "message": "Engine folder is missing or incomplete."}
    strategies = list_strategies(engine_dir)
    if strategy not in strategies:
        return {"ok": False, "message": f"Strategy '{strategy}' not found in engine."}

    binpath = build_service_binpath(engine_dir, strategy)

    _run(["sc", "stop", SERVICE_NAME])
    _run(["sc", "delete", SERVICE_NAME])

    create = (f'sc create {SERVICE_NAME} binPath= "{binpath}" '
              f'DisplayName= "{SERVICE_DISPLAY}" start= auto')
    c = _run(create, shell=True)
    if c.returncode != 0:
        return {"ok": False, "message": f"sc create failed: {c.stdout} {c.stderr}".strip()}

    _run(["sc", "description", SERVICE_NAME, "Discord Voice Fix (zapret DPI bypass)"])
    _run(["reg", "add",
          rf"HKLM\System\CurrentControlSet\Services\{SERVICE_NAME}",
          "/v", "zapret-discord-youtube", "/t", "REG_SZ", "/d", strategy, "/f"])
    s = _run(["sc", "start", SERVICE_NAME])
    started = s.returncode == 0 or "RUNNING" in s.stdout or "START_PENDING" in s.stdout
    msg = ("Installed and running. It now auto-starts with Windows — no window to keep open."
           if started else
           "Installed and set to auto-start, but it didn't start right now. "
           "A reboot (or Start from the app) will bring it up.")
    return {"ok": True, "message": msg, "strategy": strategy, "started": started}


def remove_service() -> dict:
    """Stop + delete the service. MUST run elevated."""
    _run(["sc", "stop", SERVICE_NAME])
    d = _run(["sc", "delete", SERVICE_NAME])
    if d.returncode != 0 and "1060" not in (d.stdout + d.stderr):
        return {"ok": False, "message": f"sc delete failed: {d.stdout} {d.stderr}".strip()}
    return {"ok": True, "message": "Removed. Discord will go back to its normal (unfixed) networking."}


def start_service() -> dict:
    s = _run(["sc", "start", SERVICE_NAME])
    ok = s.returncode == 0 or "RUNNING" in s.stdout or "START_PENDING" in s.stdout
    return {"ok": ok, "message": "Started." if ok else f"Could not start: {s.stdout} {s.stderr}".strip()}


def stop_service() -> dict:
    s = _run(["sc", "stop", SERVICE_NAME])
    ok = s.returncode == 0 or "STOPPED" in s.stdout or "STOP_PENDING" in s.stdout
    return {"ok": ok, "message": "Stopped." if ok else f"Could not stop: {s.stdout} {s.stderr}".strip()}
