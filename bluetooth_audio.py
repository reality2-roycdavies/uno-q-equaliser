"""BlueZ discovery, interactive pairing and A2DP routing for the UNO Q."""
import asyncio
from contextlib import suppress
import json
import logging
import secrets
import subprocess
import time

import chimes
from controller import save
from routing import route

LOG = logging.getLogger("unoq.bluetooth")
ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
TRANSPORT = "org.bluez.MediaTransport1"
MANAGER = "org.bluez.AgentManager1"
AGENT = "/org/unoq/eq/agent"
SINK = "0000110b-0000-1000-8000-00805f9b34fb"
SOURCE = "0000110a-0000-1000-8000-00805f9b34fb"
# BlueZ asks Agent1 to authorise the A2DP profile itself on an incoming
# connection. ConnectProfile and MediaTransport1 use the role UUIDs above.
A2DP = "0000110d-0000-1000-8000-00805f9b34fb"


def is_speaker(device):
    return (SINK in device.get("UUIDs", []) or device.get("Icon") in
            ("audio-card", "audio-headset", "audio-headphones") or
            "s300" in device.get("Name", "").lower() or
            (device.get("Class", 0) & 0x1f00) == 0x0400)


class BlueZError(RuntimeError):
    def __init__(self, member, reply):
        self.reason = reply.error_name.split(".")[-1]
        detail = str(reply.body[0]) if reply.body else ""
        super().__init__(f"{member}: {self.reason} {detail}".rstrip())


class BlueZ:
    """Keep discovery, agent registration and pairing on one D-Bus connection."""

    async def open(self, agent):
        from dbus_next import BusType, Message, MessageType, Variant
        from dbus_next.aio import MessageBus
        self.msg, self.kind, self.variant = Message, MessageType, Variant
        self.bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        self.bus.add_message_handler(agent)

    async def call(self, path, interface, member, sig="", body=None, timeout=8):
        reply = await asyncio.wait_for(self.bus.call(self.msg(
            destination="org.bluez", path=path, interface=interface, member=member,
            signature=sig, body=body or [])), timeout)
        if reply.message_type == self.kind.ERROR:
            raise BlueZError(member, reply)
        if member == "GetManagedObjects":
            self.owner = reply.sender
        return reply.body

    async def set_flag(self, path, interface, name, enabled):
        await self.call(path, "org.freedesktop.DBus.Properties", "Set", "ssv",
                        [interface, name, self.variant("b", enabled)])

    async def objects(self):
        result, = await self.call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
        objects = {path: {k: v.value for k, v in interfaces[kind].items()}
                   for path, interfaces in result.items() for kind in (ADAPTER, DEVICE)
                   if kind in interfaces}
        # Incoming audio uses the UNO Q's sink. Even an idle transport is
        # ready for playback, unlike a Bluetooth control connection alone.
        for interfaces in result.values():
            media = interfaces.get(TRANSPORT)
            if media and media["UUID"].value == SINK:
                device = objects.get(media["Device"].value)
                if device is not None:
                    device["SourceMedia"] = True
        return objects


