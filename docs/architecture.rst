Architecture
============

Data flow
---------

.. code-block:: text

   obsplan + log.obs + scheduler log + questctl/dome_daemon/dimm logs
           │
           ▼
     lib/night_paths.py       resolve paths for one UT night
           │
           ▼
     make_report.py           assemble sections → report_YYYYMMDD.txt
           │
           ├── build/build_summary.py          field counts + dome times
           ├── build/compare_obsplan_log.py    field inventory
           ├── build/build_exposure_report.py  exposures + weather + DIMM
           ├── build/build_dome_report.py      dome timeline + close resolution
           └── build/build_weather_report.py   30-min weather grid

Input logs
----------

All per-night files live in ``~/data/YYYYMMDD/logs/`` on the mountain.

.. list-table::
   :header-rows: 1
   :widths: 25 30 45

   * - File
     - Written by
     - If missing
   * - ``YYYYMMDD.log`` (scheduler log)
     - ``~/scheduler/bin/scheduler``, started by ``obs_control_script``
       with its output redirected to this file
     - No weather; dome times come from dome_daemon / questctl only
   * - ``log.obs``
     - scheduler
     - Exposures section is skipped; summary shows ``n/a``
   * - ``YYYYMMDD.obsplan``
     - copied in by ``obs_control_script``
     - Field inventory is skipped; summary shows ``n/a``
   * - ``dimm.logs``
     - ``mountain_deploy/log_dimm.py`` every 5 minutes (archived here by the morning run)
     - DIMM column shows ``n/a``
   * - ``questctl.*.log``, ``dome_daemon.log``
     - questctl, dome_daemon (in ``~/logs``)
     - Dome close falls back to ``CLOSE_CODE``, then the scheduler log

The report is built if **any** of the scheduler log, ``log.obs``, or obsplan
exists. Only when all three are missing does it write a short
``Status: DATA MISSING`` report.

The weather grid spans **dome open → dome close** when those times are
resolved (same sources as the summary timeline). If either bound is missing,
it falls back to scheduler dome events and exposure times. If there is still
no window (e.g. the dome stayed shut), it shows every weather sample in the
scheduler log instead.

Dome close resolution
---------------------

When ``night_date`` is known, ``build_dome_report.dome_summary`` picks the
last close time in this order:

1. **questctl shutter bits** — ``dome status bit`` ``1``, then any number of ``2``s, then ``0``
   (``0`` closed, ``1`` open, ``2`` moving)
2. **dome_daemon** — ``closed status`` ``0`` to ``1``, or an older ``schmidt dome now closed`` line
3. **questctl** — ``CLOSE_CODE`` after manual ``closedome``
4. **scheduler** — ``dome : closed`` after the last exposure

The night labeled ``YYYYMMDD`` runs from 18:00 UT the previous day through
14:00 UT that morning (La Silla sunset through sunrise).

Night timeline
--------------

Sorting uses a fixed split (``lib.weather_samples.to_night_ut``). Hours from
18:00 through 24:00 stay as themselves. Hours from 00:00 through 14:00 sort
as hour+24, so 1.x is always after 23.x. Report lines still print the clock
hour. The split does not depend on the first dome open.

DIMM cleanup
------------

After a successful **morning** live report (no explicit ``--date``),
``make_report.py`` archives ``dimm.logs`` to ``data/YYYYMMDD/logs/dimm.logs``
and truncates the live file.
