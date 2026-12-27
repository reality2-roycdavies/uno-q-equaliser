"""One fixed systemd action. The web process never runs as root."""
from pathlib import Path
import os
import secrets
import subprocess
import time
from urllib.parse import urlsplit


class RestartError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def load_code():
    directory = os.environ.get("CREDENTIALS_DIRECTORY")
    if directory:
        return (Path(directory) / "restart-code").read_text().strip()
    return None


class Restart:
    def __init__(self, code):
        self.code = code
        self.next_request = 0

    def authorize(self, headers, data):
        # Called on the event loop, before scheduling any blocking work.
        origin = urlsplit(headers.get("origin", ""))
        if (headers.get("x-unoq") != "1" or origin.scheme not in ("http", "https")
                or not origin.netloc or origin.netloc != headers.get("host")):
            raise RestartError(403, "Use the local equaliser page to restart.")
        if not self.code:
            raise RestartError(503, "Restart unavailable. Run the controller installer.")
        if set(data) != {"code", "confirm"} or data["confirm"] is not True:
            raise RestartError(400, "Confirm the restart first.")
        now = time.monotonic()
        if now < self.next_request:
            raise RestartError(429, "Please wait before trying again.")
        code = data["code"]
        if not isinstance(code, str) or not code.isascii() or not secrets.compare_digest(code, self.code):
            self.next_request = now + 3
            raise RestartError(403, "Incorrect restart code.")
        self.next_request = now + 120

    def queue(self):
        try:
            subprocess.run(["/usr/bin/systemctl", "--no-ask-password", "--no-block",
                            "start", "unoq-eq-reboot.service"], check=True, timeout=5)
        except (OSError, subprocess.SubprocessError) as exc:
            self.next_request = time.monotonic() + 3
            raise RestartError(503, "Could not queue the restart. Check the controller log.") from exc
