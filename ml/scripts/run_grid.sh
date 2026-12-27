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
ENDPOINTS_FILE=""
# Below this, on battery, the sweep stops BETWEEN endpoints. 25% leaves room to finish an endpoint
# under GPU load, which is when the draw is highest and the remaining-time estimate least reliable.
BATTERY_MIN="${BATTERY_MIN:-25}"
CHECK_BATTERY=0
# Overridable so the guard can be tested with a simulated reading instead of a drained battery.
BATTERY_STATUS_FILE="${BATTERY_STATUS_FILE:-/sys/class/power_supply/BAT0/status}"
BATTERY_CAPACITY_FILE="${BATTERY_CAPACITY_FILE:-/sys/class/power_supply/BAT0/capacity}"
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
    --endpoints-file) ENDPOINTS_FILE="$2"; shift 2 ;;
    --battery-min) BATTERY_MIN="$2"; shift 2 ;;
    --check-battery) CHECK_BATTERY=1; shift ;;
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
# Injectable, so a test can point the driver at a fixture tree instead of writing into the real
# artefact directory. Added 2026-12-27 after a test of the gate-health block, written minutes
# after CLAUDE.md 7a went in, wrote its fixture log into artifacts/runs/logs and then passed by
# reading it back from there -- a literal path with a fallback that silently reads production.
LOGS="${LOGS_DIR:-artifacts/runs/logs}"
mkdir -p "$LOGS"
export PYTHONUNBUFFERED=1

# --- preflight: resolve the runner BEFORE anything claims to have run ----------------------
# Under a systemd user service PATH is minimal, and `uv` here is a pyenv SHIM -- so `uv run` was
# `command not found`, every endpoint returned 127, and the driver marched through all 16
# (endpoint, config) pairs in 432ms and printed "GRID COMPLETE". A sweep in which nothing ran
# reported success. Prefer the venv's own console script, which is a real file on disk and needs
# no PATH at all; fall back to uv; abort loudly if neither can actually execute.
#
# ADMET_RUN and PY_RUN may be pre-set in the environment, which is the only way a test can drive
# the rc=0 branch of the endpoint loop -- and therefore the only way the mandatory gate-health
# block is reachable without ten hours of real training (CLAUDE.md 7a: a script whose paths are
# all literals has no testable logic). Production passes neither and resolves as before.
VENV_BIN="$(pwd)/.venv/bin"
if [ -n "${ADMET_RUN:-}" ] && [ -n "${PY_RUN:-}" ]; then
  echo "runner  : ${ADMET_RUN}  (from the environment)"
elif [ -x "${VENV_BIN}/admet" ] && [ -x "${VENV_BIN}/python" ]; then
  ADMET_RUN="${VENV_BIN}/admet"
  PY_RUN="${VENV_BIN}/python"
elif command -v uv >/dev/null 2>&1; then
  ADMET_RUN="uv run --no-sync admet"
  PY_RUN="uv run --no-sync python"
else
  echo "FATAL $(date -Is): no runner. Neither ${VENV_BIN}/admet nor uv is executable." >&2
  echo "Under systemd the PATH is minimal and pyenv shims are not on it; this is why the" >&2
  echo "venv's own console script is preferred. Nothing was run." >&2
  exit 2
fi
if ! $ADMET_RUN --help >/dev/null 2>&1; then
  echo "FATAL $(date -Is): '$ADMET_RUN --help' failed; the runner exists but cannot run." >&2
  exit 2
fi
echo "runner  : $ADMET_RUN"

# --- queue behind another wave -------------------------------------------------------------
# Waits on the RECORD, not on a log line or a process name. The orchestrator's own output goes to
# the screen buffer rather than to a file, so there is no "GRID COMPLETE" to grep for; and
# `pgrep admet` would also match this script's own children once it starts, or an ad-hoc run
# begun meanwhile. "every named config has all 22 endpoints in its parquet" is the thing that
# actually has to be true before the next wave should start.
# --- the battery guard ------------------------------------------------------------------
# The machine died an hour into the 22-endpoint sweep: laptop battery under GPU load. Nine
# endpoints survived because results are written per endpoint, so the cost was the in-flight
# endpoint rather than the sweep. That is the recoverable failure. The UNRECOVERABLE one is a kill
# during a write -- a half-written parquet, which this project has been bitten by before.
#
# So: between endpoints, and only between them, check whether the machine is discharging and low.
# If it is, finish nothing further, write state, and exit CLEANLY. A clean stop between endpoints
# costs nothing; a power cut mid-write costs the record.
#
# Returns 0 = safe to start another endpoint, 1 = stop. A machine with no battery (a desktop, or a
# container) reads as safe: absence of a battery is not a low battery.
battery_ok() {
  [ -r "$BATTERY_STATUS_FILE" ] && [ -r "$BATTERY_CAPACITY_FILE" ] || return 0
  local state capacity
  state=$(tr -d '[:space:]' < "$BATTERY_STATUS_FILE" 2>/dev/null) || return 0
  capacity=$(tr -d '[:space:]' < "$BATTERY_CAPACITY_FILE" 2>/dev/null) || return 0
  case "$capacity" in ''|*[!0-9]*) return 0 ;; esac   # unreadable capacity is not a low battery
  if [ "$state" = "Discharging" ] && [ "$capacity" -lt "$BATTERY_MIN" ]; then
    return 1
  fi
  return 0
}

