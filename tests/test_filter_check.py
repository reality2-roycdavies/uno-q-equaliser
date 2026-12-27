import contextlib
import io
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

from equaliser import BANDS

CHECK = Path(__file__).resolve().parents[1] / "scripts/check-filter.py"


class BootCheckTests(unittest.TestCase):
    def setUp(self):
        self.script = runpy.run_path(str(CHECK))
        self.graph = {f"unoq_eq.{side}": (str(i), "suspended")
                      for side, i in (("input", 62), ("output", 65))}
        self.calls = []

    def invoke(self, readings):
        def run(*args):
            if args[0] == "loginctl":
                return "yes"
            if args[0] == "systemctl":
                return ""
            if args[0] == "pw-dump":
                return json.dumps([
                    {"type": "PipeWire:Interface:Node", "id": int(node),
                     "info": {"props": {"node.name": name}, "state": state}}
                    for name, (node, state) in self.graph.items()
                ])
            self.assertEqual(args[2:4], ("62", "Props"))
            if args[1] == "set-param":
                self.calls.append(args[-1])
                return ""
            curve = next(readings)
            return "".join(f'  String "{k}:Gain"\n  Float {v:.6f}\n'
                           for k, v in curve.items()) * 2

        with patch.dict(self.script["main"].__globals__, run=run), \
                patch.dict("os.environ"), contextlib.redirect_stdout(io.StringIO()):
            self.script["main"]()

    def test_all_five_cuts_then_flat(self):
        flat = self.script["FLAT"]
        self.assertEqual(flat.keys(), BANDS.keys())
        self.invoke(iter([flat, self.script["CUT"], flat]))
        self.assertEqual(len(self.calls), 2)
        for band in BANDS:
            self.assertIn(f'"{band}:Gain" -', self.calls[0])
            self.assertIn(f'"{band}:Gain" 0.0', self.calls[1])

    def test_restore_even_when_readback_fails(self):
        flat = self.script["FLAT"]
        with self.assertRaisesRegex(RuntimeError, "Missing"):
            self.invoke(iter([flat, {}, flat]))
        self.assertEqual(len(self.calls), 2)
        self.assertIn('"bass_shelf:Gain" 0.0', self.calls[-1])

    def test_leave_active_or_nonflat_graph_alone(self):
        self.invoke(iter([self.script["CUT"]]))
        self.graph["unoq_eq.output"] = ("65", "running")
        self.invoke(iter([self.script["FLAT"]]))
        self.assertEqual(self.calls, [])
