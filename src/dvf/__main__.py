"""Entry point.

    python -m dvf                 → launch the GUI
    python -m dvf _svc <action>   → elevated worker (internal; raised via UAC)

Actions: install --engine DIR --strategy FILE | remove | start | stop
All write a JSON result to --result PATH.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _svc_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="dvf _svc")
    p.add_argument("action", choices=["install", "remove", "start", "stop"])
    p.add_argument("--engine")
    p.add_argument("--strategy")
    p.add_argument("--result", required=True)
    a = p.parse_args(argv)

    from . import engine

    try:
        if a.action == "install":
            if not a.engine or not a.strategy:
                res = {"ok": False, "message": "install needs --engine and --strategy"}
            else:
                res = engine.install_service(Path(a.engine), a.strategy)
        elif a.action == "remove":
            res = engine.remove_service()
        elif a.action == "start":
            res = engine.start_service()
        elif a.action == "stop":
            res = engine.stop_service()
        else:
            res = {"ok": False, "message": f"unknown action {a.action}"}
    except Exception as e:  # never let the elevated worker die silently
        res = {"ok": False, "message": f"{type(e).__name__}: {e}"}

    try:
        Path(a.result).write_text(json.dumps(res), "utf-8")
    except Exception:
        pass
    return 0 if res.get("ok") else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "_svc":
        return _svc_main(argv[1:])
    from .app import run_gui
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
