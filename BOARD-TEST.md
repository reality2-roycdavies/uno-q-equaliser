# First UNO Q session

## USB check from Linux

With a single UNO Q connected in normal USB mode, run `bash scripts/check-usb.sh` from this directory in a host terminal. It matches the UNO Q by USB ID and selects its serial explicitly, then uses ADB to read system versions, available Arduino system commands and audio diagnostics. It saves a private `unoq-report.*` file in this directory. Review the report before sharing. It does not install updates or change the board configuration.

## Update and start the audio trial

Use the project directory on the Linux host throughout. Keep USB power connected. The board needs internet access for updates.

1. Run `bash scripts/board.sh update`. This calls [Arduino’s interactive system updater](https://docs.arduino.cc/software/app-lab/cli/cli). Review the offered changes in the terminal. Allow the update and any requested reboot to finish. If USB disconnects, run `bash scripts/check-usb.sh` once it returns. No full image flash is part of this procedure.
2. After checking the resulting versions, pause playback and run `bash scripts/board.sh audio`. Enter the board’s sudo password locally if prompted. This enables lingering for the arduino account, installs the PipeWire filter and the [WirePlumber headless setting](https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/bluetooth.html), starts that user's audio services and checks for both EQ nodes. This trial leaves LightDM, BlueZ and the hostname alone. It does not install the final EQ controller or create permanent audio links.
3. Check the report for both nodes, gain controls and any competing Bluetooth session. If LightDM still takes Bluetooth, resolve that before pairing. Verify the board’s Wi-Fi address and SSH access with the actual username and address before moving the USB cable.

### Verify the audio trial after a reboot

Run `bash scripts/board.sh reboot-check` from the host with playback stopped. Leave USB connected and avoid logging into the desktop or SSH during the check. It reboots the selected UNO Q, confirms a changed Linux boot ID, then checks the user services before querying PipeWire. If the graph is idle and flat, it briefly sets five different cuts and reads them back, then restores and verifies 0 dB. The script writes the check and the full diagnostic to two separate local reports. This verifies control changes only. Test audible playback and the final controller separately.

### If the updater reports a failed index

Run `bash scripts/board.sh diagnose-update` on the computer after the updater exits. This saves a local report with clock, disk, network, DNS and HTTPS checks. It attempts to refresh Arduino’s [board package index](https://docs.arduino.cc/arduino-cli/commands-reference/arduino-cli_core_update-index) and [library index](https://docs.arduino.cc/arduino-cli/commands-reference/arduino-cli_lib_update-index) separately. It does not upgrade packages or firmware. USB debugging can work without the board having internet access. If there is no default route, connect the board to Wi-Fi using [Arduino's network setup](https://docs.arduino.cc/tutorials/uno-q/debian-guide/) and retry. Keep Wi-Fi passwords out of the report.

## Test the Edifier S300 over USB

- The [S300 manual, sections 4–7](https://new-edifier-us-oss.edifier.com/files/20250609/a86d42258a6cbfef54c286f2562a5c26.pdf) describes USB-C audio input and lists Windows support. Verify Linux playback. With the UNO Q still on ADB, plug the mains-powered S300 into another computer USB port and select USB on the speaker (red indicator). On the Linux computer check `wpctl status` and play a short clip at low volume through the new output. This checks the speaker before moving to the board.
- Edifier specifies no power output suitable for the UNO Q. Use a [USB-C hub with external power delivery](https://docs.arduino.cc/tutorials/uno-q/single-board-computer/) that powers the UNO Q via its upstream cable. Connect the S300 to a downstream data port. [Arduino recommends 5 V at 3 A](https://docs.arduino.cc/tutorials/uno-q/power-specification). Allow for the hub and peripherals when sizing the supply.
- For unattended operation, disable **Settings → Power saving mode** in EDIFIER Home. Otherwise the S300 can shut off after 15 idle minutes on USB or AUX. Verify playback resumes after 20 minutes of silence and check whether the S300 remembers its input after a power cycle.
- With the speaker in USB audio mode, run `ssh arduino@BOARD_ADDRESS 'python3 -' < scripts/diagnose.py` from the host. Look for a new USB playback device under ALSA and an Audio/Sink in PipeWire. Use this sink in place of the Bluetooth speaker below. Pair only the phone.
- Test USB-C and Bluetooth output separately at low volume. Confirm the selected route returns after cold boot. Neither test requires an analogue adapter.

## Check the audio path

Use [the web pairing procedure](README.md#listen-over-bluetooth) first for Bluetooth. The updated controller creates stereo links automatically. Use the following manual checks to diagnose missing links only.

- Pair and trust the phone on the UNO Q. Pair the speaker to the board only for Bluetooth output. Start playback quietly. Rerun the diagnostic from the development machine. Identify the phone's output ports and the speaker's input ports by device name, direction and channel.
- Check `pw-link -iol`. The draft disables automatic linking on the EQ output. Disconnect any direct phone-to-speaker links using `pw-link -d OUTPUT INPUT`. Use `pw-link OUTPUT INPUT` with the observed port names to connect phone → `unoq_eq.input` and `unoq_eq.output` → speaker for FL and FR separately. Skip existing links. Stop if a direct route keeps returning or ports are missing. Record the graph for the WirePlumber rules.
- Look for the EQ node ID exposing the gain controls under `Props`. If it lists `bass_shelf:Gain`, try the following on the board, substituting that numeric ID. Confirm playback continues in both channels and the bass changes, then reset it.

```sh
pw-cli set-param ID Props '{ params = [ "bass_shelf:Gain" -6.0 ] }'
pw-cli enum-params ID Props
pw-cli set-param ID Props '{ params = [ "bass_shelf:Gain" 0.0 ] }'
```

Repeat for the other bands. Record the control names, any glitches, channel balance, delay and `pw-top` errors during 15 minutes of playback. Reconnect the speaker and inspect the links again. Manual links are temporary. Automatic routing and reconnects must pass before signing off the board test.

## Remove the audio trial

Reconnect via USB and run `bash scripts/board.sh undo-audio` from the host. This removes the trial’s unmodified drop-ins, reverses any service enablement and lingering added by the trial and restarts the user audio session. It leaves system updates in place.

## Test automatic startup after the service is installed

Save a distinctive curve, enable bypass and restart Linux. Repeat with a cold power-on. For each case, before logging in, confirm the board accepts Bluetooth audio, automatically connects the chosen speaker and applies the saved curve with bypass off. Check the web UI and Home Assistant once online. Repeat with Wi-Fi and the speaker initially off. The EQ should be ready locally and reconnect as each becomes available. A service restart within the same Linux boot should preserve a deliberate bypass.
