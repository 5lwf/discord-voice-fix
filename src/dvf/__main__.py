"""Entry point.

    python -m dvf            → launch the GUI
    python -m dvf --fix      → launch elevated and run the guided fix
    python -m dvf --remove   → launch elevated and turn the fix off

The --fix / --remove flags are how the app hands off to its own elevated
instance (one UAC prompt), so the guided auto-cycle needs no further prompts.
"""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    intent = None
    if "--fix" in argv:
        intent = "fix"
    elif "--remove" in argv:
        intent = "remove"
    from .app import run_gui
    return run_gui(intent)


if __name__ == "__main__":
    raise SystemExit(main())
