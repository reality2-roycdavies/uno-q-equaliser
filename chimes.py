"""Short, quiet connection cues, sent through the existing EQ sink."""
from array import array
import json
import logging
from math import exp, pi, sin
import subprocess

from equaliser import SINK_NAME

RATE = 48000
LOG = logging.getLogger("unoq.chimes")


def sound(speaker, phone):
    # Give a previously idle Bluetooth transport time to wake before the attack.
    samples = array("h", [0]) * (RATE // 5)

    def ping(hz, duration):
        count = int(duration * RATE)
        for i in range(count):
            t = i / RATE
            envelope = min(1, t / .009, (count - i) / (.025 * RATE)) * exp(-2.8 * i / count)
            samples.append(round(1800 * envelope * sin(2 * pi * hz * t)))

    if speaker:
        ping(610, .28)
        samples.extend([0] * (RATE // 7))
    if phone:
        ping(970, .105)
        samples.extend([0] * (RATE // 16))
        ping(970, .105)
    samples.extend([0] * (RATE // 12))
    return samples.tobytes()


def play(speaker, phone):
    props = {"node.name": "unoq_eq.chime", "node.dont-fallback": True, "node.dont-reconnect": True}
    try:
        subprocess.run(["pw-play", "--raw", "--target", SINK_NAME, "--properties", json.dumps(props),
                        "--rate", str(RATE), "--channels", "1", "--format", "s16", "-"],
                       input=sound(speaker, phone), check=True, timeout=4)
    except (OSError, subprocess.SubprocessError) as exc:
        LOG.warning("Connection sound unavailable: %s", exc)


class Chimes:
    def __init__(self):
        self.speaker = self.phone = None

    def pending(self, speaker, phone, ready):
        # Remember an already announced phone across a speaker-only reconnect.
        if not phone:
            self.phone = None
        if not speaker:
            self.speaker = None
        if not speaker or not ready:
            return None
        cues = (speaker != self.speaker, bool(phone and phone != self.phone))
        self.speaker, self.phone = speaker, phone
        return cues if any(cues) else None
