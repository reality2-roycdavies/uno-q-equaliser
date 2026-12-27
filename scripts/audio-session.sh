#!/usr/bin/env bash
# On-board audio trial. No changes to LightDM, BlueZ or system-wide routing.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(id -un) == arduino ]] || { echo 'Expected the arduino user.' >&2; exit 1; }
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
state="$HOME/.local/state/unoq-eq/trial"
configs=(pipewire/10-unoq-eq.conf wireplumber/51-unoq-eq.conf)
userctl() { systemctl --user "$@"; }

destination() {
    local service=${1%%/*}
    echo "$HOME/.config/$service/$service.conf.d/${1##*/}"
}

if [[ ${1:-} == undo-audio ]]; then
    configs+=(wireplumber/60-unoq-listen.conf)
    [[ -d $state ]] || { echo 'No trial to remove.'; exit 0; }
    for src in "${configs[@]}"; do
        file=$(destination "$src")
        marker="$state/${src##*/}"
        [[ -e $marker ]] || continue
        if [[ -e $file ]] && ! cmp -s "$marker" "$file"; then
            echo "Preserving edited file $file. Review it before retrying." >&2
            exit 1
        fi
        rm -f -- "$file" "$marker"
    done
    for unit in wireplumber.service pipewire.socket pipewire.service; do
        if [[ -f $state/$unit ]]; then
            userctl disable "$unit"
            rm "$state/$unit"
        fi
    done
    if [[ -S $XDG_RUNTIME_DIR/bus ]]; then
        userctl restart pipewire.service wireplumber.service
    fi
    if [[ -f $state/linger ]]; then
        sudo loginctl disable-linger arduino
        rm "$state/linger"
    fi
    rmdir "$state"
    exit 0
fi

[[ ${1:-} == audio ]] || exit 2
version=$(dpkg-query -W -f='${Version}' wireplumber)
[[ $version == 0.5.* ]] || { echo "Review WirePlumber $version before installing." >&2; exit 1; }
mkdir -p "$state"
for src in "${configs[@]}"; do
    file=$(destination "$src")
    if [[ -L $file ]] || { [[ -e $file ]] && ! cmp -s "$src" "$file"; }; then
        echo "Leaving existing file $file untouched." >&2
        exit 1
    fi
done
if [[ $(loginctl show-user arduino -p Linger --value 2>/dev/null || true) != yes && ! -e /var/lib/systemd/linger/arduino ]]; then
    sudo loginctl enable-linger arduino
    touch "$state/linger"
fi
for ((i=0; i<50; i++)); do
    [[ -S $XDG_RUNTIME_DIR/bus ]] && break
    sleep 0.2
done
[[ -S $XDG_RUNTIME_DIR/bus ]] || { echo 'User bus unavailable.' >&2; exit 1; }
for src in "${configs[@]}"; do
    file=$(destination "$src")
    if [[ ! -e $file ]]; then
        install -Dm644 "$src" "$file"
        cp "$src" "$state/"
    fi
done
for unit in pipewire.service pipewire.socket wireplumber.service; do
    if [[ $(userctl is-enabled "$unit" || true) == disabled ]]; then
        userctl enable "$unit"
        touch "$state/$unit"
    fi
done
userctl restart pipewire.service wireplumber.service
for ((i=0; i<20; i++)); do
    if pw-dump | python3 -c '
import json, sys
names = {obj.get("info", {}).get("props", {}).get("node.name") for obj in json.load(sys.stdin)}
sys.exit(not {"unoq_eq.input", "unoq_eq.output"} <= names)
'; then
        echo "Both EQ nodes are present in the arduino session."
        exit 0
    fi
    sleep 0.5
done
echo 'EQ nodes missing. To roll back, run bash scripts/board.sh undo-audio on the host.' >&2
journalctl --user -u pipewire -u wireplumber -n 25 --no-pager
exit 1
