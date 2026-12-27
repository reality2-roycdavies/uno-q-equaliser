#!/usr/bin/env python3
"""Verify the headless EQ after boot. Exercise only an idle, flat trial graph."""

import json
import os
import re
import subprocess
import sys
import time

BANDS = ("sub_cut", "bass_shelf", "low_mid", "mid", "treble")
FLAT = dict.fromkeys(BANDS, 0.0)
CUT = dict(zip(BANDS, (-0.5, -1.0, -1.5, -2.0, -2.5)))


def run(*args):
    return subprocess.check_output(args, text=True, timeout=5).strip()


def nodes():
    graph = json.loads(run("pw-dump"))
    return {
        obj["info"]["props"]["node.name"]: (str(obj["id"]), obj["info"]["state"])
        for obj in graph
        if obj["type"] == "PipeWire:Interface:Node"
        and obj["info"]["props"].get("node.name") in ("unoq_eq.input", "unoq_eq.output")
    }


def gains(node):
    props = run("pw-cli", "enum-params", node, "Props")
    values = {}
    for name, value in re.findall(r'String "([a-z_]+):Gain"\s+Float (\S+)', props):
        if name in BANDS:
            values.setdefault(name, set()).add(float(value))
    if values.keys() != FLAT.keys() or any(len(v) != 1 for v in values.values()):
        raise RuntimeError(f"Missing or inconsistent gain values: {values}")
    return {key: next(iter(vals)) for key, vals in values.items()}


def apply(node, curve):
    params = " ".join(f'"{key}:Gain" {value:.1f}' for key, value in curve.items())
    run("pw-cli", "set-param", node, "Props", "{ params = [ " + params + " ] }")
    for _ in range(10):
        observed = gains(node)
        if observed == curve:
            return
        time.sleep(0.1)
    raise RuntimeError(f"Gain check failed: expected {curve}, got {observed}")


def main():
    runtime = f"/run/user/{os.getuid()}"
    os.environ.update(XDG_RUNTIME_DIR=runtime, DBUS_SESSION_BUS_ADDRESS=f"unix:path={runtime}/bus")
    if run("loginctl", "show-user", str(os.getuid()), "-p", "Linger", "--value") != "yes":
        raise RuntimeError("User lingering is off")
    # Check before pw-dump can trigger socket activation.
    for service in ("pipewire", "wireplumber"):
        run("systemctl", "--user", "is-active", "--quiet", service)
    graph = nodes()
    node, state = graph["unoq_eq.input"]
    _, output_state = graph["unoq_eq.output"]
    current = gains(node)
    print("Audio services and both EQ nodes started. Gains:", current, flush=True)
    if current != FLAT or not {state, output_state} <= {"idle", "suspended"}:
        print("Skipping temporary cuts because the graph is active or has a saved curve.")
        return
    try:
        apply(node, CUT)
    finally:
        if nodes().get("unoq_eq.input", (None,))[0] != node:
            raise RuntimeError("EQ node changed during test. Inspect gains before playback.")
        apply(node, FLAT)
        print("Restored and verified flat gains.")
    print("All five gain controls passed the write and readback test.")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Audio check failed: {error}")
