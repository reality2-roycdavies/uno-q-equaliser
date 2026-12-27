#!/usr/bin/env bash
# Run as arduino after scripts/audio-session.sh. All code is installed root-owned.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(id -un) == arduino && $(id -u) == 1000 ]] || { echo 'Expected arduino UID 1000.'; exit 1; }
[[ -f $HOME/.config/pipewire/pipewire.conf.d/10-unoq-eq.conf ]] || {
    echo 'Run the audio trial first.'; exit 1
}
sudo -v
packages=(python3-dbus-next python3-fastapi python3-uvicorn python3-paho-mqtt python3-venv avahi-daemon avahi-utils polkitd)
if ! dpkg-query -W -f='${Status}\n' "${packages[@]}" 2>/dev/null | grep -cx 'install ok installed' | grep -qx "${#packages[@]}"; then
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends "${packages[@]}"
fi
base=/opt/unoq-eq
sudo install -d -m 0755 "$base/static/icons"
sudo install -m 0644 app.py controller.py equaliser.py mqtt_bridge.py bluetooth_audio.py routing.py chimes.py restart.py deploy/mdns.sh "$base/"
sudo install -m 0644 static/index.html static/manifest.webmanifest static/apple-touch-icon.png static/favicon.ico "$base/static/"
sudo install -m 0644 static/icons/equaliser.svg static/icons/*.png "$base/static/icons/"
sudo python3 -m venv --system-site-packages --without-pip "$base/venv"
"$base/venv/bin/python" -B -c 'import app, dbus_next.aio, uvicorn, paho.mqtt.client as mqtt; assert mqtt.CallbackAPIVersion.VERSION2'
if ! test -e /etc/default/unoq-eq; then
    # Respect listeners such as App Lab. Keep the selected port on subsequent runs.
    port=$(sudo python3 -I - <<'PY'
import socket
for port in [80,8080]:
    with socket.socket() as sock:
        try:
            sock.bind(("0.0.0.0", port))
        except OSError:
            continue
        print(port)
        break
else:
    raise SystemExit("Both 80 and 8080 are in use. Configure PORT in /etc/default/unoq-eq.")
PY
)
    sed "s/^PORT=.*/PORT=$port/" deploy/unoq-eq.env.example > "$PWD/controller.env"
    sudo install -m 0600 controller.env /etc/default/unoq-eq
    rm controller.env
fi
sudo python3 -I - <<'PY'
import os
from pathlib import Path
import secrets
path = Path("/etc/unoq-eq-restart-code")
if not path.exists():
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        print(f"{secrets.randbelow(100000000):08d}", file=f)
PY
sudo install -m 0644 deploy/unoq-eq{,-mdns,-reboot}.service /etc/systemd/system/
sudo install -m 0644 deploy/49-unoq-eq-reboot.rules /etc/polkit-1/rules.d/
sudo systemctl daemon-reload
sudo systemctl enable --now avahi-daemon.service
sudo systemctl enable unoq-eq.service unoq-eq-mdns.service
# Expose incoming A2DP as a source so it cannot play directly to the speaker.
conf="$HOME/.config/wireplumber/wireplumber.conf.d/60-unoq-listen.conf"
if [[ ! -e "$conf" ]]; then
    install -Dm644 wireplumber/60-unoq-listen.conf "$conf"
    install -Dm600 wireplumber/60-unoq-listen.conf "$HOME/.local/state/unoq-eq/trial/60-unoq-listen.conf"
    XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus \
        systemctl --user restart wireplumber.service
elif ! cmp -s wireplumber/60-unoq-listen.conf "$conf"; then
    echo "Review existing $conf before updating." >&2
    exit 1
fi
timeout -k 1 8 bash scripts/bluetooth-name.sh "$PWD/alias" || echo "Bluetooth name pending. Retry with bash scripts/board.sh rename on the computer." >&2
sudo systemctl restart unoq-eq.service unoq-eq-mdns.service
port=$(sudo awk -F= '/^PORT=[0-9]+$/{print $2}' /etc/default/unoq-eq)
if ! python3 scripts/check-controller.py "${port:-8080}"; then
    sudo journalctl -u unoq-eq.service -n 20 --no-pager
    exit 1
fi
# Display on the interactive terminal only, never in the diagnostic report.
printf 'Private web restart code (save this, do not share): '
sudo cat /etc/unoq-eq-restart-code
