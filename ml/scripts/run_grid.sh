#!/usr/bin/env bash
# Run or resume the ablation grid. One `admet train model` sweep per configuration.
#
#   scripts/run_grid.sh                      # the ungated three: gnn dnn lstm
#   scripts/run_grid.sh cnn gnn_cnn fusion_all
#   scripts/run_grid.sh --jobs 2 lstm cnn
#   scripts/run_grid.sh --then-feasibility gnn dnn lstm
#   scripts/run_grid.sh --wait-for "gnn dnn lstm" cnn gnn_cnn fusion_all
#   scripts/run_grid.sh --wait-for gnn_lstm \
#       --wait-sentinel artifacts/runs/logs/wave_gnn_lstm_driver.log fusion_all
#   scripts/run_grid.sh --probe-endpoint caco2_wang gnn_lstm cnn gnn_cnn fusion_all
#
# RUN IT UNDER tmux OR screen:
#
#   tmux new -s grid 'cd ml && scripts/run_grid.sh'
#   tmux attach -t grid          # to watch;  Ctrl-b d to detach
#
# This matters. The grid was launched three times on 2026-12-26 from an agent session and killed
# three times when that session ended -- including once under `setsid nohup ... & disown`, which
# detaches from the process group but not from whatever scope the session is torn down with. Each
# attempt bought about fifteen minutes. `--resume` meant nothing was lost, but nothing finished
# either. A terminal multiplexer owns its own session and survives; nothing short of that did.
#
# WHAT IT COSTS. Every cell is 5 seeds x 22 endpoints per configuration. Memory, not CPU, is the
# binding constraint on a 30 GB machine: three concurrent training processes sit at ~2.5 GB each
# plus dataloader workers, and the image configurations (`cnn`, `gnn_cnn`, `fusion_all`) read
# 224x224 renders and cost noticeably more. Hence --jobs 3 by default rather than one per core.
#
# Each configuration writes its OWN results/ablation_<model>_scratch.parquet, because
# `write_results` is a read-modify-write on a single file and concurrent writers to a shared
# parquet silently lose rows. They are merged into results/ablation.parquet at the end.
set -uo pipefail

JOBS=3
SEEDS="0,1,2,3,4"
THEN_FEASIBILITY=0
WAIT_FOR=""
WAIT_SENTINEL=""
RESULTS_DIR="results"
CHECK_TERMINAL=0
PROBE_ENDPOINT=""
CONFIGS=()

while [ $# -gt 0 ]; do
  case "$1" in
    --jobs) JOBS="$2"; shift 2 ;;
    --seeds) SEEDS="$2"; shift 2 ;;
    --then-feasibility) THEN_FEASIBILITY=1; shift ;;
    --wait-for) WAIT_FOR="$2"; shift 2 ;;
    --wait-sentinel) WAIT_SENTINEL="$2"; shift 2 ;;
    --results-dir) RESULTS_DIR="$2"; shift 2 ;;
    --check-terminal) CHECK_TERMINAL=1; shift ;;
    --probe-endpoint) PROBE_ENDPOINT="$2"; shift 2 ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *) CONFIGS+=("$1"); shift ;;
  esac
done

