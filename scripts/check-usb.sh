#!/usr/bin/env bash
# Run from a Linux host with USB access. Only reads the connected board.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
. scripts/usb-device.sh
report=$(mktemp ./unoq-report.XXXXXX)
echo "Saving diagnostics to $report"
{
    cat "$board/product"
    date -Is
    timeout 15 adb -s "$serial" shell -T 'set -e
        cat /proc/device-tree/model | tr -d "\000"
        echo
        cat /etc/os-release
        uname -rm
        dpkg-query -W "arduino*" "firmware-qcom*" 2>/dev/null || true
        if command -v arduino-app-cli >/dev/null; then
            arduino-app-cli version || true
            arduino-app-cli system --help
        fi' </dev/null
    timeout 120 adb -s "$serial" shell -T '
        if [ "$(id -u)" = 0 ]; then
            exec runuser -u arduino -- env XDG_RUNTIME_DIR=/run/user/$(id -u arduino) python3 -
        fi
        export XDG_RUNTIME_DIR="/run/user/$(id -u)"
        exec python3 -' < scripts/diagnose.py
} 2>&1 | tee "$report"
