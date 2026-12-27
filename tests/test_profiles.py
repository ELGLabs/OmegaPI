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
            ("WLAN", tmp / "wlan0"),
        ]:
            ctx = patch.object(omega, name, path)
            ctx.start()
            self.addCleanup(ctx.stop)
        omega.ORIGIN.write_text("Carrier\nDebian ext4 persistent root\n")
        omega.WLAN.mkdir()
        (omega.WLAN / "address").write_text("02:00:00:00:7a:cd\n")
        self.args = argparse.Namespace(ssid="Sample", channel=9, no_dhcp=True)
        self.key = "a" * 64
        self.output = io.StringIO()
        ctx = contextlib.redirect_stdout(self.output)
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)

    def command(self, *args):
        omega.wifi(omega.arguments("omega", ["wifi", *args]))

    def test_fresh_persistent_ap_and_explicit_forget(self):
        with patch.object(omega, "start_ap") as start, patch.object(omega, "wait_for"):
            self.command("boot")
            profile, key = start.call_args.args
            self.assertEqual((profile.ssid, profile.channel), ("Omega-7ACD", 6))
            self.assertEqual(key, omega.wpa_key("Omega-7ACD", "12345678"))
            self.assertEqual(omega.load_profile("ap"), (profile, key))
            self.assertNotIn("12345678", omega.profile_path("ap").read_text())
            self.command("forget", "ap")
            self.command("boot")
            self.assertEqual(start.call_count, 1)
            self.assertFalse(omega.profile_path("ap").exists())

    def test_preserve_existing_ap_and_station_only(self):
        with (
            patch.object(omega, "start_ap") as ap,
            patch.object(omega, "start_client") as station,
            patch.object(omega, "wait_for"),
        ):
            omega.save_profile("station", self.args, self.key)
            self.command("boot")
            station.assert_called_once()
            ap.assert_not_called()
            omega.save_profile("ap", self.args, self.key)
            self.command("boot")
            self.assertEqual(ap.call_args.args[0].ssid, "Sample")
            self.assertEqual(ap.call_args.args[1], self.key)

    def test_ram_ap_leaves_no_profile(self):
        omega.ORIGIN.write_text("tmpfs upper")
        with patch.object(omega, "start_ap") as ap:
            self.command("boot")
            self.assertEqual(ap.call_args.args[0].ssid, "Omega-7ACD")
            self.assertFalse(omega.PROFILES.exists())
            (omega.WLAN / "address").write_text("not-a-mac\n")
            with self.assertRaisesRegex(ValueError, "MAC"):
                self.command("boot")
            ap.assert_called_once()

    def test_change_ap_password_keeps_name_and_hides_key(self):
        omega.RUN.mkdir(mode=0o700)
        (omega.RUN / "ap").touch()
        (omega.RUN / "ap-ssid").write_text("Sample\n")
        text = f"ssid2=53616d706c65\nchannel=9\nwpa_psk={self.key}\n"
        file = omega.RUN / "hostapd.conf"
        file.write_text(text)
        with (
            patch.object(omega, "daemon_pid", return_value=100),
            patch.object(omega, "stop"),
            patch.object(omega, "run") as run,
            patch.object(omega.getpass, "getpass") as ask,
        ):
            ask.side_effect = ["fresh-network", "mismatched"]
            with self.assertRaisesRegex(ValueError, "do not match"):
                self.command("passwd")
            run.assert_not_called()
            self.assertEqual(file.read_text(), text)
            ask.side_effect = ["fresh-network"] * 2
            self.command("passwd")
            new_key = omega.wpa_key("Sample", "fresh-network")
            self.assertEqual(file.read_text(), text.replace(self.key, new_key))
            self.assertEqual(omega.load_profile("ap")[1], new_key)
            self.assertEqual(omega.load_profile("ap")[0].channel, 9)
            self.assertNotIn("fresh-network", self.output.getvalue())
            self.assertNotIn(new_key, self.output.getvalue())
            self.assertNotIn(new_key, str(run.call_args_list))
            ask.side_effect = ["another-value"] * 2
            run.side_effect = [RuntimeError("restart failed"), None, None]
            with self.assertRaisesRegex(RuntimeError, "restart failed"):
                self.command("passwd")
            self.assertEqual(omega.load_profile("ap")[1], new_key)
            self.assertEqual(file.read_text(), text.replace(self.key, new_key))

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
            [p.ssid for p, _ in omega.omega_network.profiles(omega, "station")],
            ["Updated", "Sample"],
        )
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

    def test_password_change_preserves_pending_ap_preferences(self):
        omega.RUN.mkdir(mode=0o700)
        (omega.RUN / "ap").touch()
        (omega.RUN / "ap-ssid").write_text("Sample\n")
        (omega.RUN / "hostapd.conf").write_text(
            f"ssid2=53616d706c65\nchannel=9\nwpa_psk={self.key}\n"
        )
        self.args.channel = 2
        self.args.hidden = True
        self.args.address = "192.168.9.1"
        omega.save_profile("ap", self.args, self.key)
        with (
            patch.object(omega, "daemon_pid", return_value=100),
            patch.object(omega, "stop"),
            patch.object(omega, "run") as run,
            patch.object(omega.getpass, "getpass", return_value="new-test-only"),
        ):
            self.command("passwd")
            saved, key = omega.load_profile("ap")
            self.assertEqual(
                (saved.channel, saved.address, saved.hidden), (2, "192.168.9.1", True)
            )
            self.assertNotEqual(key, self.key)
            self.args.ssid = "Pending rename"
            omega.save_profile("ap", self.args, self.key)
            run.reset_mock()
            with self.assertRaisesRegex(RuntimeError, "pending AP name"):
                self.command("passwd")
            run.assert_not_called()

    def test_saved_ethernet_router_does_not_race_wifi_station(self):
        for role in omega.ROLES:
            omega.save_profile(role, self.args, self.key)
        omega.omega_network.save_wired(omega, "router")
        with (
            patch.object(omega, "start_client") as station,
            patch.object(omega, "start_ap") as ap,
            patch.object(omega.omega_network, "start_wired") as wired,
            patch.object(omega, "wait_for"),
        ):
            self.command("boot")
        station.assert_not_called()
        ap.assert_called_once()
        wired.assert_called_once_with(omega, "router")

    def test_station_first_then_access_point(self):
        events = []
        with (
            patch.object(omega, "wait_for"),
            patch.object(omega, "start_ap", side_effect=lambda *a: events.append("ap")),
            patch.object(
                omega,
                "start_client",
                side_effect=lambda *a, **kw: events.append("station"),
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

    def test_daemon_removes_pidfile_before_exit(self):
        omega.RUN.mkdir(mode=0o700)
        (omega.RUN / "hostapd.conf").touch()
        path = omega.RUN / "hostapd.pid"
        path.write_text("1000\n")
        with (
            patch.object(omega, "running", side_effect=[True, True, False]) as running,
            patch.object(omega.os, "kill", side_effect=lambda pid, sig: path.unlink()),
            patch.object(omega.time, "sleep"),
        ):
            omega.stop("hostapd")
            self.assertEqual(running.call_count, 3)
            self.assertFalse((omega.RUN / "hostapd.conf").exists())

    def test_daemon_exits_while_being_stopped(self):
        omega.RUN.mkdir(mode=0o700)
        path = omega.RUN / "dnsmasq.pid"
        path.write_text("1001\n")
        with (
            patch.object(omega, "running", side_effect=[True, False]),
            patch.object(omega.os, "kill", side_effect=ProcessLookupError()),
        ):
            omega.stop("dnsmasq")
            self.assertFalse(path.exists())
        with patch.object(omega.os, "kill") as kill:
            omega.stop("dnsmasq")
            kill.assert_not_called()