battery_report() {
  local state="unknown" capacity="unknown"
  [ -r "$BATTERY_STATUS_FILE" ] && state=$(tr -d '[:space:]' < "$BATTERY_STATUS_FILE")
  [ -r "$BATTERY_CAPACITY_FILE" ] && capacity=$(tr -d '[:space:]' < "$BATTERY_CAPACITY_FILE")
  echo "battery: state=${state} capacity=${capacity}% threshold=${BATTERY_MIN}%"
}

# --check-battery evaluates the guard once and exits. 0 = would continue, 4 = would stop.
if [ "$CHECK_BATTERY" -eq 1 ]; then
  battery_report
  if battery_ok; then
    echo "BATTERY OK: a further endpoint would start"
    exit 0
  fi
  echo "BATTERY STOP: discharging below ${BATTERY_MIN}%, the sweep would stop between endpoints"
  exit 4
fi

# --check-terminal evaluates the wait condition once and exits, training nothing. It exists so
# the terminal-state branch can be DRIVEN by a test rather than reasoned about: this script had no
# injectable paths at all, which is how a success-only trigger shipped unnoticed.
#   exit 0 = terminal (this wave would start)   exit 3 = not terminal (it would keep waiting)
if [ "$CHECK_TERMINAL" -eq 1 ]; then
  missing=$($PY_RUN - "$WAIT_FOR" "$RESULTS_DIR" <<'PY'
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
    remaining=$($PY_RUN - "$WAIT_FOR" "$RESULTS_DIR" <<'PY'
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
      $PY_RUN - "$WAIT_FOR" <<'PY' || true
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
    $ADMET_RUN train model \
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
  $PY_RUN scripts/check_gate_health.py \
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

# Progress goes to a file per configuration, one line per endpoint, appended as it happens. A
# reboot then leaves a readable account of where the sweep got to, rather than requiring the
# parquet to be opened to find out.
record_progress() {
  printf '%s\t%s\t%s\t%s\n' "$(date -Is)" "$1" "$2" "$3" >> "${LOGS}/progress_${1}.tsv"
}

run_config() {
  local m="$1"
  local log="${LOGS}/grid_${m}.log"
  local endpoints=()
  if [ -n "$ENDPOINTS_FILE" ]; then
    # The pre-registered selection, read from the committed file rather than typed at the call
    # site, so what ran is recoverable from the repository.
    while IFS= read -r line; do
      line="${line%%#*}"
      line="$(printf '%s' "$line" | tr -d '[:space:]' | sed 's/^-//')"
      [ -n "$line" ] && [ "$line" != "endpoints:" ] && endpoints+=("$line")
    done < "$ENDPOINTS_FILE"
  else
    endpoints=(all)
  fi
  local attempted=0 failed=0
  echo "[$(date -Is)] $m over ${#endpoints[@]} endpoint(s): ${endpoints[*]}" | tee -a "$log"
  record_progress "$m" "-" "START ${#endpoints[@]} endpoints"

  for endpoint in "${endpoints[@]}"; do
    if ! battery_ok; then
      local msg
      msg="$(battery_report)"
      echo "[$(date -Is)] BATTERY STOP before ${m}/${endpoint}: ${msg}" | tee -a "$log"
      echo "Stopping cleanly BETWEEN endpoints. Everything already written is intact; rerun with"
      echo "the same command and --resume to continue from ${endpoint}."
      record_progress "$m" "$endpoint" "BATTERY STOP ${msg}"
      return 10
    fi
    record_progress "$m" "$endpoint" "start"
    OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 nice -n 10 \
      $ADMET_RUN train model \
        --model "$m" --dataset "$endpoint" --seeds "$SEEDS" --resume \
        --results "${RESULTS_DIR}/ablation_${m}_scratch.parquet" \
        >> "$log" 2>&1
    local rc=$?
    record_progress "$m" "$endpoint" "end rc=${rc}"
    echo "[$(date -Is)] $m/$endpoint rc=${rc}"
    attempted=$((attempted + 1))
    [ "$rc" -ne 0 ] && failed=$((failed + 1))

    # GATE HEALTH: run and REPORT on every endpoint, ALWAYS. Not optional, and deliberately NOT
    # enforcing (CLAUDE.md 7a).
    #
    # Mandatory to run, because the previous arrangement had it behind --probe-endpoint, which
    # defaults to empty and which the systemd unit did not pass -- so 40 runs across 8 endpoints
    # went unchecked and five of the first six would have failed. A halt condition that is opt-in
    # is not a halt condition.
    #
    # NOT enforcing, because of what the check then found: the guard's criteria require variable
    # per-sample routing, and 27 of 160 cells fail it for routing clearly while shutting a branch
    # for most molecules -- which is the gate working, not failing. Its thresholds were also
    # calibrated on caco2_wang, the one endpoint whose gate benefit is known not to generalise.
    # A guard whose criteria can fail correct behaviour must not have the power to kill runs.
    # Execution and enforcement are separated on purpose: this records, a human decides.
    if [ "$rc" -eq 0 ]; then
      local health_log="${LOGS}/gate_health_${m}.log"
      {
        echo "=== ${m}/${endpoint} at $(date -Is) ==="
        $PY_RUN scripts/check_gate_health.py \
          --results "${RESULTS_DIR}/ablation_${m}_scratch.parquet" --endpoint "$endpoint" 2>&1
        echo "health_exit=$? endpoint=${endpoint} config=${m}"
      } >> "$health_log"
      record_progress "$m" "$endpoint" "gate health recorded -> ${health_log}"
    fi
  done

  # Report the health tally; still not enforcing.
  if [ -f "${LOGS}/gate_health_${m}.log" ]; then
    local hp hf
    hp=$(grep -c '^health_exit=0 ' "${LOGS}/gate_health_${m}.log" 2>/dev/null || true)
    hf=$(grep -c '^health_exit=[1-9]' "${LOGS}/gate_health_${m}.log" 2>/dev/null || true)
    echo "[$(date -Is)] GATE HEALTH ${m}: ${hp:-0} passed, ${hf:-0} failed -- REPORTED, not enforced" \
      | tee -a "$log"
    record_progress "$m" "-" "GATE HEALTH ${hp:-0} pass ${hf:-0} fail (not enforced)"
  fi

  # A configuration in which every endpoint failed has NOT finished, and must not be reported as
  # though it had. The 127 incident printed "CONFIG DONE" and then "GRID COMPLETE" after running
  # nothing at all -- and a downstream queue watching for that sentinel would have started over
  # zero results. "Exited" is not "succeeded".
  if [ "$attempted" -gt 0 ] && [ "$failed" -eq "$attempted" ]; then
    echo "[$(date -Is)] CONFIG $m FAILED: all ${attempted} endpoint(s) returned non-zero" | tee -a "$log"
    record_progress "$m" "-" "CONFIG FAILED all ${attempted} endpoints non-zero"
    return 11
  fi
  if [ "$failed" -gt 0 ]; then
    echo "[$(date -Is)] CONFIG $m PARTIAL: ${failed} of ${attempted} endpoint(s) failed" | tee -a "$log"
    record_progress "$m" "-" "CONFIG PARTIAL ${failed}/${attempted} failed"
    return 0
  fi
  echo "[$(date -Is)] CONFIG $m DONE -> $log"
  record_progress "$m" "-" "CONFIG DONE"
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
#
# At --jobs 1 the configurations run in the FOREGROUND, one after another, so a battery stop in
# the first one aborts the queue instead of being swallowed by `wait`. Without this, a stop on
# fusion_all would be followed immediately by gnn_lstm starting on the same dying battery --
# which is the opposite of what the guard is for, and the ordering (fusion_all first) exists
# precisely because compute is scarce enough that the second config may never run.
running=0
for m in "${CONFIGS[@]}"; do
  if [ "$JOBS" -le 1 ]; then
    run_config "$m"
    rc=$?
    if [ "$rc" -eq 11 ]; then
      echo "=== SWEEP ABORTED $(date -Is): $m could not run a single endpoint ==="
      echo "Not continuing to the remaining configurations; the fault is environmental,"
      echo "not specific to this configuration, and running them would repeat it 8 more times."
      exit 11
    fi
    if [ "$rc" -eq 10 ]; then
      echo "=== SWEEP STOPPED ON BATTERY $(date -Is) ==="
      echo "Remaining configurations NOT started: ${CONFIGS[*]}"
      echo "Everything written so far is intact. Rerun the same command to continue."
      exit 10
    fi
  else
    run_config "$m" &
    running=$((running + 1))
    if [ "$running" -ge "$JOBS" ]; then
      wait -n 2>/dev/null || wait
      running=$((running - 1))
    fi
  fi
done
wait
echo "=== all configurations finished $(date -Is) ==="

# --- the merge, and then PROOF that it happened ------------------------------------------
# "GRID COMPLETE" used to be printed unconditionally after this block. The merge could fail and
# the sentinel would still be written -- and the terminal-state trigger GREPS FOR THAT STRING, so
# a failed merge would release the downstream wave over a table that had not been rebuilt. Third
# occurrence of the class (CLAUDE.md 7b): a process ending is not evidence work happened.
$PY_RUN -c "
from pathlib import Path
from admet.eval.report import merge_to
merge_to(Path('${RESULTS_DIR}'), Path('${RESULTS_DIR}/ablation.parquet'))
print('merged -> ${RESULTS_DIR}/ablation.parquet')
"
merge_rc=$?
if [ "$merge_rc" -ne 0 ]; then
  echo "MERGE FAILED rc=${merge_rc} $(date -Is): NOT writing the completion sentinel." >&2
  echo "A downstream wave triggers on that sentinel and would start over a stale table." >&2
  exit 12
fi

# The merge returning 0 is not the same as the table existing with rows in it.
if ! $PY_RUN - "${RESULTS_DIR}/ablation.parquet" <<'PY'
import sys
from pathlib import Path

import pandas as pd

path = Path(sys.argv[1])
if not path.is_file() or path.stat().st_size == 0:
    print(f"ARTEFACT MISSING: {path} absent or zero bytes", file=sys.stderr)
    raise SystemExit(1)
frame = pd.read_parquet(path)
if frame.empty:
    print(f"ARTEFACT TRIVIAL: {path} has no rows", file=sys.stderr)
    raise SystemExit(1)
print(
    f"verified {path}: {len(frame)} rows, "
    f"{frame['dataset'].nunique()} endpoints, {frame['model'].nunique()} configurations"
)
PY
then
  echo "MERGE PRODUCED NOTHING USABLE $(date -Is): NOT writing the completion sentinel." >&2
  exit 12
fi

# A reporting step, not a load-bearing one -- but its failure is REPORTED rather than swallowed
# by `|| true`, which is how a broken command stays broken for weeks.
if ! $ADMET_RUN eval ablation --results "${RESULTS_DIR}/ablation.parquet"; then
  echo "WARNING $(date -Is): 'eval ablation' failed. The merged table is fine; the summary"
  echo "it prints is not. This is reported rather than swallowed."
fi
echo "=== GRID COMPLETE $(date -Is) ==="

if [ "$THEN_FEASIBILITY" -eq 1 ]; then
  echo "=== feasibility train start $(date -Is) ==="
  # Queued rather than concurrent: the corpus is 49,607 reactions and memory is the constraint.
  # Early stopping on val/loss is wired in feasibility/train.py, so --max-epochs is a ceiling.
  OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 nice -n 10 \
    $ADMET_RUN feasibility train \
      --reactions ../data/uspto/reactions.parquet \
      --out-dir artifacts/feasibility --seed 0 \
      >> "${LOGS}/feasibility_train.log" 2>&1
  feas_rc=$?
  # rc=0 from a trainer that wrote no checkpoint is the `applicability {}` shape: a call that
  # returned, an artefact that does not exist. Check the artefact.
  if [ "$feas_rc" -eq 0 ] \
     && [ -n "$(find artifacts/feasibility/checkpoints -name '*.ckpt' -size +1k 2>/dev/null)" ] \
     && [ -s artifacts/feasibility/retro_card.json ]; then
    echo "[$(date -Is)] FEASIBILITY DONE rc=0, checkpoint and card verified on disk"
  else
    echo "[$(date -Is)] FEASIBILITY FAILED rc=${feas_rc}: no non-trivial checkpoint or no card" >&2
    echo "  see ${LOGS}/feasibility_train.log" >&2
    exit 13
  fi
fi
