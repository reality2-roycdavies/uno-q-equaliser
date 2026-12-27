"""Home Assistant MQTT discovery and non-retained commands."""
import json
import logging

from controller import preset
from equaliser import BANDS, MAX_DB, MIN_DB, PRESETS, STEP_DB

ROOT = "unoq-eq"
AVAIL = ROOT + "/availability"
BIRTH = "homeassistant/status"
DEVICE = "unoq_bt_eq"
LOG = logging.getLogger("unoq")


def discovery(url):
    device = {"identifiers": [DEVICE], "name": "UNO Q Bluetooth EQ", "manufacturer": "Arduino",
              "model": "UNO Q", "configuration_url": url}
    for key in [*BANDS, "preset", "bypass"]:
        if key in BANDS:
            component, path = "number", "band/" + key
            config = {"min": MIN_DB, "max": MAX_DB, "step": STEP_DB,
                      "unit_of_measurement": "dB", "mode": "slider"}
        elif key == "preset":
            component, path = "select", key
            config = {"options": list(PRESETS)}
        else:
            component, path = "switch", key
            config = {"payload_on": "ON", "payload_off": "OFF"}
        yield f"homeassistant/{component}/{DEVICE}/{key}/config", {
            **config, "device": device, "name": key.replace("_", " ").title(),
            "unique_id": f"{DEVICE}_{key}", "availability_topic": AVAIL,
            "command_topic": f"{ROOT}/{path}/set", "state_topic": f"{ROOT}/{path}/state",
        }


def command(topic, payload):
    if topic == f"{ROOT}/preset/set":
        return preset(payload)
    if topic == f"{ROOT}/bypass/set" and payload in ("ON", "OFF"):
        return {"bypass": payload == "ON"}
    for key in BANDS:
        if topic == f"{ROOT}/band/{key}/set":
            return {"bands": {key: float(payload)}}
    raise ValueError("Unknown MQTT command")


class Bridge:
    def __init__(self, client, controller, url):
        self.client = client
        self.controller = controller
        self.configs = dict(discovery(url))
        controller.mqtt = "offline"
        controller.publish = self.publish
        client.will_set(AVAIL, "offline", qos=1, retain=True)
        client.on_connect = self.connect
        client.on_disconnect = self.disconnect
        client.on_message = self.receive

    def send(self, topic, value):
        self.client.publish(topic, value, qos=1, retain=True)

    def connect(self, client, userdata, flags, reason, properties):
        if reason != 0:
            LOG.warning("MQTT connection refused: %s", reason)
            return
        client.subscribe([(BIRTH, 1)] + [(c["command_topic"], 1) for c in self.configs.values()])
        self.announce()

    def disconnect(self, *args):
        self.controller.mqtt = "offline"

    def announce(self):
        with self.controller.lock:
            self.controller.mqtt = "online"
            for topic, config in self.configs.items():
                self.send(topic, json.dumps(config))
            self.publish(self.controller.snapshot())
            self.send(AVAIL, "online")

    def publish(self, state):
        if self.controller.mqtt == "online":
            for key, gain in state["bands"].items():
                self.send(f"{ROOT}/band/{key}/state", f"{gain:.1f}")
            self.send(f"{ROOT}/preset/state", state["preset"] or "None")
            self.send(f"{ROOT}/bypass/state", "ON" if state["bypass"] else "OFF")

    def receive(self, client, userdata, msg):
        try:
            if msg.topic == BIRTH:
                if msg.payload == b"online":
                    self.announce()
            elif not msg.retain:
                self.controller.update(command(msg.topic, msg.payload.decode().strip()))
        except (ValueError, OSError) as exc:
            LOG.warning("Rejected command on %s: %s", msg.topic, exc)

    def close(self):
        if self.client.is_connected():
            try:
                self.client.publish(AVAIL, "offline", qos=1, retain=True).wait_for_publish(2)
            except RuntimeError:
                pass
        self.client.disconnect()
        self.client.loop_stop()
