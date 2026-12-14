"""Discord Voice Fix — a friendly front-end for the network-level DPI-bypass
that keeps Discord voice working on every client (Stable / PTB / Canary and the
new "phoenix" client), installed as a background service so it just works every
time you open Discord.

This app does NOT inject into or modify Discord. It drives the open-source
`zapret` engine (WinDivert-based) which operates at the network layer. See
CREDITS.md for attribution and licensing.
"""

__app_name__ = "Discord Voice Fix"
__version__ = "0.1.0"

# Windows service name. We deliberately reuse the name the upstream zapret
# bundle uses, so this app and a manual install manage the SAME single service
# instead of two that would fight over the WinDivert driver.
SERVICE_NAME = "zapret"
SERVICE_DISPLAY = "Discord Voice Fix (zapret)"
