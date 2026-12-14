"""Dev launcher: `python run.py` (GUI) or `python run.py _svc ...` (worker)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from dvf.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