# Default to the configurations with no gate. The gated ones -- cnn, gnn_lstm, gnn_cnn,
# fusion_all -- depend on the gate parameterisation, which changed on 2026-12-26; `cnn` is in that
# list because its config expands to two gated paths (depiction + descriptors), which is easy to
# miss from the name. Run them deliberately, once the gate is settled, not by default.
if [ ${#CONFIGS[@]} -eq 0 ]; then
  CONFIGS=(gnn dnn lstm)
fi

cd "$(dirname "$0")/.." || exit 1
LOGS="artifacts/runs/logs"
mkdir -p "$LOGS"
export PYTHONUNBUFFERED=1

# --- queue behind another wave -------------------------------------------------------------
# Waits on the RECORD, not on a log line or a process name. The orchestrator's own output goes to
# the screen buffer rather than to a file, so there is no "GRID COMPLETE" to grep for; and
# `pgrep admet` would also match this script's own children once it starts, or an ad-hoc run
# begun meanwhile. "every named config has all 22 endpoints in its parquet" is the thing that
# actually has to be true before the next wave should start.
# --check-terminal evaluates the wait condition once and exits, training nothing. It exists so
# the terminal-state branch can be DRIVEN by a test rather than reasoned about: this script had no
# injectable paths at all, which is how a success-only trigger shipped unnoticed.
#   exit 0 = terminal (this wave would start)   exit 3 = not terminal (it would keep waiting)
if [ "$CHECK_TERMINAL" -eq 1 ]; then
  missing=$(uv run --no-sync python - "$WAIT_FOR" "$RESULTS_DIR" <<'PY'
import sys
from pathlib import Path

import pandas as pd

outstanding = []
for name in sys.argv[1].split():
    path = Path(sys.argv[2]) / f"ablation_{name}_scratch.parquet"
    try:
        done = pd.read_parquet(path)["dataset"].nunique()
    except Exception:
        done = 0
    if done < 22:
        outstanding.append(f"{name}:{done}/22")
print(" ".join(outstanding))
PY
)
  if [ -z "$missing" ]; then
    echo "TERMINAL complete: every config reached 22/22"
    exit 0
  fi
  if [ -n "$WAIT_SENTINEL" ] && [ -f "$WAIT_SENTINEL" ] \
     && grep -qE "GRID COMPLETE|DRIVER_EXIT" "$WAIT_SENTINEL"; then
    echo "TERMINAL incomplete: upstream finished short, outstanding: $missing"
    exit 0
  fi
  echo "NOT TERMINAL: still running, outstanding: $missing"
  exit 3
fi

if [ -n "$WAIT_FOR" ]; then
  echo "=== waiting for [$WAIT_FOR] to reach 22 endpoints each, from $(date -Is) ==="
  wait_deadline=$(( $(date +%s) + 48*3600 ))
  while true; do
    remaining=$(uv run --no-sync python - "$WAIT_FOR" "$RESULTS_DIR" <<'PY'
import sys
from pathlib import Path

import pandas as pd

outstanding = []
for name in sys.argv[1].split():
    path = Path(sys.argv[2]) / f"ablation_{name}_scratch.parquet"
    try:
        done = pd.read_parquet(path)["dataset"].nunique()
    except Exception:
        done = 0
    if done < 22:
        outstanding.append(f"{name}:{done}/22")
print(" ".join(outstanding))
PY
)
    [ -z "$remaining" ] && break
    # TERMINAL STATE, not success-only. Waiting on "22/22" alone never fires if the upstream wave
    # ends at 20/22 because two endpoints errored: the deadline expires and this wave silently
    # never runs. That is the same failure class as the nohup teardowns and the probe verdict that
    # only went to stdout -- a job that did not happen, with nothing on disk saying so. A
    # fusion_all run over 20 endpoints is worth having; one that never started is not.
    if [ -n "$WAIT_SENTINEL" ] && [ -f "$WAIT_SENTINEL" ] \
       && grep -qE "GRID COMPLETE|DRIVER_EXIT" "$WAIT_SENTINEL"; then
      echo "=== upstream wave reached a TERMINAL state $(date -Is) ==="
      echo "=== it did NOT complete all 22: still outstanding: $remaining ==="
      echo "=== starting this wave anyway over whatever landed ==="
      # The missing list goes to stdout, which is this driver's log file on disk -- not to the
      # screen buffer, which dies with the session and can be read by nothing.
      uv run --no-sync python - "$WAIT_FOR" <<'PY' || true
import sys
from pathlib import Path

import pandas as pd

ALL = sorted(
    pd.read_parquet("results/ablation_dnn_scratch.parquet")["dataset"].unique()
) if Path("results/ablation_dnn_scratch.parquet").is_file() else []

for name in sys.argv[1].split():
    path = Path(f"results/ablation_{name}_scratch.parquet")
    try:
        got = sorted(pd.read_parquet(path)["dataset"].unique())
    except Exception as exc:
        print(f"MISSING_ENDPOINTS {name}: could not read {path}: {exc}")
        continue
    missing = [d for d in ALL if d not in got] if ALL else []
    print(f"COMPLETED_ENDPOINTS {name}: {len(got)}/22 -> {' '.join(got)}")
    print(f"MISSING_ENDPOINTS {name}: {len(missing)} -> {' '.join(missing) or '(none)'}")
PY
      break
    fi
    if [ "$(date +%s)" -gt "$wait_deadline" ]; then
      echo "GAVE UP $(date -Is): still outstanding: $remaining"
      exit 1
    fi
    echo "[$(date -Is)] still outstanding: $remaining"
    sleep 300
  done
  echo "=== [$WAIT_FOR] wait finished, starting this wave $(date -Is) ==="
fi

# --- probe one endpoint before spending the wave ------------------------------------------
# Raising the gate's learning rate 10x and removing its weight decay is a large change to a
# parameter that was previously pinned, and it can drive the gate into the OPPOSITE saturation as
# readily as it can free it. A gate pinned at 1.0 rather than 0.0 produces a heatmap that reads
# like a confident finding, not like a bug. So: run the first configuration on one endpoint, all
# seeds, check the gate, and abort the whole wave if it is unhealthy. One endpoint, not 88.
run_probe() {
  local config="$1"
  local endpoint="$2"
  echo "=== probe: ${config} on ${endpoint}, all seeds, $(date -Is) ==="
  OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 nice -n 10 \
    uv run --no-sync admet train model \
      --model "$config" --dataset "$endpoint" --seeds "$SEEDS" --resume \
      --results "results/ablation_${config}_scratch.parquet" \
      >> "${LOGS}/grid_${config}.log" 2>&1
  local rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "PROBE FAILED TO RUN rc=${rc}; see ${LOGS}/grid_${config}.log"
    return 1
  fi
  echo "=== probe gate health ==="
  # Written to a FILE as well as stdout. The orchestrator's stdout goes to the screen buffer,
  # which dies with the session and cannot be read by anything else -- so the one verdict that
  # decides whether 88 runs proceed would exist nowhere durable. Written before the exit status
  # is consumed, so an abort leaves its reason on disk too.
  uv run --no-sync python scripts/check_gate_health.py \
    --results "results/ablation_${config}_scratch.parquet" --endpoint "$endpoint" \
    > "${LOGS}/probe_health.log" 2>&1
  local health=$?
  cat "${LOGS}/probe_health.log"
  echo "verdict_exit=${health} endpoint=${endpoint} config=${config} at=$(date -Is)" \
    >> "${LOGS}/probe_health.log"
  return $health
}

echo "=== grid start $(date -Is) ==="
echo "configs : ${CONFIGS[*]}"
echo "seeds   : ${SEEDS}"
echo "jobs    : ${JOBS}"
echo "logs    : $(pwd)/${LOGS}"
echo

run_config() {
  local m="$1"
  local log="${LOGS}/grid_${m}.log"
  OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 nice -n 10 \
    uv run --no-sync admet train model \
      --model "$m" --dataset all --seeds "$SEEDS" --resume \
      --results "results/ablation_${m}_scratch.parquet" \
      >> "$log" 2>&1
  echo "[$(date -Is)] CONFIG $m DONE rc=$? -> $log"
}

if [ -n "$PROBE_ENDPOINT" ]; then
  if ! run_probe "${CONFIGS[0]}" "$PROBE_ENDPOINT"; then
    echo "=== WAVE ABORTED $(date -Is): the probe did not pass ==="
    echo "Nothing else was run. Lower gate_lr_scale, or raise gate_entropy_weight /"
    echo "gate_logit_penalty, then rerun the probe."
    exit 1
  fi
  echo "=== probe passed, running the full wave $(date -Is) ==="
fi

# A simple job-slot loop rather than `xargs -P`, so the per-config log paths stay explicit.
running=0
for m in "${CONFIGS[@]}"; do
  run_config "$m" &
  running=$((running + 1))
  if [ "$running" -ge "$JOBS" ]; then
    wait -n 2>/dev/null || wait
    running=$((running - 1))
  fi
done
wait
echo "=== all configurations finished $(date -Is) ==="

uv run --no-sync python -c "
from pathlib import Path
from admet.eval.report import merge_to
merge_to(Path('results'), Path('results/ablation.parquet'))
print('merged -> results/ablation.parquet')
"
uv run --no-sync admet eval ablation --results results/ablation.parquet || true
echo "=== GRID COMPLETE $(date -Is) ==="

if [ "$THEN_FEASIBILITY" -eq 1 ]; then
  echo "=== feasibility train start $(date -Is) ==="
  # Queued rather than concurrent: the corpus is 49,607 reactions and memory is the constraint.
  # Early stopping on val/loss is wired in feasibility/train.py, so --max-epochs is a ceiling.
  OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 nice -n 10 \
    uv run --no-sync admet feasibility train \
      --reactions ../data/uspto/reactions.parquet \
      --out-dir artifacts/feasibility --seed 0 \
      >> "${LOGS}/feasibility_train.log" 2>&1
  echo "[$(date -Is)] FEASIBILITY DONE rc=$? -> ${LOGS}/feasibility_train.log"
fi
