import json
from pathlib import Path
import struct
import unittest
from xml.etree import ElementTree

STATIC = Path(__file__).resolve().parents[1] / "static"


class LauncherTests(unittest.TestCase):
    def check_png(self, data, size, opaque=False):
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack_from(">II", data, 16), (size, size))
        if opaque:
            self.assertEqual(data[25], 2)  # truecolour, no alpha channel

    def test_manifest(self):
        page = (STATIC / "index.html").read_text()
        self.assertIn('rel="manifest" href="/manifest.webmanifest"', page)
        manifest = json.loads((STATIC / "manifest.webmanifest").read_text())
        self.assertEqual(manifest["display"], "standalone")
        for key in ("id", "scope", "start_url"):
            self.assertEqual(manifest[key], "/")
        self.assertIn('content="' + manifest["short_name"] + '"', page)
        expected = {(purpose, size) for purpose in ("any", "maskable") for size in (192, 512)}
        for icon in manifest["icons"]:
            self.assertEqual(icon["type"], "image/png")
            size = int(icon["sizes"].split("x")[0])
            self.assertEqual(icon["sizes"], f"{size}x{size}")
            self.assertTrue(icon["src"].startswith("/icons/"))
            self.check_png((STATIC / icon["src"][1:]).read_bytes(), size, icon["purpose"] == "maskable")
            expected.remove((icon["purpose"], size))
        self.assertFalse(expected)

    def test_platform_icons(self):
        page = (STATIC / "index.html").read_text()
        for path in ("apple-touch-icon.png", "favicon.ico", "icons/equaliser.svg"):
            self.assertIn(f'href="/{path}"', page)
        self.check_png((STATIC / "apple-touch-icon.png").read_bytes(), 180, opaque=True)
        ElementTree.parse(STATIC / "icons/equaliser.svg")
        ico = (STATIC / "favicon.ico").read_bytes()
        self.assertEqual(struct.unpack_from("<HHH", ico), (0, 1, 4))
        for i, size in enumerate((16, 32, 48, 256)):
            w, h, length, offset = struct.unpack_from("<BB6xII", ico, 6 + 16*i)
            self.assertEqual((w or 256, h or 256), (size, size))
            self.check_png(ico[offset:offset + length], size)
