import json
import math
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from concurrent.futures import ThreadPoolExecutor

from controller import Controller, PipeWire, preset
from equaliser import BANDS, PRESETS
from mqtt_bridge import AVAIL, Bridge, BIRTH, discovery


class ControlTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state.json"
        self.pw = Mock(status={"applied": True})
        self.eq = Controller(self.path, "first", self.pw)

    def test_s300_default_and_unfiltered_bypass(self):
        self.assertEqual(self.eq.snapshot()["preset"], "Flat")
        self.pw.apply.assert_called_with(PRESETS["Flat"])
        self.eq.update({"bypass": True})
        self.eq.reconcile()
        self.pw.apply.assert_called_with(dict.fromkeys(BANDS, 0.0))
        self.eq.update({"bypass": False})
        self.pw.apply.assert_called_with(PRESETS["Flat"])

    def test_custom_bass_is_absolute_across_boot(self):
        self.eq.update({"bands": {"sub_cut": 0.0, "bass_shelf": -1.0}})
        reboot = Controller(self.path, "second", self.pw)
        self.assertIsNone(reboot.snapshot()["preset"])
        self.pw.apply.assert_called_with({**dict.fromkeys(BANDS, 0.0), "bass_shelf": -1.0})

    def test_bypass_and_boot(self):
        self.eq.update(preset("Late Night Bass Cut"))
        self.eq.update({"bypass": True})
        self.eq.update({"bands": {"mid": 2.5}})
        self.pw.apply.assert_called_with(dict.fromkeys(BANDS, 0.0))
        same = Controller(self.path, "first", self.pw)
        self.assertTrue(same.snapshot()["bypass"])
        reboot = Controller(self.path, "second", self.pw)
        self.assertFalse(reboot.snapshot()["bypass"])
        self.assertIsNone(reboot.snapshot()["preset"])
        self.assertEqual(reboot.snapshot()["bands"]["mid"], 2.5)
        self.pw.apply.assert_called_with({**PRESETS["Late Night Bass Cut"], "mid": 2.5})

    def test_all_presets_replace_the_curve_and_survive_boot(self):
        for name, gains in PRESETS.items():
            with self.subTest(preset=name):
                self.eq.update({"bands": dict.fromkeys(BANDS, -5)})
                self.eq.update(preset(name))
                reboot = Controller(self.path, "second", self.pw)
                self.assertEqual(reboot.snapshot()["preset"], name)
                self.pw.apply.assert_called_with(gains)

    def test_bad_data(self):
        for data in [{}, {"bypass": 1}, {"foo": {}}, {"bands": {}}, {"bands":{"unknown":0}}]:
            with self.assertRaises(ValueError):
                self.eq.update(data)
        for v in [True, "0.0", 6.5, -12.5, math.inf, math.nan, 0.25, None]:
            with self.assertRaises(ValueError):
                self.eq.update({"bands": {"mid": v}})
        self.assertFalse(self.path.exists())

    def test_corrupt(self):
        self.path.write_text("{")
        with self.assertLogs("unoq", "WARNING"):
            result = Controller(self.path, "first", self.pw)
        self.assertEqual(result.snapshot()["preset"], "Flat")
        self.assertEqual(next(self.path.parent.glob("*.corrupt-*")).read_text(), "{")

    def test_failed_save_rolls_back(self):
        self.eq.publish = Mock()
        self.eq.update(preset("Voice Clear"))
        self.eq.publish.reset_mock()
        with patch("controller.os.replace", side_effect=OSError("full")), self.assertRaises(OSError):
            self.eq.update(preset("Flat"))
        self.assertEqual(self.eq.snapshot()["preset"], "Voice Clear")
        self.assertEqual(json.loads(self.path.read_text())["bands"], PRESETS["Voice Clear"])
        self.pw.apply.assert_called_with(PRESETS["Voice Clear"])
        self.eq.publish.assert_not_called()
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_concurrent_changes(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(self.eq.update, [{"bands": {k: -3.5}} for k in BANDS]))
        self.assertEqual(self.eq.snapshot()["bands"], dict.fromkeys(BANDS, -3.5))

    @patch("controller.run")
    def test_pipewire_recovery(self, run):
        graph = json.dumps([{"id": 88, "type": "PipeWire:Interface:Node",
                             "info": {"props": {"node.name": "unoq_eq.input"}}}])

        def props(curve):
            return "".join(f'String "{k}:Gain"\n Float {v:.6f}\n' for k,v in curve.items())

        run.side_effect = [subprocess.TimeoutExpired("pw-dump", 3), "[]", graph,
                           props(PRESETS["Flat"]), "", props(PRESETS["Voice Clear"])]
        with self.assertLogs("unoq", "WARNING"):
            eq = Controller(self.path, "first", PipeWire())
        self.assertFalse(eq.update(preset("Voice Clear"))["pipewire"]["applied"])
        eq.reconcile()
        self.assertTrue(eq.snapshot()["pipewire"]["applied"])
        command = run.call_args_list[-2].args
        self.assertEqual(command[:4], ("pw-cli", "set-param", "88", "Props"))
        self.assertEqual(command[-1].count(":Gain"), 5)

    def test_discovery(self):
        configs = dict(discovery("http://unoq-eq.local"))
        self.assertEqual(len(configs), 7)
        for topic, config in configs.items():
            self.assertIn("/unoq_bt_eq/", topic)
            self.assertEqual(config["availability_topic"], AVAIL)
            self.assertEqual(config["device"]["identifiers"], ["unoq_bt_eq"])
            self.assertEqual(config["device"]["configuration_url"], "http://unoq-eq.local")
            if topic.startswith("homeassistant/select/"):
                self.assertEqual(config["options"], list(PRESETS))
        for band in BANDS:
            config = configs[f"homeassistant/number/unoq_bt_eq/{band}/config"]
            self.assertEqual(config["command_topic"], f"unoq-eq/band/{band}/set")
            self.assertEqual(config["state_topic"], f"unoq-eq/band/{band}/state")
            self.assertEqual((config["min"], config["max"], config["step"]), (-12, 6, .5))

    def test_broker(self):
        client = Mock()
        b = Bridge(client, self.eq, "http://unoq-eq.local")
        client.will_set.assert_called_once_with(AVAIL, "offline", qos=1, retain=True)
        b.connect(client, None, None, 0, None)
        self.assertEqual(client.publish.call_count, 15)
        client.publish.assert_called_with(AVAIL, "online", qos=1, retain=True)

        def send(topic, data, retained=False):
            b.receive(client, None, SimpleNamespace(topic=topic, payload=data, retain=retained))

        send("unoq-eq/preset/set", b"Voice Clear")
        send("unoq-eq/bypass/set", b"ON")
        send("unoq-eq/band/mid/set", b"-3.5")
        self.pw.apply.assert_called_with(dict.fromkeys(BANDS, 0.0))
        client.publish.assert_any_call("unoq-eq/band/mid/state", "-3.5", qos=1, retain=True)
        client.publish.assert_any_call("unoq-eq/preset/state", "None", qos=1, retain=True)
        send("unoq-eq/bypass/set", b"OFF", True)
        self.assertTrue(self.eq.snapshot()["bypass"])
        before = self.eq.snapshot()
        with self.assertLogs("unoq", "WARNING"):
            send("unoq-eq/band/mid/set", b"NaN")
            send("unoq-eq/preset/set", b"Unknown")
            send("unoq-eq/bypass/set", b"1")
        self.assertEqual(self.eq.snapshot(), before)
        client.publish.reset_mock()
        b.disconnect()
        self.eq.update({"bypass": False})
        client.publish.assert_not_called()
        b.connect(client, None, None, 0, None)
        client.publish.assert_any_call("unoq-eq/bypass/state", "OFF", qos=1, retain=True)
        client.publish.reset_mock()
        send(BIRTH, b"online")
        self.assertEqual(client.publish.call_count, 15)
        b.close()
        client.publish.assert_called_with(AVAIL, "offline", qos=1, retain=True)
