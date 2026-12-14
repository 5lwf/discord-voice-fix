"""Tkinter GUI for Discord Voice Fix."""
from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __app_name__, __version__
from . import detect, engine, elevate
from .strategies import list_strategies, default_strategy

SUPPORT = "Support:  DM @kk5a   ·   discord.gg/dhabi"


def asset_path(name: str) -> Path:
    """Locate a bundled asset in dev and in the PyInstaller onefile bundle."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    for cand in (base / "assets" / name, base / name,
                 Path(__file__).resolve().parents[2] / "assets" / name):
        if cand.exists():
            return cand
    return base / "assets" / name


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.engine_dir: Path | None = None
        root.title(f"{__app_name__}  v{__version__}")
        root.geometry("640x560")
        root.minsize(560, 500)

        self._busy = False
        self._build()
        self.refresh()

    # ---------------------------------------------------------------- layout
    def _build(self):
        pad = {"padx": 12, "pady": 6}
        header = ttk.Frame(self.root)
        header.pack(fill="x", **pad)
        ttk.Label(header, text=__app_name__, font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(header, text="Fixes Discord voice when your network blocks it "
                               "(UAE / Etisalat / du). Background service — works on the "
                               "new Discord (phoenix) and normal Discord.",
                  wraplength=600, foreground="#555").pack(anchor="w")

        # Detected clients
        box1 = ttk.LabelFrame(self.root, text="Detected Discord")
        box1.pack(fill="x", **pad)
        self.clients_lbl = ttk.Label(box1, text="…", justify="left", wraplength=600)
        self.clients_lbl.pack(anchor="w", padx=10, pady=8)

        # Engine
        box2 = ttk.LabelFrame(self.root, text="Engine (network fix)")
        box2.pack(fill="x", **pad)
        self.engine_lbl = ttk.Label(box2, text="…", justify="left", wraplength=600)
        self.engine_lbl.pack(anchor="w", padx=10, pady=(8, 4))
        erow = ttk.Frame(box2)
        erow.pack(fill="x", padx=10, pady=(0, 8))
        self.btn_download = ttk.Button(erow, text="Download engine", command=self.on_download)
        self.btn_download.pack(side="left")
        self.btn_browse = ttk.Button(erow, text="Use existing folder…", command=self.on_browse)
        self.btn_browse.pack(side="left", padx=6)

        # Status + strategy
        box3 = ttk.LabelFrame(self.root, text="Fix status")
        box3.pack(fill="x", **pad)
        self.status_lbl = ttk.Label(box3, text="…", justify="left", wraplength=600)
        self.status_lbl.pack(anchor="w", padx=10, pady=(8, 4))

        srow = ttk.Frame(box3)
        srow.pack(fill="x", padx=10, pady=4)
        ttk.Label(srow, text="Strategy:").pack(side="left")
        self.strategy_var = tk.StringVar()
        self.strategy_cb = ttk.Combobox(srow, textvariable=self.strategy_var,
                                        state="readonly", width=34)
        self.strategy_cb.pack(side="left", padx=6)
        ttk.Label(srow, text="(try 'general' first; if voice still lags, pick an ALT and re-apply)",
                  foreground="#777").pack(side="left")

        brow = ttk.Frame(box3)
        brow.pack(fill="x", padx=10, pady=(6, 10))
        self.btn_install = ttk.Button(brow, text="Apply & auto-start", command=self.on_install)
        self.btn_install.pack(side="left")
        self.btn_remove = ttk.Button(brow, text="Remove", command=self.on_remove)
        self.btn_remove.pack(side="left", padx=6)
        self.btn_start = ttk.Button(brow, text="Start", command=self.on_start)
        self.btn_start.pack(side="left")
        self.btn_stop = ttk.Button(brow, text="Stop", command=self.on_stop)
        self.btn_stop.pack(side="left", padx=6)
        self.btn_refresh = ttk.Button(brow, text="Refresh", command=self.refresh)
        self.btn_refresh.pack(side="right")

        # Log
        box4 = ttk.LabelFrame(self.root, text="Activity")
        box4.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(box4, height=7, wrap="word", state="disabled",
                           font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=8, pady=8)

        self.prog = ttk.Progressbar(self.root, mode="determinate")

        footer = ttk.Frame(self.root)
        footer.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Label(footer, text=SUPPORT, foreground="#2b5ce6",
                  font=("Segoe UI", 9, "bold")).pack(side="left")

    # --------------------------------------------------------------- helpers
    def say(self, text: str):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_busy(self, busy: bool):
        self._busy = busy
        state = "disabled" if busy else "normal"
        for b in (self.btn_download, self.btn_browse, self.btn_install,
                  self.btn_remove, self.btn_start, self.btn_stop, self.btn_refresh):
            b.configure(state=state)
        if not busy:
            self._sync_button_availability()

    def _sync_button_availability(self):
        has_engine = self.engine_dir is not None
        self.btn_install.configure(state="normal" if has_engine else "disabled")
        self.strategy_cb.configure(state="readonly" if has_engine else "disabled")

    def run_bg(self, fn):
        if self._busy:
            return
        self.set_busy(True)

        def worker():
            try:
                fn()
            finally:
                self.root.after(0, lambda: self.set_busy(False))
        threading.Thread(target=worker, daemon=True).start()

    # ---------------------------------------------------------------- refresh
    def refresh(self):
        # Clients
        installs = detect.detect_installs()
        if not installs:
            self.clients_lbl.configure(
                text="No Discord install found in %LOCALAPPDATA%. The fix will still work "
                     "if Discord is installed elsewhere.")
        else:
            lines = []
            for d in installs:
                tag = {"phoenix": "new client", "legacy": "older client"}.get(d.layout, "?")
                ver = f" {d.version}" if d.version else ""
                lines.append(f"✓ {d.label}{ver}  [{tag}] — covered")
            self.clients_lbl.configure(text="\n".join(lines))

        # Engine
        self.engine_dir = engine.find_engine()
        if self.engine_dir:
            self.engine_lbl.configure(text=f"Found: {self.engine_dir}")
            strategies = list_strategies(self.engine_dir)
            self.strategy_cb.configure(values=strategies)
            if strategies and self.strategy_var.get() not in strategies:
                self.strategy_var.set(default_strategy(self.engine_dir) or strategies[0])
        else:
            self.engine_lbl.configure(
                text="Not installed yet. Click “Download engine” (official zapret, ~2 MB) "
                     "or point to an existing zapret folder.")
            self.strategy_cb.configure(values=[])

        # Service
        st = engine.service_status()
        if not st.installed:
            self.status_lbl.configure(text="● Not applied. Discord uses its normal networking.")
        elif st.running:
            self.status_lbl.configure(
                text=f"● ACTIVE and auto-starting with Windows."
                     + (f"  Strategy: {st.strategy}" if st.strategy else ""))
        else:
            self.status_lbl.configure(
                text="● Installed (auto-start) but currently stopped."
                     + (f"  Strategy: {st.strategy}" if st.strategy else ""))
        self._sync_button_availability()

    # ----------------------------------------------------------------- engine
    def on_download(self):
        self.prog.pack(fill="x", padx=12, pady=(0, 8))
        self.prog.configure(mode="indeterminate")
        self.prog.start(12)

        def task():
            def progress(frac, text):
                def upd():
                    self.say(text)
                    if frac is None:
                        if self.prog["mode"] != "indeterminate":
                            self.prog.configure(mode="indeterminate"); self.prog.start(12)
                    else:
                        self.prog.stop(); self.prog.configure(mode="determinate", value=frac * 100)
                self.root.after(0, upd)
            try:
                self.say("Downloading engine from the official repository…")
                engine.download_engine(progress)
                self.root.after(0, lambda: self.say("Engine installed."))
            except Exception as e:
                self.root.after(0, lambda: self.say(f"Download failed: {e}"))
            finally:
                self.root.after(0, lambda: (self.prog.stop(), self.prog.pack_forget(), self.refresh()))
        self.run_bg(task)

    def on_browse(self):
        folder = filedialog.askdirectory(title="Select your zapret engine folder")
        if not folder:
            return
        p = Path(folder)
        if engine.is_engine_dir(p):
            engine.set_engine(p)
            self.say(f"Using engine: {p}")
            self.refresh()
        else:
            messagebox.showerror(__app_name__,
                                 "That folder doesn't look like a zapret engine "
                                 "(missing bin\\winws2.exe or general*.bat).")

    # ---------------------------------------------------------------- actions
    def _admin(self, action: str, extra: list[str], note: str):
        def task():
            self.say(note)
            res = elevate.run_elevated(action, extra)
            self.root.after(0, lambda: self.say(("✓ " if res.get("ok") else "✗ ") + res.get("message", "")))
            self.root.after(0, self.refresh)
        self.run_bg(task)

    def on_install(self):
        if not self.engine_dir:
            return
        strat = self.strategy_var.get() or default_strategy(self.engine_dir)
        if not strat:
            messagebox.showerror(__app_name__, "No strategy available.")
            return
        self._admin("install",
                    ["--engine", str(self.engine_dir), "--strategy", strat],
                    f"Applying strategy '{strat}' and setting it to auto-start (admin prompt)…")

    def on_remove(self):
        if not messagebox.askyesno(__app_name__, "Remove the voice fix service?"):
            return
        self._admin("remove", [], "Removing the service (admin prompt)…")

    def on_start(self):
        self._admin("start", [], "Starting the service (admin prompt)…")

    def on_stop(self):
        self._admin("stop", [], "Stopping the service (admin prompt)…")


def run_gui() -> int:
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except Exception:
        pass
    try:
        ico = asset_path("app.ico")
        if ico.exists():
            root.iconbitmap(default=str(ico))
    except Exception:
        pass
    App(root)
    root.mainloop()
    return 0
