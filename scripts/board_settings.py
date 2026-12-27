"""Read local settings as data. Send only the requested part over board.sh's pipe."""
from pathlib import Path
import re
import sys
import tomllib


def read_settings(path):
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("Cannot read the settings file. Check its TOML syntax.") from None
    bt, wifi = config.get("bluetooth", {}), config.get("wifi", {})
    if (set(config) - {"bluetooth", "wifi"} or not isinstance(bt, dict)
            or not isinstance(wifi, dict) or set(bt) - {"name"} or set(wifi) - {"ssid", "password"}):
        raise ValueError("Unexpected settings. Compare the file with settings.example.toml.")
    name = bt.get("name", "S300-equaliser")
    ssid, password = wifi.get("ssid", ""), wifi.get("password", "")
    if not all(isinstance(s, str) and s.isprintable() for s in (name, ssid, password)):
        raise ValueError("Settings must be single-line strings without control characters.")
    if not name.strip() or name != name.strip() or name.startswith("-") or len(name.encode()) > 248:
        raise ValueError("Choose a Bluetooth name of 1–248 bytes without surrounding spaces or a leading dash.")
    if ssid or password:
        if not ssid.strip() or len(ssid.encode()) > 32:
            raise ValueError("Enter a Wi-Fi SSID of 1–32 bytes or leave both Wi-Fi fields empty.")
        if not (8 <= len(password.encode()) <= 63 or re.fullmatch("[0-9a-fA-F]{64}", password)):
            raise ValueError("Use a Wi-Fi passphrase of 8–63 bytes or a 64-digit hexadecimal key.")
        if path.stat().st_mode & 0o077:
            raise ValueError("Keep Wi-Fi settings private. Run chmod 600 settings.toml.")
    return name, ssid, password


def wifi_profile(ssid, password):
    if not ssid:
        return ""
    # NetworkManager accepts decimal SSID bytes. This keeps whitespace and
    # keyfile delimiters literal. Escape the passphrase as a GLib string.
    network = "".join(f"{byte};" for byte in ssid.encode())
    secret = password.replace("\\", "\\\\").replace(" ", "\\s")
    return f"""[connection]
id=unoq-eq-wifi
uuid=103ea2db-656f-4739-af19-80da35733982
type=wifi
interface-name=wlan0
autoconnect=true
autoconnect-priority=10

[wifi]
mode=infrastructure
ssid={network}

[wifi-security]
key-mgmt=wpa-psk
psk={secret}

[ipv4]
method=auto

[ipv6]
method=auto
"""


if __name__ == "__main__":
    if sys.argv[1:] not in (["alias"], ["wifi"]):
        sys.exit("Run bash scripts/board.sh settings.")
    path = Path("settings.toml")
    if not path.exists():
        path = Path("settings.example.toml")
    try:
        name, ssid, password = read_settings(path)
    except ValueError as exc:
        sys.exit(str(exc))
    if sys.argv[1] == "alias":
        print(name)
    elif path.name == "settings.toml":
        if sys.stdout.isatty():
            sys.exit("Refusing to print Wi-Fi settings to a terminal.")
        sys.stdout.write(wifi_profile(ssid, password))
