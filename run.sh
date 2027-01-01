#!/usr/bin/env bash
# macOS / Linux launcher. Works from any folder.
#   bash run.sh            daily report (default)
#   bash run.sh monthly    full 2-year price rebuild
#   bash run.sh results    download / repair quarterly results
#   bash run.sh doctor     health check (with NSE connectivity test)
cd "$(dirname "$0")"
PY=.venv/bin/python; [ -x "$PY" ] || PY=$(command -v python3 || command -v python)
case "${1:-daily}" in
  viewer) "$PY" web_viewer.py ;;
  daily)   "$PY" main.py ;;
  monthly) "$PY" main.py --mode monthly ;;
  results) "$PY" quarterly_results.py --backfill --force && "$PY" quarterly_results.py --repair ;;
  intelligence) shift; "$PY" fundamental_intelligence.py "$@" ;;
  backtest) shift; "$PY" backtest.py "$@" ;;
  doctor)  "$PY" doctor.py --online ;;
  *) echo "usage: bash run.sh [daily|monthly|results|doctor|viewer|backtest|intelligence]"; exit 1 ;;
esac
