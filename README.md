<img align="right" src="static/icons/eq-192.png" width="88" alt="S300 EQ icon">

# UNO Q Bluetooth equaliser

Put an Arduino UNO Q between your phone and a Bluetooth speaker to adjust the sound of everything you play. The presets tame the Edifier S300’s bass for late-night listening. The EQ runs on the board, so you can switch music apps or close the web controls and keep the same sound.

**Phone or computer → Bluetooth → UNO Q five-band EQ → Bluetooth → speaker**

The UNO Q uses a single Bluetooth radio for both connections. Its Linux processor runs BlueZ, PipeWire and the web controller. An optional sketch on the STM32 drives the built-in LED matrix with 13 bars showing the signal after equalisation.

[Installation](#install-on-a-uno-q) · [Settings](#personalise-your-board) · [Pairing](#listen-over-bluetooth) · [Home Assistant](GUIDE.md#home-assistant) · [Printable case](case/README.md) · [Forking](#build-your-own-variant)

## What you can adjust

The web app offers 11 presets and five sliders, from −12 to +6 dB in 0.5 dB steps. Changes take effect during playback. These are the control settings for three useful listening comparisons.

| Setting | Sub bass · 45 Hz | Bass · 90 Hz | Low mid · 250 Hz | Mid · 1 kHz | Treble · 6 kHz |
| --- | ---: | ---: | ---: | ---: | ---: |
| Flat (S300) | −3 dB | −4 dB | 0 dB | 0 dB | 0 dB |
| Late Night Bass Cut | −9 dB | −12 dB | −2.5 dB | 0 dB | 0 dB |
| Bypass | 0 dB | 0 dB | 0 dB | 0 dB | 0 dB |

**Flat (S300)** includes the speaker’s bass correction. **Bypass** lets you hear the original signal without losing your settings. If you use a different speaker, start by setting all five sliders to zero and adjust by ear.

On power-up or a Linux restart, the controller loads the saved curve, switches bypass off and retries the selected speaker. No desktop login, browser session or Home Assistant server is required. You may need to reconnect the phone and resume playback.

## Install on a UNO Q

The tested setup uses an Arduino UNO Q running Debian 13, the default `arduino` account (UID 1000), WirePlumber 0.5 and an Edifier S300. Both Bluetooth links have worked together with stereo audio. Reconnection can take a retry. USB speaker output is experimental and the web controls currently route to Bluetooth speakers only.

You’ll need a Linux computer with Git, Bash, Python 3.11 or later and Android Debug Bridge (`adb`), a USB-C data cable and one UNO Q connected over USB. Have the board’s sudo password handy. If it already has Wi-Fi and you like the name **S300-equaliser**, you can skip the settings file.

> **Keep the controller on a trusted local network.** Anyone who can reach the HTTP page can change the EQ and manage Bluetooth pairings. Only the restart action asks for a code. Keep the web and MQTT ports off the public internet.

### 1. Check the board

```sh
git clone https://github.com/reality2-roycdavies/uno-q-equaliser.git
cd uno-q-equaliser
bash scripts/check-usb.sh
```

Check that the report identifies the right board. If the board needs Wi-Fi, [configure it over USB](#personalise-your-board) before continuing. For a fresh board, run `bash scripts/board.sh update` to review available updates. Let any reboot finish and check USB again before continuing. The [first-session guide](BOARD-TEST.md) covers update errors and the audio checks.

### 2. Install the audio filter and controller

Run each command on the Linux computer and check the result before continuing. **The second command reboots the UNO Q.** Keep USB connected and leave the board logged out during that check.

```sh
bash scripts/board.sh audio
bash scripts/board.sh reboot-check
bash scripts/board.sh install
```

The audio setup enables the user audio services at boot and installs the PipeWire filter. The installer adds the controller and local hostname services, then prints a URL and a private restart code. Save the code somewhere private.

Open [unoq-eq.local](http://unoq-eq.local/) on the same network or use the printed IP address and port. If port 80 was busy, use the printed URL with port 8080.

## Personalise your board

Create a private copy of the [settings template](settings.example.toml) on the Linux computer. Run this once in the project directory.

```sh
test -e settings.toml || install -m 600 settings.example.toml settings.toml
```

Edit `settings.toml` with a text editor. For example, this changes the name phones see and keeps the current Wi-Fi connection.

```toml
[bluetooth]
name = "Living Room EQ"

[wifi]
ssid = ''
password = ''
```

To join a WPA Personal network, fill in both Wi-Fi fields. With the USB cable connected, run `bash scripts/board.sh settings`. This can change the board’s IP address. It saves a NetworkManager profile for automatic reconnection. Leaving both fields empty keeps existing networks in place.

**Keep `settings.toml` private.** It stores the password as plain text and Git ignores it. Edit only this copy. The `install`, `matrix` and `rename` commands use the Bluetooth name alone. See the [settings guide](GUIDE.md#board-settings) for details.

## Listen over Bluetooth

1. **Connect the speaker.** Turn the volume down and disconnect any direct phone-to-speaker link. Put the speaker in Bluetooth pairing mode. On the S300, hold the remote’s Bluetooth button until the blue indicator flashes. In the web app, choose **Find speaker → Connect** beside the speaker’s name.
2. **Pair the phone or computer.** Choose **Pair device** or **Change → Pair new device**. Within 90 seconds, select **S300-equaliser** in the device’s Bluetooth settings. Return to the web app, check the name and address, then tap **Accept** for the device you just paired.
3. **Play a track.** Choose **S300-equaliser** as the media output. Look for **Playing** in the web app. Try **Late Night Bass Cut**, then toggle **Bypass** to compare at the same speaker volume.

If you changed the Bluetooth name, use that name wherever this guide says **S300-equaliser**. A low ping signals the speaker connection. Two higher tones signal the source’s media connection. For an already paired device, use **Saved devices → Use** or **Reconnect**. The [pairing guide](GUIDE.md#switching-phones-or-computers) covers changing sources and removing an old pairing.

## Optional extras

| Feature | How to get started |
| --- | --- |
| [LED spectrum display](GUIDE.md#led-spectrum-and-connection-sounds) | Run `bash scripts/board.sh matrix`. **This replaces the board’s STM32 sketch.** Save any sketch you need first. |
| [Home Assistant](GUIDE.md#home-assistant) | Use the [direct Wi-Fi package](home-assistant/s300_eq.yaml) with the board’s local hostname or IP address, or configure MQTT discovery. Both expose five bands, preset and bypass. |
| [Phone or desktop shortcut](GUIDE.md#add-s300-eq-to-a-phone-or-desktop) | Open the controls and choose **Add S300 EQ to this device**. A local HTTP address may support only a browser shortcut. |
| [Restart from a phone](GUIDE.md#restart-from-a-phone) | Choose **Restart UNO Q** and enter the installer’s eight-digit code. Pairings and EQ settings survive the restart. |

### Printable enclosure

[![Rendered UNO Q enclosure parts with three LED window options](case/preview.png)](case/README.md)

The [case guide](case/README.md) includes an adjustable model, individual STLs and an [A4 fit template](case/output/pdf/fit-check.pdf). The [solid-window 3MF](case/UNO-Q-solid.3mf) contains the base, lid and window. Use translucent filament for a diffused spectrum. Fully opaque filament hides the LEDs. Physical fit still needs checking.

Download [the standalone 3D viewer](case/UNO-Q-viewer.html) and open it in a browser to rotate the assembly, separate the parts and try the inserts.

## Troubleshooting

Run these commands from the project directory on the Linux computer with USB connected.

| Symptom | Check |
| --- | --- |
| Paired but no media connection | Run `bash scripts/board.sh phone-check` and try reconnecting during the 30-second trace. |
| Music plays but the sliders have no effect | Run `bash scripts/board.sh audio-owner` during playback. On the tested board, the login screen took ownership of Bluetooth audio. See [how to hand audio back to the EQ](GUIDE.md#if-music-plays-but-the-filter-stays-suspended). |
| Waiting for the Bluetooth adapter | Run `bash scripts/board.sh bluetooth-health`. The [recovery guide](GUIDE.md#restart-from-a-phone) explains when to restart Bluetooth. |
| Web page unavailable | Use the IP address and port printed by the installer. Check that the board and browser are on the same network. |

The scripts save local `unoq-report.*` files. Review and redact names, addresses and other identifying details before sharing a report. Never include the restart code or broker password.

## Build your own variant

Fork this repository and clone your fork. Keep local network settings in `settings.toml` so you can share your changes. For a different speaker, start with the `_s300` correction and `PRESETS` in [equaliser.py](equaliser.py). If you change a filter frequency or type, update [the PipeWire filter](pipewire/10-unoq-eq.conf) as well. Keep the [Home Assistant package](home-assistant/s300_eq.yaml), [dashboard labels](home-assistant/lovelace.yaml) and tests in sync.

[Filter definitions and presets](equaliser.py) · [Bluetooth controller](bluetooth_audio.py) · [Stereo routing](routing.py) · [Web app](static/index.html) · [Home Assistant discovery](mqtt_bridge.py)

Run the tests locally with Python 3 and Node.js. The tests simulate Bluetooth, the browser and MQTT. Additional checks use NumPy, msgpack, PyYAML, Jinja2 and PipeWire’s `pw-config` when available.

```sh
python3 -B -m unittest discover -s tests -v
node tests/pairing-ui.cjs
```

For an existing installation, update the checkout and run `bash scripts/board.sh install` to update the controller without reflashing the matrix. See the [operating guide](GUIDE.md#checks-and-rollback) for service logs and rollback.

## Licence

The [MIT licence](LICENSE) covers the original code, documentation, artwork and enclosure designs in this repository. You can use, modify, redistribute and sell your own variants. Keep the copyright and permission notice with copies or substantial portions of the project.
