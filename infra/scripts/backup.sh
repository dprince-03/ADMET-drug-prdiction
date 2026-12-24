#!/usr/bin/env bash
# backup
set -euo pipefail

# TODO
# What is worth backing up, in order:
#   1. mlruns.db      — the experiment record. Losing it loses every result's provenance.
#   2. postgres       — predictions, jobs, the name-resolution cache.
#   3. ml/artifacts/  — model cards especially; checkpoints are reproducible, cards are not.
# Not backed up: data/, which ml/ can regenerate from TDC.
