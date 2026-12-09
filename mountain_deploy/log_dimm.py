#!/usr/bin/env python3
"""Append a new La Silla DIMM reading to ``dimm.logs``.

This is separate from ``ntt_dome_status``. The weather server already calls
that script about once a minute; seeing does not need to be fetched there.

Each run downloads one small file,
``https://www.ls.eso.org/lasilla/dimm/dimm.last``. If its timestamp is
already the last line of the log, nothing is written. A reading that is
hours old is stored once, then skipped until ESO publishes a new time.

The morning report reads ``~/logs/dimm.logs`` and uses the nearest sample
within 10 minutes of each exposure. Every 5 minutes is enough:

    */5 * * * * /home/ls4/ls4_venv/bin/python3 /home/observer/nightly_report/mountain_deploy/log_dimm.py

``--dry-run`` prints the line it would append and does not write the file.
"""

from __future__ import annotations

import os
import sys
import urllib.request
from pathlib import Path

DIMM_URL = "https://www.ls.eso.org/lasilla/dimm/dimm.last"
TIMEOUT_S = 10


def dimm_log_path() -> Path:
    """Live seeing log. ``LS4_DIMM_LOG`` overrides the default ``~/logs/dimm.logs``."""
    override = os.environ.get("LS4_DIMM_LOG")
    if override:
        return Path(override)
    root = Path(os.environ.get("LS4_ROOT", str(Path.home())))
    return root / "logs" / "dimm.logs"


def parse_dimm_last(text: str) -> tuple[str, str] | None:
    """Return ``(utc_stamp, seeing)`` from one ``dimm.last`` line.

    The published line looks like ``2026-12-09T07:28:24: Current seeing=1.234``.
    """
    lines = text.strip().splitlines()
    if not lines:
        return None
    parts = lines[0].split()
    if len(parts) != 3 or len(parts[0]) < 20 or parts[0][10] != "T":
        return None
    if not parts[2].startswith("seeing="):
        return None
    seeing = parts[2].split("=", 1)[1].strip()
    if not seeing:
        return None
    return parts[0][:19], seeing


def format_log_line(stamp: str, seeing: str) -> str:
    """Line stored in ``dimm.logs``, for example ``2026-12-09T07:28:24Z 1.234``."""
    return f"{stamp}Z {seeing}"


def last_logged_stamp(path: Path) -> str | None:
    """Timestamp on the last non-empty line, including the trailing ``Z``."""
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return None
    return text.splitlines()[-1].split()[0]


def append_if_new(path: Path, stamp: str, seeing: str) -> bool:
    """Append one sample when ``stamp`` is not already the last log line."""
    if last_logged_stamp(path) == f"{stamp}Z":
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(format_log_line(stamp, seeing) + "\n")
    return True


def fetch_dimm_last(url: str = DIMM_URL, timeout: float = TIMEOUT_S) -> str:
    """Download the current one-line DIMM file."""
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    dry_run = "--dry-run" in args
    try:
        text = fetch_dimm_last()
    except OSError as exc:
        if dry_run:
            print(f"fetch failed: {exc}", file=sys.stderr)
            return 1
        return 0
    parsed = parse_dimm_last(text)
    if parsed is None:
        if dry_run:
            print("dimm.last was not a seeing line", file=sys.stderr)
            return 1
        return 0
    stamp, seeing = parsed
    line = format_log_line(stamp, seeing)
    path = dimm_log_path()
    if dry_run:
        state = "already logged" if last_logged_stamp(path) == f"{stamp}Z" else "would append"
        print(f"{state} {line} -> {path}")
        return 0
    append_if_new(path, stamp, seeing)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
