#!/usr/bin/env bash
# Publish a second name without changing the Arduino board name.
set -eu
[[ $(hostname -s) != unoq-eq ]] || exit 0
address() {
    ip -4 -o address show dev wlan0 scope global | awk -F'[ /]+' 'NR==1 {print $4}'
}
while true; do
    current=$(address)
    if [[ -z $current ]]; then sleep 5; continue; fi
    avahi-publish -a -R unoq-eq.local "$current" &
    pid=$!
    while kill -0 "$pid" 2>/dev/null && [[ $(address) == "$current" ]]; do sleep 10; done
    kill "$pid" 2>/dev/null || true
    wait "$pid" || true
    sleep 5
done
