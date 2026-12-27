#!/usr/bin/env bash
# Read-only. Exit 42 only when BlueZ fails two direct requests.
set -u
export LC_ALL=C
diagnostics() {
    date -Is
    timeout -k 1 4 systemctl show bluetooth -p ActiveState -p SubState -p MainPID -p Result
    ps -C bluetoothd -L -o pid,tid,stat,pcpu,wchan:28,comm
    ls -l /sys/class/bluetooth/
    timeout -k 1 4 rfkill list bluetooth
    for boot in 0 -1; do
        echo "Bluetooth logs (boot $boot)"
        timeout -k 1 6 journalctl -b "$boot" -n 22 --no-pager -u bluetooth -u unoq-eq
        timeout -k 1 6 journalctl -k -b "$boot" -n 22 --no-pager \
            --grep='[Bb]luetooth|hci[0-9]|[Qq][Cc][Aa]|[Ww][Cc][Nn][0-9]|rfkill|blocked for more than'
    done
}
responsive() {
    timeout -k 1 4 busctl --system --timeout=3s --auto-start=no call org.bluez / \
        org.freedesktop.DBus.ObjectManager GetManagedObjects >/dev/null
}
case ${1:-check} in
    check)
        diagnostics
        command -v busctl >/dev/null || exit 1
        if ! responsive; then
            sleep 2
            if ! responsive; then
                # A system-bus failure is not evidence that BlueZ needs restarting.
                timeout -k 1 4 busctl --system --timeout=3s call org.freedesktop.DBus \
                    /org/freedesktop/DBus org.freedesktop.DBus GetId >/dev/null || exit 1
                echo 'BlueZ did not answer either probe. The system bus responded.'
                exit 42
            fi
        fi
        ;;
    wait)
        deadline=$((SECONDS + 110))
        echo 'Waiting for Bluetooth to come back. This can take up to two minutes.'
        until timeout -k 1 4 systemctl is-active --quiet bluetooth && responsive; do
            if (( SECONDS >= deadline )); then
                diagnostics
                echo 'Bluetooth did not recover. Check the kernel log above.'
                exit 1
            fi
            sleep 3
        done
        ;;
    *) exit 2 ;;
esac
echo 'BlueZ answered the device query.'
timeout -k 1 5 bluetoothctl show
