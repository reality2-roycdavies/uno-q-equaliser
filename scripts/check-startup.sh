#!/usr/bin/env bash
# Read the running controller over Wi-Fi. No reboot or changes to the board.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
report=$(mktemp ./unoq-report.XXXXXX)
echo "Saving startup status to $report"
ssh -T -o ConnectTimeout=8 "arduino@${1:-unoq-eq.local}" 'python3 -I -u - status' < scripts/power_check.py | tee "$report"
