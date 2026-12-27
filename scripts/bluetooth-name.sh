#!/usr/bin/env bash
# Run on the UNO Q. BlueZ saves the adapter alias separately from the hostname.
set -euo pipefail
export LC_ALL=C
IFS= read -r alias_name < "${1:?Missing Bluetooth alias file}"
[[ -n $alias_name ]] || exit 1
read_alias() {
    bluetoothctl show | sed -n 's/^[[:space:]]*Alias: //p'
}
current=$(read_alias)
[[ -n $current ]] || { echo 'Bluetooth controller unavailable.' >&2; exit 1; }
if [[ $current != "$alias_name" ]]; then
    bluetoothctl system-alias "$alias_name"
fi
for attempt in {1..10}; do
    if [[ $(read_alias) == "$alias_name" ]]; then
        echo "Verified Bluetooth alias: $alias_name"
        exit 0
    fi
    sleep 0.3
done
echo "BlueZ did not confirm the requested alias." >&2
exit 1
