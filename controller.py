"""Serialized EQ changes, durable settings, and PipeWire reconciliation."""

import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
from threading import RLock
import time

from equaliser import BANDS, MAX_DB, MIN_DB, PLAYBACK_NAME, PRESETS, SINK_NAME, STEP_DB

LOG = logging.getLogger("unoq")
# Bypass removes the S300 correction included in the Flat preset.
FLAT = dict.fromkeys(BANDS, 0.0)


def validate(change):
    if not isinstance(change, dict) or not change or change.keys() - {"bands", "bypass"}:
        raise ValueError("Specify bands, bypass or both")
    if "bypass" in change and type(change["bypass"]) is not bool:
        raise ValueError("Bypass must be true or false")
    if "bands" in change:
        bands = change["bands"]
        if not isinstance(bands, dict) or not bands or bands.keys() - BANDS.keys():
            raise ValueError("Expected one or more known bands")
        for key, value in bands.items():
            if (type(value) not in (float, int) or not MIN_DB <= value <= MAX_DB
                    or value % STEP_DB != 0):
                raise ValueError(f"{key} must be -12 to +6 dB in 0.5 dB steps")


def preset(name):
    if not isinstance(name, str) or name not in PRESETS:
        raise ValueError("Unknown preset")
    return {"bands": PRESETS[name]}


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        temporary = Path(f.name)
        try:
            json.dump(data, f, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def load(path, boot):
    default = {"bands": PRESETS["Flat"].copy(), "bypass": False, "boot_id": boot}
    try:
        raw = json.loads(path.read_text())
        data = {"bands": raw["bands"], "bypass": raw["bypass"]}
        validate(data)
        if data["bands"].keys() != BANDS.keys():
            raise ValueError("Incomplete curve")
    except FileNotFoundError:
        return default
    except (ValueError, TypeError, KeyError):
        backup = path.with_suffix(f".corrupt-{time.time_ns()}")
        path.rename(backup)
        LOG.warning("Invalid settings preserved in %s", backup)
        return default
    return {**data, "boot_id": boot, "bypass": data["bypass"] and raw.get("boot_id") == boot}


def run(*args):
    return subprocess.check_output(args, text=True, timeout=3, stderr=subprocess.PIPE)


def read_gains(node):
    raw = run("pw-cli", "enum-params", str(node), "Props")
    result = {}
    for key, number in re.findall(r'String "([a-z_]+):Gain"\s+Float (\S+)', raw):
        if key in BANDS:
            value = float(number)
            if result.setdefault(key, value) != value:
                raise ValueError("Inconsistent gain readback")
    if result.keys() != BANDS.keys():
        raise ValueError("Missing filter controls")
    return result


class PipeWire:
    def __init__(self):
        self.status = {"node_id": None, "applied": False, "output": None}

    def apply(self, curve):
        status = {"node_id": None, "applied": False, "output": None}
        try:
            graph = json.loads(run("pw-dump"))
            nodes = {obj["id"]: obj["info"]["props"].get("node.name")
                     for obj in graph if obj["type"] == "PipeWire:Interface:Node"}
            for obj in graph:
                if obj["type"] == "PipeWire:Interface:Link":
                    link = obj["info"]
                    if (nodes.get(link.get("output-node-id")) == PLAYBACK_NAME
                            and link.get("state") in ("active", "paused")):
                        status["output"] = nodes.get(link.get("input-node-id"))
            matches = [i for i, name in nodes.items() if name == SINK_NAME]
            if len(matches) != 1:
                raise ValueError("Expected a single EQ sink")
            node = status["node_id"] = matches[0]
            if read_gains(node) != curve:
                params = " ".join(f'"{k}:Gain" {curve[k]:.1f}' for k in BANDS)
                run("pw-cli", "set-param", str(node), "Props", "{ params = [ " + params + " ] }")
                if read_gains(node) != curve:
                    raise ValueError("Gain readback mismatch")
            status["applied"] = True
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError) as exc:
            if self.status.get("applied") or "error" not in self.status:
                LOG.warning("PipeWire pending: %s", exc)
            status["error"] = "Waiting for the EQ filter"
        self.status = status


class Controller:
    def __init__(self, path, boot, audio):
        self.path, self.audio = Path(path), audio
        self.lock = RLock()
        self.data = load(self.path, boot)
        self.publish = lambda state: None
        self.mqtt = "disabled"
        self.reconcile()

    def reconcile(self):
        with self.lock:
            self.audio.apply(FLAT if self.data["bypass"] else self.data["bands"])

    def snapshot(self):
        with self.lock:
            bands = self.data["bands"].copy()
            name = next((key for key, curve in PRESETS.items() if curve == bands), None)
            return {"bands": bands, "preset": name, "bypass": self.data["bypass"],
                    "pipewire": self.audio.status.copy(), "mqtt": self.mqtt}

    def update(self, change):
        validate(change)
        with self.lock:
            next_data = {**self.data, **change,
                         "bands": {**self.data["bands"], **change.get("bands", {})}}
            if next_data == self.data:
                return self.snapshot()
            self.audio.apply(FLAT if next_data["bypass"] else next_data["bands"])
            try:
                save(self.path, next_data)
            except OSError:
                self.reconcile()
                raise
            self.data = next_data
            state = self.snapshot()
            self.publish(state)
            return state
