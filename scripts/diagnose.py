#!/usr/bin/env python3
"""Inspect the UNO Q audio session as its normal user. No configuration changes."""

import json
import os
from pathlib import Path
import subprocess


def probe(*command, capture=False):
    print("\n$", *command, flush=True)
    try:
        result = subprocess.run(command, timeout=8, text=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE if capture else None)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(exc)
        return None
    if result.returncode:
        print(f"Exit code {result.returncode}")
        return None
    return result.stdout


def inspect_graph():
    raw = probe("pw-dump", capture=True)
    if not raw:
        return
    try:
        objects = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"Invalid pw-dump output: {exc}")
        return
    eq_ids = []
    for obj in objects:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = obj["info"]["props"]
        name = props.get("node.name", "")
        print(obj["id"], name, props.get("media.class", ""), obj["info"].get("state", ""))
        if name in ("unoq_eq.input", "unoq_eq.output"):
            eq_ids.append(obj["id"])
    if not eq_ids:
        print("No UNO Q EQ nodes found. Expected before installing the filter.")
    for node_id in eq_ids:
        probe("pw-cli", "enum-params", str(node_id), "Props")


def main():
    print("Run as the audio user. Redact device addresses and names before sharing.")
    if os.geteuid() == 0:
        raise SystemExit("Run without sudo to inspect the correct PipeWire session.")
    print(Path("/etc/os-release").read_text().strip())
    probe("uname", "-rm")
    probe("uptime", "-s")
    probe("dpkg", "--audit")
    if Path("/run/reboot-required").exists():
        print("System has requested a reboot.")
    probe("id")
    probe("dpkg-query", "-W", "pipewire", "pipewire-bin", "wireplumber",
          "libspa-0.2-bluetooth", "bluez", "avahi-daemon")
    probe("loginctl", "show-user", str(os.getuid()), "-p", "Linger", "-p", "State")
    probe("ps", "-C", "pipewire,wireplumber,bluetoothd", "-o", "user,pid,comm")
    probe("systemctl", "is-active", "bluetooth", "avahi-daemon", "lightdm")
    for action in ("is-enabled", "is-active"):
        probe("systemctl", "--user", action, "pipewire", "wireplumber")
        probe("systemctl", action, "unoq-eq", "unoq-eq-mdns")
    probe("avahi-resolve-host-name", "-4", "unoq-eq.local")
    probe("systemctl", "is-active", "ssh")
    probe("systemctl", "is-active", "NetworkManager")
    probe("nmcli", "radio", "wifi")
    probe("nmcli", "-f", "DEVICE,TYPE,STATE", "device", "status")
    probe("nmcli", "-f", "GENERAL.STATE,GENERAL.REASON,IP4.ADDRESS", "device", "show", "wlan0")
    probe("nmcli", "-f", "TYPE,AUTOCONNECT,DEVICE", "connection", "show")
    probe("rfkill", "list", "wifi")
    probe("ip", "-brief", "address", "show", "scope", "global")
    probe("lsusb")
    probe("aplay", "-l")
    for path in sorted(Path("/proc/asound").glob("card*/stream*")):
        print(f"\n{path}\n{path.read_text()}")
    probe("bluetoothctl", "list")
    probe("bluetoothctl", "show")
    probe("wpctl", "status")
    inspect_graph()
    probe("pw-link", "-iol")


if __name__ == "__main__":
    main()
