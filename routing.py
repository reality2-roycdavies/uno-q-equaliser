"""Connect only the selected Bluetooth endpoints through the stereo filter."""
import json
import subprocess


def command(*args):
    return subprocess.check_output(args, timeout=5, text=True)


def address_in(props, address):
    if not address:
        return False
    normalized = address.upper().replace(":", "_")
    return any(normalized in str(props.get(k, "")).upper().replace(":", "_")
               for k in ("api.bluez5.address", "node.name", "device.name", "api.bluez5.path"))


def connections(graph, phone, speaker):
    def objects(kind):
        return {o["id"]: o["info"] for o in graph if o["type"] == "PipeWire:Interface:" + kind}

    devices = objects("Device")
    nodes = objects("Node")
    ports = objects("Port")
    links = objects("Link")
    selected = {}
    for i, info in nodes.items():
        props = info["props"]
        name = props.get("node.name", "")
        device = devices.get(int(props.get("device.id") or -1), {}).get("props", {})
        if name in ("unoq_eq.input", "unoq_eq.output"):
            tag = name
        elif name.startswith("bluez_input.") and (address_in(props, phone) or address_in(device, phone)):
            tag = "phone"
        elif name.startswith("bluez_output.") and (address_in(props, speaker) or address_in(device, speaker)):
            tag = "speaker"
        else:
            continue
        stereo = {}
        for pid, port in ports.items():
            p = port["props"]
            channel = p.get("audio.channel")
            direction = "out" if tag in ("phone", "unoq_eq.output") else "in"
            if (str(p.get("node.id")) == str(i) and p.get("port.direction") == direction
                    and channel in ("FL", "FR") and not p.get("port.monitor")):
                stereo[channel] = pid
        if len(stereo) != 2:
            continue
        if tag in selected:
            raise RuntimeError(f"More than one stereo node for {tag}. Inspect the graph.")
        selected[tag] = stereo
    for tag in ("unoq_eq.input", "unoq_eq.output", "speaker"):
        if tag not in selected:
            return f"Waiting for {tag} stereo ports", []
    paths = [("unoq_eq.output", "speaker")]
    if "phone" in selected:
        paths.append(("phone", "unoq_eq.input"))
    expected = [(selected[src][ch], selected[dest][ch]) for src, dest in paths for ch in ("FL", "FR")]
    current = {(link["output-port-id"], link["input-port-id"]): link["state"]
               for link in links.values()}
    for pair in current:
        if pair[0] in {a for a, b in expected} and pair not in expected:
            raise RuntimeError("An outgoing port already has another route. Stop playback and inspect the report.")
    missing = [pair for pair in expected if pair not in current]
    if missing:
        return "Linking the stereo ports", missing
    if "phone" not in selected:
        return ("Speaker linked. Start playback on your phone" if phone else "Speaker linked. Pair your phone"), []
    if all(current[pair] == "active" for pair in expected):
        return "Playing", []
    return "Linked. Start or resume playback on the phone", []


def route(phone, speaker):
    graph = json.loads(command("pw-dump"))
    status, missing = connections(graph, phone, speaker)
    for out_id, in_id in missing:
        command("pw-link", str(out_id), str(in_id))
    return status
