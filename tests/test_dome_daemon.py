#!/usr/bin/env python3
"""Tests for dome_daemon.log fallback close detection."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from build.build_dome_report import dome_summary
from lib.dome_daemon import (
    _parse_daemon_timestamp,
    belongs_to_ut_night,
    find_night_close_from_daemon,
    load_dome_daemon_closes,
    utc_to_ut_decimal,
)
from lib.practice_config import PRACTICE_DOME_DAEMON_LOG


def test_parse_daemon_timestamp() -> None:
  line = "Tue Jun 2 06:07:31 AM -04 2026 iteration 1 : schmidt dome now closed"
  dt = _parse_daemon_timestamp(line)
  assert dt is not None
  utc = dt.astimezone(timezone.utc)
  assert utc.year == 2026 and utc.month == 6 and utc.day == 2
  assert utc.hour == 10 and utc.minute == 7

  line24 = "Tue Jun  9 06:07:31 -04 2026 iteration 1 : schmidt dome now closed"
  dt24 = _parse_daemon_timestamp(line24)
  assert dt24 is not None
  utc24 = dt24.astimezone(timezone.utc)
  assert utc24.hour == 10 and utc24.minute == 7


def test_belongs_to_ut_night() -> None:
  # June 2 10:07 UT is 06:07 local, the sunrise close of the night labeled 20260602.
  utc = datetime(2026, 6, 2, 10, 7, 31, tzinfo=timezone.utc)
  assert belongs_to_ut_night(utc, "20260602")
  assert not belongs_to_ut_night(utc, "20260601")
  # Evening before that sunrise (June 1 22:00 UT, after sunset ~21:50 UT).
  eve = datetime(2026, 6, 1, 22, 0, tzinfo=timezone.utc)
  assert belongs_to_ut_night(eve, "20260602")
  # Next evening is the following night.
  nxt = datetime(2026, 6, 2, 22, 0, tzinfo=timezone.utc)
  assert not belongs_to_ut_night(nxt, "20260602")
  # Dec 9 09:02 UT is the sunrise close. Dec 7 23:50 UT is the next evening, not night 20261207.
  dec_close = datetime(2026, 12, 9, 9, 2, 19, tzinfo=timezone.utc)
  assert belongs_to_ut_night(dec_close, "20261209")
  assert not belongs_to_ut_night(dec_close, "20261208")
  dec_next_evening = datetime(2026, 12, 7, 23, 50, 58, tzinfo=timezone.utc)
  assert belongs_to_ut_night(dec_next_evening, "20261208")
  assert not belongs_to_ut_night(dec_next_evening, "20261207")


def test_load_practice_daemon_closes() -> None:
  closes = load_dome_daemon_closes(PRACTICE_DOME_DAEMON_LOG)
  assert len(closes) >= 3


def test_find_close_for_june_night() -> None:
  found = find_night_close_from_daemon(
      PRACTICE_DOME_DAEMON_LOG,
      "20260602",
      first_open=22.5,
      exposure_ut=[23.0, 8.5],
      scheduler_events=[(22.5, "open")],
  )
  assert found is not None
  close_ut, close_utc = found
  assert abs(close_ut - 10.125277) < 0.01
  assert close_utc.hour == 10


def test_daemon_used_when_questctl_has_no_shutter_bits() -> None:
    import tempfile

    from lib.practice_config import PRACTICE_QUESTCTL_LOG_DIR

    line = (
        "UT    :  22.62250  LST   :  21.887900  RA    :  21.858631  "
        "Dec   : -29.288111  dome  : open  Focus :  27.970  Filter: UNKNOWN  "
        "Temp  :  13.5  Humid :   9.0  Wnd Sp:   9.0  Wnd Dr:  52.0\n"
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
        f.write(line)
        sched = Path(f.name)

    summary = dome_summary(
        sched,
        night_date="20260602",
        dome_daemon_log=PRACTICE_DOME_DAEMON_LOG,
        questctl_log_dir=PRACTICE_QUESTCTL_LOG_DIR,
        exposure_ut=[23.0, 8.5],
    )
    assert summary is not None
    assert summary.last_close_source == "dome_daemon"
    assert summary.close_utc is not None
    assert summary.close_utc.hour == 10
    sched.unlink()


def test_shutter_bits_preferred_over_daemon() -> None:
    import tempfile

    # June 4 07:46 UT belongs to night 20260604 (window is June 3 18:00 through June 4 14:00).
    qdir = Path(tempfile.mkdtemp())
    qlog = qdir / "questctl.20260603220000.log"
    qlog.write_text(
        "\n".join(
            [
                "checking telescope status 1780524060",
                "dome status bit is 1",
                "checking telescope status 1780559089",
                "dome status bit is 2",
                "checking telescope status 1780559166",
                "dome status bit is 0",
                "",
            ]
        )
    )
    daemon = Path(tempfile.mkdtemp()) / "dome_daemon.log"
    daemon.write_text(
        "Thu Jun 4 03:50:00 AM -04 2026 schmidt dome now closed\n"
    )
    line = (
        "UT    :  22.62250  LST   :  21.887900  RA    :  21.858631  "
        "Dec   : -29.288111  dome  : open  Focus :  27.970  Filter: UNKNOWN  "
        "Temp  :  13.5  Humid :   9.0  Wnd Sp:   9.0  Wnd Dr:  52.0\n"
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
        f.write(line)
        sched = Path(f.name)
    summary = dome_summary(
        sched,
        night_date="20260604",
        dome_daemon_log=daemon,
        questctl_log_dir=qdir,
        exposure_ut=[23.0, 7.0],
    )
    assert summary is not None
    assert summary.last_close_source == "questctl"
    assert summary.close_utc is not None
    assert summary.close_utc.hour == 7
    sched.unlink()
    qlog.unlink()
    daemon.unlink()
    qdir.rmdir()
    daemon.parent.rmdir()


def test_questctl_preferred_over_scheduler_open_only() -> None:
    import tempfile

    from lib.practice_config import PRACTICE_QUESTCTL_LOG_DIR

    line = (
        "UT    :  22.62250  LST   :  21.887900  RA    :  21.858631  "
        "Dec   : -29.288111  dome  : open  Focus :  27.970  Filter: UNKNOWN  "
        "Temp  :  13.5  Humid :   9.0  Wnd Sp:   9.0  Wnd Dr:  52.0\n"
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
        f.write(line)
        sched = Path(f.name)

    summary = dome_summary(
        sched,
        night_date="20260602",
        questctl_log_dir=PRACTICE_QUESTCTL_LOG_DIR,
        exposure_ut=[23.0, 8.5],
    )
    assert summary is not None
    assert summary.last_close_source == "questctl"
    assert summary.close_utc is not None
    assert summary.close_utc.hour == 10
    sched.unlink()


def test_scheduler_close_preferred() -> None:
  from lib.night_paths import resolve_night_paths

  paths = resolve_night_paths("20260529", allow_practice_fallback=True)
  summary = dome_summary(
      paths.scheduler_log,
      night_date=paths.date,
      dome_daemon_log=paths.dome_daemon_log,
      questctl_log_dir=paths.questctl_log_dir,
      exposure_ut=[10.0],
  )
  assert summary is not None
  assert summary.last_close_source == "scheduler"
  assert abs(summary.last_close - 10.138889) < 0.001


def test_status_zero_to_one_is_a_close() -> None:
  """Live daemon: 0 is open, 1 is closed. -1→1 is not a close."""
  import tempfile

  text = "\n".join(
      [
          "Wed Dec 9 05:59:19 AM -03 2026 schmidt dome closed status is 0",
          "Wed Dec 9 05:59:19 AM -03 2026 schmidt closed status is 0",
          "Wed Dec 9 06:01:02 AM -03 2026 schmidt dome closed status is 1",
          "Wed Dec 9 06:01:02 AM -03 2026 schmidt closed status is 1",
          "Thu Dec 10 01:00:00 AM -03 2026 schmidt dome closed status is -1",
          "Thu Dec 10 01:00:05 AM -03 2026 schmidt dome closed status is 1",
          "",
      ]
  )
  with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
      f.write(text)
      path = Path(f.name)
  closes = load_dome_daemon_closes(path)
  path.unlink()
  assert len(closes) == 1
  assert closes[0].hour == 9 and closes[0].minute == 1
  assert belongs_to_ut_night(closes[0], "20261209")


def main() -> int:
  tests = [
      test_parse_daemon_timestamp,
      test_belongs_to_ut_night,
      test_load_practice_daemon_closes,
      test_status_zero_to_one_is_a_close,
      test_find_close_for_june_night,
      test_daemon_used_when_questctl_has_no_shutter_bits,
      test_shutter_bits_preferred_over_daemon,
      test_questctl_preferred_over_scheduler_open_only,
      test_scheduler_close_preferred,
  ]
  for t in tests:
      t()
      print(f"  ok  {t.__name__}")
  print(f"\n{len(tests)} passed")
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
