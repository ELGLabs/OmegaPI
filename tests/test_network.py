"""Network compatibility and Onion command tests on disposable files."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import omega
import omega_network
import onion


class Networks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for field in ("RUN", "ORIGIN", "PROFILES", "WLAN"):
            mock = patch.object(omega, field, root / field)
            mock.start()
            self.addCleanup(mock.stop)
        omega.RUN.mkdir()
        omega.ORIGIN.write_text("Debian ext4 persistent root\n")
        omega.WLAN.mkdir()

    def send(self, action, name="", **kwargs):
        return omega_network.manage(omega, dict(action=action, ssid=name, **kwargs))

    def test_profile_priority_and_legacy(self):
        self.send("add", "First", password="sample-one")
        file = omega.profile_path("station")
        self.assertEqual(json.loads(file.read_bytes())["ssid"], "First")
        self.send("add", "Second", password="sample-two")
        self.send("add", "Third", password="sample-three")
        self.send("priority", "Third", move="up")
        self.send("priority", "Second", move="top")
        data = self.send("list")
        self.assertEqual(
            [p["ssid"] for p in data["results"]], ["Second", "First", "Third"]
        )
        self.assertNotIn("key", json.dumps(data))
        self.assertNotIn("sample-", file.read_text())
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.send("edit", "Second", password="new-example")
        self.assertEqual(
            omega.load_profile("station")[1], omega.wpa_key("Second", "new-example")
        )
        self.send("remove", "First")
        self.send("remove", "Second")
        self.assertEqual(json.loads(file.read_bytes())["ssid"], "Third")
        self.send("clear")
        self.assertFalse(file.exists())

    def test_fallback_and_atomic_validation(self):
        self.send("add", "One", password="example-one")
        self.send("add", "Two", password="example-two")
        self.send("add", "Local", role="ap", password="example-ap", channel=9)
        with self.assertRaises(ValueError):
            self.send("set", "Bad", role="ap", channel=99, password="example-ap")
        with self.assertRaises(ValueError):
            self.send("edit", "Another", role="ap")
        with (
            patch.object(omega, "start_ap") as ap,
            patch.object(
                omega, "start_client", side_effect=[RuntimeError("offline"), None]
            ) as sta,
            patch.object(omega, "wait_for"),
        ):
            omega.wifi(omega.arguments("omega", ["wifi", "restore"]))
            self.assertEqual(
                [c.args[0].ssid for c in sta.call_args_list], ["One", "Two"]
            )
            self.assertEqual(ap.call_args.args[0].ssid, "Local")
            self.assertEqual(ap.call_args.args[0].channel, 9)
        self.assertNotIn("key", json.dumps(self.send("info", role="ap")))

    def test_ram_readonly_profiles(self):
        omega.ORIGIN.write_text("tmpfs upper")
        self.assertFalse(self.send("list")["persistent"])
        with self.assertRaises(RuntimeError):
            self.send("set", "Guest", password="test-123")
        self.assertFalse(omega.PROFILES.exists())

    def test_scan_and_pwm(self):
        text = "BSS example\n\tfreq: 2437\n\tsignal: -73.00 dBm\n\tSSID: My Wifi\n\tRSN:\n\t * Authentication suites: PSK\n"
        result = omega_network.parse_scan(text + text.replace("-73", "-45"))
        self.assertEqual(
            result, [dict(ssid="My Wifi", channel=6, signal=-45, encryption="psk2")]
        )
        self.assertEqual(
            onion.pwm(["0", "50", "1000"]),
            ["pwm", "set", "1000", "50", "--channel", "0"],
        )
        self.assertEqual(onion.pwm(["3", "disable"]), ["pwm", "off", "--channel", "3"])
        with self.assertRaises(ValueError):
            onion.pwm(["1", "50", "1000"])

    def test_validation_before_reload(self):
        (omega.RUN / "ap").touch()
        with (
            patch.object(omega, "down_ap") as stop,
            self.assertRaisesRegex(RuntimeError, "serial"),
        ):
            omega.wifi(omega.arguments("omega", ["wifi", "reload"]))
        stop.assert_not_called()
