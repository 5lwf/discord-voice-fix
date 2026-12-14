# Discord Voice Fix

Fixes **Discord voice** when your network blocks or throttles it — built for the
**UAE** (Etisalat / du), where calls lag, sound robotic, or get stuck on
"connecting". Works on the **new Discord (phoenix)** and **normal Discord** —
Stable, PTB and Canary. No VPN needed.

## Use it

1. Download **`DiscordVoiceFix.exe`** from the
   [Releases](https://github.com/5lwf/discord-voice-fix/releases) page.
2. Run it → **Download engine** → **Apply & auto-start** (approve the Windows
   prompt).
3. Open Discord and join a call. Still laggy? Pick an **ALT** strategy and hit
   Apply again.

It installs as a background service, so it just works every time you open
Discord — nothing to keep open. To turn it off: open the app → **Remove**.

## Support

DM **@kk5a** · **discord.gg/dhabi**

---

<sub>Runs the open-source [zapret](https://github.com/Flowseal/zapret-discord-youtube)
engine at the network layer — it doesn't inject into or modify Discord. Windows
only; admin is needed to install the service. GPL‑3.0 — see
[LICENSE](LICENSE) / [CREDITS.md](CREDITS.md). Not affiliated with Discord.</sub>

<details>
<summary>Build from source</summary>

```powershell
python run.py            # run the app
pip install pyinstaller
./build/build_exe.ps1    # -> dist/DiscordVoiceFix.exe
```
</details>
