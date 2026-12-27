"""Smoke test the live controller without changing its saved settings."""
import json
import subprocess
import sys
import time
from urllib.request import urlopen

if len(sys.argv) > 1:
    port = int(sys.argv[1])
else:
    # On a repeat check, identify our service by its controls endpoint.
    for port in (80, 8080):
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/controls", timeout=2) as response:
                if json.load(response)["bands"]["bass_shelf"] == 90:
                    break
        except (OSError, ValueError, KeyError, TypeError):
            continue
    else:
        sys.exit("Could not locate the controller on port 80 or 8080.")
base = f"http://127.0.0.1:{port}"
for _ in range(25):
    try:
        with urlopen(base + "/api/eq", timeout=3) as response:
            state = json.load(response)
        if state["pipewire"]["applied"]:
            break
    except OSError:
        pass
    time.sleep(1)
else:
    sys.exit("Controller or EQ filter did not become ready.")
with urlopen(base, timeout=3) as response:
    page = response.read()
    if b"Bluetooth equaliser" not in page:
        sys.exit("Unexpected page returned")
    if len(sys.argv) > 1 and (b'Accept connection?' not in page or b'id="forgetDialog"' not in page):
        sys.exit("The updated Bluetooth pairing page is missing.")
if b'/manifest.webmanifest' in page:
    with urlopen(base + "/manifest.webmanifest", timeout=3) as response:
        if response.headers.get_content_type() != "application/manifest+json":
            sys.exit("Incorrect web app manifest type.")
        manifest = json.load(response)
    assets = ["/apple-touch-icon.png", "/favicon.ico", "/icons/equaliser.svg"]
    assets.extend(icon["src"] for icon in manifest["icons"])
    for path in assets:
        with urlopen(base + path, timeout=3) as response:
            if response.headers.get_content_maintype() != "image" or not response.read():
                sys.exit("Invalid launcher icon: " + path)
    print("Web app ready:", manifest["short_name"], manifest["display"], "and", len(assets), "icons")
elif len(sys.argv) > 1:
    sys.exit("Updated web app missing from the installed page.")
with urlopen(base + "/api/controls", timeout=3) as response:
    if len(json.load(response)["bands"]) != 5:
        sys.exit("Expected five controls.")
print("Controller ready", json.dumps(state))
for _ in range(10):
    with urlopen(base + "/api/bluetooth", timeout=3) as response:
        radio = json.load(response)
    if radio["ready"]:
        break
    time.sleep(1)
print("Bluetooth:", radio["name"], "ready:", radio["ready"], "route:", radio["route"])
if ("paired" in radio and all("role" in d and "trusted" in d for d in radio["paired"])
        and b'id="forgetDialog"' in page and b"btAction('reconnect'" in page
        and b"prompt.already_paired" in page):
    print("Pairing approval, Use, Reconnect and Forget installed. Paired devices:", len(radio["paired"]))
elif len(sys.argv) > 1:
    sys.exit("The updated Bluetooth controller is missing.")
if not radio["ready"]:
    print("Check the Bluetooth service and controller journal before pairing.")
ip = subprocess.check_output(["ip","-4","-o","addr","show","dev","wlan0"], text=True).split()
for host in ([ip[3].split("/")[0]] if ip else []) + ["unoq-eq.local"]:
    print("Open http://" + host + ("" if port == 80 else f":{port}") + "/")
