#!/usr/bin/env bash
# Run on the board as arduino, via board.sh. No package or firmware upgrades.
set -uo pipefail
export LC_ALL=C
echo "Board UTC: $(date -u -Is)"
timedatectl show -p NTPSynchronized -p NTP 2>/dev/null || true
df -h / /tmp "$HOME"
echo "Arduino temporary directory: ${TMPDIR:-/tmp}"
trial=$(mktemp -d "${TMPDIR:-/tmp}/unoq-index.XXXXXXXX") || exit 1
rmdir "$trial" || exit 1
if command -v nmcli >/dev/null; then
    nmcli -f DEVICE,TYPE,STATE device status
fi
if command -v ip >/dev/null; then
    routes=$(ip -brief link show up)
    echo "$routes" | awk '{print "Link up:",$1}'
    if [[ -z $(ip -4 route show default) && -z $(ip -6 route show default) ]]; then
        echo "No default route on the UNO Q. Connect it to Wi-Fi before retrying."
        exit 1
    fi
fi

echo 'Checking DNS on the board'
for host in downloads.arduino.cc deb.debian.org; do
    if timeout 10 getent ahosts "$host" >/dev/null; then
        echo "$host resolved"
    else
        echo "$host failed to resolve"
    fi
done
echo 'Checking HTTPS and the system clock against Arduino downloads'
if command -v curl >/dev/null; then
    curl --silent --show-error --location --fail --max-time 20 --output /dev/null \
        --write-out 'Arduino package index HTTP status %{http_code}\n' \
        https://downloads.arduino.cc/packages/package_index.tar.bz2
fi
if [[ -d $HOME/.arduino15 && ! -w $HOME/.arduino15 ]]; then
    echo "The arduino user cannot write its Arduino CLI data directory."
    exit 1
fi

# Run the two index refreshes directly so they show individual download errors.
failed=0
for kind in core lib; do
    echo "Refreshing the Arduino $kind index"
    timeout 120 arduino-cli "$kind" update-index --no-color
    status=$?
    if ((status)); then
        echo "$kind index refresh failed (exit $status)"
        failed=1
    fi
done
if ((failed == 0)); then
    echo 'Both Arduino CLI indexes refreshed. The system update is still pending.'
fi
exit "$failed"
