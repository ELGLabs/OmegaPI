# SPDX-License-Identifier: GPL-2.0-only
"""Independent fixtures from the Omega2 header diagrams and Dock schematics."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import omega
import omega_docks as docks


class Pinouts(unittest.TestCase):
    def test_all_thirty_positions(self):
        for board, pair in (
            ("expansion", (18, 19)),
            ("arduino-2", (18, "GND")),
            ("power", ("GND", "GND")),
            ("power-2", (18, 19)),
        ):
            with self.subTest(board):
                layout, rows = docks.header(board)
                self.assertEqual(layout, "expansion")
                self.assertEqual(
                    rows,
                    (
                        (
                            "5V",
                            11,
                            "USB+",
                            "USB-",
                            "TX-",
                            "TX+",
                            "RX-",
                            "RX+",
                            *pair,
                            4,
                            5,
                            "GND",
                            "5V",
                            "3.3V",
                        ),
                        (
                            "GND",
                            "3.3V",
                            "N/C",
                            3,
                            2,
                            46,
                            45,
                            9,
                            8,
                            7,
                            6,
                            1,
                            0,
                            "RST",
                            "GND",
                        ),
                    ),
                )

    def test_breakouts(self):
        self.assertEqual(docks.header("breadboard"), docks.header("omega2"))
        self.assertEqual(list(map(len, docks.SOCKET)), [16, 16])
        self.assertEqual(list(map(len, docks.SMD)), [25, 13, 25])
        self.assertEqual(docks.SMD[1], (11, 10, 8, 9, 7, 6, "VFLASH", 5, 4, 3, 2, 1, 0))
        for board in ("mini", "arduino"):
            self.assertEqual(docks.header(board), ("none", ()))
        self.assertRaises(ValueError, docks.header, "random")

    def test_shared_functions(self):
        self.assertEqual(docks.ISP, (15, 16, 17, 19))
        self.assertEqual(docks.RGB, (17, 16, 15))
        for name in docks.NAMES:
            used = docks.reserved(name)
            self.assertTrue(
                {7, 8, 9, 10, 12, 13, *range(22, 30), 38, 44} <= used.keys()
            )
            if name not in ("omega2", "omega2s"):
                self.assertIn(11, used)
        self.assertTrue(set(docks.ISP) <= docks.reserved("arduino-2").keys())
        self.assertEqual(docks.reserved("power")[19], "BAT EN")
        self.assertEqual(docks.reserved("power-2")[16], "BAT EN")
        self.assertNotIn(19, docks.reserved("power-2"))
        self.assertEqual(
            [omega.battery_level(*bits) for bits in ((1, 0), (1, 1), (0, 1), (0, 0))],
            [4, 3, 2, 1],
        )


class CarrierTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.testroot = Path(self.tmp.name)
        for field in ("GPIO", "MUX", "RUN", "PROFILES", "ONEWIRE", "PWM"):
            patcher = patch.object(omega, field, self.testroot / field)
            patcher.start()
            self.addCleanup(patcher.stop)
        omega.GPIO.mkdir()
        omega.RUN.mkdir()
        omega.ONEWIRE.write_text("off")
        for key, (_, modes) in docks.GROUPS.items():
            node = omega.mux_file(key)
            node.parent.mkdir(parents=True)
            node.write_text(modes[0])
            node.with_name("modes").write_text(" ".join(modes))
        cm = contextlib.redirect_stdout(io.StringIO())
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        for target in (
            patch.object(omega, "check_bank"),
            patch.object(omega, "pwm_chip", return_value=omega.PWM),
            patch.object(omega.subprocess, "run", return_value=Mock(returncode=1)),
        ):
            target.start()
            self.addCleanup(target.stop)

    def go(self, line):
        prog, *args = line.split()
        cmd = omega.arguments(prog, args)
        cmd.func(cmd)

    def snapshot(self):
        return docks.snapshot(omega.carrier(), omega.MUX, omega.ONEWIRE)

    def test_profile_is_declarative(self):
        self.assertEqual(omega.carrier(), "arduino-2")
        self.assertRaises(ValueError, self.go, "omega dock set power")
        self.assertFalse(omega.PROFILES.exists())
        with patch.object(omega, "write") as write:
            for name in docks.NAMES:
                self.go("omega dock set " + name + " --confirm")
                info = self.snapshot()
                self.assertEqual(info["id"], name)
                self.assertFalse(set(info["pins"]) & info["reserved"].keys())
                json.dumps(info)
            write.assert_not_called()
        self.assertEqual((omega.PROFILES / "dock").stat().st_mode & 0o777, 0o600)

    def test_busy_profiles(self):
        test = omega.GPIO / "gpio16"
        test.mkdir()
        self.assertRaisesRegex(RuntimeError, "Release", omega.select_dock, "power-2")
        test.rmdir()
        omega.ONEWIRE.write_text("14")
        self.assertRaisesRegex(RuntimeError, "w1 off", omega.select_dock, "power")
        omega.ONEWIRE.write_text("off")
        self.go("omega mux set pwm0 pwm")
        self.assertRaisesRegex(RuntimeError, "pwm0 gpio", omega.select_dock, "power")

    def test_switchable_pin_safety(self):
        self.assertIn(18, self.snapshot()["pins"])
        self.assertNotIn(19, self.snapshot()["pins"])
        for group, mode in (("pwm1", "pwm"), ("spi_s", "spi_s"), ("uart1", "pwm01")):
            self.assertRaisesRegex(
                RuntimeError, "fixed", self.go, f"omega mux set {group} {mode}"
            )
        for key, port in (("i2c", 4), ("spi_cs1", 6), ("uart1", 45), ("uart2", 21)):
            self.assertRaisesRegex(RuntimeError, "Select", omega.check_pin, port)
            self.go(f"omega2-ctrl gpiomux set {key} gpio")
            omega.check_pin(port)
            self.assertIn(port, self.snapshot()["pins"])
        for p in (4, 5, 46):
            self.assertRaisesRegex(ValueError, "input only", omega.check_pin, p, True)
            self.assertNotIn(p, self.snapshot()["outputs"])
        self.assertRaisesRegex(RuntimeError, "Select", self.go, "omega arduino serial")

    def test_owners_stop_mux_changes(self):
        with patch.object(omega.subprocess, "run", return_value=Mock(returncode=0)):
            self.assertRaisesRegex(
                RuntimeError, "Close", self.go, "omega mux set uart1 gpio"
            )
        (omega.GPIO / "gpio1").mkdir()
        self.assertRaisesRegex(
            RuntimeError, "Release GPIO1", self.go, "omega mux set i2s i2s"
        )
        self.assertEqual(omega.mux_mode("i2s"), "gpio")
        omega.ONEWIRE.write_text("18")
        self.assertRaisesRegex(
            RuntimeError, "Release GPIO18", self.go, "omega mux set pwm0 pwm"
        )

    def test_switches_cannot_enable_two_routes(self):
        omega.select_dock("expansion")
        self.go("omega mux set pwm1 pwm")
        self.assertEqual(self.snapshot()["channels"], {1: 19})
        self.assertRaisesRegex(
            RuntimeError, "pwm1", self.go, "omega mux set uart1 pwm01"
        )
        self.go("omega mux set pwm1 gpio")
        self.go("omega mux set uart1 pwm")
        self.assertEqual(self.snapshot()["channels"], {0: 45, 1: 46})
        self.assertRaisesRegex(RuntimeError, "uart1", self.go, "omega mux set pwm0 pwm")
        self.go("omega mux set uart1 uart")
        self.assertRaisesRegex(
            RuntimeError, "UART2", self.go, "omega mux set spi_s pwm01_uart2"
        )
        self.go("omega mux set uart2 pwm")
        self.go("omega mux set spi_s pwm01_uart2")
        self.assertEqual(self.snapshot()["channels"], {0: 14, 1: 15, 2: 20, 3: 21})

    def test_reread_profile_before_write(self):
        omega.select_dock("expansion")
        cmd = omega.arguments("gpioctl", ["dirout-high", "19"])
        omega.select_dock("arduino-2")
        with patch.object(omega, "write") as write:
            self.assertRaises(ValueError, cmd.func, cmd)
            write.assert_not_called()
        with (
            patch.object(omega.os, "geteuid", return_value=0),
            patch.object(omega.os, "umask"),
            patch.object(
                sys,
                "argv",
                ["omega", "--expect-dock", "power", "dock", "battery", "-l"],
            ),
        ):
            self.assertRaisesRegex(RuntimeError, "changed", omega.main)

    def test_battery_and_rgb(self):
        self.assertRaisesRegex(RuntimeError, "Power Dock", self.go, "power-dock -l")
        self.assertRaisesRegex(RuntimeError, "Expansion", self.go, "expled 0xFF0000")
        omega.select_dock("expansion")
        with patch.object(omega, "soft_pwm") as soft:
            self.go("expled 0xFF8000")
            self.assertEqual(
                [(x.args[0].pin, x.args[0].percent) for x in soft.call_args_list],
                [(17, 0), (16, 50), (15, 100)],
            )
        self.assertRaises(ValueError, self.go, "expled invalid")
        omega.select_dock("power")
        with (
            patch.dict(sys.modules, gpiod=Mock()) as modules,
            patch.object(omega.time, "sleep") as delay,
        ):
            driver = modules["gpiod"]
            chip = driver.Chip.return_value
            chip.__enter__ = Mock(return_value=chip)
            chip.__exit__ = Mock(return_value=None)
            chip.get_lines.return_value.get_values.return_value = [1, 0]
            self.assertEqual(omega.power_indicator("power", True), 4)
            chip.get_line.assert_called_once_with(19)
            self.assertEqual([c.args[0] for c in delay.call_args_list], [0.2, 0.1])
            self.assertEqual(
                [
                    c.args[0]
                    for c in chip.get_line.return_value.set_value.call_args_list
                ],
                [1, 0],
            )
            self.assertRaisesRegex(
                RuntimeError, "Power Dock", self.go, "power-dock -q2"
            )
            omega.select_dock("power-2")
            self.go("power-dock -q2")
            chip.get_line.assert_called_with(16)
            chip.get_lines.assert_called_once_with([18, 16])

    def test_earlier_kernel_and_missing_group(self):
        node = omega.mux_file("i2s")
        node.unlink()
        self.assertEqual(omega.mux_mode("i2s"), "unavailable")
        self.assertNotIn(0, self.snapshot()["pins"])
        self.assertRaises(RuntimeError, omega.check_pin, 1)
        old = docks.snapshot("arduino-2", self.testroot / "legacy", omega.ONEWIRE)
        self.assertFalse(old["newKernel"])
        self.assertFalse(any(old["options"].values()))
        self.assertEqual(old["pins"], [0, 1, 2, 3, 14, 35, 36, 37])


class ArduinoBridge(unittest.TestCase):
    def test_pin_numbers_and_limits(self):
        self.assertEqual(omega.avr_request("read", "D2", None), b"OPIO1 R 2 0\n")
        self.assertEqual(omega.avr_request("analog", "A3", None), b"OPIO1 A 17 0\n")
        self.assertEqual(omega.avr_request("write", "A0", 1), b"OPIO1 W 14 1\n")
        self.assertEqual(omega.avr_request("pwm", "D11", 255), b"OPIO1 P 11 255\n")
        for action, pin, value in [
            ("write", "D0", 0),
            ("write", "D1", 1),
            ("pullup", "A4", None),
            ("read", "A5", None),
            ("pwm", "D8", 1),
            ("analog", "D2", None),
            ("pwm", "D3", 256),
            ("input", "D3", 0),
            ("write", "D2", 2),
            ("write", "D2", True),
            ("unknown", "D4", None),
        ]:
            self.assertRaises(ValueError, omega.avr_request, action, pin, value)

    def test_unrelated_sketch_never_receives_data(self):
        stream = Mock()
        stream.read_until.return_value = b"Other sketch\n"
        with patch.object(omega.time, "monotonic", side_effect=[0, 1, 3]):
            self.assertRaisesRegex(
                RuntimeError,
                "No command sent",
                omega.avr_exchange,
                stream,
                b"OPIO1 R 2 0\n",
            )
        stream.write.assert_not_called()

    def test_serial_acknowledgement(self):
        request = omega.avr_request("analog", "A0", None)
        stream = Mock()
        stream.write.return_value = len(request)
        stream.read_until.side_effect = [b"OPIO1 READY\r\n", b"OPIO1 A 14 1017\r\n"]
        self.assertEqual(omega.avr_exchange(stream, request), 1017)
        stream.write.assert_called_once_with(request)
        stream.read_until.side_effect = [b"OPIO1 READY\r\n", b"OPIO1 A 14 1024\r\n"]
        self.assertRaisesRegex(
            RuntimeError, "acknowledgement", omega.avr_exchange, stream, request
        )
        self.assertEqual(stream.write.call_count, 2)


if __name__ == "__main__":
    unittest.main()
