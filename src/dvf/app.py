"""Modern, guided GUI for Discord Voice Fix (CustomTkinter).

Flow: one button applies the fix, then asks "is voice working?". If not, it
automatically tries the next strategy and asks again — no manual picking. We
elevate the whole app once so the auto-cycle never spams UAC prompts.
"""
from __future__ import annotations

import platform
import queue
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from . import __app_name__, __version__
from . import config, detect, engine, elevate
from .strategies import list_strategies, default_strategy

GITHUB_URL = "https://github.com/5lwf/discord-voice-fix"
DISCORD_URL = "https://discord.gg/dhabi"

BLUE = "#2b5ce6"
BLUE_HOVER = "#1d4ed8"
GREEN = "#22c55e"
GREY = "#6b7280"
AMBER = "#f59e0b"
RED = "#ef4444"


def asset_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    for cand in (base / "assets" / name, base / name,
                 Path(__file__).resolve().parents[2] / "assets" / name):
        if cand.exists():
            return cand
    return base / "assets" / name


class App(ctk.CTk):
    def __init__(self, intent: str | None = None):
        super().__init__()
        self.title(f"{__app_name__}")
        self.geometry("440x600")
        self.resizable(False, False)
        self.configure(fg_color="#15171e")

        try:
            ico = asset_path("app.ico")
            if ico.exists():
                self.after(250, lambda: self.iconbitmap(str(ico)))
        except Exception:
            pass

        self._logo_img = None
        self._busy = False
        self._order: list[str] = []
        self._idx = 0
        self._start_fails = 0
        self._engine = engine.find_engine()

        # Worker threads must never touch Tk directly (it isn't thread-safe and
        # raises "main thread is not in main loop"). They post callables here and
        # the main thread runs them.
        self._q: queue.Queue = queue.Queue()
        self.after(50, self._drain)

        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.pack(fill="both", expand=True, padx=22, pady=20)

        self._build_chrome()
        self.show_home()

        if intent == "fix" and elevate.is_admin():
            self.after(400, self.start_wizard)
        elif intent == "remove" and elevate.is_admin():
            self.after(400, self._do_remove)

    # ---------------------------------------------------------------- chrome
    def _build_chrome(self):
        head = ctk.CTkFrame(self.container, fg_color="transparent")
        head.pack(fill="x")
        try:
            img = Image.open(asset_path("app.png"))
            self._logo_img = ctk.CTkImage(light_image=img, dark_image=img, size=(44, 44))
            ctk.CTkLabel(head, image=self._logo_img, text="").pack(side="left")
        except Exception:
            pass
        tw = ctk.CTkFrame(head, fg_color="transparent")
        tw.pack(side="left", padx=12)
        ctk.CTkLabel(tw, text="Discord Voice Fix",
                     font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(tw, text="UAE Discord voice fix — new & normal Discord",
                     font=ctk.CTkFont(size=12), text_color=GREY).pack(anchor="w")

        # content area that screens render into
        self.body = ctk.CTkFrame(self.container, fg_color="#1b1e27", corner_radius=16)
        self.body.pack(fill="both", expand=True, pady=(18, 14))

        foot = ctk.CTkFrame(self.container, fg_color="transparent")
        foot.pack(fill="x")
        self._link(foot, "GitHub", GITHUB_URL).pack(side="left")
        ctk.CTkLabel(foot, text="Support:", text_color=GREY,
                     font=ctk.CTkFont(size=12)).pack(side="left", padx=(14, 4))
        ctk.CTkLabel(foot, text="@kk5a", text_color="#9aa4b2",
                     font=ctk.CTkFont(size=12, weight="bold")).pack(side="left")
        self._link(foot, "discord.gg/dhabi", DISCORD_URL).pack(side="left", padx=(8, 0))

    def _link(self, master, text, url):
        lbl = ctk.CTkLabel(master, text=text, text_color=BLUE,
                           font=ctk.CTkFont(size=12, weight="bold"), cursor="hand2")
        lbl.bind("<Button-1>", lambda e: webbrowser.open(url))
        return lbl

    def _clear_body(self):
        for w in self.body.winfo_children():
            w.destroy()

    # ----------------------------------------------------------------- utils
    def run_bg(self, fn):
        if self._busy:
            return
        self._busy = True

        def worker():
            try:
                fn()
            except Exception as e:
                self.ui(lambda: self._fatal(f"Unexpected error:\n{type(e).__name__}: {e}"))
            finally:
                self._busy = False
        threading.Thread(target=worker, daemon=True).start()

    def _spawn(self, fn):
        """Run an internal wizard step in the background WITHOUT the busy guard.
        The wizard chains steps from inside other background steps; routing those
        through run_bg() would hit the busy flag and silently never run (the
        cause of the old endless "Applying fix…" freeze)."""
        def worker():
            try:
                fn()
            except Exception as e:
                self.ui(lambda: self._fatal(f"Unexpected error:\n{type(e).__name__}: {e}"))
        threading.Thread(target=worker, daemon=True).start()

    def ui(self, fn):
        """Schedule `fn` on the main (Tk) thread. Safe to call from any thread."""
        self._q.put(fn)

    def _drain(self):
        try:
            while True:
                fn = self._q.get_nowait()
                try:
                    fn()
                except Exception as e:
                    self._fatal(f"Unexpected error:\n{type(e).__name__}: {e}")
        except queue.Empty:
            pass
        try:
            self.after(50, self._drain)
        except Exception:
            pass  # window is closing

    def _status(self):
        return engine.service_status()

    # ---------------------------------------------------------------- screens
    def show_home(self):
        self._clear_body()
        st = self._status()
        self._engine = engine.find_engine()

        pad = ctk.CTkFrame(self.body, fg_color="transparent")
        pad.pack(expand=True, fill="both", padx=24, pady=24)

        # status pill
        pill = ctk.CTkFrame(pad, fg_color="#232733", corner_radius=12)
        pill.pack(fill="x", pady=(4, 18))
        if st.installed and st.running:
            dot, txt, col = "●", "Voice fix is ON — starts with Windows", GREEN
        elif st.installed:
            dot, txt, col = "●", "Voice fix is installed but not running", AMBER
        else:
            dot, txt, col = "●", "Voice fix is OFF", GREY
        row = ctk.CTkFrame(pill, fg_color="transparent")
        row.pack(padx=14, pady=12)
        ctk.CTkLabel(row, text=dot, text_color=col,
                     font=ctk.CTkFont(size=18)).pack(side="left")
        ctk.CTkLabel(row, text=txt, font=ctk.CTkFont(size=13, weight="bold")).pack(side="left", padx=8)

        installs = detect.detect_installs()
        if installs:
            names = ", ".join(d.label.replace("Discord", "").strip(" ()") or "Stable"
                              for d in installs)
            ctk.CTkLabel(pad, text=f"Discord found on this PC: {names}", text_color=GREY,
                         font=ctk.CTkFont(size=12)).pack(pady=(0, 14))

        if st.installed and st.running:
            ctk.CTkLabel(pad, text="You're all set. Voice should be smooth in calls.",
                         text_color="#cfd6e4", font=ctk.CTkFont(size=13),
                         wraplength=320).pack(pady=(4, 16))
            self._big_button(pad, "Re‑run the fix", self.on_fix)
            self._ghost_button(pad, "Turn it off", self.on_remove).pack(pady=(10, 0))
        else:
            ctk.CTkLabel(pad,
                         text="Click the button below to turn it on. It sets everything up, "
                              "then asks you to check a Discord call. If voice still lags, "
                              "it tries the next fix by itself.",
                         text_color="#cfd6e4", font=ctk.CTkFont(size=13),
                         wraplength=330, justify="center").pack(pady=(4, 20))
            self._big_button(pad, "Fix my Discord voice", self.on_fix)

    def show_working(self, text: str):
        self._clear_body()
        pad = ctk.CTkFrame(self.body, fg_color="transparent")
        pad.pack(expand=True, fill="both", padx=24, pady=24)
        ctk.CTkLabel(pad, text="Working…", font=ctk.CTkFont(size=18, weight="bold")).pack(pady=(40, 6))
        self._work_lbl = ctk.CTkLabel(pad, text=text, text_color="#cfd6e4",
                                      font=ctk.CTkFont(size=13), wraplength=330)
        self._work_lbl.pack(pady=(0, 20))
        bar = ctk.CTkProgressBar(pad, mode="indeterminate", progress_color=BLUE, width=280)
        bar.pack(pady=6)
        bar.start()

    def set_working(self, text: str):
        try:
            self._work_lbl.configure(text=text)
        except Exception:
            pass

    def show_ask(self, strategy_label: str):
        self._clear_body()
        pad = ctk.CTkFrame(self.body, fg_color="transparent")
        pad.pack(expand=True, fill="both", padx=24, pady=24)
        ctk.CTkLabel(pad, text="Fix applied ✓",
                     font=ctk.CTkFont(size=18, weight="bold")).pack(pady=(30, 8))
        ctk.CTkLabel(pad,
                     text="In Discord, leave the voice call and join it again "
                          "(a stuck call won't switch to the fix on its own). "
                          "Give it about 10 seconds.\n\n"
                          "Is your voice working clearly now?",
                     text_color="#cfd6e4", font=ctk.CTkFont(size=14),
                     wraplength=330, justify="center").pack(pady=(0, 24))

        self._big_button(pad, "✓  Yes, it works!", self.on_yes, color=GREEN, hover="#16a34a")
        self._ghost_button(pad, "✗  Still bad — try another fix", self.on_no).pack(pady=(12, 6))
        ctk.CTkLabel(pad, text=f"Attempt {self._idx + 1} of {len(self._order)} · {strategy_label}",
                     text_color=GREY, font=ctk.CTkFont(size=11)).pack(pady=(10, 0))

    def show_success(self):
        self._clear_body()
        pad = ctk.CTkFrame(self.body, fg_color="transparent")
        pad.pack(expand=True, fill="both", padx=24, pady=24)
        ctk.CTkLabel(pad, text="🎉", font=ctk.CTkFont(size=40)).pack(pady=(36, 4))
        ctk.CTkLabel(pad, text="All done!",
                     font=ctk.CTkFont(size=20, weight="bold")).pack()
        ctk.CTkLabel(pad,
                     text="The fix is active and auto‑starts with Windows, so your voice "
                          "just works every time you open Discord. Nothing to keep open.",
                     text_color="#cfd6e4", font=ctk.CTkFont(size=13),
                     wraplength=330, justify="center").pack(pady=(10, 22))
        self._big_button(pad, "Done", lambda: self.show_home())

    def show_exhausted(self):
        self._clear_body()
        pad = ctk.CTkFrame(self.body, fg_color="transparent")
        pad.pack(expand=True, fill="both", padx=24, pady=24)
        ctk.CTkLabel(pad, text="Hmm, that's a tough network",
                     font=ctk.CTkFont(size=17, weight="bold")).pack(pady=(34, 8))
        ctk.CTkLabel(pad,
                     text="We tried every built‑in fix. Your network may need a manual "
                          "tweak — reach out and we'll sort it:",
                     text_color="#cfd6e4", font=ctk.CTkFont(size=13),
                     wraplength=330, justify="center").pack(pady=(0, 16))
        ctk.CTkLabel(pad, text="DM @kk5a", font=ctk.CTkFont(size=14, weight="bold")).pack()
        self._link(pad, "discord.gg/dhabi", DISCORD_URL).pack(pady=(4, 8))
        ctk.CTkLabel(pad, text="Send us your log file so we can see what happened.",
                     text_color=GREY, font=ctk.CTkFont(size=12),
                     wraplength=330, justify="center").pack(pady=(0, 10))
        self._ghost_button(pad, "Show log file", self._show_log).pack(pady=(0, 8))
        self._ghost_button(pad, "Start over", lambda: self.show_home()).pack()

    def show_cant_start(self):
        self._clear_body()
        pad = ctk.CTkFrame(self.body, fg_color="transparent")
        pad.pack(expand=True, fill="both", padx=24, pady=24)
        ctk.CTkLabel(pad, text="The fix couldn't start on this PC",
                     font=ctk.CTkFont(size=17, weight="bold")).pack(pady=(34, 8))
        ctk.CTkLabel(pad,
                     text=self._cant_start_text(),
                     text_color="#cfd6e4", font=ctk.CTkFont(size=13),
                     wraplength=330, justify="center").pack(pady=(0, 16))
        ctk.CTkLabel(pad, text="DM @kk5a", font=ctk.CTkFont(size=14, weight="bold")).pack()
        self._link(pad, "discord.gg/dhabi", DISCORD_URL).pack(pady=(4, 16))
        self._ghost_button(pad, "Show log file", self._show_log).pack(pady=(0, 8))
        self._ghost_button(pad, "Start over", lambda: self.show_home()).pack()

    @staticmethod
    def _cant_start_text() -> str:
        if engine.pc_problem in ("bfe_off", "bfe_missing"):
            return ("Windows' \u201cBase Filtering Engine\u201d service is turned off or removed "
                    "on this PC (common on \u201clite\u201d / tweaked Windows). The fix needs it. "
                    "Send us your log file and we'll help:")
        return ("Something on this PC stopped it from running, usually antivirus "
                "or another VPN / DPI tool. Send us your log file and we'll sort it:")

    def _show_log(self):
        log = config.app_data_dir() / "log.txt"
        try:
            if log.exists():
                subprocess.Popen(["explorer", "/select,", str(log)])
            else:
                subprocess.Popen(["explorer", str(log.parent)])
        except Exception:
            pass

    # ---------------------------------------------------------------- buttons
    def _big_button(self, master, text, cmd, color=BLUE, hover=BLUE_HOVER):
        b = ctk.CTkButton(master, text=text, command=cmd, height=48, corner_radius=12,
                          fg_color=color, hover_color=hover,
                          font=ctk.CTkFont(size=15, weight="bold"))
        b.pack(fill="x")
        return b

    def _ghost_button(self, master, text, cmd):
        return ctk.CTkButton(master, text=text, command=cmd, height=40, corner_radius=12,
                             fg_color="transparent", hover_color="#232733",
                             border_width=1, border_color="#3a3f4b", text_color="#cfd6e4",
                             font=ctk.CTkFont(size=13))

    # ----------------------------------------------------------------- actions
    def on_fix(self):
        if not elevate.is_admin():
            if elevate.relaunch_as_admin(["--fix"]):
                self.after(150, self.destroy)
            return
        self.start_wizard()

    def on_remove(self):
        if not elevate.is_admin():
            if elevate.relaunch_as_admin(["--remove"]):
                self.after(150, self.destroy)
            return
        self._do_remove()

    def _do_remove(self):
        self.show_working("Turning the fix off…")
        def task():
            engine.remove_service()
            self.ui(self.show_home)
        self.run_bg(task)

    def start_wizard(self):
        self.show_working("Setting things up…")

        def task():
            # 1) ensure engine
            self._engine = engine.find_engine()
            if self._engine is None:
                self.ui(lambda: self.set_working("Downloading the fix engine (~2 MB)…"))
                try:
                    self._engine = engine.download_engine(
                        lambda frac, text: self.ui(lambda: self.set_working(text)))
                except Exception as e:
                    self.ui(lambda: self._fatal(f"Couldn't download the engine:\n{e}"))
                    return
            # 2) ordered strategies: general first, then the rest
            strategies = list_strategies(self._engine)
            default = default_strategy(self._engine)
            self._order = ([default] + [s for s in strategies if s != default]) if default else strategies
            if not self._order:
                self.ui(lambda: self._fatal("No fix strategies found in the engine."))
                return
            self._idx = 0
            self._start_fails = 0
            bin_ = self._engine / "bin"
            engine.log_event(
                f"app {__version__} | Windows {platform.version()} | engine {self._engine} | "
                f"winws2.exe={(bin_ / 'winws2.exe').exists()} "
                f"WinDivert64.sys={(bin_ / 'WinDivert64.sys').exists()} | "
                f"{len(self._order)} strategies")
            self._apply_current()
        self.run_bg(task)

    def _apply_current(self):
        strat = self._order[self._idx]
        label = self._pretty(strat)
        self.ui(lambda: self.show_working(f"Applying fix: {label}…"))

        def task():
            if not engine.is_engine_dir(self._engine):
                # Files vanished after download: almost always antivirus.
                self.ui(lambda: self._fatal(
                    "Your antivirus removed part of the fix (winws2 / WinDivert).\n\n"
                    "Open Windows Security → Protection history, allow it, "
                    "then press Fix again."))
                return
            res = engine.install_service(self._engine, strat)
            if res.get("ok"):
                self._start_fails = 0
            else:
                self._start_fails += 1
                if self._start_fails >= 3:
                    # Three in a row that won't even run: that's this PC
                    # (antivirus, another DPI/VPN tool), not the network.
                    engine.log_event("3 strategies in a row would not start -> PC problem screen")
                    self.ui(self.show_cant_start)
                    return
                # move on to next strategy automatically on failure
                self.ui(lambda: self._advance_or_finish())
                return
            self.ui(lambda: self.show_ask(label))
        self._spawn(task)

    def _current_label(self) -> str:
        try:
            return self._order[self._idx]
        except Exception:
            return "?"

    def on_yes(self):
        engine.log_event(f"user: voice WORKS with {self._current_label()}")
        self.show_success()

    def on_no(self):
        engine.log_event(f"user: still bad with {self._current_label()}")
        self._advance_or_finish()

    def _advance_or_finish(self):
        self._idx += 1
        if self._idx >= len(self._order):
            engine.log_event(f"tried all {len(self._order)} strategies -> showing support screen")
            self.show_exhausted()
        else:
            self._apply_current()

    def _fatal(self, msg: str):
        self._clear_body()
        pad = ctk.CTkFrame(self.body, fg_color="transparent")
        pad.pack(expand=True, fill="both", padx=24, pady=24)
        ctk.CTkLabel(pad, text="Something went wrong",
                     font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(40, 8))
        ctk.CTkLabel(pad, text=msg, text_color="#cfd6e4", font=ctk.CTkFont(size=13),
                     wraplength=330, justify="center").pack(pady=(0, 20))
        self._ghost_button(pad, "Back", lambda: self.show_home()).pack()

    @staticmethod
    def _pretty(strat: str) -> str:
        name = strat.replace("general", "").replace(".bat", "").strip(" ()")
        return name if name else "Standard"


def run_gui(intent: str | None = None) -> int:
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    app = App(intent=intent)
    app.mainloop()
    return 0
