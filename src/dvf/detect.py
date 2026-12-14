"""Detect installed Discord clients and their architecture.

Purely informational: the network-level fix works regardless of client or
layout. We surface this so the user can see their client is covered, and to
make the "works on the new client" point concretely true.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

# channel folder name -> (pretty label, main exe name)
CHANNELS = {
    "Discord": ("Discord (Stable)", "Discord.exe"),
    "DiscordPTB": ("Discord PTB", "DiscordPTB.exe"),
    "DiscordCanary": ("Discord Canary", "DiscordCanary.exe"),
    "DiscordDevelopment": ("Discord Development", "DiscordDevelopment.exe"),
}


@dataclass
class DiscordInstall:
    channel: str
    label: str
    root: Path
    exe: Path | None
    version: str | None
    layout: str               # "phoenix" (new) | "legacy" | "unknown"
    voice_out_of_process: bool  # True on the new client (discord_media.exe)
    notes: list[str] = field(default_factory=list)

    @property
    def covered(self) -> bool:
        # Network-level fix is client-agnostic, so every detected install is covered.
        return True


def _newest(root: Path, prefix: str) -> Path | None:
    cands = [p for p in root.glob(f"{prefix}*") if p.is_dir()]
    if not cands:
        return None

    def ver_key(p: Path):
        m = re.findall(r"(\d+)", p.name)
        return tuple(int(x) for x in m) if m else (0,)

    return sorted(cands, key=ver_key)[-1]


def detect_installs() -> list[DiscordInstall]:
    base = os.environ.get("LOCALAPPDATA")
    found: list[DiscordInstall] = []
    if not base:
        return found
    base_p = Path(base)
    for folder, (label, exe_name) in CHANNELS.items():
        root = base_p / folder
        if not root.exists():
            continue

        phoenix = _newest(root, "phoenix-")
        legacy = _newest(root, "app-")
        layout = "unknown"
        exe = None
        voice_out = False
        notes: list[str] = []

        if phoenix and (phoenix / exe_name).exists():
            layout = "phoenix"
            exe = phoenix / exe_name
            voice_out = True
            notes.append("New client — voice runs in a separate media process; "
                         "the old DLL-injection trick (Drover) can't reach it, "
                         "but the network-level fix does.")
        elif legacy and (legacy / exe_name).exists():
            layout = "legacy"
            exe = legacy / exe_name
            voice_out = False
            notes.append("Older client layout.")
        else:
            # Root exists but no recognizable build folder yet (e.g. updating).
            direct = root / exe_name
            if direct.exists():
                exe = direct

        version = None
        if exe is not None:
            m = re.search(r"(?:phoenix|app)-([0-9][0-9.]*)", str(exe.parent.name))
            if m:
                version = m.group(1)

        found.append(DiscordInstall(
            channel=folder, label=label, root=root, exe=exe, version=version,
            layout=layout, voice_out_of_process=voice_out, notes=notes,
        ))
    return found
