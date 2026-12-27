"""Read only the playing speaker's monitor. Send 13 heights to the UNO Q MCU."""
import json
import os
import select
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

import msgpack
import numpy as np

RATE = 48000
WINDOW = 4096
HOP = 2048
FRAME_BYTES = HOP * 2 * 2  # stereo signed 16-bit PCM
PORT = int(os.environ.get("PORT", "80"))
ROUTER = "/var/run/arduino-router.sock"


class Spectrum:
    def __init__(self):
        self.audio = np.zeros((WINDOW, 2))
        self.window = np.hanning(WINDOW)[:, None]
        self.scale = 2 / (WINDOW * np.sum(self.window ** 2))
        # Log spacing. Use all bins in each band, omitting DC and ultrasonic noise.
        self.edges = np.searchsorted(np.fft.rfftfreq(WINDOW, 1 / RATE),
                                     np.geomspace(30, 16500, 14))
        self.levels = np.zeros(13)

    def frame(self, pcm):
        self.audio[:-HOP] = self.audio[HOP:]
        self.audio[-HOP:] = np.frombuffer(pcm, dtype="<i2").reshape(HOP, 2) / 32768.0
        fft = np.fft.rfft(self.audio * self.window, axis=0)
        # Combine power (not waveforms) so out-of-phase stereo still registers.
        power = np.mean(np.abs(fft) ** 2, axis=1) * self.scale
        bands = np.add.reduceat(power[:self.edges[-1]], self.edges[:-1])
        db = 10 * np.log10(np.maximum(bands, 1e-12))
        # 6 dB per row, fast attack and a slower fall of about 15 rows/second.
        target = np.clip((db + 60) / 6, 0, 8)
        self.levels = np.maximum(target, self.levels - 0.65)
        return np.rint(self.levels).astype(int).tolist()


def pack(levels):
    if len(levels) != 13 or any(not 0 <= level <= 8 for level in levels):
        raise ValueError("Expected 13 levels in the range 0 to 8")
    return [sum(level << (4 * i) for i, level in enumerate(group))
            for group in (levels[:7], levels[7:])]


class Matrix:
    def __init__(self, sock):
        self.sock = sock
        self.unpacker = msgpack.Unpacker(raw=False, max_buffer_size=65536)
        self.sequence = 0

    def send(self, levels):
        self.sequence = (self.sequence + 1) & 0x7fffffff
        self.sock.sendall(msgpack.packb([0, self.sequence, "eq_spectrum", pack(levels)]))
        while True:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("Arduino Router disconnected")
            self.unpacker.feed(chunk)
            for reply in self.unpacker:
                if reply[:2] == [1, self.sequence]:
                    if reply[2] is not None or reply[3] is not True:
                        raise RuntimeError(f"Matrix RPC failed: {reply[2:]}")
                    return


def api(path):
    with urlopen(f"http://127.0.0.1:{PORT}/api/{path}", timeout=2) as reply:
        return json.load(reply)


def playing_sink():
    radio = api("bluetooth")
    speaker = radio["speaker"]
    if radio["route"] != "Playing" or not speaker or not speaker["connected"]:
        return None
    pw = api("eq")["pipewire"]
    name = pw.get("output") or ""
    prefix = "bluez_output." + speaker["address"].replace(":", "_")
    if pw["applied"] and (name == prefix or name.startswith(prefix + ".")):
        return name
    return None


def capture(target, matrix):
    # A passive monitor has no playback ports and cannot keep the speaker awake.
    props = {"stream.capture.sink": True, "node.passive": True, "node.dont-fallback": True,
             "node.dont-reconnect": True, "node.name": "unoq_eq.spectrum"}
    cmd = ["pw-record", "--raw", "--target", target, "--properties", json.dumps(props),
           "--rate", str(RATE), "--channels", "2", "--format", "s16", "--latency", "40ms", "-"]
    analyzer = Spectrum()
    buf = bytearray()
    check_at = time.monotonic() + 1
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=0) as child:
        try:
            print("Listening to the post-EQ speaker monitor")
            while True:
                if time.monotonic() >= check_at:
                    if playing_sink() != target:
                        return
                    check_at = time.monotonic() + 1
                if not select.select([child.stdout], [], [], 1)[0]:
                    return
                block = os.read(child.stdout.fileno(), 65536)
                if not block:
                    raise RuntimeError("PipeWire monitor closed")
                buf.extend(block)
                if len(buf) >= FRAME_BYTES:
                    # If a reply was delayed, skip old frames rather than building latency.
                    end = len(buf) // FRAME_BYTES * FRAME_BYTES
                    matrix.send(analyzer.frame(buf[end-FRAME_BYTES:end]))
                    del buf[:end]
        finally:
            child.terminate()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()


def run(test=False):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        sock.connect(ROUTER)
        matrix = Matrix(sock)
        matrix.send([0] * 13)
        if test:
            for i in range(16):
                matrix.send([max(0, 8 - 3 * abs(i - x)) for x in range(13)])
                time.sleep(.075)
            matrix.send([0] * 13)
            print("Matrix acknowledged the test sweep.")
            return
        print("Matrix ready. Waiting for playback.")
        while True:
            target = playing_sink()
            if target:
                capture(target, matrix)
            time.sleep(.8)


if __name__ == "__main__":
    try:
        run("--test" in sys.argv)
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"Spectrum: {exc}")
