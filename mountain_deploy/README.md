# DIMM log

`log_dimm.py` downloads the La Silla seeing file and appends a new timestamp to `~/logs/dimm.logs`. Run it from cron every 5 minutes. Do not call it from `ntt_dome_status`.

```
*/5 * * * * /home/ls4/ls4_venv/bin/python3 /home/observer/nightly_report/mountain_deploy/log_dimm.py
```
