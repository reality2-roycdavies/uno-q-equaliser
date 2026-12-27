"""Run a single FastAPI worker in the UNO Q audio user's session."""

from contextlib import asynccontextmanager, suppress
import asyncio
from urllib.parse import urlsplit
from pathlib import Path
import logging
import os
from threading import Event, Thread

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from bluetooth_audio import Audio
from controller import Controller, PipeWire, preset
from equaliser import BANDS, MIN_DB, MAX_DB, PRESETS, STEP_DB
from mqtt_bridge import Bridge
from restart import Restart, RestartError, load_code

PORT = int(os.getenv("PORT", "8080"))
URL = os.environ.get("BASE_URL") or "http://unoq-eq.local" + ("" if PORT == 80 else f":{PORT}")
STATIC = Path(__file__).parent / "static"
STATE = Path(os.getenv("STATE_FILE", "/var/lib/unoq-eq/state.json"))


def start_mqtt(eq):
    host = os.getenv("MQTT_HOST")
    if not host:
        return None
    import paho.mqtt.client as mqtt
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="unoq_bt_eq")
    if os.getenv("MQTT_USER"):
        client.username_pw_set(os.environ["MQTT_USER"], os.getenv("MQTT_PASS"))
    bridge = Bridge(client, eq, URL)
    client.connect_async(host, int(os.getenv("MQTT_PORT", "1883")), keepalive=30)
    client.loop_start()
    return bridge


@asynccontextmanager
async def lifespan(app):
    boot = app.state.boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    app.state.restart = Restart(load_code())
    eq = app.state.eq = Controller(STATE, boot, PipeWire())
    stop = Event()

    def monitor():
        while not stop.wait(5):
            eq.reconcile()

    worker = Thread(target=monitor, name="pipewire", daemon=True)
    bridge = start_mqtt(eq)
    worker.start()
    radio = app.state.radio = Audio(STATE.with_name("bluetooth.json"), eq)
    radio_task = asyncio.create_task(radio.monitor())
    try:
        yield
    finally:
        stop.set()
        radio_task.cancel()
        with suppress(asyncio.CancelledError):
            await radio_task
        if bridge:
            bridge.close()
        worker.join(timeout=4)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/")
def page():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json",
                        headers={"Cache-Control": "no-cache"})


@app.get("/api/eq")
def status():
    return app.state.eq.snapshot()


@app.get("/api/bluetooth")
async def radio_status():
    return app.state.radio.public()


@app.post("/api/bluetooth")
async def bluetooth(request: Request, data: dict):
    origin = request.headers.get("origin")
    if (request.headers.get("x-unoq") != "1" or
            (origin and urlsplit(origin).netloc != request.headers.get("host"))):
        raise HTTPException(403, "Use the local equaliser page to pair devices.")
    try:
        await app.state.radio.action(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return app.state.radio.public()


@app.get("/api/controls")
def controls():
    return {"bands": {k: v.frequency_hz for k, v in BANDS.items()}, "presets": list(PRESETS),
            "min": MIN_DB, "max": MAX_DB, "step": STEP_DB, "boot": app.state.boot}


@app.post("/api/restart", status_code=202)
async def restart_board(request: Request, data: dict):
    restart = app.state.restart
    try:
        restart.authorize(request.headers, data)
        await asyncio.to_thread(restart.queue)
    except RestartError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return {"boot": app.state.boot}


def update(data):
    try:
        return app.state.eq.update(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        logging.exception("Saving settings failed")
        raise HTTPException(503, "Could not save settings") from exc


@app.post("/api/eq")
def change(data: dict):
    return update(data)


@app.post("/api/preset")
def apply_preset(data: dict):
    try:
        if data.keys() != {"preset"}:
            raise ValueError("Specify a preset")
        change_set = preset(data["preset"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return update(change_set)


# Serve launcher icons at their conventional root URLs after matching all API routes.
app.mount("/", StaticFiles(directory=STATIC), name="static")


if __name__ == "__main__":
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(app, host="0.0.0.0", port=PORT, access_log=False)
