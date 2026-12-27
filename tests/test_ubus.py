# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the public syntax from Onion's ubus utilities on local fixtures."""

import base64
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
import omega_compat as compat


class OnionBus(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for name in ("RUN", "LED", "WLAN", "GPIO", "MUX", "PROFILES"):
            stack.enter_context(patch.object(omega, name, root / name.lower()))
        stack.enter_context(patch.object(compat.os, "geteuid", return_value=0))
        self.run_hw = stack.enter_context(patch.object(omega, "run"))
        self.run_hw.return_value.stdout = "{}"
        omega.RUN.mkdir()
        omega.LED.mkdir()
        omega.GPIO.mkdir()

    def call(self, method, payload=None, service="onion"):
        args = ["call", service, method]
        if payload is not None:
            args.append(json.dumps(payload))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            compat.ubus(omega, args)
        return json.loads(out.getvalue())

    def test_methods_and_json_validation(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            compat.ubus(omega, ["-v", "list", "onion"])
        self.assertIn("wifi-scan", out.getvalue())
        self.assertEqual(self.call("status"), {"status": "good"})
        for method, data in [
            ("status", [1]),
            ("status", None),
            ("gpio", {}),
            ("gpio", {"params": []}),
            ("status", {"unexpected": True}),
            ("missing", {}),
            ("wifi-scan", {"device": "other"}),
        ]:
            with self.assertRaises(ValueError):
                compat.ubus(omega, ["call", "onion", method, json.dumps(data)])
        with self.assertRaises(ValueError):
            compat.ubus(omega, ["call", "onion", "status", "[" * 1200])
        self.run_hw.assert_not_called()

    def test_iwinfo_reads_live_board_interfaces(self):
        self.assertEqual(self.call("devices", {}, "iwinfo"), {"devices": []})
        (omega.WLAN.parent / "wlan0").mkdir()
        (omega.WLAN.parent / "ap0").mkdir()
        self.assertEqual(
            self.call("devices", {}, "iwinfo")["devices"], ["ap0", "wlan0"]
        )
        master = (
            "Interface ap0\n\twiphy 0\n\taddr 02:00:00:00:00:01\n"
            "\tssid Omega-ABCD\n\tchannel 8 (2447 MHz), width: 20 MHz\n"
            "\ttxpower 17.00 dBm\n"
        )
        client = (
            "Connected to 02:00:00:00:00:aa (on wlan0)\n\tSSID: Router 1\n"
            "\tfreq: 2447\n\tsignal: -62 dBm\n"
        )
        self.run_hw.return_value.stdout = master
        result = self.call("info", {"device": "ra0"}, "iwinfo")
        self.assertEqual(result["mode"], "Master")
        self.assertEqual(result["ssid"], "Omega-ABCD")
        self.assertEqual(result["frequency"], 2447)
        self.assertEqual(result["channel"], 8)
        self.assertEqual(result["txpower"], 17)
        self.assertNotIn("signal", result)
        self.run_hw.return_value.stdout = client
        result = self.call("info", {"device": "apcli0"}, "iwinfo")
        self.assertEqual(result["signal"], -62)
        self.assertEqual(result["bssid"], "02:00:00:00:00:AA")
        with contextlib.redirect_stdout(io.StringIO()) as text:
            compat.iwinfo(omega, ["apcli0", "info"])
        self.assertIn('ESSID: "Router 1"', text.getvalue())
        self.assertIn("Mode: Client  Channel: 8", text.getvalue())
        self.run_hw.return_value.stdout = "Not connected.\n"
        self.assertEqual(
            self.call("info", {"device": "wlan0"}, "iwinfo"), {"mode": "Client"}
        )
        for call in self.run_hw.call_args_list:
            self.assertIn(call.args[3], ("link", "info"))
        for options in (
            {"device": "lan0"},
            {"device": {}},
            {},
            {"device": "ap0", "other": 0},
        ):
            with self.assertRaises(ValueError):
                self.call("info", options, "iwinfo")

    def test_wifi_json_only_over_stdin(self):
        self.run_hw.return_value.stdout = json.dumps(
            {"results": [{"channel": 6, "signal": -31, "ssid": "Test"}]}
        )
        row = self.call("wifi-scan", {"device": "ra0"})["results"][0]
        self.assertEqual((row["channel"], row["signalStrength"]), ("6", "-31"))
        name = "Mạng thử"
        password = "test-password"
        args = {
            "command": "add",
            "base64": True,
            "params": {
                "ssid": base64.b64encode(name.encode()).decode(),
                "auth": "psk2",
                "password": base64.b64encode(password.encode()).decode(),
            },
        }
        self.run_hw.return_value.stdout = '{"results":[]}'
        with (
            patch.object(sys, "stdin", io.StringIO(json.dumps(args))),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            compat.ubus(omega, ["call", "onion", "wifi-setup", "-"])
        self.assertTrue(json.loads(out.getvalue())["pending"])
        call = self.run_hw.call_args
        self.assertNotIn(password, str(call.args) + out.getvalue())
        self.assertEqual(
            json.loads(call.kwargs["input"]),
            dict(role="station", action="add", ssid=name, password=password),
        )
        for bad in [
            {"command": "clear"},
            {"command": "remove", "params": {"ap": True}},
            {"command": "edit", "params": {"ssid": "x", "password": False}},
            {"command": "edit", "params": {"ssid": "x", "auth": "wep"}},
            {"command": "add", "base64": True, "params": {"password": "!"}},
        ]:
            with self.assertRaises(ValueError):
                self.call("wifi-setup", bad)

    def test_gpio_ownership_and_shape(self):
        def op(command, **kw):
            return self.call("gpio", dict(command=command, params=dict(gpio="2", **kw)))

        with patch.object(omega, "check_bank"):
            path = omega.GPIO / "gpio2"
            path.mkdir()
            (path / "direction").write_text("in")
            (path / "value").write_text("1")
            self.assertEqual(
                op("status"), dict(pin="2", value="1", direction="input", success=True)
            )
            with self.assertRaises(ValueError):
                op("set", value=1)
            with self.assertRaises(RuntimeError):
                op("set-direction", value="output")
            self.assertEqual(omega.read(path / "direction"), "in")
            (omega.RUN / "pin-2").touch()
            (path / "direction").write_text("out")
            self.assertEqual(op("set", value=1)["value"], "1")
            self.assertEqual(omega.read(path / "direction"), "high")
            self.assertEqual(op("set-direction", value="in")["direction"], "input")
            for pin in (19, 11, 38, True, 2.5, "0 1"):
                with self.assertRaises(ValueError):
                    self.call("gpio", dict(command="get", params={"gpio": pin}))
        self.run_hw.assert_not_called()

    def test_i2c_only_on_an_explicit_scan(self):
        self.run_hw.return_value.stdout = (
            "     0  1  2\n20: 20 -- 22 UU -- --\n70: -- 71\n"
        )
        with (
            patch.object(omega, "mux_mode", return_value="gpio"),
            self.assertRaises(ValueError),
        ):
            self.call("i2c-scan")
        self.run_hw.assert_not_called()
        with patch.object(omega, "mux_mode", return_value="i2c"):
            self.assertEqual(
                self.call("i2c-scan"), dict(devices=["0x20", "0x22", "0x71"])
            )

    def test_led_and_rgb_dispatch(self):
        (omega.LED / "trigger").write_text("none timer [heartbeat] cpu0")
        info = self.call("omega-led", {"read_triggers": True})
        self.assertEqual(set(info["triggers"]), {"none", "timer", "heartbeat"})
        with self.assertRaises(ValueError):
            self.call("omega-led", {"set_trigger": "cpu0"})
        self.run_hw.assert_not_called()
        self.call("omega-led", {"set_trigger": "heartbeat"})
        self.assertEqual(self.run_hw.call_args.args[1:], ("led", "heartbeat"))
        self.assertEqual(
            self.call("rgb-led", {"command": "set", "params": {"colour": "0x224466"}}),
            {"colour": "0x224466"},
        )
        self.assertEqual(
            self.run_hw.call_args.args, ("/usr/local/sbin/expled", "0x224466")
        )

    def test_system_memory_counts_and_load(self):
        with patch.object(
            Path,
            "read_text",
            side_effect=[
                "MemTotal: 32768 kB\nMemFree: 64 kB\nBuffers: 2 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n",
                "100.95 9\n",
                "0.50 0.25 1.0 2/100 432\n",
            ],
        ):
            result = self.call("info", service="system")
        self.assertEqual(result["uptime"], 100)
        self.assertEqual(result["load"], [32768, 16384, 65536])
        self.assertEqual(result["memory"]["total"], 32 * 1024 * 1024)

    def test_network_aliases_and_missing_devices(self):
        folder = omega.WLAN.parent / "ap0"
        (folder / "statistics").mkdir(parents=True)
        for name, val in dict(
            flags="0x1003", operstate="up", mtu="1500", address="02:00:00:00:00:01"
        ).items():
            (folder / name).write_text(val)
        for entry in (
            "rx_packets",
            "tx_packets",
            "rx_bytes",
            "tx_bytes",
            "rx_errors",
            "tx_errors",
        ):
            (folder / "statistics" / entry).write_text("100")
        result = self.call("status", service="network.device")
        self.assertTrue(result["ra0"]["up"])
        self.assertEqual(result["ra0"]["macaddr"], result["ap0"]["macaddr"])
        self.assertEqual(result["ap0"]["statistics"]["rx_packets"], 100)
        self.assertFalse(
            self.call("status", {"name": "apcli0"}, "network.device")["present"]
        )
        self.assertEqual(
            self.call("status", {"name": "ra0"}, "network.device")["device"], "ap0"
        )
        with self.assertRaises(ValueError):
            self.call("status", {"name": "other"}, "network.device")

    def test_expansion_calls_reuse_existing_command_plans(self):
        import expansion_cli as cli
        import subprocess

        self.assertEqual(self.call("status", service="i2c_exp"), dict(status="good"))
        self.run_hw.assert_not_called()
        examples = [
            (
                "relay-exp",
                {"command": "get", "params": {"channel": 1, "address": "101"}},
                ["-j", "-s", "101", "read", "1"],
            ),
            (
                "relay-exp",
                {
                    "command": "set",
                    "params": {"channel": "all", "state": "off", "address": "0x22"},
                },
                ["-j", "-a", "0x22", "all", "off"],
            ),
            (
                "pwm-exp",
                {
                    "command": "set-period",
                    "params": {"channel": 9, "pulse": "1.5", "period": 20},
                },
                ["-j", "-p", "9", "1.5", "20"],
            ),
            (
                "pwm-exp",
                {
                    "command": "set",
                    "params": {
                        "channel": "all",
                        "duty": 50,
                        "delay": 2,
                        "frequency": "100",
                    },
                },
                ["-j", "-f", "100", "all", "50", "2"],
            ),
            ("pwm-exp", {"command": "sleep"}, ["-j", "-s"]),
            ("oled-exp", {"command": "set", "option": "i"}, ["-j", "-i", "--"]),
            (
                "oled-exp",
                {"command": "set", "option": "c", "params": {"write": "--Hello Omega"}},
                ["-j", "-c", "--", "write", "--Hello Omega"],
            ),
        ]
        for method, data, expected in examples:
            with self.subTest(method=method, data=data):
                args = compat.expansion_args(method, data)
                self.assertEqual(args, expected)
                opt = cli.parse(method, args)
                plan = {
                    "pwm-exp": cli.pwm_plan,
                    "relay-exp": cli.relay_plan,
                    "oled-exp": cli.oled_plan,
                }[method](opt)
                self.assertTrue(plan)
                self.run_hw.return_value.stdout = '{"RELAY1":"ON"}'
                result = self.call(method, data, service="i2c_exp")
                self.assertEqual(result["status"], "success")
                if data["command"] == "get":
                    self.assertEqual(
                        result, dict(status="success", channel="1", state="1")
                    )
                self.assertEqual(
                    self.run_hw.call_args.args, ("/usr/local/sbin/" + method, *expected)
                )
        self.run_hw.side_effect = subprocess.CalledProcessError(1, "relay-exp")
        self.assertEqual(
            self.call(examples[0][0], examples[0][1], service="i2c_exp")["status"],
            "failure",
        )

    def test_expansion_validation_before_dispatch(self):
        for method, invalid in [
            ("pwm-exp", {"command": "set", "params": {"duty": None, "channel": 0}}),
            ("pwm-exp", {"command": "init", "params": {"channel": "0"}}),
            (
                "relay-exp",
                {"command": "get", "params": {"address": "0x40", "channel": 0}},
            ),
            (
                "relay-exp",
                {"command": "set", "params": {"state": "on", "channel": True}},
            ),
            ("oled-exp", {"command": "set", "option": "x"}),
            ("oled-exp", {"command": "set", "params": {"draw": "foo"}}),
        ]:
            with self.assertRaises(ValueError):
                self.call(method, invalid, service="i2c_exp")
        self.run_hw.assert_not_called()
