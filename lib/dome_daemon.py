#!/usr/bin/env python3
"""
Parse Schmidt dome events from ``dome_daemon.log``.

The live log does not write ``schmidt dome now closed``. A close is
``schmidt dome closed status`` changing from ``0`` (open) to ``1`` (closed).
Older logs that do contain ``schmidt dome now closed`` are still accepted.

Close-time resolution order (see :mod:`build.build_dome_report`):

    1. questctl shutter bit ``1`` then any number of ``2``s then ``0``
    2. dome_daemon status ``0→1`` (this module), or ``schmidt dome now closed``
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
# Live dome_daemon.log: 0 = open, 1 = closed. There is no status 2.
# "schmidt closed status is" and "schmidt dome closed status is" are the same bit.
DAEMON_STATUS = re.compile(
    r"schmidt(?: dome)? closed status is\s+(-?\d+)",
    re.IGNORECASE,
)

# La Silla (29.3 S, 70.7 W). Chile is UTC-4 in winter and UTC-3 in summer.
# Sunset is 21.9–24.0 UT (17:50 local in June, 20:35 local in December).
# Sunrise is 9.6–11.6 UT (06:36 local in December, 07:30 local in June).
# get_ut_date before 08:00 local returns that morning's date, which is the
# UT date of the sunrise. The night is the previous sunset through that sunrise.
NIGHT_START_UT_HOUR = 18.0  # previous UT day, before the earliest sunset
NIGHT_END_UT_HOUR = 14.0  # label date, after the latest sunrise and before the next evening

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


def night_window_utc(night_date: str) -> tuple[datetime, datetime]:
    """
    Return ``(start, end)`` UTC for the observing night labeled ``night_date``.

    ``night_date`` is the local morning date (``get_ut_date`` before 08:00).
    Start is 18:00 UT the previous day, before the earliest La Silla sunset.
    End is 14:00 UT on ``night_date``, after the latest sunrise and before the
    next evening's sunset.
    """
    d0 = datetime.strptime(night_date, "%Y%m%d").replace(tzinfo=timezone.utc)
    start = (d0 - timedelta(days=1)) + timedelta(hours=NIGHT_START_UT_HOUR)
    end = d0 + timedelta(hours=NIGHT_END_UT_HOUR)
    return start, end


def belongs_to_ut_night(utc_dt: datetime, night_date: str) -> bool:
    """
    Return True if ``utc_dt`` falls in the observing night labeled ``night_date``.

    See :func:`night_window_utc`. A December night labeled ``20261209`` includes
    the sunset of Dec 8 (~23:30 UT) through the sunrise close on Dec 9 (~09:00 UT).
    It does not include 23:50 UT on Dec 9, which is the following evening.
    """
    start, end = night_window_utc(night_date)
    u = utc_dt.astimezone(timezone.utc)
    return start <= u < end


@lru_cache(maxsize=8)
def _daemon_close_rows(path_str: str, mtime_ns: int, size: int) -> tuple[tuple[datetime, int], ...]:
    """
    Cached ``(close_utc, line_index)`` rows from one dome_daemon log.

    Streams the file once so large mountain logs are not slurped into memory
    on every summary/dome section call.
    """
    out: list[tuple[datetime, int]] = []
    prev_status: int | None = None
    try:
        with Path(path_str).open(encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                status_m = DAEMON_STATUS.search(line)
                is_now_closed = DAEMON_CLOSED.search(line) is not None
                if status_m is None and not is_now_closed:
                    continue
                local_dt = _parse_daemon_timestamp(line)
                if local_dt is None:
                    continue
                utc = local_dt.astimezone(timezone.utc)
                if status_m is not None:
                    status = int(status_m.group(1))
                    # 0 → 1 is the shutter going from open to closed.
                    # Repeated "status is 1" lines are the already-shut heartbeat.
                    if prev_status == 0 and status == 1:
                        out.append((utc, i))
                    prev_status = status
                    continue
                out.append((utc, i))
    except OSError:
        return ()
    return tuple(out)


def load_dome_daemon_closes(path: Path | None) -> list[datetime]:
    """
    Return UTC datetimes of dome closes, in log order.

    A close is ``closed status`` changing from 0 to 1, or a legacy
    ``schmidt dome now closed`` line.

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
