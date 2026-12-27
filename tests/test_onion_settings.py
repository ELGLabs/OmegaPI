# SPDX-License-Identifier: GPL-2.0-only
"""Debian settings commands on isolated local fixtures."""

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import omega_network
import onion


class SettingsTests(unittest.TestCase):
    def test_camera_preferences_are_local_and_atomic(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(onion, "ETC", Path(tmp)),
            patch.object(onion.subprocess, "run") as launch,
        ):
            path = Path(tmp) / "omegapi/camera"
            self.assertEqual(onion.camera_settings("status")["fps"], "auto")
            self.assertFalse(path.exists())
            self.assertEqual(onion.camera_settings("setup")["fps"], 15)
            for size in onion.RESOLUTIONS:
                onion.camera_settings("resolution", size)
                self.assertEqual(onion.camera_settings("status")["resolution"], size)
            onion.camera_settings("fps", "30")
            self.assertEqual(path.read_bytes(), b"1280x720 30\n")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            for key, value in (
                ("resolution", "4096x2048"),
                ("resolution", "../bad"),
                ("fps", "-1"),
                ("fps", "31"),
                ("fps", "1.5"),
                ("setup", "run"),
            ):
                with self.assertRaises(ValueError):
                    onion.camera_settings(key, value)
            self.assertEqual(path.read_bytes(), b"1280x720 30\n")
            path.write_text("unexpected")
            with self.assertRaises(ValueError):
                onion.camera_settings("status")
            onion.camera_settings("setup")
            self.assertEqual(path.read_bytes(), b"640x480 15\n")
            path.unlink()
            path.symlink_to(Path(tmp) / "elsewhere")
            with self.assertRaises(ValueError):
                onion.camera_settings("setup")
            launch.assert_not_called()

    def test_doctor_reports_local_state_without_unique_identifiers(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(omega_network, "manage") as network,
            patch.object(onion, "clock_status") as clock,
            patch.object(onion.subprocess, "run") as web,
            patch.object(onion.urllib.request, "urlopen") as external,
        ):
            root = Path(tmp)
            for directory in ("proc", "etc", "run"):
                (root / directory).mkdir()
            hw = SimpleNamespace(
                PROFILES=root / "etc",
                ORIGIN=root / "run/omega-origin",
                MUX=root / "mux",
                ONEWIRE=root / "w1",
                read=Path.read_text,
            )
            hw.ORIGIN.write_text("Debian ext4 persistent root\n")
            (root / "etc/debian_version").write_text("12.15\n")
            (root / "proc/meminfo").write_text(
                "MemTotal: 122880 kB\nMemAvailable: 28672 kB\n"
            )
            web.return_value.returncode = 0
            clock.return_value = {"available": True, "synchronized": False}
            network.return_value = {
                "station": "private-router",
                "ap": "private-local-ap",
                "signal": -85,
                "overlap": True,
                "sharing": False,
                "address": "192.168.3.1",
                "local": "private-name.local",
                "routerAddress": "192.168.3.100",
                "route": True,
                "ssh": True,
                "uplink": "wlan0",
                "pending": True,
            }
            report = onion.doctor(hw, root)
            self.assertEqual(report["root"], "persistent")
            self.assertEqual(report["MemAvailableMiB"], 28)
            self.assertFalse(report["zram"])
            self.assertEqual(report["dock"], "arduino-2")
            self.assertTrue(report["web"] and report["ap"] and report["ssh"])
            text = onion.doctor_text(report)
            for item in ("Weak signal", "subnet", "pending", "onion time status"):
                self.assertIn(item, text)
            for item in ("private-", "192.168.", "omegapi.local"):
                self.assertNotIn(item, text + json.dumps(report))
            network.assert_called_once_with(hw, {"action": "status"})
            clock.assert_called_once_with()
            self.assertEqual(web.call_args.args[0][-1], "status")
            external.assert_not_called()
            hw.ORIGIN.write_text(
                "Carrier UART tmpfs, squashfs /dev/loop0 lower, tmpfs upper\n"
            )
            network.side_effect = OSError("test")
            (root / "proc/swaps").write_text(
                "Filename Type Size Used Priority\n/dev/zram0 partition 32764 20 100\n"
            )
            (root / "etc/dock").write_text("unknown")
            web.side_effect = FileNotFoundError()
            report = onion.doctor(hw, root)
            self.assertEqual(report["root"], "ram")
            self.assertTrue(report["zram"])
            self.assertIsNone(report["ap"])
            self.assertIsNone(report["dock"])
            self.assertIsNone(report["web"])
            self.assertIn("RAM session", onion.doctor_text(report))

    def test_hostname_and_local_resolution(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(onion.socket, "gethostname", return_value="old"),
            patch.object(onion.socket, "sethostname", create=True) as change,
            patch.object(onion, "ETC", Path(tmp)),
        ):
            name = Path(tmp) / "hostname"
            hosts = Path(tmp) / "hosts"
            name.write_text("old\n")
            hosts.write_text(
                "127.0.0.1 localhost\n127.0.1.1 old alias # saved\n::1 localhost\n"
            )
            for invalid in ("", "-no", "no-", "with space", "0" * 64, ".local"):
                with self.assertRaises(ValueError):
                    onion.configure_hostname(invalid)
            change.assert_not_called()
            onion.configure_hostname("Omega-Test")
            change.assert_called_once_with(b"Omega-Test")
            self.assertEqual(name.read_text(), "Omega-Test\n")
            self.assertEqual(
                hosts.read_text(),
                "127.0.0.1 localhost\n127.0.1.1 Omega-Test alias # saved\n::1 localhost\n",
            )

    def test_release_check_uses_numeric_versions(self):
        for tag, expect in [("v0.4.9", False), ("v0.5.0", False), ("v0.10.2", True)]:
            with (
                patch("onion.VERSION", "0.5.0"),
                patch.object(
                    onion.urllib.request,
                    "urlopen",
                    return_value=io.BytesIO(('{"tag_name":"' + tag + '"}').encode()),
                ),
            ):
                info = onion.release_info()
                self.assertEqual(info["update"], expect)
                self.assertTrue(info["url"].endswith("/" + tag))
        for invalid in (b"[]", b"{}", b'{"tag_name":"nightly"}', b"a" * 262145):
            with (
                patch.object(
                    onion.urllib.request, "urlopen", return_value=io.BytesIO(invalid)
                ),
                self.assertRaises(ValueError),
            ):
                onion.release_info()

    def test_clock_status_and_refresh(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(onion, "ETC", Path(tmp)),
            patch.object(onion.subprocess, "run") as run,
        ):
            etc = Path(tmp)
            (etc / "timezone").write_text("Etc/UTC\n")
            self.assertFalse(onion.clock_status()["available"])
            with self.assertRaises(ValueError):
                onion.clock_status(refresh=True)
            run.assert_not_called()
            (etc / "chrony/conf.d").mkdir(parents=True)
            (etc / "chrony/conf.d/omegapi.conf").touch()
            (etc / "rc2.d").mkdir()
            (etc / "rc2.d/S02chrony").touch()
            run.return_value.returncode = 0
            run.return_value.stdout = "0," * 13 + "Not synchronised\n"
            v = onion.clock_status()
            self.assertTrue(v["running"] and v["enabled"])
            self.assertFalse(v["synchronized"])
            run.return_value.stdout = "1," * 13 + "Normal\n"
            self.assertTrue(onion.clock_status(refresh=True)["synchronized"])
            self.assertEqual(run.call_args_list[-2].args[0][-1], "refresh")
            run.return_value.returncode = 1
            self.assertFalse(onion.clock_status()["synchronized"])

    def test_sync_uses_existing_client_and_reports_no_source(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(onion, "ETC", Path(tmp)),
            patch.object(onion.subprocess, "run") as run,
        ):
            etc = Path(tmp)
            (etc / "chrony/conf.d").mkdir(parents=True)
            (etc / "chrony/conf.d/omegapi.conf").touch()
            (etc / "timezone").write_text("Etc/UTC\n")
            with self.assertRaisesRegex(ValueError, "Enable"):
                onion.clock_status(sync=True)
            run.assert_not_called()
            (etc / "rc2.d").mkdir()
            (etc / "rc2.d/S01chrony").touch()
            run.return_value.returncode = 0
            run.return_value.stdout = "0," * 13 + "Not synchronised\n"
            with (
                patch("sys.stdout", new_callable=io.StringIO) as stdout,
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                self.assertEqual(onion.main(["--json", "time", "sync"]), 1)
                self.assertIn('"synchronized": false', stdout.getvalue())
            commands = [c.args[0][4:] for c in run.call_args_list]
            self.assertEqual(
                commands,
                [
                    ["refresh"],
                    ["online"],
                    ["burst", "2/4"],
                    ["waitsync", "5", "0", "0", "1"],
                    ["-c", "tracking"],
                ],
            )
            self.assertTrue(all(c.kwargs["timeout"] <= 8 for c in run.call_args_list))
            run.return_value.stdout = "0," * 13 + "Normal\n"
            self.assertTrue(onion.clock_status(sync=True)["synchronized"])

    def test_no_implicit_zone_on_sync(self):
        with self.assertRaises(ValueError):
            onion.main(["time", "sync", "Europe/Paris"])
        with self.assertRaises(ValueError):
            onion.main(["time", "set"])
