#!/usr/bin/env bash
# Run on the board via USB only. Manage just this project's NetworkManager profile.
set -euo pipefail
umask 077
input=$1
dir=/etc/NetworkManager/system-connections
file=$dir/unoq-eq-wifi.nmconnection
uuid=103ea2db-656f-4739-af19-80da35733982
[[ -s $input && ! -L $input && -f $input && -d $dir ]] || exit 1
command -v nmcli >/dev/null
if [[ -e $file ]] && ! grep -qx "uuid=$uuid" "$file"; then
    echo 'An unrelated Wi-Fi profile occupies the requested filename. Stopping.' >&2
    exit 1
fi
stage=$(mktemp -d "$dir/.unoq-XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
install -m 600 -o root -g root "$input" "$stage/new"
rm -f -- "$input"
if [[ -f $file ]]; then cp -p "$file" "$stage/old"; fi
previous=$(nmcli -g GENERAL.CON-UUID device show wlan0)
mv -f "$stage/new" "$file"
if nmcli connection load "$file" >/dev/null 2>&1 &&
   nmcli --wait 40 connection up uuid "$uuid" ifname wlan0 >/dev/null 2>&1; then
    echo 'Wi-Fi connected. NetworkManager will reconnect at boot.'
    exit 0
fi
echo 'Wi-Fi activation failed. Restoring the previous configuration.' >&2
if [[ -f $stage/old ]]; then
    mv -f "$stage/old" "$file"
    nmcli connection load "$file" >/dev/null
else
    rm -f "$file"
    nmcli connection reload >/dev/null
fi
if [[ $previous =~ ^[0-9a-fA-F-]{36}$ ]]; then
    nmcli --wait 30 connection up uuid "$previous" ifname wlan0 >/dev/null 2>&1 ||
        echo 'Could not reactivate the previous connection. Check Wi-Fi over USB.' >&2
fi
exit 1
