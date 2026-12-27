# UNO Q equaliser operating guide

[Project overview and first installation](README.md) · [Bluetooth](#listen-over-bluetooth) · [LED matrix](#led-spectrum-and-connection-sounds) · [Home Assistant](#home-assistant) · [Rollback](#checks-and-rollback)

## Install from a Linux computer

Use the project directory and connect one UNO Q via USB. The scripts target the detected USB serial. This setup is for the tested Debian 13 image, with user `arduino` (UID 1000), WirePlumber 0.5, and Wi-Fi on `wlan0`. For a new board follow [the first-session instructions](BOARD-TEST.md) through the audio and reboot checks. For an update to a working installation, run just the install command below.

```sh
bash scripts/board.sh install
```

Provide the board's sudo password in the terminal if asked. The installer uses Debian packages in a Python environment with system packages enabled. It installs the controller under `/opt/unoq-eq`, enables two system services and checks the API, page and filter. It preserves existing settings and credentials on subsequent runs. It tries HTTP port 80 first and falls back to 8080 when 80 is occupied. Use the printed IP or `unoq-eq.local` URL on the local network. The alias follows the board's Wi-Fi IPv4 address and leaves its original name intact.

The controller has no web authentication. Use a trusted LAN and keep the web and MQTT ports private. The service starts before Wi-Fi connects. A missing speaker or broker does not block local filter control. A missing PipeWire filter shows as pending and the most recent curve is retried every five seconds.

## Add S300 EQ to a phone or desktop

Open [the controller](http://unoq-eq.local/) on the same network as the UNO Q. Use the printed URL if the installer selected port 8080. Choose **Add S300 EQ to this device** at the bottom of the page, or **Install S300 EQ** when offered.

- On iPhone or iPad, use Safari’s **Share → Add to Home Screen**. Enable **Open as Web App** if shown.
- On Android at the board’s local HTTP address, use **⋮ → Install and create shortcut → Create shortcut** in Brave or Chrome. Some versions call the menu **Add to Home screen**. If Install says “This app cannot be installed”, the shortcut option can still work. It may launch in a browser tab.
- On Mac, choose **Share → Add to Dock** in Safari. On Windows and Linux, look for **Install page as app** or **Create shortcut** in Chrome or Edge.

The default local HTTP address may only give you a shortcut that opens a browser tab. Browsers that require a [secure origin for installation](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable) need a trusted HTTPS address. If you already use a private HTTPS reverse proxy, serve the controller at the root of its own hostname and preserve the original Host header for Bluetooth actions. Keep access private. Controls require a live connection to the board.

The installer checks the manifest and icons. To regenerate the icons after editing [the source SVG](static/icons/equaliser.svg), run `python3 scripts/build-icons.py` on a development machine with `rsvg-convert`. The PNG and ICO files ship with the app.

## LED spectrum and connection sounds

With the UNO Q connected over USB, run `bash scripts/board.sh matrix`. Over Wi-Fi with SSH enabled, use `bash scripts/board.sh matrix unoq-eq.local` instead. Keep the board powered. This installs the current controller, **replaces the STM32 sketch**, and enables the separate `unoq-spectrum` service after the sketch acknowledges a left-to-right test sweep. Existing Linux settings and pairings are preserved. Running another sketch or App Lab project can replace the matrix sketch.

The display reads the stereo monitor ports of the selected Bluetooth speaker after EQ. The 13 columns run from bass to treble, covering approximately 30 Hz to 16.5 kHz. A brighter LED holds the peak briefly. Audio samples are processed in memory and discarded. Only the bar heights cross [Arduino Router](https://github.com/arduino/arduino-router/blob/main/msgpackrpc/README.md) to the MCU. The display goes dark when playback stops. The heights show digital signal levels, so the speaker’s own volume knob may have no effect.

Start with the speaker turned down. A single low ping indicates the speaker is linked, and two higher blips indicate that the source has opened its media connection. If the source connects first, both cues wait for the output. The controller sends the sounds through the EQ. A controller restart can also announce devices that are already connected.

Check the sweep, play audio and pause it. On the board, use `journalctl -u unoq-spectrum -b -n 30` for diagnostics. To disable just the display, run `sudo systemctl disable --now unoq-spectrum`. The ordinary `install` command updates the controller and sounds without flashing the MCU.

## Restart from a phone

Use **Restart UNO Q** below the sliders, even if the Bluetooth adapter is unavailable. Enter the eight-digit restart code from the installation terminal and confirm. The code is separate from your board password. **Remember on this device** stores it in that browser. Only use this option on a private device and use the controller on a trusted LAN because the local HTTP connection is unencrypted. Running the installer again shows the same code. Keep it out of shared logs.

The controller can request only a fixed, root-owned systemd reboot unit. It schedules a normal Linux restart after three seconds. Keep power attached and leave the page open. It checks for a changed Linux boot ID for up to three minutes. The board retains the curve, pairings and speaker choice, clears Bypass and starts enabled services again. A restart requires the web service to be reachable and cannot physically remove power. Resume playback on the phone after Bluetooth returns.

With USB connected, `bash scripts/board.sh bluetooth-health` collects current and previous boot logs when available. `bash scripts/board.sh recover-bluetooth` requests a Bluetooth service restart only if two BlueZ queries fail while the system bus still responds. Neither command removes pairings.

## Board settings

The Linux host reads [settings.example.toml](settings.example.toml) by default. A private `settings.toml` in the same directory takes precedence. Follow [the setup steps](README.md#personalise-your-board) and use Python 3.11 or newer on the host. If the file has Wi-Fi details, set permissions with `chmod 600 settings.toml`.

- `[bluetooth].name` sets the name shown in Bluetooth settings. Use a single line with no surrounding spaces. Changing it leaves the web address, system hostname and speaker name alone.
- `[wifi].ssid` and `[wifi].password` are optional. Set both for a visible WPA Personal network with an 8–63 byte passphrase or 64 hexadecimal digits. Single-quoted TOML strings preserve backslashes. To include an apostrophe, use a double-quoted TOML string with any backslashes escaped.
- Run `bash scripts/board.sh settings` over USB to apply the file. The script uses the board’s NetworkManager on `wlan0`. It replaces only the project’s `unoq-eq-wifi` profile, with autoconnect priority 10. It attempts to restore the previous connection if activation fails. Check the new address with `bash scripts/check-usb.sh`. Empty fields leave saved Wi-Fi profiles alone.
- The Wi-Fi password travels over USB to the board’s private staging directory and is saved in a root-only [NetworkManager keyfile](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nm-settings-keyfile.html). Keep both devices secure. The controller web API does not serve this file. Store only empty Wi-Fi fields in the shared template.

### Bluetooth name

The board advertises `S300-equaliser` by default. Substitute your configured name throughout the pairing instructions. For an existing installation, run `bash scripts/board.sh rename` over USB to apply and verify the BlueZ adapter alias without reinstalling or restarting audio. The system hostname, `unoq-eq.local` and the Edifier’s own name stay unchanged. In the USB report, check the `Alias` line under `bluetoothctl show`. The separate `Name` line can still show the system hostname.

## Listen over Bluetooth

After installing the current code, open the displayed URL and reload the page. The Bluetooth panel runs on the UNO Q. The browser can be on the same phone that supplies audio. Use a trusted network, since anyone who can open the controller can operate the pairing controls.

1. Start with the Edifier volume low. Disconnect any direct phone-to-S300 connection. Select Bluetooth on the S300 and hold the remote Bluetooth button for about 1.5 seconds until blue flashes. See [Edifier's S300 manual, section 6](https://new-edifier-us-oss.edifier.com/files/20250609/a86d42258a6cbfef54c286f2562a5c26.pdf).
2. Choose **Find speaker** and tap **Connect** beside **EDIFIER S300**. The scan lasts 30 seconds. Your tap authorises that speaker for ordinary pairing. Saved speakers appear without a scan when no speaker is selected. The board retries the selected speaker automatically. Tap **Reconnect speaker** to retry sooner. **Disconnect** clears the selection and keeps the pairing.
3. Choose **Pair device** the first time, or **Change → Pair new device** to replace a source. For 90 seconds the UNO Q advertises the name shown in the panel. Select **S300-equaliser** in the new phone or computer’s Bluetooth settings. Return to the web page and check the device name and address in **Accept connection?**. Tap **Accept** only for the device you just started pairing. Tap **Decline** for an unexpected request.
4. Select the UNO Q as the phone’s media output and start playback. The route should show **Playing** when both stereo pairs are active. Choose **Late Night Bass Cut** and alternate bypass on and off at a consistent volume. Leave bypass off to keep the bass cut.
5. If there is silence, keep the track playing and run `bash scripts/check-usb.sh` while USB is attached. The report shows whether the Bluetooth source, output and four links exist in the arduino audio session. The Bluetooth panel is for Bluetooth output only. USB speaker operation needs a separate test.

### Switching phones or computers

The equaliser uses the [BlueZ headless pairing mode](https://bluez.readthedocs.io/en/latest/agent-api/) for phones and speakers. Ordinary pairing has no PIN comparison, so check the device before accepting and pair in a trusted setting. The phone or computer can still ask you to confirm on its own screen. If Bluetooth explicitly requires numeric comparison, the popup shows the number. Accept only if it matches. Devices requiring manual PIN entry are unsupported.

**Change** lists saved sources. **Saved devices** also includes speakers. Choose **Use** to switch devices or **Reconnect** to resume with the selected one. If a saved phone or computer is still untrusted, the web app asks **Accept connection?** before allowing it to reconnect. Trusted devices can reconnect without a popup. Switching saved sources keeps the old source selected until the new media connection opens. If the other device is unreachable, bring it closer, select **S300-equaliser** in its Bluetooth settings and retry.

**Pair new device** disconnects the old source while leaving the speaker selected. Return to the web app after selecting **S300-equaliser**. If Bluetooth has already saved the pairing, **Accept connection?** asks whether to use the device for audio. Check its name and address before accepting. **Decline** leaves an existing pairing saved without selecting it. **Cancel** or a timeout keeps the previous selection. You can also choose a saved device while waiting for a new request.

**Saved devices → Forget** removes one Bluetooth pairing from the UNO Q. Cancel any active pairing attempt first. Check the name and address before confirming. This disconnects the chosen device, clears its selection if active and keeps the EQ and other devices. Anyone with access to the controller can use this feature.

If the phone says it cannot pair and no popup appears, check whether the UNO Q already lists it. Use **Change → Reconnect** if both devices remember the pairing. If only one side remembers it or reconnecting fails, forget the phone on the UNO Q and forget **S300-equaliser** on the phone. Then use **Pair device** or **Change → Pair new device** and start the connection from the phone. Leave the speaker paired.

### If music plays but the filter stays suspended

While streaming, run `bash scripts/board.sh audio-owner` to compare the two PipeWire sessions. With Flat selected and the speaker volume low, `bash scripts/board.sh fix-audio` checks whether LightDM owns either selected Bluetooth audio node. If so, it disables the BlueZ monitor in the login screen's WirePlumber profile and restarts both session managers. Music may stop briefly. Reconnect the phone to S300-equaliser and resume playback. The command saves a report and waits up to 45 seconds for **Playing**. Use `bash scripts/board.sh undo-handoff` to remove this override. The controls and saved pairings remain in place.

## Presets and power-cycle test

The web app and Home Assistant offer Flat, Late Night Bass Cut, Voice Clear, Rock, Pop, Jazz, Classical, Acoustic, Electronic, Bass Boost and Treble Boost. Every preset includes a 3 dB reduction on the 45 Hz shelf and a 4 dB reduction on the 90 Hz shelf, limited to −12 dB per band. These are starting points for listening. **Flat (S300)** applies only this correction. **Bass Boost** adds 2.5 dB at the 90 Hz control relative to Flat, leaving it at −1.5 dB. **Bypass** sets all five live gains to zero.

The sliders and Home Assistant show the final gains. Manual adjustments use those values directly. The controller saves the five gains in `/var/lib/unoq-eq/state.json`. Existing settings are preserved. Select a preset again after an update to use its new gains. Bypass survives a service restart within a boot and clears on a new Linux boot.

1. Power the UNO Q solely from the computer USB cable. Leave the S300 on its Bluetooth input at low volume. Pause music.
2. Run `bash scripts/board.sh power-check`. Before pressing Enter, reload the page, select **Late Night Bass Cut** and check the first three controls read −9, −12 and −2.5 dB. Enable **Bypass**.
3. Follow the terminal prompts. The script verifies flat live gains, requests `sudo halt` and waits 15 seconds per [Arduino’s Debian guide](https://docs.arduino.cc/tutorials/uno-q/debian-guide/). Only unplug when prompted. Press Enter while unplugged, then reconnect when asked.
4. Allow the S300 to reconnect automatically. When prompted, select **S300-equaliser** on the phone if needed and resume playback. The script checks for a new boot, bypass off, the saved gains in PipeWire and four active stereo links through the EQ. The local report includes device addresses.

To inspect a running board over SSH without another reboot, run `bash scripts/check-startup.sh`. This records uptime, saved settings, live gains and Bluetooth route.

`GET /api/eq` provides saved settings and the last verified PipeWire status. `POST /api/eq` accepts partial changes such as `{"bands":{"bass_shelf":-4.5},"bypass":false}`. `POST /api/preset` accepts `{"preset":"Voice Clear"}`. Use JSON request bodies. Positive boosts may clip loud recordings, so start at low volume.

## Home Assistant

### Direct Wi-Fi control

The [S300 package](home-assistant/s300_eq.yaml) uses Home Assistant’s built-in [REST sensor](https://www.home-assistant.io/integrations/rest/), [REST commands](https://www.home-assistant.io/integrations/rest_command/) and [template entities](https://www.home-assistant.io/integrations/template/). Choose this or MQTT to avoid duplicate controls.

1. Open the installer’s URL with `/api/eq` appended. The package uses `unoq-eq.local`. If Home Assistant cannot resolve that name, replace it in **both** URLs with your board’s IP address. Include the port if needed. A DHCP reservation keeps this address stable. Keep HTTP access on a trusted LAN.
2. Copy `home-assistant/s300_eq.yaml` alongside Home Assistant’s `configuration.yaml`. Merge the following into the existing [packages configuration](https://www.home-assistant.io/docs/configuration/packages/). If you already use `packages: !include_dir_named packages`, simply put the file in the `packages/` directory instead.

   ```yaml
   homeassistant:
     packages:
       s300_eq: !include s300_eq.yaml
   ```

3. Check the configuration and restart Home Assistant. Add the [entities card](home-assistant/lovelace.yaml) to the dashboard. Check for entity ID conflicts with `sensor.s300_eq_state` if the controls stay unavailable.
4. Select a preset with bypass off. Check the web app, move a slider there and allow three seconds for Home Assistant to catch up. The preset may show unknown for custom curves. Use the web app for pairing. MQTT can stay disabled.

### MQTT discovery

With USB attached, run `bash scripts/board.sh mqtt` on the computer for interactive plain MQTT setup on a trusted LAN. It checks broker access before saving. Alternatively, on the board run `sudoedit /etc/default/unoq-eq` and enter the MQTT broker host, port, username and password. Use the broker configured for Home Assistant. Set `BASE_URL` only to override the generated address. Restart with `sudo systemctl restart unoq-eq`. Confirm that one device and seven entities appear. The [example dashboard](home-assistant/lovelace.yaml) may need the actual entity IDs assigned by Home Assistant.

Discovery, availability and state messages are retained. Commands go to the corresponding `/set` topics without retention. Unmatched curves display as Custom on the page and unknown on the Home Assistant select. MQTT availability refers to the controller. Check the web UI for the audio connection.

## Checks and rollback

Run `python3 -B -m unittest discover -s tests -v` on the development machine. The tests use mock hardware and a mock broker. Run `node tests/pairing-ui.cjs` for the speaker controls and pairing popup with a simulated browser. The native parser test requires `pw-config`. On the board, use `systemctl status unoq-eq unoq-eq-mdns` and `journalctl -u unoq-eq -n 40`. If mDNS is unavailable, use the printed IP URL.

To stop and disable the installed services on the board, run `sudo systemctl disable --now unoq-eq unoq-eq-mdns`. This keeps the saved EQ state. To remove the trial audio configuration afterwards, run `bash scripts/board.sh undo-audio` from the host. Keep the filter installed while using the controller.

For current setup instructions, use the [README](README.md). Only consider masking the LightDM user's audio units if Bluetooth ownership is confirmed to conflict. Keep the default Bluetooth controller mode unless dual-mode speaker pairing requires testing `ControllerMode = bredr` in the BlueZ configuration.
