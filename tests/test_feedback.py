from array import array
import unittest
from unittest.mock import Mock, patch

from chimes import Chimes, play, sound

try:
    from matrix import spectrum
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "msgpack"):
        raise
    spectrum = None


class ConnectionTests(unittest.TestCase):
    def test_wait_for_sink_and_signal_once(self):
        c = Chimes()
        self.assertIsNone(c.pending(None, "A", False))
        self.assertIsNone(c.pending("S", "A", False))
        self.assertEqual(c.pending("S", "A", True), (True, True))
        self.assertIsNone(c.pending("S", "A", True))
        self.assertIsNone(c.pending("S", "A", False))
        self.assertIsNone(c.pending("S", "A", True))
        self.assertIsNone(c.pending(None, "A", False))
        self.assertEqual(c.pending("S", "A", True), (True, False))
        self.assertEqual(c.pending("S", "B", True), (False, True))
        self.assertIsNone(c.pending("S", None, True))
        self.assertEqual(c.pending("S", "B", True), (False, True))

    @patch("chimes.subprocess.run")
    def test_quiet_distinct_cues(self, command):
        speaker = sound(True, False)
        phone = sound(False, True)
        self.assertNotEqual(speaker, phone)
        for pcm in (speaker, phone):
            samples = array("h", pcm)
            self.assertGreater(max(samples), 1000)
            self.assertLessEqual(max(map(abs, samples)), 1800)
            self.assertEqual((samples[0], samples[-1]), (0, 0))
        play(True, False)
        self.assertIn("unoq_eq.input", command.call_args.args[0])
        self.assertEqual(command.call_args.kwargs["input"], speaker)


@unittest.skipUnless(spectrum, "Install numpy and msgpack for the LED tests")
class SpectrumTests(unittest.TestCase):
    def test_all_columns_and_silence(self):
        np = spectrum.np
        for column, hz in enumerate(np.geomspace(30, 16500, 27)[1::2]):
            analyzer = spectrum.Spectrum()
            t = np.arange(spectrum.WINDOW) / spectrum.RATE
            wave = np.sin(2*np.pi*hz*t)*3000
            stereo = np.column_stack((wave, -wave)).astype("<i2").tobytes()
            analyzer.frame(stereo[:spectrum.FRAME_BYTES])
            levels = analyzer.frame(stereo[spectrum.FRAME_BYTES:])
            self.assertEqual(levels.index(max(levels)), column, (hz, levels))
            self.assertGreater(levels[column], 2)
        for _ in range(16):
            levels = analyzer.frame(bytes(spectrum.FRAME_BYTES))
        self.assertEqual(levels, [0]*13)

    def test_rpc(self):
        sock = Mock()
        reply = spectrum.msgpack.packb([1, 1, None, True])
        sock.recv.side_effect = [reply[:2], reply[2:]]
        matrix = spectrum.Matrix(sock)
        matrix.send([1, 2, 3, 4, 5, 6, 7, 8, 7, 6, 5, 4, 3])
        self.assertEqual(spectrum.msgpack.unpackb(sock.sendall.call_args.args[0]),
                         [0, 1, "eq_spectrum", [0x7654321, 0x345678]])
        with self.assertRaises(ValueError):
            matrix.send([9]*13)

    @patch("matrix.spectrum.api")
    def test_only_selected_playing_bluetooth_sink(self, api):
        name = "bluez_output.AA_BB_CC_DD_EE_FF.1"
        radio = {"route": "Playing", "speaker": {"address": "AA:BB:CC:DD:EE:FF", "connected": True}}
        eq = {"pipewire": {"output": name, "applied": True}}
        api.side_effect = lambda path: radio if path == "bluetooth" else eq
        self.assertEqual(spectrum.playing_sink(), name)
        eq["pipewire"]["output"] = "bluez_output.00_11_22_33_44_55.1"
        self.assertIsNone(spectrum.playing_sink())
        radio["route"] = "Speaker disconnected"
        self.assertIsNone(spectrum.playing_sink())
