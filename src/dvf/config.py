"""Paths and small persistent settings (engine location, chosen strategy)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Upstream engine (official, do not rehost — fetched from here on demand).
ENGINE_REPO = "Flowseal/zapret-discord-youtube"
GITHUB_API_LATEST = f"https://api.github.com/repos/{ENGINE_REPO}/releases/latest"
# Hosts we accept release downloads from.
ALLOWED_DOWNLOAD_HOSTS = {"github.com", "objects.githubusercontent.com",
                          "release-assets.githubusercontent.com"}


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    d = Path(base) / "DiscordVoiceFix"
    d.mkdir(parents=True, exist_ok=True)
    return d


def bundled_dir() -> Path:
    """Folder next to the running .exe / script where a bundled engine may sit."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def config_path() -> Path:
    return app_data_dir() / "config.json"


def load_config() -> dict:
    p = config_path()
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except Exception:
            return {}
    return {}


def save_config(cfg: dict) -> None:
    config_path().write_text(json.dumps(cfg, indent=2), "utf-8")


def default_engine_dir() -> Path:
    return app_data_dir() / "engine"
