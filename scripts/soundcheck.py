"""Inspect the live Bluetooth path while the listener toggles bypass. No recording."""
import json
import os
import re
import subprocess
import time
from urllib.request import urlopen

INPUT = "unoq_eq.input"
OUTPUT = "unoq_eq.output"


def run(*args):
    return subprocess.check_output(args, timeout=4, text=True)


def api(port, path):
    with urlopen(f"http://127.0.0.1:{port}/api/{path}", timeout=3) as response:
        return json.load(response)


def inspect(graph):
    def objects(kind):
        return {int(o["id"]): o["info"] for o in graph
                if o.get("type") == "PipeWire:Interface:" + kind}

    nodes, ports = objects("Node"), objects("Port")
    names = {n: info["props"].get("node.name", str(n)) for n, info in nodes.items()}
    eq = next((i for i, name in names.items() if name == INPUT), None)
    details = []
    for n, name in names.items():
        if name.startswith(("bluez_", "unoq_eq.")):
            details.append(f'{n} {name} {nodes[n].get("state")}')
    paths = {"in": [], "out": []}
    direct = False
    for link in objects("Link").values():
        src = names.get(link["output-node-id"], "?")
        dest = names.get(link["input-node-id"], "?")
        left = ports.get(link["output-port-id"], {}).get("props", {}).get("audio.channel")
        right = ports.get(link["input-port-id"], {}).get("props", {}).get("audio.channel")
        state = link["state"]
        details.append(f"{src} {left} -> {dest} {right} ({state})")
        if state != "active":
            continue
        if src.startswith("bluez_input.") and dest.startswith("bluez_output."):
            direct = True
        if src.startswith("bluez_input.") and dest == INPUT:
            paths["in"].append((src, left, right))
        if src == OUTPUT and dest.startswith("bluez_output."):
            paths["out"].append((dest, left, right))

    def stereo(pairs):
        return (len(pairs) == 2 and len({p[0] for p in pairs}) == 1 and
                {(l, r) for _, l, r in pairs} == {("FL", "FL"), ("FR", "FR")})

    if direct:
        verdict = "Direct Bluetooth route detected outside the EQ"
    elif not stereo(paths["in"]):
        verdict = "No confirmed stereo Bluetooth stream into the EQ"
    elif not stereo(paths["out"]):
        verdict = "No confirmed stereo route from the EQ to the Bluetooth speaker"
    else:
        verdict = "Active stereo links through the EQ"
    return eq, verdict, details


def observe(port):
    state = api(port, "eq")
    radio = api(port, "bluetooth")
    graph = json.loads(run("pw-dump"))
    node, verdict, details = inspect(graph)
    print("Bluetooth:", radio["route"], radio.get("error", ""))
    for role in ("phone", "speaker"):
        d = radio.get(role)
        print(role, "not selected" if not d else
              (d["name"] + (" connected" if d["connected"] else " disconnected")))
    print(verdict)
    print(*details, sep="\n")
    if node is None:
        return
    props = run("pw-cli", "enum-params", str(node), "Props")
    gains = re.findall(r'String "([a-z_]+):Gain"\s+Float (\S+)', props)
    actual = {}
    for key, value in gains:
        actual.setdefault(key, set()).add(float(value))
    expected = {k: {0.0 if state["bypass"] else v} for k, v in state["bands"].items()}
    print("Bypass:", state["bypass"], "Saved:", state["bands"])
    print("PipeWire dB:", {k: sorted(v) for k, v in actual.items()})
    print("Controls match" if actual == expected else "Control readback differs from the app")


def main():
    os.environ["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    for port in (80, 8080):
        try:
            if "bypass" in api(port, "eq"):
                break
        except (OSError, ValueError):
            pass
    else:
        raise SystemExit("EQ API unavailable on ports 80 and 8080.")
    print("Keep music playing. Switch Bypass once, wait 3 seconds, then switch it back.")
    previous = None
    start = time.monotonic()
    changes = 0
    while time.monotonic() - start < 25:
        bypass = api(port, "eq")["bypass"]
        if bypass != previous:
            if previous is not None:
                changes += 1
            time.sleep(.4)
            print(f"\nAfter {time.monotonic()-start:.1f} seconds")
            observe(port)
            previous = bypass
            if changes >= 2:
                break
        time.sleep(.45)
    if changes < 2:
        print("Did not observe two bypass changes. Check the switch position.")
    print("\nFinal ports and links:")
    print(run("pw-link", "-iol"))


if __name__ == "__main__":
    main()
