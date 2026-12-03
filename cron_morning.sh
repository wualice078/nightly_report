#!/bin/bash
# Morning cron wrapper: picks a python, sets mountain env vars, logs output.
# Install on mountain (observer): 0 7 * * * /home/observer/nightly_report/cron_morning.sh
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG="$DIR/reports/cron_morning.log"
PY="${LS4_PYTHON:-}"
for candidate in \
  /home/ls4/ls4_venv/bin/python3 \
  /home/ls4/code/observer_venv/bin/python3 \
  /home/ls4/observer_venv/bin/python3; do
  if [ -z "$PY" ] && [ -x "$candidate" ]; then
    PY=$candidate
  fi
done
if [ -z "$PY" ]; then
  PY="$(command -v python3)"
fi
export LS4_OBSERVER_ROOT="${LS4_OBSERVER_ROOT:-/home/observer}"
export LS4_ROOT="${LS4_ROOT:-/home/observer}"
export LS4_DATA_ROOT="${LS4_DATA_ROOT:-/home/observer/data:/home/ls4/data}"
export LS4_OBSPLAN_ROOT="${LS4_OBSPLAN_ROOT:-/home/observer/obsplans:/home/ls4/obsplans}"
export LS4_DOME_DAEMON_LOG="${LS4_DOME_DAEMON_LOG:-$LS4_ROOT/logs/dome_daemon.log}"
export LS4_QUESTCTL_LOG_DIR="${LS4_QUESTCTL_LOG_DIR:-$LS4_ROOT/logs}"
export LS4_DIMM_LOG="${LS4_DIMM_LOG:-$LS4_ROOT/logs/dimm.logs}"
export LS4_LIVE_ONLY="${LS4_LIVE_ONLY:-1}"
mkdir -p "$DIR/reports"
{
  echo "=== $(date -Iseconds) ==="
  echo "package=$DIR observer_root=$LS4_OBSERVER_ROOT python=$PY"
  output=$("$PY" "$DIR/make_report.py" --morning 2>&1) || true
  printf '%s\n' "$output"
  # The NUC has send.py. This Northwestern machine sends with the local mail command.
  if [ "$(hostname -s 2>/dev/null || hostname)" = "ls4-workstn" ]; then
    report=$(printf '%s\n' "$output" | sed -n 's/^Wrote //p' | tail -1)
    if [ -n "$report" ] && [ -f "$report" ]; then
      base=$(basename "$report")
      echo "copy $report to ls4-nuc"
      nuc_ssh=(ssh -i "$HOME/.ssh/id_nuc" -o BatchMode=yes -o ConnectTimeout=20)
      scp -i "$HOME/.ssh/id_nuc" -o BatchMode=yes -o ConnectTimeout=20 \
        "$report" "ls4@ls4-nuc:~/kenneth/email/$base" \
        && "${nuc_ssh[@]}" ls4@ls4-nuc \
             "python3 ~/kenneth/email/send.py ~/kenneth/email/$base"
    else
      echo "no report file to send"
    fi
  fi
} >> "$LOG" 2>&1
