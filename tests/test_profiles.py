"""Wi-Fi persistence tests use only disposable directories and mock radios."""

import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import omega


class Profiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        tmp = Path(temp.name)
        for name, path in [
            ("ORIGIN", tmp / "boot"),
            ("PROFILES", tmp / "etc"),
            ("RUN", tmp / "run"),
        ]:
            ctx = patch.object(omega, name, path)
            ctx.start()
            self.addCleanup(ctx.stop)
        omega.ORIGIN.write_text("Carrier\nDebian ext4 persistent root\n")
        self.args = argparse.Namespace(ssid="Sample", channel=9, no_dhcp=True)
        self.key = "a" * 64
        self.output = io.StringIO()
        ctx = contextlib.redirect_stdout(self.output)
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)

    def command(self, *args):
        omega.wifi(omega.arguments("omega", ["wifi", *args]))

    def test_temporary_and_unsuccessful_sessions_write_nothing(self):
        with patch.object(omega, "password_key", return_value=self.key) as pw:
            with patch.object(omega, "start_ap") as ap:
                self.command("ap", "Sample")
                self.assertFalse(omega.PROFILES.exists())
                ap.side_effect = RuntimeError("radio unavailable")
                with self.assertRaisesRegex(RuntimeError, "unavailable"):
                    self.command("ap", "Sample", "--save")
                self.assertFalse(omega.PROFILES.exists())
                omega.ORIGIN.write_text("Debian squashfs")
                pw.reset_mock()
                with self.assertRaisesRegex(RuntimeError, "persistent"):
                    self.command("ap", "Sample", "--save")
                pw.assert_not_called()
                self.assertFalse(omega.PROFILES.exists())

    def test_saved_only_after_connection_and_overwrite(self):
        with patch.object(omega, "password_key", return_value=self.key):
            with patch.object(omega, "start_client") as client:
                self.command("connect", "Sample", "--save")
                client.assert_called_once()
                self.assertFalse(omega.load_profile("station")[0].no_dhcp)
                self.command("connect", "Updated", "--save", "--no-dhcp")
                client.side_effect = RuntimeError("no network")
                with self.assertRaisesRegex(RuntimeError, "no network"):
                    self.command("connect", "Failed", "--save")
        profile, key = omega.load_profile("station")
        self.assertEqual(
            (profile.ssid, profile.no_dhcp, key), ("Updated", True, self.key)
        )
        self.assertEqual(omega.PROFILES.stat().st_mode & 0o777, 0o700)
        self.assertEqual(omega.profile_path("station").stat().st_mode & 0o777, 0o600)
        self.command("profiles")
        self.assertIn("station saved", self.output.getvalue())
        self.assertNotIn(self.key, self.output.getvalue())
        self.assertNotIn("Updated", self.output.getvalue())
        self.command("forget", "station")
        self.assertFalse(omega.profile_path("station").exists())

    def test_station_first_then_access_point(self):
        events = []
        with (
            patch.object(omega, "wait_for"),
            patch.object(omega, "start_ap", side_effect=lambda *a: events.append("ap")),
            patch.object(
                omega, "start_client", side_effect=lambda *a: events.append("station")
            ) as client,
        ):
            self.command("restore")
            self.assertEqual(events, [])
            for role in omega.ROLES:
                omega.save_profile(role, self.args, self.key)
            self.command("restore")
            self.assertEqual(events, ["station", "ap"])
            events.clear()
            client.side_effect = RuntimeError("offline")
            with self.assertRaisesRegex(RuntimeError, "offline"):
                self.command("restore")
            self.assertEqual(events, ["ap"])
            self.command("forget", "all")
            self.assertEqual(list(omega.PROFILES.iterdir()), [])

    def test_unsafe_profile_rejected_before_start(self):
        omega.save_profile("station", self.args, self.key)
        omega.save_profile("ap", self.args, self.key)
        path = omega.profile_path("ap")
        sample = json.loads(path.read_bytes())
        with patch.object(omega, "start_client") as client:
            for update in [
                {"key": "x" * 64},
                {"ssid": "unsafe\nkey=value"},
                {"channel": True},
                {"channel": 14},
                {"extra": 1},
            ]:
                path.write_text(json.dumps({**sample, **update}))
                with self.assertRaises(ValueError):
                    self.command("restore")
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "private"):
                self.command("restore")
            path.unlink()
            path.symlink_to(omega.profile_path("station"))
            with self.assertRaises(OSError):
                self.command("restore")
            omega.PROFILES.chmod(0o755)
            with self.assertRaisesRegex(RuntimeError, "private"):
                self.command("restore")
            client.assert_not_called()
