#!/usr/bin/env bash
# Called by board.sh. Keep the same USB serial throughout the reboot.
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/usb-device.sh

boot_id() {
    timeout 5 adb -s "$serial" shell -T cat /proc/sys/kernel/random/boot_id </dev/null 2>/dev/null
}

before=$(boot_id)
[[ $before =~ ^[0-9a-f-]{36}$ ]] || { echo 'Could not read Linux boot ID.' >&2; exit 1; }
echo "Rebooting $(<"$board/product"). Leave USB connected and do not log in."
# ADB can disconnect before systemctl returns a status. Check boot ID instead.
board_shell -tt 'sudo systemctl reboot' || echo 'Reboot request interrupted. Checking for a new boot.'
deadline=$((SECONDS + 180))
until (( SECONDS >= deadline )); do
    sleep 3
    now=$(boot_id) || continue
    [[ $now =~ ^[0-9a-f-]{36}$ && $now != "$before" ]] || continue
    echo 'Confirmed a new Linux boot. Waiting for the user audio services.'
    for ((i=0; i<30; i++)); do
        if timeout 5 adb -s "$serial" shell -T '
            export XDG_RUNTIME_DIR=/run/user/$(id -u arduino)
            if [ "$(id -u)" = 0 ]; then
                exec runuser -u arduino -- env XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" systemctl --user is-active --quiet wireplumber
            fi
            exec systemctl --user is-active --quiet wireplumber
        ' </dev/null 2>/dev/null; then
            sleep 2
            break
        fi
        sleep 2
    done
    umask 077
    report=$(mktemp ./unoq-report.XXXXXX)
    echo "Saving reboot check to $report"
    result=0
    board_shell -T 'python3 -' < scripts/check-filter.py 2>&1 | tee "$report" || result=$?
    bash scripts/check-usb.sh
    exit "$result"
done
echo 'Could not confirm a new boot within three minutes. Check USB and run bash scripts/check-usb.sh.' >&2
exit 1
