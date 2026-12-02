#!/usr/bin/env bash
set -euo pipefail
cd /Users/cwconlon/@dev/mlb

echo "--- staging: Transactions ---"
.venv/bin/python -m  basecamp.transactions_allteams stage

# echo "=== daily rosters_stage run finished $(date) ==="
echo "=== daily transactions run finished $(date '+%Y-%m-%d %H:%M:%S %Z') ==="

