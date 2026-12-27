import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from restart import Restart, RestartError, load_code


class RestartTests(unittest.TestCase):
    def setUp(self):
        self.restart = Restart("01234567")
        self.headers = {"origin": "http://unoq-eq.local", "host": "unoq-eq.local", "x-unoq": "1"}
        self.request = {"confirm": True, "code": "01234567"}

    def test_reject_invalid_requests(self):
        for headers, data, status in [
            ({}, self.request, 403),
            ({**self.headers, "origin": "https://example.org"}, self.request, 403),
            ({**self.headers, "x-unoq": ""}, self.request, 403),
            (self.headers, {"code": "01234567"}, 400),
            (self.headers, {**self.request, "confirm": 1}, 400),
            (self.headers, {**self.request, "command": "other"}, 400),
            (self.headers, {**self.request, "code": "incorrect"}, 403),
            (self.headers, self.request, 429),
        ]:
            with self.assertRaises(RestartError) as ctx:
                self.restart.authorize(headers, data)
            self.assertEqual(ctx.exception.status, status)

    @patch("restart.subprocess.run")
    def test_fixed_command_and_no_double_submit(self, run):
        self.restart.authorize(self.headers, self.request)
        self.restart.queue()
        run.assert_called_once_with(["/usr/bin/systemctl", "--no-ask-password", "--no-block",
                                     "start", "unoq-eq-reboot.service"], check=True, timeout=5)
        with self.assertRaises(RestartError) as ctx:
            self.restart.authorize(self.headers, self.request)
        self.assertEqual(ctx.exception.status, 429)

    @patch("restart.subprocess.run", side_effect=PermissionError)
    def test_denied_by_systemd(self, run):
        self.restart.authorize(self.headers, self.request)
        with self.assertRaises(RestartError) as ctx:
            self.restart.queue()
        self.assertEqual(ctx.exception.status, 503)

    def test_load_credential(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": directory}):
                Path(directory, "restart-code").write_text("01234567\n")
                self.assertEqual(load_code(), self.request["code"])
        with self.assertRaises(RestartError) as ctx:
            Restart(None).authorize(self.headers, self.request)
        self.assertEqual(ctx.exception.status, 503)
