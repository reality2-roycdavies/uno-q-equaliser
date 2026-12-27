"""Interactive UNO Q broker setup. Run on the board through board.sh mqtt."""

import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import urlopen
import warnings

CONFIG = Path("/etc/default/unoq-eq")
KEYS = ("MQTT_HOST", "MQTT_PORT", "MQTT_USER", "MQTT_PASS")


def settings(original, host, port, user, password):
    lines = [line for line in original.splitlines()
             if line.partition("=")[0].strip() not in KEYS]
    for key, value in zip(KEYS, (host, str(port), user, password)):
        if any(ord(c) < 32 for c in value):
            raise ValueError("Settings must be single lines without control characters.")
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'{key}="{escaped}"')
    return "\n".join(lines) + "\n"


def preflight(host, port, user, password):
    import paho.mqtt.client as mqtt

    result = []
    done = threading.Event()

    def connected(client, userdata, flags, reason, properties):
        result.append(reason)
        done.set()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if user:
        client.username_pw_set(user, password)
    client.on_connect = connected
    client.connect_async(host, port, keepalive=30)
    client.loop_start()
    try:
        if not done.wait(12):
            raise RuntimeError("No broker response. Check the hostname, port and Wi-Fi.")
        if result[0] != 0:
            raise RuntimeError(f"Broker refused the connection ({result[0]}).")
    finally:
        client.disconnect()
        client.loop_stop()


def write_config(path, text):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def restart():
    subprocess.run(["systemctl", "restart", "unoq-eq.service"], check=True, timeout=45)


def verify(port):
    for _ in range(20):
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/eq", timeout=2) as response:
                if json.load(response)["mqtt"] == "online":
                    return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    raise RuntimeError("The EQ controller could not confirm an MQTT connection.")


def configure(path, host, port, user, password):
    original = path.read_text()
    http = next((int(line[5:]) for line in original.splitlines() if line.startswith("PORT=")), 8080)
    updated = settings(original, host, port, user, password)
    print("Testing the broker connection before saving…")
    preflight(host, port, user, password)
    write_config(path, updated)
    try:
        restart()
        verify(http)
    except BaseException:
        print("Restoring the previous configuration.")
        write_config(path, original)
        restart()
        raise


def main():
    if not sys.stdin.isatty():
        sys.exit("Run interactively in a terminal.")
    print("Use a trusted local MQTT broker. This connection uses plain MQTT without TLS.")
    host = input("Broker IP or hostname (blank cancels): ").strip()
    if not host:
        sys.exit("Cancelled. Settings unchanged.")
    if "/" in host or "@" in host or any(c.isspace() for c in host):
        sys.exit("Use just the broker hostname or IP address.")
    port = int(input("Broker port [1883]: ").strip() or "1883")
    if not 1 <= port <= 65535 or port == 8883:
        sys.exit("Enter the port for plain MQTT. TLS is not configured.")
    user = input("MQTT username (blank for anonymous): ").strip()
    warnings.simplefilter("error", getpass.GetPassWarning)
    password = getpass.getpass("MQTT password: ") if user else ""
    configure(CONFIG, host, port, user, password)
    print("MQTT connected. Look for UNO Q Bluetooth EQ in Home Assistant.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, getpass.GetPassWarning) as exc:
        sys.exit(f"MQTT setup failed: {exc}")
