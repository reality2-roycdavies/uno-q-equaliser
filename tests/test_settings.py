"""Exercise private settings without a Bluetooth adapter or an active Wi-Fi connection."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.board_settings import wifi_profile

ROOT = Path(__file__).resolve().parents[1]


class SettingsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.settings = self.work / "settings.toml"

    def save(self, text):
        self.settings.write_text(text, encoding="utf-8")
        self.settings.chmod(0o600)

    def export(self, field):
        return subprocess.run([sys.executable, "-I", str(ROOT / "scripts/board_settings.py"), field],
                              cwd=self.work, capture_output=True, text=True)

    def test_default_does_not_touch_wifi(self):
        shutil.copyfile(ROOT / "settings.example.toml", self.work / "settings.example.toml")
        self.assertEqual(self.export("alias").stdout, "S300-equaliser\n")
        self.assertEqual(self.export("wifi").stdout, "")
        self.save("[bluetooth]\nname='Living room EQ'\n")
        self.assertEqual(self.export("alias").stdout, "Living room EQ\n")
        self.assertEqual(self.export("wifi").stdout, "")

    def test_custom_alias_never_sends_wifi(self):
        self.save("[bluetooth]\nname='Stereo $HOME'\n[wifi]\nssid='test network'\npassword='sample only'\n")
        alias = self.export("alias")
        self.assertEqual(alias.returncode, 0)
        self.assertEqual(alias.stdout, "Stereo $HOME\n")
        self.assertEqual(alias.stderr, "")
        self.assertIn("[wifi-security]", self.export("wifi").stdout)
        self.settings.chmod(0o644)
        self.assertIn("chmod 600", self.export("wifi").stderr)

    def test_errors_never_echo_sensitive_values(self):
        for text in ("[wifi]\npassword='sample only'", "[wifi]\nssid='sample only'",
                     "[wifi]\npassword='sample only", "[bluetooth]\nname='''sample only\nmore'''",
                     "[wifi]\nssid='" + "a" * 33 + "'\npassword='sample only'",
                     "[wifi]\nssid='sample only'\npassword='short'", "unknown='sample only'"):
            self.save(text)
            result = self.export("wifi")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("sample only", result.stderr)

    @unittest.skipUnless(shutil.which("nmcli"), "NetworkManager CLI unavailable")
    def test_profile_parses_offline(self):
        profile = wifi_profile("Café Wi-Fi", r"test # $ \key")
        check = subprocess.run(["nmcli", "--offline", "connection", "modify", "connection.autoconnect", "yes"],
                               input=profile, capture_output=True, text=True, check=True)
        ssid = next(s[5:] for s in check.stdout.splitlines() if s.startswith("ssid="))
        if ssid.endswith(";"):
            ssid = bytes(map(int, ssid[:-1].split(";"))).decode()
        self.assertEqual(ssid, "Café Wi-Fi")
        self.assertIn(r"psk=test # $ \\key", check.stdout)
        self.assertIn("key-mgmt=wpa-psk", check.stdout)

    def test_wifi_rollback_with_fake_networkmanager(self):
        dest = self.work / "unoq-eq-wifi.nmconnection"
        original = wifi_profile("Old network", "old password")
        dest.write_text(original)
        staged = self.work / "input"
        staged.write_text(wifi_profile("Another network", "sample only"))
        script = (ROOT / "scripts/apply-wifi.sh").read_text()
        script = script.replace("dir=/etc/NetworkManager/system-connections", 'dir="$PWD"')
        script = script.replace("-o root -g root", "")
        nm = self.work / "nmcli"
        nm.write_text("""#!/bin/sh
echo "$@" >> calls
case "$*" in
  "-g "*) echo 103ea2db-656f-4739-af19-80da35733982 ;;
  "--wait 40 "*) exit 1 ;;
esac
""")
        nm.chmod(0o700)
        result = subprocess.run(["bash", "-c", script, "apply", str(staged)], cwd=self.work,
                                env={**os.environ, "PATH": str(self.work)+":"+os.environ["PATH"]},
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(dest.read_text(), original)
        self.assertFalse(staged.exists())
        calls = (self.work / "calls").read_text()
        self.assertIn("--wait 30 connection up", calls)
        self.assertNotIn("sample only", calls + result.stdout + result.stderr)
