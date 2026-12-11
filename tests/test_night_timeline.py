#!/usr/bin/env python3
"""Night timeline: 0–14 UT sorts after 18–24, and reports still show clock hours."""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from build.build_dome_report import dome_summary
from lib.weather_samples import display_ut, to_night_ut


def _epoch(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc).timestamp())


def test_morning_sorts_after_evening() -> None:
    clock = [1.454, 23.538, 9.014, 18.0, 0.077, 14.0]
    ordered = sorted(clock, key=to_night_ut)
    assert ordered == [18.0, 23.538, 0.077, 1.454, 9.014, 14.0]
    # A morning anchor must not put 1.x ahead of 23.x.
    assert to_night_ut(1.454, 1.53) == 25.454
    assert to_night_ut(23.538, 1.53) == 23.538
    assert to_night_ut(25.454) == 25.454


def test_display_keeps_clock_hour() -> None:
    assert display_ut(to_night_ut(1.454)) == 1.454
    assert display_ut(to_night_ut(9.014)) == 9.014
    assert display_ut(to_night_ut(0.077)) == 0.077
    assert display_ut(to_night_ut(23.538)) == 23.538


def test_evening_close_does_not_beat_morning_close() -> None:
    """20261209 shape: scheduler open is 1.53, but 23:32 is the previous evening."""
    eve_open = _epoch(2026, 12, 8, 23, 26, 26)
    eve_close = _epoch(2026, 12, 8, 23, 32, 18)
    mor_open = _epoch(2026, 12, 9, 1, 27, 15)
    mor_close = _epoch(2026, 12, 9, 9, 0, 51)
    qdir = Path(tempfile.mkdtemp())
    qlog = qdir / "questctl.20261208180000.log"
    lines = []
    later_open = _epoch(2026, 12, 9, 1, 41, 35)  # 1.693 h, after the first exposure
    for ts, bit in (
        (eve_open, 1),
        (eve_close, 0),
        (mor_open, 1),
        (later_open, 2),
        (later_open, 1),
        (mor_close, 0),
    ):
        lines.append(f"checking telescope status {ts}")
        lines.append(f"dome status bit is {bit}")
    qlog.write_text("\n".join(lines) + "\n")
    sched_line = (
        "UT    :   1.53000  LST   :  21.887900  RA    :  21.858631  "
        "Dec   : -29.288111  dome  : open  Focus :  27.970  Filter: UNKNOWN  "
        "Temp  :  11.9  Humid :  47.0  Wnd Sp:   1.0  Wnd Dr:  52.0\n"
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
        f.write(sched_line)
        sched = Path(f.name)
    try:
        summary = dome_summary(
            sched,
            night_date="20261209",
            questctl_log_dir=qdir,
            exposure_ut=[1.557, 8.682],
        )
        assert summary is not None
        assert summary.close_utc is not None
        assert summary.close_utc.day == 9 and summary.close_utc.hour == 9
        assert summary.last_close is not None
        assert abs(summary.last_close - 9.014167) < 0.01
        assert summary.first_open is not None
        assert abs(summary.first_open - 1.53) < 0.001
        assert summary.first_open < 1.557
        assert len(summary.intervals) == 2
        assert abs(summary.intervals[0][0] - 23.440556) < 0.001
        assert abs(summary.intervals[0][1] - 23.538333) < 0.001
        assert abs(summary.intervals[1][0] - 1.454167) < 0.001
        assert abs(summary.intervals[1][1] - 9.014167) < 0.001
        assert summary.total_open_h < 12.0
        uts = [ut for ut, _action, _source in summary.actions]
        assert uts.index(next(u for u in uts if u >= 18.0)) < uts.index(next(u for u in uts if u < 14.0))
        assert all(ut < 24.0 for ut in uts)
    finally:
        sched.unlink()
        qlog.unlink()
        qdir.rmdir()


def main() -> int:
    tests = [
        test_morning_sorts_after_evening,
        test_display_keeps_clock_hour,
        test_evening_close_does_not_beat_morning_close,
    ]
    for t in tests:
        t()
    print(f"ok ({len(tests)} tests)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