class Audio:
    def __init__(self, path, controller):
        self.path, self.controller = path, controller
        self.bluez = BlueZ()
        self.adapter = None
        self.devices = {}
        self.info = {}
        self.adapter_issue = "Checking Bluetooth on the UNO Q…"
        self.operation = None
        self.mode = None
        self.until = 0
        self.prompt = self.target = None
        self.requests = []
        self.declined = set()
        self.agent_active = False
        self.error = ""
        self.media_error_for = None
        self.route_status = "Choose a speaker"
        self.retry = 0
        self.chimes = chimes.Chimes()
        try:
            settings = json.loads(path.read_text())
            self.selected = {k: settings.get(k) for k in ("speaker", "phone")}
        except (OSError, ValueError, AttributeError):
            self.selected = {"speaker": None, "phone": None}

    def select(self, role, address):
        data = {**self.selected, role: address}
        save(self.path, data)
        self.selected = data

    def saved_source(self, address):
        d = self.devices.get(address, {})
        return (address != self.selected["speaker"] and d.get("Paired") and
                (address == self.selected["phone"] or SOURCE in d.get("UUIDs", [])
                 or d.get("Icon") in ("phone", "computer")
                 or (d.get("Class", 0) & 0x1f00) in (0x0100, 0x0200)
                 or (not d.get("Icon") and not d.get("Class") and not is_speaker(d))))

    def saved_role(self, address):
        d = self.devices.get(address, {})
        if d.get("Paired"):
            if self.saved_source(address):
                return "phone"
            if address == self.selected["speaker"] or is_speaker(d):
                return "speaker"
        return None

    def media_ready(self, address):
        d = self.devices.get(address, {})
        return bool(d.get("Connected") and d.get("SourceMedia"))

    def public(self):
        def summary(address):
            d = self.devices.get(address, {})
            return {"address": address, "name": d.get("Alias") or d.get("Name") or address,
                    "trusted": d.get("Trusted"), "source_media": self.media_ready(address),
                    "paired": bool(d.get("Paired")), "connected": bool(d.get("Connected"))}
        prompt = None
        if self.prompt:
            # The first agent call often precedes discovery of the device name.
            address = self.prompt["address"]
            d = self.devices.get(address, {})
            prompt = {**self.prompt, "name": d.get("Alias") or d.get("Name") or self.prompt["name"]}
        return {
            "name": self.info.get("Alias", "UNO Q"), "ready": bool(self.info.get("Powered")),
            "adapter_issue": self.adapter_issue,
            "remaining": max(0, int(self.until - time.monotonic() + .99)),
            "mode": self.mode, "prompt": prompt, "error": self.error,
            "finishing": self.mode == "phone" and bool(self.target),
            "route": self.route_status,
            "paired": [dict(summary(a), role=self.saved_role(a))
                       for a, d in self.devices.items() if d.get("Paired")],
            "phones": [summary(a) for a in self.devices if self.saved_source(a)],
            "speakers": [summary(a) for a, d in self.devices.items()
                         if a != self.selected["phone"] and is_speaker(d)
                         and (d.get("Paired") or self.mode == "scan" or d.get("RSSI") is not None)],
            **{role: summary(address) if address else None for role, address in self.selected.items()},
        }

    async def refresh(self):
        objects = await self.bluez.objects()
        adapters = [p for p in sorted(objects) if "Powered" in objects[p]]
        self.adapter = next((p for p in adapters if objects[p]["Powered"]), None)
        self.adapter_issue = ""
        if not self.adapter:
            self.adapter_issue = ("The UNO Q Bluetooth adapter is powered off." if adapters
                                  else "BlueZ cannot find a Bluetooth adapter on the UNO Q.")
        self.info = objects.get(self.adapter, {})
        self.devices = {d["Address"]: dict(d, path=p) for p, d in objects.items()
                        if self.adapter and d.get("Adapter") == self.adapter and "Address" in d}
        if self.media_error_for and self.media_ready(self.media_error_for):
            self.error = ""
            self.media_error_for = None

    def ask(self, address, request=None):
        d = self.devices.get(address, {})
        self.error = ""
        self.requests = [] if request is None else [request]
        self.prompt = {"id": secrets.token_hex(8), "address": address,
                       "name": d.get("Alias") or d.get("Name") or address,
                       "already_paired": request is None,
                       "code": (f"{request.body[1]:06d}" if request is not None
                                and request.member == "RequestConfirmation" else None)}

    def answer(self, approved):
        if not self.prompt:
            return
        address, requests = self.prompt["address"], self.requests
        self.prompt, self.requests = None, []
        if not approved and self.mode == "phone":
            self.declined.add(address)
        if not requests:
            # BlueZ already completed the bond. Only the choice of source
            # remains, so there is no outstanding D-Bus call to answer.
            if approved:
                d = self.devices.get(address, {})
                if not d.get("Paired"):
                    raise ValueError("The device is no longer paired.")
                self.target = d["path"]
            return
        if approved:
            self.target = requests[0].body[0]
        for request in requests:
            if approved:
                reply = self.bluez.msg.new_method_return(request)
            else:
                reply = self.bluez.msg.new_error(request, "org.bluez.Error.Rejected", "Declined")
            self.bluez.bus.send(reply)

    def agent(self, msg):
        b = self.bluez
        if (msg.message_type != b.kind.METHOD_CALL or msg.path != AGENT or
                msg.interface != "org.bluez.Agent1" or msg.sender != getattr(b, "owner", None)):
            return False
        ok = b.msg.new_method_return(msg)
        reject = b.msg.new_error(msg, "org.bluez.Error.Rejected", "Not selected")
        if msg.member in ("Release", "Cancel"):
            if self.requests:
                self.requests, self.prompt = [], None
            return ok
        device = msg.body[0] if msg.body else None
        if not device or (self.target and device != self.target):
            return reject
        address = device.rsplit("dev_", 1)[-1].replace("_", ":")
        if self.mode == "phone" and not self.target:
            if (time.monotonic() >= self.until or not self.adapter or
                    not device.startswith(self.adapter + "/dev_") or
                    address == self.selected["speaker"] or address in self.declined):
                return reject
        if msg.member == "AuthorizeService":
            allowed = msg.body[1] in (A2DP, SINK, SOURCE, "0000110e-0000-1000-8000-00805f9b34fb",
                                     "0000110c-0000-1000-8000-00805f9b34fb")
            if not allowed:
                return reject
            if device == self.target:
                return ok
            if self.prompt and self.prompt["address"] == address and self.mode == "phone":
                # Hold audio requests from this peer for the same web decision.
                # Never open a service early, even if the phone was once trusted.
                self.requests.append(msg)
                return True
            # Existing audio services may resume while we wait for a new phone.
            # They must never choose the source or generate a new pairing prompt.
            known = self.devices.get(address, {})
            if (self.mode == "phone" and address == self.selected["phone"]
                    and known.get("Paired") and known.get("Trusted")):
                return ok
            # Some peers reach audio service authorization without a separate
            # pairing question. Still require approval before choosing a source.
            if self.mode != "phone":
                return reject
        if self.mode not in ("phone", "connect") or self.requests:
            return reject
        if self.mode == "phone" and self.target:
            return reject
        if msg.member == "RequestAuthorization" and self.mode == "connect" and device == self.target:
            return ok
        if msg.member in ("RequestPinCode", "RequestPasskey"):
            self.error = "This device requires manual PIN entry, which is unavailable on the equaliser."
            return reject
        if msg.member not in ("RequestConfirmation", "RequestAuthorization", "AuthorizeService"):
            return reject
        if self.prompt:
            if self.prompt["address"] != address:
                return reject
            if msg.member != "RequestConfirmation":
                self.requests.append(msg)
                return True
        self.ask(address, msg)
        return True  # the browser supplies the reply asynchronously

    async def register(self, default=False):
        # The headless equaliser has no PIN keypad or passkey display. For
        # incoming Just Works requests BlueZ asks us for authorization instead.
        await self.bluez.call("/org/bluez", MANAGER, "RegisterAgent", "os", [AGENT, "NoInputNoOutput"])
        self.agent_active = True
        if default:
            await self.bluez.call("/org/bluez", MANAGER, "RequestDefaultAgent", "o", [AGENT])

    async def scan(self):
        b = self.bluez
        await b.call(self.adapter, ADAPTER, "SetDiscoveryFilter", "a{sv}",
                     [{"Transport": b.variant("s", "bredr")}])
        await b.call(self.adapter, ADAPTER, "StartDiscovery")
        try:
            while time.monotonic() < self.until:
                await asyncio.sleep(.5)
        finally:
            with suppress(RuntimeError, OSError):
                await b.call(self.adapter, ADAPTER, "StopDiscovery")

    async def release_source(self):
        address = self.selected["phone"]
        old = self.devices.get(address)
        if old and self.mode == "phone" and (not old.get("Paired") or old["path"] == self.target):
            # A previously selected device may be pairing again after a lost bond.
            return
        if old and old.get("Connected") and address != self.selected["speaker"]:
            try:
                await self.bluez.call(old["path"], DEVICE, "Disconnect")
            except RuntimeError:
                await self.refresh()
                if self.devices.get(address, {}).get("Connected"):
                    raise
            old["Connected"] = False

    async def switch_source(self, address):
        # Recover an unfinished pairing without requiring the user to remove it.
        if self.devices[address].get("Trusted") is False:
            self.until = time.monotonic() + 90
            self.ask(address)
            while self.prompt and time.monotonic() < self.until:
                await asyncio.sleep(.2)
            if self.prompt:
                raise RuntimeError("Connection request expired. Choose the device again.")
            if not self.target:
                return
            await self.bluez.set_flag(self.target, DEVICE, "Trusted", True)
        if not self.media_ready(address):
            await self.open_source_media(address)
        if address != self.selected["phone"]:
            await self.release_source()
            self.select("phone", address)

    async def open_source_media(self, address):
        d = self.devices[address]
        failure = "Media audio did not open"
        pending = False
        try:
            try:
                await self.bluez.call(d["path"], DEVICE, "ConnectProfile", "s", [SOURCE], timeout=15)
            except BlueZError as exc:
                if exc.reason != "NotAvailable":
                    raise
                # Service discovery can lag a fresh pairing. Ask BlueZ to
                # connect the device, then still verify incoming stereo audio.
                await self.refresh()
                if self.media_ready(address):
                    return
                if not self.saved_source(address):
                    raise
                await self.bluez.call(d["path"], DEVICE, "Connect", timeout=15)
        except (RuntimeError, TimeoutError) as exc:
            failure = str(exc) or "Bluetooth timed out"
            pending = isinstance(exc, BlueZError) and exc.reason == "InProgress"
        # The phone may have started connecting at the same time as the board.
        for attempt in range(21 if pending else 6):
            if attempt:
                await asyncio.sleep(.3)
            await self.refresh()
            if self.media_ready(address):
                return
            if not pending and not self.devices.get(address, {}).get("Connected") and attempt:
                break
        name = d.get("Alias") or d.get("Name") or address
        alias = self.info.get("Alias", "UNO Q")
        self.media_error_for = address
        raise RuntimeError(f"{name} is paired but audio did not connect. Check range and select "
                           f"{alias} for media on that device, then try again. ({failure})")

    async def phone(self):
        # Keep the previous selection on disk until a different device is approved.
        existing = {addr for addr, d in self.devices.items() if d.get("Paired")}
        trusted = {addr for addr in existing if self.devices[addr].get("Trusted")}
        connected = {addr for addr in existing if self.devices[addr].get("Connected")}
        self.declined.clear()
        await self.release_source()
        await self.register(default=True)
        previous = {flag: bool(self.info.get(flag)) for flag in ("Pairable", "Discoverable")}
        adapter = self.adapter
        try:
            for flag in previous:
                await self.bluez.set_flag(adapter, ADAPTER, flag, True)
            while time.monotonic() < self.until:
                # BlueZ can finish pairing without an Agent1 question. Detect
                # a new bond, including a replacement for an old pairing.
                if self.adapter == adapter:
                    existing.intersection_update(a for a, d in self.devices.items() if d.get("Paired"))
                if self.prompt and not self.requests:
                    if not self.devices.get(self.prompt["address"], {}).get("Paired"):
                        self.prompt = None
                if not self.target and not self.prompt and self.adapter == adapter:
                    for addr, d in self.devices.items():
                        unfinished = d.get("Trusted") is False and (
                            addr in trusted or (addr not in connected and d.get("Connected")))
                        if ((addr not in existing or unfinished) and addr not in self.declined
                                and self.saved_source(addr)):
                            self.ask(addr)
                            break
                # Never repeatedly tear down an incoming link. A reconnect alone
                # cannot set target. Only a web approval can choose the new phone.
                if self.target:
                    for addr, d in self.devices.items():
                        if d["path"] == self.target and d.get("Paired"):
                            if addr != self.selected["phone"]:
                                await self.release_source()
                            await self.bluez.set_flag(self.target, DEVICE, "Trusted", True)
                            self.select("phone", addr)
                            return addr
                await asyncio.sleep(.4)
            if self.target:
                raise RuntimeError("Accepted, but pairing did not finish. Check Bluetooth on the other device.")
            if any(addr not in existing and self.saved_source(addr) for addr in self.devices):
                raise RuntimeError("Device paired but not selected. Choose Change → Use to select it.")
            raise RuntimeError("No device selected. If already paired, choose Change → Use or Reconnect.")
        finally:
            # Close the approval window before waiting for D-Bus flag changes.
            self.until = 0
            self.answer(False)
            for flag in reversed(previous):
                with suppress(OSError, RuntimeError, TimeoutError):
                    await self.bluez.set_flag(adapter, ADAPTER, flag, previous[flag])

    async def connect(self, address):
        previous = self.selected["speaker"]
        device = self.devices[address]
        path = self.target = device["path"]
        if not device.get("Paired"):
            await self.register()
            await self.bluez.call(path, DEVICE, "Pair", timeout=55)
        await self.bluez.set_flag(path, DEVICE, "Trusted", True)
        await self.refresh()
        if not self.devices[address].get("Connected"):
            try:
                await self.bluez.call(path, DEVICE, "Connect", timeout=25)
            except RuntimeError:
                await self.refresh()
                if not self.devices.get(address, {}).get("Connected"):
                    raise
        self.select("speaker", address)
        self.retry = time.monotonic() + 15
        old = self.devices.get(previous)
        if previous != address and old and old.get("Connected"):
            await self.bluez.call(old["path"], DEVICE, "Disconnect")

    async def forget(self, address):
        # RemoveDevice disconnects this peer and deletes its BlueZ bond. Only
        # change the saved selection if the adapter accepted the removal.
        device = self.devices[address]
        await self.bluez.call(self.adapter, ADAPTER, "RemoveDevice", "o", [device["path"]])
        self.devices.pop(address, None)
        for role, selected in self.selected.items():
            if selected == address:
                self.select(role, None)
                if role == "speaker":
                    self.retry = 0
                    self.route_status = "Choose a speaker"

    async def perform(self, mode, address):
        try:
            if mode == "scan":
                await self.scan()
            elif mode == "phone":
                address = await self.phone()
                # Pairing only establishes the bond. Give the peer a chance
                # to open A2DP before asking BlueZ to initiate it ourselves.
                self.mode = "source"
                if not self.media_ready(address):
                    await asyncio.sleep(.8)
                    await self.refresh()
                    if not self.saved_source(address):
                        raise RuntimeError("The phone pairing was lost. Check its Bluetooth settings.")
                    if not self.media_ready(address):
                        await self.open_source_media(address)
            elif mode == "source":
                await self.switch_source(address)
            elif mode == "connect":
                await self.connect(address)
            elif mode == "forget":
                await self.forget(address)
            elif mode == "disconnect":
                speaker = self.devices.get(self.selected["speaker"])
                self.select("speaker", None)
                if speaker and speaker.get("Connected"):
                    await self.bluez.call(speaker["path"], DEVICE, "Disconnect")
        except (KeyError, OSError, RuntimeError, TimeoutError) as exc:
            self.error = self.error or str(exc) or "Bluetooth timed out. Try again."
        finally:
            self.answer(False)
            if self.agent_active:
                with suppress(OSError, RuntimeError, TimeoutError):
                    await self.bluez.call("/org/bluez", MANAGER, "UnregisterAgent", "o", [AGENT])
            self.agent_active = False
            self.target = self.mode = self.operation = None
            self.until = 0

    async def action(self, data):
        action = data.get("action")
        address = data.get("address")
        reconnect = action == "reconnect"
        if reconnect:
            role = self.saved_role(address) if isinstance(address, str) else None
            if not role:
                raise ValueError("Choose a saved phone, computer or speaker.")
            action = "source" if role == "phone" else "connect"
        if action in ("approve", "reject"):
            if not self.prompt or data.get("id") != self.prompt["id"]:
                raise ValueError("The pairing request has expired.")
            if self.mode in ("phone", "source") and time.monotonic() >= self.until:
                self.answer(False)
                raise ValueError("The pairing request has expired.")
            self.answer(action == "approve")
            return
        if self.mode == "forget":
            raise ValueError("Wait for the device to be forgotten.")
        waiting = self.mode == "phone" and not self.prompt and not self.target
        if self.mode and (action == "cancel" or (action == "connect" and self.mode == "scan")
                          or (reconnect and waiting)):
            self.operation.cancel()
            with suppress(asyncio.CancelledError):
                await self.operation
            self.mode = self.operation = None
        if action == "cancel":
            return
        if self.mode or not self.adapter:
            raise ValueError("Bluetooth is busy or unavailable.")
        if reconnect and self.saved_role(address) != role:
            raise ValueError("This pairing has changed. Choose a saved device again.")
        if action not in ("scan", "phone", "source", "connect", "disconnect", "forget"):
            raise ValueError("Unknown Bluetooth action.")
        if action == "forget":
            if (data.get("confirm") is not True or not isinstance(address, str)
                    or not self.devices.get(address, {}).get("Paired")):
                raise ValueError("Confirm a saved Bluetooth device to forget.")
        if action == "source" and (not isinstance(address, str) or not self.saved_source(address)):
            raise ValueError("Choose a paired phone or computer.")
        if action == "connect":
            if (not isinstance(address, str) or address == self.selected["phone"]
                    or not (reconnect or is_speaker(self.devices.get(address, {})))):
                raise ValueError("Select a discovered audio device.")
            if not reconnect and self.selected["speaker"] not in (None, address):
                raise ValueError("Disconnect the previous speaker first.")
        self.mode, self.error = action, ""
        self.media_error_for = None
        self.until = time.monotonic() + (90 if action == "phone" else 30)
        self.operation = asyncio.create_task(self.perform(action, address))

    async def step(self):
        await self.refresh()
        speaker = self.selected["speaker"]
        phone = self.selected["phone"]
        device = self.devices.get(speaker, {})
        linked = False
        if not self.adapter:
            self.route_status = self.adapter_issue
        elif self.mode in ("phone", "source"):
            self.route_status = "Changing audio source"
        elif not speaker:
            self.route_status = "Choose a speaker"
        elif not device.get("Connected"):
            self.route_status = "Speaker disconnected"
            if device.get("Paired") and not self.mode and time.monotonic() > self.retry:
                self.retry = time.monotonic() + 25
                await self.action({"action": "connect", "address": speaker})
        elif not self.controller.audio.status["applied"]:
            self.route_status = "Waiting for the EQ"
        else:
            try:
                self.route_status = await asyncio.to_thread(route, phone, speaker)
                linked = self.route_status.startswith(("Speaker linked.", "Linked.", "Playing"))
                if phone and not self.devices.get(phone, {}).get("Connected"):
                    self.route_status = "Connect the selected source to " + self.info.get("Alias", "UNO Q")
            except (RuntimeError, ValueError, KeyError, subprocess.SubprocessError, OSError) as exc:
                self.route_status = f"Checking stereo links: {exc}"
        if not self.mode and (speaker, phone) == (self.selected["speaker"], self.selected["phone"]):
            cues = self.chimes.pending(speaker if device.get("Connected") else None,
                                       phone if self.media_ready(phone) else None,
                                       linked)
            if cues:
                await asyncio.to_thread(chimes.play, *cues)

    async def monitor(self):
        try:
            while True:
                try:
                    if not getattr(self.bluez, "bus", None) or not self.bluez.bus.connected:
                        await self.bluez.open(self.agent)
                    await self.step()
                except Exception as exc:
                    LOG.exception("Bluetooth status update failed")
                    self.info, self.adapter, self.devices = {}, None, {}
                    self.adapter_issue = f"Bluetooth status check failed ({type(exc).__name__}). Retrying…"
                    self.route_status = self.adapter_issue
                    await asyncio.sleep(4)
                await asyncio.sleep(1 if self.mode or self.selected["speaker"] else 4)
        finally:
            if self.operation:
                self.operation.cancel()
                with suppress(asyncio.CancelledError):
                    await self.operation
            if getattr(self.bluez, "bus", None):
                self.bluez.bus.disconnect()
