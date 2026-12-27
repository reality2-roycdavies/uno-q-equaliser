"""Check the optional direct Wi-Fi package using PyYAML and Jinja2."""
import ast
import json
from pathlib import Path
import unittest

from controller import preset, validate
from equaliser import BANDS, PRESETS

try:
    import yaml
    from jinja2 import Environment, StrictUndefined
except ImportError:
    yaml = None

HA = Path(__file__).resolve().parents[1] / 'home-assistant'


@unittest.skipUnless(yaml, "Install PyYAML and Jinja2 for package tests")
class PackageTests(unittest.TestCase):
    def setUp(self):
        config = yaml.safe_load((HA / "s300_eq.yaml").read_text())
        self.templates, = config["template"]
        self.command = config["rest_command"]["s300_eq_update"]
        self.get = config["rest"][0]
        self.env = Environment(undefined=StrictUndefined)
        self.env.filters["to_json"] = json.dumps

    def render(self, text, **values):
        return self.env.from_string(text).render(**values)

    def check_action(self, actions, expected, **values):
        action, = actions
        self.assertEqual(action["action"], "rest_command.s300_eq_update")
        changes = action["data"]["changes"]
        if values:
            key, = values
            field = changes["bands"] if key == "value" else changes
            name, = field
            field[name] = type(values[key])(self.render(field[name], **values))
        url = self.render(self.command["url"], changes=changes)
        body = json.loads(self.render(self.command["payload"], changes=changes))
        self.assertEqual(body, expected)
        if "preset" in body:
            self.assertEqual(url, self.get["resource"].removesuffix("eq") + "preset")
            validate(preset(body["preset"]))
        else:
            self.assertEqual(url, self.get["resource"])
            validate(body)

    def test_controls(self):
        card = yaml.safe_load((HA / "lovelace.yaml").read_text())
        entities = {e["default_entity_id"] for group in self.templates.values() for e in group}
        self.assertEqual(entities, {row["entity"] for row in card["entities"]})
        self.assertEqual(len(entities), 7)
        self.assertEqual(self.command["method"], "post")
        select, = self.templates["select"]
        self.assertEqual(ast.literal_eval(self.render(select["options"])), list(PRESETS))
        self.check_action(select["select_option"], {"preset": "Rock"}, option="Rock")
        switch, = self.templates["switch"]
        self.check_action(switch["turn_on"], {"bypass": True})
        self.check_action(switch["turn_off"], {"bypass": False})
        curve = {band: -i - 0.5 for i, band in enumerate(BANDS)}
        for entity, band in zip(self.templates["number"], BANDS, strict=True):
            self.check_action(entity["set_value"], {"bands": {band: -2.5}}, value=-2.5)
            state = self.render(entity["state"], state_attr=lambda name, attr: curve)
            self.assertEqual(float(state), curve[band])
