# LS4 nightly report

Builds a text **nightly report** for Schmidt LS4 from obsplan, `log.obs`, scheduler logs, questctl / dome_daemon logs, and ESO DIMM samples.

**Production:** `observer@ls4-workstn:~/nightly_report`  
**GitHub:** https://github.com/wualice078/nightly_report  
**Docs:** https://nightly-report.readthedocs.io/en/latest/

The mountain shell is **tcsh** (`setenv`, `` set VAR = `cmd` ``).

---

## Report contents

Each `report_YYYYMMDD.txt` has five sections:

| Section | What it shows |
|---------|----------------|
| **Night summary** | Field completion counts (observing + calibration), exposure count, dome first open / last close / total open time |
| **Field inventory** | Every obsplan field vs `log.obs`: COMPLETE / PARTIAL / NOT OBSERVED |
| **Exposures** | One row per exposure: UT, field tag, RA/Dec, Temp/RH/wind from scheduler log, **DIMM** arcsec, FITS stem |
| **Dome** | Open/close events from scheduler log; resolved close time; open intervals and total open hours |
| **Weather** | 30-minute UT grid of Temp, RH%, wind speed, wind direction from scheduler log |

**DIMM column:** nearest sample from `~/logs/dimm.logs` within 10 minutes of each exposure UT. Shows `n/a` if the log is missing or empty.

**Dome close time** (first match wins):

1. `~/logs/questctl.*.log` → shutter bit `1`, then any number of `2`s, then `0` (`0` closed, `1` open, `2` moving)
2. `~/logs/dome_daemon.log` → `closed status` changing from `0` to `1` (older logs: `schmidt dome now closed`)
3. `~/logs/questctl.*.log` → `CLOSE_CODE` (manual `closedome`)
4. Scheduler log → `dome  : closed`

The night labeled `YYYYMMDD` is 18:00 UT on the previous day through 14:00 UT that morning. That covers La Silla sunset through sunrise.

See [examples/report_example.txt](examples/report_example.txt) for layout (abbreviated).

---

## Deploy

On **observer@ls4-workstn**:

```tcsh
cd ~/nightly_report
git pull
```

Crontab for `observer`:

```
0 7 * * * /home/observer/nightly_report/cron_morning.sh
*/5 * * * * /home/ls4/ls4_venv/bin/python3 /home/observer/nightly_report/mountain_deploy/log_dimm.py
```

### DIMM column

The report reads `~/logs/dimm.logs`. [`mountain_deploy/log_dimm.py`](mountain_deploy/log_dimm.py) downloads `dimm.last` and appends a line only when ESO publishes a new timestamp. The 5-minute cron above does that. It is not part of `ntt_dome_status`. You do not need to create `dimm.logs` by hand. At 07:00 the morning job copies that night's lines to `~/data/YYYYMMDD/logs/dimm.logs` and empties the live file.

---

## Mountain paths

| Data | Path |
|------|------|
| Night data | `~/data/YYYYMMDD/logs/log.obs`, `…/YYYYMMDD.log` |
| Obsplan | `~/obsplans/YYYYMMDD/YYYYMMDD.obsplan` |
| Dome close (first) | `~/logs/questctl.*.log` |
| Dome close (next) | `~/logs/dome_daemon.log` |
| DIMM samples | `~/logs/dimm.logs` |
| Report output | `~/nightly_report/reports/report_YYYYMMDD.txt` |

`LS4_ROOT=/home/observer` on the mountain.

---

## Commands

All commands below assume `cd ~/nightly_report` (mountain) or the repo root (Northwestern).

### Build a report

Nothing is emailed unless you ask for it with `--to` or `--morning`.

```tcsh
# Default night (get_ut_date)
python3 make_report.py

# Specific UT night (use this after ~8 AM local if get_ut_date already flipped)
python3 make_report.py --date YYYYMMDD

# Build and email
python3 make_report.py --date YYYYMMDD --to you@example.edu

# Northwestern: use archived nights (~/all_logs) when live data missing
python3 make_report.py --date 20260624 --practice-fallback
```

### Morning cron (manual run)

```tcsh
~/nightly_report/cron_morning.sh
```

That wrapper picks a python, exports the mountain `LS4_*` variables, and runs
`make_report.py --morning`, which emails the recipient in `lib/practice_config.py`.

Log: `~/nightly_report/reports/cron_morning.log`

### Diagnostics

```tcsh
set NIGHT = 20260624
python3 tools/check_night.py $NIGHT
```

Shows which input files exist, scheduler `dome:closed` count, questctl shutter `1→0` and `CLOSE_CODE` counts, dome_daemon closes, and dimm.logs sample count.

### Batch build (Northwestern / testing)

```bash
python3 tools/build_all_reports.py
python3 tools/build_all_reports.py --date 20260529 --date 20260530
```

### Tests

`test_practice_nights.py` builds a report for every archived night under
`PRACTICE_ROOT` (`~/all_logs`, Oct 2025 onward) and checks the counts against
`log.obs`. Point `LS4_PRACTICE_ROOT` elsewhere to test a different archive;
both `night/log.obs` and `night/logs/log.obs` layouts work.

