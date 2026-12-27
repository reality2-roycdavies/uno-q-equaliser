"""Watch Bluetooth state changes during one phone-initiated attempt. No audio or keys."""
import asyncio
import json
import time
from urllib.request import urlopen

from dbus_next import BusType, Message, MessageType
from dbus_next.aio import MessageBus

DEVICE = "org.bluez.Device1"
TRANSPORT = "org.bluez.MediaTransport1"
ADAPTER = "org.bluez.Adapter1"
FIELDS = {DEVICE: ("Paired", "Trusted", "Blocked", "Connected", "ServicesResolved"),
          TRANSPORT: ("State", "Codec", "UUID"),
          ADAPTER: ("Powered", "Pairable", "Discoverable")}


def controller_status(radio):
    # Never log the pairing code or the request token.
    source = radio.get("phone") or {}
    return {"mode": radio.get("mode"), "popup": bool(radio.get("prompt")),
            "already paired prompt": (radio.get("prompt") or {}).get("already_paired"),
            "approved": radio.get("finishing"), "error": radio.get("error"),
            "saved sources": len(radio.get("phones", [])),
            "source ending": source.get("address", "")[-5:],
            "selected source paired": source.get("paired"), "trusted": source.get("trusted"),
            "connected": source.get("connected"), "media": source.get("source_media")}


def read_radio(port):
    with urlopen(f"http://127.0.0.1:{port}/api/bluetooth", timeout=2) as reply:
        return json.load(reply)


def selections():
    for port in (80, 8080):
        try:
            radio = read_radio(port)
            print("Controller:", radio["name"], "mode:", radio["mode"], "route:", radio["route"])
            print("Pairing:", controller_status(radio))
            return port, {radio[k]["address"].replace(":", "_"): k for k in ("phone", "speaker") if radio[k]}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    print("Controller API unavailable. Watching BlueZ directly.")
    return None, {}


async def main():
    port, selected = selections()
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    start = time.monotonic()

    def log(path, *parts):
        label = next((role for addr, role in selected.items() if addr in path), "other")
        print(f"+{time.monotonic()-start:5.2f}s", label, path, *parts)

    def show(path, interface, props):
        values = {k: props[k].value for k in FIELDS.get(interface, ()) if k in props}
        if interface == ADAPTER and "UUIDs" in props:
            values["A2DP sink"] = any(s.startswith("0000110b-") for s in props["UUIDs"].value)
        if values:
            log(path, values)

    def signal(msg):
        if msg.message_type != MessageType.SIGNAL:
            return
        if msg.member == "PropertiesChanged" and msg.path.startswith("/org/bluez/"):
            show(msg.path, msg.body[0], msg.body[1])
        elif msg.member == "InterfacesAdded" and msg.body[0].startswith("/org/bluez/"):
            for kind, props in msg.body[1].items():
                show(msg.body[0], kind, props)
        elif msg.member == "InterfacesRemoved" and msg.body[0].startswith("/org/bluez/"):
            for kind in msg.body[1]:
                if kind in FIELDS:
                    log(msg.body[0], kind, "removed")
        elif msg.interface == DEVICE and msg.member == "Disconnected":
            log(msg.path, "Disconnected", *msg.body)

    try:
        bus.add_message_handler(signal)
        result = await bus.call(Message(destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus", member="AddMatch", signature="s",
            body=["type='signal',sender='org.bluez'"]))
        if result.message_type == MessageType.ERROR:
            raise RuntimeError(result.error_name)
        result = await bus.call(Message(destination="org.bluez", path="/",
            interface="org.freedesktop.DBus.ObjectManager", member="GetManagedObjects"))
        if result.message_type == MessageType.ERROR:
            raise RuntimeError(result.error_name)
        powered = False
        for path, interfaces in result.body[0].items():
            for kind, props in interfaces.items():
                if kind == ADAPTER and props["Powered"].value:
                    powered = True
                if kind != DEVICE or any(a in path for a in selected) or any(
                        props[k].value for k in ("Paired", "Connected") if k in props):
                    show(path, kind, props)
        if not powered:
            print("No powered Bluetooth adapter. Checking the UNO Q logs now.")
            return
        print("Try pairing now. Watching the controller and BlueZ for 30 seconds.")
        previous = None
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if port:
                try:
                    current = controller_status(await asyncio.to_thread(read_radio, port))
                except (OSError, ValueError):
                    current = "unavailable"
                if current != previous:
                    log("controller", current)
                    previous = current
            await asyncio.sleep(.5)
    finally:
        bus.disconnect()


async def bounded_trace():
    try:
        await asyncio.wait_for(main(), timeout=36)
    except asyncio.TimeoutError:
        print("Bluetooth query timed out. Continuing with system logs.")
        raise SystemExit(1)


asyncio.run(bounded_trace())
