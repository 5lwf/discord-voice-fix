# Credits & third-party software

**Discord Voice Fix is a front-end only.** It does not contain or modify
Discord, and it does not implement DPI bypass itself. All the actual network
work is done by the open-source **zapret** engine, which this app downloads
from its official release page and runs as a Windows service.

## zapret-discord-youtube (the engine)
- Project: https://github.com/Flowseal/zapret-discord-youtube
- A Windows-focused distribution of `zapret`, preconfigured for Discord and
  YouTube. This app fetches its official release archive at runtime and does
  **not** re-host or bundle its binaries.
- License: see that project's repository.

## zapret (upstream)
- Project: https://github.com/bol-van/zapret
- The underlying DPI-bypass engine (`winws`/`winws2`).
- License: see that project's repository.

## WinDivert
- Project: https://github.com/basil00/Divert / https://reqrypt.org/windivert.html
- The user-mode packet capture/injection driver the engine uses.
- License: LGPL/GPL/proprietary (dual-licensed) — see that project.

## Relationship to "Drover"
Drover (https://github.com/hdrover/discord-drover) was a different approach:
it sideloaded a `version.dll` into Discord and manipulated voice packets
**inside** Discord's process. That stopped working on Discord's new client
because voice moved into a separate media process and the main executable no
longer loads a side-by-side `version.dll`. This app deliberately does **not**
inject into Discord; it fixes traffic at the network layer, which is why it
keeps working across Discord updates and on every client channel.

This app is not affiliated with or endorsed by Discord, zapret, WinDivert, or
the Drover project.
