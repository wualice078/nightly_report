#!/usr/bin/env python3
"""
Parse Schmidt dome events from ``dome_daemon.log``.

The dome daemon runs on the mountain and logs local Chile timestamps when the
Schmidt dome closes (weather guard, sun-up, or operator CLOSE). This module is
the **preferred** close-time source: it logs when the shutter is actually
closed (weather guard, sun-up, or operator CLOSE).

Close-time resolution order (see :mod:`build.build_dome_report`):

    1. dome_daemon ``schmidt dome now closed`` (this module)
    2. questctl shutter bit ``1`` then any number of ``2``s then ``0``
    3. questctl ``CLOSE_CODE`` (manual ``closedome``)
    4. scheduler ``dome : closed``
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from lib.weather_samples import night_anchor_ut, to_night_ut

# Mountain `date` is usually 24h (no AM/PM); practice copies may use 12h.
DAEMON_TS = re.compile(
    r"^(\w{3})\s+(\w{3})\s+(\d+)\s+(\d+):(\d+):(\d+)\s+"
    r"(?:(AM|PM)\s+)?([+-])(\d{2})\s+(\d{4})"
)
DAEMON_CLOSED = re.compile(r"schmidt dome now closed", re.IGNORECASE)
DAEMON_CLOSING = re.compile(r"closing schmidt dome", re.IGNORECASE)

_MONTH = {
    "Jan": 1,
    "Feb": 2,
    "Mar": 3,
    "Apr": 4,
    "May": 5,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Sep": 9,
    "Oct": 10,
    "Nov": 11,
    "Dec": 12,
}


def _parse_daemon_timestamp(line: str) -> datetime | None:
    """Parse a syslog-style timestamp from a dome_daemon log line."""
    m = DAEMON_TS.match(line.strip())
    if not m:
        return None
    _, mon, day_s, h_s, mi_s, s_s, ampm, sign, tz_h, year_s = m.groups()
    month = _MONTH.get(mon)
    if month is None:
        return None
    day = int(day_s)
    hour = int(h_s)
    if ampm:
        hour = hour % 12
        if ampm.upper() == "PM":
            hour += 12
    minute = int(mi_s)
    second = int(s_s)
    year = int(year_s)
    tz_offset = int(f"{sign}{tz_h}")
    tz = timezone(timedelta(hours=tz_offset))
    return datetime(year, month, day, hour, minute, second, tzinfo=tz)


def utc_to_ut_decimal(utc_dt: datetime) -> float:
    """Convert a UTC datetime to decimal UT hours (0–24, fractional)."""
    u = utc_dt.astimezone(timezone.utc)
    return u.hour + u.minute / 60 + u.second / 3600 + u.microsecond / 3_600_000_000


def belongs_to_ut_night(utc_dt: datetime, night_date: str) -> bool:
    """
    Return True if ``utc_dt`` falls in the UT observing night labeled ``night_date``.

    A UT night runs from 12:00 UT on ``night_date`` through ~18:00 UT the next
    calendar day (matching LS4 scheduler conventions).
    """
    u = utc_dt.astimezone(timezone.utc)
    d0 = datetime.strptime(night_date, "%Y%m%d").date()
    d1 = d0 + timedelta(days=1)
    ud = u.date()
    ut_h = u.hour + u.minute / 60.0
    if ud == d0 and ut_h >= 12.0:
        return True
    if ud == d1 and ut_h < 18.0:
        return True
    return False


@lru_cache(maxsize=8)
def _daemon_close_rows(path_str: str, mtime_ns: int, size: int) -> tuple[tuple[datetime, int], ...]:
    """
    Cached ``(close_utc, line_index)`` rows from one dome_daemon log.

    Streams the file once so large mountain logs are not slurped into memory
    on every summary/dome section call.
    """
    out: list[tuple[datetime, int]] = []
    try:
        with Path(path_str).open(encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if not DAEMON_CLOSED.search(line):
                    continue
                local_dt = _parse_daemon_timestamp(line)
                if local_dt is None:
                    continue
                out.append((local_dt.astimezone(timezone.utc), i))
    except OSError:
        return ()
    return tuple(out)


def load_dome_daemon_closes(path: Path | None) -> list[datetime]:
    """
    Return UTC datetimes of ``schmidt dome now closed`` events, in log order.

    Returns an empty list when ``path`` is missing or unreadable.
    """
    if path is None or not path.is_file():
        return []
    try:
        st = path.stat()
    except OSError:
        return []
    return [dt for dt, _i in _daemon_close_rows(str(path), st.st_mtime_ns, st.st_size)]


def count_daemon_closes_on_night(daemon_log: Path | None, night_date: str) -> int:
    """Count dome_daemon closes that belong to UT night ``night_date``."""
    return sum(1 for c in load_dome_daemon_closes(daemon_log) if belongs_to_ut_night(c, night_date))


def find_night_close_from_daemon(
    daemon_log: Path | None,
    night_date: str,
    first_open: float,
    exposure_ut: list[float],
    scheduler_events: list[tuple[float, str]],
) -> tuple[float, datetime] | None:
    """
    Pick the best dome_daemon close for end-of-night reporting.

    Prefers closes after the last exposure (within 15 minutes). Returns
    ``(scheduler_style_ut_decimal, utc_datetime)`` or None.
    """
    closes = load_dome_daemon_closes(daemon_log)
    if not closes:
        return None

    anchor = night_anchor_ut(scheduler_events, exposure_ut)
    open_night = to_night_ut(first_open, anchor)
    last_exp_night = max(to_night_ut(u, anchor) for u in exposure_ut) if exposure_ut else None

    candidates: list[tuple[float, float, datetime]] = []
    for utc_dt in closes:
        if not belongs_to_ut_night(utc_dt, night_date):
            continue
        ut = utc_to_ut_decimal(utc_dt)
        night_ut = to_night_ut(ut, anchor)
        if night_ut + 1e-6 < open_night:
            continue
        candidates.append((night_ut, ut, utc_dt))

    if not candidates:
        return None

    if last_exp_night is not None:
        after_exp = [c for c in candidates if c[0] >= last_exp_night - 0.25]
        if after_exp:
            best = max(after_exp, key=lambda x: x[0])
            return best[1], best[2]

    best = max(candidates, key=lambda x: x[0])
    return best[1], best[2]


def daemon_close_note(daemon_log: Path | None, close_utc: datetime) -> str:
    """
    Classify a dome_daemon close for the report narrative.

    Inspects ~20 lines before the close event for operator CLOSE vs weather/safety
    keywords (La Silla domes closed, sun up, etc.).
    """
    if daemon_log is None or not daemon_log.is_file():
        return "dome_daemon"
    try:
        st = daemon_log.stat()
    except OSError:
        return "dome_daemon"
    rows = _daemon_close_rows(str(daemon_log), st.st_mtime_ns, st.st_size)
    target = close_utc.astimezone(timezone.utc)
    close_idx: int | None = None
    for dt, i in rows:
        if abs((dt - target).total_seconds()) < 2:
            close_idx = i
            break
    if close_idx is None:
        return "dome_daemon"

    # Re-read only the small window around the matching close line.
    start = max(0, close_idx - 20)
    context_lines: list[str] = []
    try:
        with daemon_log.open(encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i < start:
                    continue
                if i > close_idx:
                    break
                context_lines.append(line)
    except OSError:
        return "dome_daemon"
    context = "\n".join(context_lines).lower()
    if "command is close" in context:
        return "manual close (operator CLOSE / closedome)"
    if "lasilla domes are not open" in context:
        return "weather/safety guard (La Silla domes closed)"
    if "sun is up" in context:
        return "weather/safety guard (sun up)"
    return "dome_daemon"
