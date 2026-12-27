# SPDX-License-Identifier: GPL-2.0-only
"""Examples from the Omega2 guide on private, simulated Debian profiles."""

import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import omega
import omega_compat as compat
import omega_network as networks


class LegacyCommands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name in ("WLAN", "RUN", "PROFILES", "ORIGIN"):
            redirect = patch.object(
                omega, name, Path(tmp.name) / ("wlan0" if name == "WLAN" else name)
            )
            redirect.start()
            self.addCleanup(redirect.stop)
        omega.RUN.mkdir()
        omega.WLAN.mkdir()
        omega.ORIGIN.write_text("Debian ext4 persistent root\n")
        omega.save_profile(
            "ap", argparse.Namespace(ssid="Test network", channel=6), "a" * 64
        )
        omega.save_profile(
            "station", argparse.Namespace(ssid="Other", no_dhcp=False), "b" * 64
        )

    def command(self, *argv):
        output = io.StringIO()
        with (
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            compat.uci(omega, argv)
        return output.getvalue().rstrip()

    def test_named_and_positional_sections(self):
        self.assertEqual(self.command("get", "wireless.ap.ssid"), "Test network")
        listing = self.command("show", "wireless")
        self.assertIn("wireless.@wifi-iface[0].ssid='Test network'", listing)
        for secret in ("a" * 64, "b" * 64, ".key"):
            self.assertNotIn(secret, listing)
        for key in (
            "wireless.ap.key",
            "wireless.ap.ssid",
            "network.wlan.ipaddr",
            "system.@led[0].trigger",
        ):
            with self.assertRaises(ValueError):
                self.command("set", key + "=invalid")
        self.assertEqual(self.command("changes"), "")

    def test_stage_commit_and_revert(self):
        self.command("set", "network.wlan.ipaddr=192.168.9.1")
        self.command("set", "wireless.ap.hidden=1")
        self.assertFalse(hasattr(omega.load_profile("ap")[0], "address"))
        self.assertEqual(self.command("get", "network.wlan.ipaddr"), "192.168.9.1")
        self.command("commit", "network")
        self.assertIn(".hidden=1", self.command("changes"))
        self.command("revert", "wireless")
        self.assertEqual(self.command("changes"), "")
        self.assertEqual(self.command("get", "wireless.ap.hidden"), "0")
        self.assertEqual(omega.load_profile("ap")[0].address, "192.168.9.1")
        self.assertEqual(omega.load_profile("ap")[1], "a" * 64)
        self.assertEqual(networks.active_address(omega), "192.168.3.1")

    def test_led_and_radio_restore(self):
        self.command("set", "system.@led[0].trigger=heartbeat")
        self.command("set", "wireless.sta.disabled=1")
        self.assertFalse((omega.RUN / "wifi-pending").exists())
        with patch.object(omega, "run") as run:
            self.command("commit")
            run.assert_called_once_with("/usr/local/sbin/omega", "led", "heartbeat")
        self.assertTrue((omega.RUN / "wifi-pending").is_file())
        self.assertEqual(self.command("get", "system.@led[0].sysfs"), "amber:system")
        with (
            patch.object(omega, "start_client") as station,
            patch.object(omega, "start_ap") as ap,
            patch.object(omega, "wait_for"),
        ):
            omega.saved_wifi(argparse.Namespace(mode="restore"))
            ap.assert_called_once()
            station.assert_not_called()
            self.command("set", "wireless.radio0.disabled=1")
            self.command("commit")
            omega.saved_wifi(argparse.Namespace(mode="restore"))
            self.assertEqual(ap.call_count, 1)
            station.assert_not_called()
            self.command("set", "wireless.radio0.disabled=0")
            self.command("set", "wireless.sta.disabled=0")
            self.command("commit")
            omega.saved_wifi(argparse.Namespace(mode="restore"))
            station.assert_called_once()

    def test_status_and_gps(self):
        self.assertFalse(compat.query(omega, "network.interface.wlan", "status")["up"])
        with patch.object(omega, "run") as run:
            run.return_value.stdout = json.dumps(
                [{"addr_info": [dict(family="inet", local="192.0.2.20", prefixlen=24)]}]
            )
            result = compat.query(omega, "network.interface.wwan", "status")
            self.assertEqual(
                result["ipv4-address"], [{"address": "192.0.2.20", "mask": 24}]
            )
            run.return_value.stdout = '{"signal":false}'
            self.assertFalse(compat.query(omega, "gps", "info")["signal"])
            run.return_value.stdout = json.dumps(
                dict(
                    signal=True,
                    latitude=12.5,
                    longitude=-34.25,
                    altitude=150.4,
                    course=274.2,
                    speed=18.52,
                )
            )
            fix = compat.query(omega, "gps", "info")
            self.assertEqual(
                (fix["age"], fix["elevation"], fix["course"], fix["speed"]),
                (0, "150.4", "274.2", "18.52"),
            )
            self.assertEqual(
                (fix["latitude"], fix["longitude"]), ("12.500000", "-34.250000")
            )
            with self.assertRaises(ValueError):
                compat.query(omega, "other", "info")

    def test_ntp_flags_and_committed_service(self):
        level = omega.PROFILES / "rc2.d"
        level.mkdir()
        cfg = omega.PROFILES / "client.conf"
        with (
            patch.object(compat, "CHRONY", cfg),
            patch.object(compat, "RUNLEVEL", level),
            patch.object(omega, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "full OmegaPI image"):
                self.command("set", "system.ntp.enabled=0")
            cfg.touch()
            self.assertEqual(self.command("get", "system.ntp.enable_server"), "0")
            self.assertEqual(self.command("get", "system.ntp.enabled"), "0")
            for value in ["enabled=2", "enable_server=1", "server=test"]:
                with self.assertRaises(ValueError):
                    self.command("set", "system.ntp." + value)
            self.command("set", "system.ntp.enabled=1")
            self.assertEqual(self.command("get", "system.ntp.enabled"), "1")
            run.assert_not_called()
            self.command("commit", "system")
            self.assertEqual(
                [c.args for c in run.call_args_list],
                [
                    ("/usr/sbin/update-rc.d", "chrony", "enable"),
                    ("/etc/init.d/chrony", "start"),
                ],
            )
            (level / "S02chrony").touch()
            self.command("set", "system.ntp.enabled=0")
            run.reset_mock()
            run.side_effect = [None, OSError("Failed to stop"), None]
            with self.assertRaises(OSError):
                self.command("commit")
            self.assertEqual(
                run.call_args.args, ("/usr/sbin/update-rc.d", "chrony", "enable")
            )
            self.assertIn("system.ntp.enabled=0", self.command("changes"))

    def test_console_install_workflow(self):
        import hashlib

        folder = omega.RUN / "console"
        public = folder / "public"
        public.mkdir(parents=True)
        manifest = {}
        for name in (
            "index.html",
            "console.css",
            "console.js",
            "apps.json",
            "locale.js",
        ):
            (public / name).write_text(name)
            manifest[name] = hashlib.sha256(name.encode()).hexdigest()
        (folder / "assets.json").write_text(json.dumps(manifest))
        with (
            patch.object(networks, "CONSOLE_ROOT", folder),
            patch.object(omega, "run") as run,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            for value in ("0", "-1", "3", ""):
                with self.assertRaises(ValueError):
                    self.command("set", "onion.console.install=" + value)
            self.command("set", "onion.console.setup=1")
            self.command("set", "onion.console.install=1")
            self.command("commit", "onion")
            self.assertEqual(self.command("get", "onion.console.install"), "1")
            networks.install_console(omega)
            run.assert_not_called()
            (omega.RUN / "ap").touch()
            networks.install_console(omega, check_only=True)
            run.assert_not_called()
            networks.install_console(omega)
            self.assertEqual(self.command("get", "onion.console.install"), "0")
            self.assertEqual(
                [c.args[-1] for c in run.call_args_list], ["start", "status"]
            )
            self.command("set", "onion.console.install=2")
            self.command("commit", "onion")
            run.reset_mock()
            (public / "index.html").write_text("changed")
            with self.assertRaisesRegex(ValueError, "Modified console file"):
                networks.install_console(omega)
            run.assert_not_called()
            self.assertEqual(self.command("get", "onion.console.install"), "2")
            (public / "index.html").write_text("index.html")
            run.side_effect = OSError("service unavailable")
            with self.assertRaises(OSError):
                networks.install_console(omega)
            self.assertEqual(self.command("get", "onion.console.install"), "2")

    def test_station_indexes_aliases_and_preferred_profile(self):
        networks.manage(
            omega,
            dict(
                action="add",
                role="station",
                ssid="Second",
                password="sample-only",
                bssid="02:00:00:00:00:aa",
            ),
        )
        self.assertEqual(self.command("get", "wireless.@wifi-config[0]"), "wifi-config")
        self.assertEqual(self.command("get", "wireless.@wifi-config[0].ssid"), "Other")
        self.assertEqual(
            self.command("get", "wireless.@wifi-config[1].bssid"), "02:00:00:00:00:aa"
        )
        networks.manage(omega, dict(action="disable", role="station", ssid="Other"))
        self.assertEqual(self.command("get", "wireless.@wifi-config[0].disabled"), "1")
        self.assertEqual(self.command("get", "wireless.client.ssid"), "Second")
        self.assertEqual(self.command("get", "wireless.@wifi-iface[1].ssid"), "Second")
        self.assertEqual(self.command("get", "wireless.ra0.channel"), "6")
        self.assertEqual(self.command("get", "network.wlan.netmask"), "255.255.255.0")
        self.assertEqual(self.command("get", "network.wwan.ifname"), "wlan0")
        self.assertEqual(self.command("get", "wireless.ap"), "wifi-iface")
        self.command("set", "wireless.client.disabled=1")
        self.assertEqual(self.command("get", "wireless.sta.disabled"), "1")
        self.assertNotIn("key=", self.command("show", "wireless"))
        self.assertNotIn("sample-only", self.command("show", "wireless"))

    def test_named_system_zone_is_validated_and_committed(self):
        with self.assertRaises(ValueError):
            self.command("set", "system.system.zonename=unknown")
        self.command("set", "system.system.zonename=Asia/Ho_Chi_Minh")
        self.assertEqual(self.command("get", compat.ZONE), "Asia/Ho_Chi_Minh")
        with patch.object(omega, "run") as run:
            self.command("commit", "system")
        run.assert_called_once_with(
            "/usr/local/sbin/onion", "time", "set", "Asia/Ho_Chi_Minh"
        )

    def test_block_info_only_formats_real_partition_rows(self):
        rows = [
            dict(name="/dev/mmcblk0p2", type="part", fstype="ext4", mountpoint="/"),
            dict(
                name="/dev/sda1",
                type="part",
                fstype="vfat",
                label="Data",
                mountpoint="/mnt/sda1",
            ),
            dict(name="/dev/loop0", type="loop", fstype="squashfs"),
        ]
        with (
            patch.object(omega, "run") as run,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            run.return_value.stdout = json.dumps(dict(blockdevices=rows))
            compat.block_info(omega, ["info"])
            self.assertIn('/dev/mmcblk0p2: MOUNT="/" TYPE="ext4"', output.getvalue())
            self.assertIn('/dev/sda1: LABEL="Data"', output.getvalue())
            self.assertNotIn("loop", output.getvalue())
            with self.assertRaises(ValueError):
                compat.block_info(omega, ["mount"])
            with self.assertRaises(ValueError):
                compat.block_info(omega, ["info", "/dev/sda2"])

    def test_url_tools_preserve_plus_signs_and_unicode(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            compat.main("urlencode", ["A + Đ/"])
            compat.main("urldecode", ["A%20+%20%C4%90%2F"])
        self.assertEqual(
            output.getvalue().splitlines(), ["A%20%2B%20%C4%90%2F", "A + Đ/"]
        )
