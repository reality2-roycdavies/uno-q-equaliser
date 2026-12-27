#!/usr/bin/env bash
# Compare audio sessions without capturing audio. Only fix-audio and undo-handoff change settings.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
export LC_ALL=C
if id lightdm >/dev/null 2>&1; then
    echo "Reading the login screen's audio links needs the board's sudo password."
    sudo -v
fi
inspect_session() {
    local account=$1 dir
    echo
    echo "=== $account ==="
    if ! id "$account" >/dev/null 2>&1; then echo 'Account absent'; return; fi
    dir=/run/user/$(id -u "$account")
    local wrapper=()
    if [[ $account != "$(id -un)" ]]; then
        wrapper=(sudo -n -H -u "$account")
    fi
    wrapper+=(env "XDG_RUNTIME_DIR=$dir" "DBUS_SESSION_BUS_ADDRESS=unix:path=$dir/bus")
    if ! "${wrapper[@]}" test -S "$dir/pipewire-0"; then
        echo "No accessible PipeWire socket for $account"
        return
    fi
    "${wrapper[@]}" timeout 6 pw-dump | python3 -c '
import json, sys
graph = json.load(sys.stdin)
names = {}
for obj in graph:
    if obj["type"] not in ("PipeWire:Interface:Node", "PipeWire:Interface:Device"):
        continue
    info = obj["info"]
    props = info["props"]
    name = props.get("node.name") or props.get("device.name") or "?"
    names[obj["id"]] = name
    if name.startswith(("bluez", "unoq_eq")):
        print(obj["id"], name, props.get("media.class", ""), info.get("state", ""),
              props.get("api.bluez5.profile", ""), props.get("api.bluez5.codec", ""))
for obj in graph:
    if obj["type"] == "PipeWire:Interface:Link":
        info = obj["info"]
        a = names.get(info["output-node-id"], "?")
        b = names.get(info["input-node-id"], "?")
        if any(n.startswith(("bluez","unoq_eq")) for n in (a,b)):
            print(a, "->", b, info["state"])
' || echo "Could not read $account graph"
    "${wrapper[@]}" timeout 6 pw-link -iol || echo "Could not read $account ports"
}
{
    echo 'Connected Bluetooth devices'
    timeout 6 bluetoothctl devices Connected || true
    inspect_session arduino
    inspect_session lightdm
    echo
    echo '=== BlueZ audio transports ==='
    timeout 8 /opt/unoq-eq/venv/bin/python -I - <<'PY' || echo 'No BlueZ transport report'
from dbus_next import Message, BusType
from dbus_next.aio import MessageBus
import asyncio

async def show():
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    reply = await bus.call(Message(destination="org.bluez", path="/",
                                   interface="org.freedesktop.DBus.ObjectManager",
                                   member="GetManagedObjects"))
    count = 0
    for path, interfaces in reply.body[0].items():
        transport = interfaces.get("org.bluez.MediaTransport1")
        if transport:
            count += 1
            print(path, {key: transport[key].value for key in ("State","UUID","Codec") if key in transport})
    print("Audio transports:", count)
    bus.disconnect()

asyncio.run(show())
PY
} > owner-report.txt 2>&1
case ${1:-audio-owner} in
    fix-audio|undo-handoff)
        set +e
        python3 -u audio-handoff.py "$1" 2>&1 | tee -a owner-report.txt
        status=${PIPESTATUS[0]}
        set -e
        {
            echo '=== After the ownership check ==='
            inspect_session arduino
            inspect_session lightdm
        } >>owner-report.txt 2>&1
        exit "$status"
        ;;
esac
