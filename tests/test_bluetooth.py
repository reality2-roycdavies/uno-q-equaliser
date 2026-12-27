import asyncio
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch

from bluetooth_audio import A2DP, ADAPTER, Audio, AGENT, BlueZ, BlueZError, DEVICE, MANAGER, SINK, SOURCE, TRANSPORT
from routing import connections

PHONE = "11:22:33:44:55:66"
LAPTOP = "22:33:44:55:66:77"
SPEAKER = "AA:BB:CC:DD:EE:FF"
HCI = "/org/bluez/hci0"


def path(addr):
    return HCI + "/dev_" + addr.replace(":", "_")


def agent_message(member, *args):
    return SimpleNamespace(message_type="call", path=AGENT, sender=":1.33",
                           interface="org.bluez.Agent1", member=member, body=list(args))


def graph():
    result = []
    for i, (name, direction) in enumerate([
        ("bluez_input.11_22_33_44_55_66.0", "out"), ("unoq_eq.input", "in"),
        ("unoq_eq.output", "out"), ("bluez_output.AA_BB_CC_DD_EE_FF.1", "in"),
    ], 1):
        result.append({"id": i, "type": "PipeWire:Interface:Node",
                       "info": {"props": {"node.name": name}}})
        for j, channel in enumerate(("FL", "FR")):
            result.append({"id": i * 10 + j, "type": "PipeWire:Interface:Port",
                           "info": {"props": {"node.id": i, "audio.channel": channel,
                                              "port.direction": direction}}})
    return result


def link(i, a, b):
    return {"id": i, "type": "PipeWire:Interface:Link",
            "info": {"output-port-id": a, "input-port-id": b, "state": "active"}}


class RoutingTests(unittest.TestCase):
    def test_chain(self):
        g = graph()
        pairs = [(30,40), (31,41), (10,20), (11,21)]
        self.assertEqual(connections(g, PHONE, SPEAKER)[1], pairs)
        self.assertEqual(connections(g, None, SPEAKER)[1], pairs[:2])
        self.assertEqual(connections(g, PHONE, PHONE)[1], [])
        g.extend(link(i, *pair) for i, pair in enumerate(pairs, 50))
        self.assertEqual(connections(g, PHONE, SPEAKER), ("Playing", []))
        g.append(link(57, 10, 40))
        with self.assertRaises(RuntimeError):
            connections(g, PHONE, SPEAKER)


class RadioTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.eq = Mock()
        self.eq.audio.status = {"applied": True}
        self.radio = Audio(Path(tmp.name) / "radio.json", self.eq)
        self.b = self.radio.bluez = Mock(owner=":1.33")
        self.b.kind.METHOD_CALL = "call"
        self.b.msg.new_method_return.return_value = "accepted"
        self.b.msg.new_error.return_value = "rejected"
        def connect(device, interface, member, *args, **kwargs):
            if member == "ConnectProfile":
                self.b.objects.return_value[device].update(Connected=True, SourceMedia=True)
        def set_flag(device, interface, name, value):
            if interface == DEVICE:
                props = self.b.objects.return_value[device]
                props[name] = value
        self.b.call = AsyncMock(side_effect=connect)
        self.b.set_flag = AsyncMock(side_effect=set_flag)
        self.b.objects = AsyncMock(return_value={
            HCI: {"Powered": True, "Alias": "Board"},
            path(SPEAKER): {"Adapter": HCI, "Address": SPEAKER, "UUIDs": [SINK],
                            "Alias": "S300", "Paired": False},
            path(PHONE): {"Adapter": HCI, "Address": PHONE, "Alias": "Phone"},
        })
        await self.radio.refresh()

    def bond(self, address):
        self.radio.devices[address]["Paired"] = True
        self.b.objects.return_value[path(address)]["Paired"] = True

    async def test_adapter_status_recovers_without_losing_selection(self):
        r = self.radio
        r.select("phone", PHONE)
        adapter = self.b.objects.return_value.pop(HCI)
        await r.step()
        self.assertFalse(r.public()["ready"])
        self.assertIn("cannot find", r.public()["adapter_issue"])
        adapter["Powered"] = False
        self.b.objects.return_value[HCI] = adapter
        await r.step()
        self.assertIn("powered off", r.public()["adapter_issue"])
        adapter["Powered"] = True
        await r.step()
        self.assertTrue(r.public()["ready"])
        self.assertFalse(r.public()["adapter_issue"])
        self.assertEqual(r.public()["phone"]["address"], PHONE)

    async def test_scan_pair_save_and_reconnect(self):
        r = self.radio
        await r.action({"action":"scan"})
        await asyncio.sleep(.01)
        self.assertEqual([d["name"] for d in r.public()["speakers"]], ["S300"])
        await r.action({"action":"connect", "address":SPEAKER})
        await r.operation
        self.b.call.assert_any_await("/org/bluez", MANAGER, "RegisterAgent", "os",
                                     [AGENT, "NoInputNoOutput"])
        self.b.call.assert_any_await(HCI, "org.bluez.Adapter1", "StopDiscovery")
        self.b.call.assert_any_await(path(SPEAKER), DEVICE, "Pair", timeout=55)
        self.b.call.assert_any_await(path(SPEAKER), DEVICE, "Connect", timeout=25)
        self.assertEqual(Audio(r.path, self.eq).selected["speaker"], SPEAKER)
        self.b.objects.return_value[path(SPEAKER)]["Paired"] = True
        r.retry = 0
        await r.step()
        await r.operation
        self.assertEqual([x.args[2] for x in self.b.call.await_args_list].count("Pair"), 1)
        await r.action({"action":"disconnect"})
        await r.operation
        self.assertIsNone(r.selected["speaker"])

    async def test_speaker_tap_authorizes_only_selected_speaker(self):
        r = self.radio
        async def pairing(path_arg, interface, member, *args, **kwargs):
            if member != "Pair":
                return
            self.assertEqual(path_arg, path(SPEAKER))
            self.assertEqual(r.agent(agent_message("RequestAuthorization", path(PHONE))), "rejected")
            self.assertEqual(r.agent(agent_message("RequestAuthorization", path_arg)), "accepted")
            self.assertEqual(r.agent(agent_message("AuthorizeService", path_arg, SINK)), "accepted")
            self.assertIsNone(r.public()["prompt"])
        self.b.call.side_effect = pairing
        await r.action({"action": "connect", "address": SPEAKER})
        await r.operation
        self.assertEqual(r.selected["speaker"], SPEAKER)
        self.b.call.assert_any_await(path(SPEAKER), DEVICE, "Pair", timeout=55)

    async def test_saved_speaker_connect_without_scanning_or_pairing(self):
        r = self.radio
        self.b.objects.return_value[path(SPEAKER)]["Paired"] = True
        await r.refresh()
        self.assertEqual(r.public()["speakers"][0]["address"], SPEAKER)
        await r.action({"action": "connect", "address": SPEAKER})
        await r.operation
        self.b.call.assert_awaited_once_with(path(SPEAKER), DEVICE, "Connect", timeout=25)

    async def test_phone_request(self):
        r = self.radio
        await r.action({"action":"phone"})
        await asyncio.sleep(.01)
        msg = SimpleNamespace(message_type="call", path=AGENT, sender=":1.33",
                              interface="org.bluez.Agent1", member="RequestConfirmation",
                              body=[path(PHONE), 42])
        self.assertIs(r.agent(msg), True)
        self.assertEqual(r.public()["prompt"]["code"], "000042")
        with self.assertRaises(ValueError):
            await r.action({"action":"approve","id":"expired"})
        await r.action({"action":"approve","id":r.prompt["id"]})
        self.b.bus.send.assert_called_with("accepted")
        self.bond(PHONE)
        await asyncio.wait_for(r.operation, 2)
        self.assertEqual(r.selected["phone"], PHONE)
        self.b.set_flag.assert_any_await(HCI, "org.bluez.Adapter1", "Discoverable", False)
        self.assertEqual(r.agent(msg), "rejected")

    async def start_pairing(self):
        r = self.radio
        await r.action({"action": "phone"})
        self.addAsyncCleanup(r.action, {"action": "cancel"})
        await asyncio.sleep(.01)
        self.b.call.assert_any_await("/org/bluez", MANAGER, "RegisterAgent", "os",
                                     [AGENT, "NoInputNoOutput"])
        self.b.call.assert_any_await("/org/bluez", MANAGER, "RequestDefaultAgent", "o", [AGENT])
        return r

    async def test_no_code_single_device_approval(self):
        r = await self.start_pairing()
        msg = agent_message("RequestAuthorization", path(PHONE))
        self.assertIs(r.agent(msg), True)
        prompt = r.public()["prompt"]
        self.assertIsNone(prompt["code"])
        self.assertEqual(prompt["address"], PHONE)
        r.devices[PHONE]["Alias"] = "Updated name"
        self.assertEqual(r.public()["prompt"]["name"], "Updated name")
        self.assertEqual(r.agent(agent_message("RequestAuthorization", path(LAPTOP))), "rejected")
        self.assertEqual(r.prompt["id"], prompt["id"])
        self.b.bus.send.assert_not_called()
        await r.action({"action": "approve", "id": prompt["id"]})
        self.b.bus.send.assert_called_once_with("accepted")
        self.assertTrue(r.public()["finishing"])
        self.assertIsNone(r.selected["phone"])
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(PHONE), SOURCE)), "accepted")
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(LAPTOP), SOURCE)), "rejected")
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(PHONE), "other")), "rejected")
        with self.assertRaises(ValueError):
            await r.action({"action": "approve", "id": prompt["id"]})
        self.bond(PHONE)
        await asyncio.wait_for(r.operation, 2)
        self.assertEqual(r.selected["phone"], PHONE)
        self.assertFalse(r.public()["finishing"])

    async def test_service_only_prompt_can_be_declined(self):
        r = await self.setup_sources(True)
        await self.start_pairing()
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(LAPTOP), "other")), "rejected")
        self.assertIsNone(r.prompt)
        self.assertIs(r.agent(agent_message("AuthorizeService", path(LAPTOP), SOURCE)), True)
        self.assertIsNone(r.prompt["code"])
        await r.action({"action": "reject", "id": r.prompt["id"]})
        self.b.bus.send.assert_called_once_with("rejected")
        self.assertIsNone(r.prompt)
        self.assertIsNone(r.target)
        self.assertEqual(r.selected["phone"], PHONE)
        self.assertFalse(any(c.args[2] == "Trusted" for c in self.b.set_flag.await_args_list))

    async def test_incoming_a2dp_during_confirmation_uses_same_decision(self):
        r = await self.start_pairing()
        confirm = agent_message("RequestConfirmation", path(PHONE), 42)
        self.assertIs(r.agent(confirm), True)
        token = r.prompt["id"]
        audio = agent_message("AuthorizeService", path(PHONE), "0000110d-0000-1000-8000-00805f9b34fb")
        self.assertIs(r.agent(audio), True)
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(LAPTOP), A2DP)), "rejected")
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(PHONE), "other")), "rejected")
        self.assertEqual(r.prompt["code"], "000042")
        self.b.bus.send.assert_not_called()
        await r.action({"action": "approve", "id": token})
        self.assertEqual([c.args[0] for c in self.b.bus.send.call_args_list], ["accepted", "accepted"])
        self.assertEqual(r.agent(audio), "accepted")
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(LAPTOP), A2DP)), "rejected")

    async def test_decline_rejects_pending_audio_and_pairing(self):
        r = await self.start_pairing()
        self.assertIs(r.agent(agent_message("RequestAuthorization", path(PHONE))), True)
        audio = agent_message("AuthorizeService", path(PHONE), A2DP)
        self.assertIs(r.agent(audio), True)
        await r.action({"action": "reject", "id": r.prompt["id"]})
        self.assertEqual([c.args[0] for c in self.b.bus.send.call_args_list], ["rejected", "rejected"])
        self.assertEqual(r.agent(audio), "rejected")
        self.assertIsNone(r.target)

    async def test_repair_selected_source_if_board_lost_bond(self):
        r = self.radio
        r.select("phone", PHONE)
        r.devices[PHONE].update(Connected=True, Paired=False)
        await self.start_pairing()
        self.assertIs(r.agent(agent_message("RequestAuthorization", path(PHONE))), True)
        await r.action({"action": "approve", "id": r.prompt["id"]})
        self.bond(PHONE)
        await asyncio.wait_for(r.operation, 2)
        self.assertFalse(any(c.args[2] == "Disconnect" for c in self.b.call.await_args_list))
        self.b.set_flag.assert_any_await(path(PHONE), DEVICE, "Trusted", True)

    async def test_cancel_and_expiry_invalidate_pending_approval(self):
        r = await self.start_pairing()
        msg = agent_message("RequestAuthorization", path(PHONE))
        self.assertIs(r.agent(msg), True)
        old_id = r.prompt["id"]
        self.assertEqual(r.agent(agent_message("Cancel")), "accepted")
        self.assertIsNone(r.public()["prompt"])
        self.assertIs(r.agent(msg), True)
        with self.assertRaises(ValueError):
            await r.action({"action": "approve", "id": old_id})
        r.until = 0
        with self.assertRaises(ValueError):
            await r.action({"action": "approve", "id": r.prompt["id"]})
        self.assertEqual(r.agent(msg), "rejected")
        self.b.bus.send.assert_called_once_with("rejected")
        self.assertIsNone(r.target)

    async def setup_sources(self, paired):
        r = self.radio
        devices = self.b.objects.return_value
        devices[path(SPEAKER)].update(Paired=True, Connected=True)
        devices[path(PHONE)].update(Paired=True, Connected=True, UUIDs=[SOURCE])
        devices[path(LAPTOP)] = {"Adapter": HCI, "Address": LAPTOP, "Alias": "Laptop",
                                 "Paired": paired, "Icon": "computer"}
        r.select("speaker", SPEAKER)
        r.select("phone", PHONE)
        await r.refresh()
        return r

    async def test_pair_new_ignores_old_reconnect(self):
        r = await self.setup_sources(False)
        await r.action({"action": "phone"})
        await asyncio.sleep(.01)
        self.b.call.assert_any_await(path(PHONE), DEVICE, "Disconnect")
        self.assertEqual([d["address"] for d in r.public()["phones"]], [PHONE])
        with patch("bluetooth_audio.route") as route:
            await r.step()  # BlueZ reports the old phone connected again.
            route.assert_not_called()
        r.devices[PHONE]["Trusted"] = True
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(PHONE), SOURCE)), "accepted")
        await asyncio.sleep(.5)  # longer than a pairing loop iteration
        self.assertEqual([c.args[0] for c in self.b.call.await_args_list
                          if c.args[2] == "Disconnect"], [path(PHONE)])
        self.assertIsNone(r.prompt)
        self.assertIsNone(r.target)
        msg = agent_message("RequestConfirmation", path(LAPTOP), 654321)
        self.assertIs(r.agent(msg), True)
        self.assertFalse(r.error)
        self.assertEqual(r.prompt["name"], "Laptop")
        self.assertEqual(r.selected["phone"], PHONE)
        await r.action({"action": "approve", "id": r.prompt["id"]})
        self.bond(LAPTOP)
        await asyncio.wait_for(r.operation, 2)
        self.assertEqual(Audio(r.path, self.eq).selected, {"phone": LAPTOP, "speaker": SPEAKER})
        disconnected = [c.args[0] for c in self.b.call.await_args_list if c.args[2] == "Disconnect"]
        self.assertEqual(disconnected, [path(PHONE), path(PHONE)])
        self.b.set_flag.assert_any_await(path(LAPTOP), DEVICE, "Trusted", True)

    async def test_saved_phone_request_still_gets_popup_without_disconnect_loop(self):
        r = await self.setup_sources(True)
        r.devices[PHONE].update(Connected=False, Trusted=True)
        await self.start_pairing()
        r.devices[PHONE]["Connected"] = True
        self.assertIs(r.agent(agent_message("RequestAuthorization", path(PHONE))), True)
        await asyncio.sleep(.5)
        self.assertEqual(r.public()["prompt"]["address"], PHONE)
        await r.action({"action": "approve", "id": r.prompt["id"]})
        await asyncio.wait_for(r.operation, 2)
        self.assertFalse(any(c.args[2] == "Disconnect" for c in self.b.call.await_args_list))
        self.assertTrue(r.devices[PHONE]["Connected"])

    async def test_forget_only_the_chosen_device(self):
        r = await self.setup_sources(True)
        self.assertEqual({p["address"] for p in r.public()["paired"]}, {SPEAKER, PHONE, LAPTOP})
        for address in (LAPTOP, PHONE, SPEAKER):
            self.b.call.reset_mock()
            await r.action({"action": "forget", "address": address, "confirm": True})
            await r.operation
            self.b.call.assert_awaited_once_with(HCI, ADAPTER, "RemoveDevice", "o", [path(address)])
            self.assertNotIn(address, [p["address"] for p in r.public()["paired"]])
            self.assertEqual(Audio(r.path, self.eq).selected,
                             {"speaker": None if address == SPEAKER else SPEAKER,
                              "phone": PHONE if address == LAPTOP else None})

    async def test_forget_requires_confirmed_saved_device(self):
        r = await self.setup_sources(False)
        for address, confirm in [(None, True), (LAPTOP, True), (PHONE, "true"),
                                 (PHONE, False), (path(PHONE), True), ([], True)]:
            with self.assertRaises(ValueError):
                await r.action({"action": "forget", "address": address, "confirm": confirm})
        self.b.call.assert_not_awaited()
        await self.start_pairing()
        with self.assertRaises(ValueError):
            await r.action({"action": "forget", "address": PHONE, "confirm": True})
        self.assertEqual(r.mode, "phone")

    async def test_failed_removal_keeps_selection(self):
        r = await self.setup_sources(True)
        self.b.call.side_effect = RuntimeError("RemoveDevice failed")
        await r.action({"action": "forget", "address": PHONE, "confirm": True})
        await r.operation
        self.assertIn("RemoveDevice", r.error)
        self.assertTrue(r.public()["phone"]["paired"])
        self.assertEqual(Audio(r.path, self.eq).selected["phone"], PHONE)

    async def test_cancel_keeps_saved_source_and_closes_pairing(self):
        r = await self.setup_sources(False)
        await r.action({"action": "phone"})
        await asyncio.sleep(.01)
        await r.action({"action": "cancel"})
        self.assertEqual(Audio(r.path, self.eq).selected["phone"], PHONE)
        self.assertIsNone(r.mode)
        self.b.set_flag.assert_any_await(HCI, "org.bluez.Adapter1", "Discoverable", False)
        with self.assertRaises(ValueError):
            await r.action({"action": "source", "address": LAPTOP})

    async def test_saved_source_switch(self):
        r = await self.setup_sources(True)
        self.assertEqual({d["address"] for d in r.public()["phones"]}, {PHONE, LAPTOP})
        with self.assertRaises(ValueError):
            await r.action({"action": "source", "address": SPEAKER})
        await r.action({"action": "source", "address": LAPTOP})
        await r.operation
        self.b.call.assert_any_await(path(PHONE), DEVICE, "Disconnect")
        self.b.call.assert_any_await(path(LAPTOP), DEVICE, "ConnectProfile", "s", [SOURCE], timeout=15)
        self.assertEqual([c.args[2] for c in self.b.call.await_args_list], ["ConnectProfile", "Disconnect"])
        self.assertEqual(r.selected["phone"], LAPTOP)
        self.assertEqual(r.selected["speaker"], SPEAKER)
        self.b.set_flag.assert_not_awaited()
        await r.action({"action": "source", "address": PHONE})
        await r.operation
        self.assertEqual(r.selected["phone"], PHONE)

    async def test_new_bond_without_agent_can_be_approved(self):
        r = await self.setup_sources(False)
        await self.start_pairing()
        self.b.objects.return_value[path(LAPTOP)].update(Paired=True, Connected=True)
        await r.refresh()
        await asyncio.sleep(.5)
        prompt = r.public()["prompt"]
        self.assertTrue(prompt["already_paired"])
        self.assertEqual(prompt["address"], LAPTOP)
        self.assertEqual(r.selected["phone"], PHONE)
        await r.action({"action": "approve", "id": prompt["id"]})
        await asyncio.wait_for(r.operation, 2)
        self.assertIsNone(r.mode)
        self.assertIsNone(r.public()["prompt"])
        self.assertEqual(Audio(r.path, self.eq).selected, {"speaker": SPEAKER, "phone": LAPTOP})
        self.b.bus.send.assert_not_called()
        self.b.set_flag.assert_any_await(path(LAPTOP), DEVICE, "Trusted", True)
        self.b.set_flag.assert_any_await(HCI, ADAPTER, "Pairable", False)
        self.b.call.assert_any_await(path(LAPTOP), DEVICE, "ConnectProfile", "s", [SOURCE], timeout=15)
        self.assertTrue(r.public()["phone"]["source_media"])
        self.assertFalse(r.error)

    async def test_phone_opens_media_while_pairing_finishes(self):
        r = await self.start_pairing()
        self.assertIs(r.agent(agent_message("RequestAuthorization", path(PHONE))), True)
        await r.action({"action": "approve", "id": r.prompt["id"]})
        self.bond(PHONE)
        self.b.objects.return_value[path(PHONE)].update(Paired=True, Connected=True, SourceMedia=True)
        await asyncio.wait_for(r.operation, 3)
        self.assertFalse(r.error)
        self.assertTrue(r.media_ready(PHONE))
        self.assertFalse(any(c.args[2] in ("ConnectProfile", "Disconnect") for c in self.b.call.await_args_list))

    async def test_decline_new_bond_does_not_ask_again_or_select_it(self):
        r = await self.setup_sources(False)
        await self.start_pairing()
        self.bond(LAPTOP)
        await asyncio.sleep(.5)
        await r.action({"action": "reject", "id": r.prompt["id"]})
        await asyncio.sleep(.5)
        self.assertEqual(r.agent(agent_message("AuthorizeService", path(LAPTOP), SOURCE)), "rejected")
        self.assertIsNone(r.prompt)
        self.assertEqual(r.selected["phone"], PHONE)
        self.assertFalse(any(c.args[2] == "Trusted" for c in self.b.set_flag.await_args_list))

    async def test_late_service_request_joins_existing_prompt(self):
        r = await self.start_pairing()
        self.bond(PHONE)
        await asyncio.sleep(.5)
        token = r.prompt["id"]
        self.assertEqual(r.agent(agent_message("RequestAuthorization", path(LAPTOP))), "rejected")
        self.assertIs(r.agent(agent_message("AuthorizeService", path(PHONE), SOURCE)), True)
        self.assertEqual(r.prompt["id"], token)
        await r.action({"action": "approve", "id": token})
        await asyncio.wait_for(r.operation, 2)
        self.b.bus.send.assert_called_once_with("accepted")
        self.assertEqual(r.selected["phone"], PHONE)

    async def test_choose_saved_source_while_waiting_without_new_pairing(self):
        r = await self.setup_sources(True)
        await self.start_pairing()
        roles = {d["address"]: d["role"] for d in r.public()["paired"]}
        self.assertEqual(roles, {PHONE: "phone", LAPTOP: "phone", SPEAKER: "speaker"})
        with self.assertRaises(ValueError):
            await r.action({"action": "reconnect", "address": "unknown"})
        self.assertEqual(r.mode, "phone")
        await r.action({"action": "reconnect", "address": LAPTOP})
        await r.operation
        self.assertEqual(r.selected, {"speaker": SPEAKER, "phone": LAPTOP})
        self.b.call.assert_any_await(path(LAPTOP), DEVICE, "ConnectProfile", "s", [SOURCE], timeout=15)
        self.b.set_flag.assert_any_await(HCI, ADAPTER, "Discoverable", False)

    async def test_reconnect_saved_speaker_keeps_phone(self):
        r = await self.setup_sources(True)
        self.b.objects.return_value[path(SPEAKER)]["Connected"] = False
        await r.refresh()
        await r.action({"action":"reconnect", "address": SPEAKER})
        await r.operation
        self.b.call.assert_awaited_once_with(path(SPEAKER), DEVICE, "Connect", timeout=25)
        self.assertEqual(r.selected, {"speaker": SPEAKER, "phone": PHONE})

    async def test_reconnect_connected_phone_reopens_audio_without_touching_speaker(self):
        r = await self.setup_sources(True)
        await r.action({"action": "source", "address": PHONE})
        await r.operation
        self.assertEqual([call.args for call in self.b.call.await_args_list], [
            (path(PHONE), DEVICE, "ConnectProfile", "s", [SOURCE]),
        ])
        self.assertEqual(r.selected, {"phone": PHONE, "speaker": SPEAKER})
        self.assertTrue(r.devices[SPEAKER]["Connected"])

    async def test_idle_transport_belongs_to_the_phone(self):
        bluez = BlueZ()
        def variant(value):
            return SimpleNamespace(value=value)
        objects = {}
        for address, uuid in ((PHONE, SINK), (SPEAKER, SOURCE)):
            device = path(address)
            objects[device + "/sep1/fd2"] = {TRANSPORT: {
                "Device": variant(device), "UUID": variant(uuid), "State": variant("idle")}}
            objects[device] = {DEVICE: {"Connected": variant(True)}}
        bluez.call = AsyncMock(return_value=[objects])
        result = await bluez.objects()
        self.assertTrue(result[path(PHONE)]["SourceMedia"])
        self.assertNotIn("SourceMedia", result[path(SPEAKER)])

    async def test_saved_untrusted_device_prompts_then_keeps_idle_media(self):
        r = await self.setup_sources(True)
        r.devices[PHONE].update(Trusted=False, SourceMedia=True)
        await r.action({"action": "reconnect", "address": PHONE})
        await asyncio.sleep(.01)
        prompt = r.public()["prompt"]
        self.assertTrue(prompt["already_paired"])
        self.assertEqual(prompt["address"], PHONE)
        self.b.set_flag.assert_not_awaited()
        await r.action({"action": "approve", "id": prompt["id"]})
        await asyncio.wait_for(r.operation, 2)
        self.b.set_flag.assert_awaited_once_with(path(PHONE), DEVICE, "Trusted", True)
        self.b.call.assert_not_awaited()
        self.assertTrue(r.public()["phone"]["source_media"])
        self.assertIsNone(r.prompt)

    async def test_decline_unfinished_saved_source_keeps_current_phone(self):
        r = await self.setup_sources(True)
        r.devices[LAPTOP]["Trusted"] = False
        await r.action({"action": "source", "address": LAPTOP})
        await asyncio.sleep(.01)
        await r.action({"action": "reject", "id": r.prompt["id"]})
        await asyncio.wait_for(r.operation, 2)
        self.assertEqual(r.selected["phone"], PHONE)
        self.b.call.assert_not_awaited()
        self.b.set_flag.assert_not_awaited()

    async def test_same_address_bond_replaced_without_agent(self):
        r = await self.setup_sources(True)
        r.devices[PHONE]["Trusted"] = True
        await self.start_pairing()
        r.devices[PHONE].update(Trusted=False, Connected=True)
        await asyncio.sleep(.5)
        self.assertEqual(r.prompt["address"], PHONE)
        self.assertTrue(r.prompt["already_paired"])

    async def test_unreachable_source_keeps_current_phone_and_reports_why(self):
        r = await self.setup_sources(True)
        self.b.call.side_effect = RuntimeError("Host is down")
        await r.action({"action": "reconnect", "address": LAPTOP})
        await r.operation
        self.assertIn("Host is down", r.error)
        self.assertIn("Laptop", r.error)
        self.assertEqual(Audio(r.path, self.eq).selected["phone"], PHONE)
        self.assertTrue(r.devices[PHONE]["Connected"])
        self.b.call.assert_awaited_once_with(path(LAPTOP), DEVICE, "ConnectProfile", "s", [SOURCE], timeout=15)

    async def test_control_connection_alone_does_not_switch_source(self):
        r = await self.setup_sources(True)
        self.b.call.side_effect = None
        self.b.objects.return_value[path(LAPTOP)]["Connected"] = True
        await r.action({"action": "source", "address": LAPTOP})
        await r.operation
        self.assertIn("Media audio", r.error)
        self.assertEqual(r.selected["phone"], PHONE)
        self.b.objects.return_value[path(LAPTOP)]["SourceMedia"] = True
        await r.refresh()
        self.assertFalse(r.error)
        self.assertEqual(r.selected["phone"], PHONE)

    async def test_unavailable_profile_tries_device_connection(self):
        r = await self.setup_sources(True)
        def connect(device, interface, member, *args, **kwargs):
            if member == "ConnectProfile":
                raise BlueZError(member, SimpleNamespace(error_name="org.bluez.Error.NotAvailable", body=[]))
            if member == "Connect":
                self.b.objects.return_value[device].update(Connected=True, SourceMedia=True)
        self.b.call.side_effect = connect
        await r.action({"action": "source", "address": LAPTOP})
        await r.operation
        self.assertFalse(r.error)
        self.assertEqual(r.selected["phone"], LAPTOP)
        self.assertEqual([c.args[2] for c in self.b.call.await_args_list],
                         ["ConnectProfile", "Connect", "Disconnect"])

    async def test_incoming_connection_in_progress_waits_for_media(self):
        r = await self.setup_sources(True)
        self.b.call.side_effect = BlueZError("ConnectProfile", SimpleNamespace(
            error_name="org.bluez.Error.InProgress", body=[]))
        await r.action({"action": "source", "address": PHONE})
        await asyncio.sleep(.5)
        self.b.objects.return_value[path(PHONE)].update(Connected=True, SourceMedia=True)
        await r.operation
        self.assertFalse(r.error)
        self.assertTrue(r.media_ready(PHONE))
        self.assertEqual(self.b.call.await_count, 1)

    async def test_unknown_and_failed_pairing(self):
        r = self.radio
        with self.assertRaises(ValueError):
            await r.action({"action":"connect","address":PHONE})
        self.b.call.side_effect = RuntimeError("Pairing rejected")
        await r.action({"action":"connect","address":SPEAKER})
        await r.operation
        self.assertIn("rejected",r.error)
        self.assertIsNone(r.selected["speaker"])
        self.b.set_flag.assert_not_awaited()

    async def test_never_link_before_eq_ready(self):
        self.radio.select("speaker", SPEAKER)
        self.b.objects.return_value[path(SPEAKER)]["Connected"] = True
        self.eq.audio.status["applied"] = False
        with patch("bluetooth_audio.route") as route:
            await self.radio.step()
            route.assert_not_called()
