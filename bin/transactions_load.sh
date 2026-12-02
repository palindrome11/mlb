#!/usr/bin/env bash
set -euo pipefail
cd /Users/cwconlon/@dev/mlb

echo "--- Loading: Transactions ---"
.venv/bin/python -m basecamp.transactions_allteams load

# echo "=== daily rosters_stage run finished $(date) ==="
echo "=== daily transactions load finished $(date '+%Y-%m-%d %H:%M:%S %Z') ==="

