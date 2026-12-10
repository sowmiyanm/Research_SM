#!/usr/bin/env bash
# One-time setup on macOS / Linux.  Usage:  bash setup.sh
set -e
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
if [ -z "$PY" ]; then echo "Python 3.10+ is required: https://www.python.org/downloads/"; exit 1; fi
echo "Using $($PY --version)"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip -q
.venv/bin/python -m pip install -r requirements.txt -q
echo
echo "Setup done. Next steps (first time only):"
echo "  1. bash run.sh monthly        # download ~2 years of prices (40-70 min)"
echo "  2. bash run.sh results        # download the latest quarterly results (15-30 min)"
echo "  3. bash run.sh doctor         # check everything is healthy"
echo "Then every weekday evening:     bash run.sh"
