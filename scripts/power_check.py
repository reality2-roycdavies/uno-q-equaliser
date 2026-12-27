"""Read the installed controller and its actual audio graph across a cold boot."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen

sys.path.insert(0, "/opt/unoq-eq")
from controller import FLAT, read_gains, run
from equaliser import PRESETS
from routing import connections


def api(port, endpoint):
    with urlopen(f"http://127.0.0.1:{port}/api/{endpoint}", timeout=3) as response:
        return json.load(response)


def controller_status():
    for port in (80, 8080):
        try:
            eq = api(port, "eq")
            if "pipewire" in eq:
                break
        except (OSError, ValueError):
            pass
    else:
        sys.exit("Controller unavailable. Leaving the board running.")
    return port, eq, api(port, "bluetooth")


def baseline(boot):
    port, eq, radio = controller_status()
    if not eq["bypass"] or eq["bands"] == FLAT:
        sys.exit("Select a non-flat curve and enable Bypass before testing. Board still running.")
    if not eq["pipewire"]["applied"] or read_gains(eq["pipewire"]["node_id"]) != FLAT:
        sys.exit("Could not verify bypass in PipeWire. Board still running.")
    if not radio["ready"] or not radio["speaker"] or not radio["phone"] or not radio["speaker"]["connected"]:
        sys.exit("Check the selected phone and connect the speaker before testing. Board still running.")
    print("Bypass verified. Saved dB:", eq["bands"], file=sys.stderr)
    return dict(boot=boot, port=port, bands=eq["bands"], bypass=eq["bypass"], alias=radio["name"],
                phone=radio["phone"]["address"], speaker=radio["speaker"]["address"])


def check_eq(eq, before):
    if eq["bypass"]:
        return "Bypass still enabled"
    if eq["bands"] != before["bands"]:
        return f'Saved curve changed: {eq["bands"]}'
    if not eq["pipewire"]["applied"]:
        return "Waiting for PipeWire"
    gains = read_gains(eq["pipewire"]["node_id"])
    if gains != before["bands"]:
        return f"Live gains differ: {gains}"
    return None


def inspect_startup(boot):
    """Inspect an already running board without triggering another power cycle."""
    print("Linux boot time (board clock):", run("uptime", "-s").strip())
    print("Uptime in seconds:", int(float(Path("/proc/uptime").read_text().split()[0])))
    print("Controller active since:", run("systemctl", "show", "unoq-eq.service",
                                          "-p", "ActiveEnterTimestamp", "--value").strip())
    _, eq, radio = controller_status()
    print("Preset:", eq["preset"] or "Custom", "Bypass:", eq["bypass"])
    print("Requested gains:", eq["bands"])
    state = Path("/var/lib/unoq-eq/state.json")
    expected = {"bands": PRESETS["Flat"]}
    if state.exists():
        saved = json.loads(state.read_text())
        expected = saved
        print("Settings saved before this boot:", saved.get("boot_id") != boot,
              "Bypass at last save:", saved["bypass"])
        print("Saved curve matches controller:", saved["bands"] == eq["bands"])
    issue = check_eq(eq, expected)
    print("EQ:", issue or "Active with all five gains verified in PipeWire")
    phone, speaker = radio["phone"], radio["speaker"]
    print("Bluetooth:", radio["name"], "Phone connected:", bool(phone and phone["connected"]),
          "Speaker connected:", bool(speaker and speaker["connected"]))
    print("Controller route:", radio["route"])
    print("Bluetooth operation:", radio["mode"], "Last error:", radio["error"])
    for role, selected in (("Source", phone), ("Speaker", speaker)):
        if not selected:
            continue
        print(role, "paired:", selected["paired"], "address:", selected["address"])
        try:
            details = run("bluetoothctl", "info", selected["address"])
            for line in details.splitlines():
                if line.strip().startswith(("Trusted:", "Blocked:", "Connected:", "ServicesResolved:", "UUID: Audio")):
                    print(line.strip())
        except (OSError, subprocess.SubprocessError) as exc:
            print("Bluetooth status unavailable:", exc)
    if phone and speaker:
        route, _ = connections(json.loads(run("pw-dump")), phone["address"], speaker["address"])
        print("Live stereo route:", route)


def verify(boot, before):
    if boot == before["boot"]:
        sys.exit("Boot ID did not change.")
    deadline = time.monotonic() + 120
    eq_seen = prompted = False
    previous = None
    while time.monotonic() < deadline:
        try:
            issue = check_eq(api(before["port"], "eq"), before)
            if not issue and not eq_seen:
                print("EQ started with bypass off. All five live gains match:", before["bands"])
                eq_seen = True
            radio = api(before["port"], "bluetooth")
            if not issue:
                if not radio["ready"] or radio["name"] != before["alias"]:
                    issue = "Waiting for Bluetooth alias " + before["alias"]
                elif any((radio[role] or {}).get("address") != before[role] for role in ("phone", "speaker")):
                    issue = "Bluetooth selections differ from the saved devices"
                elif not radio["speaker"]["connected"]:
                    issue = "Waiting for speaker reconnection"
                else:
                    if not prompted:
                        print("Speaker connected. Select", before["alias"], "on the phone if needed and resume music now.")
                        prompted = True
                        deadline = time.monotonic() + 90
                    issue = radio["route"]
                    if issue == "Playing" and radio["phone"]["connected"]:
                        issue, _ = connections(json.loads(run("pw-dump")), before["phone"], before["speaker"])
                        if issue == "Playing":
                            print("PASS: Active left and right channels from phone through EQ to the saved speaker.")
                            return
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
            issue = str(exc)
        if issue != previous:
            print(issue)
            previous = issue
        time.sleep(2)
    sys.exit("Power-cycle test incomplete. Last status: " + str(previous))


if __name__ == "__main__":
    os.environ["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if sys.argv[1] == "status":
        inspect_startup(boot)
    elif sys.argv[1] == "before":
        print(json.dumps(baseline(boot)))
    else:
        verify(boot, json.loads(base64.b64decode(sys.argv[1])))
