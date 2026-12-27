from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch, Mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audio-handoff.py"
PHONE = "11:22:33:44:55:66"
SPEAKER = "AA:BB:CC:DD:EE:FF"
SELECTED = dict(phone=PHONE, speaker=SPEAKER)
GRAPH = [{"id": 50, "type": "PipeWire:Interface:Node",
          "info": {"props": {"node.name": "bluez_input.11_22_33_44_55_66.0"}}},
         {"id": 51, "type": "PipeWire:Interface:Device",
          "info": {"props": {"device.name": "bluez_card.AA_BB_CC_DD_EE_FF"}}},
         {"id": 52, "type": "PipeWire:Interface:Node",
          "info": {"props": {"node.name": "bluez_output.speaker", "device.id": 51}}}]


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        self.script = runpy.run_path(str(SCRIPT))
        self.file = Mock(return_value="created")
        self.restart = Mock()
        self.command = Mock()

    def test_selected_devices_only(self):
        matches = self.script["audio_matches"]
        self.assertEqual(matches(GRAPH, SELECTED), {"phone", "speaker"})
        self.assertFalse(matches(GRAPH, {"phone": SPEAKER, "speaker": PHONE}))
        self.assertFalse(matches(GRAPH, {}))

    def handoff(self, before, after):
        handoff = self.script["handoff"]
        read = Mock(side_effect=[json.dumps(before), json.dumps(after)])
        with patch.dict(handoff.__globals__, lightdm=read, greeter_file=self.file,
                        restart_greeter_audio=self.restart, run=self.command), \
                patch.object(Path, "read_text", return_value=json.dumps(SELECTED)), \
                redirect_stdout(io.StringIO()):
            handoff()

    def test_no_match_no_change(self):
        self.handoff([], [])
        self.file.assert_not_called()
        self.restart.assert_not_called()
        self.command.assert_not_called()

    def test_undo_when_greeter_does_not_release(self):
        with self.assertRaisesRegex(RuntimeError, "still holds"):
            self.handoff(GRAPH, GRAPH)
        self.assertEqual([call.args for call in self.file.call_args_list], [("install",),("remove",)])
        self.assertEqual(self.restart.call_count, 2)
        self.command.assert_not_called()

    def test_after_release(self):
        with patch("urllib.request.urlopen") as page:
            page.return_value.__enter__.return_value.read.return_value = '{"route":"Playing"}'
            self.handoff(GRAPH, [])
        self.file.assert_called_once_with("install")
        self.restart.assert_called_once()
        self.assertEqual(self.command.call_args.args[-2:], ("restart","wireplumber.service"))
