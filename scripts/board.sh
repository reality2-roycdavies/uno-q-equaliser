#!/usr/bin/env bash
# Host-side entry point. Use the detected UNO Q serial unless matrix SSH is requested.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${1:-} == matrix && -n ${2:-} ]]; then
    host=$2
    board_shell() {
        ssh "$1" -o ConnectTimeout=8 "arduino@$host" "env TMPDIR=/tmp $2"
    }
else
    . scripts/usb-device.sh
fi

case ${1:-} in
    reboot-check) exec bash scripts/reboot-check.sh ;;
    power-check) exec bash scripts/power-check.sh ;;
    bluetooth-health|recover-bluetooth)
        umask 077
        report=$(mktemp ./unoq-report.XXXXXX)
        echo "Saving Bluetooth health report to $report"
        status=0
        board_shell -T 'bash -s -- check' < scripts/bluetooth-health.sh 2>&1 | tee "$report" || status=$?
        if [[ $1 == recover-bluetooth && $status == 42 ]]; then
            echo "Restarting only the Bluetooth service. Saved pairings are preserved."
            board_shell -tt 'sudo systemctl --no-block restart bluetooth.service'
            board_shell -T 'bash -s -- wait' < scripts/bluetooth-health.sh 2>&1 | tee -a "$report"
        elif ((status)); then
            exit "$status"
        fi
        board_shell -T 'python3 -I -u - status' < scripts/power_check.py 2>&1 | tee -a "$report"
        exit 0
        ;;
    matrix-status|phone-check)
        umask 077
        report=$(mktemp ./unoq-report.XXXXXX)
        echo "Saving Bluetooth and audio status to $report"
        {
            if [[ $1 == phone-check ]]; then
                board_shell -T 'timeout -k 1 40 /opt/unoq-eq/venv/bin/python -I -u -' < scripts/phone-check.py ||
                    echo 'Live Bluetooth trace unavailable. Checking recent service logs.'
            fi
            board_shell -T 'bash -s' <<'STATUS'
date -Is
uptime
systemctl show bluetooth unoq-spectrum unoq-eq arduino-router -p Id -p ActiveState -p SubState -p MainPID -p NRestarts -p Result
echo 'Bluetooth adapter and kernel status'
ls -l /sys/class/bluetooth/
rfkill list bluetooth
timeout -k 1 5 bluetoothctl list
timeout -k 1 5 bluetoothctl show
journalctl -k -b -n 35 --no-pager --grep='[Bb]luetooth|hci[0-9]|[Qq][Cc][Aa]|[Ww][Cc][Nn][0-9]|rfkill'
journalctl -b -u unoq-spectrum -n 55 --no-pager
journalctl -b -u arduino-router -n 12 --no-pager
journalctl -b -u bluetooth -u unoq-eq -n 30 --no-pager
ps -C pw-record,arduino-router,python3 -o pid,comm,etime,stat,pcpu,rss
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
journalctl --user -b -u wireplumber -u pipewire -n 30 --no-pager
timeout -k 1 5 bluetoothctl devices Connected
timeout -k 1 5 busctl --system tree org.bluez --list | while read -r transport; do
    if [[ $transport =~ /fd[0-9]+$ ]]; then
        echo "Media transport $transport"
        timeout -k 1 4 busctl --system --timeout=3s get-property org.bluez "$transport" org.bluez.MediaTransport1 State UUID Codec
    fi
done
timeout -k 1 5 wpctl status
timeout -k 1 5 pw-top -b -n 2
timeout -k 1 5 pw-link -iol | grep -E 'unoq_eq|bluez_(input|output)'
STATUS
            board_shell -T 'python3 -I -u - status' < scripts/power_check.py
        } 2>&1 | tee "$report"
        exit 0
        ;;
    soundcheck)
        umask 077
        report=$(mktemp ./unoq-report.XXXXXX)
        echo "Saving live audio check to $report"
        board_shell -T 'python3 -u -' < scripts/soundcheck.py 2>&1 | tee "$report"
        exit 0
        ;;
    diagnose-update)
        umask 077
        report=$(mktemp ./unoq-report.XXXXXX)
        echo "Saving updater diagnostics to $report"
        {
            echo "Host UTC: $(date -u -Is)"
            board_shell -T 'bash -s' < scripts/diagnose-update.sh
        } 2>&1 | tee "$report"
        exit 0
        ;;
    update)
        echo "Opening Arduino's interactive system updater. Keep the board powered."
        board_shell -tt 'arduino-app-cli system update' || {
            echo 'Update did not finish normally. Once USB is available run bash scripts/board.sh diagnose-update' >&2
            exit 1
        }
        ;;
    audio|undo-audio|install|matrix|settings|rename|mqtt|audio-owner|fix-audio|undo-handoff)
        tmp=$(board_shell -T 'mktemp -d /tmp/unoq-eq.XXXXXXXX' </dev/null)
        [[ $tmp =~ ^/tmp/unoq-eq\.[a-zA-Z0-9]{8}$ ]] || exit 1
        trap 'board_shell -T "rm -rf -- $tmp" </dev/null || true' EXIT
        if [[ $1 == settings || $1 == rename || $1 == install || $1 == matrix ]]; then
            python3 -I scripts/board_settings.py alias | board_shell -T "dd of=$tmp/alias status=none"
        fi
        if [[ $1 == settings || $1 == rename ]]; then
            if [[ $1 == settings ]]; then
                [[ -f settings.toml ]] || { echo 'Copy settings.example.toml to settings.toml first.' >&2; exit 1; }
                python3 -I scripts/board_settings.py wifi | board_shell -T "dd of=$tmp/wifi status=none"
                if board_shell -T "test -s $tmp/wifi" </dev/null; then
                    board_shell -T "dd of=$tmp/apply-wifi.sh status=none" < scripts/apply-wifi.sh
                    board_shell -tt "sudo bash $tmp/apply-wifi.sh $tmp/wifi"
                else
                    echo 'No Wi-Fi settings supplied. Keeping existing networks.'
                fi
            fi
            board_shell -T "bash -s -- $tmp/alias" < scripts/bluetooth-name.sh
            exit 0
        fi
        files=(scripts/audio-session.sh pipewire/10-unoq-eq.conf wireplumber/51-unoq-eq.conf)
        action="bash $tmp/scripts/audio-session.sh $1"
        if [[ $1 == install || $1 == matrix ]]; then
            files=(scripts/install-controller.sh scripts/bluetooth-name.sh scripts/check-controller.py deploy app.py controller.py equaliser.py mqtt_bridge.py bluetooth_audio.py routing.py chimes.py restart.py
                   static/index.html static/manifest.webmanifest static/apple-touch-icon.png static/favicon.ico
                   static/icons/equaliser.svg static/icons/*.png wireplumber/60-unoq-listen.conf)
            action="bash $tmp/scripts/install-controller.sh"
            if [[ $1 == matrix ]]; then
                files+=(scripts/install-matrix.sh scripts/power_check.py matrix/spectrum/spectrum.ino matrix/spectrum.py)
                action="bash $tmp/scripts/install-matrix.sh"
            fi
        elif [[ $1 == audio-owner || $1 == fix-audio || $1 == undo-handoff ]]; then
            files=(scripts/audio-owner.sh scripts/audio-handoff.py)
            action="bash $tmp/scripts/audio-owner.sh $1"
        elif [[ $1 == mqtt ]]; then
            files=(scripts/configure_mqtt.py scripts/check-controller.py)
            action="sudo /opt/unoq-eq/venv/bin/python -I $tmp/scripts/configure_mqtt.py"
        fi
        tar -cf - "${files[@]}" |
            board_shell -T "tar -xf - -C $tmp"
        status=0
        board_shell -tt "$action" || status=$?
        if [[ $1 == audio-owner || $1 == fix-audio || $1 == undo-handoff ]]; then
            umask 077
            report=$(mktemp ./unoq-report.XXXXXX)
            echo "Saving audio session comparison to $report"
            board_shell -T "cat $tmp/scripts/owner-report.txt" </dev/null | tee "$report"
            exit "$status"
        elif [[ $1 == matrix ]]; then
            umask 077
            report=$(mktemp ./unoq-report.XXXXXX)
            echo "Saving controller and matrix status to $report"
            board_shell -T "bash -s -- $tmp" <<'STATUS' 2>&1 | tee "$report"
id
systemctl show arduino-router.service -p ActiveState -p MainPID -p FragmentPath
stat -c 'Router socket: %A %U:%G %n' /var/run/arduino-router.sock
getent group arduino-router
systemctl show unoq-spectrum.service -p ActiveState -p SupplementaryGroups
journalctl -u unoq-spectrum -b -n 8 --no-pager
python3 -I -u "$1/scripts/power_check.py" status
python3 "$1/scripts/check-controller.py"
STATUS
            exit "$status"
        elif ((status)); then
            exit "$status"
        elif [[ $1 == install || $1 == mqtt ]]; then
            # Record the public status only. Never capture sudo prompts or credentials.
            umask 077
            report=$(mktemp ./unoq-report.XXXXXX)
            echo "Saving controller check to $report"
            board_shell -T "python3 $tmp/scripts/check-controller.py" </dev/null | tee "$report"
            if [[ $1 == install ]]; then
                # Collect evidence from the preceding boot even after a manual reset.
                board_shell -T 'bash -s' >> "$report" 2>&1 <<'LOGS' || true
echo 'Previous boot Bluetooth diagnostics'
timeout -k 1 5 journalctl -b -1 -u bluetooth -u unoq-eq -n 20 --no-pager
timeout -k 1 5 journalctl -k -b -1 --no-pager -n 20 --grep='[Bb]luetooth|hci[0-9]|blocked for more than'
LOGS
            fi
        fi
        ;;
    *)
        echo "Usage: bash scripts/board.sh settings|diagnose-update|update|audio|undo-audio|install|matrix [host]|matrix-status|phone-check|bluetooth-health|recover-bluetooth|mqtt|rename|soundcheck|audio-owner|fix-audio|undo-handoff|reboot-check|power-check" >&2
        exit 2
        ;;
esac

# The updater may restart the board. Never restart it in the middle of an update.
if timeout -k 1 5 adb -s "$serial" get-state >/dev/null 2>&1; then
    bash scripts/check-usb.sh
else
    echo 'After the board finishes restarting, run bash scripts/check-usb.sh'
fi
