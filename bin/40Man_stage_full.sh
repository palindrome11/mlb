#!/usr/bin/env bash
set -euo pipefail
cd /Users/cwconlon/@dev/mlb

echo "--- staging: 40Man_stage ---"
.venv/bin/python -m basecamp.roster_40Man stage --all
