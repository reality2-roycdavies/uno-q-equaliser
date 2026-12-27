"""Release the EQ devices from the LightDM greeter only if it has their audio nodes."""
import json
from pathlib import Path
import subprocess
import sys
import time

CONF = """# Managed by UNO Q Bluetooth EQ. Leave the greeter's other audio devices alone.
wireplumber.profiles = {
    main = {
        monitor.bluez = disabled
    }
}
"""
NAME = "91-unoq-eq-greeter.conf"


def run(*args, **kwargs):
    return subprocess.check_output(args, timeout=20, text=True, **kwargs).strip()


def lightdm(*args, **kwargs):
    uid = run("id", "-u", "lightdm")
    return run("sudo", "-n", "-H", "-u", "lightdm", "env",
               f"XDG_RUNTIME_DIR=/run/user/{uid}", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus",
               *args, cwd="/", **kwargs)


def audio_matches(graph, selected):
    """Match the controller's saved endpoints, never unrelated login-screen devices."""
    devices = {str(o["id"]): o["info"]["props"] for o in graph
               if o.get("type") == "PipeWire:Interface:Device"}
    found = set()
    for obj in graph:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = obj["info"]["props"]
        name = props.get("node.name", "")
        device = devices.get(str(props.get("device.id")), {})
        for role, prefix in (("phone","bluez_input."), ("speaker","bluez_output.")):
            address = selected.get(role)
            if not address or not name.startswith(prefix):
                continue
            if any(address.replace(":", "_").upper() in str(p.get(key, "")).replace(":", "_").upper()
                   for p in (props, device) for key in
                   ("api.bluez5.address", "api.bluez5.path", "node.name", "device.name")):
                found.add(role)
    return found


def greeter_file(action):
    # The greeter creates its own file. Never write into its home as root.
    return lightdm("python3", "-I", "-c", """
from pathlib import Path
import sys
path = Path.home() / '.config/wireplumber/wireplumber.conf.d' / sys.argv[1]
content = sys.stdin.read()
if path.is_symlink() or (path.exists() and path.read_text() != content):
    raise SystemExit(f'Refusing to change an existing configuration: {path}')
if sys.argv[2] == 'remove':
    path.unlink(missing_ok=True)
elif not path.exists():
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x') as f:
        f.write(content)
    print('created')
""", NAME, action, input=CONF)


def restart_greeter_audio():
    lightdm("systemctl", "--user", "restart", "wireplumber.service")
    time.sleep(2)
    lightdm("systemctl", "--user", "is-active", "wireplumber.service")


def handoff():
    selected = json.loads(Path("/var/lib/unoq-eq/bluetooth.json").read_text())
    matches = audio_matches(json.loads(lightdm("pw-dump")), selected)
    if not matches:
        print("No selected Bluetooth audio node in LightDM. Nothing changed.")
        return
    print("LightDM owns the following audio endpoints:", ", ".join(sorted(matches)))
    created = greeter_file("install") == "created"
    try:
        restart_greeter_audio()
        if audio_matches(json.loads(lightdm("pw-dump")), selected):
            raise RuntimeError("The greeter still holds a selected Bluetooth audio node.")
    except Exception:
        if created:
            greeter_file("remove")
            restart_greeter_audio()
        raise
    print("Released the selected nodes from LightDM. Reconnecting the audio session.")
    run("env", "XDG_RUNTIME_DIR=/run/user/1000", "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus",
        "systemctl", "--user", "restart", "wireplumber.service")
    print("Reconnect the phone to the equaliser if needed, then resume playback at low volume.")
    print("Waiting up to 45 seconds for the web app to report Playing.")
    from urllib.request import urlopen
    for _ in range(45):
        for port in (80, 8080):
            try:
                with urlopen(f"http://127.0.0.1:{port}/api/bluetooth", timeout=2) as response:
                    state = json.load(response)
                if state["route"] == "Playing":
                    print("Confirmed active stereo links through the EQ.")
                    return
                break
            except (OSError, ValueError, KeyError, TypeError):
                continue
        time.sleep(1)
    print("Playback was not confirmed. Inspect the updated session report.")


if __name__ == "__main__":
    if sys.argv[1] == "undo-handoff":
        greeter_file("remove")
        restart_greeter_audio()
        print("Removed the EQ override for the login screen.")
    elif sys.argv[1] == "fix-audio":
        handoff()
