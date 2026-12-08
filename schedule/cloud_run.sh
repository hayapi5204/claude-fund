#!/bin/bash
# Runs one deterministic job in a cloud session, then commits the journal.
# Usage: bash schedule/cloud_run.sh <data|trade|brief>
set -euo pipefail
cd "$(dirname "$0")/.."
pip install -q numpy pandas scipy yfinance >/dev/null 2>&1 || true
case "$1" in
  data)  python research/data.py ;;
  trade) python research/data.py && python research/paper_trader.py && python research/brief.py ;;
  brief) python research/data.py && python research/brief.py ;;
esac
