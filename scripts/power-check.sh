#!/usr/bin/env bash
# Host-side test for a UNO Q powered solely by the computer's USB cable.
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/usb-device.sh

echo 'Use only with the computer USB cable as the sole power source. Leave the S300 on Bluetooth at low volume.'
echo 'Pause music. Reload the web app, select Late Night Bass Cut, then enable Bypass.'
read -r -p 'Press Enter to check the settings and halt the UNO Q, or Ctrl+C to cancel. '
umask 077
report=$(mktemp ./unoq-report.XXXXXX)
echo "Saving power-cycle results to $report"
echo 'Checking current EQ settings before shutdown.' > "$report"
before=$(board_shell -T 'python3 -I -u - before' < scripts/power_check.py 2> >(tee -a "$report" >&2))
boot=$(python3 -c 'import json, sys; print(json.load(sys.stdin)["boot"])' <<< "$before")
[[ $boot =~ ^[0-9a-f-]{36}$ ]] || { echo 'Invalid boot ID. Aborting.'; exit 1; }
echo "$before" >> "$report"
baseline=$(printf '%s' "$before" | base64 -w0)

# Keep interactive sudo completely outside the report.
echo 'Halting. Leave the USB cable attached until prompted.'
if ! board_shell -tt 'sudo halt'; then
    echo 'Halt was not confirmed. Leave USB attached and check the board.' >&2
    exit 1
fi
sleep 15
if [[ -e "$board/idVendor" ]] || timeout 5 adb -s "$serial" get-state </dev/null >/dev/null 2>&1; then
    echo 'The board is still visible or has restarted. Leave USB attached and check its status.' >&2
    exit 1
fi
read -r -p 'Unplug USB-C from the halted UNO Q now. Press Enter with it unplugged. '
sleep 5
echo 'Reconnect USB-C now. Leave the board logged out and let the speaker reconnect by itself.'
deadline=$((SECONDS + 180))
while (( SECONDS < deadline )); do
    sleep 3
    now=$(timeout 5 adb -s "$serial" shell -T cat /proc/sys/kernel/random/boot_id </dev/null 2>/dev/null) || continue
    [[ $now =~ ^[0-9a-f-]{36}$ && $now != "$boot" ]] || continue
    echo 'New Linux boot confirmed. Waiting for the equaliser.' | tee -a "$report"
    result=0
    board_shell -T "python3 -I -u - $baseline" < scripts/power_check.py 2>&1 | tee -a "$report" || result=$?
    if ((result)); then
        bash scripts/check-usb.sh
    fi
    exit "$result"
done
echo 'Could not confirm a fresh boot on the same board. Check USB and run bash scripts/check-usb.sh.' | tee -a "$report"
exit 1
