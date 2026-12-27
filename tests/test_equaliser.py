import json
from pathlib import Path
import shutil
import subprocess
import unittest

from equaliser import BANDS, MAX_DB, MIN_DB, PLAYBACK_NAME, PRESETS, SINK_NAME, STEP_DB

CONFIG = Path(__file__).resolve().parents[1] / "pipewire/10-unoq-eq.conf"


def modules():
    return json.loads(CONFIG.read_text().split("context.modules = ", 1)[1])


class FilterTests(unittest.TestCase):
    def test_stereo_sink_and_band_chain(self):
        module, = modules()
        self.assertEqual(module["name"], "libpipewire-module-filter-chain")
        args = module["args"]
        self.assertEqual(args["audio.channels"], 2)
        self.assertEqual(args["audio.position"], ["FL", "FR"])
        self.assertEqual(args["capture.props"]["media.class"], "Audio/Sink")
        self.assertEqual(args["capture.props"]["node.name"], SINK_NAME)
        self.assertEqual(args["playback.props"]["node.name"], PLAYBACK_NAME)
        self.assertNotEqual(SINK_NAME, PLAYBACK_NAME)
        graph = args["filter.graph"]
        self.assertEqual([node["name"] for node in graph["nodes"]], list(BANDS))
        for node in graph["nodes"]:
            band = BANDS[node["name"]]
            self.assertEqual(node["type"], "builtin")
            self.assertEqual(node["label"], band.filter_type)
            self.assertEqual(node["control"], {
                "Freq": band.frequency_hz, "Q": band.q, "Gain": 0.0,
            })
        self.assertEqual(graph["links"], [
            {"output": f"{a}:Out", "input": f"{b}:In"}
            for a, b in zip(BANDS, list(BANDS)[1:])
        ])

    @unittest.skipUnless(shutil.which("pw-config"), "PipeWire config parser unavailable")
    def test_native_config_parser(self):
        parsed = subprocess.check_output(
            ["pw-config", "-n", str(CONFIG), "-rN", "merge", "context.modules"],
            timeout=5,
        )
        self.assertEqual(json.loads(parsed), modules())

    def test_presets(self):
        self.assertEqual((MIN_DB, MAX_DB, STEP_DB), (-12, 6, 0.5))
        self.assertEqual(list(PRESETS), [
            "Flat", "Late Night Bass Cut", "Voice Clear", "Rock", "Pop", "Jazz",
            "Classical", "Acoustic", "Electronic", "Bass Boost", "Treble Boost",
        ])
        for gains in PRESETS.values():
            self.assertEqual(gains.keys(), BANDS.keys())
            for gain in gains.values():
                self.assertTrue(MIN_DB <= gain <= MAX_DB)
                self.assertEqual(gain % STEP_DB, 0)
            self.assertLess(gains["sub_cut"], 0)
            self.assertLess(gains["bass_shelf"], 0)
        self.assertEqual(PRESETS["Flat"], {
            "sub_cut": -3, "bass_shelf": -4, "low_mid": 0, "mid": 0, "treble": 0,
        })
        self.assertGreater(PRESETS["Bass Boost"]["bass_shelf"], PRESETS["Flat"]["bass_shelf"])
        self.assertEqual(PRESETS["Late Night Bass Cut"], {
            "sub_cut": -9, "bass_shelf": -12, "low_mid": -2.5, "mid": 0, "treble": 0,
        })
