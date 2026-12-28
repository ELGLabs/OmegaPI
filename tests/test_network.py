"""Network compatibility and Onion command tests on disposable files."""

import json
import subprocess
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
            mock = patch.object(
                omega, field, root / ("wlan0" if field == "WLAN" else field)
            )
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

    def make_interfaces(self, flags="0x1002", distinct=False):
        ap = omega.WLAN.parent / "ap0"
        ap.mkdir()
        (omega.WLAN / "address").write_text("00:11:22:33:44:55\n")
        (omega.WLAN / "flags").write_text(flags)
        (ap / "address").write_text(("02" if distinct else "00") + ":11:22:33:44:55\n")
        (ap / "flags").write_text("0x1003")
        return ap

    def test_scan_same_address_restores_station(self):
        ap = self.make_interfaces()
        output = "BSS sample\n\tfreq: 2437\n\tsignal: -54.00 dBm\n\tSSID: Test\n\tRSN:\n\t * Authentication suites: PSK\n"
        with patch.object(omega, "run") as run:
            run.return_value.stdout = output
            self.assertEqual(self.send("scan")["results"][0]["ssid"], "Test")
        calls = [c.args for c in run.call_args_list]
        self.assertEqual([c[0] for c in calls], ["ip", "ip", "iw", "ip", "ip"])
        self.assertEqual(
            calls[0][3:], (omega.WLAN.name, "address", "02:11:22:33:44:d5")
        )
        self.assertEqual(calls[-1][3:], ("wlan0", "address", "00:11:22:33:44:55"))
        self.assertTrue(all("ap0" not in c for c in calls))
        self.assertEqual((ap / "flags").read_text(), "0x1003")

    def test_scan_failure_leaves_station_down(self):
        self.make_interfaces()
        busy = subprocess.CalledProcessError(
            1, ["iw"], stderr="command failed: Device or resource busy (-16)"
        )
        with (
            patch.object(
                omega, "run", side_effect=[None, None, *([busy] * 5), None, None]
            ) as run,
            patch.object(omega_network.time, "sleep"),
            self.assertRaisesRegex(RuntimeError, "busy"),
        ):
            self.send("scan")
        self.assertEqual(run.call_args_list[-2].args[-1], "down")
        self.assertEqual(run.call_args_list[-1].args[-1], "00:11:22:33:44:55")

    def test_retry_transient_link_and_scan_failures_keeps_ap_online(self):
        self.make_interfaces(distinct=True)
        transient = subprocess.CalledProcessError(
            1, ["ip"], stderr=b"Device or resource busy"
        )
        aborted = subprocess.CalledProcessError(1, ["iw"], output="scan aborted!")
        again = subprocess.CalledProcessError(1, ["iw"], stderr="Try again (-11)")
        sample = "BSS sample\n\tfreq: 2437\n\tsignal: -55 dBm\n\tSSID: Nearby\n"
        ok = subprocess.CompletedProcess(["iw"], 0, stdout=sample)
        with (
            patch.object(
                omega,
                "run",
                side_effect=[transient, None, aborted, again, ok, transient, None],
            ) as run,
            patch.object(omega_network.time, "sleep"),
        ):
            self.assertEqual(self.send("scan")["results"][0]["ssid"], "Nearby")
        self.assertTrue(all("ap0" not in c.args for c in run.call_args_list))
        self.assertEqual(run.call_args.args[-1], "down")

    def test_scan_failure_before_up_restores_address(self):
        self.make_interfaces()
        denied = subprocess.CalledProcessError(
            2, ["ip"], stderr=b"Name not unique on network"
        )
        with (
            patch.object(omega, "run", side_effect=[None, denied, None]) as run,
            self.assertRaisesRegex(RuntimeError, "same address"),
        ):
            self.send("scan")
        self.assertEqual(run.call_count, 3)
        self.assertEqual(run.call_args.args[-1], "00:11:22:33:44:55")

    def test_connected_station_never_reconfigured(self):
        self.make_interfaces(flags="0x1003", distinct=True)
        with patch.object(omega, "run") as run:
            run.return_value.stdout = ""
            self.assertEqual(self.send("scan"), {"results": []})
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[:5], ("iw", "dev", "wlan0", "scan", "freq"))
        self.assertEqual(
            list(map(int, run.call_args.args[5:])), list(range(2412, 2463, 5))
        )

    def test_missed_scan_event_uses_only_recent_results(self):
        self.make_interfaces()
        sample = "BSS sample\n\tfreq: 2437\n\tsignal: -55 dBm\n\tSSID: Nearby\n"
        dump = (
            sample
            + "\tlast seen: 2048 ms ago\n"
            + sample.replace("Nearby", "Old")
            + "\tlast seen: 9021 ms ago\n"
            + sample.replace("Nearby", "No timestamp")
        )
        timeout = subprocess.TimeoutExpired(["iw"], 7)
        response = subprocess.CompletedProcess(["iw"], 0, stdout=dump)
        with (
            patch.object(
                omega, "run", side_effect=[None, None, timeout, response, None, None]
            ) as run,
            patch.object(omega_network.time, "monotonic", side_effect=[12, 19]),
        ):
            results = self.send("scan")["results"]
        self.assertEqual([r["ssid"] for r in results], ["Nearby"])
        self.assertEqual(run.call_args_list[3].args[-2:], ("scan", "dump"))
        self.assertEqual(run.call_args_list[-2].args[-1], "down")
        self.assertEqual(run.call_args.args[-1], "00:11:22:33:44:55")

    def test_new_ap_uses_an_unused_address(self):
        ap = self.make_interfaces()
        sibling = ap.parent / "lan0"
        sibling.mkdir()
        (sibling / "address").write_text("02:11:22:33:44:d5\n")
        (ap / "flags").write_text("0x1002")
        with patch.object(omega, "run") as run:
            omega_network.unique_address(omega, ap, omega.WLAN)
        self.assertEqual(
            run.call_args.args[3:], ("ap0", "address", "02:11:22:33:44:d4")
        )

    def test_overview_contains_no_passwords(self):
        self.send("add", "Office", password="sample-one")
        self.send("add", "Local", password="sample-two", role="ap")
        with patch.object(omega_network.subprocess, "run") as run:
            run.return_value.stdout = "Not connected."
            snapshot = self.send("overview")
        self.assertEqual(snapshot["saved"]["results"][0]["ssid"], "Office")
        self.assertEqual(snapshot["ap"]["results"][0]["ssid"], "Local")
        self.assertNotIn("key", json.dumps(snapshot))
        self.assertNotIn("sample-", json.dumps(snapshot))

    def test_sharing_requires_router_and_non_overlapping_subnet(self):
        with (
            patch.object(omega, "connected_channel", return_value=8),
            patch.object(omega, "run") as run,
        ):
            self.assertFalse(omega_network.uplink_ready(omega))
            run.assert_not_called()
            (omega.RUN / "station").touch()
            run.return_value.stdout = '[{"dst":"192.0.2.0/24"}]'
            self.assertFalse(omega_network.uplink_ready(omega))
            run.return_value.stdout = '[{"dst":"default"},{"dst":"192.0.2.0/24"}]'
            self.assertTrue(omega_network.uplink_ready(omega))
            for network in ("192.168.3.0/24", "192.168.0.0/16", "192.168.3.0/25"):
                run.return_value.stdout = json.dumps(
                    [{"dst": "default"}, {"dst": network}]
                )
                with self.assertRaisesRegex(RuntimeError, "overlaps"):
                    omega_network.uplink_ready(omega)

    def test_forwarding_scoped_and_restored(self):
        tree = omega.RUN / "conf"
        for name, value in (("ap0", "0"), ("wlan0", "1"), ("lan0", "0")):
            (tree / name).mkdir(parents=True)
            (tree / name / "forwarding").write_text(value + "\n")

        def flags():
            return [
                omega.read(tree / n / "forwarding") for n in ("ap0", "wlan0", "lan0")
            ]

        with (
            patch.object(omega_network, "FORWARDING", tree),
            patch.object(omega, "run") as run,
        ):
            omega_network.start_sharing(omega)
            self.assertEqual(flags(), ["1", "1", "0"])
            rules = run.call_args.kwargs["input"]
            self.assertIn('iifname "ap0" oifname "wlan0"', rules)
            self.assertIn("counter masquerade", rules)
            self.assertNotIn("flush ruleset", rules)
            self.assertNotIn("omegapi_ssh", rules)
            omega_network.stop_sharing(omega)
            self.assertEqual(flags(), ["0", "1", "0"])
            self.assertFalse((omega.RUN / "sharing.json").exists())
            run.assert_called_with("nft", "delete", "table", "ip", "omegapi_share")

    def test_dhcp_advertises_gateway_and_dns_only_for_shared_network(self):
        with patch.object(omega, "run") as run, patch.object(omega, "wait_for"):
            omega_network.start_dhcp(omega, False)
            self.assertIn("--port=0", run.call_args.args)
            self.assertIn("--dhcp-option=3", run.call_args.args)
            self.assertIn("--dhcp-option=6", run.call_args.args)
            omega_network.start_dhcp(omega, True)
            self.assertNotIn("--port=0", run.call_args.args)
            self.assertIn("--dhcp-option=3,192.168.3.1", run.call_args.args)
            self.assertIn("--dhcp-option=6,192.168.3.1", run.call_args.args)
            self.assertIn("--interface=ap0", run.call_args.args)

    def test_local_dhcp_returns_if_shared_dns_fails(self):
        with (
            patch.object(omega_network, "uplink_ready", return_value=True),
            patch.object(omega_network, "start_sharing"),
            patch.object(omega_network, "stop_sharing") as disable,
            patch.object(
                omega_network, "start_dhcp", side_effect=[OSError("busy"), None]
            ) as dhcp,
            patch.object(omega, "stop") as stop,
        ):
            self.assertFalse(omega_network.start_services(omega))
        stop.assert_called_once_with("dnsmasq")
        disable.assert_called_once_with(omega)
        self.assertEqual([c.args[1] for c in dhcp.call_args_list], [True, False])

    def test_escaped_wifi_names_are_decoded(self):
        self.assertEqual(omega_network.decode_ssid(r"Caf\xc3\xa9_#1"), "Café_#1")
        self.assertIsNone(omega_network.decode_ssid(r"x\x00y"))
        omega.check_ssid("Café #1!")
        with self.assertRaises(ValueError):
            omega.check_ssid("ế" * 11)

    def test_disabled_stations_survive_reordering_and_restore(self):
        self.send("add", "First", password="test-first")
        self.send("add", "Second", password="test-second")
        self.send("disable", "First")
        self.send("priority", "First", move="bottom")
        self.send("priority", "First", move="top")
        self.assertEqual(
            [r["enabled"] for r in self.send("list")["results"]], [False, True]
        )
        with patch.object(omega, "start_client") as start:
            omega_network.restore(omega, omega_network.profiles(omega, "station"), None)
            start.assert_called_once()
            self.assertEqual(start.call_args.args[0].ssid, "Second")
        self.send("remove", "Second")
        self.assertFalse(self.send("list")["results"][0]["enabled"])
        self.send("enable", "First")
        self.assertTrue(self.send("list")["results"][0]["enabled"])

    def test_hidden_ap_without_new_passphrase(self):
        self.send("add", "Home", role="ap", password="ap-password")
        before = omega.load_profile("ap")[1]
        self.send("edit", role="ap", hidden=True)
        self.assertTrue(self.send("list", role="ap")["results"][0]["hidden"])
        self.assertEqual(omega.load_profile("ap")[1], before)
        with self.assertRaises(ValueError):
            self.send("edit", role="ap", hidden="0")
        self.send("edit", role="ap", hidden=False)
        self.assertFalse(self.send("list", role="ap")["results"][0]["hidden"])

    def test_saved_ap_address_applies_only_on_restart(self):
        self.send("add", "Home", role="ap", password="ap-password")
        key = omega.load_profile("ap")[1]
        for invalid in (
            "10.0.0.1",
            "127.0.0.1",
            "192.168.09.1",
            "192.168.256.1",
            "192.168.1.2",
            "192.168.3.1\n",
            None,
            False,
        ):
            with self.assertRaises(ValueError):
                self.send("edit", role="ap", address=invalid)
        self.send("edit", role="ap", address="192.168.9.1")
        self.send("edit", role="ap", channel=11)
        profile, actual = omega.load_profile("ap")
        self.assertEqual(profile.address, "192.168.9.1")
        self.assertEqual(actual, key)
        self.assertEqual(omega_network.active_address(omega), "192.168.3.1")
        omega.config("ap-address", profile.address + "\n")
        self.assertEqual(str(omega_network.ap_subnet(omega)), "192.168.9.0/24")
        with patch.object(omega, "run") as run, patch.object(omega, "wait_for"):
            omega_network.start_dhcp(omega, True)
            self.assertIn("--dhcp-option=3,192.168.9.1", run.call_args.args)
            self.assertIn(
                "--dhcp-range=192.168.9.100,192.168.9.150,255.255.255.0,1h",
                run.call_args.args,
            )

    def test_wired_client_and_router_preconditions(self):
        for mode in omega_network.WIRED:
            with self.assertRaisesRegex(RuntimeError, "No Ethernet"):
                omega_network.start_wired(omega, mode)
        (omega.WLAN.parent / "lan0").mkdir()
        with self.assertRaisesRegex(RuntimeError, "access point"):
            omega_network.start_wired(omega, "router")
        (omega.RUN / "station").touch()
        (omega.RUN / "ap").touch()
        with self.assertRaisesRegex(RuntimeError, "Disconnect"):
            omega_network.start_wired(omega, "client")
        omega.config("ap-address", "192.168.100.1")
        with self.assertRaisesRegex(RuntimeError, "Move the access point"):
            omega_network.start_wired(omega, "host")
        self.assertFalse((omega.RUN / "ethernet.json").exists())

    def test_wired_sharing_and_firewall(self):
        for invalid in ("lo", "eth0", "ap0"):
            with self.assertRaises(ValueError):
                omega_network.forwarding_rules(omega, invalid, ("ap0",))
        rules = omega_network.forwarding_rules(omega, "wlan0", ("lan0", "ap0"))
        self.assertIn('iifname "lan0" oifname "wlan0" ip saddr 192.168.100.0/24', rules)
        self.assertIn(
            'iifname "wlan0" oifname "lan0" ip daddr 192.168.100.0/24 ct state { established, related }',
            rules,
        )
        self.assertEqual(rules.count("counter masquerade"), 2)
        self.assertNotIn('iifname "lan0" oifname "ap0"', rules)
        with patch.object(omega, "run") as run, patch.object(omega, "wait_for"):
            omega_network.start_dhcp(omega, False, wired=True)
            self.assertIn("--interface=lan0", run.call_args.args)
            self.assertIn(
                "--dhcp-range=192.168.100.100,192.168.100.150,255.255.255.0,12h",
                run.call_args.args,
            )
            self.assertIn("--port=0", run.call_args.args)
        with patch.object(onion.subprocess, "call", return_value=0) as call:
            self.assertEqual(onion.main(["-t", "ethernet", "host"]), 0)
            call.assert_called_once_with([onion.OMEGA, "ethernet", "host"])

    def test_ethernet_temporary_persistent_and_failed_selection(self):
        with (
            patch.object(
                omega_network,
                "nic_info",
                return_value={"operstate": "UP", "addr_info": []},
            ),
            patch.object(omega_network, "start_wired") as start,
        ):
            info = omega_network.wired_command(omega, "client", remember=True)
            self.assertTrue(info["persistent"])
            self.assertEqual(info["saved"], "client")
            mode = omega.PROFILES / "ethernet-mode"
            self.assertEqual(mode.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                omega_network.wired_command(omega, "off")["saved"], "client"
            )
            omega_network.restore_wired(omega)
            start.assert_called_with(omega, "client")
            start.side_effect = RuntimeError("No carrier")
            with self.assertRaisesRegex(RuntimeError, "carrier"):
                omega_network.wired_command(omega, "router", remember=True)
            self.assertEqual(omega_network.saved_wired(omega), "client")
            with patch.object(omega_network, "stop_wired") as stop:
                omega_network.restore_wired(omega)
                stop.assert_not_called()
            omega_network.wired_command(omega, "off", remember=True)
            self.assertFalse(mode.exists())
            start.side_effect = None
            omega.ORIGIN.write_text("overlay")
            data = omega_network.wired_command(omega, "host", remember=True)
            self.assertEqual(data["saved"], "off")
            self.assertFalse(data["persistent"])
            self.assertFalse(mode.exists())

    def test_saved_ethernet_does_not_accept_unknown_modes(self):
        omega.check_storage(create=True)
        cfg = omega.PROFILES / "ethernet-mode"
        cfg.write_text("other")
        with self.assertRaises(ValueError):
            omega_network.saved_wired(omega)
        with patch.object(omega_network, "start_wired") as start:
            omega_network.restore_wired(omega)
            start.assert_not_called()
        cfg.unlink()
        cfg.symlink_to(omega.ORIGIN)
        with self.assertRaises(ValueError):
            omega_network.saved_wired(omega)

    def test_onion_ethernet_remember_and_native_temporary_flag(self):
        with patch.object(onion.subprocess, "call", return_value=0) as call:
            self.assertEqual(onion.main(["-j", "ethernet", "host"]), 0)
            call.assert_called_once_with(
                [onion.OMEGA, "ethernet", "host", "--remember", "--json"]
            )
            self.assertEqual(onion.main(["ethernet", "off"]), 0)
            call.assert_called_with([onion.OMEGA, "ethernet", "off", "--remember"])
            self.assertEqual(onion.main(["-t", "ethernet", "off"]), 0)
            call.assert_called_with([onion.OMEGA, "ethernet", "off"])
        with (
            patch.object(omega, "boot_wifi") as boot,
            patch.object(omega_network, "restore_wired") as restore,
        ):
            omega.wifi(omega.arguments("omega", ["wifi", "boot"]))
            boot.assert_called_once()
            restore.assert_called_once_with(omega)

    def test_duplicate_ssid_prefers_compatible_radio(self):
        entry = (
            "BSS sample\n\tfreq: 2412\n\tsignal: -70.00 dBm\n\tSSID: My Wifi\n"
            "\tRSN:\t * Version: 1\n\t\t * Authentication suites: PSK SAE\n"
        )
        other = entry.replace("PSK SAE", "SAE").replace("-70", "-30")
        mixed = other + "\tWPA:\n\t\t * Authentication suites: PSK\n"
        for scan in (other + entry, entry + other, entry + mixed):
            self.assertEqual(
                omega_network.parse_scan(scan),
                [dict(ssid="My Wifi", channel=1, signal=-70, encryption="psk2")],
            )
        for suffix in ("FT/PSK", "PSK/SHA-256", "SAE"):
            row = omega_network.parse_scan(entry.replace("PSK SAE", suffix))[0]
            self.assertEqual(row["encryption"], "unsupported")
        self.assertEqual(omega_network.parse_scan(entry.replace("2412", "2413")), [])

    def test_visible_saved_stations_first_in_priority_order(self):
        for name in ("Hidden", "First", "Disabled", "Second"):
            self.send("add", name, password="passphrase")
        self.send("disable", "Disabled")
        entries = omega_network.profiles(omega, "station")
        visible = [
            dict(ssid=name, encryption="psk2")
            for name in ("Second", "Disabled", "First")
        ]
        with (
            patch.object(omega_network, "scan", return_value=visible),
            patch.object(
                omega,
                "start_client",
                side_effect=[RuntimeError(), RuntimeError(), None],
            ) as join,
            patch.object(omega, "start_ap") as ap,
        ):
            omega_network.restore(omega, entries, ("test", "key"))
        self.assertEqual(
            [c.args[0].ssid for c in join.call_args_list], ["First", "Second", "Hidden"]
        )
        self.assertEqual(
            [p.ssid for p, _ in entries], ["Hidden", "First", "Disabled", "Second"]
        )
        self.assertEqual(len({c.kwargs["deadline"] for c in join.call_args_list}), 1)
        ap.assert_called_once()

    def test_restore_budget_recovers_ap_even_when_scan_fails(self):
        for name in ("One", "Two", "Three"):
            self.send("add", name, password="test-password")
        with (
            patch.object(omega_network, "scan", side_effect=RuntimeError("scan busy")),
            patch.object(omega_network.time, "monotonic", side_effect=[10, 20, 99]),
            patch.object(
                omega, "start_client", side_effect=RuntimeError("offline")
            ) as join,
            patch.object(omega, "start_ap") as ap,
            self.assertRaisesRegex(RuntimeError, "Restoring local"),
        ):
            omega_network.restore(
                omega, omega_network.profiles(omega, "station"), ("test", "key")
            )
        join.assert_called_once()
        self.assertEqual(join.call_args.kwargs["deadline"], 100)
        ap.assert_called_once()

    def test_radio_disabled_requires_explicit_stop(self):
        self.send("add", "Local", role="ap", password="ap-password")
        (omega.RUN / "ap").touch()
        omega_network.write_preferences(omega, {omega_network.RADIO_DISABLED: "1"})
        with (
            patch.object(omega, "down_ap") as stop,
            self.assertRaisesRegex(RuntimeError, "serial"),
        ):
            omega.wifi(omega.arguments("omega", ["wifi", "reload"]))
        stop.assert_not_called()

    def test_pending_and_fallback_survive_a_new_web_session(self):
        self.send("add", "Local", role="ap", password="ap-passphrase")
        self.send("add", "Home", password="test-passphrase")
        marker = omega.RUN / "wifi-pending"
        self.assertEqual(marker.read_bytes(), b"")
        self.assertEqual(marker.stat().st_mode & 0o777, 0o600)
        with (
            patch.object(omega, "start_ap") as ap,
            patch.object(
                omega, "start_client", side_effect=RuntimeError("offline")
            ) as join,
            patch.object(omega, "wait_for"),
            patch.object(omega_network.subprocess, "run") as link,
        ):
            link.return_value.stdout = "Not connected.\n"
            self.assertTrue(self.send("overview")["status"]["pending"])
            omega.wifi(omega.arguments("omega", ["wifi", "boot"]))
            ap.assert_called_once()
            state = self.send("status")
            self.assertTrue(state["stationFailed"])
            self.assertTrue(state["pending"])
            self.assertNotIn("passphrase", json.dumps(state))
            join.side_effect = None
            omega.wifi(omega.arguments("omega", ["wifi", "restore"]))
            state = self.send("overview")["status"]
            self.assertFalse(state["pending"])
            self.assertFalse(state["stationFailed"])
            with self.assertRaises(ValueError):
                self.send("add", "Home", password="test-passphrase")
            self.assertFalse(marker.exists())
            omega.wifi(omega.arguments("omega", ["wifi", "forget", "station"]))
            self.assertTrue(marker.exists())

    def test_boot_does_not_mask_ap_failure(self):
        self.send("add", "Local", role="ap", password="ap-passphrase")
        self.send("add", "Home", password="test-passphrase")
        with (
            patch.object(omega, "start_ap", side_effect=RuntimeError("AP failed")),
            patch.object(omega, "start_client", side_effect=RuntimeError("offline")),
            patch.object(omega, "wait_for"),
            self.assertRaisesRegex(RuntimeError, "AP failed"),
        ):
            omega.wifi(omega.arguments("omega", ["wifi", "boot"]))

    def test_connect_save_keeps_router_selection(self):
        selected = "02:00:00:00:00:ab"
        self.send("add", "Home", password="test-passphrase", bssid=selected)
        with (
            patch.object(omega, "start_client") as join,
            patch.object(omega, "password_key", return_value="b" * 64),
        ):
            omega.wifi(omega.arguments("omega", ["wifi", "connect", "Home", "--save"]))
        self.assertEqual(join.call_args.args[0].bssid, selected)
        self.assertEqual(omega.load_profile("station")[0].bssid, selected)

    def test_reload_restores_router_mode_with_active_ap(self):
        self.send("add", "Local", role="ap", password="ap-password")
        self.send("add", "Other", password="other-password")
        (omega.RUN / "ap").touch()
        state = omega.RUN / "ethernet.json"
        state.write_text('{"mode":"router"}')
        with (
            patch.object(omega_network.signal, "signal"),
            patch.object(omega, "down_ap", side_effect=state.unlink),
            patch.object(omega, "down_client"),
            patch.object(omega, "start_client") as station,
            patch.object(omega, "start_ap") as ap,
            patch.object(omega_network, "start_wired") as start,
        ):
            omega.wifi(omega.arguments("omega", ["wifi", "reload"]))
        station.assert_not_called()
        ap.assert_called_once()
        start.assert_called_once_with(omega, "router")

    def test_network_status_is_live_and_distinguishes_gateway_failure(self):
        (omega.RUN / "ap-ssid").write_text(" Test AP \n")
        (omega.RUN / "hostapd.conf").write_text("interface=ap0\nchannel=6\n")
        (omega.RUN / "sharing.json").write_text("{}")
        station = subprocess.CompletedProcess(
            ["iw"],
            0,
            stdout="Connected to router\n\tSSID: Test\n\tfreq: 2437\n\tsignal: -85 dBm\n",
        )
        with (
            patch.object(omega_network.subprocess, "run", return_value=station),
            patch.object(omega, "run") as route,
        ):
            route.return_value.stdout = '[{"dst":"192.0.2.0/24"}]'
            summary = self.send("status")
            self.assertFalse(summary["sharing"])
            self.assertFalse(summary["route"])
            self.assertEqual(summary["ap"], " Test AP ")
            self.assertEqual(summary["apChannel"], 6)
            self.assertEqual(summary["channel"], 6)
            self.assertEqual(summary["signal"], -85)
            route.return_value.stdout = (
                '[{"dst":"default","gateway":"192.168.3.100"},{"dst":"192.168.3.0/24"}]'
            )
            summary = self.send("status")
            self.assertTrue(summary["overlap"])
            self.assertFalse(summary["sharing"])
            route.return_value.stdout = (
                '[{"dst":"default","gateway":"192.0.2.1"},{"dst":"192.0.2.0/24"}]'
            )
            summary = self.send("status")
            self.assertTrue(summary["sharing"])
            self.assertEqual(summary["routerAddress"], "192.0.2.1")
            route.side_effect = subprocess.TimeoutExpired("ip", 5)
            self.assertIsNone(self.send("status")["route"])

    def test_station_config_restricts_channels_and_dhcp_budget(self):
        self.send("add", "First", password="example-network", bssid="02:00:00:00:00:af")
        station = omega.load_profile("station")
        with (
            patch.object(omega, "connected_channel", side_effect=[None, 6]),
            patch.object(omega, "wait_for"),
            patch.object(omega_network.time, "monotonic", return_value=10),
            patch.object(omega, "run") as run,
        ):
            omega.start_client(*station, deadline=32)
        self.assertIn(
            "freq_list=2412 2417 2422 2427 2432 2437 2442 2447 2452 2457 2462\n",
            (omega.RUN / "wpa_supplicant.conf").read_text(),
        )
        self.assertEqual(run.call_args_list[1].kwargs["timeout"], 22)
        self.assertIn(
            "    bssid=02:00:00:00:00:af\n",
            (omega.RUN / "wpa_supplicant.conf").read_text(),
        )

    def test_bssid_persists_without_replacing_secret_or_order(self):
        self.send("add", "One", password="example-network")
        key = omega.load_profile("station")[1]
        self.send("edit", "One", bssid="02:00:00:00:00:AF")
        self.send("add", "Two", password="another-network")
        self.send("priority", "Two", move="top")
        self.assertEqual(self.send("list")["results"][1]["bssid"], "02:00:00:00:00:af")
        self.send("remove", "Two")
        self.assertEqual(omega.load_profile("station")[1], key)
        for value in (
            "",
            "00:00:00:00:00:00",
            "01:00:00:00:00:00",
            "02:00:00:00:00:af\n",
            0,
        ):
            with self.assertRaises(ValueError):
                self.send("edit", "One", bssid=value)
        self.send("edit", "One", bssid=None)
        self.assertNotIn("bssid", self.send("list")["results"][0])
        self.assertEqual(omega.load_profile("station")[1], key)
