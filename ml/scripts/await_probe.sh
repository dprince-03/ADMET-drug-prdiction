#!/usr/bin/env bash
# Exit as soon as the gate probe reaches ANY terminal state, printing what happened.
#
# Coverage matters more than the happy path here: a waiter that only looks for a healthy verdict
# stays silent through an aborted wave, a crashed screen session, or a wave 1 that never finishes
# -- and silence is indistinguishable from "still running".
cd "$(dirname "$0")/.." || exit 1
LOG="artifacts/runs/logs/probe_health.log"
DEADLINE=$(( $(date +%s) + 8*3600 ))

while true; do
  if [ -f "$LOG" ] && grep -q "verdict_exit=" "$LOG" 2>/dev/null; then
    echo "PROBE VERDICT LANDED $(date -Is)"
    cat "$LOG"
    exit 0
  fi
  if ! screen -ls 2>/dev/null | grep -q "admet-wave2"; then
    echo "WAVE 2 SESSION GONE with no verdict on disk $(date -Is)"
    echo "Either wave 1 never completed, or the wave aborted before the probe ran."
    for c in gnn dnn lstm; do
      printf '  %-5s ' "$c"
      uv run --no-sync python -c "
import pandas as pd
try: print(pd.read_parquet('results/ablation_${c}_scratch.parquet')['dataset'].nunique(), '/22')
except Exception: print('0/22')
" 2>/dev/null || echo "?"
    done
    exit 1
  fi
  if [ "$(date +%s)" -gt "$DEADLINE" ]; then
    echo "GAVE UP after 8h $(date -Is): no verdict and the session is still alive"
    exit 2
  fi
  sleep 60
done