```bash
python3 tests/test_practice_nights.py
python3 tests/test_practice_nights.py --date 20260624
python3 tests/test_practice_nights.py --no-write        # don't touch reports/
LS4_PRACTICE_ROOT=~/2026_recent_logs/obslogs_and_plans python3 tests/test_practice_nights.py
python3 tests/test_dome_daemon.py
python3 tests/test_questctl_log.py
python3 tests/test_seeing_samples.py
python3 tests/test_log_dimm.py
```

### Verify dome close on the mountain

```tcsh
python3 tools/check_night.py YYYYMMDD
```

### Verify DIMM

```tcsh
tail -5 $LS4_ROOT/logs/dimm.logs
```

---

## How it works

```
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
```

After a successful **morning** live report, `dimm.logs` is archived to `~/data/YYYYMMDD/logs/dimm.logs` and the live file is truncated.

---

## Documentation (Read the Docs)

API and usage docs live under `docs/`. To build locally:

```bash
pip install -r docs/requirements.txt
python3 -m sphinx -b html docs docs/_build/html
# open docs/_build/html/index.html
```

Published docs: [https://nightly-report.readthedocs.io/en/latest/](https://nightly-report.readthedocs.io/en/latest/)

The GitHub repo is already imported on Read the Docs (project `nightly-report`).
Builds use `.readthedocs.yaml`, install `docs/requirements.txt`, and pull
docstrings via autodoc (`docs/api/index.rst`). A new GitHub push to `master`
should rebuild the site.

---

## Repository layout

```
nightly_report/
  make_report.py            # the one entry point: build a night, optionally email
  cron_morning.sh           # what cron runs (env + interpreter + logging)
  build/                    # report section builders
  lib/                      # paths, config, log parsers
  tools/                    # check_night, batch build
  tests/                    # unit + practice-night tests
  reports/                  # output report_YYYYMMDD.txt
  mountain_deploy/          # log_dimm.py, run from cron every 5 minutes
  examples/                 # sample report layout
```

| Path | Role |
|------|------|
| `make_report.py` | Build one night's report; email with `--to`/`--morning`; dimm.logs cleanup |
| `cron_morning.sh` | Cron wrapper; picks python, exports mountain env vars, logs output |
| `build/` | One module per report section (summary, fields, exposures, dome, weather) |
| `lib/night_paths.py` | Find obsplan, log.obs, scheduler log, dimm.logs for one night |
| `lib/practice_config.py` | Paths, email recipient, env defaults |
| `lib/weather_samples.py` | Parse scheduler weather + dome status lines |
| `lib/questctl_log.py` | Parse questctl shutter bits (`1`, any number of `2`s, then `0`) and `CLOSE_CODE` |
| `lib/dome_daemon.py` | Parse dome_daemon.log closes |
| `lib/seeing_samples.py` | Load dimm.logs; nearest match per exposure |
| `tools/check_night.py` | One-night diagnostics |
| `tools/build_all_reports.py` | Batch-build many nights |
| `tests/` | Unit and practice-night tests |

---

## Environment variables

Set by `cron_morning.sh` on the mountain unless overridden.

| Variable | Default (mountain) | Purpose |
|----------|-------------------|---------|
| `LS4_OBSERVER_ROOT` | `/home/observer` | Observer home |
| `LS4_ROOT` | `/home/observer` | Quest runtime; logs under `$LS4_ROOT/logs/` |
| `LS4_DATA_ROOT` | `/home/observer/data:…` | Night data directories |
| `LS4_OBSPLAN_ROOT` | `/home/observer/obsplans:…` | Obsplan directories |
| `LS4_QUESTCTL_LOG_DIR` | `$LS4_ROOT/logs` | questctl.*.log |
| `LS4_DOME_DAEMON_LOG` | `$LS4_ROOT/logs/dome_daemon.log` | dome_daemon close, after questctl bits |
| `LS4_DIMM_LOG` | `$LS4_ROOT/logs/dimm.logs` | Live DIMM samples |
| `LS4_LIVE_ONLY` | `1` | Skip practice fallback |
| `LS4_PYTHON` | auto | Python for cron |

---

## Night date default

`make_report.py` with no `--date` calls `get_ut_date` (same as the rest of LS4). Morning cron at 7 AM runs before that label flips (~8 AM local). To rebuild a specific finished night anytime: `--date YYYYMMDD`.

---

## Troubleshooting

| Symptom | Check |
|---------|--------|
| No dome close | `python3 tools/check_night.py YYYYMMDD` — look for shutter `1→0` and `CLOSE_CODE` counts for that UT night (not bare `grep \| tail`, which mixes nights). Questctl scans **all** `~/logs/questctl.*.log` files (long-running logs keep the start date in the filename). |
| DIMM all `n/a` | `tail ~/logs/dimm.logs` — cron `mountain_deploy/log_dimm.py` every 5 minutes |
| Missing night data | `ls ~/data/YYYYMMDD/logs/log.obs` |
| Wrong user | Run as **observer**, not `ls4` |
| tcsh syntax errors | Use `setenv` / `` set N = `get_ut_date` ``, not bash `export` |
