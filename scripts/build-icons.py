"""Rebuild launcher assets from the SVG with rsvg-convert, on the development host."""
from pathlib import Path
import struct
import subprocess

static = Path(__file__).resolve().parents[1] / "static"
icons = static / "icons"
art = (icons / "equaliser.svg").read_text()
# Android and Apple apply their own masks. Keep the artwork full bleed there.
square = art.replace(' rx="116"', '')


def render(svg, size):
    return subprocess.check_output(["rsvg-convert", "-w", str(size), "-h", str(size)],
                                   input=svg.encode())


for size in (192, 512):
    (icons / f"eq-{size}.png").write_bytes(render(art, size))
    (icons / f"maskable-{size}.png").write_bytes(render(square, size))
(static / "apple-touch-icon.png").write_bytes(render(square, 180))

# An ICO file is a directory followed by the individual PNG images.
sizes = (16, 32, 48, 256)
directory = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
images = bytearray()
for size in sizes:
    png = render(art, size)
    offset = 6 + 16 * len(sizes) + len(images)
    directory.extend(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset))
    images.extend(png)
(static / "favicon.ico").write_bytes(directory + images)
