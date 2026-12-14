"""Enumerate the engine's strategy launchers and build a service command line.

A "strategy" is one of the engine's ``general*.bat`` files. Each launches
``winws2.exe`` with a particular set of DPI-desync options. Different networks
need different strategies, which is why the app lets the user test and pick one.

We do NOT drive the engine's interactive ``service.bat`` menu (it can't be
scripted reliably). Instead we parse the chosen launcher ourselves and create
the Windows service directly — deterministic and robust.
"""
from __future__ import annotations

import re
from pathlib import Path

# Substitutions matching the engine's own launcher. We expand %BIN%/%LISTS%/%LUA%
# to ABSOLUTE paths (like the launcher's own cd+%VAR% expansion) so winws2 runs
# correctly from any working directory — as a plain process under a scheduled
# task, exactly how the manual launcher runs it. The optional Game-filter and
# YouTube-websocket features are left OFF; Discord voice needs neither.
def _subst_map(engine_dir: Path) -> dict[str, str]:
    bin_ = str(engine_dir / "bin") + "\\"
    lists_ = str(engine_dir / "lists") + "\\"
    lua_ = str(engine_dir / "lua") + "\\"
    return {
        "%BIN%": bin_,
        "%LISTS%": lists_,
        "%LUA%": lua_,
        "%GameFilter%": "",
        "%GameFilterTCP%": "",
        "%GameFilterUDP%": "",
        "%YoutubeWSOptions%": "",
        "%YoutubeWSProfile%": "",
    }


def natural_key(name: str):
    # Zero-pad digit runs so plain text comparison gives ALT < ALT2 < ALT10.
    return re.sub(r"\d+", lambda m: m.group().zfill(6), name.lower())


def list_strategies(engine_dir: Path) -> list[str]:
    """All strategy launchers (``*.bat`` except the ``service*`` helpers),
    in the same natural order the engine's own menu uses."""
    names = [p.name for p in engine_dir.glob("*.bat")
             if not p.name.lower().startswith("service")]
    return sorted(names, key=natural_key)


def default_strategy(engine_dir: Path) -> str | None:
    names = list_strategies(engine_dir)
    if "general.bat" in names:
        return "general.bat"
    return names[0] if names else None


def _drop_empty_filter_sections(args: str) -> str:
    """Remove ``--new``-delimited rule sections whose primary filter became
    empty (e.g. the optional GameFilter rules when that feature is off).
    An empty ``--filter-tcp=``/``--filter-udp=`` would make winws2 refuse to
    start, so such sections must be dropped entirely."""
    sections = args.split(" --new ")
    kept = [s for s in sections
            if not re.search(r"--filter-(?:tcp|udp)=(?=\s|$)", s)]
    return " --new ".join(kept)


def _clean_commas(args: str) -> str:
    # With optional features blank, list options like --wf-udp-out=...,%X%
    # can leave ",," or a trailing "," before whitespace. Tidy those.
    args = re.sub(r",{2,}", ",", args)
    args = re.sub(r",(?=\s)", "", args)
    args = re.sub(r",$", "", args)
    return args


def parse_winws_args(engine_dir: Path, strategy: str) -> str:
    """Extract the winws2.exe argument string from a strategy launcher, with our
    absolute-path substitutions applied. Mirrors the engine launcher's parser."""
    bat_path = engine_dir / strategy
    text = bat_path.read_text("utf-8", errors="replace").splitlines()
    capturing = False
    pieces: list[str] = []
    for raw in text:
        line = raw.rstrip()
        if not capturing:
            m = re.search(r'winws2\.exe"?\s*(.*)$', line, re.IGNORECASE)
            if m and line.lstrip().lower().startswith("start "):
                tail = m.group(1).rstrip()
                capturing = True
                if tail.endswith("^"):
                    pieces.append(tail[:-1])
                else:
                    pieces.append(tail)
                    break
            continue
        else:
            # Blank lines are just visual separators between continued options;
            # the real command spans them. Only a non-blank line without a
            # trailing caret ends the command.
            if line.strip() == "":
                continue
            if line.endswith("^"):
                pieces.append(line[:-1])
            else:
                pieces.append(line)
                break

    args = " ".join(p.strip() for p in pieces if p.strip() != "")
    for k, v in _subst_map(engine_dir).items():
        args = args.replace(k, v)
    args = _clean_commas(args)
    args = re.sub(r"\s{2,}", " ", args).strip()
    args = _drop_empty_filter_sections(args)
    return args


def build_winws_arguments(engine_dir: Path, strategy: str) -> str:
    """The winws2.exe argument string (absolute paths) for a scheduled-task
    <Arguments> element. winws2.exe itself is the <Command>."""
    return parse_winws_args(engine_dir, strategy)
