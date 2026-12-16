# Discord Voice Fix

One-click **Discord voice fix** for the **UAE** (Etisalat / du) — fixes voice
lag, robotic audio and calls stuck on **"RTC Connecting"**. Works on the **new
Discord (phoenix)** and **normal Discord** — Stable, PTB and Canary. No VPN
needed. A free alternative to Drover.

## Use it

![How to use Discord Voice Fix](assets/how-to.png)

1. Download **`DiscordVoiceFix.exe`** from the
   [Releases](https://github.com/5lwf/discord-voice-fix/releases) page.
2. Run it → **Fix my Discord voice** (approve the Windows prompt).
3. Join a Discord call when it asks. Voice good? Press **Yes**. Still bad? Press
   **Still bad** and it tries the next fix automatically.

It runs in the background and starts with Windows, so it just works every time
you open Discord — nothing to keep open. To turn it off: open the app → **Turn it off**.

> **"Windows protected your PC"?** The app isn't code-signed yet — click
> **More info → Run anyway**.
> **Antivirus deleted something?** Some antivirus flags the zapret network
> driver. Allow it in Windows Security → Protection history, then press Fix again.

## Support

DM **@kk5a** · **discord.gg/dhabi**

---

<sub>Runs the open-source [zapret](https://github.com/Flowseal/zapret-discord-youtube)
engine at the network layer — it doesn't inject into or modify Discord. Windows
only; admin is needed to install it. GPL‑3.0 — see
[LICENSE](LICENSE) / [CREDITS.md](CREDITS.md). Not affiliated with Discord.</sub>

<details>
<summary>Build from source</summary>

```powershell
pip install -r requirements.txt
python run.py            # run the app
./build/build_exe.ps1    # -> dist/DiscordVoiceFix.exe
```
</details>
