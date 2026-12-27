#!/usr/bin/env bash
# Run on the UNO Q. Compile with the board's own Zephyr core, then flash only the sketch.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(tr -d '\0' < /proc/device-tree/model) == 'Arduino UnoQ' && $(id -un) == arduino ]] || {
    echo "Expected the Arduino UnoQ and the arduino account."; exit 1
}
echo "This update replaces the STM32 LED sketch. Keep the UNO Q powered."
sudo -v
if ! python3 -I -c 'import numpy, msgpack' 2>/dev/null; then
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends python3-numpy python3-msgpack
fi
sudo systemctl enable --now arduino-router.service
# Router can start before its socket appears. Recent releases restrict it to
# arduino-router. Use that group for the LED service and its two probes only.
router=/var/run/arduino-router.sock
for i in {1..20}; do
    [[ -S $router ]] && break
    sleep .25
done
if [[ ! -S $router ]]; then
    echo "Arduino Router did not create $router. Stopping before flashing." >&2
    exit 1
fi
stat -c 'Router socket: %A %U:%G %n' "$router"
probe=(/usr/bin/python3 -I)
cp deploy/unoq-spectrum.service unoq-spectrum.service
if [[ $(stat -c %G "$router") == arduino-router ]]; then
    echo 'Using the arduino-router group for the spectrum service and checks.'
    sed -i '/^User=arduino$/a SupplementaryGroups=arduino-router' unoq-spectrum.service
    probe=(sudo systemd-run --quiet --pipe --wait --collect -p User=arduino
           -p SupplementaryGroups=arduino-router /usr/bin/python3 -I)
fi
if ! "${probe[@]}" -c 'import socket, sys
with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(3)
    s.connect(sys.argv[1])' "$router"; then
    echo "Could not connect to Arduino Router as the spectrum service. Stopping before flashing." >&2
    exit 1
fi
cores=$(arduino-cli core list)
if ! grep -qE '^arduino:zephyr[[:space:]]' <<< "$cores"; then
    arduino-cli core update-index
    arduino-cli core install arduino:zephyr
fi
libraries=$(arduino-cli lib list)
if ! grep -qE '^MsgPack[[:space:]]' <<< "$libraries"; then
    arduino-cli lib install MsgPack@0.4.2
fi
build="$PWD/build"
echo "Compiling the 13-column spectrum display on the UNO Q."
compile=(arduino-cli compile --fqbn arduino:zephyr:unoq --jobs 2 --build-path "$build" matrix/spectrum)
if ! "${compile[@]}" 2>&1 | tee compile.log; then
    if grep -Eq 'Arduino_RouterBridge.h: No such file|Please update the Arduino_RouterBridge' compile.log; then
        arduino-cli lib install Arduino_RouterBridge
        "${compile[@]}"
    else
        exit 1
    fi
fi
bash scripts/install-controller.sh
# Copy the HTTP port only. The spectrum service needs no broker credentials.
port=$(sudo awk -F= '/^PORT=[0-9]+$/{print $2}' /etc/default/unoq-eq)
printf 'PORT=%s\n' "${port:-8080}" > spectrum.env
sudo install -m 0644 spectrum.env /etc/default/unoq-spectrum
sudo install -m 0644 matrix/spectrum.py /opt/unoq-eq/spectrum.py
sudo install -m 0644 unoq-spectrum.service /etc/systemd/system/
sudo systemctl daemon-reload
if systemctl is-active --quiet unoq-spectrum; then
    sudo systemctl stop unoq-spectrum
fi
echo "Uploading the STM32 sketch. Leave power attached."
arduino-cli upload --fqbn arduino:zephyr:unoq --build-path "$build" matrix/spectrum
echo "Waiting for a left-to-right LED sweep."
for i in {1..15}; do
    sleep 2
    if "${probe[@]}" /opt/unoq-eq/spectrum.py --test; then
        sudo systemctl enable --now unoq-spectrum.service
        exit 0
    fi
done
echo "No reply from the LED sketch. Check arduino-router and the active sketch." >&2
exit 1
