#!/usr/bin/env python3
"""
Parse scheduler weather and dome status lines for nightly reports.

The scheduler log (``YYYYMMDD.log``) contains periodic lines with Temp, Humid,
wind speed, and wind direction, plus dome open/closed state changes. This module
extracts those samples and provides helpers for the **continuous night timeline**.
A night is 18:00–24:00 UT, then 00:00–14:00 UT the next morning. Hours from
0 through 14 sort as hour+24 so they come after 18–24. Reports still print
the clock hour.

Used by:

    :mod:`build.build_weather_report` — 30-minute weather grid
    :mod:`build.build_exposure_report` — nearest weather per exposure
    :mod:`build.build_dome_report` — dome event timeline and close resolution
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

WEATHER_LINE = re.compile(
    r"UT\s*:\s*([\d.]+)\s+.*?Temp\s*:\s*([\d.]+)\s+Humid\s*:\s*([\d.]+)\s+"
    r"Wnd Sp:\s*([\d.]+)\s+Wnd Dr:\s*([\d.]+)",
    re.IGNORECASE,
)
DOME_LINE = re.compile(
    r"UT\s*:\s*([\d.]+)\s+.*?\bdome\s*:\s*(\w+)",
    re.IGNORECASE,
)

GRID_STEP = 0.5  # 30 minutes in decimal UT hours

# One observing night on the clock. 18:00–24:00 is the evening (previous UT
# date). 00:00–14:00 is the next morning and sorts later. Same bounds as
# lib.dome_daemon.night_window_utc.
NIGHT_EVENING_START_UT = 18.0
NIGHT_MORNING_END_UT = 14.0

# ESO meteo.last uses ~9999 for a dead / missing sensor. Those values get into
# the scheduler log via ntt_dome_status → weather_srv → questctl.
_ESO_MISSING = 9000.0


def _read_log(path: Path) -> str:
    """Read a log file as UTF-8 text, replacing undecodable bytes."""
    return path.read_text(encoding="utf-8", errors="replace")


def _meteo_value(raw: str) -> str:
    """Return ``raw`` or ``n/a`` when it is an ESO missing-sensor sentinel."""
    try:
        if float(raw) >= _ESO_MISSING:
            return "n/a"
    except ValueError:
        pass
    return raw


@dataclass(frozen=True)
class WeatherSample:
    """One scheduler weather reading at decimal UT hours."""

    ut: float
    temp: str
    humid: str
    wind: str
    wind_dir: str


def load_scheduler_weather(path: Path | None) -> list[WeatherSample]:
    """
    Parse Temp/Humid/Wind lines from the scheduler log.

    ESO sentinel values (>= 9000, usually 9999) become ``n/a``. Returns an
    empty list when ``path`` is missing or not a file.
    """
    if path is None or not path.is_file():
        return []
    out: list[WeatherSample] = []
    for line in _read_log(path).splitlines():
        m = WEATHER_LINE.search(line)
        if not m:
            continue
        out.append(
            WeatherSample(
                float(m.group(1)),
                _meteo_value(m.group(2)),
                _meteo_value(m.group(3)),
                _meteo_value(m.group(4)),
                _meteo_value(m.group(5)),
            )
        )
    return out


def load_dome_events(path: Path | None) -> list[tuple[float, str]]:
    """
    Parse dome state changes from the scheduler log.

    Returns ``(ut_decimal, state)`` tuples where ``state`` is lowercased
    (e.g. ``open``, ``closed``). Consecutive duplicate states are collapsed.
    """
    if path is None or not path.is_file():
        return []
    events: list[tuple[float, str]] = []
    last: str | None = None
    for line in _read_log(path).splitlines():
        m = DOME_LINE.search(line)
        if not m:
            continue
        state = m.group(2).lower()
        if state != last:
            events.append((float(m.group(1)), state))
            last = state
    return events


def night_anchor_ut(
    dome: list[tuple[float, str]],
    exposure_ut: list[float],
) -> float:
    """
    Return the evening start of the night timeline, 18:00 UT.

    The split is fixed for every night: 18–24 stay, and 0–14 sort as hour+24.
    It does not depend on the first dome open or the first exposure.
    ``dome`` and ``exposure_ut`` are accepted so existing callers keep working.
    """
    del dome, exposure_ut
    return NIGHT_EVENING_START_UT


def to_night_ut(ut: float, anchor: float = NIGHT_EVENING_START_UT) -> float:
    """
    Map a clock UT hour onto the continuous night timeline.

    Hours from 0 through 14 are the morning after the evening, so they sort
    as hour+24. Hours from 18 through 24 stay as themselves. ``anchor`` is
    ignored; a morning dome open must not pull 1.x ahead of 23.x.

    Already-shifted values (24 and above) are left alone, so this is safe to
    call on a time that was wrapped once. Reports print the clock hour via
    :func:`display_ut` or the original UT stored with the event.
    """
    del anchor
    if ut >= 24.0:
        return ut
    if ut <= NIGHT_MORNING_END_UT:
        return ut + 24.0
    return ut


def display_ut(night_ut: float) -> float:
    """Map continuous night UT back to 0–24 h for human-readable report lines."""
    return round(night_ut - 24.0, 6) if night_ut >= 24.0 else round(night_ut, 6)


def night_window(
    dome: list[tuple[float, str]],
    weather: list[WeatherSample],
    exposure_ut: list[float],
    *,
    dome_open: float | None = None,
    dome_close: float | None = None,
) -> tuple[float, float, float] | None:
    """
    Compute the weather grid window on the continuous night timeline.

    Prefers resolved ``dome_open`` → ``dome_close`` (same times as the summary
    timeline). Falls back to scheduler dome events and exposure times when
    those are missing.

    Returns ``(night_start, night_end, anchor)`` or None when bounds cannot
    be determined.
    """
    anchor_events = list(dome)
    if dome_open is not None:
        anchor_events = [(dome_open, "open"), *anchor_events]
    anchor = night_anchor_ut(anchor_events, exposure_ut)

    if dome_open is not None and dome_close is not None:
        start = to_night_ut(dome_open, anchor)
        end = to_night_ut(dome_close, anchor)
        if end + 1e-9 >= start:
            return start, end, anchor

    starts: list[float] = []
    ends: list[float] = []
    if dome_open is not None:
        starts.append(to_night_ut(dome_open, anchor))
    if dome_close is not None:
        ends.append(to_night_ut(dome_close, anchor))
    for ut, st in dome:
        nu = to_night_ut(ut, anchor)
        if st == "open":
            starts.append(nu)
        elif st in ("closed", "close"):
            ends.append(nu)
    for ut in exposure_ut:
        nu = to_night_ut(ut, anchor)
        starts.append(nu)
        ends.append(nu)
    if not starts or not ends:
        return None
    return min(starts), max(ends), anchor


def grid_ut(start: float, end: float) -> list[float]:
    """
    Generate 30-minute grid times between ``start`` and ``end`` (night timeline).

    Grid points are aligned to :data:`GRID_STEP` (0.5 h).
    """
    t = math.floor(start / GRID_STEP) * GRID_STEP
    if t < start:
        t += GRID_STEP
    times = []
    while t <= end + 1e-9:
        times.append(round(t, 6))
        t += GRID_STEP
    return times


def nearest_on_night(
    night_ut: float,
    samples: list[WeatherSample],
    anchor: float,
    max_delta: float,
) -> WeatherSample | None:
    """
    Return the closest weather sample to ``night_ut`` within ``max_delta`` hours.

    Comparison uses the continuous night timeline (:func:`to_night_ut`).
    """
    best, best_d = None, max_delta + 1.0
    for s in samples:
        d = abs(to_night_ut(s.ut, anchor) - night_ut)
        if d <= max_delta and d < best_d:
            best, best_d = s, d
    return best
