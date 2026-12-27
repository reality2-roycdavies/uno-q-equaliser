# Shared by the Linux USB scripts. Select only the UNO Q, never another ADB device.
boards=()
for device in /sys/bus/usb/devices/*; do
    [[ -r "$device/idVendor" && -r "$device/idProduct" ]] || continue
    if [[ $(<"$device/idVendor") == 2341 && $(<"$device/idProduct") == 0078 ]]; then
        boards+=("$device")
    fi
done
if (( ${#boards[@]} != 1 )); then
    echo "Expected one UNO Q (2341:0078), found ${#boards[@]}. Check USB and wait for boot." >&2
    exit 1
fi
board=${boards[0]}
serial=$(<"$board/serial")
[[ -n $serial ]] || { echo 'Missing UNO Q serial number.' >&2; exit 1; }

# ADB may open a shell as root on some images. Run the update and audio
# setup as the same account that will own the PipeWire graph.
board_shell() {
    # ADB can supply Android's /data/local/tmp on a Debian board. Override
    # it after the user switch, only for this command and its children.
    local command="env TMPDIR=/tmp TMP=/tmp TEMP=/tmp $2"
    adb -s "$serial" shell "$1" "if [ \$(id -u) = 0 ]; then exec runuser -u arduino -- $command; else exec $command; fi"
}
